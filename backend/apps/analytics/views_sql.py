"""Anonymized SQL reporting views (`crm_report`-safe: zero candidate PII or salaries)."""

from __future__ import annotations

import logging

from django.db.utils import OperationalError, ProgrammingError

logger = logging.getLogger(__name__)

REPORTING_VIEWS_SQL: list[str] = [
    """
    CREATE OR REPLACE VIEW v_report_job_funnel AS
    SELECT
        j.company_id,
        j.id AS job_id,
        j.title AS job_title,
        j.department,
        j.status AS job_status,
        j.is_agency_job,
        COUNT(a.id) AS total_applications,
        SUM(CASE WHEN a.status IN (
            'shortlisted','aptitude_invited','aptitude_passed',
            'round_1_scheduled','round_1_passed','round_2_passed',
            'client_approved','hr_interview','selected',
            'offer_sent','offer_accepted','joined'
        ) THEN 1 ELSE 0 END) AS shortlisted_or_beyond,
        SUM(CASE WHEN a.status = 'joined' THEN 1 ELSE 0 END) AS joined_count,
        SUM(CASE WHEN a.status IN ('rejected','not_qualified','offer_declined','no_show')
            THEN 1 ELSE 0 END) AS dropped_count
    FROM jobs j
    LEFT JOIN applications a ON a.job_id = j.id
    GROUP BY j.company_id, j.id, j.title, j.department, j.status, j.is_agency_job;
    """,
    """
    CREATE OR REPLACE VIEW v_report_source_quality AS
    SELECT
        s.company_id,
        s.code AS source_code,
        s.name AS source_name,
        s.cost_amount_inr,
        COUNT(a.id) AS applications_count,
        SUM(CASE WHEN a.status = 'joined' THEN 1 ELSE 0 END) AS joined_count
    FROM sources s
    LEFT JOIN applications a ON a.source_id = s.id AND a.company_id = s.company_id
    GROUP BY s.company_id, s.code, s.name, s.cost_amount_inr;
    """,
    """
    CREATE OR REPLACE VIEW v_report_recruiter_performance AS
    SELECT
        u.company_id,
        u.id AS recruiter_id,
        u.full_name AS recruiter_name,
        COUNT(DISTINCT CASE WHEN j.status = 'open' THEN j.id ELSE NULL END) AS open_jobs,
        COUNT(a.id) AS applications_handled,
        SUM(CASE WHEN a.status = 'joined' THEN 1 ELSE 0 END) AS joined_count
    FROM users u
    LEFT JOIN jobs j ON j.created_by_id = u.id AND j.company_id = u.company_id
    LEFT JOIN applications a ON a.job_id = j.id
    WHERE u.portal_type = 'staff' AND u.company_id IS NOT NULL
    GROUP BY u.company_id, u.id, u.full_name;
    """,
]

DROP_REPORTING_VIEWS_SQL: list[str] = [
    "DROP VIEW IF EXISTS v_report_recruiter_performance;",
    "DROP VIEW IF EXISTS v_report_source_quality;",
    "DROP VIEW IF EXISTS v_report_job_funnel;",
]


def _is_insufficient_privilege_error(exc: Exception) -> bool:
    """Return True for PostgreSQL 42501 or MySQL 1142 permission errors on CREATE/DROP VIEW."""
    pgcode = getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)
    cause = getattr(exc, "__cause__", None)
    if not pgcode and cause is not None:
        pgcode = getattr(cause, "pgcode", None) or getattr(cause, "sqlstate", None)
    err_code = exc.args[0] if getattr(exc, "args", None) else None
    return pgcode == "42501" or err_code == 1142


def create_reporting_views(apps, schema_editor) -> None:
    """Create anonymized v_report_* views on PostgreSQL or legacy MySQL."""
    if schema_editor.connection.vendor not in {"postgresql", "mysql"}:
        return
    with schema_editor.connection.cursor() as cursor:
        for stmt in REPORTING_VIEWS_SQL:
            try:
                cursor.execute(stmt)
            except (OperationalError, ProgrammingError) as exc:
                if _is_insufficient_privilege_error(exc):
                    logger.warning(
                        "Skipping CREATE VIEW on least-privilege DB role (run via crm_migrate): %s",  # noqa: E501
                        exc,
                    )
                    return
                raise


def drop_reporting_views(apps, schema_editor) -> None:
    """Drop anonymized v_report_* views on PostgreSQL or legacy MySQL."""
    if schema_editor.connection.vendor not in {"postgresql", "mysql"}:
        return
    with schema_editor.connection.cursor() as cursor:
        for stmt in DROP_REPORTING_VIEWS_SQL:
            try:
                cursor.execute(stmt)
            except (OperationalError, ProgrammingError) as exc:
                if _is_insufficient_privilege_error(exc):
                    return
                raise


# Preserve historical RunPython symbol names referenced by analytics/migrations/0001_initial.py.
create_mysql_reporting_views = create_reporting_views
drop_mysql_reporting_views = drop_reporting_views
