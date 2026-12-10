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
    notifications = []
    monkeypatch.setattr(main, "deliver_notification", lambda payload: notifications.append(payload))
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
            "work_arrangement": "Hybrid", "employment_type": "W2 Only",
            "work_authorization": "Must be eligible to work on W2", "experience": "5+ Years",
        })
        assert job.status_code == 201
        job_id = job.json()["id"]
        assert job.json()["version"] == 1
        first_versions = client.get(
            f"/api/v1/recruitment/recruiter/jobs/{job_id}/versions", headers=headers
        )
        assert first_versions.status_code == 200
        assert [item["version_number"] for item in first_versions.json()] == [1]
        assert first_versions.json()[0]["experience"] == "5+ Years"
        assert first_versions.json()[0]["work_arrangement"] == "Hybrid"

        update = client.put(
            f"/api/v1/recruitment/jobs/{job_id}", headers=headers, json={
                "title": "Senior Python API Engineer",
                "location": "Texas",
                "description": "Build and maintain secure Python APIs and production services.",
                "skills": ["Python", "FastAPI", "PostgreSQL", "Java"],
                "work_arrangement": "Onsite", "employment_type": "W2 Only",
                "work_authorization": "Must be eligible to work on W2", "experience": "8–10 Years",
            },
        )
        assert update.status_code == 200, update.text
        assert update.json()["version"] == 2
        versions = client.get(
            f"/api/v1/recruitment/recruiter/jobs/{job_id}/versions", headers=headers
        )
        assert [item["version_number"] for item in versions.json()] == [2, 1]
        assert versions.json()[0]["experience"] == "8–10 Years"
        assert versions.json()[1]["experience"] == "5+ Years"

        duplicate = client.post(
            f"/api/v1/recruitment/jobs/{job_id}/duplicate", headers=headers
        )
        assert duplicate.status_code == 201, duplicate.text
        duplicate_id = duplicate.json()["id"]
        assert duplicate.json()["status"] == "draft"
        paused = client.post(
            f"/api/v1/recruitment/jobs/{duplicate_id}/lifecycle",
            headers=headers, data={"status": "paused"},
        )
        assert paused.status_code == 200
        assert paused.json()["status"] == "paused"

        assert client.post(f"/api/v1/recruitment/jobs/{job_id}/publish", headers=headers).status_code == 200
        assert len(client.get("/api/v1/recruitment/jobs").json()) == 1
        public_job = client.get("/api/v1/recruitment/jobs").json()[0]
        assert public_job["work_arrangement"] == "Onsite"
        assert public_job["employment_type"] == "W2 Only"
        assert public_job["experience"] == "8–10 Years"

        profile = client.post("/api/enquiries", data={
            "name": "Website Candidate", "email": "profile@example.com",
            "phone": "5550101", "skills": "Python, FastAPI",
            "experience": "4 years", "location": "Texas", "consent": "true",
        }, files={"resume": ("profile.docx", _resume_bytes(),
                             "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
        assert profile.status_code == 201, profile.text
        listed_profiles = client.get("/api/v1/recruitment/recruiter/profiles", headers=headers)
        assert listed_profiles.status_code == 200
        assert any(item["email"] == "profile@example.com" for item in listed_profiles.json())
        profile_id = next(item["id"] for item in listed_profiles.json() if item["email"] == "profile@example.com")
        profile_detail = client.get(f"/api/v1/recruitment/recruiter/profiles/{profile_id}", headers=headers)
        assert profile_detail.status_code == 200
        assert profile_detail.json()["skills"] == "Python, FastAPI"
        profile_resume = client.get(f"/api/v1/recruitment/recruiter/profiles/{profile_id}/resume", headers=headers)
        assert profile_resume.status_code == 200

        response = client.post(
            f"/api/v1/recruitment/jobs/{job_id}/applications",
            data={"name": "Synthetic Candidate", "email": "candidate@example.com", "phone": "5550100", "consent": "true"},
            files={"resume": ("synthetic.docx", _resume_bytes(),
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert response.status_code == 201, response.text
        assert any(item.get("application_id") for item in notifications)
        application_notice = next(item for item in notifications if item.get("application_id"))
        assert application_notice["job_title"] == "Senior Python API Engineer"
        assert "Python" in application_notice["matching_skills"]
        assert "Java" in application_notice["missing_skills"]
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
