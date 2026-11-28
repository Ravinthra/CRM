"""Backwards-compatible re-export for the single shared AI Gateway."""

from apps.ai_gateway.service import (
    PROTECTED_ATTRIBUTES,
    AIGatewayHealth,
    AIServiceGateway,
    cosine_similarity,
    get_ai_gateway,
    scrub_untrusted_cv_text,
    strip_protected_attributes,
    wrap_untrusted_text,
)

__all__ = [
    "PROTECTED_ATTRIBUTES",
    "AIGatewayHealth",
    "AIServiceGateway",
    "cosine_similarity",
    "get_ai_gateway",
    "scrub_untrusted_cv_text",
    "strip_protected_attributes",
    "wrap_untrusted_text",
]
