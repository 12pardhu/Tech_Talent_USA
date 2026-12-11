"""365-day candidate data retention job.

Default is a read-only dry run. Pass --execute only from the scheduled,
access-controlled Render job after the retention policy has been reviewed.
Never prints candidate names, emails, resume contents, or tokens.
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main
import recruitment

RETENTION_DAYS = 365
logger = logging.getLogger("tech_talent_usa.retention")


def _main_connection():
    if main.DATABASE_URL:
        import psycopg
        dsn = main.DATABASE_URL.replace("postgres://", "postgresql://", 1)
        return psycopg.connect(dsn, connect_timeout=10)
    connection = sqlite3.connect(main.SQLITE_PATH, timeout=10)
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def _scalar(connection, sql: str, params: tuple) -> int:
    row = connection.execute(sql, params).fetchone()
    return int(row[0] if row else 0)


def run_retention(*, execute: bool = False, as_of: datetime | None = None) -> dict:
    """Count eligible records, or delete them when execute=True.

    The age is measured from the original profile/application submission
    timestamp. Jobs, job versions, recruiter accounts, sessions, and audit
    history are intentionally never deleted.
    """
    reference = as_of or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    cutoff = reference.astimezone(timezone.utc) - timedelta(days=RETENTION_DAYS)
    cutoff_iso = cutoff.isoformat()
    executed_at = datetime.now(timezone.utc).isoformat()
    mode = "execute" if execute else "dry_run"

    # The enquiries database stores public candidate profiles and resumes.
    with _main_connection() as conn:
        is_sqlite = isinstance(conn, sqlite3.Connection)
        condition = "datetime(created_at) < datetime(?)" if is_sqlite else "created_at < %s"
        placeholder = "?" if is_sqlite else "%s"
        enquiry_count = _scalar(
            conn, f"SELECT COUNT(*) FROM enquiries WHERE {condition}",
            (cutoff_iso,),
        )
        outbox_count = _scalar(
            conn,
            f"""SELECT COUNT(*) FROM notification_outbox
                WHERE enquiry_id IN (SELECT id FROM enquiries WHERE {condition})""",
            (cutoff_iso,),
        )
        if execute:
            conn.execute(
                f"""DELETE FROM notification_outbox
                    WHERE enquiry_id IN (SELECT id FROM enquiries WHERE {condition})""",
                (cutoff_iso,),
            )
            conn.execute(f"DELETE FROM enquiries WHERE {condition}", (cutoff_iso,))
            conn.execute(
                f"""INSERT INTO enquiry_retention_runs
                    (executed_at,cutoff_at,retention_days,records_deleted,mode)
                    VALUES({placeholder},{placeholder},{placeholder},{placeholder},{placeholder})""",
                (executed_at, cutoff_iso, RETENTION_DAYS, enquiry_count, mode),
            )

    # Recruitment database: remove dependent tokens and candidate details first
    # to satisfy foreign keys. Preserve the job and recruiter records.
    with recruitment.connect() as conn:
        is_sqlite = isinstance(conn, sqlite3.Connection)
        condition = "datetime(created_at) < datetime(?)" if is_sqlite else "created_at < ?"
        app_count = _scalar(
            conn, f"SELECT COUNT(*) FROM applications WHERE {condition}",
            (cutoff_iso,),
        )
        details_count = _scalar(
            conn,
            f"""SELECT COUNT(*) FROM candidate_details
                WHERE application_id IN (SELECT id FROM applications WHERE {condition})""",
            (cutoff_iso,),
        )
        report_count = _scalar(
            conn,
            f"""SELECT COUNT(*) FROM candidate_report_tokens
                WHERE application_id IN (SELECT id FROM applications WHERE {condition})""",
            (cutoff_iso,),
        )
        followup_count = _scalar(
            conn,
            f"""SELECT COUNT(*) FROM candidate_followup_tokens
                WHERE application_id IN (SELECT id FROM applications WHERE {condition})""",
            (cutoff_iso,),
        )
        application_outbox_count = _scalar(
            conn,
            f"""SELECT COUNT(*) FROM recruitment_notification_outbox
                WHERE application_id IN (SELECT id FROM applications WHERE {condition})""",
            (cutoff_iso,),
        )
        if execute:
            conn.execute(
                f"""DELETE FROM recruitment_notification_outbox
                    WHERE application_id IN (SELECT id FROM applications WHERE {condition})""",
                (cutoff_iso,),
            )
            conn.execute(
                f"DELETE FROM candidate_report_tokens WHERE application_id IN (SELECT id FROM applications WHERE {condition})",
                (cutoff_iso,),
            )
            conn.execute(
                f"DELETE FROM candidate_followup_tokens WHERE application_id IN (SELECT id FROM applications WHERE {condition})",
                (cutoff_iso,),
            )
            conn.execute(
                f"DELETE FROM candidate_details WHERE application_id IN (SELECT id FROM applications WHERE {condition})",
                (cutoff_iso,),
            )
            conn.execute(f"DELETE FROM applications WHERE {condition}", (cutoff_iso,))
            conn.execute(
                """INSERT INTO data_retention_runs
                    (executed_at,cutoff_at,retention_days,applications_deleted,
                     candidate_details_deleted,report_tokens_deleted,followup_tokens_deleted,mode)
                    VALUES(?,?,?,?,?,?,?,?)""",
                (executed_at, cutoff_iso, RETENTION_DAYS, app_count,
                 details_count, report_count, followup_count, mode),
            )

    result = {
        "mode": mode,
        "retention_days": RETENTION_DAYS,
        "cutoff_at_utc": cutoff_iso,
        "enquiries_eligible_or_deleted": enquiry_count,
        "notification_outbox_events_eligible_or_deleted": outbox_count,
        "applications_eligible_or_deleted": app_count,
        "candidate_details_eligible_or_deleted": details_count,
        "report_tokens_eligible_or_deleted": report_count,
        "followup_tokens_eligible_or_deleted": followup_count,
        "application_notification_events_eligible_or_deleted": application_outbox_count,
        "jobs_and_recruiter_accounts_deleted": 0,
    }
    logger.info("Candidate retention job completed: %s", json.dumps(result, sort_keys=True))
    return result


def main_cli() -> None:
    parser = argparse.ArgumentParser(description="Tech Talent USA 365-day retention cleanup")
    parser.add_argument(
        "--execute", action="store_true",
        help="Permanently delete eligible candidate records; default is a read-only dry run.",
    )
    args = parser.parse_args()
    result = run_retention(execute=args.execute)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main_cli()
