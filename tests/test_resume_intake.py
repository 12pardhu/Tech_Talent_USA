import asyncio
import io
import json
import zipfile
from pathlib import Path

import pytest
from docx import Document
from fastapi import HTTPException
from starlette.datastructures import UploadFile
from starlette.requests import Request


@pytest.fixture
def recruitment_module(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(tmp_path / "resume-intake.sqlite3"))
    monkeypatch.delenv("RECRUITMENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "test-pepper-value-that-is-at-least-32-characters")
    import recruitment
    import importlib
    recruitment = importlib.reload(recruitment)
    recruitment.init_recruitment_store()
    with recruitment.connect() as conn:
        cur = conn.execute(
            "INSERT INTO recruiters(email,password_hash,role,created_at) VALUES(?,?,?,?) RETURNING id",
            ("owner@example.com", recruitment.hash_secret("long-test-password"), "admin", recruitment.now_iso()),
        )
        owner_id = cur.fetchone()["id"]
        cur = conn.execute(
            """INSERT INTO jobs(title,location,description,skills,status,created_by,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?) RETURNING id""",
            ("Python Engineer", "Texas", "Build and maintain Python services and APIs.",
             json.dumps(["Python", "FastAPI"]), "published", owner_id,
             recruitment.now_iso(), recruitment.now_iso()),
        )
        job_id = cur.fetchone()["id"]
    recruitment.APPLICATION_ATTEMPTS.clear()
    return recruitment, job_id


def _request():
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 12345)})


def _docx_bytes():
    document = Document()
    document.add_paragraph("Python engineer with FastAPI and PostgreSQL experience.")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def test_candidate_resume_application_is_saved_and_report_token_works(recruitment_module):
    recruitment, job_id = recruitment_module
    upload = UploadFile(filename="candidate-resume.docx", file=io.BytesIO(_docx_bytes()))
    result = asyncio.run(recruitment.apply_to_job(
        _request(), job_id, "Candidate Name", "candidate@example.com", "+1 555 0100",
        True, "", upload,
    ))
    assert result["success"] is True
    assert result["application_id"] > 0
    with recruitment.connect() as conn:
        row = conn.execute(
            "SELECT job_id,name,email,resume_name,resume_sha256,resume_text,status FROM applications WHERE id=?",
            (result["application_id"],),
        ).fetchone()
    assert row["job_id"] == job_id
    assert row["email"] == "candidate@example.com"
    assert row["resume_name"] == "candidate-resume.docx"
    assert len(row["resume_sha256"]) == 64
    assert "FastAPI" in row["resume_text"]
    assert row["status"] == "analyzed"
    report = recruitment.candidate_report(result["report_token"])
    assert report["candidate_name"] == "Candidate Name"
    assert report["match_score"] == 100


def test_candidate_resume_rejects_invalid_email_before_database_write(recruitment_module):
    recruitment, job_id = recruitment_module
    upload = UploadFile(filename="candidate-resume.docx", file=io.BytesIO(_docx_bytes()))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(recruitment.apply_to_job(
            _request(), job_id, "Candidate Name", "not-an-email", "", True, "", upload,
        ))
    assert exc.value.status_code == 422
    with recruitment.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0


def test_candidate_resume_rejects_malformed_docx(recruitment_module):
    recruitment, job_id = recruitment_module
    upload = UploadFile(filename="broken.docx", file=io.BytesIO(b"PK\x03\x04not-a-real-docx"))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(recruitment.apply_to_job(
            _request(), job_id, "Candidate Name", "candidate@example.com", "", True, "", upload,
        ))
    assert exc.value.status_code == 400
    with recruitment.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0


def test_candidate_resume_rejects_missing_consent(recruitment_module):
    recruitment, job_id = recruitment_module
    upload = UploadFile(filename="candidate-resume.docx", file=io.BytesIO(_docx_bytes()))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(recruitment.apply_to_job(
            _request(), job_id, "Candidate Name", "candidate@example.com", "", False, "", upload,
        ))
    assert exc.value.status_code == 422


@pytest.mark.parametrize("status", [
    "received", "under_review", "shortlisted", "rejected", "contacted",
    "interview", "on_hold", "hired",
])
def test_recruiter_review_statuses_are_supported(status):
    from recruitment import ApplicationStatusUpdate
    assert ApplicationStatusUpdate(status=status).status == status


def test_unknown_recruiter_review_status_is_rejected():
    from pydantic import ValidationError
    from recruitment import ApplicationStatusUpdate
    with pytest.raises(ValidationError):
        ApplicationStatusUpdate(status="auto_reject")
