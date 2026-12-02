"""REST API views for M5 Scheduling, Availability, Recording, Transcript & Scorecard."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import PortalType, User
from apps.interviews.models import Interview, InterviewerAvailability
from apps.interviews.serializers import (
    CandidateConsentSerializer,
    CandidateSlotBookSerializer,
    CandidateTurnSubmitSerializer,
    InterviewCandidateSerializer,
    InterviewerAvailabilityCreateSerializer,
    InterviewerAvailabilitySerializer,
    InterviewNoShowSerializer,
    InterviewScheduleSerializer,
    InterviewScorecardSerializer,
    InterviewStaffSerializer,
    InterviewStaffUpdateSerializer,
)
from apps.interviews.services import (
    book_candidate_slot,
    complete_ai_interview,
    create_interviewer_availability,
    record_interview_consent,
    record_interview_no_show,
    reschedule_candidate_interview,
    save_human_interview_notes,
    schedule_round1_interview,
    start_ai_interview_room,
    submit_interview_turn,
    upload_interview_recording,
)
from apps.interviews.storage import (
    issue_recording_download_token,
    read_interview_recording_bytes,
    verify_recording_download_token,
)
from apps.jobs.models import Application, Job
from apps.rbac.permissions import HasDynamicRBACPermission, IsCandidatePortalUser
from apps.rbac.services import user_has_permission
from apps.tenants.services import record_audit_event


def _scoped_interviews_queryset(request):
    qs = (
        Interview.objects.filter(company_id=request.user.company_id)
        .select_related(
            "job",
            "candidate",
            "application",
            "interviewer",
            "scheduled_by",
            "slot",
            "scorecard__human_reviewer",
            "transcript",
        )
        .prefetch_related("recordings")
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "assigned":
        qs = qs.filter(interviewer=request.user)
    elif scope == "own":
        qs = qs.filter(
            Q(scheduled_by=request.user) | Q(application__job__created_by=request.user)
        )
    elif scope == "team" and request.user.department:
        qs = qs.filter(
            Q(job__created_by__department=request.user.department)
            | Q(scheduled_by__department=request.user.department)
        )
    return qs


def _scoped_availability_queryset(request):
    qs = (
        InterviewerAvailability.objects.filter(company_id=request.user.company_id)
        .select_related("interviewer", "job")
        .order_by("start_at")
    )
    scope = getattr(request, "rbac_scope", "all")
    if scope == "assigned":
        qs = qs.filter(interviewer=request.user)
    return qs


def _candidate_interviews_queryset(request):
    return (
        Interview.objects.filter(
            company_id=request.user.company_id,
            candidate__portal_user=request.user,
        )
        .select_related(
            "job",
            "candidate",
            "application",
            "interviewer",
            "slot",
            "scorecard__human_reviewer",
            "transcript",
        )
        .prefetch_related("recordings")
        .order_by("-created_at")
    )


class InterviewerAvailabilityListCreateView(APIView):
    """List company/own availability slots or publish a new interviewer availability slot."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "POST": "interviews.update",
    }

    @extend_schema(
        tags=["Interviews"],
        summary="List interviewer availability slots",
        responses={200: InterviewerAvailabilitySerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_availability_queryset(request)
        if request.query_params.get("available_only") == "true":
            qs = qs.filter(is_booked=False)
        job_id = request.query_params.get("job_id")
        if job_id:
            qs = qs.filter(Q(job_id=job_id) | Q(job_id__isnull=True))
        return Response(InterviewerAvailabilitySerializer(qs, many=True).data)

    @extend_schema(
        tags=["Interviews"],
        summary="Publish interviewer availability slot",
        request=InterviewerAvailabilityCreateSerializer,
        responses={201: InterviewerAvailabilitySerializer},
    )
    def post(self, request):
        serializer = InterviewerAvailabilityCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        can_schedule_others = bool(user_has_permission(request.user, "interviews.create"))
        requested_int_id = data.get("interviewer_id")
        if requested_int_id and str(requested_int_id) != str(request.user.id):
            if not can_schedule_others:
                return Response(
                    {"detail": "Interviewers can only publish their own availability slots."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            interviewer = get_object_or_404(
                User,
                id=requested_int_id,
                company_id=request.user.company_id,
                portal_type=PortalType.STAFF,
            )
        else:
            interviewer = request.user

        job = None
        if data.get("job_id"):
            job = get_object_or_404(Job, id=data["job_id"], company_id=request.user.company_id)

        try:
            slot = create_interviewer_availability(
                company=request.user.company,
                interviewer=interviewer,
                start_at=data["start_at"],
                end_at=data["end_at"],
                job=job,
                timezone_name=data.get("timezone", "Asia/Kolkata"),
                calendar_provider=data["calendar_provider"],
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            InterviewerAvailabilitySerializer(slot).data,
            status=status.HTTP_201_CREATED,
        )


class InterviewListCreateView(APIView):
    """List scoped Round 1 interviews or schedule/invite a candidate."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "POST": "interviews.create",
    }

    @extend_schema(
        tags=["Interviews"],
        summary="List tenant-scoped interviews (respecting all/own/assigned RBAC scope)",
        responses={200: InterviewStaffSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_interviews_queryset(request)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        allow_media = bool(user_has_permission(request.user, "recordings.read"))
        serializer = InterviewStaffSerializer(
            qs,
            many=True,
            context={"allow_recordings": allow_media},
        )
        return Response(serializer.data)

    @extend_schema(
        tags=["Interviews"],
        summary="Schedule Round 1 AI interview or issue slot-picker invite",
        request=InterviewScheduleSerializer,
        responses={201: InterviewStaffSerializer},
    )
    def post(self, request):
        serializer = InterviewScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        app_qs = Application.objects.filter(company_id=request.user.company_id).select_related(
            "job", "candidate"
        )
        scope = getattr(request, "rbac_scope", "own")
        if scope == "own":
            app_qs = app_qs.filter(job__created_by=request.user)
        elif scope == "team" and request.user.department:
            app_qs = app_qs.filter(job__created_by__department=request.user.department)

        application = get_object_or_404(app_qs, id=data["application_id"])

        interviewer = None
        if data.get("interviewer_id"):
            interviewer = get_object_or_404(
                User,
                id=data["interviewer_id"],
                company_id=request.user.company_id,
                portal_type=PortalType.STAFF,
            )

        try:
            interview = schedule_round1_interview(
                company=request.user.company,
                actor_user=request.user,
                application=application,
                title=data.get("title", ""),
                mode=data["mode"],
                question_count=data["question_count"],
                duration_minutes=data["duration_minutes"],
                calendar_provider=data["calendar_provider"],
                interviewer=interviewer,
                slot_id=str(data["slot_id"]) if data.get("slot_id") else None,
                scheduled_start_at=data.get("scheduled_start_at"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        refreshed = _scoped_interviews_queryset(request).get(id=interview.id)
        allow_media = bool(user_has_permission(request.user, "recordings.read"))
        return Response(
            InterviewStaffSerializer(refreshed, context={"allow_recordings": allow_media}).data,
            status=status.HTTP_201_CREATED,
        )


class InterviewDetailView(APIView):
    """Retrieve interview details/scorecard or save assigned Interviewer/HR feedback notes."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "PATCH": "interviews.update",
    }

    @extend_schema(
        tags=["Interviews"],
        summary="Get interview details, scorecard, transcript, and recording metadata",
        responses={200: InterviewStaffSerializer},
    )
    def get(self, request, interview_id):
        interview = get_object_or_404(_scoped_interviews_queryset(request), id=interview_id)
        allow_media = bool(user_has_permission(request.user, "recordings.read"))
        return Response(
            InterviewStaffSerializer(interview, context={"allow_recordings": allow_media}).data
        )

    @extend_schema(
        tags=["Interviews"],
        summary="Update assigned interviewer or save human review feedback on scorecard",
        request=InterviewStaffUpdateSerializer,
        responses={200: InterviewStaffSerializer},
    )
    def patch(self, request, interview_id):
        interview = get_object_or_404(_scoped_interviews_queryset(request), id=interview_id)
        serializer = InterviewStaffUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if "interviewer_id" in data:
            if not user_has_permission(request.user, "interviews.create"):
                return Response(
                    {"detail": "Only Recruiter/HR/Admin can reassign interviewers."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if data["interviewer_id"]:
                assigned = get_object_or_404(
                    User,
                    id=data["interviewer_id"],
                    company_id=request.user.company_id,
                    portal_type=PortalType.STAFF,
                )
                interview.interviewer = assigned
            else:
                interview.interviewer = None
            interview.save(update_fields=["interviewer", "updated_at"])

        if "human_notes" in data:
            try:
                save_human_interview_notes(
                    interview=interview,
                    reviewer=request.user,
                    notes=data["human_notes"],
                    request=request,
                )
            except DjangoValidationError as exc:
                return Response(
                    {"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST
                )

        refreshed = _scoped_interviews_queryset(request).get(id=interview.id)
        allow_media = bool(user_has_permission(request.user, "recordings.read"))
        return Response(
            InterviewStaffSerializer(refreshed, context={"allow_recordings": allow_media}).data
        )


class InterviewNoShowView(APIView):
    """Apply Brief Section 6.3 No-show policy (1st miss -> retry, 2nd miss -> No-show)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "interviews.update"

    @extend_schema(
        tags=["Interviews"],
        summary="Mark missed interview slot as No-show (retry-once escalation)",
        request=InterviewNoShowSerializer,
        responses={200: InterviewStaffSerializer},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_scoped_interviews_queryset(request), id=interview_id)
        serializer = InterviewNoShowSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = record_interview_no_show(
                interview=interview,
                actor_user=request.user,
                reason=serializer.validated_data.get("reason", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        allow_media = bool(user_has_permission(request.user, "recordings.read"))
        refreshed = _scoped_interviews_queryset(request).get(id=updated.id)
        return Response(
            InterviewStaffSerializer(refreshed, context={"allow_recordings": allow_media}).data
        )


class InterviewRecordingDownloadView(APIView):
    """Serve private interview recordings via signed URLs & audit log (recordings.read RBAC)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "recordings.read"

    @extend_schema(
        tags=["Interviews"],
        summary="Issue signed link or stream private interview recording (audited)",
        responses={200: {"type": "object"}},
    )
    def get(self, request, interview_id):
        interview = get_object_or_404(_scoped_interviews_queryset(request), id=interview_id)
        recordings = list(interview.recordings.all())
        if not recordings:
            return Response(
                {"detail": "No consented recording found for this interview."},
                status=status.HTTP_404_NOT_FOUND,
            )

        rec_id = request.query_params.get("recording_id")
        target_rec = (
            next((r for r in recordings if str(r.id) == str(rec_id)), None)
            if rec_id
            else recordings[0]
        )
        if target_rec is None:
            return Response({"detail": "Recording not found."}, status=status.HTTP_404_NOT_FOUND)
        if not target_rec.file_path:
            return Response(
                {"detail": "Recording media has been purged per retention policy."},
                status=status.HTTP_404_NOT_FOUND,
            )

        token = request.query_params.get("token")
        if request.query_params.get("download") == "1" and token:
            if not verify_recording_download_token(
                token,
                company_id=str(request.user.company_id),
                recording_id=str(target_rec.id),
                user_id=str(request.user.id),
            ):
                return Response(
                    {"detail": "Invalid or expired recording download token."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            try:
                raw = read_interview_recording_bytes(
                    company_id=str(request.user.company_id),
                    relative_path=target_rec.file_path,
                )
            except (PermissionError, FileNotFoundError) as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)

            record_audit_event(
                company=request.user.company,
                actor_user=request.user,
                action="interview.recording_viewed",
                module="interviews",
                target_type="InterviewRecording",
                target_id=str(target_rec.id),
                reason="Staff accessed private Round 1 recording stream",
                metadata={"interview_id": str(interview.id)},
                request=request,
            )
            ext = "webm" if "webm" in target_rec.content_type else "mp4"
            resp = HttpResponse(raw, content_type=target_rec.content_type)
            resp["Content-Disposition"] = f'attachment; filename="interview-{target_rec.id}.{ext}"'
            resp["Cache-Control"] = "no-store"
            return resp

        signed = issue_recording_download_token(
            company_id=str(request.user.company_id),
            recording_id=str(target_rec.id),
            user_id=str(request.user.id),
        )
        base_url = reverse("interview-recording-download", kwargs={"interview_id": interview.id})
        return Response(
            {
                "recording_id": str(target_rec.id),
                "content_type": target_rec.content_type,
                "size_bytes": target_rec.size_bytes,
                "expires_in_seconds": 300,
                "download_url": (
                    f"{base_url}?recording_id={target_rec.id}&download=1&token={signed}"
                ),
            }
        )


class CandidateInterviewListView(APIView):
    """Candidate Portal: list own Round 1 interviews and open slots for booking."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        operation_id="candidate_interviews_list",
        tags=["Candidate Interviews"],
        summary="List authenticated candidate's interviews and available slots",
        responses={200: {"type": "object"}},
    )
    def get(self, request):
        interviews = _candidate_interviews_queryset(request)
        open_slots = (
            InterviewerAvailability.objects.filter(
                company_id=request.user.company_id,
                is_booked=False,
            )
            .select_related("interviewer", "job")
            .order_by("start_at")
        )
        return Response(
            {
                "interviews": InterviewCandidateSerializer(interviews, many=True).data,
                "available_slots": InterviewerAvailabilitySerializer(open_slots, many=True).data,
            }
        )


class CandidateInterviewDetailView(APIView):
    """Candidate Portal: get own Round 1 interview room state, questions, and slots."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Get candidate Round 1 interview detail",
        responses={200: InterviewCandidateSerializer},
    )
    def get(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        return Response(InterviewCandidateSerializer(interview).data)


class CandidateInterviewBookSlotView(APIView):
    """Candidate Portal: book preferred availability slot for pending/retry Round 1 invite."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Book an available Round 1 interview slot",
        request=CandidateSlotBookSerializer,
        responses={200: InterviewCandidateSerializer},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        serializer = CandidateSlotBookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = book_candidate_slot(
                interview=interview,
                slot_id=str(serializer.validated_data["slot_id"]),
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(InterviewCandidateSerializer(updated).data)


class CandidateInterviewRescheduleView(APIView):
    """Candidate Portal: reschedule Round 1 slot (enforced max 1 candidate reschedule)."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Reschedule candidate Round 1 slot (max once per Brief Section 6.3)",
        request=CandidateSlotBookSerializer,
        responses={200: InterviewCandidateSerializer},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        serializer = CandidateSlotBookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = reschedule_candidate_interview(
                interview=interview,
                new_slot_id=str(serializer.validated_data["slot_id"]),
                actor_user=request.user,
                reason=serializer.validated_data.get("reason", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(InterviewCandidateSerializer(updated).data)


class CandidateInterviewConsentView(APIView):
    """Candidate Portal: explicit DPDP 'I agree' recording consent or withdrawal."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Record explicit 'I agree' consent or withdraw recording consent",
        request=CandidateConsentSerializer,
        responses={200: InterviewCandidateSerializer},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        serializer = CandidateConsentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = record_interview_consent(
            interview=interview,
            actor_user=request.user,
            accepted=serializer.validated_data["accepted"],
            request=request,
        )
        return Response(InterviewCandidateSerializer(updated).data)


class CandidateInterviewStartView(APIView):
    """Candidate Portal: start live AI Round 1 room after consent."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Enter live AI Round 1 interview room (requires explicit 'I agree' consent)",
        request=None,
        responses={200: {"type": "object"}},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        try:
            payload = start_ai_interview_room(
                interview=interview,
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "interview": InterviewCandidateSerializer(payload["interview"]).data,
                "current_question": payload["current_question"],
                "speech": payload["speech"],
            }
        )


class CandidateInterviewTurnView(APIView):
    """Candidate Portal: submit spoken/typed answer turn & trigger adaptive follow-up if weak."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Submit answer turn to AI Round 1 room (transcript & follow-up)",
        request=CandidateTurnSubmitSerializer,
        responses={200: {"type": "object"}},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        serializer = CandidateTurnSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = submit_interview_turn(
                interview=interview,
                actor_user=request.user,
                question_index=data["question_index"],
                answer_text=data["answer_text"],
                duration_seconds=data.get("duration_seconds", 0),
                used_voice=data.get("used_voice", False),
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class CandidateInterviewRecordingView(APIView):
    """Candidate Portal: upload consented WebM/MP4/WAV recording segment."""

    permission_classes = [IsCandidatePortalUser]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Upload consented WebM/MP4/WAV interview recording",
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {
                    "recording": {"type": "string", "format": "binary"},
                    "duration_seconds": {"type": "integer"},
                },
                "required": ["recording"],
            }
        },
        responses={201: {"type": "object"}},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        file_obj = request.FILES.get("recording")
        if file_obj is None:
            return Response(
                {"detail": "Missing 'recording' media file."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        duration = int(request.data.get("duration_seconds") or 0)
        try:
            rec = upload_interview_recording(
                interview=interview,
                actor_user=request.user,
                uploaded_file=file_obj,
                duration_seconds=duration,
                request=request,
            )
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "recording_id": str(rec.id),
                "content_type": rec.content_type,
                "size_bytes": rec.size_bytes,
                "storage_mode": rec.storage_mode,
            },
            status=status.HTTP_201_CREATED,
        )


class CandidateInterviewCompleteView(APIView):
    """Candidate Portal: complete AI Round 1 & compute 35/25/20/10/10 weighted scorecard."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Interviews"],
        summary="Complete Round 1 AI interview and compute weighted scorecard",
        request=None,
        responses={200: {"type": "object"}},
    )
    def post(self, request, interview_id):
        interview = get_object_or_404(_candidate_interviews_queryset(request), id=interview_id)
        try:
            scorecard = complete_ai_interview(
                interview=interview,
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        refreshed = _candidate_interviews_queryset(request).get(id=interview.id)
        return Response(
            {
                "interview": InterviewCandidateSerializer(refreshed).data,
                "scorecard": InterviewScorecardSerializer(scorecard).data,
            }
        )
