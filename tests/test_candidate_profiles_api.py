import io

from fastapi.testclient import TestClient


def _pdf_bytes():
    return b"%PDF-1.4\n% synthetic candidate resume\n"


def test_candidate_profiles_are_private_and_recruiter_downloadable(tmp_path, monkeypatch):
    import main
    import recruitment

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
        assert resume.headers["cache-control"] == "private, no-store"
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
