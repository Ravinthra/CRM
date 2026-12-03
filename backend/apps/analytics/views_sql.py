"""Anonymized SQL reporting views (`crm_report`-safe: zero candidate PII or salaries)."""

from __future__ import annotations

import logging

from django.db.utils import OperationalError, ProgrammingError

logger = logging.getLogger(__name__)

ALL_REPORTING_VIEW_NAMES: tuple[str, ...] = (
    "v_report_job_funnel",
    "v_report_source_quality",
    "v_report_recruiter_performance",
    "v_report_pipeline_daily",
    "v_report_round_scores",
    "v_report_offers_joinings_kpi",
    "v_report_cost_per_hire",
    "v_report_ai_spend_daily",
    "v_report_client_agency_summary",
    "v_report_interviews_schedule",
)

# Created in analytics.0001_initial (depends only on jobs + tenants + accounts tables).
BASE_REPORTING_VIEWS_SQL: list[str] = [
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

# Created in analytics.0002_superset_reporting_views after all domain tables exist.
SUPERSET_REPORTING_VIEWS_SQL: list[str] = [
    """
    CREATE OR REPLACE VIEW v_report_pipeline_daily AS
    SELECT
        j.company_id,
        DATE(a.created_at) AS activity_date,
        j.id AS job_id,
        j.title AS job_title,
        j.department,
        j.status AS job_status,
        j.is_agency_job,
        j.created_by_id AS recruiter_id,
        u.full_name AS recruiter_name,
        COALESCE(s.code, 'direct') AS source_code,
        COALESCE(s.name, 'Direct') AS source_name,
        a.status AS stage,
        COUNT(a.id) AS application_count,
        SUM(CASE WHEN a.status IN (
            'shortlisted','aptitude_invited','aptitude_passed',
            'round_1_scheduled','round_1_passed','round_2_passed',
            'client_approved','hr_interview','selected',
            'offer_sent','offer_accepted','joined'
        ) THEN 1 ELSE 0 END) AS shortlisted_count,
        SUM(CASE WHEN a.status = 'joined' THEN 1 ELSE 0 END) AS joined_count,
        SUM(CASE WHEN a.status IN ('rejected','not_qualified','offer_declined','no_show')
            THEN 1 ELSE 0 END) AS dropped_count
    FROM applications a
    INNER JOIN jobs j ON j.id = a.job_id AND j.company_id = a.company_id
    INNER JOIN users u ON u.id = j.created_by_id
    LEFT JOIN sources s ON s.id = a.source_id AND s.company_id = a.company_id
    GROUP BY
        j.company_id,
        DATE(a.created_at),
        j.id,
        j.title,
        j.department,
        j.status,
        j.is_agency_job,
        j.created_by_id,
        u.full_name,
        COALESCE(s.code, 'direct'),
        COALESCE(s.name, 'Direct'),
        a.status;
    """,
    """
    CREATE OR REPLACE VIEW v_report_round_scores AS
    SELECT
        j.company_id,
        j.id AS job_id,
        j.title AS job_title,
        j.department,
        j.created_by_id AS recruiter_id,
        u.full_name AS recruiter_name,
        DATE(a.created_at) AS activity_date,
        COUNT(a.id) AS applications_count,
        COALESCE(SUM(sr.screened_cnt), 0) AS screened_count,
        ROUND((SUM(sr.score_sum) / NULLIF(SUM(sr.screened_cnt), 0))::numeric, 2)
            AS avg_screening_score,
        COALESCE(SUM(ta.completed_cnt), 0) AS aptitude_completed_count,
        COALESCE(SUM(ta.passed_cnt), 0) AS aptitude_passed_count,
        COALESCE(SUM(ta.pending_integrity_cnt), 0) AS pending_integrity_reviews,
        ROUND((SUM(ta.score_sum) / NULLIF(SUM(ta.completed_cnt), 0))::numeric, 2)
            AS avg_aptitude_score,
        COALESCE(SUM(sc.r1_cnt), 0) AS round1_count,
        ROUND((SUM(sc.score_sum) / NULLIF(SUM(sc.r1_cnt), 0))::numeric, 2)
            AS avg_round1_score,
        COALESCE(SUM(aa.r2_cnt), 0) AS round2_count,
        ROUND((SUM(aa.score_sum) / NULLIF(SUM(aa.r2_cnt), 0))::numeric, 2)
            AS avg_round2_score,
        COALESCE(SUM(hcr.hc_cnt), 0) AS hire_confidence_count,
        ROUND((SUM(hcr.score_sum) / NULLIF(SUM(hcr.hc_cnt), 0))::numeric, 2)
            AS avg_hire_confidence_score
    FROM applications a
    INNER JOIN jobs j ON j.id = a.job_id AND j.company_id = a.company_id
    INNER JOIN users u ON u.id = j.created_by_id
    LEFT JOIN (
        SELECT
            company_id,
            application_id,
            COUNT(*) AS screened_cnt,
            SUM(match_score) AS score_sum
        FROM screening_results
        GROUP BY company_id, application_id
    ) sr ON sr.application_id = a.id AND sr.company_id = a.company_id
    LEFT JOIN (
        SELECT
            company_id,
            application_id,
            COUNT(CASE WHEN status IN ('submitted','frozen','terminated') THEN 1 END)
                AS completed_cnt,
            COUNT(CASE WHEN status IN ('submitted','frozen','terminated') AND passed = TRUE
                THEN 1 END) AS passed_cnt,
            COUNT(CASE WHEN is_flagged = TRUE AND integrity_review_status = 'pending_review'
                THEN 1 END) AS pending_integrity_cnt,
            SUM(CASE WHEN status IN ('submitted','frozen','terminated')
                THEN score_percentage ELSE 0 END) AS score_sum
        FROM test_attempts
        GROUP BY company_id, application_id
    ) ta ON ta.application_id = a.id AND ta.company_id = a.company_id
    LEFT JOIN (
        SELECT
            iv.company_id,
            iv.application_id,
            COUNT(sc2.id) AS r1_cnt,
            SUM(sc2.weighted_total_score) AS score_sum
        FROM interviews iv
        INNER JOIN interview_scorecards sc2
            ON sc2.interview_id = iv.id AND sc2.company_id = iv.company_id
        GROUP BY iv.company_id, iv.application_id
    ) sc ON sc.application_id = a.id AND sc.company_id = a.company_id
    LEFT JOIN (
        SELECT
            company_id,
            application_id,
            COUNT(CASE WHEN status IN ('submitted','passed','failed') THEN 1 END) AS r2_cnt,
            SUM(CASE WHEN status IN ('submitted','passed','failed')
                THEN total_score ELSE 0 END) AS score_sum
        FROM assessment_attempts
        GROUP BY company_id, application_id
    ) aa ON aa.application_id = a.id AND aa.company_id = a.company_id
    LEFT JOIN (
        SELECT
            company_id,
            application_id,
            COUNT(*) AS hc_cnt,
            SUM(confidence_score) AS score_sum
        FROM hire_confidence_reports
        GROUP BY company_id, application_id
    ) hcr ON hcr.application_id = a.id AND hcr.company_id = a.company_id
    GROUP BY
        j.company_id,
        j.id,
        j.title,
        j.department,
        j.created_by_id,
        u.full_name,
        DATE(a.created_at);
    """,
    """
    CREATE OR REPLACE VIEW v_report_offers_joinings_kpi AS
    SELECT
        j.company_id,
        DATE(a.created_at) AS activity_date,
        j.id AS job_id,
        j.title AS job_title,
        j.department,
        j.created_by_id AS recruiter_id,
        u.full_name AS recruiter_name,
        j.is_agency_job,
        COALESCE(SUM(o.offers_sent_total), 0) AS offers_sent_total,
        COALESCE(SUM(o.offers_sent), 0) AS offers_sent,
        COALESCE(SUM(o.offers_accepted), 0) AS offers_accepted,
        COALESCE(SUM(o.offers_declined), 0) AS offers_declined,
        COALESCE(SUM(o.offers_expired), 0) AS offers_expired,
        COALESCE(SUM(o.offers_pending_approval), 0) AS offers_pending_approval,
        COALESCE(SUM(onb.joined_cnt), 0) AS joined_count,
        COALESCE(SUM(onb.not_joined_cnt), 0) AS not_joined_count,
        COALESCE(SUM(onb.pending_cnt), 0) AS pending_joining_count,
        ROUND(
            (
                SUM(
                    CASE WHEN onb.joined_cnt > 0 THEN
                        GREATEST(
                            0.0,
                            EXTRACT(
                                EPOCH FROM (COALESCE(onb.latest_joined_at, NOW()) - a.created_at)
                            )
                            / 86400.0
                        ) * onb.joined_cnt
                    ELSE 0.0 END
                ) / NULLIF(SUM(onb.joined_cnt), 0)
            )::numeric,
            1
        ) AS avg_time_to_hire_days
    FROM applications a
    INNER JOIN jobs j ON j.id = a.job_id AND j.company_id = a.company_id
    INNER JOIN users u ON u.id = j.created_by_id
    LEFT JOIN (
        SELECT
            company_id,
            application_id,
            COUNT(CASE WHEN status IN ('sent','accepted','declined','expired') THEN 1 END)
                AS offers_sent_total,
            COUNT(CASE WHEN status = 'sent' THEN 1 END) AS offers_sent,
            COUNT(CASE WHEN status = 'accepted' THEN 1 END) AS offers_accepted,
            COUNT(CASE WHEN status = 'declined' THEN 1 END) AS offers_declined,
            COUNT(CASE WHEN status = 'expired' THEN 1 END) AS offers_expired,
            COUNT(CASE WHEN status = 'pending_approval' THEN 1 END) AS offers_pending_approval
        FROM offers
        GROUP BY company_id, application_id
    ) o ON o.application_id = a.id AND o.company_id = a.company_id
    LEFT JOIN (
        SELECT
            company_id,
            application_id,
            COUNT(CASE WHEN joining_status = 'joined' THEN 1 END) AS joined_cnt,
            COUNT(CASE WHEN joining_status = 'not_joined' THEN 1 END) AS not_joined_cnt,
            COUNT(CASE WHEN joining_status IN ('pending','reminder_sent') THEN 1 END)
                AS pending_cnt,
            MAX(joined_at) AS latest_joined_at
        FROM onboarding_records
        GROUP BY company_id, application_id
    ) onb ON onb.application_id = a.id AND onb.company_id = a.company_id
    GROUP BY
        j.company_id,
        DATE(a.created_at),
        j.id,
        j.title,
        j.department,
        j.created_by_id,
        u.full_name,
        j.is_agency_job;
    """,
    """
    CREATE OR REPLACE VIEW v_report_cost_per_hire AS
    SELECT
        rc.company_id,
        rc.incurred_on AS cost_date,
        rc.job_id,
        COALESCE(j.title, 'Company-Wide') AS job_title,
        j.created_by_id AS recruiter_id,
        COALESCE(rc.source_code, '') AS source_code,
        rc.category,
        COUNT(rc.id) AS entries_count,
        COALESCE(SUM(rc.amount_inr), 0) AS ledger_cost_inr
    FROM recruitment_costs rc
    LEFT JOIN jobs j ON j.id = rc.job_id AND j.company_id = rc.company_id
    GROUP BY
        rc.company_id,
        rc.incurred_on,
        rc.job_id,
        COALESCE(j.title, 'Company-Wide'),
        j.created_by_id,
        COALESCE(rc.source_code, ''),
        rc.category;
    """,
    """
    CREATE OR REPLACE VIEW v_report_ai_spend_daily AS
    SELECT
        ae.company_id,
        DATE(ae.created_at) AS activity_date,
        ae.module,
        ae.adapter_mode,
        COUNT(ae.id) AS evaluation_count,
        COALESCE(SUM(ae.prompt_tokens), 0) AS total_prompt_tokens,
        COALESCE(SUM(ae.completion_tokens), 0) AS total_completion_tokens,
        ROUND(COALESCE(SUM(ae.estimated_cost_inr), 0)::numeric, 4) AS total_ai_cost_inr
    FROM ai_evaluations ae
    GROUP BY ae.company_id, DATE(ae.created_at), ae.module, ae.adapter_mode;
    """,
    """
    CREATE OR REPLACE VIEW v_report_client_agency_summary AS
    SELECT
        sc.company_id,
        c.id AS client_id,
        c.name AS client_name,
        j.id AS job_id,
        j.title AS job_title,
        j.created_by_id AS recruiter_id,
        u.full_name AS recruiter_name,
        DATE(sc.created_at) AS activity_date,
        COUNT(sc.id) AS shared_count,
        SUM(CASE WHEN sc.status = 'approved' THEN 1 ELSE 0 END) AS approved_count,
        SUM(CASE WHEN sc.status = 'rejected' THEN 1 ELSE 0 END) AS rejected_count,
        SUM(CASE WHEN sc.status IN ('shared', 'shortlisted') THEN 1 ELSE 0 END)
            AS pending_count
    FROM shared_candidates sc
    INNER JOIN clients c ON c.id = sc.client_id AND c.company_id = sc.company_id
    INNER JOIN jobs j ON j.id = sc.job_id AND j.company_id = sc.company_id
    INNER JOIN users u ON u.id = j.created_by_id
    GROUP BY
        sc.company_id,
        c.id,
        c.name,
        j.id,
        j.title,
        j.created_by_id,
        u.full_name,
        DATE(sc.created_at);
    """,
    """
    CREATE OR REPLACE VIEW v_report_interviews_schedule AS
    SELECT
        iv.company_id,
        DATE(iv.scheduled_start_at) AS interview_date,
        j.id AS job_id,
        j.title AS job_title,
        j.created_by_id AS recruiter_id,
        iv.interviewer_id AS interviewer_id,
        'round_1'::text AS round_label,
        COUNT(iv.id) AS interviews_count,
        SUM(CASE WHEN iv.status = 'completed' THEN 1 ELSE 0 END) AS completed_count,
        SUM(CASE WHEN iv.status = 'no_show' THEN 1 ELSE 0 END) AS no_show_count
    FROM interviews iv
    INNER JOIN jobs j ON j.id = iv.job_id AND j.company_id = iv.company_id
    GROUP BY
        iv.company_id,
        DATE(iv.scheduled_start_at),
        j.id,
        j.title,
        j.created_by_id,
        iv.interviewer_id
    UNION ALL
    SELECT
        hr.company_id,
        DATE(hr.scheduled_start_at) AS interview_date,
        j.id AS job_id,
        j.title AS job_title,
        j.created_by_id AS recruiter_id,
        hr.hr_reviewer_id AS interviewer_id,
        'hr'::text AS round_label,
        COUNT(hr.id) AS interviews_count,
        SUM(CASE WHEN hr.status = 'completed' THEN 1 ELSE 0 END) AS completed_count,
        SUM(CASE WHEN hr.status = 'no_show' THEN 1 ELSE 0 END) AS no_show_count
    FROM hr_interviews hr
    INNER JOIN jobs j ON j.id = hr.job_id AND j.company_id = hr.company_id
    GROUP BY
        hr.company_id,
        DATE(hr.scheduled_start_at),
        j.id,
        j.title,
        j.created_by_id,
        hr.hr_reviewer_id;
    """,
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'crm_report') THEN
            GRANT SELECT ON
                public.v_report_job_funnel,
                public.v_report_source_quality,
                public.v_report_recruiter_performance,
                public.v_report_pipeline_daily,
                public.v_report_round_scores,
                public.v_report_offers_joinings_kpi,
                public.v_report_cost_per_hire,
                public.v_report_ai_spend_daily,
                public.v_report_client_agency_summary,
                public.v_report_interviews_schedule
            TO crm_report;
        END IF;
    END $$;
    """,
]

REPORTING_VIEWS_SQL: list[str] = BASE_REPORTING_VIEWS_SQL

DROP_BASE_REPORTING_VIEWS_SQL: list[str] = [
    "DROP VIEW IF EXISTS v_report_recruiter_performance;",
    "DROP VIEW IF EXISTS v_report_source_quality;",
    "DROP VIEW IF EXISTS v_report_job_funnel;",
]

DROP_SUPERSET_REPORTING_VIEWS_SQL: list[str] = [
    "DROP VIEW IF EXISTS v_report_interviews_schedule;",
    "DROP VIEW IF EXISTS v_report_client_agency_summary;",
    "DROP VIEW IF EXISTS v_report_ai_spend_daily;",
    "DROP VIEW IF EXISTS v_report_cost_per_hire;",
    "DROP VIEW IF EXISTS v_report_offers_joinings_kpi;",
    "DROP VIEW IF EXISTS v_report_round_scores;",
    "DROP VIEW IF EXISTS v_report_pipeline_daily;",
]

DROP_REPORTING_VIEWS_SQL: list[str] = DROP_BASE_REPORTING_VIEWS_SQL


def _is_insufficient_privilege_error(exc: Exception) -> bool:
    """Return True for PostgreSQL 42501 or MySQL 1142 permission errors on CREATE/DROP VIEW."""
    pgcode = getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)
    cause = getattr(exc, "__cause__", None)
    if not pgcode and cause is not None:
        pgcode = getattr(cause, "pgcode", None) or getattr(cause, "sqlstate", None)
    err_code = exc.args[0] if getattr(exc, "args", None) else None
    return pgcode == "42501" or err_code == 1142


def _exec_statements(schema_editor, statements: list[str]) -> None:
    if schema_editor.connection.vendor not in {"postgresql", "mysql"}:
        return
    with schema_editor.connection.cursor() as cursor:
        for stmt in statements:
            try:
                cursor.execute(stmt)
            except (OperationalError, ProgrammingError) as exc:
                if _is_insufficient_privilege_error(exc):
                    logger.warning(
                        "Skipping CREATE/DROP VIEW on least-privilege DB role (run via crm_migrate): %s",  # noqa: E501
                        exc,
                    )
                    return
                raise


def create_reporting_views(apps, schema_editor) -> None:
    """Create initial anonymized v_report_* views (0001_initial) on PostgreSQL."""
    _exec_statements(schema_editor, REPORTING_VIEWS_SQL)


def drop_reporting_views(apps, schema_editor) -> None:
    """Drop initial anonymized v_report_* views on PostgreSQL."""
    _exec_statements(schema_editor, DROP_REPORTING_VIEWS_SQL)


def create_superset_reporting_views(apps, schema_editor) -> None:
    """Create extended anonymized Superset reporting views & grant SELECT to crm_report."""
    if schema_editor.connection.vendor != "postgresql":
        return
    _exec_statements(schema_editor, SUPERSET_REPORTING_VIEWS_SQL)


def drop_superset_reporting_views(apps, schema_editor) -> None:
    """Drop extended anonymized Superset reporting views."""
    if schema_editor.connection.vendor != "postgresql":
        return
    _exec_statements(schema_editor, DROP_SUPERSET_REPORTING_VIEWS_SQL)


# Preserve historical RunPython symbol names referenced by analytics/migrations/0001_initial.py.
create_mysql_reporting_views = create_reporting_views
drop_mysql_reporting_views = drop_reporting_views
