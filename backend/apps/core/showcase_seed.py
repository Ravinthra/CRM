"""Idempotent rich synthetic showcase data builder across every CRM module & stage.

Guarantees:
- Uses strictly synthetic identities (.example.test / .synth-crm.invalid & +9190000xxxxx).
- Preserves strict per-company tenant isolation (every record scoped to its own company_id).
- Safe to execute repeatedly without creating duplicates or breaking CI default seed counts.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import (
    ConsentRecord,
    PasskeyCredential,
    PortalType,
    SetupCodeChallenge,
    User,
)
from apps.ai_gateway.models import AIEvaluation
from apps.analytics.models import CostCategory, RecruitmentCost
from apps.aptitude.models import (
    VIOLATION_POINTS,
    AptitudeTest,
    IntegrityReviewStatus,
    ProctoringViolation,
    Question,
    QuestionDifficulty,
    TestAnswer,
    TestAttempt,
    ViolationType,
)
from apps.aptitude.models import (
    AttemptStatus as AptAttemptStatus,
)
from apps.assessments.models import (
    AssessmentAttempt,
    CodeLanguage,
    CodeSubmission,
    CodingProblem,
    ExecutionResult,
    PlagiarismFinding,
    ProblemTestCase,
    RoleAssessment,
    RoleTrack,
    TaskType,
)
from apps.assessments.models import (
    AttemptStatus as R2AttemptStatus,
)
from apps.candidates.models import (
    Candidate,
    CandidateSkill,
    ScreeningOutcome,
    ScreeningResult,
    TalentPoolEntry,
)
from apps.chatbot.models import (
    ChatbotChannel,
    ChatbotLanguage,
    ChatbotMessage,
    ChatbotSession,
    ChatbotState,
    WhatsAppWebhookEvent,
)
from apps.core.models import JobExecutionLog
from apps.core.storage import store_cv_bytes, store_tenant_private_bytes
from apps.hiring.models import (
    ClientFeedback,
    ClientJobRequest,
    ClientOrganization,
    ClientUser,
    HireConfidenceReport,
    HRFeedback,
    HRInterview,
    SharedCandidateRecord,
)
from apps.interviews.models import (
    CalendarProvider,
    Interview,
    InterviewerAvailability,
    InterviewMode,
    InterviewRecording,
    InterviewScorecard,
    InterviewStatus,
    InterviewTranscript,
)
from apps.jobs.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    EmailIngestionRecord,
    Job,
    JobRoundType,
    JobSource,
    JobStatus,
)
from apps.jobs.services import (
    create_job_with_rounds,
    ensure_default_sources,
    transition_job_status,
)
from apps.offers.models import (
    ONBOARDING_DOC_ORDER,
    OfferLetter,
    OfferStatus,
    OfferTemplate,
    OnboardingDocStatus,
    OnboardingDocType,
    OnboardingDocument,
    OnboardingRecord,
)
from apps.offers.pdf import render_offer_letter_pdf
from apps.offers.services import ensure_default_offer_template, normalize_ctc_breakup
from apps.privacy.models import CandidateDeletionRequest, RetentionRunLog
from apps.rbac.models import Role, UserRole
from apps.tenants.models import (
    AuditLog,
    Company,
    MarketplaceWebhookEvent,
    MessageDispatchLog,
    MessageTemplate,
    Notification,
)
from apps.tenants.services import record_audit_event

ALLOWED_SYNTHETIC_EXACT_DOMAINS = ("example.test", "synth-crm.invalid", "example.com")
ALLOWED_SYNTHETIC_SUFFIXES = (".example.test", ".synth-crm.invalid", ".invalid")
SYNTHETIC_PHONE_PATTERN = re.compile(r"^\+9190000\d{5}$")

_MINIMAL_PDF = (
    b"%PDF-1.4\n1 0 obj<<>>endobj\n2 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
)
_MINIMAL_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
    b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
)
_MINIMAL_WEBM = b"\x1a\x45\xdf\xa3\x01\x00\x00\x00\x00\x00\x00\x1fwebm"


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


def _sha256_hex(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _get_or_create_user(
    *,
    company: Company,
    email: str,
    full_name: str,
    portal_type: str,
    phone: str,
    dev_password: str,
    role_name: str = "",
    department: str = "",
) -> User:
    validate_synthetic_identity(email, phone)
    user = User.objects.filter(company=company, email=email, portal_type=portal_type).first()
    if user is None:
        user = User.objects.create_user(
            email=email,
            full_name=full_name,
            password=dev_password,
            company=company,
            portal_type=portal_type,
            phone=phone,
            department=department,
        )
    elif not user.has_usable_password():
        user.set_password(dev_password)
        user.save(update_fields=["password"])

    if role_name:
        role = Role.objects.filter(company=company, name=role_name).first()
        if role is not None:
            UserRole.objects.get_or_create(company=company, user=user, role=role)
    return user


def _seed_tenant_ops_and_auth(
    *,
    company: Company,
    domain_tag: str,
    users: list[User],
    admin_user: User,
) -> None:
    now = timezone.now()
    for idx, usr in enumerate(users[:10], start=1):
        cred_hash = _sha256_hex(f"showcase-passkey:{company.slug}:{usr.email}:{usr.portal_type}")
        PasskeyCredential.objects.get_or_create(
            credential_id_hash=cred_hash,
            defaults={
                "company": company,
                "user": usr,
                "credential_id": f"synth-cred-{idx:02d}-{company.slug[:6]}",
                "public_key": f"synth-pubkey-cose-{cred_hash[:24]}",
                "sign_count": idx,
                "transports_json": ["internal", "hybrid"],
                "device_label": f"Windows Hello / Passkey #{idx}",
                "is_active": True,
                "last_used_at": now - timedelta(days=idx),
            },
        )

    for idx, usr in enumerate(users[:10], start=1):
        code_hash = _sha256_hex(f"showcase-setup-code:{company.slug}:{idx}")
        SetupCodeChallenge.objects.get_or_create(
            company=company,
            user=usr,
            code_hash=code_hash,
            defaults={
                "issued_by": admin_user,
                "portal_scope": usr.portal_type,
                "expires_at": now + timedelta(hours=24),
                "consumed_at": None if idx % 2 == 1 else now - timedelta(hours=2),
            },
        )

    consent_specs = [
        ConsentRecord.ConsentType.DATA_USE,
        ConsentRecord.ConsentType.PROCTORING,
        ConsentRecord.ConsentType.RECORDING,
    ]
    for idx, usr in enumerate(users):
        if usr.portal_type == PortalType.CANDIDATE:
            for c_type in consent_specs:
                if not ConsentRecord.objects.filter(
                    company=company, user=usr, consent_type=c_type
                ).exists():
                    ConsentRecord.objects.create(
                        company=company,
                        user=usr,
                        consent_type=c_type,
                        accepted=True,
                        policy_version="dpdp-2023-v1",
                        user_agent="SyntheticDemoSeeder/1.0",
                    )
        elif idx < 5 and not ConsentRecord.objects.filter(
            company=company, user=usr, consent_type=ConsentRecord.ConsentType.DATA_USE
        ).exists():
            ConsentRecord.objects.create(
                company=company,
                user=usr,
                consent_type=ConsentRecord.ConsentType.DATA_USE,
                accepted=True,
                policy_version="dpdp-2023-v1",
            )

    extra_templates = [
        (
            "email",
            "aptitude_invite",
            "Aptitude Assessment Portal Link",
            "en",
            "{{company_name}} — Proctored Aptitude Assessment Ready",
            "Open the authenticated portal to start your aptitude test: {{portal_url}}",
        ),
        (
            "email",
            "round1_ai_invite",
            "Round 1 AI Interview Link",
            "en",
            "{{company_name}} — Book Your Round 1 AI Interview",
            "Select your slot inside the Candidate Portal: {{portal_url}}",
        ),
        (
            "email",
            "round2_coding_invite",
            "Round 2 Coding Workspace Link",
            "en",
            "{{company_name}} — Round 2 Coding Assessment Invited",
            "Open your Round 2 coding workspace securely in the portal: {{portal_url}}",
        ),
        (
            "email",
            "hr_interview_invite",
            "HR Final Interview Link",
            "en",
            "{{company_name}} — HR Interview Scheduled",
            "Review schedule & meeting details in Candidate Portal: {{portal_url}}",
        ),
        (
            "email",
            "offer_day5_reminder",
            "Offer Expiry Day-5 Reminder Link",
            "en",
            "{{company_name}} — Reminder: Offer Letter Awaiting Response",
            "Review and confirm your offer in Candidate Portal: {{portal_url}}",
        ),
        (
            "email",
            "onboarding_doc_reupload",
            "Onboarding Document Re-Upload Link",
            "en",
            "{{company_name}} — Document Verification Follow-Up",
            "Check HR notes and re-upload your document in portal: {{portal_url}}",
        ),
        (
            "whatsapp",
            "status_portal_link",
            "Inbound Status Reply (English)",
            "en",
            "",
            "Check live application updates securely in your portal: {{portal_url}}",
        ),
        (
            "whatsapp",
            "status_portal_link",
            "Inbound Status Reply (Tamil)",
            "ta",
            "",
            "உங்கள் விண்ணப்ப நிலையை போர்ட்டலில் சரிபார்க்கவும்: {{portal_url}}",
        ),
        (
            "whatsapp",
            "status_portal_link",
            "Inbound Status Reply (Hindi)",
            "hi",
            "",
            "अपने आवेदन की स्थिति पोर्टल में देखें: {{portal_url}}",
        ),
    ]
    for channel, code, name, lang, subject, body in extra_templates:
        MessageTemplate.objects.get_or_create(
            company=company,
            channel=channel,
            code=code,
            language=lang,
            defaults={"name": name, "subject": subject, "body": body, "is_active": True},
        )

    notif_specs = [
        (PortalType.STAFF, "12 open & pipeline jobs active", Notification.Channel.IN_APP),
        (PortalType.STAFF, "3 candidates flagged for aptitude integrity review", Notification.Channel.IN_APP),  # noqa: E501
        (PortalType.STAFF, "Client shared candidate shortlist feedback posted", Notification.Channel.EMAIL),  # noqa: E501
        (PortalType.STAFF, "Day-5 offer reminder queued for pending acceptance", Notification.Channel.EMAIL),  # noqa: E501
        (PortalType.CLIENT, "2 new vetted candidates shared for client approval", Notification.Channel.IN_APP),  # noqa: E501
        (PortalType.CANDIDATE, "Your formal offer letter is ready for Passkey acceptance", Notification.Channel.EMAIL),  # noqa: E501
        (PortalType.CANDIDATE, "Round 1 AI interview slot confirmed",
         Notification.Channel.WHATSAPP),
        (PortalType.CANDIDATE, "Aptitude invite ready — check pre-flight camera/mic check", Notification.Channel.IN_APP),  # noqa: E501
        (PortalType.STAFF, "90-day DPDP recording retention sweep completed", Notification.Channel.IN_APP),  # noqa: E501
        (PortalType.STAFF, "Apache Superset v_report_* live metrics refreshed", Notification.Channel.IN_APP),  # noqa: E501
    ]
    for idx, (scope, title, chan) in enumerate(notif_specs, start=1):
        recipient = next((u for u in users if u.portal_type == scope), admin_user)
        if not Notification.objects.filter(company=company, title=title).exists():
            Notification.objects.create(
                company=company,
                recipient_user=recipient,
                portal_scope=scope,
                title=title,
                message=f"[Showcase #{idx}] Workflow update generated for {company.name}.",
                channel=chan,
                is_read=(idx % 3 == 0),
                read_at=(now - timedelta(hours=idx) if idx % 3 == 0 else None),
            )

    dispatch_specs = [
        ("email", "portal_link_update", "mock", "sent"),
        ("email", "aptitude_invite", "mock", "sent"),
        ("email", "round1_ai_invite", "mock", "sent"),
        ("email", "round2_coding_invite", "mock", "sent"),
        ("email", "hr_interview_invite", "mock", "sent"),
        ("email", "offer_day5_reminder", "mock", "sent"),
        ("email", "onboarding_doc_reupload", "mock", "sent"),
        ("whatsapp", "welcome_greeting", "mock", "sent"),
        ("whatsapp", "status_portal_link", "mock", "sent"),
        ("whatsapp", "welcome_greeting", "mock", "delivered"),
    ]
    for idx, (chan, tpl_code, mode, st) in enumerate(dispatch_specs, start=1):
        idem = f"showcase-dispatch-{company.slug}-{idx:02d}"
        MessageDispatchLog.objects.get_or_create(
            idempotency_key=idem,
            defaults={
                "company": company,
                "channel": chan,
                "recipient_masked": f"s***{idx:02d}@{domain_tag}" if chan == "email" else f"+91******{1000+idx}",  # noqa: E501
                "template_code": tpl_code,
                "mode": mode,
                "status": st,
            },
        )

    audit_specs = [
        ("job.published", "jobs", "Approved and published requisition to career board"),
        ("screening.override", "candidates", "Recruiter approved borderline project profile"),
        ("aptitude.integrity_cleared", "aptitude", "Cleared single minor gaze flag as Valid"),
        ("interview.completed", "interviews", "Round 1 AI transcript & scorecard archived"),
        ("assessment.plagiarism_reviewed", "assessments", "Verified Round 2 code similarity check"),
        ("offer.approved", "offers", "HR Manager approved CTC breakup for release"),
        ("offer.accepted", "offers", "Candidate confirmed offer via WebAuthn Passkey"),
        ("privacy.retention_sweep", "privacy", "Executed 90-day recording retention cleanup"),
    ]
    if AuditLog.objects.filter(company=company).count() < 10:
        for action, module, reason in audit_specs:
            record_audit_event(
                company=company,
                actor_user=admin_user,
                action=f"showcase.{action}",
                module=module,
                target_type="Company",
                target_id=str(company.id),
                reason=reason,
                metadata={"showcase": True},
            )


def _seed_showcase_jobs_and_ingestion(
    *,
    company: Company,
    prefix: str,
    recruiter: User,
    hr_manager: User,
    is_agency: bool,
) -> tuple[list[Job], dict[str, JobSource]]:
    sources = ensure_default_sources(company)
    source_costs = {
        "linkedin_feed": 45000,
        "naukri_feed": 32000,
        "indeed_feed": 18000,
        "referral": 15000,
        "whatsapp": 6000,
        "career_page": 5000,
        "email_ingestion": 2500,
        "bulk_upload": 2000,
    }
    for code, cost in source_costs.items():
        if code in sources and sources[code].cost_amount_inr == 0:
            sources[code].cost_amount_inr = cost
            sources[code].save(update_fields=["cost_amount_inr"])

    job_specs = [
        (
            f"fullstack-react-ts-{prefix}",
            "Full-Stack React & TypeScript Engineer",
            "Engineering",
            ["React", "TypeScript", "Tailwind CSS", "Python", "PostgreSQL"],
            2, 6, 1200000, 2200000, "Bengaluru / Hybrid", 3, True, JobStatus.OPEN,
        ),
        (
            f"java-microservices-arch-{prefix}",
            "Java Spring Boot Microservices Architect",
            "Platform",
            ["Java", "Spring Boot", "PostgreSQL", "Docker", "Kubernetes"],
            5, 10, 2200000, 3600000, "Hyderabad / Hybrid", 2, False, JobStatus.OPEN,
        ),
        (
            f"data-analytics-bi-{prefix}",
            "Data & BI Analytics Engineer (Superset / SQL)",
            "Data & BI",
            ["SQL", "PostgreSQL", "Python", "Apache Superset", "ETL"],
            2, 5, 1000000, 1800000, "Pune / Hybrid", 2, False, JobStatus.OPEN,
        ),
        (
            f"ai-ml-nlp-engineer-{prefix}",
            "Applied AI / LLM & Speech Engineer",
            "Applied AI",
            ["Python", "Gemini", "Azure OpenAI", "NLP", "FastAPI"],
            2, 6, 1600000, 2800000, "Chennai / Remote", 2, True, JobStatus.OPEN,
        ),
        (
            f"cloud-devops-azure-{prefix}",
            "Cloud & DevOps Engineer (Azure / Linux)",
            "Infrastructure",
            ["Azure", "Docker", "PostgreSQL", "GitHub Actions", "Linux"],
            3, 7, 1500000, 2600000, "Bengaluru / Hybrid", 2, False, JobStatus.OPEN,
        ),
        (
            f"qa-playwright-lead-{prefix}",
            "SDET & Playwright Automation Lead",
            "Quality Engineering",
            ["Playwright", "TypeScript", "Python", "Pytest", "CI/CD"],
            3, 6, 1100000, 1900000, "Coimbatore / Hybrid", 1, False, JobStatus.OPEN,
        ),
        (
            f"product-ui-tailwind-{prefix}",
            "UI/UX Engineer (Tailwind CSS & Accessibility)",
            "Design",
            ["HTML", "CSS", "Tailwind CSS", "React", "WCAG"],
            2, 5, 900000, 1500000, "Chennai / Hybrid", 1, False, JobStatus.PENDING_APPROVAL,
        ),
        (
            f"flutter-mobile-dev-{prefix}",
            "Senior Flutter Mobile Engineer",
            "Mobile",
            ["Flutter", "Dart", "REST API", "WebAuthn", "SQLite"],
            3, 6, 1200000, 2000000, "Bengaluru / Remote", 2, False, JobStatus.PENDING_APPROVAL,
        ),
        (
            f"appsec-dpdp-analyst-{prefix}",
            "Application Security & DPDP Compliance Analyst",
            "Security",
            ["AppSec", "OWASP", "DPDP", "Python", "PostgreSQL"],
            2, 5, 1300000, 2100000, "Mumbai / Hybrid", 1, False, JobStatus.DRAFT,
        ),
        (
            f"enterprise-solutions-arch-{prefix}",
            "Enterprise Staffing Solutions Architect",
            "Advisory",
            ["Architecture", "PostgreSQL", "Azure", "Stakeholder Management"],
            6, 12, 2500000, 4000000, "Mumbai / Hybrid", 1, False, JobStatus.ON_HOLD,
        ),
        (
            f"backend-trainee-cohort-{prefix}",
            "Graduate Python Backend Cohort (2026)",
            "Engineering",
            ["Python", "SQL", "Git", "Django"],
            0, 2, 600000, 900000, "Chennai / Onsite", 4, False, JobStatus.CLOSED_FILLED,
        ),
        (
            f"legacy-system-support-{prefix}",
            "Legacy System Migration Support Specialist",
            "Operations",
            ["Linux", "SQL", "Bash", "Monitoring"],
            2, 5, 700000, 1100000, "Pune / Onsite", 1, False, JobStatus.CLOSED_CANCELLED,
        ),
    ]

    rounds_template = [
        {"round_number": 1, "round_type": JobRoundType.SCREENING, "name": "AI Resume Screening", "pass_mark": 60, "duration_minutes": 0},  # noqa: E501
        {"round_number": 2, "round_type": JobRoundType.APTITUDE, "name": "Proctored Aptitude Test", "pass_mark": 51, "duration_minutes": 30},  # noqa: E501
        {"round_number": 3, "round_type": JobRoundType.AI_ROUND_1, "name": "AI Voice Interview (Round 1)", "pass_mark": 60, "duration_minutes": 25},  # noqa: E501
        {"round_number": 4, "round_type": JobRoundType.ROUND_2_PRACTICAL, "name": "Round 2 Coding & Practical", "pass_mark": 60, "duration_minutes": 60},  # noqa: E501
        {"round_number": 5, "round_type": JobRoundType.CLIENT_REVIEW, "name": "Client Review", "pass_mark": 60, "duration_minutes": 0, "is_required": is_agency},  # noqa: E501
        {"round_number": 6, "round_type": JobRoundType.HR_INTERVIEW, "name": "HR Final Interview", "pass_mark": 60, "duration_minutes": 30},  # noqa: E501
    ]

    for (
        slug, title, dept, skills, min_exp, max_exp,
        s_min, s_max, loc, openings, blind, target_status,
    ) in job_specs:
        if not Job.objects.filter(company=company, slug=slug).exists():
            job = create_job_with_rounds(
                company=company,
                created_by=recruiter,
                validated_data={
                    "title": title,
                    "slug": slug,
                    "department": dept,
                    "description": (
                        f"{title} — PostgreSQL-backed recruitment workflow with evidence-based AI "
                        "screening, proctored aptitude, Round 1 AI interview, Round 2 practical, "
                        "and HR confirmation."
                    ),
                    "skills_json": skills,
                    "min_experience_years": min_exp,
                    "max_experience_years": max_exp,
                    "qualification": "B.E / B.Tech / MCA / M.Sc",
                    "salary_min_inr": s_min,
                    "salary_max_inr": s_max,
                    "location": loc,
                    "openings_count": openings,
                    "is_agency_job": is_agency,
                    "blind_screening_enabled": blind,
                },
                rounds_data=rounds_template,
            )
            if target_status == JobStatus.PENDING_APPROVAL:
                transition_job_status(
                    job=job, to_status=JobStatus.PENDING_APPROVAL, actor=recruiter,
                    reason="Showcase requisition submitted for approval",
                )
            elif target_status != JobStatus.DRAFT:
                transition_job_status(
                    job=job, to_status=JobStatus.PENDING_APPROVAL, actor=recruiter,
                    reason="Showcase submission",
                )
                transition_job_status(
                    job=job, to_status=JobStatus.OPEN, actor=hr_manager,
                    reason="Showcase approval & publish", approve_and_publish=True,
                )
                if target_status in {
                    JobStatus.ON_HOLD, JobStatus.CLOSED_FILLED, JobStatus.CLOSED_CANCELLED
                }:
                    transition_job_status(
                        job=job, to_status=target_status, actor=hr_manager,
                        reason=f"Showcase job status set to {target_status}",
                    )

    return list(Job.objects.filter(company=company).order_by("slug")), sources


def _create_or_get_candidate(
    *,
    company: Company,
    email: str,
    full_name: str,
    phone: str,
    portal_user: User | None,
    location: str,
    exp_years: float,
    role: str,
    prev_company: str,
    qualification: str,
    college: str,
    expected_ctc: int,
    notice_days: int,
    skills: list[str],
    source_code: str,
) -> Candidate:
    validate_synthetic_identity(email, phone)
    cand = Candidate.find_by_email(company, email)
    if cand is None:
        cand = Candidate(
            company=company,
            portal_user=portal_user,
            full_name=full_name,
            email=email,
            primary_source_code=source_code,
            location=location,
            total_experience_years=exp_years,
            current_role=role,
            current_company=prev_company,
            highest_qualification=qualification,
            college_name=college,
            expected_ctc_inr=expected_ctc,
            notice_period_days=notice_days,
            availability="Available within notice period; open to hybrid",
            summary=f"{full_name} — {exp_years} yrs in {', '.join(skills[:4])}.",
            projects_json=[
                {"title": f"{skills[0]} Multi-Tenant Service", "impact": "Reduced p95 latency 38%"},
                {"title": f"{skills[1]} Automated Pipeline", "impact": "Zero downtime rollout"},
            ],
            work_history_json=[
                {"company": prev_company, "role": role, "from": "2022-04", "to": "Present"},
            ],
            parsed_cv_text=(
                f"Name: {full_name}\nRole: {role} at {prev_company}\n"
                f"Location: {location}\nExperience: {exp_years} years\n"
                f"Skills: {', '.join(skills)}\nEducation: {qualification}, {college}"
            ),
            parsed_cv_source="ai_service_gemini_mock",
            parsed_cv_at=timezone.now() - timedelta(days=5),
        )
        cand.set_phone(phone)
        cand.full_clean()
        cand.save()
    elif portal_user and not cand.portal_user_id:
        cand.portal_user = portal_user
        cand.save(update_fields=["portal_user"])

    for idx, skill in enumerate(skills):
        CandidateSkill.objects.get_or_create(
            company=company,
            candidate=cand,
            normalized_name=skill.strip().lower(),
            defaults={
                "name": skill.strip(),
                "proficiency": "expert" if idx < 2 else "intermediate",
                "years_experience": max(1.0, round(exp_years - idx * 0.4, 1)),
                "source": "cv_parsed",
                "is_verified": idx < 2,
            },
        )
    return cand


def _create_or_get_application(
    *,
    company: Company,
    job: Job,
    candidate: Candidate,
    source: JobSource | None,
    created_by: User,
    target_status: str,
    note: str = "",
    duplicate_detected: bool = False,
) -> Application:
    app = Application.objects.filter(company=company, job=job, candidate=candidate).first()
    if app is not None:
        return app

    app = Application.objects.create(
        company=company,
        job=job,
        candidate=candidate,
        source=source,
        created_by=created_by,
        status=target_status,
        duplicate_detected=duplicate_detected,
        duplicate_match_reason=(
            "Phone + email HMAC matched pool record" if duplicate_detected else ""
        ),
        notes=note,
        consent_accepted=True,
    )
    stored = store_cv_bytes(
        company_id=str(company.id),
        application_id=str(app.id),
        filename=f"{candidate.full_name.lower().replace(' ', '_')}_cv.pdf",
        content_type="application/pdf",
        raw_bytes=_MINIMAL_PDF,
    )
    app.cv_file_path = stored.relative_path
    app.cv_original_filename = stored.original_filename
    app.cv_content_type = stored.content_type
    app.cv_size_bytes = stored.size_bytes
    app.cv_sha256 = stored.sha256
    app.save(
        update_fields=[
            "cv_file_path", "cv_original_filename", "cv_content_type",
            "cv_size_bytes", "cv_sha256",
        ]
    )
    ApplicationStatusHistory.objects.create(
        company=company,
        application=app,
        from_status=ApplicationStatus.APPLIED,
        to_status=target_status,
        changed_by=created_by,
        reason=f"Showcase pipeline seeded at stage {target_status}",
    )
    return app


def _ensure_screening(
    *,
    company: Company,
    app: Application,
    score: float,
    outcome: str,
    actor: User,
    fake_flagged: bool = False,
    override_reason: str = "",
) -> ScreeningResult:
    existing = ScreeningResult.objects.filter(company=company, application=app).first()
    if existing is not None:
        return existing

    ai_eval = AIEvaluation.objects.create(
        company=company,
        module="candidates",
        operation="match",
        target_type="Application",
        target_id=str(app.id),
        adapter_mode="mock",
        model_version="gemini-2.5-flash-mock",
        prompt_version="v1",
        score=score,
        reason=f"Evidence match {score}% for {app.job.title}.",
        evidence_json={"skills_overlap": app.job.skills_json[:3], "blind": app.job.blind_screening_enabled},  # noqa: E501
        prompt_tokens=620,
        completion_tokens=190,
        estimated_cost_inr=Decimal("0.0420"),
    )
    skills = list(app.job.skills_json or ["Python", "PostgreSQL"])
    matched = skills[:3] if score >= 60 else skills[:1]
    missing = skills[3:] if score >= 60 else skills[1:]
    return ScreeningResult.objects.create(
        company=company,
        job=app.job,
        application=app,
        candidate=app.candidate,
        ai_evaluation=ai_eval,
        model_version="gemini-2.5-flash-mock",
        match_score=score,
        component_scores_json={
            "skills": round(score * 0.4, 1),
            "experience": round(score * 0.25, 1),
            "projects": round(score * 0.15, 1),
            "qualification": round(score * 0.10, 1),
            "other_requirements": round(score * 0.10, 1),
        },
        matched_skills_json=matched,
        missing_skills_json=missing,
        experience_gap_years=0.0 if score >= 60 else 1.5,
        evidence_lines_json=[f"CV line cites production usage of {s}" for s in matched],
        reason_summary=f"Automated weighted screening scored {score}/100 against {app.job.title}.",
        recommended_outcome=outcome,
        final_outcome=outcome,
        fake_cv_flagged=fake_flagged,
        fake_cv_flags_json=(
            ["Overlapping full-time dates detected (2023-06 to 2024-03)", "79% template phrasing"]
            if fake_flagged
            else []
        ),
        similarity_score=0.79 if fake_flagged else 0.12,
        overridden_by=actor if override_reason else None,
        override_reason=override_reason,
        overridden_at=timezone.now() - timedelta(days=2) if override_reason else None,
    )


def seed_showcase_demo_data(*, dev_password: str) -> dict[str, int]:
    """Populate rich synthetic demo records across all CRM modules for Acme and Horizon."""
    with transaction.atomic():
        acme = Company.objects.filter(slug="acme-staffing-synth").first()
        horizon = Company.objects.filter(slug="horizon-tech-synth").first()
        if acme is None or horizon is None:
            raise RuntimeError("Run base seed_synthetic_data before seed_showcase_demo_data.")

        # ------------------------------------------------------------------
        # 1. Extra Staff, Clients & Candidates for Acme & Horizon
        # ------------------------------------------------------------------
        acme_admin = User.objects.get(company=acme, email="admin@acme.example.test", portal_type=PortalType.STAFF)  # noqa: E501
        acme_hr = User.objects.get(company=acme, email="hrmanager@acme.example.test", portal_type=PortalType.STAFF)  # noqa: E501
        acme_recruiter = User.objects.get(company=acme, email="recruiter@acme.example.test", portal_type=PortalType.STAFF)  # noqa: E501
        acme_interviewer = User.objects.get(company=acme, email="interviewer@acme.example.test", portal_type=PortalType.STAFF)  # noqa: E501
        acme_client_usr1 = User.objects.get(company=acme, email="client@acme.example.test", portal_type=PortalType.CLIENT)  # noqa: E501
        acme_cand_primary = User.objects.get(company=acme, email="candidate@acme.example.test", portal_type=PortalType.CANDIDATE)  # noqa: E501

        acme_recruiter2 = _get_or_create_user(
            company=acme, email="recruiter2@acme.example.test", full_name="Siddharth Synth (Acme Recruiter II)",  # noqa: E501
            portal_type=PortalType.STAFF, phone="+919000000108", dev_password=dev_password,
            role_name="Recruiter", department="Engineering Staffing",
        )
        acme_interviewer2 = _get_or_create_user(
            company=acme, email="interviewer2@acme.example.test", full_name="Priya Synth (Acme Panelist)",  # noqa: E501
            portal_type=PortalType.STAFF, phone="+919000000109", dev_password=dev_password,
            role_name="Interviewer", department="Architecture",
        )
        acme_client_usr2 = _get_or_create_user(
            company=acme, email="client2@acme.example.test", full_name="Ananya Synth (FinPay Client)",  # noqa: E501
            portal_type=PortalType.CLIENT, phone="+919000000110", dev_password=dev_password,
            role_name="Client",
        )

        # ------------------------------------------------------------------
        # 2. Jobs across every status + Email Ingestion
        # ------------------------------------------------------------------
        acme_jobs, acme_sources = _seed_showcase_jobs_and_ingestion(
            company=acme, prefix="acme", recruiter=acme_recruiter,
            hr_manager=acme_hr, is_agency=True,
        )
        open_acme_jobs = [j for j in acme_jobs if j.status == JobStatus.OPEN]

        # ------------------------------------------------------------------
        # 3. 18 Showcase Candidates in Acme across every workflow stage
        # ------------------------------------------------------------------
        candidate_blueprints = [
            # idx 0 -> Primary demo candidate login (Kavya Synth) placed across multiple active candidate-portal stages!  # noqa: E501
            ("candidate@acme.example.test", "Kavya Synth (Acme Candidate)", "+919000000107", acme_cand_primary, "Chennai", 4.5, "Senior Backend Developer", "CloudPulse India", "B.E Computer Science", "Anna University", 1800000, 30, ["Python", "Django", "DRF", "PostgreSQL", "Docker", "React"]),  # noqa: E501
            ("cand01.synth@acme.example.test", "Aarav Verma (Joined Synth)", "+919000001001", None, "Bengaluru", 5.5, "Lead Python Engineer", "FinStack Labs", "B.Tech CSE", "NIT Trichy", 2100000, 30, ["Python", "Django", "PostgreSQL", "Docker", "Redis-Free Cron"]),  # noqa: E501
            ("cand02.synth@acme.example.test", "Diya Nair (Joined Synth)", "+919000001002", None, "Bengaluru", 4.0, "Senior React Engineer", "ShopGrid Tech", "B.E CSE", "PSG Tech", 1750000, 15, ["React", "TypeScript", "Tailwind CSS", "Playwright", "REST"]),  # noqa: E501
            ("cand03.synth@acme.example.test", "Karthik Rajan (Joined Synth)", "+919000001003", None, "Chennai", 6.5, "Staff Java Architect", "PayCore Systems", "M.Tech SE", "VIT Vellore", 2800000, 30, ["Java", "Spring Boot", "PostgreSQL", "Kubernetes", "Kafka"]),  # noqa: E501
            ("cand04.synth@acme.example.test", "Sneha Iyer (Joined Synth)", "+919000001004", None, "Pune", 3.8, "Analytics Engineer", "MetricFlow Analytics", "B.Sc Statistics", "Pune University", 1450000, 30, ["SQL", "PostgreSQL", "Python", "Apache Superset", "dbt"]),  # noqa: E501
            ("cand05.synth@acme.example.test", "Rishi Kulkarni (Joined Synth)", "+919000001005", None, "Hyderabad", 4.2, "Applied ML Engineer", "VoiceMind AI", "M.Sc AI", "IIIT Hyderabad", 2250000, 30, ["Python", "Gemini", "NLP", "PyTorch", "FastAPI"]),  # noqa: E501
            ("cand06.synth@acme.example.test", "Meenakshi Sundaram (Onboarding Reminder)", "+919000001006", None, "Chennai", 5.0, "Azure DevOps Engineer", "InfraScale Pvt", "B.E ECE", "CEG Guindy", 1950000, 15, ["Azure", "Docker", "PostgreSQL", "Linux", "GitHub Actions"]),  # noqa: E501
            ("cand07.synth@acme.example.test", "Pranav Joshi (Not Joined Synth)", "+919000001007", None, "Bengaluru", 4.7, "SDET Lead", "QualiTest Labs", "B.Tech IT", "COEP Pune", 1600000, 30, ["Playwright", "TypeScript", "Python", "Pytest", "CI/CD"]),  # noqa: E501
            ("cand08.synth@acme.example.test", "Nandini Menon (Offer Accepted)", "+919000001008", None, "Kochi", 3.5, "Frontend TypeScript Dev", "PixelCraft Digital", "B.Tech CSE", "CUSAT", 1350000, 0, ["React", "TypeScript", "Tailwind CSS", "Vite", "Accessibility"]),  # noqa: E501
            ("cand09.synth@acme.example.test", "Varun Deshmukh (Offer Sent Day-5)", "+919000001009", None, "Mumbai", 5.2, "Backend API Specialist", "LedgerPay Systems", "B.E IT", "VJTI Mumbai", 2050000, 30, ["Python", "Django", "DRF", "PostgreSQL", "Security"]),  # noqa: E501
            ("cand10.synth@acme.example.test", "Harini Subramanian (HR Selected / Pending Offer)", "+919000001010", None, "Chennai", 4.1, "Full-Stack Developer", "CloudBridge India", "MCA", "NIT Surathkal", 1700000, 30, ["React", "Python", "Django", "PostgreSQL", "Tailwind CSS"]),  # noqa: E501
            ("cand11.synth@acme.example.test", "Aditya Sharma (HR Interview On Hold)", "+919000001011", None, "Delhi NCR", 6.0, "Principal Java Dev", "CoreBank Tech", "B.Tech CSE", "DTU Delhi", 2700000, 60, ["Java", "Spring Boot", "PostgreSQL", "Docker", "Microservices"]),  # noqa: E501
            ("cand12.synth@acme.example.test", "Pooja Reddy (Client Approved / Review)", "+919000001012", None, "Hyderabad", 3.9, "Data SQL Analyst", "InsightWare Labs", "B.Tech ECE", "OU Hyderabad", 1400000, 15, ["SQL", "PostgreSQL", "Apache Superset", "Python", "Data Modeling"]),  # noqa: E501
            ("cand13.synth@acme.example.test", "Gaurav Mehta (Round 2 / Plagiarism Review)", "+919000001013", None, "Ahmedabad", 4.4, "Python Cloud Developer", "BuildGrid SaaS", "B.E CSE", "Nirma University", 1650000, 30, ["Python", "Azure", "Docker", "PostgreSQL", "Pytest"]),  # noqa: E501
            ("cand14.synth@acme.example.test", "Ishita Chatterjee (Round 1 Completed)", "+919000001014", None, "Kolkata", 3.2, "NLP Junior Engineer", "TextPulse AI", "M.Tech CS", "Jadavpur University", 1500000, 15, ["Python", "NLP", "Gemini", "FastAPI", "Embeddings"]),  # noqa: E501
            ("cand15.synth@acme.example.test", "Suresh Babu (Integrity Frozen Strike 3)", "+919000001015", None, "Coimbatore", 4.0, "Software Engineer", "ApexSoft Works", "B.E CSE", "Amrita Vishwa", 1400000, 30, ["Python", "Django", "SQL", "REST", "Git"]),  # noqa: E501
            ("cand16.synth@acme.example.test", "Lavanya Krishnan (Recruiter Review / Fake CV Flag)", "+919000001016", None, "Madurai", 2.5, "Associate Developer", "QuickCode Studio", "B.Tech IT", "Thiagarajar CE", 1100000, 0, ["Python", "HTML", "CSS", "SQL", "React"]),  # noqa: E501
            ("cand17.synth@acme.example.test", "Deepak Malhotra (Not Qualified / Withdrawn)", "+919000001017", None, "Jaipur", 1.2, "Junior Support Trainee", "HelpDesk Pro", "BCA", "Rajasthan University", 750000, 15, ["HTML", "CSS", "Excel", "Support", "SQL"]),  # noqa: E501
        ]

        acme_cands: list[Candidate] = []
        acme_cand_users: list[User] = [acme_cand_primary]
        src_cycle = list(acme_sources.values())
        for idx, (
            email, name, phone, p_user, loc, exp, role, prev_co, qual, college,
            ctc, notice, skills,
        ) in enumerate(candidate_blueprints):
            portal_u = p_user or _get_or_create_user(
                company=acme, email=email, full_name=name, portal_type=PortalType.CANDIDATE,
                phone=phone, dev_password=dev_password, role_name="Candidate",
            )
            if portal_u not in acme_cand_users:
                acme_cand_users.append(portal_u)
            cand = _create_or_get_candidate(
                company=acme, email=email, full_name=name, phone=phone, portal_user=portal_u,
                location=loc, exp_years=exp, role=role, prev_company=prev_co,
                qualification=qual, college=college, expected_ctc=ctc, notice_days=notice,
                skills=skills, source_code=src_cycle[idx % len(src_cycle)].code,
            )
            acme_cands.append(cand)
            if idx < 12:
                cand.is_talent_pool = True
                cand.save(update_fields=["is_talent_pool"])
                TalentPoolEntry.objects.get_or_create(
                    company=acme,
                    candidate=cand,
                    defaults={
                        "added_by": acme_recruiter,
                        "category": ["Python & Backend", "Frontend React", "Data & AI", "Cloud & QA"][idx % 4],  # noqa: E501
                        "tags_json": skills[:3],
                        "notes": f"Showcase bench candidate in {loc}, notice {notice}d.",
                    },
                )

        # Seed Acme auth/passkey/setup-code/consent/templates/notifications/dispatches/audit logs
        acme_all_users = list(User.objects.filter(company=acme).order_by("created_at"))
        _seed_tenant_ops_and_auth(
            company=acme,
            domain_tag="acme.example.test",
            users=acme_all_users,
            admin_user=acme_admin,
        )

        # Create 26 Acme Applications spanning EVERY single ApplicationStatus
        app_plan = [
            # Primary candidate (Kavya) has 4 distinct jobs across Candidate Portal workflows!
            (acme_cands[0], open_acme_jobs[0], "linkedin_feed", ApplicationStatus.OFFER_SENT, 88.5, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[0], open_acme_jobs[1], "career_page", ApplicationStatus.ROUND_1_SCHEDULED, 84.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[0], open_acme_jobs[3], "whatsapp", ApplicationStatus.APTITUDE_INVITED, 79.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[0], open_acme_jobs[4], "referral", ApplicationStatus.ROUND_1_PASSED, 86.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            # Showcase full pipeline stages 1..17
            (acme_cands[1], open_acme_jobs[0], "linkedin_feed", ApplicationStatus.JOINED, 93.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[2], open_acme_jobs[1], "naukri_feed", ApplicationStatus.JOINED, 91.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[3], open_acme_jobs[2], "referral", ApplicationStatus.JOINED, 92.5, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[4], open_acme_jobs[3], "indeed_feed", ApplicationStatus.JOINED, 89.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[5], open_acme_jobs[4], "linkedin_feed", ApplicationStatus.JOINED, 90.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[6], open_acme_jobs[5], "naukri_feed", ApplicationStatus.OFFER_ACCEPTED, 85.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[7], open_acme_jobs[6], "indeed_feed", ApplicationStatus.OFFER_ACCEPTED, 83.5, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[8], open_acme_jobs[1], "career_page", ApplicationStatus.OFFER_ACCEPTED, 82.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[9], open_acme_jobs[0], "email_ingestion", ApplicationStatus.OFFER_SENT, 84.5, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[10], open_acme_jobs[1], "linkedin_feed", ApplicationStatus.SELECTED, 87.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[11], open_acme_jobs[2], "naukri_feed", ApplicationStatus.HR_INTERVIEW, 81.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[12], open_acme_jobs[3], "referral", ApplicationStatus.CLIENT_APPROVED, 80.5, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[13], open_acme_jobs[5], "bulk_upload", ApplicationStatus.ROUND_2_PASSED, 78.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[14], open_acme_jobs[4], "whatsapp", ApplicationStatus.ROUND_1_PASSED, 76.5, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[15], open_acme_jobs[0], "indeed_feed", ApplicationStatus.UNDER_INTEGRITY_REVIEW, 74.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[16], open_acme_jobs[1], "naukri_feed", ApplicationStatus.SCREENED, 54.0, ScreeningOutcome.RECRUITER_REVIEW, True, "Approved borderline hands-on portfolio after recruiter check"),  # noqa: E501
            (acme_cands[17], open_acme_jobs[2], "career_page", ApplicationStatus.NOT_QUALIFIED, 31.0, ScreeningOutcome.NOT_QUALIFIED, False, ""),  # noqa: E501
            # Side & remaining progression statuses so EVERY enum value exists!
            (acme_cands[10], open_acme_jobs[0], "bulk_upload", ApplicationStatus.APPLIED, 62.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[11], open_acme_jobs[5], "career_page", ApplicationStatus.PROFILE_COMPLETE, 68.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[12], open_acme_jobs[0], "whatsapp", ApplicationStatus.SHORTLISTED, 75.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[13], open_acme_jobs[0], "naukri_feed", ApplicationStatus.APTITUDE_PASSED, 77.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[14], open_acme_jobs[0], "linkedin_feed", ApplicationStatus.NO_SHOW, 72.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[15], open_acme_jobs[6], "indeed_feed", ApplicationStatus.OFFER_DECLINED, 80.0, ScreeningOutcome.SHORTLISTED, False, ""),  # noqa: E501
            (acme_cands[16], open_acme_jobs[3], "career_page", ApplicationStatus.ON_HOLD, 57.0, ScreeningOutcome.RECRUITER_REVIEW, False, ""),  # noqa: E501
            (acme_cands[17], open_acme_jobs[6], "email_ingestion", ApplicationStatus.WITHDRAWN, 48.0, ScreeningOutcome.RECRUITER_REVIEW, False, ""),  # noqa: E501
            (acme_cands[17], open_acme_jobs[5], "naukri_feed", ApplicationStatus.REJECTED, 44.0, ScreeningOutcome.REJECTED, True, ""),  # noqa: E501
        ]

        acme_apps: list[Application] = []
        for idx, (cand, job, src_code, app_st, s_score, s_out, fake_flag, ov_reason) in enumerate(app_plan):  # noqa: E501
            app = _create_or_get_application(
                company=acme, job=job, candidate=cand,
                source=acme_sources.get(src_code),
                created_by=acme_recruiter if idx % 2 == 0 else acme_recruiter2,
                target_status=app_st,
                note=f"Showcase application in {app_st} stage.",
                duplicate_detected=(idx == 21),
            )
            acme_apps.append(app)
            if app_st != ApplicationStatus.APPLIED:
                _ensure_screening(
                    company=acme, app=app, score=s_score, outcome=s_out,
                    actor=acme_recruiter, fake_flagged=fake_flag, override_reason=ov_reason,
                )

        # 12 Email Ingestion records across Acme
        for idx in range(1, 13):
            msg_id = f"<showcase-ingest-{idx:02d}@portal-feed.example.test>"
            target_app = acme_apps[idx % len(acme_apps)]
            EmailIngestionRecord.objects.get_or_create(
                company=acme,
                message_id=msg_id,
                defaults={
                    "sender_email": f"feed{idx:02d}@naukri-feed.example.test",
                    "subject": f"Application for {target_app.job.title}",
                    "job": target_app.job,
                    "application": target_app if idx <= 10 else None,
                    "status": (
                        "duplicate_flagged" if idx == 9
                        else ("unmatched_job" if idx > 10 else "processed")
                    ),
                },
            )

        # ------------------------------------------------------------------
        # 4. Multilingual Chatbot (EN / TA / HI) & Inbound WhatsApp Webhooks
        # ------------------------------------------------------------------
        chat_specs = [
            (ChatbotChannel.WEB, ChatbotLanguage.ENGLISH, ChatbotState.COMPLETED, False, False, acme_apps[0]),  # noqa: E501
            (ChatbotChannel.WEB, ChatbotLanguage.TAMIL, ChatbotState.COMPLETED, False, False, acme_apps[1]),  # noqa: E501
            (ChatbotChannel.WEB, ChatbotLanguage.HINDI, ChatbotState.COMPLETED, False, False, acme_apps[2]),  # noqa: E501
            (ChatbotChannel.WHATSAPP, ChatbotLanguage.ENGLISH, ChatbotState.COMPLETED, False, False, acme_apps[3]),  # noqa: E501
            (ChatbotChannel.WHATSAPP, ChatbotLanguage.TAMIL, ChatbotState.HANDOFF, True, False, acme_apps[14]),  # noqa: E501
            (ChatbotChannel.WHATSAPP, ChatbotLanguage.HINDI, ChatbotState.HANDOFF, True, True, acme_apps[15]),  # noqa: E501
            (ChatbotChannel.WEB, ChatbotLanguage.ENGLISH, ChatbotState.COLLECT_SKILLS, False, False, None),  # noqa: E501
            (ChatbotChannel.WEB, ChatbotLanguage.ENGLISH, ChatbotState.COLLECT_EXPECTED_SALARY, False, False, None),  # noqa: E501
            (ChatbotChannel.WHATSAPP, ChatbotLanguage.ENGLISH, ChatbotState.COLLECT_CV, False, False, None),  # noqa: E501
            (ChatbotChannel.WHATSAPP, ChatbotLanguage.TAMIL, ChatbotState.GREETING, False, False, None),  # noqa: E501
            (ChatbotChannel.WEB, ChatbotLanguage.HINDI, ChatbotState.COLLECT_IDENTITY, False, False, None),  # noqa: E501
            (ChatbotChannel.WHATSAPP, ChatbotLanguage.ENGLISH, ChatbotState.HANDOFF, True, False, None),  # noqa: E501
        ]
        bot_greetings = {
            ChatbotLanguage.ENGLISH: "Hello! Welcome to Acme Career Assistant. Which role are you applying for?",  # noqa: E501
            ChatbotLanguage.TAMIL: "வணக்கம்! Acme வேலைவாய்ப்பு உதவியாளர். எந்த பதவிக்கு விண்ணப்பிக்கிறீர்கள்?",  # noqa: E501
            ChatbotLanguage.HINDI: "नमस्ते! Acme भर्ती सहायक में स्वागत है। आप किस पद के लिए आवेदन कर रहे हैं?",  # noqa: E501
        }
        for idx, (chan, lang, st, handoff, h_res, linked_app) in enumerate(chat_specs, start=1):
            ext_ref = f"showcase-chat-{chan}-{idx:02d}"
            cand = linked_app.candidate if linked_app else acme_cands[idx % len(acme_cands)]
            sess, created = ChatbotSession.objects.get_or_create(
                company=acme,
                channel=chan,
                external_user_ref=ext_ref,
                defaults={
                    "job": linked_app.job if linked_app else open_acme_jobs[idx % len(open_acme_jobs)],  # noqa: E501
                    "candidate": cand,
                    "application": linked_app,
                    "language": lang,
                    "identity_verified": False,
                    "state": st,
                    "collected_data_json": {
                        "target_role": (linked_app.job.title if linked_app else "Backend Engineer"),
                        "skills": ["Python", "PostgreSQL", "React"][: 2 + (idx % 2)],
                        "expected_ctc_inr": 1400000 + idx * 100000,
                        "notice_period_days": 30,
                        "consent_accepted": True,
                    },
                    "handoff_requested": handoff,
                    "handoff_reason": "Candidate requested recruiter salary clarification" if handoff else "",  # noqa: E501
                    "handoff_assigned_to": acme_recruiter if handoff else None,
                    "handoff_resolved": h_res,
                },
            )
            if created:
                ChatbotMessage.objects.create(
                    company=acme, session=sess, sender=ChatbotMessage.Sender.CANDIDATE,
                    language=lang, intent="inbound_greeting",
                    text=f"Hi, interested in {sess.job.title if sess.job else 'open roles'}.",
                    external_message_id=f"wamid.showcase.in.{idx:02d}",
                )
                ChatbotMessage.objects.create(
                    company=acme, session=sess, sender=ChatbotMessage.Sender.BOT,
                    language=lang, intent="prompt_next", text=bot_greetings[lang],
                    external_message_id=f"wamid.showcase.out.{idx:02d}",
                )
                ChatbotMessage.objects.create(
                    company=acme, session=sess, sender=ChatbotMessage.Sender.CANDIDATE,
                    language=lang, intent="share_skills",
                    text="4+ years Python, Django, PostgreSQL, notice 30 days.",
                )
            if chan == ChatbotChannel.WHATSAPP or idx <= 10:
                wamid = f"wamid.showcase.webhook.{idx:02d}"
                WhatsAppWebhookEvent.objects.get_or_create(
                    company=acme,
                    external_message_id=wamid,
                    defaults={
                        "from_phone": f"+919000009{idx:03d}",
                        "payload_sha256": _sha256_hex(wamid),
                        "signature_valid": True,
                        "processing_status": "processed",
                        "response_payload_json": {
                            "inbound_first": True, "session_id": str(sess.id),
                        },
                    },
                )

        # ------------------------------------------------------------------
        # 5. Aptitude Question Bank, Tests, Attempts & All 9 Violation Types
        # ------------------------------------------------------------------
        extra_questions = [
            ("React", QuestionDifficulty.EASY, "Which React hook manages local component state?", ["useState", "useMemo", "useId", "useDebugValue"], 0),  # noqa: E501
            ("PostgreSQL", QuestionDifficulty.EASY, "Which PostgreSQL command creates an automated reporting view?", ["CREATE OR REPLACE VIEW", "ALTER INDEX", "VACUUM VIEW", "TRUNCATE TABLE"], 0),  # noqa: E501
            ("Quantitative", QuestionDifficulty.EASY, "A pipeline screens 150 candidates in 3 minutes. What is the rate per minute?", ["30", "45", "50", "60"], 2),  # noqa: E501
            ("TypeScript", QuestionDifficulty.MEDIUM, "Which TypeScript keyword enforces exhaustive type narrowing on discriminated unions?", ["never", "void", "any", "unknown"], 0),  # noqa: E501
            ("Testing", QuestionDifficulty.MEDIUM, "Which Playwright feature isolates authenticated cookies between roles?", ["storageState", "evaluateHandle", "routeFromHAR", "coverage"], 0),  # noqa: E501
            ("PostgreSQL", QuestionDifficulty.MEDIUM, "Why disable server-side cursors with PgBouncer transaction pooling?", ["Transaction pooling reassigns server connections across statements", "It speeds up VACUUM", "It removes primary keys", "It enables MyISAM"], 0),  # noqa: E501
            ("Cloud", QuestionDifficulty.HARD, "Which HTTP response code returns when a webhook fails fail-closed secret configuration?", ["403/503 Fail Closed", "200 OK", "301 Redirect", "204 Accepted"], 0),  # noqa: E501
            ("Java", QuestionDifficulty.HARD, "Which Java concurrency construct stores thread-safe monotonically updated counters cleanly?", ["AtomicLong", "HashMap", "ArrayList", "SimpleDateFormat"], 0),  # noqa: E501
            ("DPDP", QuestionDifficulty.HARD, "Under India DPDP 2023 rules, what happens to interview recordings after 90 days?", ["Purge media recordings while retaining anonymized scores", "Delete audit logs", "Publish to career board", "Export plain passwords"], 0),  # noqa: E501
            ("Frontend", QuestionDifficulty.EASY, "Which Tailwind utility creates horizontal padding on mobile screens?", ["px-4", "my-4", "gap-x", "inset-y"], 0),  # noqa: E501
            ("APIs", QuestionDifficulty.MEDIUM, "Which HTTP header ensures idempotent retry protection on scheduled /jobs/* endpoints?", ["X-Idempotency-Key", "Accept-Language", "Cache-Control", "Origin"], 0),  # noqa: E501
            ("Security", QuestionDifficulty.HARD, "Why must WebAuthn offer acceptance record timestamp, device label, and client IP?", ["Non-repudiation audit trail for electronic acceptance", "Skip TLS", "Bypass RBAC", "Send email OTP"], 0),  # noqa: E501
        ]
        for topic, diff, qtxt, opts, ans_idx in extra_questions:
            Question.objects.get_or_create(
                company=acme,
                question_text=qtxt,
                defaults={
                    "created_by": acme_recruiter,
                    "topic": topic,
                    "difficulty": diff,
                    "options_json": opts,
                    "correct_option_index": ans_idx,
                    "marks": 1,
                },
            )
        acme_questions = list(Question.objects.filter(company=acme, is_active=True).order_by("created_at"))  # noqa: E501

        apt_tests: list[AptitudeTest] = []
        for job in open_acme_jobs + [j for j in acme_jobs if j.status == JobStatus.PENDING_APPROVAL]:  # noqa: E501
            t, _ = AptitudeTest.objects.get_or_create(
                company=acme,
                job=job,
                title=f"{job.title} — Aptitude Assessment",
                defaults={
                    "created_by": acme_recruiter,
                    "duration_minutes": 30,
                    "pass_mark_percent": 50.0,
                    "easy_count": 2,
                    "medium_count": 2,
                    "hard_count": 2,
                },
            )
            apt_tests.append(t)

        # 12 TestAttempts covering every AttemptStatus, IntegrityReviewStatus & all 9 ViolationTypes
        attempt_specs = [
            (acme_apps[2], AptAttemptStatus.INVITED, 0.0, False, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[4], AptAttemptStatus.SUBMITTED, 90.0, True, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[5], AptAttemptStatus.SUBMITTED, 85.0, True, True, 1, 95.0, IntegrityReviewStatus.CLEARED_VALID, "Single brief looking-away movement verified valid.", [ViolationType.LOOKING_AWAY]),  # noqa: E501
            (acme_apps[6], AptAttemptStatus.SUBMITTED, 80.0, True, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[7], AptAttemptStatus.SUBMITTED, 83.3, True, True, 1, 90.0, IntegrityReviewStatus.CLEARED_VALID, "Verified background noise false positive.", [ViolationType.TALKING_NOISE]),  # noqa: E501
            (acme_apps[8], AptAttemptStatus.SUBMITTED, 88.0, True, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[9], AptAttemptStatus.SUBMITTED, 78.0, True, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[18], AptAttemptStatus.FROZEN, 62.0, False, True, 3, 55.0, IntegrityReviewStatus.PENDING_REVIEW, "", [ViolationType.NO_FACE, ViolationType.TAB_SWITCH, ViolationType.COPY_PASTE]),  # noqa: E501
            (acme_apps[20], AptAttemptStatus.SUBMITTED, 33.3, False, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[24], AptAttemptStatus.SUBMITTED, 75.0, True, True, 2, 70.0, IntegrityReviewStatus.CLEARED_VALID, "Screen share re-connected within 8 seconds.", [ViolationType.FULLSCREEN_EXIT, ViolationType.SCREEN_SHARE_STOPPED]),  # noqa: E501
            (acme_apps[28], AptAttemptStatus.EXPIRED, 0.0, False, False, 0, 100.0, IntegrityReviewStatus.NOT_REQUIRED, None, []),  # noqa: E501
            (acme_apps[29], AptAttemptStatus.TERMINATED, 25.0, False, True, 3, 35.0, IntegrityReviewStatus.MALPRACTICE_REJECTED, "Multiple faces and phone detected on proctoring feed.", [ViolationType.MULTIPLE_FACES, ViolationType.PHONE_DETECTED, ViolationType.TAB_SWITCH]),  # noqa: E501
        ]
        now = timezone.now()
        q_slice = acme_questions[:6]
        for idx, (
            app, st, score_pct, passed_flag, flagged, v_cnt, int_score, rev_st, rev_reason, v_types
        ) in enumerate(attempt_specs, start=1):
            tok = f"showcase-apt-{acme.slug[:4]}-{idx:02d}"
            test_obj = next((t for t in apt_tests if t.job_id == app.job_id), apt_tests[0])
            att, created = TestAttempt.objects.get_or_create(
                invite_token=tok,
                defaults={
                    "company": acme,
                    "test": test_obj,
                    "application": app,
                    "candidate": app.candidate,
                    "invited_by": acme_recruiter,
                    "invite_expires_at": now + timedelta(hours=72 if st != AptAttemptStatus.EXPIRED else -24),  # noqa: E501
                    "status": st,
                    "question_paper_json": [str(q.id) for q in q_slice],
                    "camera_ready": st != AptAttemptStatus.INVITED,
                    "microphone_ready": st != AptAttemptStatus.INVITED,
                    "screen_share_ready": st != AptAttemptStatus.INVITED,
                    "id_photo_checked": st != AptAttemptStatus.INVITED,
                    "rules_accepted": st != AptAttemptStatus.INVITED,
                    "recording_consent_accepted": st != AptAttemptStatus.INVITED,
                    "consent_recorded_at": now - timedelta(days=3) if st != AptAttemptStatus.INVITED else None,  # noqa: E501
                    "started_at": now - timedelta(days=3) if st not in {AptAttemptStatus.INVITED, AptAttemptStatus.EXPIRED} else None,  # noqa: E501
                    "submitted_at": now - timedelta(days=3, hours=-1) if st in {AptAttemptStatus.SUBMITTED, AptAttemptStatus.FROZEN, AptAttemptStatus.TERMINATED} else None,  # noqa: E501
                    "total_questions": len(q_slice),
                    "correct_count": round(len(q_slice) * (score_pct / 100.0)),
                    "wrong_count": len(q_slice) - round(len(q_slice) * (score_pct / 100.0)),
                    "skipped_count": 0,
                    "score_percentage": score_pct,
                    "total_time_seconds": 960,
                    "violation_count": v_cnt,
                    "integrity_score": int_score,
                    "is_flagged": flagged,
                    "strike_action_applied": ("freeze" if st == AptAttemptStatus.FROZEN else ("terminate" if st == AptAttemptStatus.TERMINATED else "")),  # noqa: E501
                    "integrity_review_status": rev_st,
                    "reviewed_by": acme_recruiter if rev_reason else None,
                    "review_decision_reason": rev_reason or "",
                    "reviewed_at": now - timedelta(days=2) if rev_reason else None,
                    "passed": passed_flag,
                },
            )
            if created and st != AptAttemptStatus.INVITED:
                if not att.id_photo_path:
                    id_path, _ = store_tenant_private_bytes(
                        company_id=str(acme.id), subdir="proctoring",
                        record_id=str(att.id), ext=".png", raw_bytes=_MINIMAL_PNG,
                    )
                    att.id_photo_path = id_path
                    att.save(update_fields=["id_photo_path"])
                corr_target = att.correct_count
                for q_i, q_obj in enumerate(q_slice):
                    is_c = q_i < corr_target
                    sel = q_obj.correct_option_index if is_c else (q_obj.correct_option_index + 1) % len(q_obj.options_json)  # noqa: E501
                    TestAnswer.objects.get_or_create(
                        company=acme, attempt=att, question=q_obj,
                        defaults={
                            "selected_option_index": sel,
                            "is_correct": is_c,
                            "time_spent_seconds": 95 + q_i * 15,
                        },
                    )
                for s_num, v_type in enumerate(v_types, start=1):
                    ev_path, _ = store_tenant_private_bytes(
                        company_id=str(acme.id), subdir="proctoring",
                        record_id=f"{att.id}-v{s_num}", ext=".png", raw_bytes=_MINIMAL_PNG,
                    )
                    ProctoringViolation.objects.create(
                        company=acme,
                        attempt=att,
                        violation_type=v_type,
                        strike_number=s_num,
                        points_deducted=VIOLATION_POINTS.get(v_type, 10),
                        evidence_type="screenshot",
                        evidence_file_path=ev_path,
                        evidence_content_type="image/png",
                        evidence_size_bytes=len(_MINIMAL_PNG),
                        is_eye_gaze_only=(v_type == ViolationType.LOOKING_AWAY),
                        details=f"Automated detector captured {v_type} at strike {s_num}.",
                    )

        # ------------------------------------------------------------------
        # 6. Round 1 AI Interviews, Availability, Recordings, Transcripts & Scorecards
        # ------------------------------------------------------------------
        slots: list[InterviewerAvailability] = []
        for idx in range(12):
            panelist = acme_interviewer if idx % 2 == 0 else acme_interviewer2
            s_at = (now + timedelta(days=(idx // 3) + 1)).replace(
                hour=9 + (idx % 6), minute=0, second=0, microsecond=0
            )
            provider = [
                CalendarProvider.MICROSOFT_OUTLOOK,
                CalendarProvider.GOOGLE_CALENDAR,
                CalendarProvider.INTERNAL,
            ][idx % 3]
            slot, _ = InterviewerAvailability.objects.get_or_create(
                company=acme, interviewer=panelist, start_at=s_at,
                defaults={
                    "job": open_acme_jobs[idx % len(open_acme_jobs)],
                    "end_at": s_at + timedelta(minutes=30),
                    "calendar_provider": provider,
                    "is_booked": idx < 6,
                    "external_calendar_event_id": f"cal-evt-showcase-{idx:02d}",
                },
            )
            slots.append(slot)

        r1_plan = [
            (acme_apps[4], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 88.4, slots[0]),  # noqa: E501
            (acme_apps[5], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 86.2, slots[1]),  # noqa: E501
            (acme_apps[6], InterviewMode.LIVE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 91.0, slots[2]),  # noqa: E501
            (acme_apps[7], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 82.8, slots[3]),  # noqa: E501
            (acme_apps[8], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 1, 0, 85.5, slots[4]),  # noqa: E501
            (acme_apps[9], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 79.4, slots[5]),  # noqa: E501
            (acme_apps[10], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 81.0, None),  # noqa: E501
            (acme_apps[11], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 77.6, None),  # noqa: E501
            (acme_apps[12], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 84.0, None),  # noqa: E501
            (acme_apps[17], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.COMPLETED, True, 0, 0, 76.0, None),  # noqa: E501
            (acme_apps[1], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.SCHEDULED, False, 0, 0, None, slots[0]),  # Kavya's scheduled R1!  # noqa: E501
            (acme_apps[3], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.RESCHEDULED, False, 1, 0, None, slots[1]),  # noqa: E501
            (acme_apps[13], InterviewMode.LIVE_VIDEO, InterviewStatus.PENDING_SLOT, False, 0, 0, None, None),  # noqa: E501
            (acme_apps[14], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.NO_SHOW_RETRY, False, 0, 1, None, None),  # noqa: E501
            (acme_apps[25], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.NO_SHOW, False, 0, 2, None, None),  # noqa: E501
            (acme_apps[28], InterviewMode.AI_VOICE_VIDEO, InterviewStatus.CANCELLED, False, 0, 0, None, None),  # noqa: E501
        ]
        for idx, (app, mode, iv_st, passed_f, resc_cnt, ns_cnt, total_s, slot_obj) in enumerate(r1_plan, start=1):  # noqa: E501
            iv, created = Interview.objects.get_or_create(
                company=acme,
                application=app,
                round_number=1,
                defaults={
                    "job": app.job,
                    "candidate": app.candidate,
                    "scheduled_by": acme_recruiter,
                    "interviewer": acme_interviewer if idx % 2 == 0 else acme_interviewer2,
                    "slot": slot_obj,
                    "round_type": "ai_round_1",
                    "title": f"{app.job.title} — Round 1 AI Interview",
                    "mode": mode,
                    "status": iv_st,
                    "question_count": 10,
                    "duration_minutes": 25,
                    "scheduled_start_at": (slot_obj.start_at if slot_obj else now + timedelta(days=1, hours=idx % 5)),  # noqa: E501
                    "scheduled_end_at": (slot_obj.end_at if slot_obj else now + timedelta(days=1, hours=idx % 5, minutes=25)),  # noqa: E501
                    "calendar_provider": CalendarProvider.MICROSOFT_OUTLOOK if idx % 2 == 0 else CalendarProvider.GOOGLE_CALENDAR,  # noqa: E501
                    "calendar_sync_mode": "mock",
                    "external_calendar_event_id": f"cal-iv-showcase-{idx:02d}",
                    "meeting_link": f"https://meet.example.invalid/acme-r1-{idx:02d}",
                    "reschedule_count": resc_cnt,
                    "no_show_count": ns_cnt,
                    "last_no_show_at": (now - timedelta(days=1) if ns_cnt > 0 else None),
                    "recording_consent_accepted": iv_st == InterviewStatus.COMPLETED,
                    "recording_consent_at": (now - timedelta(days=4) if iv_st == InterviewStatus.COMPLETED else None),  # noqa: E501
                    "questions_json": [
                        {"index": q_i, "question": f"Describe your production experience with {app.job.skills_json[q_i % max(1, len(app.job.skills_json))]} (Q{q_i})."}  # noqa: E501
                        for q_i in range(1, 11)
                    ],
                    "current_question_index": 10 if iv_st == InterviewStatus.COMPLETED else 0,
                    "started_at": now - timedelta(days=4) if iv_st == InterviewStatus.COMPLETED else None,  # noqa: E501
                    "completed_at": now - timedelta(days=4, minutes=-24) if iv_st == InterviewStatus.COMPLETED else None,  # noqa: E501
                    "passed": passed_f,
                },
            )
            if iv_st == InterviewStatus.COMPLETED and total_s is not None:
                if not InterviewRecording.objects.filter(company=acme, interview=iv).exists():
                    rec_path, rec_mode = store_tenant_private_bytes(
                        company_id=str(acme.id), subdir="recordings",
                        record_id=str(iv.id), ext=".webm", raw_bytes=_MINIMAL_WEBM,
                    )
                    InterviewRecording.objects.create(
                        company=acme, interview=iv, file_path=rec_path,
                        content_type="audio/webm", size_bytes=len(_MINIMAL_WEBM),
                        duration_seconds=1420, storage_mode=rec_mode, consent_verified=True,
                    )
                InterviewTranscript.objects.get_or_create(
                    company=acme, interview=iv,
                    defaults={
                        "turns_json": [
                            {"turn": 1, "speaker": "ai", "text": "Walk through a complex system outage you mitigated."},  # noqa: E501
                            {"turn": 2, "speaker": "candidate", "text": "Isolated lock contention on PostgreSQL hot index and added keyset pagination."},  # noqa: E501
                        ],
                        "full_transcript_text": "Q: Walk through a complex outage.\nA: Isolated PostgreSQL lock contention and added keyset pagination.",  # noqa: E501
                        "speech_adapter_mode": "mock",
                        "language": "en",
                    },
                )
                if not InterviewScorecard.objects.filter(company=acme, interview=iv).exists():
                    ai_ev = AIEvaluation.objects.create(
                        company=acme, module="interviews", operation="score_answer",
                        target_type="Interview", target_id=str(iv.id), adapter_mode="mock",
                        model_version="gemini-2.5-flash-mock", score=total_s,
                        reason="Strong architecture ownership, clear debugging examples, structured answers.",  # noqa: E501
                        prompt_tokens=940, completion_tokens=310, estimated_cost_inr=Decimal("0.0710"),  # noqa: E501
                    )
                    InterviewScorecard.objects.create(
                        company=acme, interview=iv,
                        technical_score=total_s + 2.0, problem_solving_score=total_s,
                        practical_score=total_s - 1.5, communication_score=total_s - 2.0,
                        confidence_score=total_s - 1.0, weighted_total_score=total_s,
                        passed=total_s >= 60.0,
                        strengths_json=["System decomposition", "PostgreSQL indexing clarity"],
                        weak_areas_json=["Add explicit SLO alert thresholds"],
                        evidence_json=["Cited transaction isolation & keyset pagination in Turn 2"],
                        summary_reason=f"Weighted 35/25/20/10/10 score = {total_s} (>= 60 pass threshold).",  # noqa: E501
                        model_version="gemini-2.5-flash-mock",
                        ai_evaluation=ai_ev,
                        human_reviewer=acme_interviewer,
                        human_notes="Recommended for Round 2 practical verification.",
                        human_reviewed_at=now - timedelta(days=3),
                    )

        # ------------------------------------------------------------------
        # 7. Round 2 Coding Assessments across all 10 RoleTracks, Submissions & Plagiarism
        # ------------------------------------------------------------------
        track_specs = [
            (RoleTrack.FRONTEND, CodeLanguage.JAVASCRIPT, "Frontend React & TypeScript Practical", "Debounce Search Hook"),  # noqa: E501
            (RoleTrack.BACKEND, CodeLanguage.PYTHON, "Backend DRF & API Rate Guard", "Sliding Window Limiter"),  # noqa: E501
            (RoleTrack.FULL_STACK, CodeLanguage.JAVASCRIPT, "Full-Stack Portal Status Card", "Pagination State Reducer"),  # noqa: E501
            (RoleTrack.JAVA, CodeLanguage.JAVA, "Java Microservices Concurrency", "Idempotent Event Queue"),  # noqa: E501
            (RoleTrack.DATA_ANALYTICS, CodeLanguage.SQL, "PostgreSQL Funnel Analytics SQL", "Cohort Conversion Query"),  # noqa: E501
            (RoleTrack.AI_ML, CodeLanguage.PYTHON, "AI/ML Embedding Similarity Track", "Top-K Cosine Matcher"),  # noqa: E501
            (RoleTrack.CLOUD, CodeLanguage.PYTHON, "Cloud Azure Storage & Policy Track", "SAS Expiry Guard"),  # noqa: E501
            (RoleTrack.TESTING, CodeLanguage.PYTHON, "QA / SDET Cross-Tenant Regression", "Tenant Boundary Assertion"),  # noqa: E501
            (RoleTrack.OTHER, CodeLanguage.PYTHON, "Solutions / Operations Automation", "CSV PII Redactor"),  # noqa: E501
        ]
        for idx, (track, lang, asmt_title, prob_title) in enumerate(track_specs):
            asmt, _ = RoleAssessment.objects.get_or_create(
                company=acme,
                title=asmt_title,
                defaults={
                    "created_by": acme_recruiter,
                    "job": open_acme_jobs[idx % len(open_acme_jobs)],
                    "role_track": track,
                    "duration_minutes": 60,
                    "pass_mark_percent": Decimal("60.00"),
                },
            )
            prob, _ = CodingProblem.objects.get_or_create(
                company=acme, assessment=asmt, title=prob_title,
                defaults={
                    "created_by": acme_recruiter, "role_track": track,
                    "task_type": TaskType.CODING, "language": lang,
                    "prompt": f"Implement {prob_title} with clean complexity and tenant safety.",
                    "starter_code": "// Start solution\n" if lang != CodeLanguage.PYTHON else "def solve(data):\n    return data\n",  # noqa: E501
                    "reference_solution": "def solve(data):\n    return sorted(set(data))\n",
                    "max_marks": 50,
                },
            )
            ProblemTestCase.objects.get_or_create(
                company=acme, problem=prob, label="Standard Validation",
                defaults={"input_data": "['a', 'b', 'a']", "expected_output": "['a', 'b']", "is_hidden": False},  # noqa: E501
            )

        r2_assessments: list[RoleAssessment] = list(
            RoleAssessment.objects.filter(company=acme).order_by("title")
        )
        r2_plan = [
            (acme_apps[4], R2AttemptStatus.PASSED, Decimal("92.00"), True, False, Decimal("8.00")),  # noqa: E501
            (acme_apps[5], R2AttemptStatus.PASSED, Decimal("88.50"), True, False, Decimal("12.00")),  # noqa: E501
            (acme_apps[6], R2AttemptStatus.PASSED, Decimal("90.00"), True, False, Decimal("6.50")),  # noqa: E501
            (acme_apps[7], R2AttemptStatus.PASSED, Decimal("84.00"), True, False, Decimal("11.00")),  # noqa: E501
            (acme_apps[8], R2AttemptStatus.PASSED, Decimal("86.00"), True, False, Decimal("14.00")),  # noqa: E501
            (acme_apps[9], R2AttemptStatus.PASSED, Decimal("81.00"), True, False, Decimal("9.50")),  # noqa: E501
            (acme_apps[10], R2AttemptStatus.PASSED, Decimal("79.50"), True, False, Decimal("10.00")),  # noqa: E501
            (acme_apps[11], R2AttemptStatus.PASSED, Decimal("76.00"), True, False, Decimal("15.00")),  # noqa: E501
            (acme_apps[12], R2AttemptStatus.PASSED, Decimal("83.00"), True, False, Decimal("13.00")),  # noqa: E501
            (acme_apps[16], R2AttemptStatus.SUBMITTED, Decimal("71.00"), True, True, Decimal("86.50")),  # noqa: E501
            (acme_apps[3], R2AttemptStatus.IN_PROGRESS, Decimal("0.00"), False, False, Decimal("0.00")),  # noqa: E501
            (acme_apps[29], R2AttemptStatus.FAILED, Decimal("42.00"), False, True, Decimal("84.00")),  # noqa: E501
        ]
        all_subs: list[CodeSubmission] = []
        for idx, (app, r2_st, score_val, passed_f, plag_flag, plag_pct) in enumerate(r2_plan):
            asmt = r2_assessments[idx % len(r2_assessments)]
            r2_att, _ = AssessmentAttempt.objects.get_or_create(
                company=acme, application=app, assessment=asmt,
                defaults={
                    "candidate": app.candidate, "job": app.job,
                    "invited_by": acme_recruiter, "assigned_reviewer": acme_interviewer,
                    "status": r2_st, "instructions_accepted": r2_st != R2AttemptStatus.INVITED,
                    "started_at": now - timedelta(days=3),
                    "submitted_at": now - timedelta(days=2) if r2_st in {R2AttemptStatus.PASSED, R2AttemptStatus.SUBMITTED, R2AttemptStatus.FAILED} else None,  # noqa: E501
                    "expires_at": now + timedelta(days=4),
                    "total_score": score_val, "passed": passed_f,
                    "copy_paste_count": 4 if plag_flag else 0,
                    "tab_switch_count": 3 if plag_flag else 0,
                    "plagiarism_flagged": plag_flag, "max_plagiarism_percent": plag_pct,
                    "ai_evaluation_summary": f"Round 2 score {score_val}% — Judge0 mock execution {'flagged similarity' if plag_flag else 'verified clean'}.",  # noqa: E501
                    "ai_model_version": "gemini-2.5-flash-mock",
                    "reviewed_by": acme_interviewer if passed_f else None,
                    "reviewer_notes": "Clean modular implementation." if passed_f else "Pending plagiarism / cutoff review.",  # noqa: E501
                    "reviewed_at": now - timedelta(days=2) if passed_f else None,
                },
            )
            prob = asmt.problems.first()
            if prob is not None and not r2_att.submissions.exists():
                sub = CodeSubmission.objects.create(
                    company=acme, attempt=r2_att, problem=prob, submitted_by=app.candidate.portal_user,  # noqa: E501
                    language=prob.language,
                    source_code=(
                        "def solve(data):\n    # showcase solution\n    return sorted(set(data))\n"
                        if not plag_flag
                        else "def solve(data):\n    return sorted(set(data))  # copied-template\n"
                    ),
                    submission_type=CodeSubmission.SubmissionType.FINAL_SUBMIT,
                    score_percent=score_val, passed_cases=2 if passed_f else 1, total_cases=2,
                    execution_mode="mock", sandbox_isolated=True,
                )
                all_subs.append(sub)
                ExecutionResult.objects.create(
                    company=acme, submission=sub, test_case=prob.test_cases.first(),
                    judge0_token=f"mock-j0-{sub.id}", status_id=3 if passed_f else 4,
                    status_description="Accepted" if passed_f else "Wrong Answer",
                    stdout="['a', 'b']" if passed_f else "[]", execution_time_ms=14, memory_kb=9200,
                    passed=passed_f,
                )
            elif r2_att.submissions.exists():
                all_subs.append(r2_att.submissions.first())

        if len(all_subs) >= 2:
            for idx in range(10):
                s1 = all_subs[idx % len(all_subs)]
                s2 = all_subs[(idx + 1) % len(all_subs)]
                if s1.id != s2.id:
                    is_p_flag = idx >= 7
                    PlagiarismFinding.objects.get_or_create(
                        company=acme, submission=s1, matched_submission=s2,
                        defaults={
                            "similarity_percent": Decimal("86.50") if is_p_flag else Decimal(f"{10 + idx}.00"),  # noqa: E501
                            "flagged": is_p_flag,
                            "summary": (
                                "High AST/token overlap >= 80% flagged for recruiter review."
                                if is_p_flag
                                else "Low baseline boilerplate overlap."
                            ),
                        },
                    )

        # ------------------------------------------------------------------
        # 8. Agency Client Orgs, Requests, Shared Candidates, Hire Confidence & HR Interviews
        # ------------------------------------------------------------------
        client_org_names = [
            ("FinPay Systems (Synthetic Client)", "FinTech"),
            ("MedAxis Health (Synthetic Client)", "HealthTech"),
            ("CartPulse Retail (Synthetic Client)", "E-Commerce"),
            ("LogiTrack Freight (Synthetic Client)", "Logistics"),
            ("CloudVault Enterprise (Synthetic Client)", "Cloud SaaS"),
            ("SecureBank BFSI (Synthetic Client)", "BFSI"),
            ("AeroGrid Manufacturing (Synthetic Client)", "Manufacturing"),
            ("TeleWave Networks (Synthetic Client)", "Telecom"),
            ("EduSpark Learning (Synthetic Client)", "EdTech"),
        ]
        for idx, (c_name, ind) in enumerate(client_org_names, start=1):
            ClientOrganization.objects.get_or_create(
                company=acme, name=c_name,
                defaults={
                    "contact_email": acme_client_usr1.email if idx % 2 == 1 else acme_client_usr2.email,  # noqa: E501
                    "industry": ind,
                    "allow_recording_access": (idx % 3 == 0),
                    "is_active": True,
                },
            )
        acme_clients: list[ClientOrganization] = list(
            ClientOrganization.objects.filter(company=acme).order_by("name")
        )
        ClientUser.objects.get_or_create(
            user=acme_client_usr2,
            defaults={
                "company": acme,
                "client": acme_clients[1] if len(acme_clients) > 1 else acme_clients[0],
                "title": "VP Engineering (Client)",
            },
        )

        primary_client_org = ClientUser.objects.get(company=acme, user=acme_client_usr1).client
        for idx in range(1, 11):
            req_title = f"{open_acme_jobs[idx % len(open_acme_jobs)].title} — Client Requisition #{idx}"  # noqa: E501
            req_st = (
                ClientJobRequest.RequestStatus.CONVERTED if idx <= 6
                else (ClientJobRequest.RequestStatus.DECLINED if idx == 10 else ClientJobRequest.RequestStatus.SUBMITTED)  # noqa: E501
            )
            ClientJobRequest.objects.get_or_create(
                company=acme, title=req_title,
                defaults={
                    "client": primary_client_org if idx % 2 == 1 else acme_clients[idx % len(acme_clients)],  # noqa: E501
                    "requested_by": acme_client_usr1 if idx % 2 == 1 else acme_client_usr2,
                    "department": open_acme_jobs[idx % len(open_acme_jobs)].department or "Engineering",  # noqa: E501
                    "description": (
                        f"Client staffing requisition #{idx} with 30-day target closure."
                    ),
                    "skills_json": open_acme_jobs[idx % len(open_acme_jobs)].skills_json,
                    "salary_min_inr": 1200000, "salary_max_inr": 2400000,
                    "status": req_st,
                    "converted_job": open_acme_jobs[idx % len(open_acme_jobs)] if req_st == ClientJobRequest.RequestStatus.CONVERTED else None,  # noqa: E501
                    "converted_by": acme_recruiter if req_st == ClientJobRequest.RequestStatus.CONVERTED else None,  # noqa: E501
                    "converted_at": now - timedelta(days=5) if req_st == ClientJobRequest.RequestStatus.CONVERTED else None,  # noqa: E501
                },
            )

        share_statuses = [
            SharedCandidateRecord.ShareStatus.APPROVED,
            SharedCandidateRecord.ShareStatus.APPROVED,
            SharedCandidateRecord.ShareStatus.APPROVED,
            SharedCandidateRecord.ShareStatus.APPROVED,
            SharedCandidateRecord.ShareStatus.APPROVED,
            SharedCandidateRecord.ShareStatus.SHORTLISTED,
            SharedCandidateRecord.ShareStatus.SHARED,
            SharedCandidateRecord.ShareStatus.SHARED,
            SharedCandidateRecord.ShareStatus.APPROVED,
            SharedCandidateRecord.ShareStatus.SHORTLISTED,
            SharedCandidateRecord.ShareStatus.SHARED,
            SharedCandidateRecord.ShareStatus.REJECTED,
        ]
        for idx, sh_st in enumerate(share_statuses):
            app = acme_apps[(idx + 4) % len(acme_apps)]
            c_org = primary_client_org if idx < 8 else acme_clients[idx % len(acme_clients)]
            sh_rec, created = SharedCandidateRecord.objects.get_or_create(
                company=acme, application=app, client=c_org,
                defaults={
                    "candidate": app.candidate, "job": app.job,
                    "shared_by": acme_recruiter, "shared_with_user": acme_client_usr1,
                    "share_note": f"Cleared screening & Round 1/2 — shared for {c_org.name} review.",  # noqa: E501
                    "allow_recording_access": (idx % 2 == 0),
                    "status": sh_st,
                    "decision_comment": f"Client status recorded as {sh_st}." if sh_st != SharedCandidateRecord.ShareStatus.SHARED else "",  # noqa: E501
                    "decided_by": acme_client_usr1 if sh_st != SharedCandidateRecord.ShareStatus.SHARED else None,  # noqa: E501
                    "decided_at": now - timedelta(days=2) if sh_st != SharedCandidateRecord.ShareStatus.SHARED else None,  # noqa: E501
                },
            )
            if created:
                fb_action = (
                    ClientFeedback.FeedbackAction.APPROVED
                    if sh_st == SharedCandidateRecord.ShareStatus.APPROVED
                    else (
                        ClientFeedback.FeedbackAction.REJECTED
                        if sh_st == SharedCandidateRecord.ShareStatus.REJECTED
                        else ClientFeedback.FeedbackAction.SHORTLISTED
                    )
                )
                ClientFeedback.objects.create(
                    company=acme, shared_candidate=sh_rec, author=acme_client_usr1,
                    action=fb_action,
                    comment=f"Showcase client feedback ({fb_action}) on technical & domain readiness.",  # noqa: E501
                )

        # Hire Confidence Reports (14) & HR Interviews / Feedback (14)
        hr_plan = [
            (acme_apps[4], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("91.50")),  # noqa: E501
            (acme_apps[5], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("88.00")),  # noqa: E501
            (acme_apps[6], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("92.00")),  # noqa: E501
            (acme_apps[7], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("86.50")),  # noqa: E501
            (acme_apps[8], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("89.00")),  # noqa: E501
            (acme_apps[9], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("84.00")),  # noqa: E501
            (acme_apps[10], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("81.50")),  # noqa: E501
            (acme_apps[11], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("79.00")),  # noqa: E501
            (acme_apps[12], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("83.00")),  # noqa: E501
            (acme_apps[0], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("87.00")),  # Kavya selected -> Offer Sent!  # noqa: E501
            (acme_apps[13], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.SELECTED, Decimal("85.00")),  # noqa: E501
            (acme_apps[14], HRInterview.ScheduleStatus.SCHEDULED, HRInterview.DecisionStatus.ON_HOLD, Decimal("74.00")),  # noqa: E501
            (acme_apps[15], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.ON_HOLD, Decimal("72.50")),  # noqa: E501
            (acme_apps[29], HRInterview.ScheduleStatus.COMPLETED, HRInterview.DecisionStatus.REJECTED, Decimal("45.00")),  # noqa: E501
        ]
        for idx, (app, sch_st, dec_st, conf_score) in enumerate(hr_plan, start=1):
            if not HireConfidenceReport.objects.filter(company=acme, application=app).exists():
                ai_hc = AIEvaluation.objects.create(
                    company=acme, module="hiring", operation="evaluate_hire_confidence",
                    target_type="Application", target_id=str(app.id), adapter_mode="mock",
                    model_version="gemini-2.5-flash-mock", score=float(conf_score),
                    reason=f"Cross-round evidence synthesis scored {conf_score}% confidence.",
                    prompt_tokens=820, completion_tokens=260, estimated_cost_inr=Decimal("0.0640"),
                )
                HireConfidenceReport.objects.create(
                    company=acme, application=app, candidate=app.candidate,
                    generated_by=acme_recruiter, ai_evaluation=ai_hc,
                    confidence_score=conf_score,
                    recommendation=("Strong Hire" if conf_score >= 80 else ("Review Hold" if conf_score >= 65 else "Do Not Proceed")),  # noqa: E501
                    summary=f"Synthesized Screening, Aptitude, Round 1, and Round 2 signals ({conf_score}%).",  # noqa: E501
                    stage_scores_json={"screening": 84, "aptitude": 82, "round_1": 83, "round_2": 85},  # noqa: E501
                    evidence_json={"notice_days": app.candidate.notice_period_days, "ai_backed": True},  # noqa: E501
                    model_version="gemini-2.5-flash-mock",
                )
            hr_iv, created = HRInterview.objects.get_or_create(
                company=acme, application=app,
                defaults={
                    "candidate": app.candidate, "job": app.job,
                    "hr_reviewer": acme_hr, "scheduled_by": acme_recruiter,
                    "scheduled_start_at": now - timedelta(days=3) if sch_st == HRInterview.ScheduleStatus.COMPLETED else now + timedelta(days=2),  # noqa: E501
                    "meeting_provider": (HRInterview.MeetingProvider.MICROSOFT_TEAMS if idx % 2 == 0 else HRInterview.MeetingProvider.GOOGLE_MEET),  # noqa: E501
                    "meeting_link": f"https://teams.example.invalid/acme-hr-{idx:02d}",
                    "calendar_event_id": f"hr-cal-{idx:02d}",
                    "status": sch_st, "final_decision": dec_st,
                    "decision_reason": f"HR decision '{dec_st}' documented after structured compensation & culture check.",  # noqa: E501
                    "decided_by": acme_hr, "decided_at": now - timedelta(days=2),
                },
            )
            if created:
                HRFeedback.objects.create(
                    company=acme, hr_interview=hr_iv, application=app, author=acme_hr,
                    decision=dec_st, communication_rating=5 if conf_score >= 80 else 3,
                    culture_fit_rating=5 if conf_score >= 80 else 3,
                    compensation_alignment="Aligned within approved INR CTC band",
                    feedback_notes="Candidate articulated clear notice period, relocation, and role expectations.",  # noqa: E501
                    decision_reason=f"Mandatory written HR rationale for status {dec_st}.",
                )

        # ------------------------------------------------------------------
        # 9. Offer Templates, 14+ Offers across EVERY status, 10+ Onboarding Records & 70 Docs
        # ------------------------------------------------------------------
        tpl_names = [
            "Engineering Senior Offer Template",
            "Frontend & UI Offer Template",
            "Java Architect Offer Template",
            "Data & Analytics Offer Template",
            "AI/ML Specialist Offer Template",
            "Cloud & DevOps Offer Template",
            "SDET & QA Lead Offer Template",
            "Product Design Offer Template",
            "Graduate Cohort Offer Template",
        ]
        for tpl_name in tpl_names:
            OfferTemplate.objects.get_or_create(
                company=acme, name=tpl_name,
                defaults={
                    "created_by": acme_hr, "designation": tpl_name.replace(" Offer Template", ""),
                    "html_body": "<p>Dear {{candidate_name}}, offer for {{designation}} at {{company_name}} ({{annual_ctc_inr}}).</p>",  # noqa: E501
                    "terms_and_conditions": "6 months probation; 60 days post-confirmation notice; DPDP doc verification.",  # noqa: E501
                },
            )
        default_tpl = ensure_default_offer_template(acme, created_by=acme_hr)

        # Offer plan: 8 accepted (5 joined, 1 reminder_sent, 1 not_joined, 1 pending), plus sent/approved/pending/draft/declined/expired!  # noqa: E501
        offer_plan = [
            (acme_apps[4], OfferStatus.ACCEPTED, 2100000, OnboardingRecord.JoiningStatus.JOINED, False),  # noqa: E501
            (acme_apps[5], OfferStatus.ACCEPTED, 1750000, OnboardingRecord.JoiningStatus.JOINED, False),  # noqa: E501
            (acme_apps[6], OfferStatus.ACCEPTED, 2800000, OnboardingRecord.JoiningStatus.JOINED, False),  # noqa: E501
            (acme_apps[7], OfferStatus.ACCEPTED, 1450000, OnboardingRecord.JoiningStatus.JOINED, False),  # noqa: E501
            (acme_apps[8], OfferStatus.ACCEPTED, 2250000, OnboardingRecord.JoiningStatus.JOINED, False),  # noqa: E501
            (acme_apps[9], OfferStatus.ACCEPTED, 1950000, OnboardingRecord.JoiningStatus.REMINDER_SENT, False),  # noqa: E501
            (acme_apps[10], OfferStatus.ACCEPTED, 1600000, OnboardingRecord.JoiningStatus.NOT_JOINED, False),  # noqa: E501
            (acme_apps[11], OfferStatus.ACCEPTED, 1350000, OnboardingRecord.JoiningStatus.PENDING, False),  # noqa: E501
            (acme_apps[0], OfferStatus.SENT, 1800000, None, False),          # Primary Candidate Kavya awaiting Passkey acceptance!  # noqa: E501
            (acme_apps[12], OfferStatus.SENT, 2050000, None, True),          # Day-5 reminder sent!  # noqa: E501
            (acme_apps[13], OfferStatus.APPROVED, 1700000, None, False),
            (acme_apps[14], OfferStatus.PENDING_APPROVAL, 1650000, None, False),
            (acme_apps[15], OfferStatus.DRAFT, 1500000, None, False),
            (acme_apps[26], OfferStatus.DECLINED, 1400000, None, False),
            (acme_apps[27], OfferStatus.EXPIRED, 1550000, None, False),
        ]
        # Give app[12]..app[15] offer records + adjust accepted set cleanly (apps 4..11 = 8 accepted in Acme + 2 in Horizon = 10 total!)  # noqa: E501
        for idx, (app, off_st, ctc_inr, join_st, d5_rem) in enumerate(offer_plan, start=1):
            offer = OfferLetter.objects.filter(company=acme, application=app).first()
            if offer is None:
                breakup = normalize_ctc_breakup(ctc_inr)
                joining_dt = (now + timedelta(days=14 if join_st != OnboardingRecord.JoiningStatus.JOINED else -5)).date()  # noqa: E501
                rendered = render_offer_letter_pdf(
                    company_name=acme.name, candidate_name=app.candidate.full_name,
                    designation=app.job.title, work_location=app.job.location,
                    joining_date_str=joining_dt.isoformat(), probation_months=6, validity_days=7,
                    annual_ctc_inr=ctc_inr, ctc_breakup=breakup,
                    terms_and_conditions=default_tpl.terms_and_conditions,
                    template_html=default_tpl.html_body,
                )
                expires = (now - timedelta(days=1)) if off_st == OfferStatus.EXPIRED else (now + timedelta(days=2 if d5_rem else 7))  # noqa: E501
                offer = OfferLetter(
                    company=acme, application=app, candidate=app.candidate, job=app.job,
                    template=default_tpl, created_by=acme_recruiter,
                    approved_by=(acme_hr if off_st not in {OfferStatus.DRAFT, OfferStatus.PENDING_APPROVAL} else None),  # noqa: E501
                    status=off_st, designation=app.job.title, work_location=app.job.location,
                    joining_date=joining_dt, probation_months=6, validity_days=7,
                    expires_at=expires, annual_ctc_inr=ctc_inr,
                    terms_and_conditions=default_tpl.terms_and_conditions,
                    rendered_html=rendered.html_body,
                    pdf_render_mode=rendered.render_mode,
                    pdf_sha256=_sha256_hex(f"offer-pdf-{acme.slug}-{idx}"),
                    approved_at=(now - timedelta(days=8) if off_st not in {OfferStatus.DRAFT, OfferStatus.PENDING_APPROVAL} else None),  # noqa: E501
                    sent_at=(now - timedelta(days=5 if d5_rem else 7) if off_st in {OfferStatus.SENT, OfferStatus.ACCEPTED, OfferStatus.DECLINED, OfferStatus.EXPIRED} else None),  # noqa: E501
                    day5_reminder_sent_at=(now - timedelta(hours=12) if d5_rem else None),
                    responded_at=(now - timedelta(days=6) if off_st in {OfferStatus.ACCEPTED, OfferStatus.DECLINED} else None),  # noqa: E501
                    accepted_at=(now - timedelta(days=6) if off_st == OfferStatus.ACCEPTED else None),  # noqa: E501
                    accepted_ip="127.0.0.1" if off_st == OfferStatus.ACCEPTED else None,
                    accepted_device="Windows 11 Chrome Passkey (Synthetic)" if off_st == OfferStatus.ACCEPTED else "",  # noqa: E501
                    decline_reason="Accepted competing offer closer to home city." if off_st == OfferStatus.DECLINED else "",  # noqa: E501
                )
                offer.set_ctc_breakup(breakup)
                offer.full_clean()
                offer.save()
                pdf_path, _ = store_tenant_private_bytes(
                    company_id=str(acme.id), subdir="offers",
                    record_id=str(offer.id), ext=".pdf", raw_bytes=rendered.pdf_bytes,
                )
                offer.pdf_file_path = pdf_path
                offer.save(update_fields=["pdf_file_path"])

            if join_st is not None and not OnboardingRecord.objects.filter(company=acme, offer=offer).exists():  # noqa: E501
                onb = OnboardingRecord.objects.create(
                    company=acme, application=app, candidate=app.candidate, offer=offer,
                    expected_joining_date=offer.joining_date, joining_status=join_st,
                    reminder_count=1 if join_st in {OnboardingRecord.JoiningStatus.REMINDER_SENT, OnboardingRecord.JoiningStatus.JOINED} else 0,  # noqa: E501
                    last_reminder_at=now - timedelta(days=2) if join_st == OnboardingRecord.JoiningStatus.REMINDER_SENT else None,  # noqa: E501
                    joined_at=now - timedelta(days=1) if join_st == OnboardingRecord.JoiningStatus.JOINED else None,  # noqa: E501
                    confirmed_by=acme_hr if join_st in {OnboardingRecord.JoiningStatus.JOINED, OnboardingRecord.JoiningStatus.NOT_JOINED} else None,  # noqa: E501
                    next_best_candidate_id=(acme_apps[13].candidate_id if join_st == OnboardingRecord.JoiningStatus.NOT_JOINED else None),  # noqa: E501
                    notes=f"Showcase onboarding tracker ({join_st}).",
                )
                for doc_i, doc_type in enumerate(ONBOARDING_DOC_ORDER):
                    if join_st == OnboardingRecord.JoiningStatus.JOINED:
                        doc_st = OnboardingDocStatus.VERIFIED
                    elif doc_i < 3:
                        doc_st = OnboardingDocStatus.VERIFIED
                    elif doc_i == 3:
                        doc_st = OnboardingDocStatus.REJECTED
                    elif doc_i == 4:
                        doc_st = OnboardingDocStatus.UPLOADED
                    else:
                        doc_st = OnboardingDocStatus.PENDING_UPLOAD
                    is_img = doc_type == OnboardingDocType.PHOTO
                    raw_b = _MINIMAL_PNG if is_img else _MINIMAL_PDF
                    ext = ".png" if is_img else ".pdf"
                    doc = OnboardingDocument(
                        company=acme, application=app, candidate=app.candidate, offer=offer,
                        doc_type=doc_type, status=doc_st,
                        verification_reason=(
                            "Please upload clear uncropped scan."
                            if doc_st == OnboardingDocStatus.REJECTED
                            else (
                                "Verified by HR Onboarding."
                                if doc_st == OnboardingDocStatus.VERIFIED
                                else ""
                            )
                        ),
                        verified_by=acme_hr if doc_st in {OnboardingDocStatus.VERIFIED, OnboardingDocStatus.REJECTED} else None,  # noqa: E501
                        verified_at=now - timedelta(days=2) if doc_st in {OnboardingDocStatus.VERIFIED, OnboardingDocStatus.REJECTED} else None,  # noqa: E501
                        uploaded_at=now - timedelta(days=3) if doc_st != OnboardingDocStatus.PENDING_UPLOAD else None,  # noqa: E501
                    )
                    if doc_st != OnboardingDocStatus.PENDING_UPLOAD:
                        path_val, st_mode = store_tenant_private_bytes(
                            company_id=str(acme.id), subdir="onboarding",
                            record_id=f"{onb.id}-{doc_type}", ext=ext, raw_bytes=raw_b,
                        )
                        doc.file_path = path_val
                        doc.original_filename = f"{doc_type}{ext}"
                        doc.content_type = "image/png" if is_img else "application/pdf"
                        doc.size_bytes = len(raw_b)
                        doc.sha256 = _sha256_hex(f"{onb.id}-{doc_type}")
                        doc.storage_mode = st_mode
                        doc.set_sensitive_reference(f"SYNTH-{doc_type[:4].upper()}-{idx:02d}{doc_i:02d}")  # noqa: E501
                    doc.save()

        # ------------------------------------------------------------------
        # 10. Analytics Costs, Cron Logs, Privacy Retention & Erasure Ledger
        # ------------------------------------------------------------------
        cost_specs = [
            (open_acme_jobs[0], "linkedin_feed", CostCategory.JOB_BOARD, "LinkedIn Featured Slot — Python Lead", 45000),  # noqa: E501
            (open_acme_jobs[1], "naukri_feed", CostCategory.JOB_BOARD, "Naukri Premium Listing — React Engineer", 32000),  # noqa: E501
            (open_acme_jobs[2], "referral", CostCategory.AGENCY_FEE, "Employee & Architect Referral Payout", 35000),  # noqa: E501
            (open_acme_jobs[3], "indeed_feed", CostCategory.JOB_BOARD, "Indeed Sponsored Analytics Feed", 18000),  # noqa: E501
            (open_acme_jobs[4], "career_page", CostCategory.ASSESSMENT_INFRA, "Proctoring & Judge0 Sandbox Cluster Compute", 14500),  # noqa: E501
            (open_acme_jobs[0], "linkedin_feed", CostCategory.INTERVIEWER_COST, "Panelist Technical Review Allocation", 22000),  # noqa: E501
            (open_acme_jobs[1], "whatsapp", CostCategory.EVENT, "South India Engineering Hiring Drive", 28000),  # noqa: E501
            (open_acme_jobs[2], "naukri_feed", CostCategory.OTHER, "Background Verification & Offer Legal Review", 12000),  # noqa: E501
            (open_acme_jobs[3], "career_page", CostCategory.INTERVIEWER_COST, "BI Hiring Panel Review Effort", 16000),  # noqa: E501
            (open_acme_jobs[4], "linkedin_feed", CostCategory.ASSESSMENT_INFRA, "AI Speech & LLM Evaluation Allocation", 19000),  # noqa: E501
        ]
        for idx, (job, src_c, cat, desc, amt) in enumerate(cost_specs):
            RecruitmentCost.objects.get_or_create(
                company=acme, description=desc,
                defaults={
                    "job": job, "source_code": src_c, "category": cat,
                    "amount_inr": amt,
                    "incurred_on": (now - timedelta(days=idx + 1)).date(),
                    "recorded_by": acme_hr,
                },
            )

        cron_jobs = ["screening", "reminders", "no-show", "offer-expiry", "recording-cleanup"]
        for idx in range(1, 11):
            j_name = cron_jobs[(idx - 1) % len(cron_jobs)]
            JobExecutionLog.objects.get_or_create(
                job_name=j_name, idempotency_key=f"showcase-cron-{idx:02d}",
                defaults={
                    "company_id": acme.id, "triggered_by": "supabase_pg_cron_mock",
                    "status": JobExecutionLog.Status.COMPLETED,
                    "result_summary_json": {"processed": idx % 4 + 1, "showcase": True},
                    "duration_ms": 42 + idx * 7,
                },
            )

        for idx in range(1, 11):
            MarketplaceWebhookEvent.objects.get_or_create(
                delivery_id=f"showcase-mkt-deliv-{idx:02d}",
                defaults={
                    "company": acme if idx <= 8 else horizon,
                    "event_type": "subscribe" if idx == 1 else "renew",
                    "signature_verified": True,
                    "payload_json": {"plan": "enterprise", "seat_count": 25 + idx},
                    "status": "processed",
                    "processed_at": now - timedelta(days=idx),
                },
            )

        if RetentionRunLog.objects.filter(company=acme).count() < 10:
            existing_r = RetentionRunLog.objects.filter(company=acme).count()
            for idx in range(existing_r + 1, 11):
                RetentionRunLog.objects.create(
                    company=acme, triggered_by=acme_admin, retention_days_used=90,
                    recordings_purged=idx % 3, proctoring_clips_purged=idx % 2,
                    id_photos_purged=1, bytes_freed=1024 * (idx * 24),
                    notes=f"Showcase retention sweep #{idx} (anonymized scores preserved).",
                )

        for idx in range(1, 11):
            ref_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, f"showcase-deleted-cand-{idx:02d}")
            CandidateDeletionRequest.objects.get_or_create(
                company=acme, candidate_id_ref=ref_uuid,
                defaults={
                    "candidate_email_hash": _sha256_hex(f"erased{idx:02d}@acme.example.test"),
                    "reason": f"DPDP Act 2023 candidate erasure request #{idx} completed.",
                    "status": CandidateDeletionRequest.DeletionStatus.COMPLETED,
                    "files_removed_count": 2,
                },
            )

        # ------------------------------------------------------------------
        # 11. Second Tenant (Horizon Tech) Multi-Tenant Showcase Isolation Set
        # ------------------------------------------------------------------
        _seed_tenant_ops_and_auth(
            company=horizon, domain_tag="horizon.example.test",
            users=list(User.objects.filter(company=horizon)),
            admin_user=User.objects.get(company=horizon, email="admin@horizon.example.test", portal_type=PortalType.STAFF),  # noqa: E501
        )
        h_admin = User.objects.get(company=horizon, email="admin@horizon.example.test", portal_type=PortalType.STAFF)  # noqa: E501
        h_recruiter = User.objects.get(company=horizon, email="recruiter@horizon.example.test", portal_type=PortalType.STAFF)  # noqa: E501
        h_cand_u = User.objects.get(company=horizon, email="candidate@horizon.example.test", portal_type=PortalType.CANDIDATE)  # noqa: E501
        h_jobs, h_sources = _seed_showcase_jobs_and_ingestion(
            company=horizon, prefix="horizon", recruiter=h_recruiter,
            hr_manager=h_admin, is_agency=False,
        )
        h_open = [j for j in h_jobs if j.status == JobStatus.OPEN]
        for hj in h_open:
            AptitudeTest.objects.get_or_create(
                company=horizon,
                job=hj,
                title=f"{hj.title} — Aptitude Assessment",
                defaults={
                    "created_by": h_recruiter,
                    "duration_minutes": 30,
                    "pass_mark_percent": 50.0,
                    "easy_count": 2,
                    "medium_count": 2,
                    "hard_count": 2,
                },
            )
        h_cands = [
            _create_or_get_candidate(
                company=horizon, email="candidate@horizon.example.test",
                full_name="Dev Synth (Horizon Candidate)", phone="+919000000204",
                portal_user=h_cand_u, location="Bengaluru", exp_years=4.8,
                role="Python Engineer", prev_company="CloudZero India",
                qualification="B.Tech CSE", college="RVCE Bengaluru",
                expected_ctc=1850000, notice_days=30,
                skills=["Python", "Django", "PostgreSQL", "React", "Docker"],
                source_code="career_page",
            ),
            _create_or_get_candidate(
                company=horizon, email="cand01.synth@horizon.example.test",
                full_name="Raghav Menon (Horizon Joined)", phone="+919000002001",
                portal_user=None, location="Hyderabad", exp_years=5.1,
                role="Platform Backend Engineer", prev_company="DataMesh Labs",
                qualification="B.E CSE", college="BITS Pilani",
                expected_ctc=2100000, notice_days=15,
                skills=["Python", "PostgreSQL", "Kafka", "Docker", "Linux"],
                source_code="linkedin_feed",
            ),
            _create_or_get_candidate(
                company=horizon, email="cand02.synth@horizon.example.test",
                full_name="Swathi Nair (Horizon Joined)", phone="+919000002002",
                portal_user=None, location="Pune", exp_years=3.6,
                role="Frontend React Developer", prev_company="UIForge Pvt",
                qualification="B.Tech IT", college="PICT Pune",
                expected_ctc=1550000, notice_days=30,
                skills=["React", "TypeScript", "Tailwind CSS", "Vite", "Testing"],
                source_code="naukri_feed",
            ),
        ]
        h_default_tpl = ensure_default_offer_template(horizon, created_by=h_admin)
        for idx, h_cand in enumerate(h_cands):
            h_app = _create_or_get_application(
                company=horizon, job=h_open[idx % len(h_open)], candidate=h_cand,
                source=h_sources["linkedin_feed" if idx % 2 else "career_page"],
                created_by=h_recruiter,
                target_status=(ApplicationStatus.OFFER_SENT if idx == 0 else ApplicationStatus.JOINED),  # noqa: E501
                note="Horizon showcase tenant pipeline application.",
            )
            _ensure_screening(
                company=horizon, app=h_app, score=86.0 + idx, outcome=ScreeningOutcome.SHORTLISTED,
                actor=h_recruiter,
            )
            if idx >= 1 and not OfferLetter.objects.filter(company=horizon, application=h_app).exists():  # noqa: E501
                ctc = 1850000 + idx * 150000
                brk = normalize_ctc_breakup(ctc)
                j_dt = (now - timedelta(days=3)).date()
                rend = render_offer_letter_pdf(
                    company_name=horizon.name, candidate_name=h_cand.full_name,
                    designation=h_app.job.title, work_location=h_app.job.location,
                    joining_date_str=j_dt.isoformat(), probation_months=6, validity_days=7,
                    annual_ctc_inr=ctc, ctc_breakup=brk,
                    terms_and_conditions=h_default_tpl.terms_and_conditions,
                    template_html=h_default_tpl.html_body,
                )
                h_off = OfferLetter(
                    company=horizon, application=h_app, candidate=h_cand, job=h_app.job,
                    template=h_default_tpl, created_by=h_recruiter, approved_by=h_admin,
                    status=OfferStatus.ACCEPTED, designation=h_app.job.title,
                    work_location=h_app.job.location, joining_date=j_dt, annual_ctc_inr=ctc,
                    terms_and_conditions=h_default_tpl.terms_and_conditions,
                    rendered_html=rend.html_body, pdf_render_mode=rend.render_mode,
                    pdf_sha256=_sha256_hex(f"horizon-offer-{idx}"),
                    approved_at=now - timedelta(days=8), sent_at=now - timedelta(days=7),
                    responded_at=now - timedelta(days=5), accepted_at=now - timedelta(days=5),
                    accepted_ip="127.0.0.1", accepted_device="Passkey Horizon Demo",
                )
                h_off.set_ctc_breakup(brk)
                h_off.save()
                OnboardingRecord.objects.get_or_create(
                    company=horizon, application=h_app,
                    defaults={
                        "candidate": h_cand, "offer": h_off, "expected_joining_date": j_dt,
                        "joining_status": OnboardingRecord.JoiningStatus.JOINED,
                        "joined_at": now - timedelta(days=2), "confirmed_by": h_admin,
                        "notes": "Horizon joined demo record.",
                    },
                )
                for doc_t in ONBOARDING_DOC_ORDER:
                    h_doc = OnboardingDocument(
                        company=horizon, application=h_app, candidate=h_cand, offer=h_off,
                        doc_type=doc_t, status=OnboardingDocStatus.VERIFIED,
                        verified_by=h_admin, verified_at=now - timedelta(days=3),
                        uploaded_at=now - timedelta(days=4),
                    )
                    h_doc.set_sensitive_reference(f"HOR-{doc_t[:4].upper()}-{idx:02d}")
                    h_doc.save()

        RecruitmentCost.objects.get_or_create(
            company=horizon, description="Horizon LinkedIn Featured Job Slot (Synthetic)",
            defaults={
                "job": h_open[0],
                "source_code": "linkedin_feed",
                "category": CostCategory.JOB_BOARD,
                "amount_inr": 30000, "incurred_on": now.date(), "recorded_by": h_admin,
            },
        )

    return {
        "companies": Company.objects.count(),
        "users": User.objects.count(),
        "jobs": Job.objects.count(),
        "candidates": Candidate.objects.count(),
        "applications": Application.objects.count(),
        "screening_results": ScreeningResult.objects.count(),
        "chatbot_sessions": ChatbotSession.objects.count(),
        "aptitude_questions": Question.objects.count(),
        "aptitude_attempts": TestAttempt.objects.count(),
        "interviews": Interview.objects.count(),
        "role_assessments": RoleAssessment.objects.count(),
        "assessment_attempts": AssessmentAttempt.objects.count(),
        "clients": ClientOrganization.objects.count(),
        "shared_candidates": SharedCandidateRecord.objects.count(),
        "hire_confidence_reports": HireConfidenceReport.objects.count(),
        "hr_interviews": HRInterview.objects.count(),
        "offers": OfferLetter.objects.count(),
        "onboarding_records": OnboardingRecord.objects.count(),
        "onboarding_documents": OnboardingDocument.objects.count(),
        "recruitment_costs": RecruitmentCost.objects.count(),
        "ai_evaluations": AIEvaluation.objects.count(),
        "retention_runs": RetentionRunLog.objects.count(),
        "deletion_requests": CandidateDeletionRequest.objects.count(),
    }
