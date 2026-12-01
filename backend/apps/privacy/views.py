"""REST API views for DPDP Retention Governance, Candidate Export & Data Deletion."""

from __future__ import annotations

import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.privacy.models import CandidateDeletionRequest, RetentionRunLog
from apps.privacy.serializers import (
    CandidateDeletionRequestSerializer,
    CandidateDeletionSubmitSerializer,
    RetentionRunLogSerializer,
)
from apps.privacy.services import (
    anonymize_and_delete_candidate_data,
    build_candidate_dpdp_export,
    purge_expired_company_media,
)
from apps.rbac.permissions import HasDynamicRBACPermission, IsCandidatePortalUser
from apps.tenants.models import Company


class PrivacyGovernanceStatusView(APIView):
    """Staff Privacy & Retention Status console (settings.read)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "users_roles_settings.read"

    @extend_schema(
        tags=["Privacy & DPDP"],
        summary="Get company recording retention window, purge runs, and anonymized deletion log",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        company = get_object_or_404(
            Company.objects.select_related("settings"), id=request.user.company_id
        )
        runs = RetentionRunLog.objects.filter(company=company).select_related("triggered_by")[:20]
        deletions = CandidateDeletionRequest.objects.filter(company=company)[:20]
        return Response(
            {
                "recording_retention_days": company.settings.recording_retention_days,
                "retention_runs": RetentionRunLogSerializer(runs, many=True).data,
                "deletion_requests": CandidateDeletionRequestSerializer(deletions, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class TriggerRetentionPurgeView(APIView):
    """Execute company-scoped retention cleanup purging aged recordings while keeping scores."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "users_roles_settings.update"

    @extend_schema(
        tags=["Privacy & DPDP"],
        summary="Run recording & proctoring evidence retention purge for caller company",
        request=None,
        responses={200: RetentionRunLogSerializer},
    )
    def post(self, request):
        company = get_object_or_404(
            Company.objects.select_related("settings"), id=request.user.company_id
        )
        run = purge_expired_company_media(
            company=company, triggered_by=request.user, request=request
        )
        return Response(RetentionRunLogSerializer(run).data, status=status.HTTP_200_OK)


class CandidateDPDPExportView(APIView):
    """Candidate Portal: download own complete personal DPDP export as JSON."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Download own personal data export under DPDP Act 2023",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        payload = build_candidate_dpdp_export(
            company=company, user=request.user, request=request
        )
        body = json.dumps(payload, indent=2)
        resp = HttpResponse(body, content_type="application/json")
        resp["Content-Disposition"] = 'attachment; filename="dpdp-personal-data.json"'
        return resp


class CandidateDPDPDeleteView(APIView):
    """Candidate Portal: self-service DPDP account & PII erasure request."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Request DPDP personal data deletion and anonymization",
        request=CandidateDeletionSubmitSerializer,
        responses={200: CandidateDeletionRequestSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = CandidateDeletionSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data["confirm"]:
            return Response(
                {"detail": "Explicit deletion confirmation is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            req_record = anonymize_and_delete_candidate_data(
                company=company,
                user=request.user,
                reason=serializer.validated_data["reason"],
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            CandidateDeletionRequestSerializer(req_record).data,
            status=status.HTTP_200_OK,
        )
