import asyncio
import hashlib
import hmac
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from recruitment import init_recruitment_store, router as recruitment_router
from notifications import process_outbox_event
from email_validation import is_valid_email_address

ROOT = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL")
SQLITE_PATH = os.getenv("DATABASE_PATH", str(ROOT / "local_enquiries.db"))
POOL = None
logger = logging.getLogger("tech_talent_usa")
# Uvicorn's default access formatter logs the raw request target, including query strings.
# Disable it and emit route-template-only request logs below.
logging.getLogger("uvicorn.access").disabled = True

SCHEMA = """
CREATE TABLE IF NOT EXISTS enquiries (
    id BIGSERIAL PRIMARY KEY,
    enquiry_type VARCHAR(32) NOT NULL DEFAULT 'candidate_profile',
    company VARCHAR(160) NOT NULL,
    contact VARCHAR(120) NOT NULL,
    email VARCHAR(254) NOT NULL,
    phone VARCHAR(30) NOT NULL,
    job_title VARCHAR(160) NOT NULL,
    skills TEXT NOT NULL,
    experience VARCHAR(80) NOT NULL DEFAULT '',
    location VARCHAR(160) NOT NULL DEFAULT '',
    positions INTEGER NOT NULL CHECK (positions > 0),
    message TEXT NOT NULL DEFAULT '',
    consent BOOLEAN NOT NULL DEFAULT FALSE,
    work_arrangement VARCHAR(40) NOT NULL DEFAULT '',
    employment_type VARCHAR(40) NOT NULL DEFAULT '',
    jd_filename VARCHAR(255) NOT NULL DEFAULT '',
    jd_content_type VARCHAR(120) NOT NULL DEFAULT '',
    jd_data BYTEA,
    staffing_status VARCHAR(32) NOT NULL DEFAULT 'new',
    staffing_internal_notes TEXT NOT NULL DEFAULT '',
    staffing_updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_enquiries_created_at ON enquiries (created_at DESC);
CREATE TABLE IF NOT EXISTS enquiry_retention_runs (
    id BIGSERIAL PRIMARY KEY,
    executed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cutoff_at TIMESTAMPTZ NOT NULL,
    retention_days INTEGER NOT NULL,
    records_deleted INTEGER NOT NULL,
    mode VARCHAR(16) NOT NULL
);
CREATE TABLE IF NOT EXISTS notification_outbox (
    id BIGSERIAL PRIMARY KEY,
    enquiry_id BIGINT NOT NULL REFERENCES enquiries(id) ON DELETE CASCADE,
    event_type VARCHAR(32) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    locked_at TIMESTAMPTZ,
    last_error_code VARCHAR(80),
    provider_message_id VARCHAR(120),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMPTZ,
    UNIQUE(enquiry_id,event_type)
);
CREATE INDEX IF NOT EXISTS idx_notification_outbox_due
    ON notification_outbox(status,next_attempt_at);
CREATE TABLE IF NOT EXISTS request_rate_limits (
    bucket_key TEXT NOT NULL,
    action TEXT NOT NULL,
    window_start BIGINT NOT NULL,
    attempts INTEGER NOT NULL,
    PRIMARY KEY (bucket_key, action)
);
CREATE INDEX IF NOT EXISTS idx_request_rate_limits_window ON request_rate_limits (window_start);
"""

class Enquiry(BaseModel):
    company: str = Field(min_length=2, max_length=160)
    contact: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    job_title: str = Field(min_length=2, max_length=160)
    skills: str = Field(min_length=2, max_length=1000)
    experience: str = Field(default="", max_length=80)
    location: str = Field(default="", max_length=160)
    positions: int = Field(ge=1, le=500)
    message: str = Field(default="", max_length=3000)

def init_sqlite():
    with sqlite3.connect(SQLITE_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS enquiries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_type TEXT NOT NULL DEFAULT 'candidate_profile',
            company TEXT NOT NULL, contact TEXT NOT NULL, email TEXT NOT NULL,
            phone TEXT NOT NULL, job_title TEXT NOT NULL, skills TEXT NOT NULL,
            experience TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
            positions INTEGER NOT NULL, message TEXT NOT NULL DEFAULT '',
            work_arrangement TEXT NOT NULL DEFAULT '', employment_type TEXT NOT NULL DEFAULT '',
            jd_filename TEXT NOT NULL DEFAULT '', jd_content_type TEXT NOT NULL DEFAULT '',
            jd_data BLOB,
            staffing_status TEXT NOT NULL DEFAULT 'new',
            staffing_internal_notes TEXT NOT NULL DEFAULT '',
            staffing_updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_enquiries_created_at ON enquiries(created_at)")
        conn.execute("""CREATE TABLE IF NOT EXISTS enquiry_retention_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            executed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            cutoff_at TEXT NOT NULL,
            retention_days INTEGER NOT NULL,
            records_deleted INTEGER NOT NULL,
            mode TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS notification_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            next_attempt_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            locked_at TEXT,
            last_error_code TEXT,
            provider_message_id TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            sent_at TEXT,
            UNIQUE(enquiry_id,event_type)
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notification_outbox_due ON notification_outbox(status,next_attempt_at)")
        conn.execute("""CREATE TABLE IF NOT EXISTS request_rate_limits (
            bucket_key TEXT NOT NULL,
            action TEXT NOT NULL,
            window_start INTEGER NOT NULL,
            attempts INTEGER NOT NULL,
            PRIMARY KEY (bucket_key, action)
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_request_rate_limits_window ON request_rate_limits(window_start)")
        existing = {row[1] for row in conn.execute("PRAGMA table_info(enquiries)").fetchall()}
        for column, definition in (
            ("enquiry_type", "TEXT NOT NULL DEFAULT 'candidate_profile'"),
            ("work_arrangement", "TEXT NOT NULL DEFAULT ''"),
            ("employment_type", "TEXT NOT NULL DEFAULT ''"),
            ("jd_filename", "TEXT NOT NULL DEFAULT ''"),
            ("jd_content_type", "TEXT NOT NULL DEFAULT ''"),
            ("jd_data", "BLOB"),
            ("staffing_status", "TEXT NOT NULL DEFAULT 'new'"),
            ("staffing_internal_notes", "TEXT NOT NULL DEFAULT ''"),
            ("staffing_updated_at", "TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP"),
            ("whatsapp_number", "TEXT NOT NULL DEFAULT ''"),
            ("resume_filename", "TEXT NOT NULL DEFAULT ''"),
            ("resume_content_type", "TEXT NOT NULL DEFAULT ''"),
            ("resume_data", "BLOB"),
            ("consent", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in existing:
                conn.execute(f"ALTER TABLE enquiries ADD COLUMN {column} {definition}")

async def _notification_worker_loop() -> None:
    """Run durable notification outboxes on the existing web service instance.

    This avoids a second Render service and keeps delivery credentials in the
    existing service environment. Database claims/idempotency protect retries.
    """
    from notifications import dispatch_pending_notifications
    from recruitment_notifications import dispatch_pending_application_notifications

    interval = max(30, int(os.getenv("NOTIFICATION_WORKER_INTERVAL_SECONDS", "60")))
    while True:
        try:
            profile_count, application_count = await asyncio.gather(
                asyncio.to_thread(dispatch_pending_notifications, 100),
                asyncio.to_thread(dispatch_pending_application_notifications, 100),
            )
            if profile_count or application_count:
                logger.info(
                    "Notification worker scanned profile_events=%s application_events=%s",
                    profile_count, application_count,
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Notification worker iteration failed")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global POOL
    notification_task = None
    init_recruitment_store()
    if DATABASE_URL:
        from psycopg_pool import ConnectionPool
        connection_string = DATABASE_URL.replace("postgres://", "postgresql://", 1)
        POOL = ConnectionPool(
            conninfo=connection_string,
            min_size=int(os.getenv("DB_POOL_MIN", "1")),
            max_size=int(os.getenv("DB_POOL_MAX", "3")),
            timeout=10,
            # Neon/serverless PostgreSQL may close idle SSL sessions. Validate
            # pooled connections before handing them to request handlers.
            check=ConnectionPool.check_connection,
            # Recycle connections regularly so stale sessions are not reused.
            max_lifetime=300,
            max_idle=60,
            reconnect_timeout=30,
            open=False,
        )
        POOL.open()
        with POOL.connection() as conn:
            conn.execute(SCHEMA)
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS whatsapp_number VARCHAR(30) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS resume_filename VARCHAR(255) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS resume_content_type VARCHAR(120) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS resume_data BYTEA")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS consent BOOLEAN NOT NULL DEFAULT FALSE")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS enquiry_type VARCHAR(32) NOT NULL DEFAULT 'candidate_profile'")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS work_arrangement VARCHAR(40) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS employment_type VARCHAR(40) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS jd_filename VARCHAR(255) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS jd_content_type VARCHAR(120) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS jd_data BYTEA")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS staffing_status VARCHAR(32) NOT NULL DEFAULT 'new'")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS staffing_internal_notes TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE enquiries ADD COLUMN IF NOT EXISTS staffing_updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP")
            conn.commit()
    else:
        init_sqlite()
    if os.getenv("ENABLE_STARTUP_DATA_AUDIT", "").strip().lower() in {"1", "true", "yes"}:
        try:
            from scripts.audit_recruiter_job_ownership import run_ownership_audit
            from scripts.retention_cleanup import run_retention

            retention_result = await asyncio.to_thread(run_retention, execute=False)
            ownership_result = await asyncio.to_thread(run_ownership_audit)
            logger.info(
                "Read-only startup data audit completed; retention=%s ownership=%s",
                retention_result, ownership_result,
            )
        except Exception:
            logger.exception("Read-only startup data audit failed; no records were changed")
    if os.getenv("ENABLE_NOTIFICATION_WORKER", "").strip().lower() in {"1", "true", "yes"}:
        notification_task = asyncio.create_task(_notification_worker_loop())
        logger.info("Durable notification worker enabled")
    try:
        yield
    finally:
        if notification_task:
            notification_task.cancel()
            try:
                await notification_task
            except asyncio.CancelledError:
                pass
        if POOL:
            POOL.close()
            POOL = None

app = FastAPI(title="Tech Talent USA", lifespan=lifespan)
app.include_router(recruitment_router)

@app.middleware("http")
async def safe_request_logging(request: Request, call_next):
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        route = request.scope.get("route")
        route_template = getattr(route, "path", "/unmatched")
        logger.exception(
            "http_request_failed method=%s route=%s",
            request.method, route_template,
        )
        raise
    route = request.scope.get("route")
    route_template = getattr(route, "path", "/unmatched")
    duration_ms = round((time.perf_counter() - started) * 1000)
    logger.info(
        "http_request method=%s route=%s status=%s duration_ms=%s",
        request.method, route_template, response.status_code, duration_ms,
    )
    return response


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'self'; object-src 'none'; "
        "frame-ancestors 'none'; form-action 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: https:; connect-src 'self'; upgrade-insecure-requests"
    )
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    sensitive_api = request.url.path.startswith("/api/v1/recruitment")
    sensitive_page = request.url.path in {"/application", "/candidate-details", "/candidate-report"}
    if sensitive_api or sensitive_page:
        response.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    if sensitive_page:
        response.headers["Referrer-Policy"] = "no-referrer"
    return response
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.get("/about", response_class=HTMLResponse)
def about_page():
    return (ROOT / "static" / "about.html").read_text(encoding="utf-8")

@app.get("/services", response_class=HTMLResponse)
def services_page():
    return (ROOT / "static" / "career-areas.html").read_text(encoding="utf-8")

@app.get("/how-we-work", response_class=HTMLResponse)
def process_page():
    return (ROOT / "static" / "how-we-work.html").read_text(encoding="utf-8")

@app.get("/present-future", response_class=HTMLResponse)
def present_future_page():
    return (ROOT / "static" / "present-future.html").read_text(encoding="utf-8")

@app.get("/job-requirements", response_class=HTMLResponse)
def job_requirements_page():
    """Public candidate-facing job requirements and resume matching page."""
    return (ROOT / "static" / "present-future.html").read_text(encoding="utf-8")

@app.get("/contact", response_class=HTMLResponse)
def contact_page():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/staffing-request", response_class=HTMLResponse)
def staffing_request_page():
    return (ROOT / "static" / "staffing-request.html").read_text(encoding="utf-8")

@app.get("/careers", response_class=HTMLResponse)
def recruitment_careers_page():
    return (ROOT / "static" / "careers.html").read_text(encoding="utf-8")

@app.get("/apply", response_class=HTMLResponse)
def recruitment_apply_page():
    return (ROOT / "static" / "apply.html").read_text(encoding="utf-8")

@app.get("/recruiterworkspace", response_class=HTMLResponse)
def recruiter_workspace_page():
    """Serve the recruiter workspace without browser caching during auth/session bootstrap."""
    response = HTMLResponse((ROOT / "static" / "recruiter.html").read_text(encoding="utf-8"))
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

@app.get("/recruiter", include_in_schema=False)
def recruiter_dashboard_legacy_redirect():
    """Keep the previous recruiter URL working."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/recruiterworkspace", status_code=308)

@app.get("/application", response_class=HTMLResponse)
def recruiter_application_detail_page():
    """Dedicated recruiter-only applicant detail shell; API data remains authenticated."""
    return (ROOT / "static" / "applicant-detail.html").read_text(encoding="utf-8")

@app.get("/candidate-details", response_class=HTMLResponse)
def candidate_details_page():
    return (ROOT / "static" / "candidate-details.html").read_text(encoding="utf-8")

@app.get("/candidate-report", response_class=HTMLResponse)
def candidate_report_page():
    return (ROOT / "static" / "candidate-report.html").read_text(encoding="utf-8")

@app.get("/privacy", response_class=HTMLResponse)
def privacy_page():
    return (ROOT / "static" / "privacy.html").read_text(encoding="utf-8")

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")

@app.head("/")
def home_health_probe():
    return Response(status_code=200)

@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    """Publish crawler guidance while keeping recruiter and candidate data private."""
    content = "User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /recruiterworkspace\nDisallow: /recruiter\nDisallow: /application\nDisallow: /candidate-details\nDisallow: /candidate-report\nDisallow: /resume-intelligence\nSitemap: https://techtalentusa.com/sitemap.xml\n"
    return Response(content=content, media_type="text/plain; charset=utf-8")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml():
    """Expose only public, indexable website pages to search crawlers."""
    public_paths = (
        "/", "/about", "/services", "/how-we-work", "/present-future",
        "/job-requirements", "/contact", "/staffing-request", "/careers", "/apply", "/privacy",
    )
    urls = "".join(
        f"<url><loc>https://techtalentusa.com{path}</loc></url>"
        for path in public_paths
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{urls}</urlset>"
    )
    return Response(content=xml, media_type="application/xml; charset=utf-8")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "Tech Talent USA",
        "database": "postgres" if POOL is not None else "sqlite_preview_store",
    }

def consume_main_rate_limit(action: str, client_ip: str, limit: int, window_seconds: int, detail: str):
    """Atomically enforce a shared rate limit using the website's persistent database."""
    pepper = os.getenv("RATE_LIMIT_PEPPER") or os.getenv("RECRUITMENT_TOKEN_PEPPER")
    if not pepper or len(pepper) < 32:
        logger.error("Rate limiting unavailable: RATE_LIMIT_PEPPER/RECRUITMENT_TOKEN_PEPPER is missing or too short.")
        raise HTTPException(status_code=503, detail="Submissions are temporarily unavailable. Please try again later.")
    bucket_key = hmac.new(
        pepper.encode("utf-8"),
        f"{action}:{client_ip}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    window_start = int(time.time() // window_seconds) * window_seconds
    sql = """INSERT INTO request_rate_limits(bucket_key,action,window_start,attempts)
             VALUES(%s,%s,%s,1)
             ON CONFLICT(bucket_key,action) DO UPDATE SET
               window_start=CASE WHEN request_rate_limits.window_start=EXCLUDED.window_start
                                  THEN request_rate_limits.window_start ELSE EXCLUDED.window_start END,
               attempts=CASE WHEN request_rate_limits.window_start=EXCLUDED.window_start
                             THEN request_rate_limits.attempts+1 ELSE 1 END
             RETURNING attempts"""
    if POOL is not None:
        with POOL.connection() as conn:
            row = conn.execute(sql, (bucket_key, action, window_start)).fetchone()
            conn.execute("DELETE FROM request_rate_limits WHERE window_start < %s", (window_start - 86400,))
            conn.commit()
            attempts = row[0]
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            row = conn.execute(
                sql.replace("%s", "?"), (bucket_key, action, window_start)
            ).fetchone()
            conn.execute("DELETE FROM request_rate_limits WHERE window_start < ?", (window_start - 86400,))
            attempts = row[0]
    if attempts > limit:
        retry_after = max(1, window_start + window_seconds - int(time.time()))
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


@app.post("/api/enquiries", status_code=201)
async def submit_enquiry(
    request: Request,
    background_tasks: BackgroundTasks,
    name: str = Form(..., min_length=2, max_length=120),
    email: str = Form(..., max_length=254),
    phone: str = Form(..., min_length=7, max_length=30),
    whatsapp_number: str = Form("", max_length=30),
    experience: str = Form("", max_length=80),
    location: str = Form("", max_length=160),
    skills: str = Form(..., min_length=2, max_length=1000),
    message: str = Form("", max_length=3000),
    consent: bool = Form(False),
    website: str = Form("", max_length=300),
    match_job_id: str = Form("", max_length=32),
    resume: Optional[UploadFile] = File(None),
):
    if website.strip():
        raise HTTPException(status_code=400, detail="Unable to process this submission.")
    if not consent:
        raise HTTPException(status_code=422, detail="Please confirm the privacy notice before submitting.")
    client_ip = request.client.host if request.client else "unknown"
    consume_main_rate_limit(
        "candidate-profile", client_ip, 5, 600,
        "Too many submissions. Please wait a few minutes and try again.",
    )
    if not is_valid_email_address(email.strip()):
        raise HTTPException(status_code=422, detail="Please enter a valid email address.")

    resume_bytes = None
    resume_filename = ""
    resume_content_type = ""
    if resume and resume.filename:
        resume_filename = Path(resume.filename).name
        extension = Path(resume_filename).suffix.lower()
        if extension not in {".pdf", ".docx"}:
            raise HTTPException(status_code=400, detail="Resume must be a PDF or DOCX file.")
        resume_bytes = await resume.read(5 * 1024 * 1024 + 1)
        if len(resume_bytes) > 5 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Resume file must be 5 MB or smaller.")
        if extension == ".pdf":
            if not resume_bytes.startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail="The uploaded file does not appear to be a valid PDF.")
            resume_content_type = "application/pdf"
        else:
            if not resume_bytes.startswith(b"PK\x03\x04"):
                raise HTTPException(status_code=400, detail="The uploaded file does not appear to be a valid DOCX document.")
            resume_content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    if match_job_id.strip():
        try:
            selected_job_id = int(match_job_id)
        except ValueError:
            raise HTTPException(status_code=422, detail="Please select a valid published job.")
        from recruitment import connect as connect_recruitment
        with connect_recruitment() as recruitment_conn:
            selected_job = recruitment_conn.execute(
                "SELECT id FROM jobs WHERE id=? AND status='published'",
                (selected_job_id,),
            ).fetchone()
        if not selected_job:
            raise HTTPException(status_code=422, detail="That job is no longer available. Refresh the jobs list and try again.")

    values = {
        "name": name.strip(),
        "email": email.strip(),
        "phone": phone.strip(),
        "whatsapp_number": whatsapp_number.strip(),
        "experience": experience.strip(),
        "location": location.strip(),
        "skills": skills.strip(),
        "message": message.strip(),
        "resume_filename": resume_filename,
        "consent": consent,
    }

    outbox_ids = []
    # A role-specific application has its own durable notification outbox.
    # Do not enqueue duplicate generic profile emails for the same submission.
    event_types = [] if match_job_id.strip() else ["admin_profile", "candidate_ack"]
    if POOL is not None:
        with POOL.connection() as conn:
            row = conn.execute(
                """INSERT INTO enquiries
                (company, contact, email, phone, job_title, skills, experience, location,
                 positions, message, whatsapp_number, resume_filename, resume_content_type, resume_data, consent)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (
                    "Candidate profile", values["name"], values["email"], values["phone"],
                    "Candidate registration", values["skills"], values["experience"],
                    values["location"], 1, values["message"], values["whatsapp_number"],
                    resume_filename, resume_content_type, resume_bytes, consent,
                ),
            ).fetchone()
            enquiry_id = row[0]
            for event_type in event_types:
                queued = conn.execute(
                    """INSERT INTO notification_outbox(enquiry_id,event_type)
                       VALUES(%s,%s) RETURNING id""",
                    (enquiry_id, event_type),
                ).fetchone()
                outbox_ids.append(queued[0])
            conn.commit()
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            cur = conn.execute(
                """INSERT INTO enquiries
                (company, contact, email, phone, job_title, skills, experience, location,
                 positions, message, whatsapp_number, resume_filename, resume_content_type, resume_data, consent)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    "Candidate profile", values["name"], values["email"], values["phone"],
                    "Candidate registration", values["skills"], values["experience"],
                    values["location"], 1, values["message"], values["whatsapp_number"],
                    resume_filename, resume_content_type, resume_bytes, int(consent),
                ),
            )
            enquiry_id = cur.lastrowid
            for event_type in event_types:
                queued = conn.execute(
                    "INSERT INTO notification_outbox(enquiry_id,event_type) VALUES(?,?)",
                    (enquiry_id, event_type),
                )
                outbox_ids.append(queued.lastrowid)

    for outbox_id in outbox_ids:
        background_tasks.add_task(process_outbox_event, outbox_id)
    return {"success": True, "enquiry_id": enquiry_id, "message": "Your profile has been received."}


@app.post("/api/staffing-requests", status_code=201)
async def submit_staffing_request(
    request: Request,
    background_tasks: BackgroundTasks,
    company: str = Form(..., min_length=2, max_length=160),
    contact: str = Form(..., min_length=2, max_length=120),
    email: str = Form(..., max_length=254),
    phone: str = Form(..., min_length=7, max_length=30),
    job_title: str = Form(..., min_length=2, max_length=160),
    skills: str = Form(..., min_length=2, max_length=1000),
    experience: str = Form("", max_length=80),
    location: str = Form(..., min_length=2, max_length=160),
    positions: int = Form(1, ge=1, le=500),
    work_arrangement: str = Form("Flexible", max_length=40),
    employment_type: str = Form("Contract", max_length=40),
    message: str = Form("", max_length=3000),
    consent: bool = Form(False),
    website: str = Form("", max_length=300),
    jd_file: Optional[UploadFile] = File(None),
):
    if website.strip():
        raise HTTPException(status_code=400, detail="Unable to process this submission.")
    if not consent:
        raise HTTPException(status_code=422, detail="Please confirm the privacy notice before submitting.")
    if not is_valid_email_address(email.strip()):
        raise HTTPException(status_code=422, detail="Please enter a valid business email address.")

    client_ip = request.client.host if request.client else "unknown"
    consume_main_rate_limit(
        "staffing-request", client_ip, 5, 3600,
        "Too many staffing requests. Please try again later.",
    )

    jd_bytes = None
    jd_filename = ""
    jd_content_type = ""
    if jd_file and jd_file.filename:
        jd_filename = Path(jd_file.filename.replace("\\\\", "/")).name
        extension = Path(jd_filename).suffix.lower()
        if extension not in {".pdf", ".docx"}:
            raise HTTPException(status_code=400, detail="Job description must be a PDF or DOCX file.")
        jd_bytes = await jd_file.read(10 * 1024 * 1024 + 1)
        if len(jd_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Job description file must be 10 MB or smaller.")
        if extension == ".pdf":
            if not jd_bytes.startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail="The uploaded file does not appear to be a valid PDF.")
            jd_content_type = "application/pdf"
        else:
            if not jd_bytes.startswith(b"PK\\x03\\x04"):
                raise HTTPException(status_code=400, detail="The uploaded file does not appear to be a valid DOCX document.")
            jd_content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    values = (
        "staffing_request", company.strip(), contact.strip(), email.strip(), phone.strip(),
        job_title.strip(), skills.strip(), experience.strip(), location.strip(), positions,
        message.strip(), consent, work_arrangement.strip(), employment_type.strip(),
        jd_filename, jd_content_type, jd_bytes,
    )
    outbox_ids = []
    if POOL is not None:
        with POOL.connection() as conn:
            row = conn.execute(
                """INSERT INTO enquiries
                (enquiry_type,company,contact,email,phone,job_title,skills,experience,location,
                 positions,message,consent,work_arrangement,employment_type,jd_filename,jd_content_type,jd_data)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id""",
                values,
            ).fetchone()
            request_id = row[0]
            for event_type in ("staffing_request_alert", "client_ack"):
                queued = conn.execute(
                    "INSERT INTO notification_outbox(enquiry_id,event_type) VALUES(%s,%s) RETURNING id",
                    (request_id, event_type),
                ).fetchone()
                outbox_ids.append(queued[0])
            conn.commit()
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            cur = conn.execute(
                """INSERT INTO enquiries
                (enquiry_type,company,contact,email,phone,job_title,skills,experience,location,
                 positions,message,consent,work_arrangement,employment_type,jd_filename,jd_content_type,jd_data)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                values,
            )
            request_id = cur.lastrowid
            for event_type in ("staffing_request_alert", "client_ack"):
                queued = conn.execute(
                    "INSERT INTO notification_outbox(enquiry_id,event_type) VALUES(?,?)",
                    (request_id, event_type),
                )
                outbox_ids.append(queued.lastrowid)

    for outbox_id in outbox_ids:
        background_tasks.add_task(process_outbox_event, outbox_id)
    return {
        "success": True,
        "request_id": request_id,
        "message": "Your staffing request has been received. Our team will contact you.",
    }
