"""Durable, idempotent email outbox for public candidate profile submissions."""
from __future__ import annotations

import base64
import html
import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger("tech_talent_usa.notifications")
MAX_ATTEMPTS = 6


def _connect():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        import psycopg
        return psycopg.connect(
            database_url.replace("postgres://", "postgresql://", 1),
            connect_timeout=10,
        )
    connection = sqlite3.connect(
        os.getenv("DATABASE_PATH", "local_enquiries.db"), timeout=10
    )
    connection.row_factory = sqlite3.Row
    return connection


def _dict_row(cursor, row):
    if isinstance(row, sqlite3.Row):
        return dict(row)
    return {column.name: value for column, value in zip(cursor.description, row)}


def _send_resend_email(body: dict, idempotency_key: str):
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        return False, None, "resend_key_missing"
    request = Request(
        "https://api.resend.com/emails",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "TechTalentUSA/1.0",
            "Idempotency-Key": idempotency_key,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
            return True, result.get("id"), None
    except HTTPError as exc:
        # Store only a status code, never provider response bodies or candidate data.
        return False, None, f"resend_http_{exc.code}"
    except (URLError, TimeoutError, OSError):
        logger.exception("Resend request failed for outbox event")
        return False, None, "resend_network_error"
    except Exception as exc:
        logger.exception("Unexpected notification provider error")
        return False, None, "provider_error_" + exc.__class__.__name__.lower()


def _build_email(enquiry: dict, event_type: str) -> dict:
    if event_type == "admin_profile":
        labels = [
            ("contact", "Candidate Name"), ("email", "Email Address"),
            ("phone", "Phone Number"), ("whatsapp_number", "WhatsApp Number"),
            ("experience", "Years of Experience"), ("location", "Current Location"),
            ("skills", "Key Skills"), ("resume_filename", "Resume"),
            ("message", "Additional Details"),
        ]
        rows = []
        lines = ["TECH TALENT USA", "NEW CANDIDATE PROFILE", ""]
        for key, label in labels:
            value = str(enquiry.get(key) or "Not provided")
            lines.append(f"{label}: {value}")
            rows.append(
                "<tr><td style='padding:10px;border-bottom:1px solid #e8edf3;font-weight:600'>"
                + html.escape(label) + "</td><td style='padding:10px;border-bottom:1px solid #e8edf3'>"
                + html.escape(value).replace("\\n", "<br>") + "</td></tr>"
            )
        internal = os.getenv(
            "INTERNAL_NOTIFICATION_EMAIL", "pardhasaradhiganta02@gmail.com"
        ).strip()
        recipients = []
        for address in (
            os.getenv("CONTACT_EMAIL", "info@techtalentusa.com").strip(),
            "info@techtalentusa.com", internal,
        ):
            if address and address.lower() not in {x.lower() for x in recipients}:
                recipients.append(address)
        body = {
            "from": os.getenv("RESEND_FROM", "Tech Talent USA <onboarding@resend.dev>"),
            "to": recipients,
            "subject": f"New candidate profile: {enquiry.get('contact') or 'Website submission'}",
            "text": "\\n".join(lines),
            "html": (
                "<!doctype html><html><body style='font-family:Arial,sans-serif;background:#f3f6fa;padding:24px'>"
                "<table role='presentation' width='100%' style='max-width:680px;margin:auto;background:#fff;border:1px solid #e5eaf1'>"
                "<tr><td style='padding:24px;background:#10243a;color:white'><b>TECH TALENT USA</b><h2>New Candidate Profile</h2></td></tr>"
                "<tr><td style='padding:24px'><table role='presentation' width='100%'>"
                + "".join(rows) + "</table></td></tr></table></body></html>"
            ),
        }
        resume_data = enquiry.get("resume_data")
        if resume_data and enquiry.get("resume_filename"):
            body["attachments"] = [{
                "filename": enquiry["resume_filename"],
                "content": base64.b64encode(bytes(resume_data)).decode("ascii"),
            }]
        if enquiry.get("email"):
            body["reply_to"] = enquiry["email"]
        return body

    if event_type == "candidate_ack":
        name = str(enquiry.get("contact") or "there")
        safe_name = html.escape(name)
        body = {
            "from": os.getenv(
                "RESEND_FROM", "Tech Talent USA <notifications@send.techtalentusa.com>"
            ),
            "to": [enquiry["email"]],
            "subject": "Thank you for registering with Tech Talent USA",
            "text": (
                f"Hi {name},\\n\\nThank you for submitting your profile to Tech Talent USA. "
                "We have successfully received your information. Our recruiting team will review "
                "your profile and contact you if there is a suitable opportunity.\\n\\n"
                "Thank you,\\nTech Talent USA Recruiting Team\\ninfo@techtalentusa.com"
            ),
            "html": (
                "<!doctype html><html><body style='font-family:Arial,sans-serif;background:#f3f6fa;padding:24px'>"
                "<table role='presentation' width='100%' style='max-width:620px;margin:auto;background:white;border:1px solid #e5eaf1'>"
                "<tr><td style='padding:26px;background:#10243a;color:white'><b>TECH TALENT USA</b><h2>Thank you for registering!</h2></td></tr>"
                "<tr><td style='padding:26px'><p>Hi " + safe_name + ",</p>"
                "<p>We have successfully received your profile. Our recruiting team will review it and contact you if there is a suitable opportunity.</p>"
                "<p>Best regards,<br><b>Tech Talent USA Recruiting Team</b><br>info@techtalentusa.com</p></td></tr></table></body></html>"
            ),
        }
        return body
    if event_type == "staffing_request_alert":
        labels = [
            ("company", "Company"), ("contact", "Contact Name"),
            ("email", "Business Email"), ("phone", "Phone"),
            ("job_title", "Role / Position"), ("positions", "Number of Positions"),
            ("location", "Work Location"), ("work_arrangement", "Work Arrangement"),
            ("employment_type", "Employment Type"), ("experience", "Experience"),
            ("skills", "Required Skills"), ("jd_filename", "Job Description"),
            ("message", "Additional Details"),
        ]
        rows = []
        lines = ["TECH TALENT USA", "NEW STAFFING REQUEST", ""]
        for key, label in labels:
            value = str(enquiry.get(key) or "Not provided")
            lines.append(f"{label}: {value}")
            rows.append(
                "<tr><td style='padding:10px;border-bottom:1px solid #e8edf3;font-weight:600'>"
                + html.escape(label) + "</td><td style='padding:10px;border-bottom:1px solid #e8edf3'>"
                + html.escape(value).replace("\\n", "<br>") + "</td></tr>"
            )
        internal = os.getenv(
            "INTERNAL_NOTIFICATION_EMAIL", "pardhasaradhiganta02@gmail.com"
        ).strip()
        recipients = []
        for address in (
            os.getenv("CONTACT_EMAIL", "rakeshmanda888@gmail.com").strip(),
            "rakeshmanda888@gmail.com", internal,
        ):
            if address and address.lower() not in {x.lower() for x in recipients}:
                recipients.append(address)
        return {
            "from": os.getenv("RESEND_FROM", "Tech Talent USA <notifications@send.techtalentusa.com>"),
            "to": recipients,
            "reply_to": enquiry.get("email"),
            "subject": f"New staffing request: {enquiry.get('job_title') or 'Technology role'}",
            "text": "\\n".join(lines),
            "html": (
                "<!doctype html><html><body style='font-family:Arial,sans-serif;background:#f3f6fa;padding:24px'>"
                "<table role='presentation' width='100%' style='max-width:680px;margin:auto;background:#fff;border:1px solid #e5eaf1'>"
                "<tr><td style='padding:24px;background:#10243a;color:white'><b>TECH TALENT USA</b><h2>New Staffing Request</h2></td></tr>"
                "<tr><td style='padding:24px'><table role='presentation' width='100%'>"
                + "".join(rows) + "</table></td></tr></table></body></html>"
            ),
        }

    if event_type == "client_ack":
        name = html.escape(str(enquiry.get("contact") or "there"))
        company = html.escape(str(enquiry.get("company") or "your organization"))
        return {
            "from": os.getenv("RESEND_FROM", "Tech Talent USA <notifications@send.techtalentusa.com>"),
            "to": [enquiry["email"]],
            "subject": "We received your staffing request",
            "text": (
                f"Hi {enquiry.get('contact') or 'there'},\\n\\n"
                f"Thank you for contacting Tech Talent USA on behalf of {enquiry.get('company') or 'your organization'}. "
                "We have received your staffing request and our team will review the role details. "
                "A member of our team will contact you to discuss next steps.\\n\\n"
                "Tech Talent USA\\n" + os.getenv("CONTACT_EMAIL", "rakeshmanda888@gmail.com")
            ),
            "html": (
                "<!doctype html><html><body style='font-family:Arial,sans-serif;background:#f3f6fa;padding:24px'>"
                "<table role='presentation' width='100%' style='max-width:620px;margin:auto;background:white;border:1px solid #e5eaf1'>"
                "<tr><td style='padding:26px;background:#10243a;color:white'><b>TECH TALENT USA</b><h2>Staffing request received</h2></td></tr>"
                "<tr><td style='padding:26px'><p>Hi " + name + ",</p>"
                "<p>Thank you for contacting Tech Talent USA on behalf of " + company + ". "
                "We have received your staffing request and our team will review the role details.</p>"
                "<p>A member of our team will contact you to discuss next steps.</p>"
                "<p>Best regards,<br><b>Tech Talent USA</b></p></td></tr></table></body></html>"
            ),
        }

    raise ValueError("Unsupported notification event type")


def process_outbox_event(outbox_id: int) -> bool:
    """Claim and send one event. Resend idempotency protects retries for 24 hours."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    with _connect() as conn:
        sqlite_mode = isinstance(conn, sqlite3.Connection)
        p = "?" if sqlite_mode else "%s"
        row = conn.execute(
            f"""UPDATE notification_outbox
                SET status='processing', attempts=attempts+1, locked_at={p}
                WHERE id={p} AND status IN ('pending','retry')
                  AND next_attempt_at <= {p} AND attempts < {MAX_ATTEMPTS}
                RETURNING enquiry_id,event_type,attempts""",
            (now_iso, outbox_id, now_iso),
        ).fetchone()
        if not row:
            return False
        enquiry_id, event_type, attempts = row[0], row[1], row[2]
        cursor = conn.execute(
            f"SELECT company,contact,email,phone,job_title,positions,work_arrangement,employment_type,"
            f"experience,location,skills,message,jd_filename,jd_content_type,jd_data,"
            f"whatsapp_number,resume_filename,resume_content_type,resume_data FROM enquiries WHERE id={p}",
            (enquiry_id,),
        )
        enquiry_row = cursor.fetchone()
        if not enquiry_row:
            conn.execute(
                f"UPDATE notification_outbox SET status='failed',locked_at=NULL,last_error_code='enquiry_missing' WHERE id={p}",
                (outbox_id,),
            )
            return False
        enquiry = _dict_row(cursor, enquiry_row)

    try:
        body = _build_email(enquiry, event_type)
        sent, provider_id, error_code = _send_resend_email(
            body, f"ttusa-outbox-{outbox_id}"
        )
    except Exception as exc:
        logger.exception("Failed to prepare notification outbox event")
        sent, provider_id, error_code = False, None, "payload_error_" + exc.__class__.__name__.lower()

    finished = datetime.now(timezone.utc)
    if sent:
        status = "sent"
        next_attempt = finished.isoformat()
    elif attempts >= MAX_ATTEMPTS:
        status = "failed"
        next_attempt = finished.isoformat()
    else:
        status = "retry"
        delay_minutes = min(60, 2 ** attempts)
        next_attempt = (finished + timedelta(minutes=delay_minutes)).isoformat()

    with _connect() as conn:
        sqlite_mode = isinstance(conn, sqlite3.Connection)
        p = "?" if sqlite_mode else "%s"
        conn.execute(
            f"""UPDATE notification_outbox
                SET status={p},next_attempt_at={p},locked_at=NULL,
                    last_error_code={p},provider_message_id={p},sent_at={p}
                WHERE id={p}""",
            (status, next_attempt, error_code, provider_id,
             finished.isoformat() if sent else None, outbox_id),
        )
    if sent:
        logger.info("Notification outbox event accepted by provider; outbox_id=%s provider_message_id=%s", outbox_id, provider_id)
    else:
        logger.warning("Notification outbox event not delivered; outbox_id=%s status=%s error=%s", outbox_id, status, error_code)
    return sent


def dispatch_pending_notifications(limit: int = 50) -> int:
    """Retry due events and reclaim stale processing leases for a cron worker."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    stale_before = (now - timedelta(minutes=15)).isoformat()
    with _connect() as conn:
        sqlite_mode = isinstance(conn, sqlite3.Connection)
        p = "?" if sqlite_mode else "%s"
        conn.execute(
            f"""UPDATE notification_outbox SET status='retry',locked_at=NULL,next_attempt_at={p}
                WHERE status='processing' AND locked_at < {p}""",
            (now_iso, stale_before),
        )
        rows = conn.execute(
            f"""SELECT id FROM notification_outbox
                WHERE status IN ('pending','retry') AND next_attempt_at <= {p}
                  AND attempts < {MAX_ATTEMPTS}
                ORDER BY created_at ASC LIMIT {int(limit)}""",
            (now_iso,),
        ).fetchall()
        ids = [row[0] for row in rows]
    processed = 0
    for outbox_id in ids:
        process_outbox_event(outbox_id)
        processed += 1
    return processed
