"""Single Shared AI Gateway (Section 3 & 7.1 of Project Brief).

All AI inference and embedding calls MUST route through this gateway.
Feature modules must never import or call Azure OpenAI clients directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.core.adapters import AzureOpenAIAdapter, IntegrationMode

PROTECTED_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "gender",
        "religion",
        "caste",
        "age",
        "date_of_birth",
        "dob",
        "photo",
        "photo_url",
        "marital_status",
    }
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


def wrap_untrusted_text(label: str, text: str) -> str:
    """Delimit untrusted candidate text to mitigate prompt-injection directives."""
    sanitized = text.replace("```", "'''").strip()
    return f"<UNTRUSTED_{label.upper()}>\n{sanitized}\n</UNTRUSTED_{label.upper()}>"


@dataclass(frozen=True)
class AIGatewayHealth:
    effective_mode: str
    shared_gateway_enforced: bool
    protected_attributes_filtered: tuple[str, ...]


class AIServiceGateway:
    """Centralized gateway skeleton for Phase 0.

    Domain prompt orchestration, embeddings, token/cost ledger, and persisted AI evaluation
    records are implemented on top of this gateway starting in Phase 3.
    """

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


def get_ai_gateway() -> AIServiceGateway:
    """Factory returning the single shared AI gateway instance."""
    return AIServiceGateway()
