"""Tenant-scoped code plagiarism detection comparing other candidates' Round 2 solutions."""

from __future__ import annotations

import difflib
import keyword
import re
from decimal import Decimal

from apps.assessments.models import CodeSubmission, PlagiarismFinding

_COMMENT_LINE_RE = re.compile(r"(?m)(#|//|--).*?$")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|==|!=|<=|>=|=>|[^\s]")

_LANG_KEYWORDS = set(keyword.kwlist) | {
    "function",
    "const",
    "let",
    "var",
    "return",
    "public",
    "private",
    "static",
    "void",
    "int",
    "string",
    "boolean",
    "select",
    "from",
    "where",
    "group",
    "order",
    "by",
    "join",
    "having",
    "true",
    "false",
    "null",
    "console",
    "log",
    "print",
    "len",
}


def normalize_code_tokens(source_code: str, *, normalize_identifiers: bool = False) -> list[str]:
    """Strip comments/whitespace and normalize tokens to detect renamed-variable copies."""
    no_blocks = _BLOCK_COMMENT_RE.sub(" ", source_code or "")
    cleaned = _COMMENT_LINE_RE.sub("", no_blocks)
    raw_tokens = _TOKEN_RE.findall(cleaned)
    if not normalize_identifiers:
        return [tok.lower() for tok in raw_tokens]

    normalized: list[str] = []
    for tok in raw_tokens:
        low = tok.lower()
        if tok.isdigit():
            normalized.append("NUM")
        elif re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tok) and low not in _LANG_KEYWORDS:
            normalized.append("ID")
        else:
            normalized.append(low)
    return normalized


def _ngrams(tokens: list[str], n: int = 3) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def compute_code_similarity_percent(source_a: str, source_b: str) -> float:
    """Return 0-100 similarity percentage blending literal token ratio and renamed-var AST structure."""  # noqa: E501
    tok_a = normalize_code_tokens(source_a, normalize_identifiers=False)
    tok_b = normalize_code_tokens(source_b, normalize_identifiers=False)
    if not tok_a or not tok_b:
        return 0.0

    literal_ratio = difflib.SequenceMatcher(None, tok_a, tok_b).ratio()

    struct_a = normalize_code_tokens(source_a, normalize_identifiers=True)
    struct_b = normalize_code_tokens(source_b, normalize_identifiers=True)
    grams_a = _ngrams(struct_a, 3)
    grams_b = _ngrams(struct_b, 3)
    jaccard = len(grams_a & grams_b) / len(grams_a | grams_b) if (grams_a or grams_b) else 0.0
    struct_ratio = difflib.SequenceMatcher(None, struct_a, struct_b).ratio()

    blended = (0.45 * literal_ratio) + (0.30 * struct_ratio) + (0.25 * jaccard)
    return round(max(0.0, min(100.0, blended * 100.0)), 2)


def detect_code_plagiarism(
    *,
    submission: CodeSubmission,
    flag_threshold_percent: float = 75.0,
) -> list[PlagiarismFinding]:
    """Compare submission strictly within the same company_id against distinct candidates."""
    src_trimmed = (submission.source_code or "").strip()
    starter_trimmed = (submission.problem.starter_code or "").strip()
    if not src_trimmed or (starter_trimmed and src_trimmed == starter_trimmed):
        return []

    prior_peers = (
        CodeSubmission.objects.filter(
            company=submission.company,
            problem=submission.problem,
            submission_type=CodeSubmission.SubmissionType.FINAL_SUBMIT,
        )
        .exclude(attempt__candidate_id=submission.attempt.candidate_id)
        .select_related("attempt__candidate")
        .order_by("-created_at")[:50]
    )

    findings: list[PlagiarismFinding] = []
    for peer in prior_peers:
        peer_trimmed = (peer.source_code or "").strip()
        if not peer_trimmed or (starter_trimmed and peer_trimmed == starter_trimmed):
            continue
        sim = compute_code_similarity_percent(submission.source_code, peer.source_code)
        if sim < 50.0:
            continue
        is_flagged = sim >= flag_threshold_percent
        finding = PlagiarismFinding.objects.create(
            company=submission.company,
            submission=submission,
            matched_submission=peer,
            similarity_percent=Decimal(str(sim)),
            flagged=is_flagged,
            summary=(
                f"{sim:.2f}% structural/token similarity matched against another submission "
                f"for '{submission.problem.title}'."
            ),
        )
        findings.append(finding)
    return findings
