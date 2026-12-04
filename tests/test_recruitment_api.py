import io

from docx import Document
from fastapi.testclient import TestClient


def _resume_bytes():
    stream = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Senior Python engineer with FastAPI and PostgreSQL experience.")
    doc.save(stream)
    return stream.getvalue()


def _jd_bytes():
    stream = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Python API Engineer")
    doc.add_paragraph("Build and maintain scalable Python APIs using FastAPI and PostgreSQL.")
    doc.save(stream)
    return stream.getvalue()


def test_end_to_end_recruiter_job_application_and_private_report(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setattr(recruitment, "TOKEN_PEPPER", "api-test-pepper-value-0123456789abcdef012345")
    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setenv("RECRUITMENT_SETUP_KEY", "setup-test-key-value-0123456789")
    monkeypatch.setenv("RECRUITMENT_STAGING_MODE", "true")

    with TestClient(main.app) as client:
        setup = client.post("/api/v1/recruitment/setup", json={
            "email": "qa@example.com",
            "password": "Secure-Test-Password-123!",
            "setup_key": "setup-test-key-value-0123456789",
        })
        assert setup.status_code == 200

        login = client.post("/api/v1/recruitment/login", json={
            "email": "qa@example.com",
            "password": "Secure-Test-Password-123!",
        })
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}

        parsed_jd = client.post(
            "/api/v1/recruitment/jobs/parse", headers=headers,
            files={"jd_file": ("python-role.docx", _jd_bytes(),
                               "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert parsed_jd.status_code == 200, parsed_jd.text
        assert "FastAPI" in parsed_jd.json()["extracted_text"]
        assert "FastAPI" in parsed_jd.json()["suggested_skills"]
        assert client.post(
            "/api/v1/recruitment/jobs/parse",
            files={"jd_file": ("not-a-jd.txt", b"plain text", "text/plain")},
        ).status_code == 401

        job = client.post("/api/v1/recruitment/jobs", headers=headers, json={
            "title": "Python API Engineer",
            "location": "Texas",
            "description": "Build and maintain Python APIs and production services.",
            "skills": ["Python", "FastAPI", "PostgreSQL", "Java"],
        })
        assert job.status_code == 201
        job_id = job.json()["id"]
        assert client.post(f"/api/v1/recruitment/jobs/{job_id}/publish", headers=headers).status_code == 200
        assert len(client.get("/api/v1/recruitment/jobs").json()) == 1

        response = client.post(
            f"/api/v1/recruitment/jobs/{job_id}/applications",
            data={"name": "Synthetic Candidate", "email": "candidate@example.com", "phone": "5550100", "consent": "true"},
            files={"resume": ("synthetic.docx", _resume_bytes(),
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert response.status_code == 201, response.text
        report_token = response.json()["report_token"]
        report = client.get("/api/v1/recruitment/candidate-report/" + report_token)
        assert report.status_code == 200
        assert report.json()["match_score"] is not None
        assert "Java" in [x["skill"] for x in report.json()["matching_details"]["skills"]]

        applications = client.get("/api/v1/recruitment/recruiter/applications", headers=headers)
        assert applications.status_code == 200
        app_id = applications.json()[0]["id"]
        detail = client.get(f"/api/v1/recruitment/recruiter/applications/{app_id}", headers=headers)
        assert detail.status_code == 200
        status = client.patch(
            f"/api/v1/recruitment/recruiter/applications/{app_id}/status",
            headers=headers, json={"status": "reviewed"},
        )
        assert status.status_code == 200
        assert status.json()["status"] == "reviewed"

        revoke = client.post(
            f"/api/v1/recruitment/recruiter/applications/{app_id}/report/revoke",
            headers=headers,
        )
        assert revoke.status_code == 200
        assert client.get("/api/v1/recruitment/candidate-report/" + report_token).status_code == 404


def test_recruiter_endpoints_require_authentication():
    import main
    with TestClient(main.app) as client:
        assert client.get("/api/v1/recruitment/recruiter/applications").status_code == 401
