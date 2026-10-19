"""Issues — the "báo sai → owner sửa → phiên bản mới" loop (T-29, spec R-23).

A person who gets a wrong result presses **"Báo sai"** on the shift or on one
step. That creates an ``issues`` row carrying the EXACT point that produced it
(run · step · workflow version · skill version), opens a human task for the
owner, deep-links the owner into the right wizard step with the evidence, and
closes the loop back to the reporter when the fix ships.

Design rules this package follows (rules.md §0, §13)
---------------------------------------------------
* **No DDL here.** ``issues`` already exists — ``migrations/_core_ddl_lifecycle.py``
  (``ISSUES``, applied from ``migrations/agentos_core.py``) — and its ``kind`` /
  ``status`` CHECKs are rendered from ``migrations/_status_vocab.py``. A missing
  column is an INTEGRATION REQUEST, never a second migration.
* **No new store singleton.** Every function takes the ONE ``PgStore`` the API and
  worker already own and uses its ``_conn/_exec/_fetchone/_fetchall/_json/_row/audit``
  helpers — one connection path, one audit path.
* **No second inbox.** The owner's task goes through the carried
  ``runtime/human_inbox.create_task`` with ``task_type="issue"`` (the "human task
  catalog" R-23 names — there is no separate catalog table, see IR-L3).
* **Fail-loud at the boundary.** Unknown issue → :class:`IssueNotFound` (404);
  illegal transition → :class:`IssueConflict` (409); bad field →
  :class:`IssueValidationError` (422). Nothing degrades silently.
* **Vocabulary is mirrored from the DB, not re-invented.** :data:`KINDS` /
  :data:`STATUSES` are exactly the CHECK values, so the application rejects a bad
  value with a 422 that names the field instead of letting Postgres raise a 500.
"""
from __future__ import annotations

from typing import Any

#: ``issues.kind`` CHECK (``migrations/_status_vocab.py``: ``issues.kind``).
KINDS = ("wrong_output", "wrong_skill", "outdated", "other")

#: ``issues.status`` CHECK (``migrations/_status_vocab.py``: ``issues.status``).
STATUSES = ("open", "triaged", "fixing", "fixed", "rejected", "closed")

#: Statuses that still need somebody's attention — the owner's queue, and the set
#: whose regression cases are not yet proven against a new version.
OPEN_STATUSES = ("open", "triaged", "fixing")

#: Statuses that end the loop (nothing further is expected of the owner).
TERMINAL_STATUSES = ("fixed", "rejected", "closed")

#: Legal moves. Deliberately a DAG, not "any status to any status": an issue that
#: was closed must be re-opened explicitly, so a silent revival cannot hide the
#: fact that the thing was once declared fixed.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("triaged", "fixing", "rejected", "closed"),
    "triaged": ("fixing", "rejected", "closed", "open"),
    "fixing": ("fixed", "triaged", "rejected", "closed"),
    "fixed": ("closed", "open"),
    "rejected": ("open",),
    "closed": ("open",),
}

#: The human-task type for "the owner must fix this reported error".
#: IR-L3 adds it to ``human_inbox.TASK_TYPES`` (that module belongs to another
#: slice); ``create_task`` does not validate against the tuple, so the call works
#: today and the catalog entry only makes the vocabulary honest.
ISSUE_TASK_TYPE = "issue"

#: How long the owner's task stays pending before the inbox expires it (14 days).
#: A reported error is not an OTP prompt: the carried 300-second default would
#: expire it before the owner ever opened the inbox.
ISSUE_TASK_TIMEOUT_SECONDS = 14 * 24 * 3600


class IssueError(Exception):
    """Base class for every issue-domain failure."""


class IssueNotFound(IssueError):
    """No such issue in the caller's scope (route → 404).

    A cross-tenant id is indistinguishable from a missing one: the repo
    convention that stops an id-probing oracle.
    """


class IssueConflict(IssueError):
    """An illegal status move (route → 409)."""


class IssueValidationError(IssueError):
    """A field failed validation (route → 422)."""


_METRICS: dict[str, Any] = {}


def count(name: str, documentation: str, **labels: str) -> None:
    """Increment an ``agentos_*`` counter; never load-bearing, never raises.

    Lazily constructed (mirrors ``runtime/workers/ho_access._count_audit_failure``)
    so importing this package does not require ``prometheus_client`` and a double
    import cannot raise "duplicate metric".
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
    "ISSUE_TASK_TIMEOUT_SECONDS",
    "ISSUE_TASK_TYPE",
    "KINDS",
    "OPEN_STATUSES",
    "STATUSES",
    "TERMINAL_STATUSES",
    "TRANSITIONS",
    "IssueConflict",
    "IssueError",
    "IssueNotFound",
    "IssueValidationError",
    "count",
]
