"""Isolated recruitment feature API.

Development-only SQLite store is separate from the existing enquiries database.
Set RECRUITMENT_DATABASE_PATH locally. Production staging must use a dedicated
RECRUITMENT_DATABASE_URL adapter and private object storage before real data.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import socket
import sqlite3
import time
from urllib.parse import urlsplit
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Request
from pydantic import BaseModel, Field
from email_validation import is_valid_email_address

router = APIRouter(prefix="/api/v1/recruitment", tags=["recruitment"])
DB_PATH = os.getenv("RECRUITMENT_DATABASE_PATH", str(Path(__file__).resolve().parent / "recruitment_dev.sqlite3"))
MAX_RESUME_BYTES = 5 * 1024 * 1024
REPORT_TTL_HOURS = 72
TOKEN_PEPPER = os.getenv("RECRUITMENT_TOKEN_PEPPER")
SCHEMA = """
CREATE TABLE IF NOT EXISTS recruiters (
 id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'recruiter',
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recruiter_sessions (
 token_hash TEXT PRIMARY KEY, recruiter_id INTEGER NOT NULL REFERENCES recruiters(id),
 expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
 description TEXT NOT NULL, skills TEXT NOT NULL, work_arrangement TEXT NOT NULL DEFAULT '', employment_type TEXT NOT NULL DEFAULT '',
 work_authorization TEXT NOT NULL DEFAULT '', experience TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'draft',
 created_by INTEGER NOT NULL REFERENCES recruiters(id), created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_versions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id),
 version_number INTEGER NOT NULL, title TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
 description TEXT NOT NULL, skills TEXT NOT NULL, work_arrangement TEXT NOT NULL DEFAULT '', employment_type TEXT NOT NULL DEFAULT '',
 work_authorization TEXT NOT NULL DEFAULT '', experience TEXT NOT NULL DEFAULT '', created_by INTEGER NOT NULL REFERENCES recruiters(id),
 created_at TEXT NOT NULL, UNIQUE(job_id, version_number)
);
CREATE TABLE IF NOT EXISTS applications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id),
 name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
 resume_name TEXT NOT NULL, resume_bytes BLOB NOT NULL, resume_sha256 TEXT NOT NULL,
 consent_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'received',
 resume_text TEXT NOT NULL DEFAULT '', match_score INTEGER, match_details TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_recruitment_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_recruitment_applications_job ON applications(job_id, created_at);
CREATE TABLE IF NOT EXISTS recruitment_notification_outbox (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
 event_type TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending',
 attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 locked_at TEXT,
 last_error_code TEXT,
 provider_message_id TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 sent_at TEXT,
 UNIQUE(application_id,event_type)
);
CREATE INDEX IF NOT EXISTS idx_recruitment_notification_due
 ON recruitment_notification_outbox(status,next_attempt_at);
CREATE TABLE IF NOT EXISTS candidate_report_tokens (
 token_hash TEXT PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id),
 expires_at TEXT NOT NULL, revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS candidate_followup_tokens (
 token_hash TEXT PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id),
 expires_at TEXT NOT NULL, submitted_at TEXT
);
CREATE TABLE IF NOT EXISTS candidate_details (
 id INTEGER PRIMARY KEY AUTOINCREMENT, application_id INTEGER NOT NULL UNIQUE REFERENCES applications(id),
 candidate_name TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', whatsapp_number TEXT NOT NULL DEFAULT '',
 email TEXT NOT NULL, technology TEXT NOT NULL DEFAULT '', linkedin TEXT NOT NULL DEFAULT '',
 dob TEXT NOT NULL DEFAULT '', current_location TEXT NOT NULL DEFAULT '', current_visa TEXT NOT NULL DEFAULT '',
 us_entry_date TEXT NOT NULL DEFAULT '', entry_visa TEXT NOT NULL DEFAULT '',
 updated_resume_name TEXT NOT NULL, updated_resume_bytes BLOB NOT NULL, consent_at TEXT NOT NULL, submitted_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recruitment_audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, recruiter_id INTEGER, action TEXT NOT NULL,
 target_type TEXT NOT NULL, target_id INTEGER, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS data_retention_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 executed_at TEXT NOT NULL,
 cutoff_at TEXT NOT NULL,
 retention_days INTEGER NOT NULL,
 applications_deleted INTEGER NOT NULL,
 candidate_details_deleted INTEGER NOT NULL,
 report_tokens_deleted INTEGER NOT NULL,
 followup_tokens_deleted INTEGER NOT NULL,
 mode TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS request_rate_limits (
 bucket_key TEXT NOT NULL,
 action TEXT NOT NULL,
 window_start BIGINT NOT NULL,
 attempts INTEGER NOT NULL,
 PRIMARY KEY (bucket_key, action)
);
CREATE INDEX IF NOT EXISTS idx_recruitment_rate_limits_window ON request_rate_limits (window_start);
"""

RECRUITMENT_DATABASE_URL = os.getenv("RECRUITMENT_DATABASE_URL")

logger = logging.getLogger("tech_talent_usa.recruitment")

class HybridRow(dict):
    """Mapping row that also supports SQLite-style integer indexing."""
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)

def _hybrid_row(cursor):
    # PostgreSQL commands such as CREATE TABLE and DROP TABLE have no row description.
    if cursor.description is None:
        return None
    columns = [column.name for column in cursor.description]
    return lambda values: HybridRow(zip(columns, values))

class PostgresConnection:
    """Small compatibility layer for the existing parameterized SQL in this module."""
    def __init__(self, conn):
        self._conn = conn
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        self._conn.__exit__(exc_type, exc, tb)
    def execute(self, sql, params=()):
        return self._conn.execute(sql.replace("?", "%s"), params)

def connect():
    if RECRUITMENT_DATABASE_URL:
        import psycopg
        # Log only the hostname and DNS outcome; never log credentials or the URI.
        parsed = urlsplit(RECRUITMENT_DATABASE_URL.strip())
        hostname = parsed.hostname
        if not hostname:
            logger.error("Recruitment PostgreSQL URL has no parseable hostname.")
            raise RuntimeError("RECRUITMENT_DATABASE_URL must contain a valid database hostname.")
        try:
            ipv4_addresses = sorted({
                item[4][0]
                for item in socket.getaddrinfo(
                    hostname, parsed.port or 5432,
                    family=socket.AF_INET, type=socket.SOCK_STREAM,
                )
            })
            if not ipv4_addresses:
                raise RuntimeError("The recruitment PostgreSQL hostname has no IPv4 address.")
            hostaddr = ipv4_addresses[0]
            logger.warning(
                "Recruitment PostgreSQL DNS resolved host=%s ipv4_count=%s; using resolved address.",
                hostname, len(ipv4_addresses),
            )
        except socket.gaierror as exc:
            logger.error("Recruitment PostgreSQL DNS lookup failed host=%s error=%s", hostname, exc.__class__.__name__)
            raise
        # Pass hostaddr to libpq to avoid a second, potentially failing DNS lookup.
        # Keep the hostname in conninfo for TLS certificate/hostname verification.
        conn = psycopg.connect(
            RECRUITMENT_DATABASE_URL.strip().replace("postgres://", "postgresql://", 1),
            hostaddr=hostaddr,
            row_factory=_hybrid_row,
            connect_timeout=10,
        )
        return PostgresConnection(conn)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def postgres_schema_sql():
    """Translate the canonical recruitment schema to PostgreSQL DDL."""
    return (
        SCHEMA
        .replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        # Keep foreign-key column widths aligned with BIGSERIAL primary keys.
        .replace("recruiter_id INTEGER", "recruiter_id BIGINT")
        .replace("job_id INTEGER", "job_id BIGINT")
        .replace("application_id INTEGER", "application_id BIGINT")
        .replace("created_by INTEGER", "created_by BIGINT")
        .replace("target_id INTEGER", "target_id BIGINT")
        .replace(" BLOB ", " BYTEA ")
    )

def init_recruitment_store():
    if RECRUITMENT_DATABASE_URL:
        # Keep this database separate from the main website enquiry database.
        with connect() as conn:
            for statement in postgres_schema_sql().split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute("ALTER TABLE applications ADD COLUMN IF NOT EXISTS resume_text TEXT NOT NULL DEFAULT ''")
            conn.execute("""CREATE TABLE IF NOT EXISTS candidate_followup_tokens (
                token_hash TEXT PRIMARY KEY, application_id BIGINT NOT NULL REFERENCES applications(id),
                expires_at TEXT NOT NULL, submitted_at TEXT
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS candidate_details (
                id BIGSERIAL PRIMARY KEY, application_id BIGINT NOT NULL UNIQUE REFERENCES applications(id),
                candidate_name TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', whatsapp_number TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL, technology TEXT NOT NULL DEFAULT '', linkedin TEXT NOT NULL DEFAULT '',
                dob TEXT NOT NULL DEFAULT '', current_location TEXT NOT NULL DEFAULT '', current_visa TEXT NOT NULL DEFAULT '',
                us_entry_date TEXT NOT NULL DEFAULT '', entry_visa TEXT NOT NULL DEFAULT '',
                updated_resume_name TEXT NOT NULL, updated_resume_bytes BYTEA NOT NULL, consent_at TEXT NOT NULL, submitted_at TEXT NOT NULL
            )""")
            for column in ("work_arrangement", "employment_type", "work_authorization", "experience"):
                conn.execute(f"ALTER TABLE jobs ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")
                conn.execute(f"ALTER TABLE job_versions ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE candidate_details ADD COLUMN IF NOT EXISTS consent_at TEXT NOT NULL DEFAULT ''")
            for table in ("jobs", "job_versions"):
                conn.execute(f"UPDATE {table} SET work_arrangement='Onsite / Hybrid (as per client requirement)' WHERE work_arrangement=''")
                conn.execute(f"UPDATE {table} SET employment_type='W2 Only' WHERE employment_type=''")
                conn.execute(f"UPDATE {table} SET work_authorization='Must be eligible to work on W2' WHERE work_authorization=''")
            conn.execute(
                """INSERT INTO job_versions(job_id,version_number,title,location,description,skills,created_by,created_at)
                   SELECT j.id,1,j.title,j.location,j.description,j.skills,j.created_by,j.created_at
                   FROM jobs j WHERE NOT EXISTS
                   (SELECT 1 FROM job_versions v WHERE v.job_id=j.id)"""
            )
        return
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute("""CREATE TABLE IF NOT EXISTS candidate_followup_tokens (
            token_hash TEXT PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id),
            expires_at TEXT NOT NULL, submitted_at TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS candidate_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT, application_id INTEGER NOT NULL UNIQUE REFERENCES applications(id),
            candidate_name TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', whatsapp_number TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL, technology TEXT NOT NULL DEFAULT '', linkedin TEXT NOT NULL DEFAULT '',
            dob TEXT NOT NULL DEFAULT '', current_location TEXT NOT NULL DEFAULT '', current_visa TEXT NOT NULL DEFAULT '',
            us_entry_date TEXT NOT NULL DEFAULT '', entry_visa TEXT NOT NULL DEFAULT '',
            updated_resume_name TEXT NOT NULL, updated_resume_bytes BLOB NOT NULL, submitted_at TEXT NOT NULL
        )""")
        detail_columns = {row[1] for row in conn.execute("PRAGMA table_info(candidate_details)").fetchall()}
        if "consent_at" not in detail_columns:
            conn.execute("ALTER TABLE candidate_details ADD COLUMN consent_at TEXT NOT NULL DEFAULT ''")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(applications)").fetchall()}
        if "resume_text" not in columns:
            conn.execute("ALTER TABLE applications ADD COLUMN resume_text TEXT NOT NULL DEFAULT ''")
        for table in ("jobs", "job_versions"):
            existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for column in ("work_arrangement", "employment_type", "work_authorization", "experience"):
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            conn.execute(f"UPDATE {table} SET work_arrangement='Onsite / Hybrid (as per client requirement)' WHERE work_arrangement=''")
            conn.execute(f"UPDATE {table} SET employment_type='W2 Only' WHERE employment_type=''")
            conn.execute(f"UPDATE {table} SET work_authorization='Must be eligible to work on W2' WHERE work_authorization=''")
        conn.execute(
            """INSERT INTO job_versions(job_id,version_number,title,location,description,skills,created_by,created_at)
               SELECT j.id,1,j.title,j.location,j.description,j.skills,j.created_by,j.created_at
               FROM jobs j WHERE NOT EXISTS
               (SELECT 1 FROM job_versions v WHERE v.job_id=j.id)"""
        )

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, 310000)
    return salt.hex() + "$" + derived.hex()

def verify_secret(secret: str, encoded: str) -> bool:
    try:
        salt_hex, digest_hex = encoded.split("$", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", secret.encode(), bytes.fromhex(salt_hex), 310000)
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def token_digest(token: str) -> str:
    if not TOKEN_PEPPER or len(TOKEN_PEPPER) < 32:
        raise RuntimeError("RECRUITMENT_TOKEN_PEPPER must be configured with at least 32 characters.")
    return hmac.new(TOKEN_PEPPER.encode(), token.encode(), hashlib.sha256).hexdigest()

def _validate_cookie_request_origin(request: Request):
    """Reject cross-site state-changing requests authenticated by the recruiter cookie."""
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return
    if not request.cookies.get("ttusa_recruiter_session"):
        return

    origin = request.headers.get("origin", "")
    if not origin:
        referer = request.headers.get("referer", "")
        if referer:
            parsed_referer = urlsplit(referer)
            origin = f"{parsed_referer.scheme}://{parsed_referer.netloc}"

    parsed_origin = urlsplit(origin)
    request_origin = (
        f"{parsed_origin.scheme}://{parsed_origin.netloc}"
        if parsed_origin.scheme and parsed_origin.netloc else ""
    )
    configured_origins = os.getenv(
        "PUBLIC_ORIGINS",
        "https://techtalentusa.com,https://www.techtalentusa.com,https://tech-talent-usa.onrender.com",
    )
    allowed_origins = {
        item.strip().rstrip("/")
        for item in configured_origins.split(",")
        if item.strip()
    }
    if request_origin not in allowed_origins:
        raise HTTPException(status_code=403, detail="Request origin is not allowed.")


def rate_limit_bucket_key(action: str, client_ip: str) -> str:
    return token_digest(f"rate-limit:{action}:{client_ip}")


def enforce_rate_limit(action: str, client_ip: str, limit: int, window_seconds: int, detail: str):
    """Atomically count requests in the shared recruitment database across instances."""
    bucket_key = rate_limit_bucket_key(action, client_ip)
    window_start = int(time.time() // window_seconds) * window_seconds
    row = None
    with connect() as conn:
        row = conn.execute(
            """INSERT INTO request_rate_limits(bucket_key,action,window_start,attempts)
               VALUES(?,?,?,1)
               ON CONFLICT(bucket_key,action) DO UPDATE SET
                 window_start=CASE WHEN request_rate_limits.window_start=excluded.window_start
                                    THEN request_rate_limits.window_start ELSE excluded.window_start END,
                 attempts=CASE WHEN request_rate_limits.window_start=excluded.window_start
                               THEN request_rate_limits.attempts+1 ELSE 1 END
               RETURNING attempts""",
            (bucket_key, action, window_start),
        ).fetchone()
        conn.execute(
            "DELETE FROM request_rate_limits WHERE window_start < ?",
            (window_start - 86400,),
        )
        attempts = row[0]
    if attempts > limit:
        retry_after = max(1, window_start + window_seconds - int(time.time()))
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


def record_audit_event(recruiter_id: Optional[int], action: str, target_type: str, target_id: Optional[int] = None):
    """Record access to sensitive candidate data without logging candidate values or tokens."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (recruiter_id, action, target_type, target_id, now_iso()),
        )


def require_recruiter(request: Request):
    _validate_cookie_request_origin(request)
    token = request.cookies.get("ttusa_recruiter_session", "")
    if not token.startswith("ttusa_"):
        raise HTTPException(status_code=401, detail="Session is invalid or expired.")
    with connect() as conn:
        row = conn.execute(
            """SELECT r.id, r.email, r.role FROM recruiter_sessions s
               JOIN recruiters r ON r.id=s.recruiter_id
               WHERE s.token_hash=? AND s.expires_at>?""",
            (token_digest(token), now_iso()),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Session is invalid or expired.")
    return dict(row)

class JobUpdate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    location: str = Field(default="", max_length=160)
    description: str = Field(min_length=20, max_length=12000)
    skills: list[str] = Field(min_length=1, max_length=80)
    work_arrangement: str = Field(default="Onsite / Hybrid (as per client requirement)", max_length=160)
    employment_type: str = Field(default="W2 Only", max_length=120)
    work_authorization: str = Field(default="Must be eligible to work on W2", max_length=240)
    experience: str = Field(default="", max_length=160)


class RecruiterSetup(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=200)
    setup_key: str = Field(min_length=16, max_length=200)

class RecruiterLogin(BaseModel):
    email: str
    password: str

class RecruiterRecovery(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=200)
    recovery_key: str = Field(min_length=24, max_length=200)

class JobInput(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    location: str = Field(default="", max_length=160)
    description: str = Field(min_length=20, max_length=12000)
    skills: list[str] = Field(min_length=1, max_length=80)
    work_arrangement: str = Field(default="Onsite / Hybrid (as per client requirement)", max_length=160)
    employment_type: str = Field(default="W2 Only", max_length=120)
    work_authorization: str = Field(default="Must be eligible to work on W2", max_length=240)
    experience: str = Field(default="", max_length=160)

async def _read_post_model(request: Request, model):
    """Accept JSON and browser-native URL-encoded POST bodies without using query strings."""
    import json
    from urllib.parse import parse_qs
    from pydantic import ValidationError

    raw = await request.body()
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    try:
        if content_type == "application/json":
            data = json.loads(raw or b"{}")
        elif content_type == "application/x-www-form-urlencoded":
            parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
            data = {key: values[-1] for key, values in parsed.items()}
        else:
            raise HTTPException(status_code=415, detail="Unsupported login request format.")
        return model.model_validate(data)
    except (ValueError, UnicodeDecodeError, ValidationError):
        raise HTTPException(status_code=422, detail="Please provide valid form details.")


@router.post("/setup")
async def setup_first_recruiter(request: Request):
    ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("recruiter-setup", ip, 5, 600, "Too many setup attempts. Please wait 10 minutes.")
    payload = await _read_post_model(request, RecruiterSetup)
    expected = os.getenv("RECRUITMENT_SETUP_KEY")
    if not expected or not hmac.compare_digest(payload.setup_key, expected):
        raise HTTPException(status_code=403, detail="Recruiter setup is not enabled.")
    with connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM recruiters").fetchone()[0]
        if count:
            raise HTTPException(status_code=409, detail="Initial recruiter has already been created.")
        conn.execute(
            "INSERT INTO recruiters(email,password_hash,role,created_at) VALUES(?,?,?,?)",
            (payload.email.lower().strip(), hash_secret(payload.password), "admin", now_iso()),
        )
    return {"success": True, "message": "Initial recruiter account created."}

@router.post("/recover")
def recover_recruiter_password(request: Request, payload: RecruiterRecovery):
    ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("recruiter-recovery", ip, 5, 600, "Too many recovery attempts. Please wait 10 minutes.")
    expected = os.getenv("RECRUITMENT_RECOVERY_KEY")
    if not expected or not hmac.compare_digest(payload.recovery_key, expected):
        raise HTTPException(status_code=403, detail="Account recovery is not enabled or the recovery key is invalid.")
    email = payload.email.lower().strip()
    with connect() as conn:
        row = conn.execute("SELECT id FROM recruiters WHERE email=?", (email,)).fetchone()
        if not row:
            # Do not disclose whether an account exists.
            return {"success": True, "message": "If the account exists, its password has been updated."}
        conn.execute("UPDATE recruiters SET password_hash=? WHERE id=?",
                     (hash_secret(payload.password), row["id"]))
        # Force every active session for this account to sign in again.
        conn.execute("DELETE FROM recruiter_sessions WHERE recruiter_id=?", (row["id"],))
    return {"success": True, "message": "Password updated. Please sign in with the new password."}

@router.post("/login")
async def recruiter_login(request: Request):
    payload = await _read_post_model(request, RecruiterLogin)
    ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("recruiter-login", ip, 8, 600, "Too many sign-in attempts. Please wait 10 minutes.")
    with connect() as conn:
        row = conn.execute("SELECT * FROM recruiters WHERE email=?", (payload.email.lower().strip(),)).fetchone()
        if not row or not verify_secret(payload.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        conn.execute("DELETE FROM request_rate_limits WHERE bucket_key=? AND action=?", (rate_limit_bucket_key("recruiter-login", ip), "recruiter-login"))
        token = "ttusa_" + secrets.token_urlsafe(40)
        expires = (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat()
        conn.execute("INSERT INTO recruiter_sessions(token_hash,recruiter_id,expires_at) VALUES(?,?,?)",
                     (token_digest(token), row["id"], expires))
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() == "application/x-www-form-urlencoded":
        from fastapi.responses import RedirectResponse
        response = RedirectResponse(url="/recruiterworkspace", status_code=303)
        response.set_cookie(
            "ttusa_recruiter_session", token, max_age=8 * 60 * 60,
            httponly=True, secure=True, samesite="strict", path="/",
        )
        return response
    from fastapi.responses import JSONResponse
    response = JSONResponse({"success": True, "expires_at": expires})
    response.set_cookie(
        "ttusa_recruiter_session", token, max_age=8 * 60 * 60,
        httponly=True, secure=True, samesite="strict", path="/",
    )
    return response

@router.post("/logout")
def recruiter_logout(request: Request, user=Depends(require_recruiter)):
    token = request.cookies.get("ttusa_recruiter_session", "")
    with connect() as conn:
        conn.execute("DELETE FROM recruiter_sessions WHERE token_hash=?", (token_digest(token),))
    from fastapi.responses import JSONResponse
    response = JSONResponse({"success": True})
    response.delete_cookie("ttusa_recruiter_session", path="/", secure=True, httponly=True, samesite="strict")
    return response

@router.post("/jobs/parse")
async def parse_job_description(
    jd_file: UploadFile = File(...),
    user=Depends(require_recruiter),
):
    """Extract text from an uploaded JD so the recruiter can review it before publishing."""
    filename = Path(jd_file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Job description must be PDF or DOCX.")
    data = await jd_file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Job description must be 5 MB or smaller.")
    valid = data.startswith(b"%PDF-") if suffix == ".pdf" else data.startswith(b"PK\x03\x04")
    if not valid:
        raise HTTPException(status_code=400, detail="File signature does not match the selected document type.")
    if suffix == ".docx":
        import io, zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise ValueError("Invalid DOCX package")
                if len(names) > 2000 or sum(info.file_size for info in archive.infolist()) > 25 * 1024 * 1024:
                    raise ValueError("DOCX package exceeds safety limits")
        except (zipfile.BadZipFile, ValueError):
            raise HTTPException(status_code=400, detail="The uploaded DOCX file is invalid or exceeds safety limits.")
    from matching import extract_resume_text, suggest_jd_skills
    try:
        extracted = extract_resume_text(filename, data)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read this job description. Try another PDF or DOCX file.")
    if len(extracted.strip()) < 20:
        raise HTTPException(status_code=422, detail="No readable job description text was found. Please use a text-based PDF or DOCX.")
    return {"filename": filename, "extracted_text": extracted,
            "suggested_skills": suggest_jd_skills(extracted),
            "message": "JD text extracted. Review the title, suggested skills and description before creating the draft."}


@router.post("/jobs", status_code=201)
def create_job(payload: JobInput, user=Depends(require_recruiter)):
    timestamp = now_iso()
    import json
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO jobs(title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,status,created_by,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
            (payload.title.strip(), payload.location.strip(), payload.description.strip(), json.dumps([s.strip() for s in payload.skills if s.strip()]),
             payload.work_arrangement.strip(), payload.employment_type.strip(), payload.work_authorization.strip(), payload.experience.strip(),
             "draft", user["id"], timestamp, timestamp),
        )
        job_id = cur.fetchone()["id"]
        encoded_skills = json.dumps([s.strip() for s in payload.skills if s.strip()])
        conn.execute(
            """INSERT INTO job_versions(job_id,version_number,title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,created_by,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (job_id, 1, payload.title.strip(), payload.location.strip(), payload.description.strip(), encoded_skills,
             payload.work_arrangement.strip(), payload.employment_type.strip(), payload.work_authorization.strip(), payload.experience.strip(), user["id"], timestamp),
        )
        conn.execute("INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
                     (user["id"], "job.created", "job", job_id, timestamp))
    return {"id": job_id, "status": "draft", "version": 1}

@router.put("/jobs/{job_id}")
def update_job(job_id: int, payload: JobUpdate, user=Depends(require_recruiter)):
    import json
    skills = [s.strip() for s in payload.skills if s.strip()]
    if not skills:
        raise HTTPException(status_code=422, detail="At least one required skill is needed.")
    timestamp = now_iso()
    with connect() as conn:
        current = conn.execute(
            "SELECT id FROM jobs WHERE id=? AND created_by=?", (job_id, user["id"])
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Job not found.")
        version = conn.execute(
            "SELECT COALESCE(MAX(version_number),0)+1 AS next_version FROM job_versions WHERE job_id=?",
            (job_id,),
        ).fetchone()["next_version"]
        encoded_skills = json.dumps(skills)
        conn.execute(
            """UPDATE jobs SET title=?,location=?,description=?,skills=?,work_arrangement=?,employment_type=?,work_authorization=?,experience=?,updated_at=?
               WHERE id=? AND created_by=?""",
            (payload.title.strip(), payload.location.strip(), payload.description.strip(), encoded_skills,
             payload.work_arrangement.strip(), payload.employment_type.strip(), payload.work_authorization.strip(), payload.experience.strip(), timestamp, job_id, user["id"]),
        )
        conn.execute(
            """INSERT INTO job_versions(job_id,version_number,title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,created_by,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (job_id, version, payload.title.strip(), payload.location.strip(), payload.description.strip(), encoded_skills,
             payload.work_arrangement.strip(), payload.employment_type.strip(), payload.work_authorization.strip(), payload.experience.strip(), user["id"], timestamp),
        )
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (user["id"], "job.updated.version:" + str(version), "job", job_id, timestamp),
        )
    return {"success": True, "job_id": job_id, "version": version}


@router.post("/jobs/{job_id}/duplicate", status_code=201)
def duplicate_job(job_id: int, user=Depends(require_recruiter)):
    import json
    timestamp = now_iso()
    with connect() as conn:
        source = conn.execute(
            "SELECT title,location,description,skills,work_arrangement,employment_type,work_authorization,experience FROM jobs WHERE id=? AND created_by=?",
            (job_id, user["id"]),
        ).fetchone()
        if not source:
            raise HTTPException(status_code=404, detail="Job not found.")
        title = (source["title"] + " (Copy)")[:160]
        cur = conn.execute(
            """INSERT INTO jobs(title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,status,created_by,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
            (title, source["location"], source["description"], source["skills"], source["work_arrangement"], source["employment_type"], source["work_authorization"], source["experience"],
             "draft", user["id"], timestamp, timestamp),
        )
        new_id = cur.fetchone()["id"]
        conn.execute(
            """INSERT INTO job_versions(job_id,version_number,title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,created_by,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (new_id, 1, title, source["location"], source["description"], source["skills"], source["work_arrangement"], source["employment_type"], source["work_authorization"], source["experience"], user["id"], timestamp),
        )
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (user["id"], "job.duplicated", "job", new_id, timestamp),
        )
    return {"id": new_id, "status": "draft", "version": 1}


@router.post("/jobs/{job_id}/lifecycle")
def update_job_lifecycle(job_id: int, status: str = Form(...), user=Depends(require_recruiter)):
    allowed = {"paused", "closed", "archived"}
    if status not in allowed:
        raise HTTPException(status_code=422, detail="Status must be paused, closed, or archived.")
    timestamp = now_iso()
    with connect() as conn:
        cur = conn.execute(
            "UPDATE jobs SET status=?,updated_at=? WHERE id=? AND created_by=?",
            (status, timestamp, job_id, user["id"]),
        )
        if cur.rowcount != 1:
            raise HTTPException(status_code=404, detail="Job not found.")
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (user["id"], "job.lifecycle:" + status, "job", job_id, timestamp),
        )
    return {"success": True, "status": status}


@router.get("/recruiter/jobs/{job_id}/versions")
def recruiter_job_versions(job_id: int, user=Depends(require_recruiter)):
    import json
    with connect() as conn:
        rows = conn.execute(
            """SELECT v.version_number,v.title,v.location,v.description,v.skills,v.work_arrangement,v.employment_type,v.work_authorization,v.experience,v.created_at
               FROM job_versions v JOIN jobs j ON j.id=v.job_id
               WHERE v.job_id=? AND j.created_by=? ORDER BY v.version_number DESC""",
            (job_id, user["id"]),
        ).fetchall()
    if not rows:
        with connect() as conn:
            owned = conn.execute("SELECT id FROM jobs WHERE id=? AND created_by=?", (job_id, user["id"])).fetchone()
        if not owned:
            raise HTTPException(status_code=404, detail="Job not found.")
    return [{**dict(row), "skills": json.loads(row["skills"])} for row in rows]


@router.post("/jobs/{job_id}/publish")
def publish_job(job_id: int, user=Depends(require_recruiter)):
    with connect() as conn:
        cur = conn.execute("UPDATE jobs SET status='published',updated_at=? WHERE id=? AND created_by=?",
                           (now_iso(), job_id, user["id"]))
        if cur.rowcount != 1:
            raise HTTPException(status_code=404, detail="Job not found.")
        conn.execute("INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
                     (user["id"], "job.published", "job", job_id, now_iso()))
    return {"success": True, "status": "published"}

@router.get("/jobs")
def public_jobs():
    with connect() as conn:
        rows = conn.execute("SELECT id,title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,created_at FROM jobs WHERE status='published' ORDER BY created_at DESC").fetchall()
    import json
    return [{"id": r["id"], "title": r["title"], "location": r["location"],
             "description": r["description"], "skills": json.loads(r["skills"]),
             "work_arrangement": r["work_arrangement"], "employment_type": r["employment_type"],
             "work_authorization": r["work_authorization"], "experience": r["experience"],
             "created_at": r["created_at"]} for r in rows]

@router.post("/jobs/{job_id}/applications", status_code=201)
async def apply_to_job(
    request: Request,
    job_id: int,
    name: str = Form(..., min_length=2, max_length=120),
    email: str = Form(..., min_length=5, max_length=254),
    phone: str = Form("", max_length=30),
    consent: bool = Form(False),
    website: str = Form("", max_length=300),
    resume: UploadFile = File(...),
):
    """Accept a validated resume and atomically persist its application and private report token."""
    if website.strip():
        raise HTTPException(status_code=400, detail="Unable to process this submission.")
    if not consent:
        raise HTTPException(status_code=422, detail="Consent is required.")
    email = email.strip().lower()
    if not is_valid_email_address(email):
        raise HTTPException(status_code=422, detail="Please enter a valid email address.")
    candidate_name = name.strip()
    if len(candidate_name) < 2:
        raise HTTPException(status_code=422, detail="Please enter your full name.")
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit(
        "candidate-application", client_ip, 5, 600,
        "Too many applications. Please wait a few minutes and try again.",
    )

    filename = Path(resume.filename or "").name
    suffix = Path(filename).suffix.lower()
    filename = re.sub(r"[^A-Za-z0-9._ -]", "_", filename).strip(" .")[:180] or ("resume" + suffix)
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Resume must be PDF or DOCX.")
    data = await resume.read(MAX_RESUME_BYTES + 1)
    if len(data) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="Resume must be 5 MB or smaller.")
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded resume is empty.")
    valid = data.startswith(b"%PDF-") if suffix == ".pdf" else data.startswith(b"PK\x03\x04")
    if not valid:
        raise HTTPException(status_code=400, detail="File signature does not match the selected document type.")
    if suffix == ".docx":
        import io, zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                infos = archive.infolist()
                names = {info.filename for info in infos}
                expanded_size = sum(info.file_size for info in infos)
                suspicious_ratio = any(
                    info.file_size > 1024 * 1024 and
                    info.file_size / max(info.compress_size, 1) > 1000
                    for info in infos
                )
                if ("[Content_Types].xml" not in names or "word/document.xml" not in names
                    or len(infos) > 2000 or expanded_size > 25 * 1024 * 1024
                    or suspicious_ratio or any(info.flag_bits & 0x1 for info in infos)):
                    raise ValueError("Invalid or unsafe DOCX package")
                if archive.testzip() is not None:
                    raise ValueError("Corrupt DOCX package")
        except (zipfile.BadZipFile, ValueError, OSError):
            raise HTTPException(status_code=400, detail="The uploaded DOCX file is invalid or exceeds safety limits.")

    with connect() as conn:
        job = conn.execute(
            "SELECT id,title,location,skills FROM jobs WHERE id=? AND status='published'", (job_id,)
        ).fetchone()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    import json
    from matching import extract_resume_text, score_resume
    try:
        resume_text = extract_resume_text(filename, data)
        if not resume_text.strip():
            raise ValueError("No selectable text found")
        match_result = score_resume(resume_text, json.loads(job["skills"]))
        app_status = "analyzed"
    except Exception:
        resume_text = ""
        match_result = {
            "engine": "deterministic-keyword-v1", "score": None, "skills": [],
            "limitations": ["Parsing failed or no selectable text was found. Manual review is required."]
        }
        app_status = "needs_manual_review"

    # Generate and validate the report digest before writing anything, so a missing
    # pepper cannot leave an application without its private report credential.
    report_token = secrets.token_urlsafe(36)
    report_digest = token_digest(report_token)
    timestamp = now_iso()
    expires = (datetime.now(timezone.utc) + timedelta(hours=REPORT_TTL_HOURS)).isoformat()
    digest = hashlib.sha256(data).hexdigest()
    duplicate_cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    with connect() as conn:
        duplicate = conn.execute(
            """SELECT id FROM applications
               WHERE job_id=? AND lower(email)=? AND resume_sha256=? AND created_at>=?
               ORDER BY created_at DESC LIMIT 1""",
            (job_id, email, digest, duplicate_cutoff),
        ).fetchone()
        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="You have already submitted this resume for this role recently. Your earlier application is saved and has not been replaced. Contact the recruiting team if you need to update it.",
            )
        cur = conn.execute(
            """INSERT INTO applications(job_id,name,email,phone,resume_name,resume_bytes,resume_sha256,
                       consent_at,status,resume_text,match_score,match_details,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
            (job_id, candidate_name, email, phone.strip(), filename, data, digest,
             timestamp, app_status, resume_text, match_result.get("score"),
             json.dumps(match_result), timestamp),
        )
        app_id = cur.fetchone()["id"]
        conn.execute(
            "INSERT INTO candidate_report_tokens(token_hash,application_id,expires_at) VALUES(?,?,?)",
            (report_digest, app_id, expires),
        )
        # Queue both emails in the same transaction as the application. A crash
        # after commit cannot lose the notification, and retries never duplicate
        # the application itself.
        conn.execute(
            """INSERT INTO recruitment_notification_outbox(application_id,event_type,status,created_at)
               VALUES(?,?, 'pending', ?)""",
            (app_id, "candidate_ack", timestamp),
        )
        conn.execute(
            """INSERT INTO recruitment_notification_outbox(application_id,event_type,status,created_at)
               VALUES(?,?, 'pending', ?)""",
            (app_id, "recruiter_alert", timestamp),
        )
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (None, "application.submitted", "application", app_id, timestamp),
        )
    return {
        "success": True, "application_id": app_id, "report_token": report_token,
        "followup_email_sent": False,
        "notifications_queued": True,
        "report_expires_at": expires,
        "message": "Application received. Your application confirmation is queued for email delivery."
    }


def send_application_followup_email(candidate_name: str, candidate_email: str, job_title: str, token: str, idempotency_key: Optional[str] = None) -> bool:
    """Send a role-specific acknowledgement with a secure candidate-details link."""
    import html, json
    from urllib.request import Request as UrlRequest, urlopen
    from urllib.error import HTTPError, URLError
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        logger.error("Application acknowledgement skipped: RESEND_API_KEY is not configured")
        return False
    base_url = os.getenv("PUBLIC_BASE_URL", "https://techtalentusa.com").rstrip("/")
    details_url = base_url + "/candidate-details?token=" + token
    safe_name, safe_role, safe_url = html.escape(candidate_name), html.escape(job_title), html.escape(details_url, quote=True)
    fields = ["Name", "Contact", "WhatsApp Number", "E-mail", "Technology", "LinkedIn",
              "DOB (DD/MM/YYYY)", "Current location", "Current visa",
              "When you entered the US", "On which visa you entered"]
    field_list = "".join(f"<li style='padding:5px 0'>{html.escape(label)}</li>" for label in fields)
    body = {
        "from": os.getenv("RESEND_FROM", "Tech Talent USA <onboarding@resend.dev>"),
        "to": [candidate_email],
        "reply_to": os.getenv("CONTACT_EMAIL", "info@techtalentusa.com"),
        "subject": f"Thank you for applying — {job_title} | Tech Talent USA",
        "text": (f"Hi {candidate_name},\n\nThank you for applying for {job_title} at Tech Talent USA. "
                 "We have received your application and resume.\n\nFor the next steps, please share the following details "
                 f"and upload your updated resume using this secure link: {details_url}\n\n"
                 + "\n".join(fields) + "\n\nThank you,\nTech Talent USA Recruiting Team\ninfo@techtalentusa.com"),
        "html": f"""<!doctype html><html><body style="margin:0;padding:24px;background:#f3f6fa;font-family:Arial,sans-serif;color:#172033">
        <table role="presentation" width="100%" style="max-width:640px;margin:auto;background:white;border:1px solid #e5eaf1;border-radius:12px">
        <tr><td style="padding:26px 30px;background:#10243a;color:white"><div style="font-size:12px;letter-spacing:2px;color:#b9d4f2;font-weight:bold">TECH TALENT USA</div><h2 style="margin:10px 0 0">Thank you for applying!</h2></td></tr>
        <tr><td style="padding:28px 30px"><p>Hi {safe_name},</p><p>Thank you for applying for <strong>{safe_role}</strong> at Tech Talent USA. We have successfully received your application and resume.</p>
        <p>To help us proceed with the next steps, please share the details below along with your latest updated resume:</p>
        <ul style="line-height:1.55">{field_list}</ul>
        <p style="margin:24px 0"><a href="{safe_url}" style="background:#1769aa;color:white;text-decoration:none;padding:13px 20px;border-radius:7px;display:inline-block;font-weight:bold">Submit your details & updated resume</a></p>
        <p style="font-size:12px;color:#667085">This secure link is unique to your application and expires in 30 days. Your information will be used for recruitment follow-up.</p>
        <p>Best regards,<br><strong>Tech Talent USA Recruiting Team</strong><br><a href="mailto:info@techtalentusa.com">info@techtalentusa.com</a></p></td></tr></table></body></html>"""
    }
    try:
        request = UrlRequest("https://api.resend.com/emails", data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "Idempotency-Key": idempotency_key or "ttusa-application-ack"}, method="POST")
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode())
            logger.info("Application acknowledgement accepted by Resend; message_id=%s", result.get("id"))
        return True
    except HTTPError as exc:
        try:
            provider_error = json.loads(exc.read().decode("utf-8", errors="replace"))
        except Exception:
            provider_error = {}
        error_name = str(provider_error.get("name") or "http_error")[:80]
        error_message = str(provider_error.get("message") or "Provider rejected the request")[:240]
        logger.error(
            "Application acknowledgement rejected by Resend: status=%s type=%s message=%s",
            exc.code, error_name, error_message,
        )
        return False
    except (URLError, TimeoutError, OSError):
        logger.exception("Application acknowledgement email transport failed")
        return False

@router.get("/candidate-followup/{token}")
def candidate_followup_info(token: str):
    with connect() as conn:
        row = conn.execute("""SELECT a.id AS application_id,a.name,a.email,a.phone,j.title,t.expires_at,t.submitted_at
            FROM candidate_followup_tokens t JOIN applications a ON a.id=t.application_id
            JOIN jobs j ON j.id=a.job_id WHERE t.token_hash=?""", (token_digest(token),)).fetchone()
    if not row or row["expires_at"] <= now_iso():
        raise HTTPException(status_code=404, detail="This application link is invalid or expired.")
    if row["submitted_at"]:
        raise HTTPException(status_code=409, detail="Your details have already been submitted. Please contact our recruiting team if you need to update them.")
    record_audit_event(None, "candidate_followup.viewed", "application", row["application_id"])
    return {"candidate_name": row["name"], "email": row["email"], "phone": row["phone"], "job_title": row["title"]}

@router.post("/candidate-followup/{token}")
async def submit_candidate_followup(
    request: Request,
    token: str,
    candidate_name: str = Form(..., min_length=2, max_length=120),
    contact: str = Form(..., max_length=40),
    whatsapp_number: str = Form("", max_length=40),
    email: str = Form(..., min_length=5, max_length=254),
    technology: str = Form(..., min_length=2, max_length=500),
    linkedin: str = Form("", max_length=500),
    dob: str = Form(..., max_length=10),
    current_location: str = Form(..., max_length=160),
    current_visa: str = Form(..., max_length=120),
    us_entry_date: str = Form(..., max_length=10),
    entry_visa: str = Form(..., max_length=120),
    updated_resume: UploadFile = File(...),
    consent: bool = Form(False),
):
    import io, zipfile
    if not consent:
        raise HTTPException(status_code=422, detail="Consent is required to process these recruitment details.")
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("candidate-followup", client_ip, 5, 600, "Too many follow-up submissions. Please wait 10 minutes.")
    email = email.strip().lower()
    if not is_valid_email_address(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    for value, label in ((dob,"DOB"),(us_entry_date,"US entry date")):
        try: datetime.strptime(value, "%d/%m/%Y")
        except ValueError: raise HTTPException(status_code=422, detail=f"{label} must use DD/MM/YYYY.")
    if linkedin and not re.match(r"^https?://", linkedin, re.I):
        raise HTTPException(status_code=422, detail="LinkedIn must be a valid http(s) URL.")
    filename = Path(updated_resume.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Updated resume must be PDF or DOCX.")
    data = await updated_resume.read(MAX_RESUME_BYTES + 1)
    if not data or len(data) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="Updated resume must be non-empty and 5 MB or smaller.")
    if not (data.startswith(b"%PDF-") if suffix == ".pdf" else data.startswith(b"PK\x03\x04")):
        raise HTTPException(status_code=400, detail="Resume file signature does not match the selected document type.")
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names=set(archive.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names or len(names)>2000 or sum(x.file_size for x in archive.infolist())>25*1024*1024 or archive.testzip() is not None:
                    raise ValueError()
        except (zipfile.BadZipFile, ValueError):
            raise HTTPException(status_code=400, detail="The uploaded DOCX is invalid or unsafe.")
    with connect() as conn:
        row = conn.execute("SELECT application_id,expires_at,submitted_at FROM candidate_followup_tokens WHERE token_hash=?", (token_digest(token),)).fetchone()
        if not row or row["expires_at"] <= now_iso():
            raise HTTPException(status_code=404, detail="This application link is invalid or expired.")
        if row["submitted_at"]:
            raise HTTPException(status_code=409, detail="Details have already been submitted.")
        conn.execute("""INSERT INTO candidate_details(application_id,candidate_name,contact,whatsapp_number,email,technology,linkedin,dob,current_location,current_visa,us_entry_date,entry_visa,updated_resume_name,updated_resume_bytes,consent_at,submitted_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (row["application_id"],candidate_name.strip(),contact.strip(),whatsapp_number.strip(),email,technology.strip(),linkedin.strip(),dob,current_location.strip(),current_visa.strip(),us_entry_date,entry_visa.strip(),filename,data,now_iso(),now_iso()))
        conn.execute("UPDATE candidate_followup_tokens SET submitted_at=? WHERE token_hash=?", (now_iso(), token_digest(token)))
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (None, "candidate_details.submitted", "application", row["application_id"], now_iso()),
        )
    return {"success": True, "message": "Thank you. Your details and updated resume have been submitted successfully."}

@router.get("/recruiter/candidate-details")
def recruiter_candidate_details(user=Depends(require_recruiter)):
    with connect() as conn:
        rows=conn.execute("""SELECT d.application_id,d.candidate_name,d.contact,d.whatsapp_number,d.email,d.technology,d.linkedin,d.dob,d.current_location,d.current_visa,d.us_entry_date,d.entry_visa,d.updated_resume_name,d.submitted_at,j.id AS job_id,j.title AS job_title,a.status
            FROM candidate_details d JOIN applications a ON a.id=d.application_id JOIN jobs j ON j.id=a.job_id
            WHERE j.created_by=? ORDER BY d.submitted_at DESC""",(user["id"],)).fetchall()
    record_audit_event(user["id"], "candidate_details.list_viewed", "candidate_details")
    return [dict(row) for row in rows]

@router.get("/recruiter/candidate-details/{application_id}/resume")
def recruiter_updated_resume(application_id: int, user=Depends(require_recruiter)):
    with connect() as conn:
        row=conn.execute("""SELECT d.updated_resume_name,d.updated_resume_bytes FROM candidate_details d
            JOIN applications a ON a.id=d.application_id JOIN jobs j ON j.id=a.job_id
            WHERE d.application_id=? AND j.created_by=?""",(application_id,user["id"])).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Updated candidate resume not found.")
    record_audit_event(user["id"], "candidate_details.resume_downloaded", "application", application_id)
    media="application/pdf" if row["updated_resume_name"].lower().endswith(".pdf") else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    from fastapi.responses import Response
    safe_name=re.sub(r"[^A-Za-z0-9._-]","_",row["updated_resume_name"])
    return Response(content=row["updated_resume_bytes"],media_type=media,
        headers={"Content-Disposition":f'attachment; filename="{safe_name}"',"Cache-Control":"private, no-store"})

@router.get("/recruiter/candidate-details/export.xlsx")
def export_candidate_details_xlsx(user=Depends(require_recruiter)):
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from fastapi.responses import StreamingResponse
    with connect() as conn:
        rows=conn.execute("""SELECT d.application_id,d.candidate_name,d.contact,d.whatsapp_number,d.email,d.technology,d.linkedin,d.dob,d.current_location,d.current_visa,d.us_entry_date,d.entry_visa,d.updated_resume_name,d.submitted_at,j.id AS job_id,j.title AS job_title,a.status
            FROM candidate_details d JOIN applications a ON a.id=d.application_id JOIN jobs j ON j.id=a.job_id
            WHERE j.created_by=? ORDER BY d.submitted_at DESC""",(user["id"],)).fetchall()
    wb=Workbook(); ws=wb.active; ws.title="Candidate Details"
    headers=["Application ID","Candidate Name","Contact","WhatsApp Number","Email","Technology","LinkedIn","DOB","Current Location","Current Visa","US Entry Date","Entry Visa","Updated Resume File","Submitted At (UTC)","Job ID","Job Title","Application Status"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font=Font(bold=True,color="FFFFFF");cell.fill=PatternFill("solid",fgColor="17365D");cell.alignment=Alignment(wrap_text=True)
    for row in rows:
        values=[row.get(k) for k in ("application_id","candidate_name","contact","whatsapp_number","email","technology","linkedin","dob","current_location","current_visa","us_entry_date","entry_visa","updated_resume_name","submitted_at","job_id","job_title","status")]
        ws.append([("'"+str(v)) if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else (str(v) if v is not None else "") for v in values])
    ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
    for col in ws.columns:
        letter=col[0].column_letter; ws.column_dimensions[letter].width=min(max(max(len(str(c.value or "")) for c in col)+2,14),34)
    out=io.BytesIO();wb.save(out);out.seek(0)
    record_audit_event(user["id"], "candidate_details.exported_xlsx", "candidate_details")
    return StreamingResponse(out,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":'attachment; filename="tech-talent-usa-candidate-details.xlsx"',"Cache-Control":"private, no-store"})

@router.get("/candidate-report/{token}")
def candidate_report(token: str):
    with connect() as conn:
        row = conn.execute(
            """SELECT a.id,a.name,a.status,a.match_score,a.match_details,t.expires_at,t.revoked_at
               FROM candidate_report_tokens t JOIN applications a ON a.id=t.application_id
               WHERE t.token_hash=?""", (token_digest(token),)
        ).fetchone()
    if not row or row["revoked_at"] or row["expires_at"] <= now_iso():
        raise HTTPException(status_code=404, detail="This private report link is invalid or expired.")
    record_audit_event(None, "candidate_report.viewed", "application", row["id"])
    import json
    details = json.loads(row["match_details"]) if row["match_details"] else None
    return {"candidate_name": row["name"], "application_status": row["status"],
            "match_score": row["match_score"], "matching_details": details,
            "notice": "Resume-based matching is an advisory aid. A skill not identified in a resume is not proof that the candidate lacks it."}

@router.get("/recruiter/applications")
def recruiter_applications(user=Depends(require_recruiter)):
    with connect() as conn:
        rows = conn.execute(
            """SELECT a.id,a.job_id,a.name,a.email,a.status,a.match_score,a.created_at,j.title
               FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE j.created_by=? ORDER BY a.created_at DESC""", (user["id"],)
        ).fetchall()
    record_audit_event(user["id"], "applications.list_viewed", "applications")
    return [dict(r) for r in rows]


@router.get("/recruiter/applications/export.csv")
def export_recruiter_applications(job_id: Optional[int] = None, user=Depends(require_recruiter)):
    """Export all applications owned by this recruiter as a spreadsheet-friendly CSV."""
    import csv
    import io
    from fastapi.responses import StreamingResponse
    with connect() as conn:
        rows = conn.execute(
            """SELECT a.id AS application_id,a.name,a.email,a.phone,a.status,a.created_at,
                      a.resume_name,a.match_score,j.id AS job_id,j.title AS job_title,
                      j.location AS job_location,j.work_arrangement,j.employment_type,
                      j.work_authorization,j.experience,j.skills
               FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE j.created_by=? AND (? IS NULL OR j.id=?) ORDER BY a.created_at DESC""",
            (user["id"], job_id, job_id),
        ).fetchall()
    record_audit_event(user["id"], "applications.exported_csv", "applications", job_id)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Application ID","Candidate Name","Email","Phone","Application Status",
                     "Submitted At (UTC)","Resume File","JD-to-Resume Match Score (%)",
                     "Job ID","Job Title","Job Location","Work Arrangement","Employment Type",
                     "Work Authorization","Required Experience","Required Skills"])
    for row in rows:
        values = [row["application_id"],row["name"],row["email"],row["phone"],row["status"],
                  row["created_at"],row["resume_name"],row["match_score"],row["job_id"],
                  row["job_title"],row["job_location"],row["work_arrangement"],
                  row["employment_type"],row["work_authorization"],row["experience"],row["skills"]]
        # Prevent spreadsheet formula injection from user-controlled text fields.
        writer.writerow([("'" + value) if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value for value in values])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="tech-talent-usa-applicants.csv"',
                                      "Cache-Control":"private, no-store"})

@router.get("/recruiter/applications/export.xlsx")
def export_recruiter_applications_xlsx(job_id: Optional[int] = None, user=Depends(require_recruiter)):
    """Build an Excel workbook with applications, job criteria and submitted follow-up details."""
    import io
    import json
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from fastapi.responses import StreamingResponse

    with connect() as conn:
        if job_id is not None:
            owned = conn.execute(
                "SELECT id,title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,status "
                "FROM jobs WHERE id=? AND created_by=?", (job_id, user["id"])
            ).fetchone()
            if not owned:
                raise HTTPException(status_code=404, detail="Job requirement not found.")
            jobs = [owned]
        else:
            jobs = conn.execute(
                "SELECT id,title,location,description,skills,work_arrangement,employment_type,work_authorization,experience,status "
                "FROM jobs WHERE created_by=? ORDER BY created_at DESC", (user["id"],)
            ).fetchall()
        rows = conn.execute(
            """SELECT a.id AS application_id,a.name,a.email,a.phone,a.status,a.created_at,
                      a.resume_name,a.match_score,j.id AS job_id,j.title AS job_title,
                      j.location AS job_location,j.work_arrangement,j.employment_type,
                      j.work_authorization,j.experience,j.skills
               FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE j.created_by=? AND (? IS NULL OR j.id=?)
               ORDER BY j.title,a.created_at DESC""",
            (user["id"], job_id, job_id),
        ).fetchall()
        details = conn.execute(
            """SELECT d.application_id,d.candidate_name,d.contact,d.whatsapp_number,d.email,
                      d.technology,d.linkedin,d.dob,d.current_location,d.current_visa,
                      d.us_entry_date,d.entry_visa,d.updated_resume_name,d.submitted_at,
                      j.id AS job_id,j.title AS job_title
               FROM candidate_details d
               JOIN applications a ON a.id=d.application_id
               JOIN jobs j ON j.id=a.job_id
               WHERE j.created_by=? AND (? IS NULL OR j.id=?)
               ORDER BY j.title,d.submitted_at DESC""",
            (user["id"], job_id, job_id),
        ).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = "Applicants"
    headers = ["Application ID","Candidate Name","Email","Phone","Application Status",
               "Submitted At (UTC)","Resume File","JD-to-Resume Match Score (%)",
               "Job ID","Job Title","Job Location","Work Arrangement","Employment Type",
               "Work Authorization","Required Experience","Required Skills"]
    ws.append(headers)
    for row in rows:
        values = [row["application_id"],row["name"],row["email"],row["phone"],row["status"],
                  row["created_at"],row["resume_name"],row["match_score"],row["job_id"],
                  row["job_title"],row["job_location"],row["work_arrangement"],
                  row["employment_type"],row["work_authorization"],row["experience"],row["skills"]]
        ws.append([("'" + str(v)) if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@"))
                   else (str(v) if v is not None else "") for v in values])

    follow = wb.create_sheet("Candidate Details")
    follow.append(["Application ID","Candidate Name","Contact","WhatsApp Number","Email",
                   "Technology","LinkedIn","DOB","Current Location","Current Visa",
                   "US Entry Date","Entry Visa","Updated Resume File","Details Submitted At (UTC)",
                   "Job ID","Job Title"])
    for row in details:
        values = [row["application_id"],row["candidate_name"],row["contact"],row["whatsapp_number"],
                  row["email"],row["technology"],row["linkedin"],row["dob"],row["current_location"],
                  row["current_visa"],row["us_entry_date"],row["entry_visa"],row["updated_resume_name"],
                  row["submitted_at"],row["job_id"],row["job_title"]]
        follow.append([("'" + str(v)) if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@"))
                       else (str(v) if v is not None else "") for v in values])

    req = wb.create_sheet("Job Requirements")
    req.append(["Job ID","Job Title","Location","Work Arrangement","Employment Type",
                "Work Authorization","Required Experience","Required Skills","Job Status","Full Job Description"])
    for job in jobs:
        req.append([job["id"],job["title"],job["location"],job["work_arrangement"],
                    job["employment_type"],job["work_authorization"],job["experience"],
                    ", ".join(json.loads(job["skills"] or "[]")),job["status"],job["description"]])

    for sheet in (ws, follow, req):
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17365D")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        sheet.row_dimensions[1].height = 32
        for col in sheet.columns:
            letter = col[0].column_letter
            sheet.column_dimensions[letter].width = min(max(max(len(str(c.value or "")) for c in col)+2,14),42)
    for row in req.iter_rows(min_row=2):
        row[-1].alignment = Alignment(wrap_text=True, vertical="top")

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    record_audit_event(user["id"], "applications.exported_xlsx", "applications", job_id)
    if job_id is not None:
        safe_title = re.sub(r"[^A-Za-z0-9_-]+", "-", jobs[0]["title"]).strip("-").lower() or "job"
        filename = f"{safe_title}-applicants.xlsx"
    else:
        filename = "tech-talent-usa-applicants-by-requirement.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Cache-Control":"private, no-store"}
    )


@router.get("/recruiter/applications/{application_id}/resume")
def recruiter_resume(application_id: int, user=Depends(require_recruiter)):
    with connect() as conn:
        row = conn.execute(
            """SELECT a.resume_name,a.resume_bytes FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE a.id=? AND j.created_by=?""", (application_id, user["id"])
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Application not found.")
    record_audit_event(user["id"], "application.resume_downloaded", "application", application_id)
    from fastapi.responses import Response
    media = "application/pdf" if row["resume_name"].lower().endswith(".pdf") else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(content=row["resume_bytes"], media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{row["resume_name"]}"',
                             "Cache-Control": "private, no-store"})

@router.get("/health")
def recruitment_health():
    return {
        "status": "ok",
        "store": "postgresql" if RECRUITMENT_DATABASE_URL else "isolated_local_sqlite",
        "persistent_storage_configured": bool(RECRUITMENT_DATABASE_URL),
        "real_candidate_data_enabled": False,
    }


@router.post("/recruiter/applications/{application_id}/analyze")
def analyze_application(application_id: int, user=Depends(require_recruiter)):
    """Run or retry deterministic resume parsing/matching for an authorized application."""
    import json
    from matching import extract_resume_text, score_resume
    with connect() as conn:
        row = conn.execute(
            """SELECT a.id,a.resume_name,a.resume_bytes,j.skills
               FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE a.id=? AND j.created_by=?""",
            (application_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Application not found.")
    try:
        text = extract_resume_text(row["resume_name"], row["resume_bytes"])
        if not text.strip():
            raise ValueError("No selectable text could be extracted.")
        result = score_resume(text, json.loads(row["skills"]))
        status = "analyzed"
    except Exception:
        result = {"engine": "deterministic-keyword-v1", "score": None, "skills": [],
                  "limitations": ["Parsing failed or no selectable text was found. Manual review is required."]}
        text = ""
        status = "needs_manual_review"
    with connect() as conn:
        conn.execute(
            "UPDATE applications SET resume_text=?,status=?,match_score=?,match_details=? WHERE id=?",
            (text, status, result.get("score"), json.dumps(result), application_id),
        )
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (user["id"], "application.analyzed", "application", application_id, now_iso()),
        )
    return {"application_id": application_id, "status": status, "matching": result}


@router.get("/recruiter/jobs")
def recruiter_jobs(user=Depends(require_recruiter)):
    import json
    with connect() as conn:
        rows = conn.execute(
            """SELECT j.id,j.title,j.location,j.description,j.skills,j.work_arrangement,j.employment_type,j.work_authorization,j.experience,j.status,j.created_at,
                      COUNT(a.id) AS applications_count
               FROM jobs j LEFT JOIN applications a ON a.job_id=j.id
               WHERE j.created_by=? GROUP BY j.id ORDER BY j.created_at DESC""",
            (user["id"],),
        ).fetchall()
    return [{**dict(r), "skills": json.loads(r["skills"])} for r in rows]


@router.get("/recruiter/me")
def recruiter_me(user=Depends(require_recruiter)):
    return {"id": user["id"], "email": user["email"], "role": user["role"]}


@router.get("/recruiter/applications/{application_id}")
def recruiter_application_detail(application_id: int, user=Depends(require_recruiter)):
    import json
    with connect() as conn:
        row = conn.execute(
            """SELECT a.id,a.job_id,a.name,a.email,a.phone,a.status,a.match_score,a.match_details,
                      a.created_at,a.resume_name,a.resume_text,j.title AS job_title,
                      j.location AS job_location,j.description AS job_description,j.skills AS required_skills,
                      j.work_arrangement,j.employment_type,j.work_authorization,j.experience
               FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE a.id=? AND j.created_by=?""",
            (application_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Application not found.")
    record_audit_event(user["id"], "application.viewed", "application", application_id)
    result = dict(row)
    result["matching_details"] = json.loads(result.pop("match_details")) if result.get("match_details") else None
    resume_text = result.pop("resume_text", "") or ""
    # ATS readiness is a transparent text/readability checklist, not a vendor ATS score.
    checks = {
        "Readable text extracted": len(resume_text.strip()) >= 200,
        "Contact information detected": bool(re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", resume_text)),
        "Experience section detected": bool(re.search(r"\b(experience|employment|work history)\b", resume_text, re.I)),
        "Education section detected": bool(re.search(r"\b(education|academic|university|college)\b", resume_text, re.I)),
        "Skills section detected": bool(re.search(r"\b(skills|technical skills|technologies)\b", resume_text, re.I)),
    }
    result["ats_readiness"] = {"score": round(sum(checks.values()) / len(checks) * 100),
                               "checks": [{"label": label, "passed": passed} for label, passed in checks.items()],
                               "notice": "A document-structure/readability checklist only; not a score from an external ATS vendor."}
    result["required_skills"] = json.loads(result["required_skills"])
    return result


class ApplicationStatusUpdate(BaseModel):
    status: str = Field(pattern="^(received|reviewed|under_review|shortlisted|rejected|contacted|interview|on_hold|not_selected|hired)$")


@router.patch("/recruiter/applications/{application_id}/status")
def update_application_status(application_id: int, payload: ApplicationStatusUpdate, user=Depends(require_recruiter)):
    with connect() as conn:
        cur = conn.execute(
            """UPDATE applications SET status=? WHERE id=? AND job_id IN
               (SELECT id FROM jobs WHERE created_by=?)""",
            (payload.status, application_id, user["id"]),
        )
        if cur.rowcount != 1:
            raise HTTPException(status_code=404, detail="Application not found.")
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (user["id"], "application.status_changed:" + payload.status, "application", application_id, now_iso()),
        )
    return {"success": True, "status": payload.status}


@router.post("/recruiter/applications/{application_id}/report/revoke")
def revoke_candidate_report(application_id: int, user=Depends(require_recruiter)):
    with connect() as conn:
        owned = conn.execute(
            """SELECT a.id FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE a.id=? AND j.created_by=?""",
            (application_id, user["id"]),
        ).fetchone()
        if not owned:
            raise HTTPException(status_code=404, detail="Application not found.")
        conn.execute(
            "UPDATE candidate_report_tokens SET revoked_at=? WHERE application_id=? AND revoked_at IS NULL",
            (now_iso(), application_id),
        )
        conn.execute(
            "INSERT INTO recruitment_audit(recruiter_id,action,target_type,target_id,created_at) VALUES(?,?,?,?,?)",
            (user["id"], "candidate_report.revoked", "application", application_id, now_iso()),
        )
    return {"success": True, "message": "Candidate report links revoked."}
# ---------------------------------------------------------------------------
# Resume Intelligence — individual JD-to-candidate workflow
# ---------------------------------------------------------------------------
@router.post("/resume-intelligence/analyze")
async def analyze_resume_intelligence(
    jd_text: str = Form(...),
    required_skills: str = Form(default=""),
    resume_file: UploadFile = File(...),
    user=Depends(require_recruiter),
):
    """Analyze one candidate resume against one JD with traceable text evidence."""
    from matching import extract_resume_text, score_resume, suggest_jd_skills
    filename = Path(resume_file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Candidate resume must be PDF or DOCX.")
    resume_bytes = await resume_file.read(MAX_RESUME_BYTES + 1)
    if len(resume_bytes) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="Candidate resume must be 5 MB or smaller.")
    valid = resume_bytes.startswith(b"%PDF-") if suffix == ".pdf" else resume_bytes.startswith(b"PK\x03\x04")
    if not valid:
        raise HTTPException(status_code=400, detail="File signature does not match the selected resume type.")
    jd = jd_text.strip()
    if len(jd) < 20:
        raise HTTPException(status_code=422, detail="Enter or extract at least 20 characters of job description text.")
    if len(jd) > 30000:
        raise HTTPException(status_code=413, detail="Job description text must be 30,000 characters or fewer.")
    try:
        resume_text = extract_resume_text(filename, resume_bytes)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read this resume. Use a text-based PDF or DOCX.")
    if len(resume_text.strip()) < 20:
        raise HTTPException(status_code=422, detail="No readable resume text was found. Scanned PDFs need OCR before analysis.")
    requested = [item.strip() for item in re.split(r"[,;\n]", required_skills) if item.strip()]
    skills = requested[:80] if requested else suggest_jd_skills(jd)
    if not skills:
        raise HTTPException(status_code=422, detail="No recognized skills were found. Enter the required skills separated by commas.")
    result = score_resume(resume_text, skills)
    result["skills"] = [
        {**item, "status": ("Supported" if item["status"] == "Matched" else
                            "Needs confirmation" if item["status"] == "Partially matched" else
                            "Not identified")}
        for item in result["skills"]
    ]
    lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
    supported_terms = [item["skill"].lower() for item in result["skills"] if item["status"] == "Supported"]
    relevant = [line for line in lines if any(term in line.lower() for term in supported_terms)]
    result.update({
        "filename": filename,
        "resume_text": resume_text,
        "jd_skills_used": skills,
        "relevant_existing_lines": relevant[:80],
        "draft_note": "The suggested draft can only reorganize existing resume text. No new experience, skills, employers, dates, achievements or metrics are added.",
        "engine_notice": "This first release uses deterministic keyword/alias matching and evidence snippets. It does not call an external generative-AI service or claim semantic understanding."
    })
    return result


@router.post("/resume-intelligence/draft")
async def create_resume_intelligence_draft(
    jd_text: str = Form(...),
    required_skills: str = Form(default=""),
    resume_file: UploadFile = File(...),
    draft_text: str = Form(default=""),
    user=Depends(require_recruiter),
):
    """Create a DOCX from the recruiter-reviewed editable resume draft."""
    import io
    from docx import Document
    from docx.shared import Inches, Pt
    from matching import extract_resume_text, score_resume, suggest_jd_skills

    filename = Path(resume_file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Candidate resume must be PDF or DOCX.")
    data = await resume_file.read(MAX_RESUME_BYTES + 1)
    if len(data) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="Candidate resume must be 5 MB or smaller.")
    valid = data.startswith(b"%PDF-") if suffix == ".pdf" else data.startswith(b"PK\x03\x04")
    if not valid:
        raise HTTPException(status_code=400, detail="File signature does not match the selected resume type.")
    jd = jd_text.strip()
    if len(jd) < 20 or len(jd) > 30000:
        raise HTTPException(status_code=422, detail="Provide a job description between 20 and 30,000 characters.")
    try:
        source = extract_resume_text(filename, data)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read this resume. Use a text-based PDF or DOCX.")
    requested = [item.strip() for item in re.split(r"[,;\n]", required_skills) if item.strip()]
    skills = requested[:80] if requested else suggest_jd_skills(jd)
    if not skills:
        raise HTTPException(status_code=422, detail="Enter required skills before generating a review draft.")
    if draft_text.strip():
        if len(draft_text) > 60000:
            raise HTTPException(status_code=413, detail="Updated resume draft must be 60,000 characters or fewer.")
        ordered = [line.rstrip() for line in draft_text.splitlines()]
    else:
        analysis = score_resume(source, skills)
        supported = [item["skill"].lower() for item in analysis["skills"] if item["status"] == "Matched"]
        lines = [line.strip() for line in source.splitlines() if line.strip()]
        relevant = [line for line in lines if any(term in line.lower() for term in supported)]
        remaining = [line for line in lines if line not in relevant]
        ordered = relevant + remaining

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)
    normal = document.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(9.5)
    for line in ordered:
        if line.strip():
            document.add_paragraph(line)
    output = io.BytesIO()
    document.save(output)
    output.seek(0)
    from fastapi.responses import StreamingResponse
    safe_base = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(filename).stem).strip("-") or "candidate"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{safe_base}-jd-review-draft.docx"'}
    )


# Candidate profile inbox ---------------------------------------------------
# Public profile submissions live in the website enquiries database, separate
# from job applications. These recruiter-only read endpoints expose only the
# minimum metadata needed to review a profile and stream its resume on demand.
def _website_candidate_profiles(profile_id: int | None = None, include_resume: bool = False):
    import main as website_main

    columns = (
        "id, contact AS name, email, phone, whatsapp_number, experience, "
        "location, skills, message, resume_filename, created_at"
    )
    if include_resume:
        columns += ", resume_data"
    sql = (
        f"SELECT {columns} FROM enquiries "
        "WHERE enquiry_type='candidate_profile'"
    )
    params = ()
    if profile_id is not None:
        sql += " AND id=%s" if website_main.POOL is not None else " AND id=?"
        params = (profile_id,)
    sql += " ORDER BY created_at DESC"
    if profile_id is not None:
        sql += " LIMIT 1"

    if website_main.POOL is not None:
        with website_main.POOL.connection() as conn:
            cursor = conn.execute(sql, params)
            names = [column.name for column in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]

    with sqlite3.connect(website_main.SQLITE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


@router.get("/recruiter/profiles")
def recruiter_candidate_profiles(user=Depends(require_recruiter)):
    profiles = _website_candidate_profiles()
    record_audit_event(user["id"], "candidate_profile.list", "candidate_profile")
    safe_profiles = []
    for profile in profiles:
        profile["has_resume"] = bool(profile.get("resume_filename"))
        safe_profiles.append(profile)
    return safe_profiles


@router.get("/recruiter/profiles/{profile_id}")
def recruiter_candidate_profile_detail(profile_id: int, user=Depends(require_recruiter)):
    profiles = _website_candidate_profiles(profile_id)
    if not profiles:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")
    profile = profiles[0]
    record_audit_event(user["id"], "candidate_profile.view", "candidate_profile", profile_id)
    profile["has_resume"] = bool(profile.get("resume_filename"))
    return profile


@router.get("/recruiter/profiles/{profile_id}/resume")
def recruiter_candidate_profile_resume(profile_id: int, user=Depends(require_recruiter)):
    from fastapi.responses import Response

    profiles = _website_candidate_profiles(profile_id, include_resume=True)
    if not profiles or not profiles[0].get("resume_data"):
        raise HTTPException(status_code=404, detail="Candidate resume not found.")
    profile = profiles[0]
    record_audit_event(user["id"], "candidate_profile.resume_download", "candidate_profile", profile_id)
    filename = Path(str(profile.get("resume_filename") or "candidate-resume").replace("\\\\", "/")).name
    filename = re.sub(r"[^A-Za-z0-9._ -]", "_", filename).strip(" .")[:180] or "candidate-resume"
    media_type = (
        "application/pdf" if filename.lower().endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=profile["resume_data"],
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# Client staffing requests --------------------------------------------------
class StaffingRequestUpdate(BaseModel):
    status: str = Field(..., pattern="^(new|reviewing|in_progress|filled|closed)$")
    internal_notes: str = Field(default="", max_length=3000)


def _website_staffing_requests(request_id: int | None = None, include_jd: bool = False):
    import main as website_main

    columns = (
        "id, company, contact, email, phone, job_title, skills, experience, "
        "location, positions, message, work_arrangement, employment_type, "
        "jd_filename, staffing_status, staffing_internal_notes, staffing_updated_at, created_at"
    )
    if include_jd:
        columns += ", jd_data"
    sql = f"SELECT {columns} FROM enquiries WHERE enquiry_type='staffing_request'"
    params = ()
    if request_id is not None:
        sql += " AND id=%s" if website_main.POOL is not None else " AND id=?"
        params = (request_id,)
    sql += " ORDER BY created_at DESC"
    if request_id is not None:
        sql += " LIMIT 1"

    if website_main.POOL is not None:
        with website_main.POOL.connection() as conn:
            cursor = conn.execute(sql, params)
            names = [column.name for column in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]

    with sqlite3.connect(website_main.SQLITE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


@router.get("/recruiter/staffing-requests")
def recruiter_staffing_requests(user=Depends(require_recruiter)):
    requests = _website_staffing_requests()
    record_audit_event(user["id"], "staffing_request.list", "staffing_request")
    for item in requests:
        item["has_jd"] = bool(item.get("jd_filename"))
    return requests


@router.get("/recruiter/staffing-requests/{request_id}")
def recruiter_staffing_request_detail(request_id: int, user=Depends(require_recruiter)):
    requests = _website_staffing_requests(request_id)
    if not requests:
        raise HTTPException(status_code=404, detail="Staffing request not found.")
    record_audit_event(user["id"], "staffing_request.view", "staffing_request", request_id)
    item = requests[0]
    item["has_jd"] = bool(item.get("jd_filename"))
    return item


@router.get("/recruiter/staffing-requests/{request_id}/jd")
def recruiter_staffing_request_jd(request_id: int, user=Depends(require_recruiter)):
    from fastapi.responses import Response

    requests = _website_staffing_requests(request_id, include_jd=True)
    if not requests or not requests[0].get("jd_data"):
        raise HTTPException(status_code=404, detail="Job description file not found.")
    item = requests[0]
    record_audit_event(user["id"], "staffing_request.jd_download", "staffing_request", request_id)
    filename = Path(str(item.get("jd_filename") or "job-description").replace("\\\\", "/")).name
    filename = re.sub(r"[^A-Za-z0-9._ -]", "_", filename).strip(" .")[:180] or "job-description"
    media_type = (
        "application/pdf" if filename.lower().endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=item["jd_data"],
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/recruiter/staffing-requests/{request_id}/status")
def update_recruiter_staffing_request_status(
    request_id: int,
    payload: StaffingRequestUpdate,
    user=Depends(require_recruiter),
):
    import main as website_main

    if website_main.POOL is not None:
        with website_main.POOL.connection() as conn:
            row = conn.execute(
                """UPDATE enquiries
                   SET staffing_status=%s, staffing_internal_notes=%s,
                       staffing_updated_at=CURRENT_TIMESTAMP
                   WHERE id=%s AND enquiry_type='staffing_request'
                   RETURNING id""",
                (payload.status, payload.internal_notes.strip(), request_id),
            ).fetchone()
            conn.commit()
    else:
        with sqlite3.connect(website_main.SQLITE_PATH) as conn:
            row = conn.execute(
                """UPDATE enquiries
                   SET staffing_status=?, staffing_internal_notes=?,
                       staffing_updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND enquiry_type='staffing_request'""",
                (payload.status, payload.internal_notes.strip(), request_id),
            )
            changed = row.rowcount
            row = (request_id,) if changed else None

    if not row:
        raise HTTPException(status_code=404, detail="Staffing request not found.")
    record_audit_event(user["id"], "staffing_request.status_update", "staffing_request", request_id)
    return {"success": True, "status": payload.status, "message": "Staffing request updated."}
