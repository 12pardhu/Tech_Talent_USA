import io

from fastapi.testclient import TestClient


def _pdf_bytes():
    return b"%PDF-1.4\n% synthetic candidate resume\n"


def test_candidate_profiles_are_private_and_recruiter_downloadable(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(main, "process_outbox_event", lambda outbox_id: True)
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(main, "POOL", None)
    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setattr(recruitment, "TOKEN_PEPPER", "profile-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_SETUP_KEY", "profile-test-setup-key-0123456789")
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "profile-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RATE_LIMIT_PEPPER", "profile-test-rate-limit-pepper-0123456789")

    with TestClient(main.app, base_url="https://techtalentusa.com",
                    headers={"Origin": "https://techtalentusa.com"}) as client:
        assert client.get("/api/v1/recruitment/recruiter/profiles").status_code == 401

        setup = client.post("/api/v1/recruitment/setup", json={
            "email": "recruiter@example.test",
            "password": "Synthetic-Test-Password-123!",
            "setup_key": "profile-test-setup-key-0123456789",
        })
        assert setup.status_code == 200, setup.text
        login = client.post("/api/v1/recruitment/login", json={
            "email": "recruiter@example.test",
            "password": "Synthetic-Test-Password-123!",
        })
        assert login.status_code == 200, login.text

        submission = client.post("/api/enquiries", data={
            "name": "Synthetic Profile Candidate",
            "email": "profile-candidate@example.test",
            "phone": "5550101",
            "whatsapp_number": "5550102",
            "experience": "4 years",
            "location": "Texas",
            "skills": "Python, FastAPI, PostgreSQL",
            "message": "Synthetic QA submission only",
            "consent": "true",
        }, files={"resume": ("synthetic.pdf", _pdf_bytes(), "application/pdf")})
        assert submission.status_code == 201, submission.text
        profile_id = submission.json()["enquiry_id"]

        listed = client.get("/api/v1/recruitment/recruiter/profiles")
        assert listed.status_code == 200, listed.text
        profile = next(item for item in listed.json() if item["id"] == profile_id)
        assert profile["name"] == "Synthetic Profile Candidate"
        assert profile["has_resume"] is True
        assert "resume_data" not in profile

        detail = client.get(f"/api/v1/recruitment/recruiter/profiles/{profile_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["skills"] == "Python, FastAPI, PostgreSQL"
        assert "resume_data" not in detail.json()

        resume = client.get(f"/api/v1/recruitment/recruiter/profiles/{profile_id}/resume")
        assert resume.status_code == 200
        assert resume.content == _pdf_bytes()
        assert "private" in resume.headers["cache-control"]
        assert "no-store" in resume.headers["cache-control"]
        assert "application/pdf" in resume.headers["content-type"]


def test_candidate_profiles_workspace_has_private_profile_tab():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    html = (root / "static" / "recruiter.html").read_text(encoding="utf-8")
    script = (root / "static" / "profiles.js").read_text(encoding="utf-8")
    assert 'data-tab="profiles"' in html
    assert 'id="profilelist"' in html
    assert "/static/profiles.js" in html
    assert "/recruiter/profiles" in script
    assert "credentials:\"same-origin\"" in script


def test_job_linked_profile_skips_duplicate_generic_notifications(tmp_path, monkeypatch):
    import sqlite3
    import main
    import recruitment

    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(main, "POOL", None)
    db_path = tmp_path / "enquiries.sqlite3"
    monkeypatch.setattr(main, "SQLITE_PATH", str(db_path))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setattr(recruitment, "TOKEN_PEPPER", "profile-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_SETUP_KEY", "profile-test-setup-key-0123456789")
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "profile-test-token-pepper-0123456789abcdef")
    monkeypatch.setenv("RATE_LIMIT_PEPPER", "profile-test-rate-limit-pepper-0123456789")

    with TestClient(main.app, base_url="https://techtalentusa.com",
                    headers={"Origin": "https://techtalentusa.com"}) as client:
        assert client.post("/api/v1/recruitment/setup", json={
            "email": "recruiter@example.test",
            "password": "Synthetic-Test-Password-123!",
            "setup_key": "profile-test-setup-key-0123456789",
        }).status_code == 200
        assert client.post("/api/v1/recruitment/login", json={
            "email": "recruiter@example.test",
            "password": "Synthetic-Test-Password-123!",
        }).status_code == 200

        job = client.post("/api/v1/recruitment/jobs", json={
            "title": "Synthetic Python Engineer",
            "location": "Texas",
            "description": "Build Python APIs using FastAPI and PostgreSQL in production.",
            "skills": ["Python", "FastAPI", "PostgreSQL"],
            "work_arrangement": "Hybrid",
            "employment_type": "W2 Only",
            "work_authorization": "W2 eligible",
            "experience": "4+ Years",
        })
        assert job.status_code == 201, job.text
        job_id = job.json()["id"]
        assert client.post(f"/api/v1/recruitment/jobs/{job_id}/publish").status_code == 200

        profile = client.post("/api/enquiries", data={
            "name": "Synthetic Job Candidate",
            "email": "job-candidate@example.test",
            "phone": "5550103",
            "skills": "Python, FastAPI",
            "consent": "true",
            "match_job_id": str(job_id),
        }, files={"resume": ("synthetic.pdf", _pdf_bytes(), "application/pdf")})
        assert profile.status_code == 201, profile.text
        with sqlite3.connect(db_path) as conn:
            queued = conn.execute(
                "SELECT COUNT(*) FROM notification_outbox WHERE enquiry_id=?",
                (profile.json()["enquiry_id"],),
            ).fetchone()[0]
        assert queued == 0

        invalid = client.post("/api/enquiries", data={
            "name": "Synthetic Invalid Job Candidate",
            "email": "invalid-job@example.test",
            "phone": "5550104",
            "skills": "Python",
            "consent": "true",
            "match_job_id": "999999",
        }, files={"resume": ("synthetic.pdf", _pdf_bytes(), "application/pdf")})
        assert invalid.status_code == 422


def _docx_bytes():
    from docx import Document

    stream = io.BytesIO()
    document = Document()
    document.add_paragraph("Synthetic candidate resume for upload validation.")
    document.save(stream)
    return stream.getvalue()


def test_public_profile_validates_docx_archive_before_storage(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(main, "process_outbox_event", lambda outbox_id: True)
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(main, "POOL", None)
    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setenv("RATE_LIMIT_PEPPER", "profile-test-rate-limit-pepper-0123456789")

    with TestClient(main.app, base_url="https://techtalentusa.com") as client:
        fields = {
            "name": "Synthetic DOCX Candidate",
            "email": "docx-candidate@example.test",
            "phone": "5550110",
            "skills": "Python, DOCX validation",
            "consent": "true",
        }
        malformed = client.post(
            "/api/enquiries", data=fields,
            files={"resume": ("broken.docx", b"PK\\x03\\x04not-a-valid-zip-package",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert malformed.status_code == 400
        assert "invalid" in malformed.json()["detail"].lower()

        valid = client.post(
            "/api/enquiries", data=fields,
            files={"resume": ("candidate.docx", _docx_bytes(),
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert valid.status_code == 201, valid.text
