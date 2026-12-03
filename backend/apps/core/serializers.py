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
    vendor = serializers.CharField(default="sqlite")
    is_postgres = serializers.BooleanField(default=False)
    is_mysql = serializers.BooleanField(default=False)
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


class ReadinessCheckItemSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    passed = serializers.BooleanField()
    details = serializers.CharField()


class DeploymentReadinessSerializer(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    company_id = serializers.CharField(allow_null=True)
    portal_scope = serializers.CharField()
    settings_module = serializers.CharField()
    debug_mode = serializers.BooleanField()
    database_vendor = serializers.CharField()
    pending_migrations_count = serializers.IntegerField()
    reporting_views_present = serializers.ListField(child=serializers.CharField())
    mysql_reporting_views_present = serializers.ListField(child=serializers.CharField())
    celery_beat_tasks = serializers.ListField(child=serializers.CharField())
    marketplace_status = IntegrationStatusSerializer()
    integrations_summary = serializers.DictField()
    integrations = IntegrationStatusSerializer(many=True)
    security_controls = serializers.DictField()
    artifacts = serializers.DictField()
    checks = ReadinessCheckItemSerializer(many=True)
