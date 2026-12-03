"""Idempotent Apache Superset bootstrap script for CRM read-only analytics.

Executes inside the Superset container on startup after `superset db upgrade` and `superset init`:
1. Registers the live PostgreSQL connection using the read-only `crm_report` URI
   (`allow_file_upload=False`, `allow_ctas=False`, `allow_cvas=False`, `allow_dml=False`,
   `expose_in_sqllab=False`).
2. Registers all 10 anonymized `v_report_*` PostgreSQL reporting views with 300s (5-min) cache.
3. Configures `AnalystReadOnly` and `CRM_Guest_ReadOnly` roles with zero SQL Lab access.
4. Logs in silently on missing live URI so local Compose startup remains safe.
"""

from __future__ import annotations

import json
import os
import sys

VIEW_NAMES: tuple[str, ...] = (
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

FORBIDDEN_ANALYST_PERMS: set[tuple[str, str]] = {
    ("can_sqllab", "Superset"),
    ("can_sql_json", "Superset"),
    ("can_write", "SavedQuery"),
    ("can_read", "SavedQuery"),
    ("menu_access", "SQL Lab"),
    ("menu_access", "Saved Queries"),
    ("menu_access", "Query Search"),
    ("can_upload_data", "Database"),
    ("can_csv_upload", "Superset"),
    ("can_excel_upload", "Superset"),
}


def bootstrap() -> int:
    sqlalchemy_uri = os.getenv("SUPERSET_CRM_REPORT_SQLALCHEMY_URI", "").strip()
    if not sqlalchemy_uri or "replace-with-" in sqlalchemy_uri:
        print(
            "SUPERSET_CRM_REPORT_SQLALCHEMY_URI not configured; "
            "skipping Superset PostgreSQL dataset registration."
        )
        return 0

    from superset.app import create_app

    app = create_app()
    with app.app_context():
        from superset import db, security_manager
        from superset.connectors.sqla.models import SqlaTable
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard

        database = db.session.query(Database).filter_by(database_name="CRM_PostgreSQL_Report").first()
        if database is None:
            database = Database(database_name="CRM_PostgreSQL_Report")
            db.session.add(database)

        database.set_sqlalchemy_uri(sqlalchemy_uri)
        database.cache_timeout = 300
        database.allow_file_upload = False
        database.allow_ctas = False
        database.allow_cvas = False
        database.allow_dml = False
        database.expose_in_sqllab = False
        database.allow_run_async = False
        database.extra = json.dumps(
            {
                "allows_virtual_table_explore": True,
                "metadata_params": {},
                "engine_params": {},
            }
        )
        db.session.commit()

        for view_name in VIEW_NAMES:
            ds = (
                db.session.query(SqlaTable)
                .filter_by(table_name=view_name, database_id=database.id, schema="public")
                .first()
            )
            if ds is None:
                ds = SqlaTable(
                    table_name=view_name,
                    database_id=database.id,
                    schema="public",
                )
                db.session.add(ds)
            ds.cache_timeout = 300
            ds.fetch_metadata()
        db.session.commit()

        # Harden Analyst & Guest roles: drag-and-drop dashboards/charts/filters only; zero SQL Lab.
        gamma = security_manager.find_role("Gamma")
        for role_name in ("AnalystReadOnly", os.getenv("SUPERSET_GUEST_ROLE_NAME", "CRM_Guest_ReadOnly")):
            role = security_manager.find_role(role_name)
            if role is None:
                role = security_manager.add_role(role_name)
            if gamma is not None and not role.permissions:
                role.permissions = [
                    pv
                    for pv in gamma.permissions
                    if (
                        getattr(pv.permission, "name", ""),
                        getattr(pv.view_menu, "name", ""),
                    )
                    not in FORBIDDEN_ANALYST_PERMS
                ]
            role.permissions = [
                pv
                for pv in role.permissions
                if (
                    getattr(pv.permission, "name", ""),
                    getattr(pv.view_menu, "name", ""),
                )
                not in FORBIDDEN_ANALYST_PERMS
            ]
        db.session.commit()

        # Ensure baseline executive CRM dashboard enforces 5-minute (300s) refresh frequency.
        for dash in db.session.query(Dashboard).all():
            meta = json.loads(dash.json_metadata or "{}")
            meta["refresh_frequency"] = 300
            meta["timed_refresh_immune_slices"] = []
            dash.json_metadata = json.dumps(meta)
        db.session.commit()

        print(f"Bootstrapped Superset CRM database with {len(VIEW_NAMES)} live reporting views (300s refresh, SQL Lab disabled).")
    return 0


if __name__ == "__main__":
    sys.exit(bootstrap())
