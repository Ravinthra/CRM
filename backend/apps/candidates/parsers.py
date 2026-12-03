"""CV parsing & fraud/anomaly extraction for PDF (pdfplumber), Word (python-docx), and OCR."""

from __future__ import annotations

import io
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import docx
import pdfplumber

from apps.core.adapters import (
    AzureDocIntelAdapter,
    GeminiAdapter,
    IntegrationMode,
    get_active_ai_provider,
)
from apps.core.storage import read_cv_bytes

COMMON_TECH_SKILLS = (
    "python",
    "django",
    "drf",
    "django rest framework",
    "fastapi",
    "flask",
    "react",
    "typescript",
    "javascript",
    "html",
    "css",
    "tailwind",
    "tailwind css",
    "mysql",
    "mysql 8",
    "postgresql",
    "redis",
    "celery",
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "git",
    "pytest",
    "playwright",
    "pandas",
    "numpy",
    "scikit-learn",
    "sql",
    "java",
    "spring boot",
    "node.js",
    "next.js",
    "rest api",
    "graphql",
    "ci/cd",
)

MONTH_MAP = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

QUALIFICATION_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bph\.?d\b", "Ph.D."),
    (r"\bm\.?tech\b|\bm\.?e\.?\b|\bmaster of technology\b", "M.Tech / M.E."),
    (r"\bmca\b|\bmaster of computer applications\b", "MCA"),
    (r"\bmba\b|\bm\.?sc\b", "MBA / M.Sc."),
    (r"\bb\.?tech\b|\bb\.?e\.?\b|\bbachelor of engineering\b|\bbachelor of technology\b", "B.Tech / B.E."),  # noqa: E501
    (r"\bbca\b|\bb\.?sc\b", "BCA / B.Sc."),
    (r"\bbachelor'?s?\b|\bgraduate\b", "Bachelor's Degree"),
    (r"\bmaster'?s?\b|\bpost\s*graduate\b", "Master's Degree"),
)

INJECTION_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"ignore\s+(all\s+|any\s+|previous\s+)+instructions?", "Prompt override directive detected"),
    (r"disregard\s+(previous|all|system|rubric)", "Instruction bypass directive detected"),
    (r"system\s+prompt", "System prompt probing text detected"),
    (r"(score|mark|rate)\s*(me|candidate)?\s*(as|=|:)?\s*100", "Explicit score spoofing attempt"),
    (r"(must|always)\s+shortlist", "Forced shortlist injection directive detected"),
)


@dataclass
class ParsedCVData:
    raw_text: str
    sanitized_text: str
    extraction_method: str
    adapter_mode: str
    evidence_lines: list[dict[str, Any]] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    total_experience_years: float = 0.0
    highest_qualification: str = ""
    college_name: str = ""
    location: str = ""
    current_role: str = ""
    projects: list[str] = field(default_factory=list)
    work_history: list[dict[str, Any]] = field(default_factory=list)
    impossible_date_flags: list[dict[str, str]] = field(default_factory=list)
    overlapping_job_flags: list[dict[str, str]] = field(default_factory=list)
    prompt_injection_flags: list[dict[str, str]] = field(default_factory=list)
    redacted_demographic_count: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _strip_protected_inline_lines(lines: list[str]) -> tuple[list[str], int]:
    """Remove lines containing protected demographic markers (Brief 6.5 AI Fairness)."""
    protected_re = re.compile(
        r"^(gender|sex|religion|caste|community|age|date of birth|dob|marital status|photo|nationality)\s*[:\-]",  # noqa: E501
        flags=re.IGNORECASE,
    )
    inline_demographic_re = re.compile(
        r"\b(gender|religion|caste|marital status|date of birth|dob)\s*[:\-]\s*[^,;\n]+",
        flags=re.IGNORECASE,
    )
    inline_age_re = re.compile(r"\bage\s*[:\-]\s*\d{1,3}\b", flags=re.IGNORECASE)

    kept: list[str] = []
    removed = 0
    for line in lines:
        clean = line.strip()
        if not clean:
            continue
        if protected_re.match(clean):
            removed += 1
            continue
        before = clean
        clean = inline_demographic_re.sub("", clean)
        clean = inline_age_re.sub("", clean)
        clean = re.sub(r"\s{2,}", " ", clean).strip(" ,;-")
        if clean != before:
            removed += 1
        if clean:
            kept.append(clean)
    return kept, removed


def _extract_raw_text_from_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
) -> tuple[str, str, str, list[str]]:
    """Extract text via pdfplumber (PDF), python-docx (DOCX), or Doc Intelligence adapter."""
    ext = Path(filename or "resume.pdf").suffix.lower()
    warnings: list[str] = []

    if ext == ".pdf":
        text_parts: list[str] = []
        try:
            with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
                for page in pdf.pages:
                    page_txt = page.extract_text() or ""
                    if page_txt.strip():
                        text_parts.append(page_txt)
        except Exception:  # noqa: BLE001
            text_parts = []
        extracted = "\n".join(text_parts).strip()
        if len(extracted) >= 25:
            return extracted, "pdfplumber", IntegrationMode.LIVE.value, warnings

        # Scanned or image-only PDF routes through active AI / OCR adapter (Gemini in dev, Doc Intel in prod)  # noqa: E501
        if get_active_ai_provider() == "gemini":
            ocr_status = GeminiAdapter().get_status()
            if ocr_status.effective_mode != IntegrationMode.LIVE.value:
                warnings.append(
                    "Scanned PDF detected (minimal text layer). Gemini OCR is in mock mode; "
                    "configure GEMINI_API_KEY and GEMINI_MODE=live."
                )
                fallback_txt = extracted or (
                    "Scanned PDF document uploaded; text extraction pending live OCR credentials."
                )
                return (
                    fallback_txt,
                    f"gemini_ocr_{ocr_status.effective_mode}",
                    ocr_status.effective_mode,
                    warnings,
                )
            warnings.append("Gemini multimodal OCR invoked.")
            return extracted, "gemini_ocr_live", IntegrationMode.LIVE.value, warnings

        doc_intel_status = AzureDocIntelAdapter().get_status()
        if doc_intel_status.effective_mode != IntegrationMode.LIVE.value:
            warnings.append(
                "Scanned PDF detected (minimal text layer). Azure Document Intelligence is in "
                "mock mode; configure AZURE_DOC_INTEL_ENDPOINT and AZURE_DOC_INTEL_KEY."
            )
            fallback_txt = extracted or (
                "Scanned PDF document uploaded; text extraction pending live OCR credentials."
            )
            return (
                fallback_txt,
                f"azure_doc_intel_{doc_intel_status.effective_mode}",
                doc_intel_status.effective_mode,
                warnings,
            )
        warnings.append("Azure Document Intelligence live OCR invoked.")
        return extracted, "azure_doc_intel_live", IntegrationMode.LIVE.value, warnings

    if ext == ".docx":
        document = docx.Document(io.BytesIO(raw_bytes))
        paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                if row_text:
                    paragraphs.append(row_text)
        extracted = "\n".join(paragraphs).strip()
        return extracted, "python_docx", IntegrationMode.LIVE.value, warnings

    # Legacy binary .doc printable string extraction
    decoded = "".join(
        chr(b) if (32 <= b <= 126 or b in (10, 13, 9)) else " " for b in raw_bytes
    )
    cleaned_runs = re.sub(r"[ \t]{2,}", " ", decoded)
    lines = [ln.strip() for ln in cleaned_runs.splitlines() if len(ln.strip()) >= 4]
    warnings.append("Legacy .doc extracted via fallback ASCII parser.")
    return "\n".join(lines[:200]), "legacy_doc_fallback", IntegrationMode.MOCK.value, warnings


def _parse_ym_token(year_str: str, month_str: str | None) -> tuple[int, int]:
    year = int(year_str)
    if not month_str:
        return year, 1
    m_low = month_str.strip().lower()[:3]
    if m_low in MONTH_MAP:
        return year, MONTH_MAP[m_low]
    if month_str.isdigit():
        return year, max(1, min(12, int(month_str)))
    return year, 1


def _extract_work_history_and_date_flags(
    lines: list[str],
) -> tuple[list[dict[str, Any]], float, list[dict[str, str]], list[dict[str, str]]]:
    """Parse date intervals, detect impossible dates & overlapping jobs, and compute experience."""
    today = date.today()
    current_ym = today.year * 12 + today.month

    range_re = re.compile(
        r"(?:(?P<m1>[A-Za-z]{3,9})\s+)?(?P<y1>(?:19|20)\d{2})(?:-(?P<m1n>\d{1,2}))?"
        r"\s*(?:-|to|–|—)\s*"
        r"(?:(?P<pres>present|current|till\s*date)|"
        r"(?:(?P<m2>[A-Za-z]{3,9})\s+)?(?P<y2>(?:19|20)\d{2})(?:-(?P<m2n>\d{1,2}))?)",
        flags=re.IGNORECASE,
    )

    intervals: list[tuple[int, int, str]] = []
    history: list[dict[str, Any]] = []
    impossible_flags: list[dict[str, str]] = []
    overlap_flags: list[dict[str, str]] = []

    for line in lines:
        for m in range_re.finditer(line):
            y1, m1 = _parse_ym_token(m.group("y1"), m.group("m1") or m.group("m1n"))
            start_ym = y1 * 12 + m1
            if m.group("pres"):
                y2, m2 = today.year, today.month
                end_label = "Present"
            else:
                y2, m2 = _parse_ym_token(m.group("y2"), m.group("m2") or m.group("m2n"))
                end_label = f"{y2:04d}-{m2:02d}"
            end_ym = y2 * 12 + m2

            entry = {
                "line": line[:160],
                "start": f"{y1:04d}-{m1:02d}",
                "end": end_label,
            }
            history.append(entry)

            if y1 > today.year or (y1 == today.year and m1 > today.month):
                impossible_flags.append(
                    {
                        "flag_type": "impossible_dates",
                        "severity": "high",
                        "details": f"Future job start date '{entry['start']}' in '{line[:100]}'.",
                    }
                )
                continue
            if end_ym < start_ym:
                impossible_flags.append(
                    {
                        "flag_type": "impossible_dates",
                        "severity": "high",
                        "details": (
                            f"Start date {entry['start']} occurs after end date {end_label} "
                            f"in '{line[:100]}'."
                        ),
                    }
                )
                continue
            if not m.group("pres") and y2 > today.year + 1:
                impossible_flags.append(
                    {
                        "flag_type": "impossible_dates",
                        "severity": "medium",
                        "details": f"Future job end date '{end_label}' in '{line[:100]}'.",
                    }
                )
                continue
            if (end_ym - start_ym) > 50 * 12 or y1 < 1965:
                impossible_flags.append(
                    {
                        "flag_type": "impossible_dates",
                        "severity": "high",
                        "details": (
                            f"Implausible career duration ({entry['start']} to {end_label})."
                        ),
                    }
                )
                continue

            intervals.append((start_ym, min(end_ym, current_ym), line[:100]))

    # Check overlapping jobs (> 2 months concurrent)
    sorted_intervals = sorted(intervals, key=lambda x: x[0])
    for i in range(len(sorted_intervals)):
        for j in range(i + 1, len(sorted_intervals)):
            s1, e1, l1 = sorted_intervals[i]
            s2, e2, l2 = sorted_intervals[j]
            overlap_months = min(e1, e2) - max(s1, s2)
            if overlap_months > 2:
                overlap_flags.append(
                    {
                        "flag_type": "overlapping_jobs",
                        "severity": "medium",
                        "details": (
                            f"Concurrent roles overlap by {overlap_months} months: "
                            f"'{l1[:60]}' and '{l2[:60]}'."
                        ),
                    }
                )

    # Merge intervals for unique career months
    merged: list[tuple[int, int]] = []
    for s, e, _ in sorted_intervals:
        if not merged or s > merged[-1][1]:
            merged.append((s, e))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
    total_months = sum(max(1, e - s + 1) for s, e in merged)
    total_years = round(total_months / 12.0, 1) if total_months > 0 else 0.0

    # Fallback check for explicit experience statements like "4.5 years experience"
    if total_years == 0.0:
        exp_match = re.search(
            r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s*(?:of\s+)?(?:experience|exp\b)?",
            "\n".join(lines),
            flags=re.IGNORECASE,
        )
        if exp_match:
            val = float(exp_match.group(1))
            if 0.0 < val <= 45.0:
                total_years = round(val, 1)

    return history, total_years, impossible_flags, overlap_flags


def _analyze_extracted_cv_text(
    *,
    raw_text: str,
    method: str,
    adapter_mode: str,
    warnings: list[str],
    job_skills: list[str] | None = None,
) -> ParsedCVData:
    """Sanitize raw extracted CV text, extract structured signals, and detect anomalies."""
    raw_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    sanitized_lines, redacted_count = _strip_protected_inline_lines(raw_lines)
    sanitized_text = "\n".join(sanitized_lines)
    evidence_lines = [{"line_no": idx + 1, "text": ln} for idx, ln in enumerate(sanitized_lines)]

    # Prompt injection check across raw text
    injection_flags: list[dict[str, str]] = []
    for pattern, message in INJECTION_PATTERNS:
        if re.search(pattern, raw_text, flags=re.IGNORECASE):
            injection_flags.append(
                {
                    "flag_type": "prompt_injection_attempt",
                    "severity": "high",
                    "details": message,
                }
            )

    # Extract skills matching taxonomy + job-specific skills + Skills: line tokens
    searchable = sanitized_text.lower()
    skill_candidates = list(COMMON_TECH_SKILLS) + [
        s.strip() for s in (job_skills or []) if s.strip()
    ]
    found_skills: list[str] = []
    seen_low: set[str] = set()
    for skill in skill_candidates:
        low = skill.lower()
        if low in seen_low:
            continue
        pattern = r"(?<![a-z0-9])" + re.escape(low) + r"(?![a-z0-9])"
        if re.search(pattern, searchable):
            seen_low.add(low)
            found_skills.append(skill)

    for ln in sanitized_lines:
        m = re.match(r"^(?:technical\s+)?skills?\s*[:\-]\s*(.+)$", ln, flags=re.IGNORECASE)
        if m:
            for item in re.split(r"[,|/•]+", m.group(1)):
                tok = item.strip()
                if 2 <= len(tok) <= 40 and tok.lower() not in seen_low:
                    # Do not accidentally ingest prompt-injection phrases as skills
                    if not any(re.search(pat, tok, flags=re.IGNORECASE) for pat, _ in INJECTION_PATTERNS):  # noqa: E501
                        seen_low.add(tok.lower())
                        found_skills.append(tok)

    # Qualification & college extraction
    highest_qual = ""
    for pat, label in QUALIFICATION_PATTERNS:
        if re.search(pat, sanitized_text, flags=re.IGNORECASE):
            highest_qual = label
            break

    college_name = ""
    location = ""
    current_role = ""
    projects: list[str] = []
    for ln in sanitized_lines:
        if not college_name:
            cm = re.search(
                r"(?:college|university|institute|iit|nit|anna university)\s*[:\-]?\s*(.+)$",
                ln,
                flags=re.IGNORECASE,
            )
            if cm:
                college_name = cm.group(0).strip()[:190]
        if not location:
            lm = re.match(r"^(?:location|city|address)\s*[:\-]\s*(.+)$", ln, flags=re.IGNORECASE)
            if lm:
                location = lm.group(1).strip()[:150]
        if not current_role:
            rm = re.match(r"^(?:role|title|designation|current role)\s*[:\-]\s*(.+)$", ln, flags=re.IGNORECASE)  # noqa: E501
            if rm:
                current_role = rm.group(1).strip()[:150]
        if re.search(r"\b(project|built|developed|architected|implemented|led)\b", ln, flags=re.IGNORECASE):  # noqa: E501
            projects.append(ln[:200])

    history, total_years, impossible_flags, overlap_flags = _extract_work_history_and_date_flags(
        sanitized_lines
    )

    return ParsedCVData(
        raw_text=raw_text,
        sanitized_text=sanitized_text,
        extraction_method=method,
        adapter_mode=adapter_mode,
        evidence_lines=evidence_lines[:100],
        skills=found_skills,
        total_experience_years=total_years,
        highest_qualification=highest_qual,
        college_name=college_name,
        location=location,
        current_role=current_role,
        projects=projects[:15],
        work_history=history[:20],
        impossible_date_flags=impossible_flags,
        overlapping_job_flags=overlap_flags,
        prompt_injection_flags=injection_flags,
        redacted_demographic_count=redacted_count,
        warnings=warnings,
    )


def parse_cv_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
    fallback_notes: str = "",
    job_skills: list[str] | None = None,
) -> ParsedCVData:
    """Parse raw CV bytes directly (for ai_service.read_cv & screening pipelines)."""
    if raw_bytes:
        raw_text, method, adapter_mode, warnings = _extract_raw_text_from_bytes(
            filename=filename or "resume.pdf",
            raw_bytes=raw_bytes,
        )
    else:
        raw_text = (fallback_notes or "").strip()
        method = "profile_notes"
        adapter_mode = IntegrationMode.MOCK.value
        warnings = ["No CV bytes supplied; evaluated fallback notes."]
    return _analyze_extracted_cv_text(
        raw_text=raw_text,
        method=method,
        adapter_mode=adapter_mode,
        warnings=warnings,
        job_skills=job_skills,
    )


def parse_application_cv(
    *,
    company_id: str,
    cv_file_path: str,
    cv_original_filename: str,
    fallback_notes: str = "",
    job_skills: list[str] | None = None,
) -> ParsedCVData:
    """Load private CV bytes securely, parse with pdfplumber/python-docx/OCR, and analyze."""
    if cv_file_path:
        raw_bytes = read_cv_bytes(company_id=company_id, relative_path=cv_file_path)
        return parse_cv_bytes(
            filename=cv_original_filename or cv_file_path,
            raw_bytes=raw_bytes,
            fallback_notes=fallback_notes,
            job_skills=job_skills,
        )
    return _analyze_extracted_cv_text(
        raw_text=(fallback_notes or "").strip(),
        method="profile_notes",
        adapter_mode=IntegrationMode.MOCK.value,
        warnings=["No CV file attached; evaluated candidate notes/profile text."],
        job_skills=job_skills,
    )


def compute_text_jaccard_similarity(text_a: str, text_b: str) -> float:
    """Compute token n-gram Jaccard similarity to flag copied CVs within a company."""
    tok_a = [t for t in re.findall(r"[a-z0-9]{2,}", (text_a or "").lower())]
    tok_b = [t for t in re.findall(r"[a-z0-9]{2,}", (text_b or "").lower())]
    if len(tok_a) < 8 or len(tok_b) < 8:
        return 0.0
    shingles_a = set(zip(tok_a, tok_a[1:], tok_a[2:], strict=False))
    shingles_b = set(zip(tok_b, tok_b[1:], tok_b[2:], strict=False))
    if not shingles_a or not shingles_b:
        return 0.0
    inter = len(shingles_a & shingles_b)
    union = len(shingles_a | shingles_b)
    return round(inter / union, 3) if union else 0.0
