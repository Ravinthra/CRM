"""Management command verifying Phase 11 staging, security & migration readiness."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from apps.core.readiness import collect_deployment_readiness


class Command(BaseCommand):
    help = "Verify database migrations, Celery Beat schedule, security posture & staging artifacts."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Exit non-zero if production-secret or live-staging checks fail.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Emit structured JSON readiness summary.",
        )

    def handle(self, *args, **options) -> None:
        summary = collect_deployment_readiness(company_id=None)
        if options.get("json"):
            self.stdout.write(json.dumps(summary, indent=2))
        else:
            views_present = summary.get(
                "reporting_views_present", summary.get("mysql_reporting_views_present", [])
            )
            self.stdout.write(
                f"Settings={summary['settings_module']} | DB={summary['database_vendor']} | "
                f"PendingMigrations={summary['pending_migrations_count']} | "
                f"Views={len(views_present)} | "
                f"BeatTasks={len(summary['celery_beat_tasks'])} | "
                f"Integrations(live={summary['integrations_summary']['live_count']},"
                f"mock/sandbox={summary['integrations_summary']['mock_or_sandbox_count']})"
            )
            for chk in summary["checks"]:
                marker = "PASS" if chk["passed"] else "WARN"
                self.stdout.write(f"  [{marker}] {chk['label']} — {chk['details']}")

        if options.get("strict"):
            failed = [c["key"] for c in summary["checks"] if not c["passed"]]
            if failed:
                raise CommandError(f"Strict staging readiness failed checks: {', '.join(failed)}")
