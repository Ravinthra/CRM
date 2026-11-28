"""Single Shared AI Gateway (Brief Sections 3, 6.5 & 7.1).

All LLM inference, resume matching, and embeddings MUST pass through this module.
Feature modules must never instantiate Azure OpenAI clients directly.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from apps.ai_gateway.models import AIEvaluation
from apps.core.adapters import AzureOpenAIAdapter, IntegrationMode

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


class AIServiceGateway:
    """Centralized AI Gateway handling embeddings, CV match scoring, fairness & cost tracking."""

    MOCK_CHAT_MODEL = "mock-gpt4o-mini-2026-v1"
    MOCK_EMBED_MODEL = "mock-text-embedding-3-small-v1"

    def __init__(self) -> None:
        self._adapter = AzureOpenAIAdapter()

    def get_health(self) -> AIGatewayHealth:
        status = self._adapter.get_status()
        return AIGatewayHealth(
            effective_mode=status.effective_mode,
            shared_gateway_enforced=True,
            protected_attributes_filtered=tuple(sorted(PROTECTED_ATTRIBUTES)),
        )

    def ensure_ready_for_live_call(self) -> None:
        status = self._adapter.get_status()
        if status.effective_mode != IntegrationMode.LIVE.value:
            raise RuntimeError(
                "Azure OpenAI is not in live mode; live AI inference cannot run without "
                "credentials."
            )

    def _call_azure_embedding_if_live(self, clean_text: str) -> tuple[list[float], str, str, int]:
        adapter_status = self._adapter.get_status()
        prompt_tokens = _estimate_tokens(clean_text)
        if adapter_status.effective_mode != IntegrationMode.LIVE.value:
            return (
                _deterministic_embedding(clean_text),
                adapter_status.effective_mode,
                self.MOCK_EMBED_MODEL,
                prompt_tokens,
            )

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
            # Fail safe to deterministic fallback while explicitly recording fallback version
            return (
                _deterministic_embedding(clean_text),
                IntegrationMode.MOCK.value,
                f"{self.MOCK_EMBED_MODEL}-fallback",
                prompt_tokens,
            )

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


def get_ai_gateway() -> AIServiceGateway:
    """Factory returning the single shared AI gateway instance."""
    return AIServiceGateway()
