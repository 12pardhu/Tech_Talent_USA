"""Render cron entrypoint for retrying candidate-profile and job-application emails."""
import json
import logging

from notifications import dispatch_pending_notifications
from recruitment_notifications import dispatch_pending_application_notifications

logging.basicConfig(level=logging.INFO)
profile_processed = dispatch_pending_notifications(limit=100)
application_processed = dispatch_pending_application_notifications(limit=100)
print(json.dumps({
    "candidate_profile_events_scanned": profile_processed,
    "job_application_events_scanned": application_processed,
}))
