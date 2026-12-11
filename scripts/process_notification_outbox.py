"""Render cron entrypoint for retrying due candidate-profile email events."""
import json
import logging
from notifications import dispatch_pending_notifications

logging.basicConfig(level=logging.INFO)
processed = dispatch_pending_notifications(limit=100)
print(json.dumps({"processed_outbox_events": processed}))
