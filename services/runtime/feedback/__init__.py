"""Platform feedback — "Báo lỗi & góp ý" phase 1 (spec platform-feedback, GitLab #1809).

A signed-in person reports a platform problem or a suggestion to the AI team
(category · severity · description · captured context · ≤5 files). It is stored
in ``platform_feedback*`` (``migrations/platform_feedback.py``) + MinIO, answered
with a ``FB-xxxx`` code, followed on ``/feedback`` and triaged by the AI team
through ``GET /feedback/triage`` + ``PATCH /feedback/{id}``. No LLM, no Jira
(OQ-1 — ``ai_category`` / ``ai_summary`` / ``jira_key`` are placeholders only).

Deliberately NOT the ``/issues`` ("Báo sai") domain (AD-1): issues belong to a
run/step/skill and open work for the process owner; this goes to the AI team.
Same shape as ``runtime/issues`` though: the ONE ``PgStore``, keyset cursor,
typed errors, vocabulary mirrored from the DB CHECKs (``_status_vocab``) so a
bad value is a 422 naming the field, never a Postgres 500.
"""
from __future__ import annotations

from typing import Any

#: ``platform_feedback.category`` CHECK.
CATEGORIES = ("bug", "how_to", "suggestion")
#: ``platform_feedback.severity`` CHECK.
SEVERITIES = ("blocker", "major", "minor")
#: ``platform_feedback.status`` CHECK.
STATUSES = ("received", "triaging", "need_info", "in_progress", "resolved",
            "not_a_bug", "duplicate", "closed")
#: ``platform_feedback_events.actor_kind`` / ``.kind`` CHECKs.
#: ``lead`` (R-27): someone who may OPEN the report (domain lead / view-all) and is
#: neither its reporter nor the AI team.
ACTOR_KINDS = ("reporter", "team", "system", "lead")
EVENT_KINDS = ("created", "status_changed", "reply")
#: ``platform_feedback_attachments.kind`` / ``.status`` CHECKs. ``removed`` = taken off
#: by a person (object kept); ``expired`` = retention sweep deleted the object (R-16).
ATTACHMENT_KINDS = ("screenshot", "recording", "file")
ATTACHMENT_STATUSES = ("active", "removed", "expired")

#: Statuses that end the work (the MTTR clock stops here).
TERMINAL = ("resolved", "not_a_bug", "duplicate", "closed")

#: Legal moves (AD-5). The reporter never moves a status directly; their reply on
#: ``need_info`` is the one system move back to ``triaging``.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "received": ("triaging", "need_info", "in_progress", "resolved", "not_a_bug",
                 "duplicate", "closed"),
    "triaging": ("need_info", "in_progress", "resolved", "not_a_bug", "duplicate", "closed"),
    "need_info": ("triaging", "in_progress", "resolved", "not_a_bug", "duplicate", "closed"),
    "in_progress": ("triaging", "need_info", "resolved", "closed"),
    "resolved": ("closed", "triaging"),
    "not_a_bug": ("closed", "triaging"),
    "duplicate": ("closed", "triaging"),
    "closed": ("triaging",),
}

# ── Limits (R-5, R-6) — the ONE owner; GET /feedback/settings publishes them ──
MAX_FILES = 5
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_DESCRIPTION = 4000
MAX_REPLY = 4000
MAX_CONTEXT_BYTES = 64 * 1024
MAX_CONSOLE_ENTRIES = 50
MAX_RECORDING_SECONDS = 60
MAX_FILE_NAME = 200

#: Accepted file types (AD-10): canonical content type → allowed extensions.
#: No ``image/*`` wildcard — ``image/svg+xml`` carries script.
ALLOWED_TYPES: dict[str, tuple[str, ...]] = {
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/gif": (".gif",),
    "image/webp": (".webp",),
    "video/webm": (".webm",),
    "video/mp4": (".mp4",),
    "text/plain": (".txt", ".log"),
    "application/json": (".json",),
}


class FeedbackError(Exception):
    """Base class; ``code`` is the stable machine code the route returns."""

    code = "FEEDBACK_INVALID"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class FeedbackNotFound(FeedbackError):
    """Unknown report, or not the caller's (404 — no existence oracle)."""

    code = "FEEDBACK_NOT_FOUND"


class FeedbackValidationError(FeedbackError):
    """A field/file failed validation (422 ``FEEDBACK_INVALID`` / ``FEEDBACK_FILE_TYPE``)."""

    code = "FEEDBACK_INVALID"


class FeedbackConflict(FeedbackError):
    """Illegal status move, or a reply to a closed report (409)."""

    code = "FEEDBACK_ILLEGAL_TRANSITION"


class FeedbackTooLarge(FeedbackError):
    """Files over the per-submission byte budget (413)."""

    code = "FEEDBACK_TOO_LARGE"


class FeedbackStorageUnavailable(FeedbackError):
    """The object store did not keep a file (or is not configured) — 502, no row."""

    code = "OBJECT_STORE_UNAVAILABLE"


def utf8_bytes(text: str, field: str) -> bytes:
    """``text`` as UTF-8, or a 422 when it holds a lone UTF-16 surrogate (``"\\ud83d"``
    survives ``json.loads`` but has no UTF-8 form, and JSONB refuses it) — never a 500
    (review pass 4, finding 2)."""
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise FeedbackValidationError(f"{field} chứa ký tự Unicode không hợp lệ") from exc


_METRICS: dict[str, Any] = {}


def count(name: str, documentation: str, **labels: str) -> None:
    """Increment an ``agentos_feedback_*`` counter; never load-bearing, never raises.

    Same lazy pattern as ``runtime/issues.count`` (AD-15): importing this package
    needs no ``prometheus_client`` and a double import cannot raise "duplicate".
    """
    try:
        from prometheus_client import Counter
        metric = _METRICS.get(name)
        if metric is None:
            metric = Counter(name, documentation, list(labels)) if labels else \
                Counter(name, documentation)
            _METRICS[name] = metric
        (metric.labels(**labels) if labels else metric).inc()
    except Exception:  # noqa: BLE001 — metrics are observability, not behaviour
        pass


__all__ = [
    "ACTOR_KINDS", "ALLOWED_TYPES", "ATTACHMENT_KINDS", "ATTACHMENT_STATUSES",
    "CATEGORIES", "EVENT_KINDS", "MAX_CONSOLE_ENTRIES", "MAX_CONTEXT_BYTES",
    "MAX_DESCRIPTION", "MAX_FILES", "MAX_FILE_NAME", "MAX_RECORDING_SECONDS",
    "MAX_REPLY", "MAX_TOTAL_BYTES", "SEVERITIES", "STATUSES", "TERMINAL",
    "TRANSITIONS", "FeedbackConflict", "FeedbackError", "FeedbackNotFound",
    "FeedbackStorageUnavailable", "FeedbackTooLarge", "FeedbackValidationError", "count",
    "utf8_bytes",
]
