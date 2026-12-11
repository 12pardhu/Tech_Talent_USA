"""Read-only recruiter/job ownership integrity audit.

Reports record counts and recruiter IDs only. It never changes ownership or
returns recruiter emails, candidate details, or resume data.
"""
from __future__ import annotations

import logging

from recruitment import connect

logger = logging.getLogger("tech_talent_usa.ownership_audit")


def run_ownership_audit() -> dict:
    with connect() as conn:
        recruiter_count = int(conn.execute("SELECT COUNT(*) FROM recruiters").fetchone()[0])
        job_count = int(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
        orphaned_jobs = int(conn.execute(
            """SELECT COUNT(*) FROM jobs j
               LEFT JOIN recruiters r ON r.id=j.created_by
               WHERE r.id IS NULL"""
        ).fetchone()[0])
        applications_without_owner = int(conn.execute(
            """SELECT COUNT(*) FROM applications a
               LEFT JOIN jobs j ON j.id=a.job_id
               LEFT JOIN recruiters r ON r.id=j.created_by
               WHERE r.id IS NULL"""
        ).fetchone()[0])
        grouped = conn.execute(
            """SELECT r.id,COUNT(j.id),
                      SUM(CASE WHEN j.status='published' THEN 1 ELSE 0 END)
               FROM recruiters r
               LEFT JOIN jobs j ON j.created_by=r.id
               GROUP BY r.id ORDER BY r.id"""
        ).fetchall()

    result = {
        "recruiter_accounts": recruiter_count,
        "jobs_total": job_count,
        "jobs_without_valid_owner": orphaned_jobs,
        "applications_without_valid_job_owner": applications_without_owner,
        "jobs_by_recruiter_id": [
            {
                "recruiter_id": int(row[0]),
                "jobs_total": int(row[1] or 0),
                "published_jobs": int(row[2] or 0),
            }
            for row in grouped
        ],
        "ownership_changed": 0,
    }
    logger.info("Read-only recruiter/job ownership audit: %s", result)
    return result
