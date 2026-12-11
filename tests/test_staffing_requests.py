import sqlite3

from fastapi.testclient import TestClient


def _pdf_bytes():
    return b"%PDF-1.4\n% synthetic job description\n"


def test_staffing_request_is_persisted_not_public_and_recruiter_can_review(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(main, "process_outbox_event", lambda outbox_id: True)
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(main, "POOL", None)
    db_path = tmp_path / "enquiries.sqlite3"
    monkeypatch.setattr(main, "SQLITE_PATH", str(db_path))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    recruiter_db = tmp_path / "recruitment.sqlite3"
    monkeypatch.setattr(recruitment, "DB_PATH", str(recruiter_db))
    monkeypatch.setattr(recruitment, "TOKEN_PEPPER", "staffing-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_SETUP_KEY", "staffing-test-setup-key-0123456789")
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "staffing-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RATE_LIMIT_PEPPER", "staffing-test-rate-limit-pepper-0123456789")

    with TestClient(main.app, base_url="https://techtalentusa.com",
                    headers={"Origin": "https://techtalentusa.com"}) as client:
        assert client.get("/api/v1/recruitment/recruiter/staffing-requests").status_code == 401

        response = client.post("/api/staffing-requests", data={
            "company": "Synthetic Example Corp",
            "contact": "Synthetic Hiring Manager",
            "email": "hiring@example.test",
            "phone": "5550201",
            "job_title": "Senior Python Engineer",
            "skills": "Python, FastAPI, PostgreSQL, AWS",
            "experience": "5+ years",
            "location": "Dallas, TX",
            "positions": "2",
            "work_arrangement": "Hybrid",
            "employment_type": "Contract",
            "message": "Synthetic staging request only.",
            "consent": "true",
        }, files={"jd_file": ("synthetic-jd.pdf", _pdf_bytes(), "application/pdf")})
        assert response.status_code == 201, response.text
        request_id = response.json()["request_id"]

        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                """SELECT enquiry_type,company,contact,email,job_title,positions,
                          work_arrangement,employment_type,jd_filename,jd_data
                   FROM enquiries WHERE id=?""",
                (request_id,),
            ).fetchone()
            events = conn.execute(
                "SELECT event_type FROM notification_outbox WHERE enquiry_id=? ORDER BY event_type",
                (request_id,),
            ).fetchall()
        assert row[:9] == (
            "staffing_request", "Synthetic Example Corp", "Synthetic Hiring Manager",
            "hiring@example.test", "Senior Python Engineer", 2, "Hybrid", "Contract",
            "synthetic-jd.pdf",
        )
        assert row[9] == _pdf_bytes()
        assert [event[0] for event in events] == ["client_ack", "staffing_request_alert"]

        assert client.post("/api/v1/recruitment/setup", json={
            "email": "recruiter@example.test",
            "password": "Synthetic-Test-Password-123!",
            "setup_key": "staffing-test-setup-key-0123456789",
        }).status_code == 200
        login = client.post("/api/v1/recruitment/login", json={
            "email": "recruiter@example.test",
            "password": "Synthetic-Test-Password-123!",
        })
        assert login.status_code == 200, login.text

        listed = client.get("/api/v1/recruitment/recruiter/staffing-requests")
        assert listed.status_code == 200, listed.text
        item = next(value for value in listed.json() if value["id"] == request_id)
        assert item["company"] == "Synthetic Example Corp"
        assert item["has_jd"] is True
        assert "jd_data" not in item

        detail = client.get(f"/api/v1/recruitment/recruiter/staffing-requests/{request_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["skills"] == "Python, FastAPI, PostgreSQL, AWS"
        assert detail.json()["staffing_status"] == "new"
        assert "jd_data" not in detail.json()

        updated = client.patch(
            f"/api/v1/recruitment/recruiter/staffing-requests/{request_id}/status",
            json={"status": "reviewing", "internal_notes": "Synthetic QA review note."},
        )
        assert updated.status_code == 200, updated.text
        refreshed = client.get(f"/api/v1/recruitment/recruiter/staffing-requests/{request_id}")
        assert refreshed.json()["staffing_status"] == "reviewing"
        assert refreshed.json()["staffing_internal_notes"] == "Synthetic QA review note."

        invalid_status = client.patch(
            f"/api/v1/recruitment/recruiter/staffing-requests/{request_id}/status",
            json={"status": "delete_all", "internal_notes": ""},
        )
        assert invalid_status.status_code == 422

        download = client.get(f"/api/v1/recruitment/recruiter/staffing-requests/{request_id}/jd")
        assert download.status_code == 200
        assert download.content == _pdf_bytes()
        assert "private" in download.headers["cache-control"]
        assert "no-store" in download.headers["cache-control"]

        # Client staffing requests must never appear in the candidate profile inbox.
        profiles = client.get("/api/v1/recruitment/recruiter/profiles")
        assert profiles.status_code == 200
        assert all(item["id"] != request_id for item in profiles.json())


def test_staffing_request_rejects_invalid_jd_and_requires_consent(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(main, "POOL", None)
    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "staffing-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RATE_LIMIT_PEPPER", "staffing-test-rate-limit-pepper-0123456789")

    with TestClient(main.app, base_url="https://techtalentusa.com",
                    headers={"Origin": "https://techtalentusa.com"}) as client:
        base = {
            "company": "Synthetic Example Corp",
            "contact": "Synthetic Hiring Manager",
            "email": "hiring@example.test",
            "phone": "5550201",
            "job_title": "Senior Python Engineer",
            "skills": "Python, FastAPI",
            "location": "Dallas, TX",
            "positions": "1",
        }
        no_consent = client.post("/api/staffing-requests", data=base)
        assert no_consent.status_code == 422
        invalid_file = client.post(
            "/api/staffing-requests",
            data={**base, "consent": "true"},
            files={"jd_file": ("malware.exe", b"not a pdf", "application/octet-stream")},
        )
        assert invalid_file.status_code == 400


def test_staffing_notification_payloads_are_private_and_escaped(monkeypatch):
    from notifications import _build_email

    monkeypatch.setenv("CONTACT_EMAIL", "rakeshmanda888@gmail.com")
    monkeypatch.setenv("INTERNAL_NOTIFICATION_EMAIL", "internal-only@example.test")
    enquiry = {
        "company": "<Example Corp>",
        "contact": "A&B Hiring",
        "email": "hiring@example.test",
        "phone": "5550201",
        "job_title": "Python Engineer",
        "positions": 2,
        "work_arrangement": "Hybrid",
        "employment_type": "Contract",
        "experience": "5+ years",
        "location": "Dallas, TX",
        "skills": "Python, FastAPI",
        "jd_filename": "role.pdf",
        "message": "<script>alert(1)</script>",
    }
    alert = _build_email(enquiry, "staffing_request_alert")
    assert "internal-only@example.test" in alert["to"]
    assert "Python Engineer" in alert["subject"]
    assert "&lt;Example Corp&gt;" in alert["html"]
    assert "<script>" not in alert["html"]
    assert "role.pdf" in alert["text"]

    acknowledgement = _build_email(enquiry, "client_ack")
    assert acknowledgement["to"] == ["hiring@example.test"]
    assert "internal-only@example.test" not in acknowledgement["to"]
    assert "staffing request" in acknowledgement["subject"].lower()


def test_staffing_request_ui_is_linked_and_recruiter_tab_is_present():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    public_page = (root / "static" / "staffing-request.html").read_text(encoding="utf-8")
    public_script = (root / "static" / "staffing-request.js").read_text(encoding="utf-8")
    recruiter_page = (root / "static" / "recruiter.html").read_text(encoding="utf-8")
    recruiter_script = (root / "static" / "staffing-requests.js").read_text(encoding="utf-8")
    how_we_work = (root / "static" / "how-we-work.html").read_text(encoding="utf-8")

    assert 'id="staffing-request-form"' in public_page
    assert 'name="jd_file"' in public_page
    assert "/api/staffing-requests" in public_script
    assert 'data-tab="staffing-requests"' in recruiter_page
    assert "/static/staffing-requests.js" in recruiter_page
    assert "/recruiter/staffing-requests" in recruiter_script
    assert "/staffing-request" in how_we_work


def test_existing_enquiries_database_migrates_additively_for_staffing_requests(tmp_path, monkeypatch):
    import sqlite3
    import main

    db_path = tmp_path / "legacy-enquiries.sqlite3"
    monkeypatch.setattr(main, "SQLITE_PATH", str(db_path))
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TABLE enquiries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL, contact TEXT NOT NULL, email TEXT NOT NULL,
                phone TEXT NOT NULL, job_title TEXT NOT NULL, skills TEXT NOT NULL,
                experience TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
                positions INTEGER NOT NULL, message TEXT NOT NULL DEFAULT '',
                consent INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """INSERT INTO enquiries(company,contact,email,phone,job_title,skills,positions)
               VALUES('Candidate profile','Legacy Candidate','legacy@example.test','5550202',
                      'Candidate registration','Python',1)"""
        )

    main.init_sqlite()
    with sqlite3.connect(db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(enquiries)")}
        row = conn.execute(
            "SELECT enquiry_type,staffing_status,staffing_internal_notes FROM enquiries WHERE id=1"
        ).fetchone()
    assert {
        "enquiry_type", "work_arrangement", "employment_type", "jd_filename",
        "jd_content_type", "jd_data", "staffing_status", "staffing_internal_notes",
        "staffing_updated_at",
    }.issubset(columns)
    assert row == ("candidate_profile", "new", "")
