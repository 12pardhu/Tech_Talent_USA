import io

from docx import Document
from openpyxl import load_workbook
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
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "api-test-pepper-value-0123456789abcdef012345")
    monkeypatch.setenv("RECRUITMENT_STAGING_MODE", "true")

    with TestClient(main.app, base_url="https://techtalentusa.com",
                    headers={"Origin": "https://techtalentusa.com"}) as client:
        setup = client.post("/api/v1/recruitment/setup", json={
            "email": "qa@example.com",
            "password": "Secure-Test-Password-123!",
            "setup_key": "setup-test-key-value-0123456789",
        })
        assert setup.status_code == 200

        # Legacy bearer tokens and pre-rotation cookies must no longer authenticate.
        assert client.get(
            "/api/v1/recruitment/recruiter/me",
            headers={"Authorization": "Bearer legacy-session-token"},
        ).status_code == 401
        assert client.get(
            "/api/v1/recruitment/recruiter/me",
            headers={"Cookie": "ttusa_recruiter_session=legacy-session-token"},
        ).status_code == 401

        # Unauthenticated calls must fail before recruiter login.
        assert client.post(
            "/api/v1/recruitment/jobs/parse",
            files={"jd_file": ("not-a-jd.txt", b"plain text", "text/plain")},
        ).status_code == 401

        login = client.post("/api/v1/recruitment/login", json={
            "email": "qa@example.com",
            "password": "Secure-Test-Password-123!",
        })
        assert login.status_code == 200
        assert "access_token" not in login.json()
        cookie = login.headers.get("set-cookie", "").lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
        headers = {}

        parsed_jd = client.post(
            "/api/v1/recruitment/jobs/parse", headers=headers,
            files={"jd_file": ("python-role.docx", _jd_bytes(),
                               "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert parsed_jd.status_code == 200, parsed_jd.text
        assert "FastAPI" in parsed_jd.json()["extracted_text"]
        assert "FastAPI" in parsed_jd.json()["suggested_skills"]

        # Resume Intelligence must use the same HttpOnly cookie session as the workspace.
        resume_file = ("candidate.docx", _resume_bytes(),
                       "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        jd_data = {"jd_text": "Python engineer building FastAPI services and PostgreSQL applications.",
                   "required_skills": "Python, FastAPI, PostgreSQL"}
        analysis = client.post(
            "/api/v1/recruitment/resume-intelligence/analyze",
            data=jd_data, files={"resume_file": resume_file},
        )
        assert analysis.status_code == 200, analysis.text
        assert analysis.json()["skills"]

        draft = client.post(
            "/api/v1/recruitment/resume-intelligence/draft",
            data={**jd_data, "draft_text": "Senior Python engineer with FastAPI and PostgreSQL experience."},
            files={"resume_file": ("candidate.docx", _resume_bytes(),
                                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert draft.status_code == 200, draft.text
        assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in draft.headers["content-type"]
        assert draft.content[:2] == b"PK"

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

        import re
        import recruitment_notifications
        sent_messages = []
        monkeypatch.setattr(
            recruitment_notifications, "_send_resend_email",
            lambda body, idempotency_key: sent_messages.append(body) or (True, "synthetic-provider-id", None),
        )
        response = client.post(
            f"/api/v1/recruitment/jobs/{job_id}/applications",
            data={"name": "Synthetic Candidate", "email": "candidate@example.com", "phone": "5550100", "consent": "true"},
            files={"resume": ("synthetic.docx", _resume_bytes(),
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert response.status_code == 201, response.text
        duplicate_response = client.post(
            f"/api/v1/recruitment/jobs/{job_id}/applications",
            data={"name": "Synthetic Candidate", "email": "candidate@example.com", "phone": "5550100", "consent": "true"},
            files={"resume": ("synthetic.docx", _resume_bytes(),
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert duplicate_response.status_code == 409, duplicate_response.text
        assert "already submitted" in duplicate_response.json()["detail"].lower()
        report_token = response.json()["report_token"]
        assert response.json()["followup_email_sent"] is False
        assert response.json()["notifications_queued"] is True
        assert recruitment_notifications.dispatch_pending_application_notifications() == 2
        candidate_email = next(message for message in sent_messages if message["to"] == ["candidate@example.com"])
        token_match = re.search(r"token=([A-Za-z0-9_-]+)", candidate_email["text"])
        assert token_match, "worker should generate a secure follow-up token when sending"
        followup_token = token_match.group(1)
        followup = client.post(
            "/api/v1/recruitment/candidate-followup/" + followup_token,
            data={"candidate_name":"Synthetic Candidate","contact":"5550100",
                  "whatsapp_number":"5550101","email":"candidate@example.com",
                  "technology":"Python, FastAPI","linkedin":"https://linkedin.com/in/synthetic",
                  "dob":"01/01/2000","current_location":"Texas","current_visa":"F-1 OPT",
                  "us_entry_date":"01/01/2024","entry_visa":"F-1","consent":"true"},
            files={"updated_resume":("updated.docx",_resume_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert followup.status_code == 200, followup.text
        workbook_response = client.get(
            f"/api/v1/recruitment/recruiter/applications/export.xlsx?job_id={job_id}",
            headers=headers,
        )
        assert workbook_response.status_code == 200, workbook_response.text
        workbook = load_workbook(io.BytesIO(workbook_response.content), read_only=True)
        assert set(workbook.sheetnames) == {"Applicants","Candidate Details","Job Requirements"}
        assert workbook["Applicants"].max_row == 2
        assert workbook["Candidate Details"].max_row == 2
        assert workbook["Job Requirements"].max_row == 2
        assert workbook["Candidate Details"]["F2"].value == "Python, FastAPI"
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


def test_bounded_email_validator_accepts_and_rejects_shapes():
    from email_validation import is_valid_email_address

    assert is_valid_email_address("candidate@example.com")
    assert is_valid_email_address("first.last+tag@example.co.in")
    assert not is_valid_email_address("candidate@@example.com")
    assert not is_valid_email_address("candidate@example")
    assert not is_valid_email_address("candidate @example.com")
    assert not is_valid_email_address("a" * 255 + "@example.com")
