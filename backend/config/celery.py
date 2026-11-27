"""Celery application configuration for Recruitment & Staffing CRM."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

app = Celery("recruitment_crm")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
