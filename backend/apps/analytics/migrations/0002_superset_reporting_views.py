# Generated cleanly for Phase 5 Superset anonymized PostgreSQL reporting views.

from django.db import migrations

from apps.analytics.views_sql import create_superset_reporting_views, drop_superset_reporting_views


class Migration(migrations.Migration):

    dependencies = [
        ("ai_gateway", "0001_initial"),
        ("analytics", "0001_initial"),
        ("aptitude", "0001_initial"),
        ("assessments", "0001_initial"),
        ("candidates", "0004_encrypt_candidate_email"),
        ("hiring", "0001_initial"),
        ("interviews", "0001_initial"),
        ("offers", "0002_offerletter_accepted_device_and_more"),
    ]

    operations = [
        migrations.RunPython(
            create_superset_reporting_views,
            drop_superset_reporting_views,
        ),
    ]
