"""Tenant- & RBAC-scoped Candidate, TalentPool, Timeline, and AI Screening views."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import ConsentRecord
from apps.candidates.models import Candidate, CandidateSkill, ScreeningResult, TalentPoolEntry
from apps.candidates.screening_service import (
    add_candidate_to_talent_pool,
    override_screening_result,
    run_application_screening,
    screen_job_applications,
)
from apps.candidates.serializers import (
    CandidateDetailSerializer,
    CandidateListSerializer,
    CandidateProfileUpdateSerializer,
    ScreeningOverrideSerializer,
    ScreeningResultSerializer,
    TalentPoolEntrySerializer,
    TalentPoolUpsertSerializer,
    is_blind_redacted_candidate,
)
from apps.candidates.tasks import screen_application_task
from apps.jobs.models import Application, Job
from apps.rbac.permissions import HasDynamicRBACPermission
from apps.tenants.models import AuditLog
from apps.tenants.services import record_audit_event


def _scoped_candidates_queryset(request):
    qs = (
        Candidate.objects.filter(company_id=request.user.company_id)
        .annotate(applications_count=Count("applications", distinct=True))
        .prefetch_related(
            "skills",
            "talent_pool_entries__added_by",
            Prefetch(
                "applications",
                queryset=Application.objects.select_related(
                    "job", "source", "screening_result"
                ).order_by("-created_at"),
            ),
        )
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(applications__job__created_by=request.user).distinct()
    elif scope == "team" and request.user.department:
        qs = qs.filter(
            applications__job__created_by__department=request.user.department
        ).distinct()
    return qs


def _scoped_jobs_for_screening(request):
    qs = Job.objects.filter(company_id=request.user.company_id)
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(created_by=request.user)
    elif scope == "team" and request.user.department:
        qs = qs.filter(created_by__department=request.user.department)
    return qs


def _scoped_screening_queryset(request):
    qs = (
        ScreeningResult.objects.filter(company_id=request.user.company_id)
        .select_related("job", "application", "candidate", "overridden_by")
        .order_by("-match_score", "-created_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(job__created_by=request.user)
    elif scope == "team" and request.user.department:
        qs = qs.filter(job__created_by__department=request.user.department)
    return qs


class CandidateListView(APIView):
    """List & filter candidates within current company and RBAC scope."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Candidates"],
        summary="List company candidates with skill, search, and talent-pool filters",
        parameters=[
            OpenApiParameter(name="search", type=str, required=False),
            OpenApiParameter(name="skill", type=str, required=False),
            OpenApiParameter(name="talent_pool", type=bool, required=False),
        ],
        responses={200: CandidateListSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_candidates_queryset(request).order_by("-created_at")
        search = (request.query_params.get("search") or "").strip()
        skill = (request.query_params.get("skill") or "").strip().lower()
        talent_pool = (request.query_params.get("talent_pool") or "").strip().lower()

        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(location__icontains=search)
                | Q(current_role__icontains=search)
                | Q(skills__name__icontains=search)
            ).distinct()
        if skill:
            qs = qs.filter(skills__normalized_name__icontains=skill).distinct()
        if talent_pool in {"1", "true", "yes"}:
            qs = qs.filter(is_talent_pool=True)

        return Response(CandidateListSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class CandidateDetailView(APIView):
    """Retrieve or update candidate profile, skills & linked applications."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "candidates.read",
        "PATCH": "candidates.update",
    }

    @extend_schema(
        tags=["Candidates"],
        summary="Get candidate profile with skills, talent pool, and linked applications",
        responses={200: CandidateDetailSerializer},
    )
    def get(self, request, candidate_id):
        candidate = get_object_or_404(_scoped_candidates_queryset(request), id=candidate_id)
        return Response(CandidateDetailSerializer(candidate).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Candidates"],
        summary="Update structured candidate profile & skill tags",
        request=CandidateProfileUpdateSerializer,
        responses={200: CandidateDetailSerializer},
    )
    def patch(self, request, candidate_id):
        candidate = get_object_or_404(_scoped_candidates_queryset(request), id=candidate_id)
        serializer = CandidateProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        skills_list = data.pop("skills", None)
        for field, val in data.items():
            setattr(candidate, field, val)
        candidate.full_clean()
        candidate.save()

        if skills_list is not None:
            for sk in skills_list:
                clean = sk.strip()[:80]
                if not clean:
                    continue
                CandidateSkill.objects.update_or_create(
                    candidate=candidate,
                    normalized_name=clean.lower(),
                    defaults={
                        "company": candidate.company,
                        "name": clean,
                        "source": "manual",
                    },
                )

        record_audit_event(
            company=candidate.company,
            actor_user=request.user,
            action="candidate.profile_updated",
            module="candidates",
            target_type="Candidate",
            target_id=str(candidate.id),
            request=request,
        )
        refreshed = _scoped_candidates_queryset(request).get(id=candidate.id)
        return Response(CandidateDetailSerializer(refreshed).data, status=status.HTTP_200_OK)


class CandidateTimelineView(APIView):
    """Chronological timeline across applications, screening scores, overrides & audit logs."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Candidates"],
        summary="Get unified candidate journey timeline",
        responses={200: {"type": "object"}},
    )
    def get(self, request, candidate_id):
        candidate = get_object_or_404(_scoped_candidates_queryset(request), id=candidate_id)
        blind = is_blind_redacted_candidate(candidate)
        events: list[dict] = []

        for app in candidate.applications.all():
            events.append(
                {
                    "timestamp": app.created_at.isoformat(),
                    "event_type": "application_submitted",
                    "title": f"Applied to {app.job.title}",
                    "details": (
                        f"Source: {app.source.code if app.source_id else 'career_page'}"
                        + (f" · {app.duplicate_match_reason}" if app.duplicate_detected else "")
                    ),
                }
            )
            for hist in app.status_history.select_related("changed_by").all():
                events.append(
                    {
                        "timestamp": hist.created_at.isoformat(),
                        "event_type": "status_changed",
                        "title": (
                            f"{app.job.title}: {hist.from_status or 'new'} -> {hist.to_status}"
                        ),
                        "details": hist.reason,
                    }
                )
            sr = getattr(app, "screening_result", None)
            if sr is not None:
                events.append(
                    {
                        "timestamp": sr.screened_at.isoformat(),
                        "event_type": "ai_screening",
                        "title": f"AI Screening ({app.job.title}): {sr.match_score}% -> {sr.recommended_outcome}",  # noqa: E501
                        "details": sr.reason_summary,
                    }
                )
                if sr.overridden_by_id and sr.overridden_at:
                    events.append(
                        {
                            "timestamp": sr.overridden_at.isoformat(),
                            "event_type": "screening_override",
                            "title": f"Human Override -> {sr.final_outcome}",
                            "details": sr.override_reason,
                        }
                    )

        if candidate.portal_user_id:
            for c in ConsentRecord.objects.filter(
                company=candidate.company,
                user=candidate.portal_user,
            ):
                events.append(
                    {
                        "timestamp": c.created_at.isoformat(),
                        "event_type": "consent_recorded",
                        "title": f"DPDP Consent ({c.consent_type}): {'Accepted' if c.accepted else 'Withdrawn'}",  # noqa: E501
                        "details": f"Policy {c.policy_version}",
                    }
                )

        app_ids = [str(a.id) for a in candidate.applications.all()]
        from apps.aptitude.models import TestAttempt
        from apps.interviews.models import Interview

        apt_attempts = TestAttempt.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ).select_related("test")
        for att in apt_attempts:
            events.append(
                {
                    "timestamp": att.created_at.isoformat(),
                    "event_type": "aptitude_invited",
                    "title": f"Aptitude Test Invited: {att.test.title}",
                    "details": f"Status: {att.status} · Score: {att.score_percentage}% · Integrity: {att.integrity_score}/100",  # noqa: E501
                }
            )
            if att.reviewed_at:
                events.append(
                    {
                        "timestamp": att.reviewed_at.isoformat(),
                        "event_type": "proctoring_review",
                        "title": f"Integrity Review: {att.integrity_review_status}",
                        "details": att.review_decision_reason,
                    }
                )

        round1_interviews = Interview.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ).select_related("job", "scorecard")
        for iv in round1_interviews:
            events.append(
                {
                    "timestamp": (iv.scheduled_start_at or iv.created_at).isoformat(),
                    "event_type": "interview_scheduled",
                    "title": f"{iv.title} ({iv.status})",
                    "details": f"Job: {iv.job.title} · Calendar: {iv.calendar_provider}",
                }
            )
            if iv.completed_at and getattr(iv, "scorecard", None):
                sc = iv.scorecard
                events.append(
                    {
                        "timestamp": iv.completed_at.isoformat(),
                        "event_type": "interview_completed",
                        "title": f"Round 1 AI Scorecard: {sc.weighted_total_score}% ({'Passed' if sc.passed else 'Below Pass Mark'})",  # noqa: E501
                        "details": sc.summary_reason,
                    }
                )
            elif iv.last_no_show_at:
                events.append(
                    {
                        "timestamp": iv.last_no_show_at.isoformat(),
                        "event_type": "interview_no_show",
                        "title": f"Interview No-show Update ({iv.status})",
                        "details": f"No-show count: {iv.no_show_count}",
                    }
                )

        from apps.assessments.models import AssessmentAttempt

        round2_attempts = AssessmentAttempt.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ).select_related("assessment", "job")
        for r2 in round2_attempts:
            events.append(
                {
                    "timestamp": r2.created_at.isoformat(),
                    "event_type": "round2_invited",
                    "title": f"Round 2 Invited: {r2.assessment.title}",
                    "details": f"Track: {r2.assessment.get_role_track_display()} · Job: {r2.job.title}",  # noqa: E501
                }
            )
            if r2.submitted_at:
                events.append(
                    {
                        "timestamp": r2.submitted_at.isoformat(),
                        "event_type": "round2_submitted",
                        "title": (
                            f"Round 2 Score: {r2.total_score}% "
                            f"({'Passed' if r2.passed else 'Below Pass Mark'})"
                        ),
                        "details": r2.ai_evaluation_summary,
                    }
                )
            if r2.plagiarism_flagged and r2.submitted_at:
                events.append(
                    {
                        "timestamp": r2.submitted_at.isoformat(),
                        "event_type": "round2_plagiarism_flagged",
                        "title": f"Round 2 Plagiarism Flag ({r2.max_plagiarism_percent}% match)",  # noqa: E501
                        "details": (
                            f"Copy/paste: {r2.copy_paste_count}, Tab switches: {r2.tab_switch_count}"  # noqa: E501
                        ),
                    }
                )
            if r2.reviewed_at:
                events.append(
                    {
                        "timestamp": r2.reviewed_at.isoformat(),
                        "event_type": "round2_reviewed",
                        "title": "Round 2 Reviewer Feedback",
                        "details": r2.reviewer_notes,
                    }
                )

        from apps.hiring.models import (
            ClientFeedback,
            HireConfidenceReport,
            HRFeedback,
            HRInterview,
            SharedCandidateRecord,
        )

        for sh in SharedCandidateRecord.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ).select_related("client", "job"):
            events.append(
                {
                    "timestamp": sh.created_at.isoformat(),
                    "event_type": "client_shared",
                    "title": f"Shared with Client ({sh.client.name if sh.client else 'Client'})",
                    "details": f"Job: {sh.job.title} · Status: {sh.status}",
                }
            )
            for cf in ClientFeedback.objects.filter(
                company=candidate.company,
                shared_candidate=sh,
            ).select_related("author"):
                events.append(
                    {
                        "timestamp": cf.created_at.isoformat(),
                        "event_type": "client_feedback",
                        "title": f"Client Review ({cf.action}): {cf.author.full_name}",
                        "details": cf.comment,
                    }
                )

        for hcr in HireConfidenceReport.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ):
            events.append(
                {
                    "timestamp": hcr.created_at.isoformat(),
                    "event_type": "hire_confidence_generated",
                    "title": f"AI Hire Confidence: {hcr.confidence_score}% ({hcr.recommendation})",
                    "details": hcr.summary,
                }
            )

        for hiv in HRInterview.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ).select_related("job"):
            events.append(
                {
                    "timestamp": (hiv.scheduled_start_at or hiv.created_at).isoformat(),
                    "event_type": "hr_interview_scheduled",
                    "title": f"HR Interview Scheduled ({hiv.get_meeting_provider_display()})",
                    "details": f"Job: {hiv.job.title} · Decision: {hiv.final_decision}",
                }
            )

        for hf in HRFeedback.objects.filter(
            company=candidate.company,
            application__candidate=candidate,
        ).select_related("author"):
            events.append(
                {
                    "timestamp": hf.created_at.isoformat(),
                    "event_type": "hr_decision_saved",
                    "title": f"HR Decision ({hf.decision}): {hf.author.full_name}",
                    "details": f"{hf.decision_reason} — {hf.feedback_notes}",
                }
            )

        from apps.offers.models import (
            OfferLetter,
            OfferStatus,
            OnboardingDocStatus,
            OnboardingDocument,
            OnboardingRecord,
        )

        for off in OfferLetter.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ).select_related("approved_by", "job"):
            events.append(
                {
                    "timestamp": off.created_at.isoformat(),
                    "event_type": "offer_created",
                    "title": f"Offer Drafted: {off.designation}",
                    "details": f"Job: {off.job.title} · CTC: INR {off.annual_ctc_inr:,}",
                }
            )
            if off.approved_at:
                events.append(
                    {
                        "timestamp": off.approved_at.isoformat(),
                        "event_type": "offer_approved",
                        "title": (
                            f"Offer Approved by "
                            f"{off.approved_by.full_name if off.approved_by else 'HR Manager'}"
                        ),
                        "details": f"Designation: {off.designation}",
                    }
                )
            if off.sent_at:
                events.append(
                    {
                        "timestamp": off.sent_at.isoformat(),
                        "event_type": "offer_sent",
                        "title": f"Offer Sent ({off.validity_days}d validity)",
                        "details": f"Location: {off.work_location} · Joining: {off.joining_date}",
                    }
                )
            if off.accepted_at:
                events.append(
                    {
                        "timestamp": off.accepted_at.isoformat(),
                        "event_type": "offer_accepted",
                        "title": "Offer Accepted via Passkey",
                        "details": (
                            f"Device: {off.accepted_device or 'Passkey'} · "
                            f"IP: {off.accepted_ip or 'recorded'}"
                        ),
                    }
                )
            elif off.status == OfferStatus.DECLINED and off.responded_at:
                events.append(
                    {
                        "timestamp": off.responded_at.isoformat(),
                        "event_type": "offer_declined",
                        "title": "Offer Declined by Candidate",
                        "details": off.decline_reason or "Declined in Candidate Portal",
                    }
                )
            elif off.status == OfferStatus.EXPIRED and off.expires_at:
                events.append(
                    {
                        "timestamp": off.expires_at.isoformat(),
                        "event_type": "offer_expired",
                        "title": "Offer Expired",
                        "details": f"Expired on {off.expires_at.date().isoformat()}",
                    }
                )

        for doc in OnboardingDocument.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ):
            if doc.uploaded_at:
                events.append(
                    {
                        "timestamp": doc.uploaded_at.isoformat(),
                        "event_type": "onboarding_doc_uploaded",
                        "title": f"Onboarding Upload: {doc.get_doc_type_display()}",
                        "details": doc.original_filename or "Document uploaded",
                    }
                )
            if doc.verified_at:
                events.append(
                    {
                        "timestamp": doc.verified_at.isoformat(),
                        "event_type": (
                            "onboarding_doc_verified"
                            if doc.status == OnboardingDocStatus.VERIFIED
                            else "onboarding_doc_rejected"
                        ),
                        "title": (
                            f"Onboarding {doc.get_status_display()}: "
                            f"{doc.get_doc_type_display()}"
                        ),
                        "details": doc.verification_reason or doc.original_filename or "",
                    }
                )

        for rec in OnboardingRecord.objects.filter(
            company=candidate.company,
            candidate=candidate,
        ):
            if rec.joining_status in {
                OnboardingRecord.JoiningStatus.JOINED,
                OnboardingRecord.JoiningStatus.NOT_JOINED,
            }:
                events.append(
                    {
                        "timestamp": (rec.joined_at or rec.updated_at).isoformat(),
                        "event_type": f"joining_{rec.joining_status}",
                        "title": f"Joining Status: {rec.get_joining_status_display()}",
                        "details": rec.notes or f"Expected joining: {rec.expected_joining_date}",
                    }
                )

        audit_rows = AuditLog.objects.filter(
            company=candidate.company,
            target_id__in=[str(candidate.id), *app_ids],
        ).order_by("-created_at")[:50]
        for row in audit_rows:
            events.append(
                {
                    "timestamp": row.created_at.isoformat(),
                    "event_type": "audit",
                    "title": row.action,
                    "details": row.reason or f"Module: {row.module}",
                }
            )

        events.sort(key=lambda e: e["timestamp"], reverse=True)
        return Response(
            {
                "candidate_id": str(candidate.id),
                "candidate_name": (
                    f"Candidate #{str(candidate.id)[:6].upper()}" if blind else candidate.full_name
                ),
                "blind_redacted": blind,
                "events": events,
            },
            status=status.HTTP_200_OK,
        )


class TalentPoolListView(APIView):
    """List candidates curated into the company Talent Pool."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Candidates"],
        summary="List company Talent Pool candidates",
        responses={200: CandidateListSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_candidates_queryset(request).filter(is_talent_pool=True)
        return Response(CandidateListSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class CandidateTalentPoolView(APIView):
    """Add or remove a candidate from the company Talent Pool."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "POST": "candidates.update",
        "DELETE": "candidates.update",
    }

    @extend_schema(
        tags=["Candidates"],
        summary="Add candidate to Talent Pool",
        request=TalentPoolUpsertSerializer,
        responses={200: TalentPoolEntrySerializer},
    )
    def post(self, request, candidate_id):
        candidate = get_object_or_404(_scoped_candidates_queryset(request), id=candidate_id)
        serializer = TalentPoolUpsertSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        entry = add_candidate_to_talent_pool(
            candidate=candidate,
            actor=request.user,
            category=serializer.validated_data.get("category", "General Bench"),
            tags=serializer.validated_data.get("tags_json", []),
            notes=serializer.validated_data.get("notes", ""),
        )
        return Response(TalentPoolEntrySerializer(entry).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Candidates"],
        summary="Remove candidate from Talent Pool",
        responses={200: {"type": "object"}},
    )
    def delete(self, request, candidate_id):
        candidate = get_object_or_404(_scoped_candidates_queryset(request), id=candidate_id)
        TalentPoolEntry.objects.filter(company=candidate.company, candidate=candidate).update(
            is_active=False
        )
        candidate.is_talent_pool = False
        candidate.save(update_fields=["is_talent_pool", "updated_at"])
        record_audit_event(
            company=candidate.company,
            actor_user=request.user,
            action="candidate.talent_pool_removed",
            module="candidates",
            target_type="Candidate",
            target_id=str(candidate.id),
            request=request,
        )
        return Response({"is_talent_pool": False}, status=status.HTTP_200_OK)


class ApplicationScreenView(APIView):
    """Parse CV and run shared AI Gateway screening for an application."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.update"

    @extend_schema(
        tags=["AI Screening"],
        summary="Run CV parsing & AI screening on an application",
        parameters=[OpenApiParameter(name="async", type=bool, required=False)],
        request=None,
        responses={200: ScreeningResultSerializer},
    )
    def post(self, request, application_id):
        qs = Application.objects.filter(company_id=request.user.company_id).select_related(
            "company", "job", "candidate"
        )
        scope = getattr(request, "rbac_scope", "own")
        if scope == "own":
            qs = qs.filter(job__created_by=request.user)
        elif scope == "team" and request.user.department:
            qs = qs.filter(job__created_by__department=request.user.department)
        app = get_object_or_404(qs, id=application_id)

        if request.query_params.get("async") in {"1", "true", "yes"}:
            screen_application_task.delay(
                company_id=str(request.user.company_id),
                application_id=str(app.id),
            )
            return Response(
                {"status": "queued", "application_id": str(app.id)},
                status=status.HTTP_202_ACCEPTED,
            )

        res = run_application_screening(application=app, actor_user=request.user, request=request)
        refreshed = _scoped_screening_queryset(request).get(id=res.id)
        return Response(ScreeningResultSerializer(refreshed).data, status=status.HTTP_200_OK)


class JobScreenBatchView(APIView):
    """Screen all applications on a job requisition."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.update"

    @extend_schema(
        tags=["AI Screening"],
        summary="Run AI screening across all applications for a job",
        request=None,
        responses={200: ScreeningResultSerializer(many=True)},
    )
    def post(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_for_screening(request), id=job_id)
        results = screen_job_applications(job=job, actor_user=request.user)
        ids = [r.id for r in results]
        qs = _scoped_screening_queryset(request).filter(id__in=ids)
        return Response(ScreeningResultSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class JobScreeningListView(APIView):
    """List AI screening cards for a job with optional outcome & fake-flag filters."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "screening.read"

    @extend_schema(
        tags=["AI Screening"],
        summary="List job screening cards (blind-mode aware)",
        parameters=[
            OpenApiParameter(name="outcome", type=str, required=False),
            OpenApiParameter(name="flagged_only", type=bool, required=False),
        ],
        responses={200: ScreeningResultSerializer(many=True)},
    )
    def get(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_for_screening(request), id=job_id)
        qs = _scoped_screening_queryset(request).filter(job=job)
        outcome = (request.query_params.get("outcome") or "").strip()
        if outcome:
            qs = qs.filter(final_outcome=outcome)
        if request.query_params.get("flagged_only") in {"1", "true", "yes"}:
            qs = qs.filter(fake_cv_flagged=True)
        return Response(ScreeningResultSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class JobScreeningCompareView(APIView):
    """Compare up to 4 candidates side by side on a job (blind-mode aware)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "screening.read"

    @extend_schema(
        tags=["AI Screening"],
        summary="Side-by-side comparison of candidate screening results for a job",
        parameters=[OpenApiParameter(name="ids", type=str, required=False)],
        responses={200: ScreeningResultSerializer(many=True)},
    )
    def get(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_for_screening(request), id=job_id)
        raw_ids = (request.query_params.get("ids") or "").strip()
        qs = _scoped_screening_queryset(request).filter(job=job)
        if raw_ids:
            id_list = [item.strip() for item in raw_ids.split(",") if item.strip()][:4]
            qs = qs.filter(id__in=id_list)
        else:
            qs = qs[:4]
        return Response(ScreeningResultSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class FlaggedScreeningListView(APIView):
    """Fake, copied, impossible-date, overlapping-job, and prompt-injection review queue."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "screening.read"

    @extend_schema(
        tags=["AI Screening"],
        summary="List fake/copied/anomalous CV screening records for recruiter review",
        responses={200: ScreeningResultSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_screening_queryset(request).filter(fake_cv_flagged=True)
        return Response(ScreeningResultSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class ScreeningOverrideView(APIView):
    """Human Recruiter/HR Manager override requiring a mandatory written reason & audit log."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "screening.override"

    @extend_schema(
        tags=["AI Screening"],
        summary="Override AI screening decision with mandatory written reason",
        request=ScreeningOverrideSerializer,
        responses={200: ScreeningResultSerializer},
    )
    def post(self, request, screening_id):
        screening_qs = ScreeningResult.objects.filter(
            company_id=request.user.company_id
        ).select_related("job", "application", "candidate", "company")
        scope = getattr(request, "rbac_scope", "own")
        if scope == "own":
            screening_qs = screening_qs.filter(job__created_by=request.user)
        elif scope == "team" and request.user.department:
            screening_qs = screening_qs.filter(job__created_by__department=request.user.department)
        screening = get_object_or_404(screening_qs, id=screening_id)

        serializer = ScreeningOverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = override_screening_result(
                screening_result=screening,
                target_outcome=serializer.validated_data["target_outcome"],
                actor=request.user,
                reason=serializer.validated_data["reason"],
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)

        refreshed = _scoped_screening_queryset(request).get(id=updated.id)
        return Response(ScreeningResultSerializer(refreshed).data, status=status.HTTP_200_OK)
