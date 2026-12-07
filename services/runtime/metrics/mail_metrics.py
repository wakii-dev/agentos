"""Bounded-label metrics for the Mail worker's send and reply-tracking activities."""
from prometheus_client import Counter

MAIL_SEND_TOTAL = Counter(
    "agentos_mail_send_total", "Mail send outcomes", ["outcome"]
)
MAIL_TRACK_ERRORS = Counter(
    "agentos_mail_track_errors_total", "Reply-tracking scan failures", ["reason"]
)
MAIL_TRACK_GIVEN_UP = Counter(
    "agentos_mail_track_given_up_total", "Tracked mails parked after too many failed scans"
)
