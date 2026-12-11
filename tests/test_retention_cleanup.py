from datetime import datetime, timedelta, timezone


def _seed_retention_databases(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    main.init_sqlite()
    recruitment.init_recruitment_store()

    as_of = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    old = (as_of - timedelta(days=366)).isoformat()
    recent = (as_of - timedelta(days=364)).isoformat()

    with main.sqlite3.connect(main.SQLITE_PATH) as conn:
        for email, created in (("old@example.test", old), ("recent@example.test", recent)):
            conn.execute(
                """INSERT INTO enquiries
                   (company,contact,email,phone,job_title,skills,positions,created_at,consent)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                ("Candidate profile", "Synthetic Candidate", email, "5550100",
                 "Candidate registration", "Python", 1, created, 1),
            )
        old_id = conn.execute(
            "SELECT id FROM enquiries WHERE email=?",
            ("old@example.test",),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO notification_outbox(enquiry_id,event_type) VALUES(?,?)",
            (old_id, "admin_profile"),
        )

    with recruitment.connect() as conn:
        conn.execute(
            "INSERT INTO recruiters(email,password_hash,role,created_at) VALUES(?,?,?,?)",
            ("retention-qa@example.test", "test-hash", "admin", old),
        )
        recruiter_id = conn.execute(
            "SELECT id FROM recruiters WHERE email=?",
            ("retention-qa@example.test",),
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO jobs(title,location,description,skills,status,created_by,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("Synthetic QA Job", "Texas", "A test job for retention verification.",
             '["Python"]', "published", recruiter_id, old, old),
        )
        job_id = conn.execute(
            "SELECT id FROM jobs WHERE title=?",
            ("Synthetic QA Job",),
        ).fetchone()[0]
        app_ids = {}
        for email, created in (("old-app@example.test", old), ("recent-app@example.test", recent)):
            cur = conn.execute(
                """INSERT INTO applications
                   (job_id,name,email,phone,resume_name,resume_bytes,resume_sha256,
                    consent_at,status,resume_text,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
                (job_id, "Synthetic Candidate", email, "5550100", "resume.docx",
                 b"synthetic resume bytes", "synthetic-sha256", created,
                 "received", "Synthetic resume text", created),
            )
            app_ids[email] = cur.fetchone()[0]

        old_app_id = app_ids["old-app@example.test"]
        conn.execute(
            """INSERT INTO recruitment_notification_outbox(application_id,event_type,status,created_at)
               VALUES(?,?,?,?)""",
            (old_app_id, "candidate_ack", "pending", old),
        )
        conn.execute(
            "INSERT INTO candidate_report_tokens(token_hash,application_id,expires_at) VALUES(?,?,?)",
            ("report-hash", old_app_id, recent),
        )
        conn.execute(
            "INSERT INTO candidate_followup_tokens(token_hash,application_id,expires_at) VALUES(?,?,?)",
            ("followup-hash", old_app_id, recent),
        )
        conn.execute(
            """INSERT INTO candidate_details
               (application_id,candidate_name,contact,whatsapp_number,email,technology,linkedin,
                dob,current_location,current_visa,us_entry_date,entry_visa,updated_resume_name,
                updated_resume_bytes,consent_at,submitted_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (old_app_id, "Synthetic Candidate", "5550100", "5550101",
             "old-app@example.test", "Python", "", "01/01/2000", "Texas",
             "F-1 OPT", "01/01/2024", "F-1", "updated.docx",
             b"synthetic updated resume", old, old),
        )
    return as_of, job_id, recruiter_id, app_ids


def test_retention_dry_run_does_not_delete_candidate_records(tmp_path, monkeypatch):
    import main
    import recruitment
    from scripts.retention_cleanup import run_retention

    as_of, _, _, _ = _seed_retention_databases(tmp_path, monkeypatch)
    result = run_retention(execute=False, as_of=as_of)

    assert result["mode"] == "dry_run"
    assert result["retention_days"] == 365
    assert result["enquiries_eligible_or_deleted"] == 1
    assert result["notification_outbox_events_eligible_or_deleted"] == 1
    assert result["applications_eligible_or_deleted"] == 1
    assert result["candidate_details_eligible_or_deleted"] == 1
    assert result["report_tokens_eligible_or_deleted"] == 1
    assert result["followup_tokens_eligible_or_deleted"] == 1
    assert result["application_notification_events_eligible_or_deleted"] == 1

    with main.sqlite3.connect(main.SQLITE_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM enquiries").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0] == 1
    with recruitment.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM candidate_details").fetchone()[0] == 1


def test_retention_execution_removes_old_candidate_data_but_preserves_jobs_and_recruiters(tmp_path, monkeypatch):
    import main
    import recruitment
    from scripts.retention_cleanup import run_retention

    as_of, job_id, recruiter_id, app_ids = _seed_retention_databases(tmp_path, monkeypatch)
    result = run_retention(execute=True, as_of=as_of)

    assert result["mode"] == "execute"
    assert result["enquiries_eligible_or_deleted"] == 1
    assert result["applications_eligible_or_deleted"] == 1
    assert result["jobs_and_recruiter_accounts_deleted"] == 0

    with main.sqlite3.connect(main.SQLITE_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM enquiries").fetchone()[0] == 1
        assert conn.execute("SELECT email FROM enquiries").fetchone()[0] == "recent@example.test"
        assert conn.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0] == 0
        assert conn.execute("SELECT records_deleted FROM enquiry_retention_runs").fetchone()[0] == 1

    with recruitment.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1
        assert conn.execute("SELECT id FROM applications").fetchone()[0] == app_ids["recent-app@example.test"]
        assert conn.execute("SELECT COUNT(*) FROM candidate_details").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM candidate_report_tokens").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM candidate_followup_tokens").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM recruitment_notification_outbox").fetchone()[0] == 0
        assert conn.execute("SELECT id FROM jobs WHERE id=?", (job_id,)).fetchone()[0] == job_id
        assert conn.execute("SELECT id FROM recruiters WHERE id=?", (recruiter_id,)).fetchone()[0] == recruiter_id
        audit = conn.execute("SELECT applications_deleted,mode FROM data_retention_runs").fetchone()
        assert audit[0] == 1 and audit[1] == "execute"


def test_recruiter_job_ownership_audit_is_read_only(tmp_path, monkeypatch):
    from scripts.audit_recruiter_job_ownership import run_ownership_audit
    import recruitment

    _, job_id, recruiter_id, _ = _seed_retention_databases(tmp_path, monkeypatch)
    before = run_ownership_audit()
    assert before["recruiter_accounts"] == 1
    assert before["jobs_total"] == 1
    assert before["jobs_without_valid_owner"] == 0
    assert before["applications_without_valid_job_owner"] == 0
    assert before["jobs_by_recruiter_id"] == [{
        "recruiter_id": recruiter_id,
        "jobs_total": 1,
        "published_jobs": 1,
    }]
    assert before["ownership_changed"] == 0

    with recruitment.connect() as conn:
        assert conn.execute("SELECT id FROM jobs WHERE id=?", (job_id,)).fetchone()[0] == job_id
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 2
