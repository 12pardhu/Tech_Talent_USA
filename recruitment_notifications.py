"""Durable, idempotent email delivery for job applications.

Outbox rows are committed with the application. The worker creates a fresh,
hashed candidate follow-up credential for each send attempt; raw tokens are
never persisted in the outbox. Resend idempotency makes ambiguous retries safe.
"""
from __future__ import annotations

import base64
import hashlib
import html
import hmac
import logging
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from notifications import _send_resend_email
from recruitment import TOKEN_PEPPER, connect, token_digest

logger = logging.getLogger("tech_talent_usa.application_notifications")
MAX_ATTEMPTS = 6


def _stable_followup_token(outbox_id: int) -> str:
    """Derive one opaque token per outbox event so provider retries reuse the same payload."""
    if not TOKEN_PEPPER or len(TOKEN_PEPPER) < 32:
        raise RuntimeError("RECRUITMENT_TOKEN_PEPPER must be configured with at least 32 characters.")
    message = f"application-followup:{outbox_id}".encode("utf-8")
    digest = hmac.new(TOKEN_PEPPER.encode("utf-8"), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _candidate_ack(row: dict, followup_token: str) -> dict:
    name = str(row.get("name") or "there")
    title = str(row.get("job_title") or "the position")
    url = os.getenv("PUBLIC_BASE_URL", "https://techtalentusa.com").rstrip("/")
    details_url = f"{url}/candidate-details?token={followup_token}"
    fields = [
        "Name", "Contact", "WhatsApp Number", "E-mail", "Technology",
        "LinkedIn", "DOB (DD/MM/YYYY)", "Current location", "Current visa",
        "When you entered the US", "On which visa you entered",
    ]
    safe_name, safe_title = html.escape(name), html.escape(title)
    safe_url = html.escape(details_url, quote=True)
    return {
        "from": os.getenv("RESEND_FROM", "Tech Talent USA <notifications@send.techtalentusa.com>"),
        "to": [row["email"]],
        "reply_to": os.getenv("CONTACT_EMAIL", "info@techtalentusa.com"),
        "subject": f"Application received — {title} | Tech Talent USA",
        "text": (
            f"Hi {name},\n\nWe have successfully received your application for {title}. "
            "Our recruiting team will review it. For the next steps, please share the "
            f"requested details and updated resume using this secure link: {details_url}\n\n"
            "Tech Talent USA Recruiting Team"
        ),
        "html": (
            "<!doctype html><html><body style='font-family:Arial,sans-serif;background:#f3f6fa;padding:24px'>"
            "<table role='presentation' width='100%' style='max-width:620px;margin:auto;background:#fff;border:1px solid #e5eaf1'>"
            "<tr><td style='padding:26px;background:#10243a;color:white'><b>TECH TALENT USA</b><h2>Application received</h2></td></tr>"
            "<tr><td style='padding:26px'><p>Hi " + safe_name + ",</p><p>We have received your application for <b>"
            + safe_title + "</b>. Our recruiting team will review it.</p><p>For the next steps, please share the following details "
            "and upload your updated resume using this secure link:</p><p><a href='" + safe_url
            + "'>Continue candidate details</a></p><p>" + html.escape(", ".join(fields))
            + "</p><p>Best regards,<br><b>Tech Talent USA Recruiting Team</b></p></td></tr></table></body></html>"
        ),
    }


def _recruiter_alert(row: dict) -> dict:
    name = str(row.get("name") or "Candidate")
    title = str(row.get("job_title") or "Job application")
    recruiter_email = str(row.get("recruiter_email") or "").strip()
    if not recruiter_email:
        raise ValueError("job_owner_email_missing")
    safe_name, safe_title = html.escape(name), html.escape(title)
    return {
        "from": os.getenv("RESEND_FROM", "Tech Talent USA <notifications@send.techtalentusa.com>"),
        "to": [recruiter_email],
        "reply_to": os.getenv("CONTACT_EMAIL", "info@techtalentusa.com"),
        "subject": f"New application received — {title}",
        "text": (
            f"A candidate has applied for {title}.\nCandidate: {name}\n"
            f"Email: {row['email']}\nPhone: {row.get('phone') or 'Not provided'}\n"
            "Sign in to Recruiter Workspace to review the application and resume."
        ),
        "html": (
            "<!doctype html><html><body style='font-family:Arial,sans-serif;padding:24px'>"
            "<h2>New job application</h2><p>A candidate applied for <b>" + safe_title
            + "</b>.</p><p><b>Candidate:</b> " + safe_name + "<br><b>Email:</b> "
            + html.escape(str(row["email"])) + "<br><b>Phone:</b> "
            + html.escape(str(row.get("phone") or "Not provided"))
            + "</p><p>Sign in to Recruiter Workspace to review the application and resume.</p></body></html>"
        ),
    }


def process_application_notification(outbox_id: int) -> bool:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    with connect() as conn:
        claimed = conn.execute(
            """UPDATE recruitment_notification_outbox
               SET status='processing', attempts=attempts+1, locked_at=?
               WHERE id=? AND status IN ('pending','retry')
                 AND next_attempt_at<=? AND attempts<?
               RETURNING application_id,event_type,attempts""",
            (now_iso, outbox_id, now_iso, MAX_ATTEMPTS),
        ).fetchone()
        if not claimed:
            return False
        application_id, event_type, attempts = claimed[0], claimed[1], claimed[2]
        cursor = conn.execute(
            """SELECT a.id,a.name,a.email,a.phone,j.title AS job_title,r.email AS recruiter_email
               FROM applications a
               JOIN jobs j ON j.id=a.job_id
               JOIN recruiters r ON r.id=j.created_by
               WHERE a.id=?""",
            (application_id,),
        )
        found = cursor.fetchone()
        if not found:
            conn.execute(
                "UPDATE recruitment_notification_outbox SET status='failed',locked_at=NULL,last_error_code='application_or_owner_missing' WHERE id=?",
                (outbox_id,),
            )
            return False
        row = dict(found) if isinstance(found, sqlite3.Row) else {
            column.name: value for column, value in zip(cursor.description, found)
        }
        followup_token = None
        if event_type == "candidate_ack":
            # Derive the same opaque token for every retry of this outbox event.
            # Resend idempotency requires retries to reuse an identical request body.
            followup_token = _stable_followup_token(outbox_id)
            digest = token_digest(followup_token)
            expires = (now + timedelta(days=30)).isoformat()
            conn.execute(
                """INSERT INTO candidate_followup_tokens(token_hash,application_id,expires_at)
                   VALUES(?,?,?) ON CONFLICT(token_hash) DO NOTHING""",
                (digest, application_id, expires),
            )

    try:
        if event_type == "candidate_ack":
            body = _candidate_ack(row, followup_token)
        elif event_type == "recruiter_alert":
            body = _recruiter_alert(row)
        else:
            raise ValueError("unsupported_event_type")
        sent, provider_id, error_code = _send_resend_email(body, f"ttusa-application-outbox-{outbox_id}")
    except Exception as exc:
        logger.exception("Application notification preparation failed; outbox_id=%s", outbox_id)
        sent, provider_id, error_code = False, None, "payload_error_" + exc.__class__.__name__.lower()

    finished = datetime.now(timezone.utc)
    if sent:
        status, next_attempt = "sent", finished.isoformat()
    elif attempts >= MAX_ATTEMPTS:
        status, next_attempt = "failed", finished.isoformat()
    else:
        status = "retry"
        next_attempt = (finished + timedelta(minutes=min(60, 2 ** attempts))).isoformat()
    with connect() as conn:
        conn.execute(
            """UPDATE recruitment_notification_outbox
               SET status=?,next_attempt_at=?,locked_at=NULL,last_error_code=?,
                   provider_message_id=?,sent_at=? WHERE id=?""",
            (status, next_attempt, error_code, provider_id,
             finished.isoformat() if sent else None, outbox_id),
        )
    if sent:
        logger.info("Application email accepted by provider; outbox_id=%s", outbox_id)
    else:
        logger.warning("Application email pending retry; outbox_id=%s status=%s error=%s", outbox_id, status, error_code)
    return sent


def dispatch_pending_application_notifications(limit: int = 100) -> int:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    stale_before = (now - timedelta(minutes=15)).isoformat()
    with connect() as conn:
        conn.execute(
            """UPDATE recruitment_notification_outbox
               SET status='retry',locked_at=NULL,next_attempt_at=?
               WHERE status='processing' AND locked_at<?""",
            (now_iso, stale_before),
        )
        rows = conn.execute(
            """SELECT id FROM recruitment_notification_outbox
               WHERE status IN ('pending','retry') AND next_attempt_at<=?
                 AND attempts<? ORDER BY created_at ASC LIMIT ?""",
            (now_iso, MAX_ATTEMPTS, int(limit)),
        ).fetchall()
        ids = [row[0] for row in rows]
    for outbox_id in ids:
        process_application_notification(outbox_id)
    return len(ids)
