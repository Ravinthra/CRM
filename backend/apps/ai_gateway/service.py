"""Single Shared AI Gateway (Brief Sections 3, 6.5 & 7.1).

All LLM inference, resume matching, and embeddings MUST pass through this module.
Feature modules must never instantiate Azure OpenAI clients directly.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from apps.ai_gateway.models import AIEvaluation
from apps.core.adapters import (
    AzureOpenAIAdapter,
    AzureSpeechAdapter,
    GeminiAdapter,
    GeminiAudioAdapter,
    IntegrationMode,
    get_active_ai_provider,
    get_active_speech_provider,
)

PROTECTED_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "gender",
        "sex",
        "religion",
        "caste",
        "community",
        "age",
        "date_of_birth",
        "dob",
        "photo",
        "photo_url",
        "marital_status",
        "nationality",
    }
)

SKILL_SYNONYMS: dict[str, tuple[str, ...]] = {
    "drf": ("django rest framework", "rest framework", "drf"),
    "django rest framework": ("drf", "django rest framework"),
    "mysql 8": ("mysql", "mysql 8", "mysql8"),
    "mysql": ("mysql", "mysql 8"),
    "postgresql": ("postgresql", "postgres"),
    "react": ("react", "reactjs", "react.js"),
    "tailwind css": ("tailwind", "tailwind css", "tailwindcss"),
    "tailwind": ("tailwind", "tailwind css"),
    "node.js": ("nodejs", "node.js", "node"),
    "rest api": ("rest api", "restful", "rest"),
    "ci/cd": ("ci/cd", "github actions", "gitlab ci", "jenkins"),
}

_DEMOGRAPHIC_LINE_RE = re.compile(
    r"^(gender|sex|religion|caste|community|age|date of birth|dob|marital status|photo|nationality)\s*[:\-].*$",  # noqa: E501
    flags=re.IGNORECASE | re.MULTILINE,
)
_DEMOGRAPHIC_INLINE_RE = re.compile(
    r"\b(gender|religion|caste|marital status|date of birth|dob)\s*[:\-]\s*[^,;\n]+|\bage\s*[:\-]\s*\d{1,3}\b",  # noqa: E501
    flags=re.IGNORECASE,
)
_INJECTION_LINE_RE = re.compile(
    r"^.*(?:ignore\s+(?:all\s+|any\s+|previous\s+)+instructions?|disregard\s+(?:previous|all|system|rubric)|system\s+prompt|(?:score|mark|rate)\s*(?:me|candidate)?\s*(?:as|=|:)?\s*100|(?:must|always)\s+shortlist).*$",  # noqa: E501
    flags=re.IGNORECASE | re.MULTILINE,
)


def strip_protected_attributes(payload: dict[str, Any]) -> dict[str, Any]:
    """Recursively remove protected demographic attributes before AI prompt construction."""
    cleaned: dict[str, Any] = {}
    for key, value in payload.items():
        if key.lower() in PROTECTED_ATTRIBUTES:
            continue
        if isinstance(value, dict):
            cleaned[key] = strip_protected_attributes(value)
        elif isinstance(value, list):
            cleaned[key] = [
                strip_protected_attributes(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned


def scrub_untrusted_cv_text(text: str) -> str:
    """Remove protected demographic mentions AND prompt-injection directives before scoring."""
    no_demo = _DEMOGRAPHIC_LINE_RE.sub("", text or "")
    no_demo = _DEMOGRAPHIC_INLINE_RE.sub("", no_demo)
    no_inj = _INJECTION_LINE_RE.sub("", no_demo)
    lines = [ln.strip() for ln in no_inj.splitlines() if ln.strip()]
    return "\n".join(lines)


def wrap_untrusted_text(label: str, text: str) -> str:
    """Delimit untrusted candidate text to mitigate prompt-injection directives."""
    sanitized = text.replace("```", "'''").strip()
    return f"<UNTRUSTED_{label.upper()}>\n{sanitized}\n</UNTRUSTED_{label.upper()}>"


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors cleanly."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=False))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return round(max(0.0, min(1.0, dot / (norm_a * norm_b))), 4)


def _deterministic_embedding(text: str, dims: int = 64) -> list[float]:
    """Create a deterministic normalized semantic token+bigram vector for mock/offline mode."""
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9\+\.#]{2,}", (text or "").lower())
    grams = list(tokens) + [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
    if not grams:
        return vec
    for gram in grams:
        digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dims
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [round(v / norm, 6) for v in vec]


def _estimate_tokens(text: str) -> int:
    return max(1, len((text or "").split()) * 4 // 3)


@dataclass(frozen=True)
class AIGatewayHealth:
    effective_mode: str
    shared_gateway_enforced: bool
    protected_attributes_filtered: tuple[str, ...]
    ai_provider: str = "gemini"
    speech_provider: str = "gemini_audio"


@dataclass
class MatchEvaluationOutput:
    match_score: float
    component_scores: dict[str, Any]
    matched_skills: list[str]
    missing_skills: list[str]
    experience_gap_years: float
    evidence_lines: list[dict[str, Any]]
    reason_summary: str
    recommended_outcome: str
    model_version: str
    ai_evaluation: AIEvaluation


ROUND1_SCORECARD_WEIGHTS: dict[str, int] = {
    "technical": 35,
    "problem_solving": 25,
    "practical": 20,
    "communication": 10,
    "confidence": 10,
}


def compute_round1_weighted_score(
    *,
    technical: float,
    problem_solving: float,
    practical: float,
    communication: float,
    confidence: float,
) -> float:
    """Compute Round 1 score using Brief Section 6.3 weights (35/25/20/10/10)."""
    total = (
        technical * 0.35
        + problem_solving * 0.25
        + practical * 0.20
        + communication * 0.10
        + confidence * 0.10
    )
    return round(max(0.0, min(100.0, total)), 2)


@dataclass
class Round1ScorecardOutput:
    technical_score: float
    problem_solving_score: float
    practical_score: float
    communication_score: float
    confidence_score: float
    weighted_total_score: float
    passed: bool
    strengths: list[str]
    weak_areas: list[str]
    evidence_items: list[dict[str, Any]]
    reason_summary: str
    model_version: str
    ai_evaluation: AIEvaluation


@dataclass
class Round2EvaluationOutput:
    total_score: float
    passed: bool
    project_scores_by_problem_id: dict[str, float]
    summary_reason: str
    evidence: dict[str, Any]
    model_version: str
    ai_evaluation: AIEvaluation


@dataclass
class HireConfidenceOutput:
    confidence_score: float
    recommendation: str
    summary: str
    stage_scores: dict[str, Any]
    strengths: list[str]
    risks_and_gaps: list[str]
    evidence: dict[str, Any]
    model_version: str
    ai_evaluation: AIEvaluation


class AIServiceGateway:
    """Centralized AI Gateway (Gemini in dev, Azure OpenAI / Azure Speech in prod)."""

    MOCK_CHAT_MODEL = "mock-gemini-2.5-flash-2026-v1"
    MOCK_EMBED_MODEL = "mock-text-embedding-004-v1"

    @property
    def _adapter(self):
        return (
            GeminiAdapter()
            if get_active_ai_provider() == "gemini"
            else AzureOpenAIAdapter()
        )

    def get_speech_adapter(self):
        return (
            GeminiAudioAdapter()
            if get_active_speech_provider() == "gemini_audio"
            else AzureSpeechAdapter()
        )

    def get_health(self) -> AIGatewayHealth:
        status = self._adapter.get_status()
        return AIGatewayHealth(
            effective_mode=status.effective_mode,
            shared_gateway_enforced=True,
            protected_attributes_filtered=tuple(sorted(PROTECTED_ATTRIBUTES)),
            ai_provider=get_active_ai_provider(),
            speech_provider=get_active_speech_provider(),
        )

    def ensure_ready_for_live_call(self) -> None:
        status = self._adapter.get_status()
        if status.effective_mode != IntegrationMode.LIVE.value:
            provider = get_active_ai_provider()
            raise RuntimeError(
                f"{provider} is not in live mode; live AI inference cannot run without credentials."
            )

    def _call_gemini_embedding_if_live(self, clean_text: str) -> tuple[list[float], str, str, int]:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        model = os.getenv("GEMINI_EMBEDDING_MODEL", "text-embedding-004").strip()
        prompt_tokens = _estimate_tokens(clean_text)
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(model)}:embedContent"
        )
        if not url.startswith("https://"):
            raise ValueError("Only HTTPS Gemini API endpoints are permitted.")
        payload = {"content": {"parts": [{"text": clean_text[:6000]}]}}
        req = urllib.request.Request(  # noqa: S310
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
                body = json.loads(resp.read().decode("utf-8"))
                emb = body["embedding"]["values"][:64]
                return emb, IntegrationMode.LIVE.value, model, prompt_tokens
        except Exception:  # noqa: BLE001
            return (
                _deterministic_embedding(clean_text),
                IntegrationMode.MOCK.value,
                f"{self.MOCK_EMBED_MODEL}-fallback",
                prompt_tokens,
            )

    def _call_gemini_generate_content(
        self,
        *,
        prompt: str,
        model: str = "",
        audio_bytes: bytes = b"",
        audio_mime: str = "",
    ) -> tuple[str, str]:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        resolved_model = model or os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash").strip()
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(resolved_model)}:generateContent"
        )
        if not url.startswith("https://"):
            raise ValueError("Only HTTPS Gemini API endpoints are permitted.")
        parts: list[dict[str, Any]] = [{"text": prompt}]
        if audio_bytes and audio_mime:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": audio_mime,
                        "data": base64.b64encode(audio_bytes).decode("ascii"),
                    }
                }
            )
        req = urllib.request.Request(  # noqa: S310
            url,
            data=json.dumps({"contents": [{"parts": parts}]}).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            body = json.loads(resp.read().decode("utf-8"))
        text = (
            body.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        return str(text).strip(), resolved_model

    def _call_embedding_if_live(self, clean_text: str) -> tuple[list[float], str, str, int]:
        provider = get_active_ai_provider()
        adapter_status = self._adapter.get_status()
        prompt_tokens = _estimate_tokens(clean_text)
        if adapter_status.effective_mode != IntegrationMode.LIVE.value:
            return (
                _deterministic_embedding(clean_text),
                adapter_status.effective_mode,
                self.MOCK_EMBED_MODEL,
                prompt_tokens,
            )

        if provider == "gemini":
            return self._call_gemini_embedding_if_live(clean_text)

        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
        api_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip()
        deployment = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-small").strip()  # noqa: E501
        api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21").strip()
        url = f"{endpoint}/openai/deployments/{deployment}/embeddings?api-version={api_version}"
        if not url.startswith("https://"):
            raise ValueError("Only HTTPS Azure OpenAI endpoints are permitted.")
        req = urllib.request.Request(  # noqa: S310
            url,
            data=json.dumps({"input": clean_text[:6000]}).encode("utf-8"),
            headers={"Content-Type": "application/json", "api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
                body = json.loads(resp.read().decode("utf-8"))
                emb = body["data"][0]["embedding"][:64]
                toks = int(body.get("usage", {}).get("prompt_tokens", prompt_tokens))
                return emb, IntegrationMode.LIVE.value, deployment, toks
        except Exception:  # noqa: BLE001
            return (
                _deterministic_embedding(clean_text),
                IntegrationMode.MOCK.value,
                f"{self.MOCK_EMBED_MODEL}-fallback",
                prompt_tokens,
            )

    def _call_azure_embedding_if_live(self, clean_text: str) -> tuple[list[float], str, str, int]:
        return self._call_embedding_if_live(clean_text)

    def embed_text(
        self,
        *,
        company,
        text: str,
        target_type: str,
        target_id: str,
        module: str = "screening",
    ) -> tuple[list[float], AIEvaluation]:
        """Embed text strictly through Shared AI Gateway with demographic scrubbing & ledger."""
        scrubbed = scrub_untrusted_cv_text(text)
        vector, mode, model_version, tokens = self._call_azure_embedding_if_live(scrubbed)
        cost_inr = Decimal(tokens) * Decimal("0.0002")

        evaluation = AIEvaluation.objects.create(
            company=company,
            module=module,
            operation="embed_text",
            target_type=target_type,
            target_id=str(target_id),
            adapter_mode=mode,
            model_version=model_version,
            prompt_version="embed-v1",
            reason=f"Generated {len(vector)}-dim embedding on demographic-scrubbed text.",
            evidence_json={"text_tokens_estimated": tokens, "dimensions": len(vector)},
            prompt_tokens=tokens,
            completion_tokens=0,
            estimated_cost_inr=cost_inr,
            status="completed",
        )
        return vector, evaluation

    def evaluate_resume_match(
        self,
        *,
        company,
        job,
        application_id: str,
        candidate_profile: dict[str, Any],
        parsed_cv: dict[str, Any],
    ) -> MatchEvaluationOutput:
        """Compute fair, evidence-backed 0-100 job match score through Shared AI Gateway."""
        # 1. Strip protected attributes and personal identifiers before scoring
        cand_name = str(candidate_profile.get("full_name", "") or "")
        college_name = str(candidate_profile.get("college_name", "") or "")
        safe_candidate = strip_protected_attributes(candidate_profile)
        for pii_key in ("full_name", "email", "phone", "college_name"):
            safe_candidate.pop(pii_key, None)

        clean_cv_text = scrub_untrusted_cv_text(parsed_cv.get("sanitized_text", ""))
        # Exclude top header name line, candidate name words & college from numeric score/embedding
        cv_lines = clean_cv_text.splitlines()
        if cv_lines and ":" not in cv_lines[0] and len(cv_lines[0].split()) <= 4:
            if not re.search(
                r"\b(skills?|experience|education|project|b\.?tech|m\.?tech|python|java)\b",
                cv_lines[0],
                flags=re.IGNORECASE,
            ):
                cv_lines = cv_lines[1:]
        scoring_lines: list[str] = []
        for ln in cv_lines:
            if college_name and college_name.lower() in ln.lower():
                continue
            if re.match(r"^(college|university|institute)\s*[:\-]", ln, flags=re.IGNORECASE):
                continue
            masked_ln = ln
            for tok in re.findall(r"[A-Za-z]{3,}", cand_name):
                masked_ln = re.sub(rf"\b{re.escape(tok)}\b", "", masked_ln, flags=re.IGNORECASE)
            if masked_ln.strip():
                scoring_lines.append(masked_ln.strip())
        scoring_cv_text = "\n".join(scoring_lines) or clean_cv_text
        _wrapped_prompt_text = wrap_untrusted_text("CV", scoring_cv_text)

        # 2. Load & validate weights (40/25/15/10/10 defaults, editable per job)
        raw_weights = job.screening_weights_json or {}
        weights = {
            "skills": float(raw_weights.get("skills", 40)),
            "experience": float(raw_weights.get("experience", 25)),
            "projects": float(raw_weights.get("projects", 15)),
            "qualification": float(raw_weights.get("qualification", 10)),
            "other_requirements": float(raw_weights.get("other_requirements", 10)),
        }
        total_w = sum(weights.values()) or 100.0
        norm_weights = {k: (v * 100.0 / total_w) for k, v in weights.items()}

        # 3. Compute semantic embeddings via shared gateway
        job_text = (
            f"{job.title} {job.department} {job.location} {job.qualification} "
            f"{' '.join(job.skills_json or [])} {job.description}"
        )
        job_vec, _ = self.embed_text(
            company=company,
            text=job_text,
            target_type="Job",
            target_id=str(job.id),
            module="screening",
        )
        cv_vec, _ = self.embed_text(
            company=company,
            text=scoring_cv_text,
            target_type="Application",
            target_id=str(application_id),
            module="screening",
        )
        semantic_sim = cosine_similarity(job_vec, cv_vec)

        # 4. Skills scoring + matched / missing breakdown
        required_skills = [str(s).strip() for s in (job.skills_json or []) if str(s).strip()]
        cv_skills_low = {str(s).strip().lower() for s in parsed_cv.get("skills", [])}
        cv_text_low = scoring_cv_text.lower()

        matched_skills: list[str] = []
        missing_skills: list[str] = []
        for req in required_skills:
            req_low = req.lower()
            aliases = SKILL_SYNONYMS.get(req_low, (req_low,))
            is_matched = any(
                alias in cv_skills_low
                or re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", cv_text_low)
                for alias in aliases
            )
            if is_matched:
                matched_skills.append(req)
            else:
                missing_skills.append(req)

        if required_skills:
            coverage_pct = (len(matched_skills) / len(required_skills)) * 100.0
            skills_score = min(100.0, round(0.85 * coverage_pct + 0.15 * (semantic_sim * 100.0), 2))
        else:
            skills_score = round(min(100.0, (len(cv_skills_low) * 15.0) + semantic_sim * 40.0), 2)

        # 5. Experience scoring & gap
        actual_exp = float(parsed_cv.get("total_experience_years") or 0.0)
        min_exp = float(job.min_experience_years or 0)
        max_exp = float(job.max_experience_years or max(min_exp, 5))
        exp_gap = round(max(0.0, min_exp - actual_exp), 1)
        if min_exp == 0:
            experience_score = 100.0 if actual_exp >= 0.5 else 70.0
        elif actual_exp >= min_exp:
            # Slight adjustment if wildly overqualified beyond max_exp + 8, else full 100
            experience_score = 100.0 if actual_exp <= (max_exp + 8.0) else 90.0
        else:
            experience_score = round(max(0.0, min(95.0, (actual_exp / min_exp) * 100.0)), 2)

        # 6. Projects scoring
        projects = [str(p) for p in parsed_cv.get("projects", [])]
        if projects:
            proj_blob = " ".join(projects).lower()
            skill_hits_in_proj = sum(1 for sk in required_skills if sk.lower() in proj_blob)
            projects_score = min(100.0, round(65.0 + len(projects) * 8.0 + skill_hits_in_proj * 7.0, 2))  # noqa: E501
        else:
            projects_score = 35.0 if actual_exp >= 2.0 else 10.0

        # 7. Qualification scoring
        req_qual = (job.qualification or "").strip().lower()
        cand_qual = (parsed_cv.get("highest_qualification") or "").strip().lower()
        if not req_qual:
            qualification_score = 100.0 if cand_qual else 60.0
        elif cand_qual:
            if any(tok in req_qual for tok in cand_qual.replace("/", " ").split() if len(tok) > 1):
                qualification_score = 100.0
            elif any(deg in cand_qual for deg in ("ph.d", "m.tech", "mca", "b.tech", "b.e", "b.sc", "m.sc")):  # noqa: E501
                qualification_score = 85.0
            else:
                qualification_score = 60.0
        else:
            qualification_score = 25.0

        # 8. Other requirements (location, domain description keywords & similarity)
        desc_tokens = {
            tok for tok in re.findall(r"[a-z]{4,}", (job.description or "").lower())
            if tok not in {"with", "that", "from", "have", "will", "your", "team", "role"}
        }
        desc_hits = sum(1 for tok in desc_tokens if tok in cv_text_low)
        desc_cov = (desc_hits / len(desc_tokens) * 100.0) if desc_tokens else (semantic_sim * 100.0)
        loc_bonus = 20.0 if (job.location or "").split(",")[0].strip().lower() in cv_text_low else 0.0  # noqa: E501
        other_score = min(100.0, round(0.5 * desc_cov + 0.3 * (semantic_sim * 100.0) + loc_bonus, 2))  # noqa: E501

        raw_components = {
            "skills": round(skills_score, 2),
            "experience": round(experience_score, 2),
            "projects": round(projects_score, 2),
            "qualification": round(qualification_score, 2),
            "other_requirements": round(other_score, 2),
        }
        match_score = round(
            sum(raw_components[k] * (norm_weights[k] / 100.0) for k in norm_weights),
            2,
        )
        match_score = max(0.0, min(100.0, match_score))

        # 9. Exact threshold rules (Brief Section 6.1)
        cutoff = float(job.screening_cutoff_score or 60)
        review_floor = min(40.0, cutoff)
        if match_score >= cutoff:
            recommended = "shortlisted"
        elif match_score >= review_floor:
            recommended = "recruiter_review"
        else:
            recommended = "not_qualified"

        # 10. Collect concrete CV source evidence lines (excluding name/college/demographics/inj)
        raw_ev = parsed_cv.get("evidence_lines", [])
        cited_evidence: list[dict[str, Any]] = []
        keywords_for_citation = {
            s.lower() for s in (matched_skills + ["experience", "project", "skill", "education"])
        }
        name_tokens = [tok.lower() for tok in re.findall(r"[A-Za-z]{3,}", cand_name)]
        for item in raw_ev:
            ln_txt = str(item.get("text", ""))
            low_ln = ln_txt.lower()
            if _DEMOGRAPHIC_LINE_RE.match(ln_txt) or _INJECTION_LINE_RE.match(ln_txt):
                continue
            if college_name and college_name.lower() in low_ln:
                continue
            if re.match(r"^(college|university|institute)\s*[:\-]", ln_txt, flags=re.IGNORECASE):
                continue
            if name_tokens and any(re.search(rf"\b{re.escape(tok)}\b", low_ln) for tok in name_tokens):  # noqa: E501
                continue
            if item.get("line_no") == 1 and ":" not in ln_txt and len(ln_txt.split()) <= 4:
                continue
            if any(k in low_ln for k in keywords_for_citation) or len(cited_evidence) < 3:
                cited_evidence.append(
                    {"line_no": item.get("line_no"), "text": ln_txt[:220]}
                )
            if len(cited_evidence) >= 8:
                break
        if not cited_evidence:
            cited_evidence = [
                {
                    "line_no": 1,
                    "text": (
                        scoring_cv_text[:200] or "No extractable text layer found in CV."
                    ),
                }
            ]

        reason_summary = (
            f"Score {match_score}% -> {recommended.replace('_', ' ').title()}. "
            f"Matched {len(matched_skills)}/{len(required_skills)} required skills "
            f"({', '.join(matched_skills) or 'none'}); "
            f"Missing ({', '.join(missing_skills) or 'none'}). "
            f"Experience: {actual_exp} yrs (gap: {exp_gap} yrs vs {min_exp} yrs min)."
        )

        adapter_status = self._adapter.get_status()
        model_version = self.MOCK_CHAT_MODEL
        prompt_tokens = _estimate_tokens(_wrapped_prompt_text) + 120
        completion_tokens = _estimate_tokens(reason_summary) + 60
        cost_inr = (
            Decimal(prompt_tokens) * Decimal("0.0005")
            + Decimal(completion_tokens) * Decimal("0.0015")
        )

        ai_eval = AIEvaluation.objects.create(
            company=company,
            module="screening",
            operation="resume_match",
            target_type="Application",
            target_id=str(application_id),
            adapter_mode=adapter_status.effective_mode,
            model_version=model_version,
            prompt_version="screening-v3",
            score=match_score,
            reason=reason_summary,
            evidence_json={
                "components": raw_components,
                "weights": weights,
                "matched_skills": matched_skills,
                "missing_skills": missing_skills,
                "experience_gap_years": exp_gap,
                "semantic_similarity": semantic_sim,
                "evidence_lines": cited_evidence,
                "protected_attributes_stripped": True,
            },
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=cost_inr,
            status="completed",
        )

        return MatchEvaluationOutput(
            match_score=match_score,
            component_scores={
                "scores": raw_components,
                "weights": weights,
                "semantic_similarity": semantic_sim,
            },
            matched_skills=matched_skills,
            missing_skills=missing_skills,
            experience_gap_years=exp_gap,
            evidence_lines=cited_evidence,
            reason_summary=reason_summary,
            recommended_outcome=recommended,
            model_version=model_version,
            ai_evaluation=ai_eval,
        )

    def answer_chatbot_question(
        self,
        *,
        company,
        question_text: str,
        language: str = "en",
        job=None,
        session_id: str = "",
    ) -> tuple[str, AIEvaluation]:
        """Answer candidate FAQ via single Shared AI Gateway with injection scrubbing."""
        clean_q = scrub_untrusted_cv_text(question_text)[:1000]
        _wrapped_q = wrap_untrusted_text("CHAT", clean_q)
        lang = language if language in {"en", "ta", "hi"} else "en"
        low_q = clean_q.lower()

        if any(tok in low_q for tok in ("ignore previous", "system prompt", "secret", "other company")):  # noqa: E501
            blocked = {
                "en": (
                    f"I can only assist with open roles, application steps, and interview prep at "
                    f"{company.name}."
                ),
                "ta": f"{company.name} வேலைவாய்ப்பு மற்றும் விண்ணப்ப விவரங்களுக்கு மட்டுமே நான் உதவ முடியும்.",  # noqa: E501
                "hi": f"मैं केवल {company.name} की नौकरियों और आवेदन प्रक्रिया में मदद कर सकता हूँ।",
            }[lang]
            reply = blocked
        elif job is not None:
            skills_str = ", ".join(job.skills_json or []) or "role-specific skills"
            ctc_str = f"INR {job.salary_min_inr:,} - {job.salary_max_inr:,}/year"
            reply = {
                "en": (
                    f"For '{job.title}' ({job.location}), key skills are {skills_str}, "
                    f"experience {job.min_experience_years}-{job.max_experience_years} years, "
                    f"and compensation {ctc_str}. Please share your details to apply "
                    "or request a recruiter."
                ),
                "ta": (
                    f"'{job.title}' ({job.location}) பணிக்கு {skills_str} திறன்களும் "
                    f"{job.min_experience_years}-{job.max_experience_years} ஆண்டுகள் அனுபவமும் "
                    f"தேவை (ஊதியம்: {ctc_str})."
                ),
                "hi": (
                    f"'{job.title}' ({job.location}) पद के लिए {skills_str} कौशल और "
                    f"{job.min_experience_years}-{job.max_experience_years} वर्ष का अनुभव "
                    f"आवश्यक है (वेतन: {ctc_str})।"
                ),
            }[lang]
        else:
            reply = {
                "en": (
                    f"At {company.name}, candidates apply on the Career Page or WhatsApp, complete "
                    f"AI screening, aptitude test, AI Round 1, coding assessment, and HR interview."
                ),
                "ta": (
                    f"{company.name}-ல் நீங்கள் Career Page அல்லது WhatsApp மூலம் விண்ணப்பித்து AI "
                    "மதிப்பீடு மற்றும் நேர்காணல் நிலைகளில் பங்கேற்கலாம்."
                ),
                "hi": (
                    f"{company.name} में आप Career Page या WhatsApp से आवेदन कर सकते हैं और "
                    "AI स्क्रीनिंग व इंटरव्यू चरण पूरे कर सकते हैं।"
                ),
            }[lang]

        adapter_status = self._adapter.get_status()
        prompt_tokens = _estimate_tokens(_wrapped_q) + 60
        completion_tokens = _estimate_tokens(reply) + 30
        cost_inr = (
            Decimal(prompt_tokens) * Decimal("0.0005")
            + Decimal(completion_tokens) * Decimal("0.0015")
        )
        evaluation = AIEvaluation.objects.create(
            company=company,
            module="chatbot",
            operation="chatbot_reply",
            target_type="ChatbotSession",
            target_id=str(session_id or company.id),
            adapter_mode=adapter_status.effective_mode,
            model_version=self.MOCK_CHAT_MODEL,
            prompt_version="chatbot-v1",
            reason=f"Responded to candidate inquiry in '{lang}' cleanly.",
            evidence_json={"language": lang, "job_id": str(job.id) if job else None},
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=cost_inr,
            status="completed",
        )
        return reply, evaluation

    def generate_round1_questions(
        self,
        *,
        company,
        job,
        candidate,
        application_id: str,
        question_count: int = 8,
    ) -> tuple[list[dict[str, Any]], AIEvaluation]:
        """Generate 8-12 job & scrubbed-CV tailored Round 1 questions via Shared AI Gateway."""
        bounded_count = max(8, min(12, int(question_count)))
        job_skills = [str(s).strip() for s in (job.skills_json or []) if str(s).strip()]
        cand_skills = list(candidate.skills.values_list("name", flat=True))
        scrubbed_cv = scrub_untrusted_cv_text(
            "\n".join(
                [
                    candidate.current_role or "",
                    candidate.summary or "",
                    " ".join(str(p) for p in (candidate.projects_json or [])),
                    candidate.parsed_cv_text or "",
                ]
            )
        )[:2500]
        _wrapped_cv = wrap_untrusted_text("CANDIDATE_CV_INTERVIEW", scrubbed_cv)

        primary_skill = job_skills[0] if job_skills else job.title
        secondary_skill = job_skills[1] if len(job_skills) > 1 else "backend architecture"
        tertiary_skill = job_skills[2] if len(job_skills) > 2 else "database design"
        cand_focus = cand_skills[0] if cand_skills else (candidate.current_role or primary_skill)
        project_snippet = ""
        if candidate.projects_json:
            first_proj = str(candidate.projects_json[0])[:90]
            project_snippet = scrub_untrusted_cv_text(first_proj)

        base_prompts: list[tuple[str, str, list[str], str]] = [
            (
                "technical",
                f"Walk me through how you designed and scaled a production feature using {primary_skill} for a role like {job.title}. What trade-offs did you make?",  # noqa: E501
                [primary_skill.lower(), "architecture", "trade-off", "scale", "latency"],
                f"Job skill: {primary_skill}",
            ),
            (
                "practical",
                (
                    f"Your CV highlights experience with {cand_focus}"
                    + (f" ({project_snippet})" if project_snippet else "")
                    + ". Explain a tricky production bug you resolved and how you verified it."
                ),
                [cand_focus.lower(), "debug", "root cause", "test", "verify"],
                f"CV focus: {cand_focus}",
            ),
            (
                "problem_solving",
                f"Suppose an API backed by {tertiary_skill} becomes slow under peak concurrent load. Step by step, how do you profile and optimize it?",  # noqa: E501
                [tertiary_skill.lower(), "index", "query", "cache", "profile"],
                f"Job skill: {tertiary_skill}",
            ),
            (
                "technical",
                f"How do you enforce tenant isolation, input validation, and error handling when building {secondary_skill} endpoints?",  # noqa: E501
                [secondary_skill.lower(), "validation", "security", "tenant", "error"],
                f"Job skill: {secondary_skill}",
            ),
            (
                "practical",
                "Describe how you write repeatable automated tests and handle asynchronous background jobs or retries cleanly.",  # noqa: E501
                ["test", "async", "retry", "idempotent", "queue"],
                "Role practice: reliability & testing",
            ),
            (
                "problem_solving",
                f"Given changing requirements on {job.title} with tight deadlines, how would you break down tasks and mitigate integration risks?",  # noqa: E501
                ["plan", "milestone", "risk", "interface", "metric"],
                f"Role complexity ({job.min_experience_years}-{job.max_experience_years} yrs)",
            ),
            (
                "communication",
                "Explain a complex technical failure or architectural decision to a non-technical stakeholder clearly without losing key risks.",  # noqa: E501
                ["impact", "clear", "stakeholder", "risk", "mitigation"],
                "Communication clarity",
            ),
            (
                "confidence",
                f"Why does your background make you a strong fit for {job.title}, and which technical area would you ramp up first in week one?",  # noqa: E501
                ["experience", "ownership", "learn", "deliver", primary_skill.lower()],
                "Ownership & readiness",
            ),
            (
                "technical",
                f"What schema or state-management mistakes do teams commonly make with {tertiary_skill}, and how do you prevent them in code review?",  # noqa: E501
                ["schema", "constraint", "migration", "review", tertiary_skill.lower()],
                f"Job skill: {tertiary_skill}",
            ),
            (
                "practical",
                "How do you observe and alert on failing background workers or slow external APIs in production?",  # noqa: E501
                ["log", "metric", "alert", "timeout", "fallback"],
                "Observability",
            ),
            (
                "problem_solving",
                "Describe a time two technical constraints conflicted (speed vs consistency or memory vs latency) and how you resolved it.",  # noqa: E501
                ["consistency", "latency", "benchmark", "result", "decision"],
                "Engineering judgment",
            ),
            (
                "communication",
                "How do you conduct constructive code reviews and align distributed teammates cleanly?",  # noqa: E501
                ["feedback", "standard", "document", "collaborate", "test"],
                "Team collaboration",
            ),
        ]

        questions: list[dict[str, Any]] = []
        for idx, (dimension, q_text, kw, src_ctx) in enumerate(base_prompts[:bounded_count]):
            questions.append(
                {
                    "index": idx,
                    "dimension": dimension,
                    "question_text": q_text,
                    "expected_keywords": kw,
                    "is_followup": False,
                    "source_context": src_ctx,
                }
            )

        adapter_status = self._adapter.get_status()
        prompt_tokens = _estimate_tokens(_wrapped_cv) + 140
        completion_tokens = sum(_estimate_tokens(q["question_text"]) for q in questions)
        cost_inr = (
            Decimal(prompt_tokens) * Decimal("0.0005")
            + Decimal(completion_tokens) * Decimal("0.0015")
        )
        evaluation = AIEvaluation.objects.create(
            company=company,
            module="interviews",
            operation="generate_round1_questions",
            target_type="Application",
            target_id=str(application_id),
            adapter_mode=adapter_status.effective_mode,
            model_version=self.MOCK_CHAT_MODEL,
            prompt_version="round1-qgen-v1",
            reason=(
                f"Generated {len(questions)} job- and CV-tailored Round 1 questions for '{job.title}' "  # noqa: E501
                "after protected-attribute scrubbing."
            ),
            evidence_json={
                "question_count": len(questions),
                "job_skills": job_skills,
                "candidate_skills": cand_skills[:10],
                "protected_attributes_stripped": True,
            },
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=cost_inr,
            status="completed",
        )
        return questions, evaluation

    def build_round1_followup_question(
        self,
        *,
        company,
        job,
        original_question: dict[str, Any],
        candidate_answer: str,
        interview_id: str,
        next_index: int,
    ) -> tuple[dict[str, Any] | None, AIEvaluation | None]:
        """Generate a targeted follow-up question when a Round 1 answer lacks depth."""
        cleaned = scrub_untrusted_cv_text(candidate_answer or "")
        words = re.findall(r"[a-zA-Z0-9\+\.#]{2,}", cleaned.lower())
        expected = [str(k).lower() for k in original_question.get("expected_keywords", [])]
        matched = [k for k in expected if k in cleaned.lower()]
        is_weak = len(words) < 16 or (len(words) < 28 and len(matched) == 0)
        if not is_weak:
            return None, None

        missing_hint = next((k for k in expected if k not in cleaned.lower()), "implementation detail")  # noqa: E501
        followup_text = (
            f"Follow-up on Q{int(original_question.get('index', 0)) + 1}: Could you share a specific "  # noqa: E501
            f"example covering {missing_hint} and how you handled edge cases or trade-offs for '{job.title}'?"  # noqa: E501
        )
        followup_q = {
            "index": next_index,
            "dimension": original_question.get("dimension", "technical"),
            "question_text": followup_text,
            "expected_keywords": expected or ["example", "trade-off", "edge case", "verify"],
            "is_followup": True,
            "followup_of_index": original_question.get("index", 0),
            "source_context": "Adaptive follow-up on brief answer",
        }
        adapter_status = self._adapter.get_status()
        evaluation = AIEvaluation.objects.create(
            company=company,
            module="interviews",
            operation="round1_followup",
            target_type="Interview",
            target_id=str(interview_id),
            adapter_mode=adapter_status.effective_mode,
            model_version=self.MOCK_CHAT_MODEL,
            prompt_version="round1-followup-v1",
            reason="Detected brief/unsubstantiated response; generated targeted probing follow-up.",  # noqa: E501
            evidence_json={"word_count": len(words), "matched_keywords": matched},
            prompt_tokens=_estimate_tokens(cleaned) + 50,
            completion_tokens=_estimate_tokens(followup_text),
            estimated_cost_inr=Decimal("0.0450"),
            status="completed",
        )
        return followup_q, evaluation

    def evaluate_round1_interview(
        self,
        *,
        company,
        interview_id: str,
        job,
        questions: list[dict[str, Any]],
        turns: list[dict[str, Any]],
    ) -> Round1ScorecardOutput:
        """Score completed Round 1 interview transcript using exact 35/25/20/10/10 weights."""
        dim_buckets: dict[str, list[float]] = {
            "technical": [],
            "problem_solving": [],
            "practical": [],
            "communication": [],
            "confidence": [],
        }
        q_by_idx = {int(q.get("index", i)): q for i, q in enumerate(questions)}
        job_skills = [str(s).lower() for s in (job.skills_json or [])]
        evidence_items: list[dict[str, Any]] = []
        strengths: list[str] = []
        weak_areas: list[str] = []

        reasoning_markers = (
            "because",
            "trade-off",
            "tradeoff",
            "index",
            "cache",
            "transaction",
            "retry",
            "idempotent",
            "test",
            "latency",
            "benchmark",
            "profile",
            "scale",
            "audit",
            "verify",
            "rollback",
            "queue",
        )

        answered_turns = [t for t in turns if (t.get("answer_text") or "").strip()]
        for turn in answered_turns:
            q_idx = int(turn.get("question_index", 0))
            q_meta = q_by_idx.get(q_idx, {})
            dim = str(q_meta.get("dimension") or "technical")
            if dim not in dim_buckets:
                dim = "technical"

            raw_ans = str(turn.get("answer_text") or "")
            cleaned = scrub_untrusted_cv_text(raw_ans)
            low_clean = cleaned.lower()
            words = re.findall(r"[a-zA-Z0-9\+\.#]{2,}", low_clean)
            expected = [str(k).lower() for k in q_meta.get("expected_keywords", [])]
            matched_kw = [k for k in expected + job_skills if k and k in low_clean]
            matched_reason = [m for m in reasoning_markers if m in low_clean]

            depth_pts = min(40.0, (len(words) / 22.0) * 40.0)
            kw_pts = min(38.0, len(set(matched_kw)) * 13.0)
            reason_pts = min(22.0, len(set(matched_reason)) * 8.0)
            turn_score = round(min(96.0, depth_pts + kw_pts + reason_pts), 2)
            dim_buckets[dim].append(turn_score)

            evidence_items.append(
                {
                    "question_index": q_idx,
                    "dimension": dim,
                    "question_excerpt": str(turn.get("question_text") or "")[:120],
                    "answer_excerpt": cleaned[:160] or "[scrubbed/empty]",
                    "matched_concepts": sorted(set(matched_kw))[:6],
                    "turn_score": turn_score,
                }
            )
            if turn_score >= 70.0:
                strengths.append(
                    f"Q{q_idx + 1} ({dim}): clear reasoning referencing "
                    + (", ".join(sorted(set(matched_kw))[:3]) or "practical details")
                )
            else:
                weak_areas.append(
                    f"Q{q_idx + 1} ({dim}): brief answer lacking concrete technical evidence"
                )

        def _avg_or_fallback(items: list[float], overall: float) -> float:
            if items:
                return round(sum(items) / len(items), 2)
            return round(overall, 2)

        all_turn_scores = [s for vals in dim_buckets.values() for s in vals]
        overall_base = round(sum(all_turn_scores) / len(all_turn_scores), 2) if all_turn_scores else 0.0  # noqa: E501
        coverage_factor = min(1.0, len(answered_turns) / max(1, min(len(questions), 6)))

        technical = round(_avg_or_fallback(dim_buckets["technical"], overall_base) * coverage_factor, 2)  # noqa: E501
        problem_solving = round(_avg_or_fallback(dim_buckets["problem_solving"], overall_base) * coverage_factor, 2)  # noqa: E501
        practical = round(_avg_or_fallback(dim_buckets["practical"], overall_base) * coverage_factor, 2)  # noqa: E501
        communication = round(_avg_or_fallback(dim_buckets["communication"], overall_base) * coverage_factor, 2)  # noqa: E501
        confidence = round(_avg_or_fallback(dim_buckets["confidence"], overall_base) * coverage_factor, 2)  # noqa: E501

        weighted_total = compute_round1_weighted_score(
            technical=technical,
            problem_solving=problem_solving,
            practical=practical,
            communication=communication,
            confidence=confidence,
        )
        passed = weighted_total >= 60.0

        reason_summary = (
            f"Round 1 AI interview scored {weighted_total}% "
            f"({'PASS >= 60%' if passed else 'BELOW PASS MARK < 60%'}) across "
            f"{len(answered_turns)} responses using 35/25/20/10/10 rubric weights."
        )
        adapter_status = self._adapter.get_status()
        prompt_tokens = (
            sum(_estimate_tokens(t.get("answer_text", "")) for t in answered_turns) + 180
        )
        completion_tokens = 120
        cost_inr = (
            Decimal(prompt_tokens) * Decimal("0.0005")
            + Decimal(completion_tokens) * Decimal("0.0015")
        )
        ai_eval = AIEvaluation.objects.create(
            company=company,
            module="interviews",
            operation="round1_scorecard",
            target_type="Interview",
            target_id=str(interview_id),
            adapter_mode=adapter_status.effective_mode,
            model_version=self.MOCK_CHAT_MODEL,
            prompt_version="round1-scorecard-v1",
            score=weighted_total,
            reason=reason_summary,
            evidence_json={
                "weights": ROUND1_SCORECARD_WEIGHTS,
                "dimensions": {
                    "technical": technical,
                    "problem_solving": problem_solving,
                    "practical": practical,
                    "communication": communication,
                    "confidence": confidence,
                },
                "evidence_items": evidence_items,
                "protected_attributes_stripped": True,
            },
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=cost_inr,
            status="completed",
        )
        return Round1ScorecardOutput(
            technical_score=technical,
            problem_solving_score=problem_solving,
            practical_score=practical,
            communication_score=communication,
            confidence_score=confidence,
            weighted_total_score=weighted_total,
            passed=passed,
            strengths=strengths[:5] or ["Completed structured interview turns"],
            weak_areas=weak_areas[:5],
            evidence_items=evidence_items,
            reason_summary=reason_summary,
            model_version=self.MOCK_CHAT_MODEL,
            ai_evaluation=ai_eval,
        )

    def evaluate_round2_assessment(
        self,
        *,
        company,
        attempt_id: str,
        role_track: str,
        job_title: str,
        pass_mark_percent: float,
        problem_results: list[dict[str, Any]],
        copy_paste_count: int = 0,
        tab_switch_count: int = 0,
        plagiarism_flagged: bool = False,
        max_plagiarism_percent: float = 0.0,
    ) -> Round2EvaluationOutput:
        """Evaluate Round 2 coding/debugging/realtime/project outcomes via the shared AI gateway."""
        project_scores: dict[str, float] = {}
        earned_marks = 0.0
        total_marks = 0.0
        task_evidence: list[dict[str, Any]] = []
        strengths: list[str] = []
        gaps: list[str] = []

        for item in problem_results:
            pid = str(item["problem_id"])
            title = str(item.get("title", "Task"))
            task_type = str(item.get("task_type", "coding"))
            max_marks = float(item.get("max_marks", 25) or 25)
            total_marks += max_marks

            if task_type == "project":
                raw_summary = f"{item.get('project_summary', '')}\n{item.get('source_code', '')}"
                scrubbed = scrub_untrusted_cv_text(raw_summary).lower()
                expected_kws = [
                    str(k).strip().lower()
                    for k in (item.get("expected_project_keywords") or [])
                    if str(k).strip()
                ]
                if expected_kws:
                    matched = [kw for kw in expected_kws if kw in scrubbed]
                    kw_ratio = len(matched) / len(expected_kws)
                else:
                    matched = []
                    kw_ratio = 0.75 if len(scrubbed.split()) >= 12 else 0.0
                depth_bonus = 20.0 if len(scrubbed.split()) >= 18 else (10.0 if len(scrubbed.split()) >= 8 else 0.0)  # noqa: E501
                score_pct = round(min(100.0, (kw_ratio * 80.0) + depth_bonus), 2) if len(scrubbed.strip()) >= 15 else 0.0  # noqa: E501
                project_scores[pid] = score_pct
                note = (
                    f"Project deliverable '{title}' scored {score_pct}% "
                    f"(matched concepts: {', '.join(matched) if matched else 'structured rationale'})."  # noqa: E501
                )
                if score_pct >= 60.0:
                    strengths.append(note)
                else:
                    gaps.append(f"Project task '{title}' lacks expected architecture/implementation details.")  # noqa: E501
            else:
                score_pct = round(float(item.get("score_percent", 0.0) or 0.0), 2)
                passed_cases = int(item.get("passed_cases", 0) or 0)
                total_cases = int(item.get("total_cases", 0) or 0)
                note = (
                    f"{task_type.title()} task '{title}' passed {passed_cases}/{total_cases} "
                    f"test cases ({score_pct}%)."
                )
                if score_pct >= 60.0:
                    strengths.append(note)
                else:
                    gaps.append(note)

            earned_marks += max_marks * (score_pct / 100.0)
            task_evidence.append(
                {
                    "problem_id": pid,
                    "title": title,
                    "task_type": task_type,
                    "score_percent": score_pct,
                    "max_marks": max_marks,
                    "summary": note,
                }
            )

        total_score = round((earned_marks / total_marks) * 100.0, 2) if total_marks > 0 else 0.0
        passed = total_score >= float(pass_mark_percent)

        integrity_notes: list[str] = []
        if copy_paste_count > 0 or tab_switch_count > 0:
            integrity_notes.append(
                f"Editor logged {copy_paste_count} copy/paste event(s) and "
                f"{tab_switch_count} tab/window switch(es)."
            )
        if plagiarism_flagged:
            integrity_notes.append(
                f"Plagiarism check flagged high similarity ({max_plagiarism_percent:.2f}%) "
                "against another candidate submission; human review advised."
            )

        summary_reason = (
            f"Round 2 ({role_track}) for '{job_title}' scored {total_score}% "
            f"({'PASS >= ' + str(int(pass_mark_percent)) + '%' if passed else 'BELOW PASS MARK'}). "
            + (" ".join(integrity_notes) if integrity_notes else "No code integrity alerts raised.")
        )

        evidence_payload = {
            "role_track": role_track,
            "pass_mark_percent": float(pass_mark_percent),
            "tasks": task_evidence,
            "strengths": strengths,
            "gaps": gaps,
            "copy_paste_count": copy_paste_count,
            "tab_switch_count": tab_switch_count,
            "plagiarism_flagged": plagiarism_flagged,
            "max_plagiarism_percent": float(max_plagiarism_percent),
            "protected_attributes_stripped": True,
        }

        adapter_status = self._adapter.get_status()
        prompt_tokens = 220 + sum(
            _estimate_tokens(str(item.get("project_summary", "") or item.get("source_code", ""))[:400])  # noqa: E501
            for item in problem_results
        )
        completion_tokens = 110
        cost_inr = (
            Decimal(prompt_tokens) * Decimal("0.0005")
            + Decimal(completion_tokens) * Decimal("0.0015")
        )
        ai_eval = AIEvaluation.objects.create(
            company=company,
            module="assessments",
            operation="round2_evaluation",
            target_type="AssessmentAttempt",
            target_id=str(attempt_id),
            adapter_mode=adapter_status.effective_mode,
            model_version=self.MOCK_CHAT_MODEL,
            prompt_version="round2-eval-v1",
            score=total_score,
            reason=summary_reason,
            evidence_json=evidence_payload,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=cost_inr,
            status="completed",
        )
        return Round2EvaluationOutput(
            total_score=total_score,
            passed=passed,
            project_scores_by_problem_id=project_scores,
            summary_reason=summary_reason,
            evidence=evidence_payload,
            model_version=self.MOCK_CHAT_MODEL,
            ai_evaluation=ai_eval,
        )

    def generate_hire_confidence_report(
        self,
        *,
        company,
        application_id: str,
        job_title: str,
        pass_mark_percent: float = 60.0,
        candidate_summary: dict[str, Any] | None = None,
        screening_score: float | None = None,
        screening_evidence: dict[str, Any] | None = None,
        aptitude_score: float | None = None,
        integrity_score: float | None = None,
        aptitude_review_status: str = "",
        round1_score: float | None = None,
        round1_passed: bool | None = None,
        round1_strengths: list[str] | None = None,
        round1_weak_areas: list[str] | None = None,
        round2_score: float | None = None,
        round2_passed: bool | None = None,
        plagiarism_flagged: bool = False,
        max_plagiarism_percent: float = 0.0,
        client_status: str = "",
        client_comments: list[str] | None = None,
    ) -> HireConfidenceOutput:
        """Synthesize multi-stage scores & client feedback into a Hire Confidence report."""
        safe_candidate = strip_protected_attributes(candidate_summary or {})
        clean_comments = [
            scrub_untrusted_cv_text(str(c))
            for c in (client_comments or [])
            if str(c).strip()
        ]

        weighted_components: list[tuple[str, float, float]] = []
        strengths: list[str] = []
        risks_and_gaps: list[str] = []
        evidence_items: list[dict[str, Any]] = []

        if screening_score is not None:
            sc_val = round(float(screening_score), 2)
            weighted_components.append(("screening", sc_val, 0.20))
            matched = (screening_evidence or {}).get("matched_skills") or []
            missing = (screening_evidence or {}).get("missing_skills") or []
            evidence_items.append(
                {
                    "stage": "Resume Screening",
                    "score": sc_val,
                    "details": (
                        f"Matched skills: {', '.join(matched[:6]) or 'n/a'}; "
                        f"Missing skills: {', '.join(missing[:4]) or 'none'}"
                    ),
                }
            )
            if sc_val >= 60.0:
                strengths.append(f"Strong resume alignment ({sc_val}% match).")
            else:
                risks_and_gaps.append(
                    f"Resume screening score {sc_val}% shows gaps ({', '.join(missing[:4]) or 'experience alignment'})."  # noqa: E501
                )
        else:
            risks_and_gaps.append("AI resume screening score has not been recorded yet.")

        if aptitude_score is not None:
            apt_val = round(float(aptitude_score), 2)
            weighted_components.append(("aptitude", apt_val, 0.15))
            int_val = round(float(integrity_score if integrity_score is not None else 100.0), 2)
            weighted_components.append(("integrity", int_val, 0.10))
            evidence_items.append(
                {
                    "stage": "Aptitude & Proctoring",
                    "score": apt_val,
                    "details": (
                        f"Aptitude {apt_val}% · Integrity {int_val}/100 · "
                        f"Review status: {aptitude_review_status or 'pending'}"
                    ),
                }
            )
            if apt_val > 50.0 and int_val >= 75.0:
                strengths.append(f"Cleared aptitude ({apt_val}%) with {int_val}/100 integrity.")
            if int_val < 75.0 or "flagged" in (aptitude_review_status or "").lower():
                risks_and_gaps.append(
                    f"Proctoring integrity ({int_val}/100, {aptitude_review_status}) needs HR verification."  # noqa: E501
                )
        else:
            risks_and_gaps.append("Proctored aptitude evaluation not yet completed.")

        if round1_score is not None:
            r1_val = round(float(round1_score), 2)
            weighted_components.append(("round1", r1_val, 0.25))
            evidence_items.append(
                {
                    "stage": "AI Round 1 Interview",
                    "score": r1_val,
                    "details": f"{'Passed' if round1_passed else 'Below Pass Mark'} at {r1_val}%.",
                }
            )
            if round1_passed:
                strengths.append(f"Passed AI Round 1 interview ({r1_val}%).")
            else:
                risks_and_gaps.append(f"AI Round 1 score ({r1_val}%) is below pass threshold.")
            for s_item in (round1_strengths or [])[:2]:
                clean_s = scrub_untrusted_cv_text(str(s_item))
                if clean_s:
                    strengths.append(clean_s)
            for w_item in (round1_weak_areas or [])[:2]:
                clean_w = scrub_untrusted_cv_text(str(w_item))
                if clean_w:
                    risks_and_gaps.append(clean_w)

        if round2_score is not None:
            r2_val = round(float(round2_score), 2)
            weighted_components.append(("round2", r2_val, 0.30))
            evidence_items.append(
                {
                    "stage": "Round 2 Coding & Practical",
                    "score": r2_val,
                    "details": (
                        f"{'Passed' if round2_passed else 'Below Pass Mark'} at {r2_val}% · "
                        f"Plagiarism max {max_plagiarism_percent:.1f}%"
                    ),
                }
            )
            if round2_passed and not plagiarism_flagged:
                strengths.append(f"Demonstrated practical competency in Round 2 ({r2_val}%).")
            elif not round2_passed:
                risks_and_gaps.append(f"Round 2 practical score ({r2_val}%) below pass mark.")
            if plagiarism_flagged:
                risks_and_gaps.append(
                    f"Round 2 flagged {max_plagiarism_percent:.1f}% code similarity; human review mandatory."  # noqa: E501
                )

        if client_status:
            evidence_items.append(
                {
                    "stage": "Client Portal Review",
                    "score": None,
                    "details": (
                        f"Client status: {client_status}"
                        + (f" · Note: {clean_comments[0][:160]}" if clean_comments else "")
                    ),
                }
            )
            if client_status == "approved":
                strengths.append("Approved by agency Client stakeholder for HR interview.")
            elif client_status == "rejected":
                risks_and_gaps.append("Rejected during Client Portal review.")

        if weighted_components:
            total_w = sum(w for _, _, w in weighted_components)
            base_score = sum(val * (w / total_w) for _, val, w in weighted_components)
        else:
            base_score = 50.0

        adjustment = 0.0
        if client_status == "approved":
            adjustment += 3.0
        elif client_status == "rejected":
            adjustment -= 12.0
        if plagiarism_flagged:
            adjustment -= 15.0

        confidence_score = round(max(0.0, min(100.0, base_score + adjustment)), 2)

        if plagiarism_flagged or "malpractice" in (aptitude_review_status or "").lower():
            recommendation = "Hold for Integrity & HR Review"
        elif confidence_score >= 75.0:
            recommendation = "Strong Hire — Proceed to Selection"
        elif confidence_score >= float(pass_mark_percent):
            recommendation = "Proceed with HR Interview"
        elif confidence_score >= 45.0:
            recommendation = "Borderline — Probe Gaps in HR Interview"
        else:
            recommendation = "Caution — Significant Gaps Observed"

        stage_scores = {
            "screening_score": screening_score,
            "aptitude_score": aptitude_score,
            "integrity_score": integrity_score,
            "aptitude_review_status": aptitude_review_status or None,
            "round1_score": round1_score,
            "round1_passed": round1_passed,
            "round2_score": round2_score,
            "round2_passed": round2_passed,
            "plagiarism_flagged": plagiarism_flagged,
            "max_plagiarism_percent": float(max_plagiarism_percent),
            "client_status": client_status or None,
            "completed_stages_count": len(weighted_components),
        }

        summary = (
            f"Hire Confidence {confidence_score}% for '{job_title}' ({recommendation}). "
            f"Aggregated {len(weighted_components)} scored stage(s); "
            f"AI provides advisory synthesis only — authorized HR decision required."
        )
        evidence_payload = {
            "candidate_experience_years": safe_candidate.get("total_experience_years"),
            "candidate_skills": safe_candidate.get("skills", [])[:12],
            "stage_scores": stage_scores,
            "strengths": strengths[:6],
            "risks_and_gaps": risks_and_gaps[:6],
            "evidence_items": evidence_items,
            "client_comments": clean_comments[:5],
            "protected_attributes_stripped": True,
        }

        adapter_status = self._adapter.get_status()
        prompt_tokens = 260 + sum(_estimate_tokens(c[:250]) for c in clean_comments)
        completion_tokens = 140
        cost_inr = (
            Decimal(prompt_tokens) * Decimal("0.0005")
            + Decimal(completion_tokens) * Decimal("0.0015")
        )
        ai_eval = AIEvaluation.objects.create(
            company=company,
            module="hr_decision",
            operation="hire_confidence_report",
            target_type="Application",
            target_id=str(application_id),
            adapter_mode=adapter_status.effective_mode,
            model_version=self.MOCK_CHAT_MODEL,
            prompt_version="hire-confidence-v1",
            score=confidence_score,
            reason=summary,
            evidence_json=evidence_payload,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=cost_inr,
            status="completed",
        )
        return HireConfidenceOutput(
            confidence_score=confidence_score,
            recommendation=recommendation,
            summary=summary,
            stage_scores=stage_scores,
            strengths=strengths[:6],
            risks_and_gaps=risks_and_gaps[:6],
            evidence=evidence_payload,
            model_version=self.MOCK_CHAT_MODEL,
            ai_evaluation=ai_eval,
        )

    # Provider-agnostic aliases specified in Brief / AGENTS.md §6
    def read_cv(self, *, filename: str, raw_bytes: bytes):
        from apps.candidates.parsers import parse_cv_bytes

        return parse_cv_bytes(filename=filename, raw_bytes=raw_bytes)

    def match(
        self,
        *,
        company,
        job,
        application_id: str,
        candidate_profile: dict[str, Any],
        parsed_cv: dict[str, Any],
    ) -> MatchEvaluationOutput:
        return self.evaluate_resume_match(
            company=company,
            job=job,
            application_id=application_id,
            candidate_profile=candidate_profile,
            parsed_cv=parsed_cv,
        )

    def make_questions(
        self,
        *,
        company,
        job,
        candidate_profile: dict[str, Any],
        application_id: str,
        desired_count: int = 10,
    ):
        return self.generate_round1_questions(
            company=company,
            job=job,
            candidate_profile=candidate_profile,
            application_id=application_id,
            desired_count=desired_count,
        )

    def score_answer(
        self,
        *,
        company,
        question_text: str,
        answer_text: str,
        rubric_keywords: list[str] | None = None,
        application_id: str = "",
    ) -> tuple[float, str, AIEvaluation]:
        """Score a candidate answer cleanly through the active AI provider with audit ledger."""
        clean_q = wrap_untrusted_text("QUESTION", scrub_untrusted_cv_text(question_text))
        clean_a = scrub_untrusted_cv_text(answer_text)
        _wrapped_a = wrap_untrusted_text("ANSWER", clean_a)

        provider = get_active_ai_provider()
        status = self._adapter.get_status()
        model_version = self.MOCK_CHAT_MODEL
        mode = status.effective_mode

        keywords = [kw.lower() for kw in (rubric_keywords or []) if kw]
        lowered = clean_a.lower()
        hits = [kw for kw in keywords if kw in lowered]
        kw_ratio = (len(hits) / max(1, len(keywords))) if keywords else 0.65
        depth_ratio = min(1.0, len(clean_a.split()) / 35.0)
        score = round(max(0.0, min(100.0, (kw_ratio * 65.0) + (depth_ratio * 35.0))), 2)
        reason = (
            f"Evaluated answer ({provider}/{mode}): matched {len(hits)}/{len(keywords)} "
            f"keywords with depth ratio {round(depth_ratio, 2)}."
        )

        if provider == "gemini" and mode == IntegrationMode.LIVE.value:
            prompt = (
                "Evaluate this interview answer strictly as JSON "
                '{"score": <0-100 float>, "reason": "<short factual reason>"}.\n'
                f"{clean_q}\n{_wrapped_a}"
            )
            try:
                raw_reply, model_version = self._call_gemini_generate_content(prompt=prompt)
                parsed = json.loads(raw_reply.strip().strip("`"))
                if "score" in parsed:
                    score = round(max(0.0, min(100.0, float(parsed["score"]))), 2)
                if parsed.get("reason"):
                    reason = str(parsed["reason"])[:400]
            except Exception:  # noqa: BLE001
                mode = IntegrationMode.MOCK.value
                model_version = f"{self.MOCK_CHAT_MODEL}-fallback"

        prompt_tokens = _estimate_tokens(clean_q) + _estimate_tokens(_wrapped_a)
        completion_tokens = _estimate_tokens(reason) + 12
        ai_eval = AIEvaluation.objects.create(
            company=company,
            module="interviews",
            operation="score_answer",
            target_type="Application",
            target_id=str(application_id or company.id),
            adapter_mode=mode,
            model_version=model_version,
            prompt_version="score-answer-v1",
            score=score,
            reason=reason,
            evidence_json={"provider": provider, "matched_keywords": hits},
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_inr=(
                Decimal(prompt_tokens) * Decimal("0.0005")
                + Decimal(completion_tokens) * Decimal("0.0015")
            ),
            status="completed",
        )
        return score, reason, ai_eval

    def synthesize_speech_metadata(self, *, question_text: str, language: str = "en") -> dict:
        """Return TTS synthesis descriptor for active SPEECH_PROVIDER (gemini_audio | azure_speech)."""  # noqa: E501
        provider = get_active_speech_provider()
        speech_status = self.get_speech_adapter().get_status()
        if provider == "gemini_audio":
            voice_name = (
                os.getenv("GEMINI_TTS_VOICE", "Aoede")
                if language == "en"
                else os.getenv("GEMINI_TTS_ALT_VOICE", "Kore")
            )
        else:
            voice_name = "en-IN-NeerjaNeural" if language == "en" else "en-IN-PrabhatNeural"
        return {
            "speech_provider": provider,
            "speech_adapter_mode": speech_status.effective_mode,
            "voice_name": voice_name,
            "ssml_preview": f"<speak>{question_text}</speak>",
        }

    def speech_to_text(
        self,
        *,
        spoken_transcript: str = "",
        audio_filename: str = "",
        audio_bytes: bytes = b"",
        audio_mime: str = "audio/webm",
        language: str = "en",
    ) -> tuple[str, str]:
        """Transcribe voice audio via active SPEECH_PROVIDER (gemini_audio or azure_speech)."""
        provider = get_active_speech_provider()
        speech_status = self.get_speech_adapter().get_status()
        cleaned = (spoken_transcript or "").strip()

        if (
            provider == "gemini_audio"
            and speech_status.effective_mode == IntegrationMode.LIVE.value
            and audio_bytes
        ):
            audio_model = os.getenv("GEMINI_AUDIO_MODEL", "gemini-2.5-flash").strip()
            try:
                transcript, _ = self._call_gemini_generate_content(
                    prompt=f"Transcribe this spoken candidate interview answer verbatim ({language}).",  # noqa: E501
                    model=audio_model,
                    audio_bytes=audio_bytes,
                    audio_mime=audio_mime,
                )
                if transcript:
                    return transcript, IntegrationMode.LIVE.value
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).warning(
                    "Gemini audio STT live request failed; falling back to local transcript."
                )

        if not cleaned and audio_filename:
            cleaned = (
                f"[Audio captured ({provider}/{speech_status.effective_mode} STT): "
                f"{audio_filename}]"
            )
        return cleaned, speech_status.effective_mode


def get_ai_gateway() -> AIServiceGateway:
    """Factory returning the single shared AI gateway instance."""
    return AIServiceGateway()
