"""Real PostgreSQL smoke tests; skipped unless TEST_RECRUITMENT_POSTGRES_URL is set."""
import importlib
import os

import pytest


def test_postgres_store_initializes_and_round_trips_rows():
    database_url = os.getenv("TEST_RECRUITMENT_POSTGRES_URL")
    if not database_url:
        pytest.skip("TEST_RECRUITMENT_POSTGRES_URL is not configured")

    previous_url = os.getenv("RECRUITMENT_DATABASE_URL")
    os.environ["RECRUITMENT_DATABASE_URL"] = database_url
    import recruitment
    importlib.reload(recruitment)

    try:
        with recruitment.connect() as conn:
            conn.execute(
                """DROP TABLE IF EXISTS recruitment_audit, candidate_report_tokens,
                   applications, jobs, recruiter_sessions, recruiters CASCADE"""
            )
        recruitment.init_recruitment_store()

        with recruitment.connect() as conn:
            recruiter = conn.execute(
                "INSERT INTO recruiters(email,password_hash,role,created_at) VALUES(?,?,?,?) RETURNING id",
                ("pg-smoke@example.test", "test-hash", "admin", "2026-01-01T00:00:00+00:00"),
            ).fetchone()
            recruiter_id = recruiter["id"]
            job = conn.execute(
                """INSERT INTO jobs(title,location,description,skills,status,created_by,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?) RETURNING id""",
                ("PostgreSQL smoke test", "Remote", "A sufficiently long test job description.",
                 '["Python"]', "published", recruiter_id, "2026-01-01T00:00:00+00:00",
                 "2026-01-01T00:00:00+00:00"),
            ).fetchone()
            job_id = job["id"]
            application = conn.execute(
                """INSERT INTO applications(job_id,name,email,phone,resume_name,resume_bytes,
                   resume_sha256,consent_at,created_at) VALUES(?,?,?,?,?,?,?,?,?) RETURNING id""",
                (job_id, "Test Candidate", "candidate@example.test", "", "resume.pdf",
                 b"%PDF-test", "test-digest", "2026-01-01T00:00:00+00:00",
                 "2026-01-01T00:00:00+00:00"),
            ).fetchone()
            application_id = application["id"]
            saved = conn.execute(
                "SELECT id,job_id,resume_bytes FROM applications WHERE id=?",
                (application_id,),
            ).fetchone()

        assert recruiter_id > 0
        assert job_id > 0
        assert application_id > 0
        assert saved[0] == application_id
        assert saved["job_id"] == job_id
        assert bytes(saved["resume_bytes"]) == b"%PDF-test"
    finally:
        if previous_url is None:
            os.environ.pop("RECRUITMENT_DATABASE_URL", None)
        else:
            os.environ["RECRUITMENT_DATABASE_URL"] = previous_url
        importlib.reload(recruitment)
