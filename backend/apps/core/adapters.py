"""Integration adapter registry reporting honest mock / sandbox / live readiness."""

from __future__ import annotations

import importlib.util
import os
from dataclasses import asdict, dataclass
from enum import StrEnum


class IntegrationMode(StrEnum):
    MOCK = "mock"
    SANDBOX = "sandbox"
    LIVE = "live"


_PLACEHOLDER_MARKERS = ("replace-with-", "your-resource", "your-doc-intel", "example.invalid")


def _is_configured(env_vars: tuple[str, ...]) -> bool:
    for var in env_vars:
        val = os.getenv(var, "").strip()
        if not val or any(marker in val for marker in _PLACEHOLDER_MARKERS):
            return False
    return True


@dataclass(frozen=True)
class IntegrationStatus:
    name: str
    category: str
    configured_mode: str
    effective_mode: str
    credentials_present: bool
    missing_env_vars: list[str]
    notes: str

    def to_dict(self) -> dict:
        return asdict(self)


class BaseIntegrationAdapter:
    """Base interface for all external service adapters."""

    name: str = ""
    category: str = ""
    mode_env_var: str = "INTEGRATIONS_DEFAULT_MODE"
    required_env_vars: tuple[str, ...] = ()
    target_phase: str = ""

    def get_status(self) -> IntegrationStatus:
        requested = os.getenv(self.mode_env_var, IntegrationMode.MOCK).strip().lower()
        if requested not in {m.value for m in IntegrationMode}:
            requested = IntegrationMode.MOCK.value

        missing = [var for var in self.required_env_vars if not _is_configured((var,))]
        creds_ok = len(missing) == 0

        # Never report LIVE unless required non-placeholder credentials are present.
        if requested == IntegrationMode.LIVE.value and not creds_ok:
            effective = IntegrationMode.MOCK.value
            notes = (
                "Requested live mode downgraded to mock; "
                f"missing credentials ({self.target_phase})."
            )
        else:
            effective = requested
            notes = (
                f"Configured for {effective} mode ({self.target_phase})."
                if creds_ok or effective == IntegrationMode.MOCK.value
                else f"Sandbox credentials incomplete ({self.target_phase})."
            )

        return IntegrationStatus(
            name=self.name,
            category=self.category,
            configured_mode=requested,
            effective_mode=effective,
            credentials_present=creds_ok,
            missing_env_vars=missing,
            notes=notes,
        )


class AzureOpenAIAdapter(BaseIntegrationAdapter):
    name = "azure_openai"
    category = "ai"
    mode_env_var = "AZURE_OPENAI_MODE"
    required_env_vars = ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY")
    target_phase = "Phase 3+"


class AzureDocIntelAdapter(BaseIntegrationAdapter):
    name = "azure_document_intelligence"
    category = "cv_ocr"
    mode_env_var = "AZURE_DOC_INTEL_MODE"
    required_env_vars = ("AZURE_DOC_INTEL_ENDPOINT", "AZURE_DOC_INTEL_KEY")
    target_phase = "Phase 3"


class AzureSpeechAdapter(BaseIntegrationAdapter):
    name = "azure_speech"
    category = "speech"
    mode_env_var = "AZURE_SPEECH_MODE"
    required_env_vars = ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION")
    target_phase = "Phase 6"


class AzureBlobAdapter(BaseIntegrationAdapter):
    name = "azure_blob_storage"
    category = "storage"
    mode_env_var = "AZURE_STORAGE_MODE"
    required_env_vars = ("AZURE_STORAGE_ACCOUNT_NAME", "AZURE_STORAGE_ACCOUNT_KEY")
    target_phase = "Phase 2+"


class Judge0Adapter(BaseIntegrationAdapter):
    name = "judge0"
    category = "code_sandbox"
    mode_env_var = "JUDGE0_MODE"
    required_env_vars = ("JUDGE0_API_URL", "JUDGE0_AUTH_TOKEN")
    target_phase = "Phase 7"


class MicrosoftGraphAdapter(BaseIntegrationAdapter):
    name = "microsoft_graph"
    category = "calendar_meetings"
    mode_env_var = "MICROSOFT_GRAPH_MODE"
    required_env_vars = ("MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET")
    target_phase = "Phase 6, 8"


class GoogleCalendarAdapter(BaseIntegrationAdapter):
    name = "google_calendar"
    category = "calendar_meetings"
    mode_env_var = "GOOGLE_CALENDAR_MODE"
    required_env_vars = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
    target_phase = "Phase 6"


class EmailSMTPAdapter(BaseIntegrationAdapter):
    name = "email_smtp"
    category = "messaging"
    mode_env_var = "EMAIL_MODE"
    required_env_vars = ("EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD")
    target_phase = "Phase 1+"


class MSG91Adapter(BaseIntegrationAdapter):
    name = "msg91_sms"
    category = "messaging"
    mode_env_var = "MSG91_MODE"
    required_env_vars = ("MSG91_AUTH_KEY", "MSG91_SENDER_ID")
    target_phase = "Phase 2+"


class WhatsAppCloudAdapter(BaseIntegrationAdapter):
    name = "whatsapp_cloud_api"
    category = "messaging_chatbot"
    mode_env_var = "WHATSAPP_MODE"
    required_env_vars = (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_APP_SECRET",
    )
    target_phase = "Phase 4"


class MarketplaceWebhookAdapter(BaseIntegrationAdapter):
    name = "microsoft_marketplace"
    category = "billing_webhook"
    mode_env_var = "MARKETPLACE_MODE"
    required_env_vars = ("MARKETPLACE_WEBHOOK_SECRET",)
    target_phase = "Phase 1 / 11"


ADAPTER_CLASSES: tuple[type[BaseIntegrationAdapter], ...] = (
    AzureOpenAIAdapter,
    AzureDocIntelAdapter,
    AzureSpeechAdapter,
    AzureBlobAdapter,
    Judge0Adapter,
    MicrosoftGraphAdapter,
    GoogleCalendarAdapter,
    EmailSMTPAdapter,
    MSG91Adapter,
    WhatsAppCloudAdapter,
    MarketplaceWebhookAdapter,
)


def get_integration_statuses() -> list[dict]:
    """Return honest operational mode & credential status for every integration."""
    statuses = [cls().get_status().to_dict() for cls in ADAPTER_CLASSES]
    weasyprint_spec = importlib.util.find_spec("weasyprint") is not None
    weasyprint_runnable = False
    if weasyprint_spec:
        try:
            import weasyprint  # noqa: F401

            weasyprint_runnable = True
        except (ImportError, OSError):
            weasyprint_runnable = False

    statuses.append(
        IntegrationStatus(
            name="weasyprint_pdf",
            category="pdf",
            configured_mode="live" if weasyprint_spec else IntegrationMode.MOCK.value,
            effective_mode="live" if weasyprint_runnable else IntegrationMode.MOCK.value,
            credentials_present=weasyprint_runnable,
            missing_env_vars=(
                []
                if weasyprint_runnable
                else ["GTK_PANGO_RUNTIME (host missing libgobject-2.0-0)"]
            ),
            notes=(
                "WeasyPrint live HTML-to-PDF engine operational."
                if weasyprint_runnable
                else "WeasyPrint Python package installed; host Pango/GTK runtime unavailable, using mock PDF fallback."  # noqa: E501
            ),
        ).to_dict()
    )
    return statuses
