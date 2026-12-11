import importlib
import sqlite3


def _load_recruitment(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "test-only-pepper-value-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(tmp_path / "application-notifications.sqlite3"))
    import recruitment
    importlib.reload(recruitment)
    recruitment.init_recruitment_store()
    import recruitment_notifications
    importlib.reload(recruitment_notifications)
    return recruitment, recruitment_notifications


def test_application_outbox_schema_is_initialized(tmp_path, monkeypatch):
    recruitment, _ = _load_recruitment(tmp_path, monkeypatch)
    with recruitment.connect() as conn:
        columns = {row[1] for row in conn.execute(
            "PRAGMA table_info(recruitment_notification_outbox)"
        ).fetchall()}
    assert {
        "application_id", "event_type", "status", "attempts",
        "next_attempt_at", "locked_at", "last_error_code",
        "provider_message_id", "sent_at",
    } <= columns


def test_application_notification_templates_escape_untrusted_values():
    from recruitment_notifications import _candidate_ack, _recruiter_alert

    row = {
        "name": "<script>alert(1)</script>",
        "email": "candidate@example.com",
        "phone": "555-0100",
        "job_title": "Python <Engineer>",
        "recruiter_email": "recruiter@example.com",
    }
    candidate = _candidate_ack(row, "opaque-token")
    recruiter = _recruiter_alert(row)
    assert "<script>" not in candidate["html"]
    assert "&lt;script&gt;" in candidate["html"]
    assert "&lt;Engineer&gt;" in recruiter["html"]
    assert candidate["to"] == ["candidate@example.com"]
    assert recruiter["to"] == ["recruiter@example.com"]
    assert "attachments" not in recruiter


def test_application_ack_worker_sends_and_marks_outbox_sent(tmp_path, monkeypatch):
    recruitment, notifications = _load_recruitment(tmp_path, monkeypatch)
    with recruitment.connect() as conn:
        recruiter_id = conn.execute(
            "INSERT INTO recruiters(email,password_hash,role,created_at) VALUES(?,?,?,?) RETURNING id",
            ("owner@example.com", "test-hash", "recruiter", "2026-01-01T00:00:00+00:00"),
        ).fetchone()[0]
        job_id = conn.execute(
            """INSERT INTO jobs(title,location,description,skills,work_arrangement,
               employment_type,work_authorization,experience,status,created_by,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
            ("Backend Engineer", "Remote", "Build APIs", '["Python"]', "Remote",
             "W2", "W2 eligible", "3+", "published", recruiter_id,
             "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        ).fetchone()[0]
        app_id = conn.execute(
            """INSERT INTO applications(job_id,name,email,phone,resume_name,resume_bytes,
               resume_sha256,consent_at,status,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?) RETURNING id""",
            (job_id, "Candidate One", "candidate@example.com", "555-0101",
             "resume.pdf", b"%PDF-test", "digest", "2026-01-01T00:00:00+00:00",
             "received", "2026-01-01T00:00:00+00:00"),
        ).fetchone()[0]
        outbox_id = conn.execute(
            """INSERT INTO recruitment_notification_outbox(application_id,event_type,status,
               next_attempt_at,created_at) VALUES(?,?,'pending',?,?) RETURNING id""",
            (app_id, "candidate_ack", "2000-01-01T00:00:00+00:00",
             "2026-01-01T00:00:00+00:00"),
        ).fetchone()[0]

    import re
    sent = []
    responses = iter([
        (False, None, "resend_http_403"),
        (True, "provider-123", None),
    ])

    def sender(body, key):
        sent.append((body, key))
        return next(responses)

    worker_module = __import__("recruitment_notifications")
    monkeypatch.setattr(notifications, "_send_resend_email", sender)
    monkeypatch.setattr(worker_module, "_send_resend_email", sender)
    assert notifications.process_application_notification(outbox_id) is False
    with recruitment.connect() as conn:
        conn.execute(
            "UPDATE recruitment_notification_outbox SET next_attempt_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", outbox_id),
        )
    assert notifications.process_application_notification(outbox_id) is True
    assert len(sent) == 2
    assert sent[0][0]["to"] == ["candidate@example.com"]
    assert sent[0][1] == f"ttusa-application-outbox-{outbox_id}"
    assert sent[1][1] == sent[0][1]
    first_token = re.search(r"token=([A-Za-z0-9_-]+)", sent[0][0]["text"]).group(1)
    retry_token = re.search(r"token=([A-Za-z0-9_-]+)", sent[1][0]["text"]).group(1)
    assert first_token == retry_token
    assert sent[0][0] == sent[1][0]
    with recruitment.connect() as conn:
        state = conn.execute(
            "SELECT status,provider_message_id,attempts FROM recruitment_notification_outbox WHERE id=?",
            (outbox_id,),
        ).fetchone()
        followups = conn.execute(
            "SELECT COUNT(*) FROM candidate_followup_tokens WHERE application_id=?",
            (app_id,),
        ).fetchone()[0]
    assert state[0] == "sent"
    assert state[1] == "provider-123"
    assert state[2] == 2
    assert followups == 1


def test_application_detail_page_uses_cookie_session_not_legacy_bearer_token():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "static" / "applicant-detail.js").read_text()
    assert 'credentials:"same-origin"' in script
    assert "sessionStorage" not in script
    assert 'Authorization' not in script
