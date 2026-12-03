"""Backwards-compatible re-export for the single shared AI Gateway."""

from apps.ai_gateway.service import (
    PROTECTED_ATTRIBUTES,
    ROUND1_SCORECARD_WEIGHTS,
    AIGatewayHealth,
    AIServiceGateway,
    HireConfidenceOutput,
    Round1ScorecardOutput,
    Round2EvaluationOutput,
    compute_round1_weighted_score,
    cosine_similarity,
    get_ai_gateway,
    scrub_untrusted_cv_text,
    strip_protected_attributes,
    wrap_untrusted_text,
)

ai_service = get_ai_gateway()

__all__ = [
    "PROTECTED_ATTRIBUTES",
    "ROUND1_SCORECARD_WEIGHTS",
    "AIGatewayHealth",
    "AIServiceGateway",
    "HireConfidenceOutput",
    "Round1ScorecardOutput",
    "Round2EvaluationOutput",
    "ai_service",
    "compute_round1_weighted_score",
    "cosine_similarity",
    "get_ai_gateway",
    "scrub_untrusted_cv_text",
    "strip_protected_attributes",
    "wrap_untrusted_text",
]
