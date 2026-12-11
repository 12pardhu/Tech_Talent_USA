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

ROOT = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL")
SQLITE_PATH = os.getenv("DATABASE_PATH", str(ROOT / "local_enquiries.db"))
POOL = None
logger = logging.getLogger("tech_talent_usa")

SCHEMA = """
CREATE TABLE IF NOT EXISTS enquiries (
    id BIGSERIAL PRIMARY KEY,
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
            company TEXT NOT NULL, contact TEXT NOT NULL, email TEXT NOT NULL,
            phone TEXT NOT NULL, job_title TEXT NOT NULL, skills TEXT NOT NULL,
            experience TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
            positions INTEGER NOT NULL, message TEXT NOT NULL DEFAULT '',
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
            ("whatsapp_number", "TEXT NOT NULL DEFAULT ''"),
            ("resume_filename", "TEXT NOT NULL DEFAULT ''"),
            ("resume_content_type", "TEXT NOT NULL DEFAULT ''"),
            ("resume_data", "BLOB"),
            ("consent", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in existing:
                conn.execute(f"ALTER TABLE enquiries ADD COLUMN {column} {definition}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    global POOL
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
            conn.commit()
    else:
        init_sqlite()
    yield
    if POOL:
        POOL.close()
        POOL = None

app = FastAPI(title="Tech Talent USA", lifespan=lifespan)
app.include_router(recruitment_router)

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
    content = "User-agent: *\\nAllow: /\\nDisallow: /api/\\nDisallow: /recruiterworkspace\\nDisallow: /recruiter\\nDisallow: /application\\nDisallow: /candidate-details\\nDisallow: /candidate-report\\nDisallow: /resume-intelligence\\nSitemap: https://techtalentusa.com/sitemap.xml\\n"
    return Response(content=content, media_type="text/plain; charset=utf-8")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml():
    """Expose only public, indexable website pages to search crawlers."""
    public_paths = (
        "/", "/about", "/services", "/how-we-work", "/present-future",
        "/job-requirements", "/contact", "/careers", "/apply", "/privacy",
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

def deliver_notification(payload: dict):
    """Send candidate profile notification through Resend, attaching an uploaded resume."""
    import html
    import json
    from datetime import datetime, timezone
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    api_key = os.getenv("RESEND_API_KEY")
    recipient = os.getenv("CONTACT_EMAIL", "info@techtalentusa.com").strip()
    if not api_key:
        logger.error("Candidate notification skipped: RESEND_API_KEY is not configured")
        return

    labels = [
        ("name", "Candidate Name"),
        ("email", "Email Address"),
        ("phone", "Phone Number"),
        ("whatsapp_number", "WhatsApp Number"),
        ("experience", "Years of Experience"),
        ("location", "Current Location"),
        ("skills", "Key Skills"),
        ("resume_filename", "Resume"),
        ("message", "Additional Details"),
    ]
    rows = []
    text_lines = ["TECH TALENT USA", "NEW CANDIDATE PROFILE", ""]
    for key, label in labels:
        value = str(payload.get(key) or "Not provided")
        text_lines.append(f"{label}: {value}")
        rows.append(
            '<tr><td style="padding:12px 14px;border-bottom:1px solid #e8edf3;color:#526174;font-size:13px;font-weight:600;width:36%;vertical-align:top;">'
            + html.escape(label) +
            '</td><td style="padding:12px 14px;border-bottom:1px solid #e8edf3;color:#172033;font-size:14px;vertical-align:top;">'
            + html.escape(value).replace("\n", "<br>") +
            '</td></tr>'
        )

    submitted_at = datetime.now(timezone.utc).strftime("%d %b %Y, %I:%M %p UTC")
    safe_name = html.escape(str(payload.get("name") or "Candidate"))
    html_body = f"""<!doctype html>
<html><body style="margin:0;padding:24px;background:#f3f6fa;font-family:Arial,Helvetica,sans-serif;color:#172033;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:680px;margin:0 auto;background:#fff;border:1px solid #e5eaf1;border-radius:12px;overflow:hidden;">
<tr><td style="padding:26px 30px;background:#10243a;color:#fff;"><div style="font-size:12px;letter-spacing:2px;font-weight:700;color:#b9d4f2;">TECH TALENT USA</div><div style="font-size:24px;font-weight:700;margin-top:9px;">New Candidate Profile</div><div style="font-size:13px;color:#d4dfeb;margin-top:7px;">A candidate has submitted their profile through your website.</div></td></tr>
<tr><td style="padding:24px 30px 10px;"><div style="font-size:17px;font-weight:700;color:#10243a;">{safe_name}</div><div style="font-size:12px;color:#64748b;margin-top:6px;">Received: {html.escape(submitted_at)}</div></td></tr>
<tr><td style="padding:18px 30px 28px;"><div style="font-size:15px;font-weight:700;color:#10243a;margin-bottom:10px;">Candidate details</div>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="border:1px solid #e8edf3;border-radius:8px;border-collapse:separate;border-spacing:0;">{''.join(rows)}</table>
<p style="font-size:12px;line-height:1.6;color:#7b8797;margin:20px 0 0;">This is an automated candidate registration notification from the Tech Talent USA website.</p></td></tr>
<tr><td style="padding:16px 30px;background:#f6f8fb;border-top:1px solid #e8edf3;font-size:11px;color:#7b8797;">Tech Talent USA · Candidate Profile Notification</td></tr></table></body></html>"""

    # Always notify the official Tech Talent USA inbox, while preserving
    # the existing primary and secondary admin notification recipients.
    internal_recipient = os.getenv("INTERNAL_NOTIFICATION_EMAIL", "pardhasaradhiganta02@gmail.com").strip()
    recipients = []
    for address in (recipient, "info@techtalentusa.com", internal_recipient):
        if address and address.lower() not in {item.lower() for item in recipients}:
            recipients.append(address)
    body = {
        "from": os.getenv("RESEND_FROM", "Tech Talent USA <onboarding@resend.dev>"),
        "to": recipients,
        "subject": f"New candidate profile: {payload.get('name', 'Website submission')}",
        "text": "\n".join(text_lines),
        "html": html_body,
    }
    if payload.get("email"):
        body["reply_to"] = payload["email"]
    if payload.get("resume_content_base64") and payload.get("resume_filename"):
        body["attachments"] = [{
            "filename": payload["resume_filename"],
            "content": payload["resume_content_base64"],
        }]

    request = Request(
        "https://api.resend.com/emails",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "TechTalentUSA/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
            logger.info("Resend accepted candidate profile notification; message_id=%s", result.get("id"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        logger.error("Resend rejected candidate notification: status=%s response=%s", exc.code, detail)
    except (URLError, TimeoutError, OSError):
        logger.exception("Resend HTTPS request failed while sending candidate notification")
    except Exception:
        logger.exception("Unexpected error while sending candidate notification")

    # Send a separate acknowledgement to the candidate after their profile
    # has been successfully stored. A failure here must not affect the admin
    # notification or the successful form submission response.
    candidate_email = str(payload.get("email") or "").strip()
    if candidate_email:
        candidate_name = html.escape(str(payload.get("name") or "there"))
        candidate_text = (
            f"Hi {payload.get('name') or 'there'},\n\n"
            "Thank you for submitting your profile to Tech Talent USA. "
            "We have successfully received your information"
            + (f" and your resume ({payload['resume_filename']})" if payload.get("resume_filename") else "")
            + ".\n\n"
            "Our recruiting team will review your profile and contact you if "
            "there is a suitable opportunity or if we need additional information. "
            "Please keep an eye on your inbox.\n\n"
            "Thank you,\nTech Talent USA Recruiting Team\n"
            "info@techtalentusa.com\nhttps://techtalentusa.com"
        )
        candidate_html = f"""<!doctype html>
<html><body style="margin:0;padding:24px;background:#f3f6fa;font-family:Arial,Helvetica,sans-serif;color:#172033;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:620px;margin:0 auto;background:#fff;border:1px solid #e5eaf1;border-radius:12px;overflow:hidden;">
<tr><td style="padding:28px 30px;background:#10243a;color:#fff;"><div style="font-size:12px;letter-spacing:2px;font-weight:700;color:#b9d4f2;">TECH TALENT USA</div><div style="font-size:24px;font-weight:700;margin-top:10px;">Thank you for registering!</div></td></tr>
<tr><td style="padding:28px 30px;"><p style="font-size:16px;">Hi {candidate_name},</p>
<p style="font-size:14px;line-height:1.7;color:#465568;">Thank you for submitting your profile to <strong>Tech Talent USA</strong>. We have successfully received your information{ " and your resume" if payload.get("resume_filename") else "" }.</p>
<p style="font-size:14px;line-height:1.7;color:#465568;">Our recruiting team will review your profile and contact you if there is a suitable opportunity or if we need any additional information.</p>
<p style="font-size:14px;line-height:1.7;color:#465568;">Please keep an eye on your inbox. We appreciate your interest in Tech Talent USA.</p>
<p style="font-size:14px;line-height:1.7;color:#465568;margin-top:26px;">Best regards,<br><strong>Tech Talent USA Recruiting Team</strong><br><a href="mailto:info@techtalentusa.com" style="color:#1769aa;">info@techtalentusa.com</a><br><a href="https://techtalentusa.com" style="color:#1769aa;">techtalentusa.com</a></p></td></tr>
<tr><td style="padding:16px 30px;background:#f6f8fb;border-top:1px solid #e8edf3;font-size:11px;color:#7b8797;">This is an automated confirmation that your profile was received. Please do not reply with sensitive personal information.</td></tr>
</table></body></html>"""
        candidate_body = {
            "from": os.getenv("RESEND_FROM", "Tech Talent USA <notifications@send.techtalentusa.com>"),
            "to": [candidate_email],
            "subject": "Thank you for registering with Tech Talent USA",
            "text": candidate_text,
            "html": candidate_html,
        }
        candidate_request = Request(
            "https://api.resend.com/emails",
            data=json.dumps(candidate_body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "TechTalentUSA/1.0",
            },
            method="POST",
        )
        try:
            with urlopen(candidate_request, timeout=20) as response:
                candidate_result = json.loads(response.read().decode("utf-8"))
                logger.info(
                    "Resend accepted candidate confirmation; message_id=%s",
                    candidate_result.get("id"),
                )
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            logger.error(
                "Resend rejected candidate confirmation: status=%s response=%s",
                exc.code,
                detail,
            )
        except (URLError, TimeoutError, OSError):
            logger.exception("Resend HTTPS request failed while sending candidate confirmation")
        except Exception:
            logger.exception("Unexpected error while sending candidate confirmation")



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
    resume: Optional[UploadFile] = File(None),
):
    import base64
    import re

    if website.strip():
        raise HTTPException(status_code=400, detail="Unable to process this submission.")
    if not consent:
        raise HTTPException(status_code=422, detail="Please confirm the privacy notice before submitting.")
    client_ip = request.client.host if request.client else "unknown"
    consume_main_rate_limit(
        "candidate-profile", client_ip, 5, 600,
        "Too many submissions. Please wait a few minutes and try again.",
    )
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email.strip()):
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
    event_types = ["admin_profile", "candidate_ack"]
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
