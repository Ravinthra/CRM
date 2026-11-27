"""Synthetic seed-data strategy validator & runner (Phase 0 framework).

Policy (Brief Section 9, AGENTS.md Section 10):
- NEVER use real candidate names, emails, phone numbers, CVs, or recordings.
- All synthetic emails use reserved invalid/test domains (.invalid / @example.test).
- All synthetic Indian phone numbers use reserved non-subscriber ranges (+9190000xxxxx).
"""

from __future__ import annotations

import re

from django.core.management.base import BaseCommand, CommandError

ALLOWED_SYNTHETIC_EXACT_DOMAINS = ("example.test", "synth-crm.invalid", "example.com")
ALLOWED_SYNTHETIC_SUFFIXES = (".example.test", ".synth-crm.invalid", ".invalid")
SYNTHETIC_PHONE_PATTERN = re.compile(r"^\+9190000\d{5}$")

SYNTHETIC_SEED_BLUEPRINT = {
    "tenants": [
        {"slug": "acme-staffing-synth", "name": "Acme Staffing Demo (Synthetic)"},
        {"slug": "horizon-tech-synth", "name": "Horizon Tech Hiring Demo (Synthetic)"},
    ],
    "sample_identities": [
        {
            "role": "Admin",
            "email": "admin.alpha@acme.example.test",
            "phone": "+919000000101",
        },
        {
            "role": "Candidate",
            "email": "candidate.one@synth-crm.invalid",
            "phone": "+919000000201",
        },
    ],
    "phase_activation": (
        "Concrete Company/User/Job/Candidate models are seeded starting Phase 1 & Phase 2."
    ),
}


def validate_synthetic_identity(email: str, phone: str) -> None:
    """Ensure synthetic fixture identities obey privacy hygiene rules."""
    if "@" not in email:
        raise ValueError(f"Invalid email format: {email}")
    domain = email.lower().rsplit("@", 1)[-1]
    if domain not in ALLOWED_SYNTHETIC_EXACT_DOMAINS and not any(
        domain.endswith(suffix) for suffix in ALLOWED_SYNTHETIC_SUFFIXES
    ):
        raise ValueError(f"Non-synthetic email domain rejected: {email}")
    if not SYNTHETIC_PHONE_PATTERN.match(phone):
        raise ValueError(f"Non-synthetic phone number rejected (must match +9190000xxxxx): {phone}")


class Command(BaseCommand):
    help = "Validate synthetic seed-data strategy (Phase 0 dry-run; concrete seeding starts Phase 1)."  # noqa: E501

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--check-only",
            action="store_true",
            help="Validate synthetic data policy rules without mutating database tables.",
        )

    def handle(self, *args, **options) -> None:
        for identity in SYNTHETIC_SEED_BLUEPRINT["sample_identities"]:
            try:
                validate_synthetic_identity(identity["email"], identity["phone"])
            except ValueError as exc:
                raise CommandError(str(exc)) from exc

        if options["check_only"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "Synthetic seed strategy verified (0 real PII records; concrete tenant/user "
                    "seeding begins in Phase 1)."
                )
            )
            return

        self.stdout.write(
            self.style.WARNING(
                "Phase 0 contains no concrete business tables yet. Run with --check-only or "
                "proceed to Phase 1."
            )
        )
