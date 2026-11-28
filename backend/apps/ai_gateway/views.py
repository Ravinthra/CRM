"""API views for AI Gateway evaluation telemetry and company usage ledger."""

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ai_gateway.models import AIEvaluation
from apps.ai_gateway.serializers import AIEvaluationSerializer
from apps.rbac.permissions import HasDynamicRBACPermission


class AIEvaluationListView(APIView):
    """List tenant-scoped AI evaluations, model versions, tokens, and INR cost ledger."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "screening.read"

    @extend_schema(
        tags=["AI Gateway"],
        summary="List company AI evaluations & usage/cost ledger",
        parameters=[
            OpenApiParameter(name="module", type=str, required=False),
            OpenApiParameter(name="target_id", type=str, required=False),
        ],
        responses={200: AIEvaluationSerializer(many=True)},
    )
    def get(self, request):
        qs = AIEvaluation.objects.filter(company_id=request.user.company_id)
        mod = request.query_params.get("module")
        target_id = request.query_params.get("target_id")
        if mod:
            qs = qs.filter(module=mod)
        if target_id:
            qs = qs.filter(target_id=target_id)
        return Response(AIEvaluationSerializer(qs[:100], many=True).data, status=status.HTTP_200_OK)
