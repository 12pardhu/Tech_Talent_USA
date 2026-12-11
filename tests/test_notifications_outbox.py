import json
from urllib.error import URLError


class FakeResendResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return b'{"id":"resend-message-123"}'


def _seed_outbox(tmp_path, monkeypatch, event_type="candidate_ack"):
    import main
    import notifications

    db_path = str(tmp_path / "enquiries.sqlite3")
    monkeypatch.setattr(main, "SQLITE_PATH", db_path)
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setenv("DATABASE_PATH", db_path)
    monkeypatch.setattr(notifications, "urlopen", FakeResendResponse)
    main.init_sqlite()

    with main.sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO enquiries
               (company,contact,email,phone,job_title,skills,positions,message,consent)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            ("Candidate profile", "Synthetic Candidate", "candidate@example.test",
             "5550100", "Candidate registration", "Python", 1, "", 1),
        )
        enquiry_id = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO notification_outbox(enquiry_id,event_type) VALUES(?,?)",
            (enquiry_id, event_type),
        )
        outbox_id = cur.lastrowid
    return db_path, outbox_id


def test_outbox_event_is_delivered_and_records_provider_id(tmp_path, monkeypatch):
    import main
    import notifications

    db_path, outbox_id = _seed_outbox(tmp_path, monkeypatch)
    monkeypatch.setenv("RESEND_API_KEY", "synthetic-resend-key")
    captured = {}

    def fake_urlopen(request, timeout=20):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResendResponse()

    monkeypatch.setattr(notifications, "urlopen", fake_urlopen)
    assert notifications.process_outbox_event(outbox_id) is True

    with main.sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT status,attempts,provider_message_id,last_error_code,sent_at FROM notification_outbox WHERE id=?",
            (outbox_id,),
        ).fetchone()
    assert row[0] == "delivered"
    assert row[1] == 1
    assert row[2] == "resend-message-123"
    assert row[3] is None
    assert row[4] is not None
    request = captured["request"]
    assert request.get_header("Idempotency-key") == f"ttusa-outbox-{outbox_id}"
    assert json.loads(request.data.decode("utf-8"))["to"] == ["candidate@example.test"]


def test_outbox_provider_failure_is_scheduled_for_retry(tmp_path, monkeypatch):
    import main
    import notifications

    db_path, outbox_id = _seed_outbox(tmp_path, monkeypatch)
    monkeypatch.setenv("RESEND_API_KEY", "synthetic-resend-key")

    def fail_urlopen(request, timeout=20):
        raise URLError("synthetic provider outage")

    monkeypatch.setattr(notifications, "urlopen", fail_urlopen)
    assert notifications.process_outbox_event(outbox_id) is False

    with main.sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT status,attempts,last_error_code,next_attempt_at,locked_at FROM notification_outbox WHERE id=?",
            (outbox_id,),
        ).fetchone()
    assert row[0] == "retry"
    assert row[1] == 1
    assert row[2] == "resend_network_error"
    assert row[3] is not None
    assert row[4] is None
