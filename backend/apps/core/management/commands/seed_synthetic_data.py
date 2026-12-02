"""Synthetic seed-data validator & multi-tenant Phase 1 demo seeder.

Policy (Brief Section 9, AGENTS.md Section 10):
- NEVER use real candidate names, emails, phone numbers, CVs, or recordings.
- All synthetic emails use reserved invalid/test domains (.example.test / .synth-crm.invalid).
- All synthetic Indian phone numbers use reserved non-subscriber ranges (+9190000xxxxx).
"""

from __future__ import annotations

import os
import re
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.analytics.models import CostCategory, RecruitmentCost
from apps.aptitude.models import AptitudeTest, Question, QuestionDifficulty
from apps.assessments.models import (
    CodeLanguage,
    CodingProblem,
    ProblemTestCase,
    RoleAssessment,
    RoleTrack,
    TaskType,
)
from apps.hiring.models import ClientOrganization, ClientUser
from apps.interviews.models import CalendarProvider, InterviewerAvailability
from apps.jobs.models import Job, JobStatus
from apps.jobs.services import create_job_with_rounds, ensure_default_sources, transition_job_status
from apps.offers.services import ensure_default_offer_template
from apps.rbac.models import UserRole
from apps.rbac.services import seed_permissions_catalog
from apps.tenants.models import Company, Notification
from apps.tenants.services import create_company_with_defaults, record_audit_event

ALLOWED_SYNTHETIC_EXACT_DOMAINS = ("example.test", "synth-crm.invalid", "example.com")
ALLOWED_SYNTHETIC_SUFFIXES = (".example.test", ".synth-crm.invalid", ".invalid")
SYNTHETIC_PHONE_PATTERN = re.compile(r"^\+9190000\d{5}$")

SYNTHETIC_SEED_BLUEPRINT = {
    "tenants": [
        {
            "slug": "acme-staffing-synth",
            "name": "Acme Staffing Demo (Synthetic)",
            "company_type": "agency",
            "plan": "enterprise",
            "users": [
                ("Admin", "staff", "admin@acme.example.test", "Asha Synth (Acme Admin)", "+919000000101"),  # noqa: E501
                ("HR Manager", "staff", "hrmanager@acme.example.test", "Vikram Synth (Acme HR)", "+919000000102"),  # noqa: E501
                ("Recruiter", "staff", "recruiter@acme.example.test", "Meera Synth (Acme Recruiter)", "+919000000103"),  # noqa: E501
                ("Interviewer", "staff", "interviewer@acme.example.test", "Arjun Synth (Acme Interviewer)", "+919000000104"),  # noqa: E501
                ("Management", "staff", "management@acme.example.test", "Divya Synth (Acme Leadership)", "+919000000105"),  # noqa: E501
                ("Client", "client", "client@acme.example.test", "Rohan Synth (Acme Client)", "+919000000106"),  # noqa: E501
                ("Candidate", "candidate", "candidate@acme.example.test", "Kavya Synth (Acme Candidate)", "+919000000107"),  # noqa: E501
            ],
        },
        {
            "slug": "horizon-tech-synth",
            "name": "Horizon Tech Hiring Demo (Synthetic)",
            "company_type": "employer",
            "plan": "growth",
            "users": [
                ("Admin", "staff", "admin@horizon.example.test", "Neha Synth (Horizon Admin)", "+919000000201"),  # noqa: E501
                ("Recruiter", "staff", "recruiter@horizon.example.test", "Kiran Synth (Horizon Recruiter)", "+919000000202"),  # noqa: E501
                ("Client", "client", "client@horizon.example.test", "Sonia Synth (Horizon Client)", "+919000000203"),  # noqa: E501
                ("Candidate", "candidate", "candidate@horizon.example.test", "Dev Synth (Horizon Candidate)", "+919000000204"),  # noqa: E501
            ],
        },
    ],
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
    help = "Validate synthetic seed-data policy or idempotently seed synthetic Phase 1 tenants."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--check-only",
            action="store_true",
            help="Validate synthetic data policy rules without mutating database tables.",
        )

    def handle(self, *args, **options) -> None:
        for tenant in SYNTHETIC_SEED_BLUEPRINT["tenants"]:
            for _, _, email, _, phone in tenant["users"]:
                try:
                    validate_synthetic_identity(email, phone)
                except ValueError as exc:
                    raise CommandError(str(exc)) from exc

        if options["check_only"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "Synthetic seed strategy verified (0 real PII records; dual-tenant "
                    "Phase 1 seed fixtures valid)."
                )
            )
            return

        dev_password = os.getenv("SYNTHETIC_DEMO_PASSWORD", "SynthDemo@2026!")
        with transaction.atomic():
            seed_permissions_catalog()
            for tenant in SYNTHETIC_SEED_BLUEPRINT["tenants"]:
                company, roles = create_company_with_defaults(
                    name=tenant["name"],
                    slug=tenant["slug"],
                    company_type=tenant["company_type"],
                    subscription_plan=tenant["plan"],
                    subscription_status=Company.SubscriptionStatus.ACTIVE,
                )
                for role_name, portal_type, email, full_name, phone in tenant["users"]:
                    user = User.objects.filter(
                        company=company,
                        email=email,
                        portal_type=portal_type,
                    ).first()
                    if user is None:
                        user = User.objects.create_user(
                            email=email,
                            full_name=full_name,
                            password=dev_password,
                            company=company,
                            portal_type=portal_type,
                            phone=phone,
                        )
                    elif not user.has_usable_password():
                        user.set_password(dev_password)
                        user.save(update_fields=["password"])
                    UserRole.objects.get_or_create(
                        company=company,
                        user=user,
                        role=roles[role_name],
                    )
                    if role_name == "Admin":
                        if not Notification.objects.filter(
                            company=company,
                            recipient_user=user,
                        ).exists():
                            Notification.objects.create(
                                company=company,
                                recipient_user=user,
                                portal_scope=PortalType.STAFF,
                                title=f"Welcome to {company.name}",
                                message=(
                                    "Your multi-tenant workspace and dynamic RBAC matrix are ready."
                                ),
                            )
                        record_audit_event(
                            company=company,
                            actor_user=user,
                            action="seed.tenant_initialized",
                            module="tenants",
                            target_type="Company",
                            target_id=str(company.id),
                            reason="Phase 1 synthetic demo provisioning",
                        )

                # Phase 2 synthetic job & sources baseline
                ensure_default_sources(company)
                hr_or_admin = (
                    User.objects.filter(
                        company=company,
                        email__startswith="hrmanager@",
                        portal_type=PortalType.STAFF,
                    ).first()
                    or User.objects.filter(
                        company=company,
                        email__startswith="admin@",
                        portal_type=PortalType.STAFF,
                    ).first()
                )
                recruiter = (
                    User.objects.filter(
                        company=company,
                        email__startswith="recruiter@",
                        portal_type=PortalType.STAFF,
                    ).first()
                    or hr_or_admin
                )
                if recruiter and hr_or_admin:
                    sample_slug = f"senior-python-engineer-{company.slug.split('-')[0]}"
                    if not Job.objects.filter(company=company, slug=sample_slug).exists():
                        job = create_job_with_rounds(
                            company=company,
                            created_by=recruiter,
                            validated_data={
                                "title": "Senior Python & Django Engineer (Synthetic)",
                                "slug": sample_slug,
                                "department": "Engineering",
                                "description": (
                                    "Build multi-tenant REST APIs with Django, DRF, MySQL 8, "
                                    "and Celery."
                                ),
                                "skills_json": ["Python", "Django", "DRF", "MySQL 8", "Celery"],
                                "min_experience_years": 3,
                                "max_experience_years": 7,
                                "qualification": "B.E / B.Tech / MCA",
                                "salary_min_inr": 1400000,
                                "salary_max_inr": 2400000,
                                "location": "Chennai / Hybrid",
                                "openings_count": 2,
                                "is_agency_job": tenant["company_type"] == "agency",
                            },
                        )
                        transition_job_status(
                            job=job,
                            to_status=JobStatus.PENDING_APPROVAL,
                            actor=recruiter,
                            reason="Synthetic seed submission",
                        )
                        transition_job_status(
                            job=job,
                            to_status=JobStatus.OPEN,
                            actor=hr_or_admin,
                            reason="Synthetic seed approval",
                            approve_and_publish=True,
                        )

                    # Phase 5 synthetic question bank & aptitude test baseline
                    sample_job = Job.objects.filter(company=company, slug=sample_slug).first()
                    if not Question.objects.filter(company=company).exists():
                        seed_questions = [
                            (
                                "Python",
                                QuestionDifficulty.EASY,
                                "Which keyword defines an anonymous inline function in Python?",
                                ["lambda", "def", "inline", "yield"],
                                0,
                            ),
                            (
                                "Quantitative",
                                QuestionDifficulty.EASY,
                                "If a microservice handles 120 requests in 4 seconds, what is the throughput per second?",  # noqa: E501
                                ["20 req/s", "30 req/s", "40 req/s", "25 req/s"],
                                1,
                            ),
                            (
                                "Django",
                                QuestionDifficulty.MEDIUM,
                                "Which Django QuerySet method avoids N+1 queries on reverse ForeignKey relationships?",  # noqa: E501
                                ["prefetch_related", "values_list", "only", "defer"],
                                0,
                            ),
                            (
                                "SQL",
                                QuestionDifficulty.MEDIUM,
                                "In MySQL 8, which SQL clause filters aggregated groups after GROUP BY?",  # noqa: E501
                                ["WHERE", "HAVING", "ORDER BY", "DISTINCT"],
                                1,
                            ),
                            (
                                "Architecture",
                                QuestionDifficulty.HARD,
                                "Which HTTP header carries the HMAC signature for Meta WhatsApp webhooks?",  # noqa: E501
                                ["X-Hub-Signature-256", "X-CSRFToken", "X-Forwarded-For", "ETag"],
                                0,
                            ),
                            (
                                "Security",
                                QuestionDifficulty.HARD,
                                "Which string comparison function mitigates timing attacks when validating HMAC digests?",  # noqa: E501
                                ["hmac.compare_digest", "str.__eq__", "hashlib.md5", "base64.b64encode"],  # noqa: E501
                                0,
                            ),
                        ]
                        for topic, diff, qtxt, opts, ans_idx in seed_questions:
                            Question.objects.create(
                                company=company,
                                created_by=recruiter,
                                topic=topic,
                                difficulty=diff,
                                question_text=qtxt,
                                options_json=opts,
                                correct_option_index=ans_idx,
                                marks=1,
                            )
                    if (
                        sample_job is not None
                        and not AptitudeTest.objects.filter(company=company, job=sample_job).exists()  # noqa: E501
                    ):
                        AptitudeTest.objects.create(
                            company=company,
                            job=sample_job,
                            created_by=recruiter,
                            title=f"{sample_job.title} — Aptitude Assessment",
                            duration_minutes=20,
                            pass_mark_percent=50.0,
                            easy_count=2,
                            medium_count=2,
                            hard_count=2,
                        )

                    interviewer_user = (
                        User.objects.filter(
                            company=company,
                            email__startswith="interviewer@",
                            portal_type=PortalType.STAFF,
                        ).first()
                        or recruiter
                    )
                    if (
                        interviewer_user is not None
                        and not InterviewerAvailability.objects.filter(company=company).exists()
                    ):
                        base_day = (timezone.now() + timedelta(days=1)).replace(
                            hour=10, minute=0, second=0, microsecond=0
                        )
                        InterviewerAvailability.objects.create(
                            company=company,
                            interviewer=interviewer_user,
                            job=sample_job,
                            start_at=base_day,
                            end_at=base_day + timedelta(minutes=30),
                            calendar_provider=CalendarProvider.MICROSOFT_OUTLOOK,
                        )
                        InterviewerAvailability.objects.create(
                            company=company,
                            interviewer=interviewer_user,
                            job=sample_job,
                            start_at=base_day + timedelta(hours=3),
                            end_at=base_day + timedelta(hours=3, minutes=30),
                            calendar_provider=CalendarProvider.GOOGLE_CALENDAR,
                        )

                    if (
                        recruiter is not None
                        and not RoleAssessment.objects.filter(company=company).exists()
                    ):
                        py_asmt = RoleAssessment.objects.create(
                            company=company,
                            created_by=recruiter,
                            job=sample_job,
                            title=f"{sample_job.title if sample_job else 'Python Backend'} — Round 2 Coding & Practical",  # noqa: E501
                            role_track=RoleTrack.PYTHON,
                            duration_minutes=60,
                            pass_mark_percent=60.0,
                        )
                        p_code = CodingProblem.objects.create(
                            company=company,
                            assessment=py_asmt,
                            created_by=recruiter,
                            role_track=RoleTrack.PYTHON,
                            task_type=TaskType.CODING,
                            title="Tenant Rate-Limiter Key Deduplication",
                            prompt=(
                                "Write Python `dedupe_tenant_keys(keys)` returning sorted "
                                "unique trimmed tenant keys."
                            ),
                            language=CodeLanguage.PYTHON,
                            starter_code="def dedupe_tenant_keys(keys):\n    # TODO: return sorted unique trimmed keys\n    return []\n",  # noqa: E501
                            reference_solution="def dedupe_tenant_keys(keys):\n    return sorted({k.strip() for k in keys if k.strip()})\n",  # noqa: E501
                            max_marks=30,
                            order_index=1,
                        )
                        ProblemTestCase.objects.create(
                            company=company,
                            problem=p_code,
                            label="Sample Case",
                            input_data='["acme ", "acme", "horizon"]',
                            expected_output='["acme", "horizon"]',
                            is_hidden=False,
                            order_index=1,
                        )
                        ProblemTestCase.objects.create(
                            company=company,
                            problem=p_code,
                            label="Hidden Edge Case",
                            input_data='["", "  alpha  ", "alpha"]',
                            expected_output='["alpha"]',
                            is_hidden=True,
                            order_index=2,
                        )

                        p_debug = CodingProblem.objects.create(
                            company=company,
                            assessment=py_asmt,
                            created_by=recruiter,
                            role_track=RoleTrack.PYTHON,
                            task_type=TaskType.DEBUGGING,
                            title="Fix Off-By-One Cutoff Score Bug",
                            prompt=(
                                "Fix `is_round2_pass(score)` so 60.0 passes (>= 60.0) rather than "
                                "failing strict > 60."
                            ),
                            language=CodeLanguage.PYTHON,
                            starter_code="# BUG: strict > rejects exact 60.0\ndef is_round2_pass(score):\n    return score > 60.0\n",  # noqa: E501
                            reference_solution="def is_round2_pass(score):\n    return float(score) >= 60.0\n",  # noqa: E501
                            max_marks=25,
                            order_index=2,
                        )
                        ProblemTestCase.objects.create(
                            company=company,
                            problem=p_debug,
                            label="Boundary 60.0",
                            input_data="60.0",
                            expected_output="True",
                            is_hidden=False,
                            order_index=1,
                        )

                        p_rt = CodingProblem.objects.create(
                            company=company,
                            assessment=py_asmt,
                            created_by=recruiter,
                            role_track=RoleTrack.PYTHON,
                            task_type=TaskType.REALTIME,
                            title="Webhook Replay Guard Check",
                            prompt=(
                                "Implement `accept_webhook_once(seen_ids, msg_id)` returning True "
                                "only for unseen message IDs."
                            ),
                            language=CodeLanguage.PYTHON,
                            starter_code="def accept_webhook_once(seen_ids, msg_id):\n    return False\n",  # noqa: E501
                            reference_solution="def accept_webhook_once(seen_ids, msg_id):\n    if msg_id in seen_ids:\n        return False\n    seen_ids.add(msg_id)\n    return True\n",  # noqa: E501
                            max_marks=25,
                            order_index=3,
                        )
                        ProblemTestCase.objects.create(
                            company=company,
                            problem=p_rt,
                            label="First Delivery",
                            input_data="set(), 'wamid.101'",
                            expected_output="True",
                            is_hidden=False,
                            order_index=1,
                        )

                        CodingProblem.objects.create(
                            company=company,
                            assessment=py_asmt,
                            created_by=recruiter,
                            role_track=RoleTrack.PYTHON,
                            task_type=TaskType.PROJECT,
                            title="Mini Project: Multi-Tenant MySQL Audit Logger Design",
                            prompt=(
                                "Outline or stub a tenant-isolated audit endpoint ensuring "
                                "company_id enforcement, RBAC scope checks, and index coverage."
                            ),
                            language=CodeLanguage.PYTHON,
                            starter_code="# Write service design notes & handler stub\n",
                            expected_project_keywords=["company_id", "rbac", "audit", "mysql"],
                            max_marks=20,
                            order_index=4,
                        )

                        # Seed reusable problem library entries across remaining brief roles
                        library_samples = [
                            (RoleTrack.FRONTEND, CodeLanguage.JAVASCRIPT, "React Accessible Table Filter"),  # noqa: E501
                            (RoleTrack.BACKEND, CodeLanguage.PYTHON, "DRF Pagination & Throttling Handler"),  # noqa: E501
                            (RoleTrack.FULL_STACK, CodeLanguage.JAVASCRIPT, "End-to-End Application Status Card"),  # noqa: E501
                            (RoleTrack.JAVA, CodeLanguage.JAVA, "Thread-Safe Candidate Score Aggregator"),  # noqa: E501
                            (RoleTrack.DATA_ANALYTICS, CodeLanguage.SQL, "Stage Conversion Funnel SQL Query"),  # noqa: E501
                            (RoleTrack.AI_ML, CodeLanguage.PYTHON, "Cosine Similarity Skill Matcher"),  # noqa: E501
                            (RoleTrack.CLOUD, CodeLanguage.PYTHON, "Signed Blob Expiry Policy Validator"),  # noqa: E501
                            (RoleTrack.TESTING, CodeLanguage.PYTHON, "Cross-Tenant IDOR Pytest Fixture"),  # noqa: E501
                            (RoleTrack.OTHER, CodeLanguage.PYTHON, "Structured CSV Intake Sanitizer"),  # noqa: E501
                        ]
                        for r_track, r_lang, r_title in library_samples:
                            lib_p = CodingProblem.objects.create(
                                company=company,
                                assessment=None,
                                created_by=recruiter,
                                role_track=r_track,
                                task_type=TaskType.CODING,
                                title=r_title,
                                prompt=f"Implement {r_title} following multi-tenant security and clean error handling.",  # noqa: E501
                                language=r_lang,
                                starter_code="// Implement solution\n" if r_lang in {CodeLanguage.JAVASCRIPT, CodeLanguage.JAVA} else "-- Write SQL or code\n",  # noqa: E501
                                max_marks=25,
                            )
                            ProblemTestCase.objects.create(
                                company=company,
                                problem=lib_p,
                                label="Sample Check",
                                input_data="sample",
                                expected_output="ok",
                                is_hidden=False,
                            )

                client_user = User.objects.filter(
                    company=company,
                    portal_type=PortalType.CLIENT,
                    is_active=True,
                ).order_by("created_at").first()
                client_org, _ = ClientOrganization.objects.get_or_create(
                    company=company,
                    name=f"{company.name.split(' ')[0]} Key Client (Synthetic)",
                    defaults={
                        "contact_email": client_user.email if client_user else "",
                        "industry": "Enterprise Staffing",
                        "allow_recording_access": False,
                    },
                )
                if client_user is not None:
                    ClientUser.objects.get_or_create(
                        company=company,
                        client=client_org,
                        user=client_user,
                        defaults={"title": "Client Hiring Sponsor"},
                    )

                hr_or_admin = (
                    User.objects.filter(
                        company=company,
                        portal_type=PortalType.STAFF,
                        is_active=True,
                    )
                    .order_by("created_at")
                    .first()
                )
                ensure_default_offer_template(company, created_by=hr_or_admin)
                RecruitmentCost.objects.get_or_create(
                    company=company,
                    description="Seeded Job Portal & Screening Platform Spend (Synthetic)",
                    defaults={
                        "source_code": "linkedin_feed",
                        "category": CostCategory.JOB_BOARD,
                        "amount_inr": 25000,
                        "recorded_by": hr_or_admin,
                    },
                )

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded 2 synthetic companies (acme-staffing-synth, horizon-tech-synth) with "
                "isolated Staff, Client, and Candidate users."
            )
        )
