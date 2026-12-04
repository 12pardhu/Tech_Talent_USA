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



def test_sqlite_migration_copies_data_read_only_and_refuses_duplicates(tmp_path, monkeypatch):
    import runpy
    import sqlite3
    import sys
    from pathlib import Path

    database_url = os.getenv("TEST_RECRUITMENT_POSTGRES_URL")
    if not database_url:
        pytest.skip("TEST_RECRUITMENT_POSTGRES_URL is not configured")

    previous_url = os.getenv("RECRUITMENT_DATABASE_URL")
    os.environ["RECRUITMENT_DATABASE_URL"] = database_url
    import recruitment
    importlib.reload(recruitment)
    source_path = tmp_path / "legacy-recruitment.sqlite3"

    try:
        with recruitment.connect() as target:
            target.execute(
                """DROP TABLE IF EXISTS recruitment_audit, candidate_report_tokens,
                   applications, jobs, recruiter_sessions, recruiters CASCADE"""
            )
        recruitment.init_recruitment_store()

        with sqlite3.connect(source_path) as source:
            source.executescript(recruitment.SCHEMA)
            source.execute(
                "INSERT INTO recruiters(id,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
                (41, "legacy-owner@example.test", "legacy-hash", "admin", "2026-01-01T00:00:00+00:00"),
            )
            source.execute(
                """INSERT INTO jobs(id,title,location,description,skills,status,created_by,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (51, "Legacy Python Role", "Remote", "A legacy test job description.",
                 '["Python"]', "published", 41, "2026-01-01T00:00:00+00:00",
                 "2026-01-01T00:00:00+00:00"),
            )
            source.execute(
                """INSERT INTO applications(id,job_id,name,email,phone,resume_name,resume_bytes,
                   resume_sha256,consent_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (61, 51, "Legacy Candidate", "legacy-candidate@example.test", "", "legacy.pdf",
                 b"%PDF-legacy", "legacy-digest", "2026-01-01T00:00:00+00:00",
                 "2026-01-01T00:00:00+00:00"),
            )
            source.execute(
                "INSERT INTO recruiter_sessions(token_hash,recruiter_id,expires_at) VALUES(?,?,?)",
                ("legacy-session-hash", 41, "2027-01-01T00:00:00+00:00"),
            )
            source.execute(
                "INSERT INTO candidate_report_tokens(token_hash,application_id,expires_at) VALUES(?,?,?)",
                ("legacy-report-hash", 61, "2027-01-01T00:00:00+00:00"),
            )
            source.execute(
                """INSERT INTO recruitment_audit(id,recruiter_id,action,target_type,target_id,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (71, 41, "legacy.import_test", "application", 61, "2026-01-01T00:00:00+00:00"),
            )

        migration_path = Path(__file__).resolve().parents[1] / "scripts" / "migrate_recruitment_sqlite_to_postgres.py"
        migration = runpy.run_path(str(migration_path), run_name="migration_test")
        monkeypatch.setattr(sys, "argv", [str(migration_path), str(source_path)])
        assert migration["main"]() == 0

        with recruitment.connect() as target:
            assert target.execute("SELECT email FROM recruiters WHERE id=?", (41,)).fetchone()["email"] == "legacy-owner@example.test"
            saved_resume = target.execute("SELECT resume_bytes FROM applications WHERE id=?", (61,)).fetchone()
            assert bytes(saved_resume["resume_bytes"]) == b"%PDF-legacy"
            assert target.execute("SELECT COUNT(*) FROM candidate_report_tokens").fetchone()[0] == 1

        # The source remains readable and the utility refuses a second import.
        with sqlite3.connect(f"file:{source_path}?mode=ro", uri=True) as source:
            assert source.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1
        assert migration["main"]() == 2
    finally:
        if previous_url is None:
            os.environ.pop("RECRUITMENT_DATABASE_URL", None)
        else:
            os.environ["RECRUITMENT_DATABASE_URL"] = previous_url
        importlib.reload(recruitment)
