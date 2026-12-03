"""Analytics aggregation, SQL reconciliation, Excel (openpyxl) & PDF reporting services."""

from __future__ import annotations

import html
import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import connection
from django.db.models import Avg, Q, Sum
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from apps.ai_gateway.models import AIEvaluation
from apps.analytics.models import RecruitmentCost
from apps.aptitude.models import AttemptStatus, IntegrityReviewStatus, TestAttempt
from apps.assessments.models import AssessmentAttempt
from apps.assessments.models import AttemptStatus as R2AttemptStatus
from apps.candidates.models import ScreeningResult
from apps.core.pdf import render_html_with_pdf_fallback
from apps.hiring.models import (
    ClientJobRequest,
    ClientOrganization,
    HireConfidenceReport,
    HRInterview,
    SharedCandidateRecord,
)
from apps.interviews.models import Interview, InterviewScorecard
from apps.jobs.models import Application, ApplicationStatus, Job, JobSource, JobStatus
from apps.offers.models import OfferLetter, OfferStatus, OnboardingRecord
from apps.tenants.models import Company

MAIN_FUNNEL_STAGES: tuple[str, ...] = (
    ApplicationStatus.APPLIED.value,
    ApplicationStatus.PROFILE_COMPLETE.value,
    ApplicationStatus.SCREENED.value,
    ApplicationStatus.SHORTLISTED.value,
    ApplicationStatus.APTITUDE_INVITED.value,
    ApplicationStatus.APTITUDE_PASSED.value,
    ApplicationStatus.ROUND_1_SCHEDULED.value,
    ApplicationStatus.ROUND_1_PASSED.value,
    ApplicationStatus.ROUND_2_PASSED.value,
    ApplicationStatus.CLIENT_APPROVED.value,
    ApplicationStatus.HR_INTERVIEW.value,
    ApplicationStatus.SELECTED.value,
    ApplicationStatus.OFFER_SENT.value,
    ApplicationStatus.OFFER_ACCEPTED.value,
    ApplicationStatus.JOINED.value,
)

SHORTLISTED_OR_LATER: set[str] = set(MAIN_FUNNEL_STAGES[3:])

SIDE_FUNNEL_STAGES: tuple[str, ...] = (
    ApplicationStatus.NOT_QUALIFIED.value,
    ApplicationStatus.REJECTED.value,
    ApplicationStatus.ON_HOLD.value,
    ApplicationStatus.WITHDRAWN.value,
    ApplicationStatus.OFFER_DECLINED.value,
    ApplicationStatus.NO_SHOW.value,
    ApplicationStatus.UNDER_INTEGRITY_REVIEW.value,
)


@dataclass(frozen=True)
class AnalyticsFilters:
    date_from: date | None = None
    date_to: date | None = None
    job_id: str | None = None
    recruiter_id: str | None = None
    client_id: str | None = None
    source_code: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
            "job_id": self.job_id,
            "recruiter_id": self.recruiter_id,
            "client_id": self.client_id,
            "source_code": self.source_code,
        }


def parse_analytics_filters(params: Any) -> AnalyticsFilters:
    def _parse_date(raw: str | None) -> date | None:
        val = (raw or "").strip()
        if not val:
            return None
        try:
            return date.fromisoformat(val)
        except ValueError:
            return None

    def _parse_uuid(raw: str | None) -> str | None:
        val = (raw or "").strip()
        if not val:
            return None
        try:
            return str(UUID(val))
        except ValueError:
            return None

    return AnalyticsFilters(
        date_from=_parse_date(params.get("date_from") if params else None),
        date_to=_parse_date(params.get("date_to") if params else None),
        job_id=_parse_uuid(params.get("job_id") if params else None),
        recruiter_id=_parse_uuid(params.get("recruiter_id") if params else None),
        client_id=_parse_uuid(params.get("client_id") if params else None),
        source_code=(params.get("source_code") or "").strip() or None if params else None,
    )


def _apply_scope_and_filters(
    *,
    company: Company,
    filters: AnalyticsFilters,
    scope: str,
    actor_user=None,
    agency_only: bool = False,
):
    jobs_qs = Job.objects.filter(company=company)
    apps_qs = Application.objects.filter(company=company).select_related(
        "job", "job__created_by", "source", "candidate"
    )

    if agency_only:
        jobs_qs = jobs_qs.filter(is_agency_job=True)
        apps_qs = apps_qs.filter(job__is_agency_job=True)

    if scope == "own" and actor_user is not None:
        jobs_qs = jobs_qs.filter(created_by=actor_user)
        apps_qs = apps_qs.filter(job__created_by=actor_user)
    elif scope == "assigned" and actor_user is not None:
        assigned_app_ids = list(
            Interview.objects.filter(company=company, interviewer=actor_user).values_list(
                "application_id", flat=True
            )
        )
        assigned_job_ids = list(
            Interview.objects.filter(company=company, interviewer=actor_user).values_list(
                "job_id", flat=True
            )
        )
        jobs_qs = jobs_qs.filter(id__in=assigned_job_ids)
        apps_qs = apps_qs.filter(id__in=assigned_app_ids)
    elif scope == "team" and actor_user is not None and getattr(actor_user, "department", ""):
        jobs_qs = jobs_qs.filter(created_by__department=actor_user.department)
        apps_qs = apps_qs.filter(job__created_by__department=actor_user.department)

    if filters.job_id:
        jobs_qs = jobs_qs.filter(id=filters.job_id)
        apps_qs = apps_qs.filter(job_id=filters.job_id)
    if filters.recruiter_id:
        jobs_qs = jobs_qs.filter(created_by_id=filters.recruiter_id)
        apps_qs = apps_qs.filter(job__created_by_id=filters.recruiter_id)
    if filters.source_code:
        apps_qs = apps_qs.filter(source__code=filters.source_code)
    if filters.client_id:
        shared_app_ids = list(
            SharedCandidateRecord.objects.filter(
                company=company, client_id=filters.client_id
            ).values_list("application_id", flat=True)
        )
        shared_job_ids = set(
            SharedCandidateRecord.objects.filter(
                company=company, client_id=filters.client_id
            ).values_list("job_id", flat=True)
        )
        converted_job_ids = set(
            ClientJobRequest.objects.filter(
                company=company,
                client_id=filters.client_id,
                converted_job_id__isnull=False,
            ).values_list("converted_job_id", flat=True)
        )
        client_job_ids = list(shared_job_ids | converted_job_ids)
        jobs_qs = jobs_qs.filter(id__in=client_job_ids)
        apps_qs = apps_qs.filter(
            Q(id__in=shared_app_ids) | Q(job_id__in=converted_job_ids)
        )
    if filters.date_from:
        start_dt = timezone.make_aware(
            datetime.combine(filters.date_from, datetime.min.time()),
            timezone.get_current_timezone(),
        )
        apps_qs = apps_qs.filter(created_at__gte=start_dt)
    if filters.date_to:
        end_dt = timezone.make_aware(
            datetime.combine(filters.date_to, datetime.max.time()),
            timezone.get_current_timezone(),
        )
        apps_qs = apps_qs.filter(created_at__lte=end_dt)

    return jobs_qs, apps_qs


def compute_analytics_dashboard(
    *,
    company: Company,
    filters: AnalyticsFilters | None = None,
    scope: str = "all",
    actor_user=None,
    agency_only: bool = False,
) -> dict[str, Any]:
    """Compute live multi-stage Brief Section 7.2 analytics & KPIs from source tables."""
    active_filters = filters or AnalyticsFilters()
    jobs_qs, apps_qs = _apply_scope_and_filters(
        company=company,
        filters=active_filters,
        scope=scope,
        actor_user=actor_user,
        agency_only=agency_only,
    )

    now = timezone.now()
    today = timezone.localdate()
    today_start = timezone.make_aware(
        datetime.combine(today, datetime.min.time()), timezone.get_current_timezone()
    )
    week_start = today_start - timedelta(days=today.weekday())

    app_ids = list(apps_qs.values_list("id", flat=True))
    job_ids = list(jobs_qs.values_list("id", flat=True))

    open_jobs = jobs_qs.filter(status=JobStatus.OPEN).count()
    total_applications = len(app_ids)
    applications_today = apps_qs.filter(created_at__gte=today_start).count()
    applications_this_week = apps_qs.filter(created_at__gte=week_start).count()

    status_counts: dict[str, int] = {}
    for app in apps_qs:
        status_counts[app.status] = status_counts.get(app.status, 0) + 1

    stage_labels = dict(ApplicationStatus.choices)
    funnel = [
        {"stage": st, "label": stage_labels.get(st, st), "count": status_counts.get(st, 0)}
        for st in MAIN_FUNNEL_STAGES
    ]
    side_statuses = [
        {"stage": st, "label": stage_labels.get(st, st), "count": status_counts.get(st, 0)}
        for st in SIDE_FUNNEL_STAGES
    ]

    shortlisted_count = sum(status_counts.get(s, 0) for s in SHORTLISTED_OR_LATER)
    shortlist_rate_pct = (
        round((shortlisted_count / total_applications) * 100.0, 2)
        if total_applications > 0
        else 0.0
    )

    # Aptitude metrics & integrity flags pending human review
    apt_qs = TestAttempt.objects.filter(company=company, application_id__in=app_ids)
    apt_completed = apt_qs.filter(
        status__in=[AttemptStatus.SUBMITTED, AttemptStatus.FROZEN, AttemptStatus.TERMINATED]
    )
    apt_completed_count = apt_completed.count()
    apt_passed_count = apt_completed.filter(passed=True).count()
    aptitude_pass_rate_pct = (
        round((apt_passed_count / apt_completed_count) * 100.0, 2)
        if apt_completed_count > 0
        else 0.0
    )
    integrity_flags_pending_review = apt_qs.filter(
        is_flagged=True,
        integrity_review_status=IntegrityReviewStatus.PENDING_REVIEW,
    ).count()

    # Round averages
    screening_avg = (
        ScreeningResult.objects.filter(company=company, application_id__in=app_ids).aggregate(
            v=Avg("match_score")
        )["v"]
        or 0.0
    )
    aptitude_avg = apt_completed.aggregate(v=Avg("score_percentage"))["v"] or 0.0
    round1_avg = (
        InterviewScorecard.objects.filter(
            company=company, interview__application_id__in=app_ids
        ).aggregate(v=Avg("weighted_total_score"))["v"]
        or 0.0
    )
    round2_avg = (
        AssessmentAttempt.objects.filter(
            company=company,
            application_id__in=app_ids,
            status__in=[
                R2AttemptStatus.SUBMITTED,
                R2AttemptStatus.PASSED,
                R2AttemptStatus.FAILED,
            ],
        ).aggregate(v=Avg("total_score"))["v"]
        or 0.0
    )
    hire_confidence_avg = (
        HireConfidenceReport.objects.filter(
            company=company, application_id__in=app_ids
        ).aggregate(v=Avg("confidence_score"))["v"]
        or 0.0
    )

    # Interviews today (Round 1 + HR Interviews)
    today_end = today_start + timedelta(days=1)
    r1_today = Interview.objects.filter(
        company=company,
        application_id__in=app_ids,
        scheduled_start_at__gte=today_start,
        scheduled_start_at__lt=today_end,
    ).count()
    hr_today = HRInterview.objects.filter(
        company=company,
        application_id__in=app_ids,
        scheduled_start_at__gte=today_start,
        scheduled_start_at__lt=today_end,
    ).count()
    interviews_today = r1_today + hr_today

    # Offers & Joinings
    offers_qs = OfferLetter.objects.filter(company=company, application_id__in=app_ids)
    offer_status_counts: dict[str, int] = {}
    for st in OfferStatus.values:
        offer_status_counts[st] = 0
    for off_st in offers_qs.values_list("status", flat=True):
        offer_status_counts[off_st] = offer_status_counts.get(off_st, 0) + 1
    offers_sent_or_responded = (
        offer_status_counts[OfferStatus.SENT]
        + offer_status_counts[OfferStatus.ACCEPTED]
        + offer_status_counts[OfferStatus.DECLINED]
        + offer_status_counts[OfferStatus.EXPIRED]
    )

    onb_qs = OnboardingRecord.objects.filter(company=company, application_id__in=app_ids)
    joined_qs = onb_qs.filter(joining_status=OnboardingRecord.JoiningStatus.JOINED)
    joined_count = joined_qs.count()
    not_joined_count = onb_qs.filter(
        joining_status=OnboardingRecord.JoiningStatus.NOT_JOINED
    ).count()
    pending_joining_count = onb_qs.filter(
        joining_status__in=[
            OnboardingRecord.JoiningStatus.PENDING,
            OnboardingRecord.JoiningStatus.REMINDER_SENT,
        ]
    ).count()

    # Time-to-hire + Forecast + Drop-off risk (Brief Section 7.2)
    hire_durations_days: list[float] = []
    for rec in joined_qs.select_related("application"):
        ref_end = rec.joined_at or now
        delta_days = max(0.0, (ref_end - rec.application.created_at).total_seconds() / 86400.0)
        hire_durations_days.append(delta_days)

    avg_tth = (
        round(sum(hire_durations_days) / len(hire_durations_days), 1)
        if hire_durations_days
        else 0.0
    )
    min_tth = round(min(hire_durations_days), 1) if hire_durations_days else 0.0
    max_tth = round(max(hire_durations_days), 1) if hire_durations_days else 0.0
    active_pipeline = apps_qs.exclude(
        status__in=[
            ApplicationStatus.JOINED,
            ApplicationStatus.REJECTED,
            ApplicationStatus.NOT_QUALIFIED,
            ApplicationStatus.WITHDRAWN,
            ApplicationStatus.OFFER_DECLINED,
            ApplicationStatus.NO_SHOW,
        ]
    ).count()
    forecast_days = round(avg_tth if avg_tth > 0 else (21.0 if active_pipeline > 0 else 0.0), 1)

    stale_cutoff = now - timedelta(days=7)
    expiring_soon = now + timedelta(days=2)
    dropoff_risk_count = (
        apps_qs.filter(
            status__in=[ApplicationStatus.ON_HOLD, ApplicationStatus.UNDER_INTEGRITY_REVIEW]
        ).count()
        + apps_qs.filter(updated_at__lt=stale_cutoff)
        .exclude(
            status__in=[
                ApplicationStatus.JOINED,
                ApplicationStatus.REJECTED,
                ApplicationStatus.NOT_QUALIFIED,
                ApplicationStatus.WITHDRAWN,
                ApplicationStatus.OFFER_DECLINED,
                ApplicationStatus.NO_SHOW,
            ]
        )
        .count()
        + offers_qs.filter(status=OfferStatus.SENT, expires_at__lte=expiring_soon).count()
    )

    # Cost-per-Hire (Question Q-002 ledger + source costs + Shared AI Gateway token cost)
    cost_qs = RecruitmentCost.objects.filter(company=company)
    if active_filters.job_id:
        cost_qs = cost_qs.filter(job_id=active_filters.job_id)
    elif scope != "all":
        cost_qs = cost_qs.filter(Q(job_id__in=job_ids) | Q(job__isnull=True))
    if active_filters.source_code:
        cost_qs = cost_qs.filter(source_code=active_filters.source_code)
    if active_filters.date_from:
        cost_qs = cost_qs.filter(incurred_on__gte=active_filters.date_from)
    if active_filters.date_to:
        cost_qs = cost_qs.filter(incurred_on__lte=active_filters.date_to)

    ledger_cost = int(cost_qs.aggregate(v=Sum("amount_inr"))["v"] or 0)
    src_qs = JobSource.objects.filter(company=company)
    if active_filters.source_code:
        src_qs = src_qs.filter(code=active_filters.source_code)
    source_fixed_cost = int(src_qs.aggregate(v=Sum("cost_amount_inr"))["v"] or 0)

    ai_qs = AIEvaluation.objects.filter(company=company)
    if active_filters.date_from:
        ai_qs = ai_qs.filter(
            created_at__gte=timezone.make_aware(
                datetime.combine(active_filters.date_from, datetime.min.time()),
                timezone.get_current_timezone(),
            )
        )
    if active_filters.date_to:
        ai_qs = ai_qs.filter(
            created_at__lte=timezone.make_aware(
                datetime.combine(active_filters.date_to, datetime.max.time()),
                timezone.get_current_timezone(),
            )
        )
    ai_cost_dec = ai_qs.aggregate(v=Sum("estimated_cost_inr"))["v"] or Decimal("0.00")
    total_direct_cost_inr = ledger_cost + source_fixed_cost
    total_ai_cost_inr = round(float(ai_cost_dec), 2)
    combined_cost_inr = round(total_direct_cost_inr + total_ai_cost_inr, 2)
    cost_per_hire_inr = (
        round(combined_cost_inr / joined_count, 2) if joined_count > 0 else combined_cost_inr
    )

    # Top Sources Breakdown
    source_stats: dict[str, dict[str, Any]] = {}
    for app in apps_qs:
        code = app.source.code if app.source else "direct"
        name = app.source.name if app.source else "Direct"
        entry = source_stats.setdefault(
            code,
            {
                "source_code": code,
                "source_name": name,
                "applications": 0,
                "shortlisted": 0,
                "joined": 0,
                "conversion_rate_pct": 0.0,
            },
        )
        entry["applications"] += 1
        if app.status in SHORTLISTED_OR_LATER:
            entry["shortlisted"] += 1
        if app.status == ApplicationStatus.JOINED:
            entry["joined"] += 1
    top_sources = sorted(
        source_stats.values(), key=lambda x: (x["applications"], x["joined"]), reverse=True
    )
    for item in top_sources:
        item["conversion_rate_pct"] = (
            round((item["joined"] / item["applications"]) * 100.0, 2)
            if item["applications"] > 0
            else 0.0
        )

    # Recruiter Performance Breakdown
    rec_map: dict[str, dict[str, Any]] = {}
    for j in jobs_qs.select_related("created_by"):
        uid = str(j.created_by_id)
        entry = rec_map.setdefault(
            uid,
            {
                "recruiter_id": uid,
                "recruiter_name": j.created_by.full_name,
                "open_jobs": 0,
                "applications_handled": 0,
                "shortlisted": 0,
                "offers_sent": 0,
                "joined": 0,
            },
        )
        if j.status == JobStatus.OPEN:
            entry["open_jobs"] += 1
    for app in apps_qs:
        uid = str(app.job.created_by_id)
        entry = rec_map.setdefault(
            uid,
            {
                "recruiter_id": uid,
                "recruiter_name": app.job.created_by.full_name,
                "open_jobs": 0,
                "applications_handled": 0,
                "shortlisted": 0,
                "offers_sent": 0,
                "joined": 0,
            },
        )
        entry["applications_handled"] += 1
        if app.status in SHORTLISTED_OR_LATER:
            entry["shortlisted"] += 1
        if app.status in {
            ApplicationStatus.OFFER_SENT,
            ApplicationStatus.OFFER_ACCEPTED,
            ApplicationStatus.JOINED,
        }:
            entry["offers_sent"] += 1
        if app.status == ApplicationStatus.JOINED:
            entry["joined"] += 1

    recruiter_performance = sorted(
        rec_map.values(),
        key=lambda r: (r["joined"], r["shortlisted"], r["applications_handled"]),
        reverse=True,
    )

    # Anonymized tenant/scope-safe dropdown options for UI filters (no PII)
    scope_jobs_base = Job.objects.filter(company=company).select_related("created_by")
    if agency_only:
        scope_jobs_base = scope_jobs_base.filter(is_agency_job=True)
    if scope == "own" and actor_user is not None:
        scope_jobs_base = scope_jobs_base.filter(created_by=actor_user)
    elif scope == "assigned" and actor_user is not None:
        scope_jobs_base = scope_jobs_base.filter(
            id__in=Interview.objects.filter(
                company=company, interviewer=actor_user
            ).values_list("job_id", flat=True)
        )
    elif scope == "team" and actor_user is not None and getattr(actor_user, "department", ""):
        scope_jobs_base = scope_jobs_base.filter(
            created_by__department=actor_user.department
        )

    job_options = [
        {"id": str(row.id), "title": row.title}
        for row in scope_jobs_base.order_by("title")
    ]
    rec_opts_map: dict[str, str] = {}
    for row in scope_jobs_base:
        if row.created_by_id:
            rec_opts_map[str(row.created_by_id)] = row.created_by.full_name
    recruiter_options = [
        {"id": uid, "name": name}
        for uid, name in sorted(rec_opts_map.items(), key=lambda kv: kv[1])
    ]
    client_qs = ClientOrganization.objects.filter(company=company, is_active=True)
    if scope in {"own", "assigned"} and actor_user is not None:
        allowed_job_ids = list(scope_jobs_base.values_list("id", flat=True))
        shared_cids = set(
            SharedCandidateRecord.objects.filter(
                company=company, job_id__in=allowed_job_ids
            ).values_list("client_id", flat=True)
        )
        req_cids = set(
            ClientJobRequest.objects.filter(
                company=company, converted_job_id__in=allowed_job_ids
            ).values_list("client_id", flat=True)
        )
        client_qs = client_qs.filter(id__in=shared_cids | req_cids)
    client_options = [
        {"id": str(c.id), "name": c.name} for c in client_qs.order_by("name")
    ]
    source_options = [
        {"code": s.code, "name": s.name}
        for s in JobSource.objects.filter(company=company, is_active=True).order_by("name")
    ]

    return {
        "company_id": str(company.id),
        "company_name": company.name,
        "scope": scope,
        "filters": active_filters.to_dict(),
        "filter_options": {
            "jobs": job_options,
            "recruiters": recruiter_options,
            "clients": client_options,
            "sources": source_options,
        },
        "generated_at": now.isoformat(),
        "kpis": {
            "open_jobs": open_jobs,
            "applications_today": applications_today,
            "applications_this_week": applications_this_week,
            "total_applications": total_applications,
            "shortlisted_count": shortlisted_count,
            "shortlist_rate_pct": shortlist_rate_pct,
            "aptitude_completed_count": apt_completed_count,
            "aptitude_pass_rate_pct": aptitude_pass_rate_pct,
            "interviews_today": interviews_today,
            "integrity_flags_pending_review": integrity_flags_pending_review,
        },
        "avg_scores_per_round": {
            "screening_avg": round(float(screening_avg), 2),
            "aptitude_avg": round(float(aptitude_avg), 2),
            "round1_avg": round(float(round1_avg), 2),
            "round2_avg": round(float(round2_avg), 2),
            "hire_confidence_avg": round(float(hire_confidence_avg), 2),
        },
        "offers": {
            "sent_total": offers_sent_or_responded,
            "sent": offer_status_counts[OfferStatus.SENT],
            "accepted": offer_status_counts[OfferStatus.ACCEPTED],
            "declined": offer_status_counts[OfferStatus.DECLINED],
            "expired": offer_status_counts[OfferStatus.EXPIRED],
            "pending_approval": offer_status_counts[OfferStatus.PENDING_APPROVAL],
        },
        "joinings": {
            "joined": joined_count,
            "not_joined": not_joined_count,
            "pending": pending_joining_count,
        },
        "time_to_hire": {
            "avg_days": avg_tth,
            "min_days": min_tth,
            "max_days": max_tth,
            "forecast_days": forecast_days,
            "dropoff_risk_count": dropoff_risk_count,
        },
        "cost_per_hire": {
            "ledger_cost_inr": ledger_cost,
            "source_cost_inr": source_fixed_cost,
            "total_direct_cost_inr": total_direct_cost_inr,
            "total_ai_cost_inr": total_ai_cost_inr,
            "combined_cost_inr": combined_cost_inr,
            "joined_count": joined_count,
            "cost_per_hire_inr": cost_per_hire_inr,
            "formula": "(Direct Recruitment Costs + Source Spend + AI Token Spend) / Joined Count",
        },
        "funnel": funnel,
        "side_statuses": side_statuses,
        "top_sources": top_sources,
        "recruiter_performance": recruiter_performance,
    }


def reconcile_analytics_with_sql(
    *,
    company: Company,
    filters: AnalyticsFilters | None = None,
    scope: str = "all",
    actor_user=None,
) -> dict[str, Any]:
    """Cross-verify computed dashboard KPIs directly against raw SQL source queries & views."""
    dashboard = compute_analytics_dashboard(
        company=company, filters=filters, scope=scope, actor_user=actor_user
    )
    active_filters = filters or AnalyticsFilters()
    checks: list[dict[str, Any]] = []

    is_full_unfiltered = scope == "all" and not any(
        [
            active_filters.date_from,
            active_filters.date_to,
            active_filters.job_id,
            active_filters.recruiter_id,
            active_filters.client_id,
            active_filters.source_code,
        ]
    )

    if is_full_unfiltered:
        co_param = company.id if connection.vendor == "postgresql" else company.id.hex
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM jobs WHERE company_id = %s AND status = %s",
                [co_param, JobStatus.OPEN],
            )
            sql_open_jobs = int(cursor.fetchone()[0] or 0)
            cursor.execute("SELECT COUNT(*) FROM applications WHERE company_id = %s", [co_param])
            sql_total_apps = int(cursor.fetchone()[0] or 0)
            cursor.execute(
                "SELECT COUNT(*) FROM onboarding_records WHERE company_id = %s AND joining_status = %s",  # noqa: E501
                [co_param, OnboardingRecord.JoiningStatus.JOINED],
            )
            sql_joined = int(cursor.fetchone()[0] or 0)
            cursor.execute(
                "SELECT COUNT(*) FROM offers WHERE company_id = %s AND status = %s",
                [co_param, OfferStatus.DECLINED],
            )
            sql_declined = int(cursor.fetchone()[0] or 0)
            cursor.execute(
                "SELECT COALESCE(SUM(amount_inr), 0) FROM recruitment_costs WHERE company_id = %s",
                [co_param],
            )
            sql_cost = int(cursor.fetchone()[0] or 0)

            checks.extend(
                [
                    {
                        "metric": "open_jobs",
                        "dashboard_value": dashboard["kpis"]["open_jobs"],
                        "source_value": sql_open_jobs,
                        "matched": dashboard["kpis"]["open_jobs"] == sql_open_jobs,
                    },
                    {
                        "metric": "total_applications",
                        "dashboard_value": dashboard["kpis"]["total_applications"],
                        "source_value": sql_total_apps,
                        "matched": dashboard["kpis"]["total_applications"] == sql_total_apps,
                    },
                    {
                        "metric": "joined_count",
                        "dashboard_value": dashboard["joinings"]["joined"],
                        "source_value": sql_joined,
                        "matched": dashboard["joinings"]["joined"] == sql_joined,
                    },
                    {
                        "metric": "offers_declined",
                        "dashboard_value": dashboard["offers"]["declined"],
                        "source_value": sql_declined,
                        "matched": dashboard["offers"]["declined"] == sql_declined,
                    },
                    {
                        "metric": "ledger_cost_inr",
                        "dashboard_value": dashboard["cost_per_hire"]["ledger_cost_inr"],
                        "source_value": sql_cost,
                        "matched": dashboard["cost_per_hire"]["ledger_cost_inr"] == sql_cost,
                    },
                ]
            )

            if connection.vendor in {"postgresql", "mysql"}:
                if connection.vendor == "postgresql":
                    cursor.execute(
                        "SELECT table_name FROM information_schema.views "
                        "WHERE table_schema = current_schema()"
                    )
                    present_views = {str(r[0]) for r in cursor.fetchall()}
                else:
                    cursor.execute(
                        "SELECT TABLE_NAME FROM information_schema.VIEWS "
                        "WHERE TABLE_SCHEMA = DATABASE()"
                    )
                    present_views = {str(r[0]) for r in cursor.fetchall()}

                if "v_report_job_funnel" in present_views:
                    cursor.execute(
                        "SELECT COALESCE(SUM(total_applications), 0), "
                        "COALESCE(SUM(joined_count), 0) "
                        "FROM v_report_job_funnel WHERE company_id = %s",
                        [co_param],
                    )
                    view_row = cursor.fetchone()
                    view_apps = int(view_row[0] or 0)
                    view_joined = int(view_row[1] or 0)
                    app_joined_count = Application.objects.filter(
                        company=company, status=ApplicationStatus.JOINED
                    ).count()
                    checks.append(
                        {
                            "metric": "sql_view_v_report_job_funnel_apps",
                            "dashboard_value": dashboard["kpis"]["total_applications"],
                            "source_value": view_apps,
                            "matched": dashboard["kpis"]["total_applications"] == view_apps,
                        }
                    )
                    checks.append(
                        {
                            "metric": "sql_view_v_report_job_funnel_joined",
                            "dashboard_value": app_joined_count,
                            "source_value": view_joined,
                            "matched": app_joined_count == view_joined,
                        }
                    )
                if "v_report_offers_joinings_kpi" in present_views:
                    cursor.execute(
                        "SELECT COALESCE(SUM(offers_sent_total), 0), "
                        "COALESCE(SUM(offers_accepted), 0), "
                        "COALESCE(SUM(joined_count), 0) "
                        "FROM v_report_offers_joinings_kpi WHERE company_id = %s",
                        [co_param],
                    )
                    off_row = cursor.fetchone()
                    checks.extend(
                        [
                            {
                                "metric": "sql_view_v_report_offers_sent",
                                "dashboard_value": dashboard["offers"]["sent_total"],
                                "source_value": int(off_row[0] or 0),
                                "matched": dashboard["offers"]["sent_total"]
                                == int(off_row[0] or 0),
                            },
                            {
                                "metric": "sql_view_v_report_offers_accepted",
                                "dashboard_value": dashboard["offers"]["accepted"],
                                "source_value": int(off_row[1] or 0),
                                "matched": dashboard["offers"]["accepted"] == int(off_row[1] or 0),
                            },
                            {
                                "metric": "sql_view_v_report_offers_joined",
                                "dashboard_value": dashboard["joinings"]["joined"],
                                "source_value": int(off_row[2] or 0),
                                "matched": dashboard["joinings"]["joined"] == int(off_row[2] or 0),
                            },
                        ]
                    )
                if "v_report_round_scores" in present_views:
                    cursor.execute(
                        "SELECT COALESCE(SUM(pending_integrity_reviews), 0) "
                        "FROM v_report_round_scores WHERE company_id = %s",
                        [co_param],
                    )
                    pending_flags = int(cursor.fetchone()[0] or 0)
                    checks.append(
                        {
                            "metric": "sql_view_v_report_round_scores_pending_integrity",
                            "dashboard_value": dashboard["kpis"]["integrity_flags_pending_review"],
                            "source_value": pending_flags,
                            "matched": dashboard["kpis"]["integrity_flags_pending_review"]
                            == pending_flags,
                        }
                    )
                if "v_report_cost_per_hire" in present_views:
                    cursor.execute(
                        "SELECT COALESCE(SUM(ledger_cost_inr), 0) "
                        "FROM v_report_cost_per_hire WHERE company_id = %s",
                        [co_param],
                    )
                    view_ledger_cost = int(cursor.fetchone()[0] or 0)
                    checks.append(
                        {
                            "metric": "sql_view_v_report_cost_per_hire_ledger",
                            "dashboard_value": dashboard["cost_per_hire"]["ledger_cost_inr"],
                            "source_value": view_ledger_cost,
                            "matched": dashboard["cost_per_hire"]["ledger_cost_inr"]
                            == view_ledger_cost,
                        }
                    )
    else:
        funnel_sum = sum(row["count"] for row in dashboard["funnel"]) + sum(
            row["count"] for row in dashboard["side_statuses"]
        )
        checks.append(
            {
                "metric": "filtered_funnel_sum_vs_total_applications",
                "dashboard_value": dashboard["kpis"]["total_applications"],
                "source_value": funnel_sum,
                "matched": dashboard["kpis"]["total_applications"] == funnel_sum,
            }
        )

    is_reconciled = all(c["matched"] for c in checks)
    return {
        "company_id": str(company.id),
        "scope": scope,
        "database_vendor": connection.vendor,
        "is_reconciled": is_reconciled,
        "checked_at": timezone.now().isoformat(),
        "checks": checks,
    }


def build_analytics_xlsx_bytes(
    *, company: Company, dashboard_data: dict[str, Any]
) -> bytes:
    """Export anonymized executive KPIs, funnel, sources, recruiters & costs to .xlsx."""
    wb = Workbook()
    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws_kpi = wb.active
    ws_kpi.title = "Executive KPIs"
    ws_kpi.append(["Metric", "Value", "Company", "Scope"])
    for cell in ws_kpi[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left")

    kpis = dashboard_data["kpis"]
    avg = dashboard_data["avg_scores_per_round"]
    offers = dashboard_data["offers"]
    joinings = dashboard_data["joinings"]
    tth = dashboard_data["time_to_hire"]
    cph = dashboard_data["cost_per_hire"]
    kpi_rows = [
        ("Open Jobs", kpis["open_jobs"]),
        ("Applications Today", kpis["applications_today"]),
        ("Applications This Week", kpis["applications_this_week"]),
        ("Total Applications", kpis["total_applications"]),
        ("Shortlist Rate (%)", kpis["shortlist_rate_pct"]),
        ("Aptitude Pass Rate (%)", kpis["aptitude_pass_rate_pct"]),
        ("Avg Screening Score", avg["screening_avg"]),
        ("Avg Aptitude Score", avg["aptitude_avg"]),
        ("Avg Round 1 Score", avg["round1_avg"]),
        ("Avg Round 2 Score", avg["round2_avg"]),
        ("Avg Hire Confidence Score", avg["hire_confidence_avg"]),
        ("Interviews Today", kpis["interviews_today"]),
        ("Offers Sent Total", offers["sent_total"]),
        ("Offers Accepted", offers["accepted"]),
        ("Offers Declined", offers["declined"]),
        ("Offers Expired", offers["expired"]),
        ("Joined", joinings["joined"]),
        ("Not Joined", joinings["not_joined"]),
        ("Avg Time-to-Hire (Days)", tth["avg_days"]),
        ("Forecast Time-to-Hire (Days)", tth["forecast_days"]),
        ("Drop-Off Risk Count", tth["dropoff_risk_count"]),
        ("Cost-per-Hire (INR)", cph["cost_per_hire_inr"]),
        ("Combined Direct + AI Spend (INR)", cph["combined_cost_inr"]),
        ("Integrity Flags Pending Review", kpis["integrity_flags_pending_review"]),
    ]
    for metric, val in kpi_rows:
        ws_kpi.append([metric, val, company.name, dashboard_data["scope"]])

    ws_funnel = wb.create_sheet("Pipeline Funnel")
    ws_funnel.append(["Stage Code", "Stage Label", "Candidate Count"])
    for cell in ws_funnel[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in [*dashboard_data["funnel"], *dashboard_data["side_statuses"]]:
        ws_funnel.append([row["stage"], row["label"], row["count"]])

    ws_src = wb.create_sheet("Top Sources")
    ws_src.append(["Source Code", "Source Name", "Applications", "Shortlisted", "Joined", "Conversion %"])  # noqa: E501
    for cell in ws_src[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in dashboard_data["top_sources"]:
        ws_src.append(
            [
                row["source_code"],
                row["source_name"],
                row["applications"],
                row["shortlisted"],
                row["joined"],
                row["conversion_rate_pct"],
            ]
        )

    ws_rec = wb.create_sheet("Recruiter Performance")
    ws_rec.append(["Recruiter", "Open Jobs", "Applications Handled", "Shortlisted", "Offers Sent", "Joined"])  # noqa: E501
    for cell in ws_rec[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in dashboard_data["recruiter_performance"]:
        ws_rec.append(
            [
                row["recruiter_name"],
                row["open_jobs"],
                row["applications_handled"],
                row["shortlisted"],
                row["offers_sent"],
                row["joined"],
            ]
        )

    ws_cost = wb.create_sheet("Cost Breakdown")
    ws_cost.append(["Component", "Amount (INR)"])
    for cell in ws_cost[1]:
        cell.fill = header_fill
        cell.font = header_font
    ws_cost.append(["Recruitment Cost Ledger Total", cph["ledger_cost_inr"]])
    ws_cost.append(["Job Source Fixed Cost", cph["source_cost_inr"]])
    ws_cost.append(["Shared AI Gateway Spend", cph["total_ai_cost_inr"]])
    ws_cost.append(["Combined Cost Total", cph["combined_cost_inr"]])
    ws_cost.append(["Joined Candidates", cph["joined_count"]])
    ws_cost.append(["Cost-per-Hire (INR)", cph["cost_per_hire_inr"]])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_analytics_pdf_bytes(
    *, company: Company, dashboard_data: dict[str, Any]
) -> tuple[bytes, str]:
    """Generate anonymized analytics PDF report via WeasyPrint or %PDF-1.4 fallback."""
    kpis = dashboard_data["kpis"]
    offers = dashboard_data["offers"]
    joinings = dashboard_data["joinings"]
    tth = dashboard_data["time_to_hire"]
    cph = dashboard_data["cost_per_hire"]
    avg = dashboard_data["avg_scores_per_round"]

    funnel_rows = "".join(
        f"<tr><td style='padding:4px;border:1px solid #bfdbfe;'>{html.escape(r['label'])}</td>"
        f"<td style='padding:4px;border:1px solid #bfdbfe;text-align:right;'>{r['count']}</td></tr>"
        for r in dashboard_data["funnel"]
    )
    html_body = (
        "<!DOCTYPE html>\n<html lang='en'>\n<head><meta charset='utf-8'>"
        f"<title>Hiring Analytics - {html.escape(company.name)}</title></head>\n"
        "<body style='font-family:Arial,sans-serif;color:#0f172a;padding:24px;'>\n"
        f"  <h1 style='color:#1e40af;margin-bottom:4px;'>{html.escape(company.name)} "
        "- Recruitment Analytics Report</h1>\n"
        f"  <p style='color:#475569;margin-top:0;'>Scope: {html.escape(dashboard_data['scope'])} "
        "| Anonymized Executive Summary</p>\n"
        f"  <p><strong>Open Jobs:</strong> {kpis['open_jobs']} | "
        f"<strong>Total Apps:</strong> {kpis['total_applications']} | "
        f"<strong>Shortlist Rate:</strong> {kpis['shortlist_rate_pct']}% | "
        f"<strong>Aptitude Pass Rate:</strong> {kpis['aptitude_pass_rate_pct']}%</p>\n"
        f"  <p><strong>Offers Sent/Accepted/Declined:</strong> {offers['sent']} / "
        f"{offers['accepted']} / {offers['declined']} | "
        f"<strong>Joined:</strong> {joinings['joined']} | "
        f"<strong>Time-to-Hire:</strong> {tth['avg_days']}d | "
        f"<strong>Cost-per-Hire:</strong> INR {cph['cost_per_hire_inr']}</p>\n"
        f"  <p><strong>Round Avg Scores (Screen/Apt/R1/R2/HC):</strong> "
        f"{avg['screening_avg']} / {avg['aptitude_avg']} / {avg['round1_avg']} / "
        f"{avg['round2_avg']} / {avg['hire_confidence_avg']}</p>\n"
        "  <table style='border-collapse:collapse;width:100%;margin-top:12px;'>\n"
        "    <thead><tr style='background:#eff6ff;'>"
        "<th style='padding:6px;border:1px solid #bfdbfe;text-align:left;'>Pipeline Stage</th>"
        "<th style='padding:6px;border:1px solid #bfdbfe;text-align:right;'>Count</th>"
        "</tr></thead>\n"
        f"    <tbody>{funnel_rows}</tbody>\n"
        "  </table>\n</body>\n</html>"
    )

    lines = [
        f"{company.name} - Hiring Analytics Executive Report",
        f"Scope: {dashboard_data['scope']} | Generated: {dashboard_data['generated_at'][:19]}",
        f"Open Jobs: {kpis['open_jobs']} | Apps Today/Week/Total: {kpis['applications_today']}/{kpis['applications_this_week']}/{kpis['total_applications']}",  # noqa: E501
        f"Shortlist Rate: {kpis['shortlist_rate_pct']}% | Aptitude Pass Rate: {kpis['aptitude_pass_rate_pct']}%",  # noqa: E501
        f"Avg Scores (Scr/Apt/R1/R2/HC): {avg['screening_avg']}/{avg['aptitude_avg']}/{avg['round1_avg']}/{avg['round2_avg']}/{avg['hire_confidence_avg']}",  # noqa: E501
        f"Interviews Today: {kpis['interviews_today']} | Pending Integrity Flags: {kpis['integrity_flags_pending_review']}",  # noqa: E501
        f"Offers Sent/Accepted/Declined: {offers['sent_total']}/{offers['accepted']}/{offers['declined']} | Joined: {joinings['joined']}",  # noqa: E501
        f"Time-to-Hire Avg/Forecast: {tth['avg_days']}d / {tth['forecast_days']}d | Drop-off Risk: {tth['dropoff_risk_count']}",  # noqa: E501
        f"Cost-per-Hire: INR {cph['cost_per_hire_inr']} (Combined: INR {cph['combined_cost_inr']})",  # noqa: E501
        "--- Stage Funnel ---",
        *[f"  {r['label']}: {r['count']}" for r in dashboard_data["funnel"]],
    ]
    return render_html_with_pdf_fallback(html_body, lines)
