"""URL routes for AI Gateway ledger."""

from django.urls import path

from apps.ai_gateway.views import AIEvaluationListView

urlpatterns = [
    path("ai-evaluations/", AIEvaluationListView.as_view(), name="ai-evaluations-list"),
]
