"""DRF serializers for Phase 0 health, readiness, and OpenAPI schema generation."""

from rest_framework import serializers


class HealthLiveSerializer(serializers.Serializer):
    status = serializers.CharField()
    service = serializers.CharField()
    phase = serializers.CharField()
    timestamp = serializers.DateTimeField()


class IntegrationStatusSerializer(serializers.Serializer):
    name = serializers.CharField()
    category = serializers.CharField()
    configured_mode = serializers.CharField()
    effective_mode = serializers.CharField()
    credentials_present = serializers.BooleanField()
    missing_env_vars = serializers.ListField(child=serializers.CharField())
    notes = serializers.CharField()


class DatabaseStatusSerializer(serializers.Serializer):
    engine = serializers.CharField()
    is_mysql = serializers.BooleanField()
    fallback_active = serializers.BooleanField()
    reachable = serializers.BooleanField()
    error = serializers.CharField(allow_null=True)


class RedisStatusSerializer(serializers.Serializer):
    reachable = serializers.BooleanField()
    error = serializers.CharField(allow_null=True)


class CeleryStatusSerializer(serializers.Serializer):
    always_eager = serializers.BooleanField()
    registered_ping_task = serializers.BooleanField()


class AIGatewayStatusSerializer(serializers.Serializer):
    effective_mode = serializers.CharField()
    shared_gateway_enforced = serializers.BooleanField()
    protected_attributes_filtered = serializers.ListField(child=serializers.CharField())


class HealthReadySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ready", "degraded", "unavailable"])
    phase = serializers.CharField()
    timestamp = serializers.DateTimeField()
    database = DatabaseStatusSerializer()
    redis = RedisStatusSerializer()
    celery = CeleryStatusSerializer()
    ai_gateway = AIGatewayStatusSerializer()
    integrations = IntegrationStatusSerializer(many=True)
