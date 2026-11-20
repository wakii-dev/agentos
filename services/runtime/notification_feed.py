"""Per-user portal notification feed, built at READ time (spec portal-notifications).

Harness components: **Governance** (an approval reaches the person who may decide it)
and **Observability** (a workflow owner sees what its automatic runs did). No LLM.

Nothing is written per notification: the feed is assembled on each read from what is
already durable — ``approvals`` (handed in by the caller, already filtered by the
decide rule) and ``audit_events`` of runs the caller OWNS. Who owns a run is the ONE
rule of :mod:`services.runtime.run_owner` (a non-person initiator ⇒ the workflow's
``owner_sub``, else ``created_by``); the SQL below mirrors that precedence and takes its
initiator list from ``NON_PERSON_INITIATORS`` (never a copy). Only the per-user read
state is stored (``user_notification_reads`` / ``user_notification_cursor``).

The server never sends a sentence: each item carries a stable ``title_key`` + ``params``
that the portal translates. Event → kind/toast/severity is DATA (:data:`RUN_EVENT_KINDS`).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Sequence

from prometheus_client import Counter, Histogram

from .run_owner import NON_PERSON_INITIATORS

logger = logging.getLogger("agentos.runtime.notification_feed")

FEED_SECONDS = Histogram(
    "agentos_notifications_feed_seconds",
    "Portal notification feed latency by operation",
    ["op"],  # op: build | mark_read
    buckets=(0.01, 0.025, 0.05, 0.1, 0.15, 0.25, 0.5, 1, 2.5),
)
FEED_ERRORS = Counter(
    "agentos_notifications_feed_errors_total",
    "Portal notification feed failures by operation and error class",
    ["op", "kind"],
)

#: kind, toast (R-3: second tier = bell only), severity — per audited run event (OQ-1:
#: "started" = ``run.created`` because ``run.running`` repeats on resume; "waiting for
#: login" = ``run.awaiting_login``, not the separate ``awaiting_login`` audit row).
RUN_EVENT_KINDS: dict[str, tuple[str, bool, str]] = {
    "run.created": ("run_started", False, "info"),
    "run.succeeded": ("run_succeeded", False, "info"),
    "run.failed": ("run_failed", True, "error"),
    "run.cancelled": ("run_failed", True, "error"),
    "run.partially_failed": ("run_failed", True, "error"),
    "run.degraded": ("run_failed", True, "error"),
    "run.awaiting_approval": ("run_waiting", True, "warn"),
    "run.awaiting_login": ("run_waiting", True, "warn"),
}
APPROVAL_KIND: tuple[str, bool, str] = ("approval_new", True, "warn")
#: Read but never listed: a resume (``run.running``) ends a "waiting" streak, so a run
#: that waits AGAIN after resuming is a new item, while a bare repeat is not.
_SEPARATOR_EVENTS = ("run.running",)
#: The run event an approval card makes redundant (R-5).
_WAITING_FOR_APPROVAL = "run.awaiting_approval"
TITLE_KEY_PREFIX = "notifications."

# Runs the caller owns that can have an event inside the window: started in it, still
# open, or finished in it. Driven from the owner's workflows (measured on dev EKS: the
# planner walks workflows → idx_runs_workflow_started → idx_audit_run).
#
# Status REPEATS are collapsed HERE, over the run's whole event history (before the
# window cutoff and the LIMIT): ``set_run_status`` audits a write that leaves the status
# unchanged (seen on dev EKS: six ``run.awaiting_login`` rows of one run in 3 s), so an
# event equal to the run's previous event is the same state, not a new one. Only the
# first of a streak is listed, so its key never changes as newer events push older ones
# past the LIMIT or the cutoff (a shifting key would re-announce an old event). A
# separator (``run.running``) ends a streak and is never listed itself.
_OWNED_RUN_EVENTS_SQL = """
SELECT ev.id, ev.run_id, ev.event_type, ev.created_at, ev.workflow_name
FROM (
  SELECT ae.id, ae.run_id, ae.event_type, ae.created_at, w.name AS workflow_name,
         LAG(ae.event_type) OVER (PARTITION BY ae.run_id ORDER BY ae.id) AS prev_event
  FROM workflows w
  JOIN runs r ON r.workflow_id = w.id
  JOIN audit_events ae ON ae.run_id = r.run_id
  WHERE r.tenant_id = %s
    AND (r.initiator IS NULL OR btrim(r.initiator) = ANY(%s))
    AND COALESCE(NULLIF(btrim(w.owner_sub), ''), btrim(w.created_by)) = %s
    AND (r.started_at >= %s OR r.finished_at IS NULL OR r.finished_at >= %s)
    AND ae.event_type = ANY(%s)
) ev
WHERE ev.created_at >= %s
  AND ev.event_type <> ALL(%s)
  AND ev.prev_event IS DISTINCT FROM ev.event_type
ORDER BY ev.id DESC
LIMIT %s
"""
_RUN_META_SQL = """
SELECT r.run_id, r.initiator, r.status, r.error, w.name AS workflow_name
FROM runs r LEFT JOIN workflows w ON w.id = r.workflow_id
WHERE r.run_id = ANY(%s)
"""


def as_utc(value: Any) -> datetime | None:
    """A tz-aware datetime from a DB value or an ISO string (``None`` when absent/bad)."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_cursor(raw: str | None) -> datetime | None:
    """The ``since`` cursor (an ISO timestamp this module issued). Bad input ⇒ ValueError
    (the route answers 422 — a malformed cursor is never silently ignored)."""
    if raw is None or not raw.strip():
        return None
    dt = as_utc(raw)
    if dt is None:
        raise ValueError("since: expected the cursor returned by GET /me/notifications")
    return dt


def owned_run_events(store: Any, *, tenant_id: str, owner: str, cutoff: datetime,
                     limit: int) -> list[dict]:
    """Audited events (``RUN_EVENT_KINDS``) of runs ``owner`` owns that nobody started by
    hand, newest first, status repeats collapsed (see :data:`_OWNED_RUN_EVENTS_SQL`).
    ``initiator IS NULL`` is a non-person initiator too (run_owner)."""
    params = (tenant_id, sorted(NON_PERSON_INITIATORS), owner, cutoff, cutoff,
              sorted({*RUN_EVENT_KINDS, *_SEPARATOR_EVENTS}), cutoff,
              list(_SEPARATOR_EVENTS), int(limit))
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(c, _OWNED_RUN_EVENTS_SQL, params)]


def run_meta(store: Any, run_ids: Iterable[str]) -> dict[str, dict]:
    """``{run_id: {"initiator", "status", "error", "workflow_name"}}`` in ONE query
    (approval cards: SoD, run-ended gate, display name)."""
    ids = sorted({str(r) for r in run_ids if str(r or "").strip()})
    if not ids:
        return {}
    with store._conn() as c:
        rows = store._fetchall(c, _RUN_META_SQL, (ids,))
    return {str(r["run_id"]): dict(r) for r in rows}


def read_state(store: Any, *, tenant_id: str, username: str
               ) -> tuple[set[str], datetime | None]:
    """The keys the user marked read + their "read all before" mark."""
    with store._conn() as c:
        keys = store._fetchall(
            c, "SELECT notif_key FROM user_notification_reads "
               "WHERE tenant_id = %s AND username = %s", (tenant_id, username))
        mark = store._fetchone(
            c, "SELECT read_all_before FROM user_notification_cursor "
               "WHERE tenant_id = %s AND username = %s", (tenant_id, username))
    return {str(r["notif_key"]) for r in keys}, as_utc(mark["read_all_before"]) if mark else None


def mark_read(store: Any, *, tenant_id: str, username: str, keys: Sequence[str] = (),
              all_items: bool = False, now: datetime | None = None,
              prune_days: int) -> None:
    """Persist read marks (``keys`` and/or "all up to now"); prune marks past
    ``prune_days`` in the same transaction. Raises on a store fault (route → 503)."""
    started = time.perf_counter()
    try:
        with store._conn() as c:
            if now is None:  # the DB clock: the one that stamps audit_events.created_at,
                # so "read all before" never disagrees with an event's time by pod skew
                now = as_utc(store._fetchone(c, "SELECT now() AS now", ())["now"])
            for key in dict.fromkeys(k for k in keys if k):
                store._exec(
                    c, "INSERT INTO user_notification_reads "
                       "(tenant_id, username, notif_key, read_at) VALUES (%s, %s, %s, %s) "
                       "ON CONFLICT (tenant_id, username, notif_key) "
                       "DO UPDATE SET read_at = EXCLUDED.read_at",
                    (tenant_id, username, key, now))
            if all_items:
                store._exec(
                    c, "INSERT INTO user_notification_cursor "
                       "(tenant_id, username, read_all_before) VALUES (%s, %s, %s) "
                       "ON CONFLICT (tenant_id, username) "
                       "DO UPDATE SET read_all_before = EXCLUDED.read_all_before",
                    (tenant_id, username, now))
            store._exec(
                c, "DELETE FROM user_notification_reads "
                   "WHERE tenant_id = %s AND username = %s AND read_at < %s",
                (tenant_id, username, now - timedelta(days=prune_days)))
    except Exception as exc:
        FEED_ERRORS.labels(op="mark_read", kind=type(exc).__name__).inc()
        raise
    finally:
        FEED_SECONDS.labels(op="mark_read").observe(time.perf_counter() - started)


def _item(key: str, kind_spec: tuple[str, bool, str], *, created_at: datetime, href: str,
          workflow_name: str, step: str) -> dict:
    kind, toast, severity = kind_spec
    return {"key": key, "kind": kind, "severity": severity, "toast": toast,
            "title_key": TITLE_KEY_PREFIX + kind,
            "params": {"workflow_name": workflow_name, "step": step},
            "href": href, "created_at": created_at, "read": False}


def _listed_approvals(approvals: Sequence[dict], cutoff: datetime) -> list[dict]:
    """Pending approvals created inside the window (the ones the feed shows)."""
    return [r for r in approvals if r.get("status") == "pending"
            and (created := as_utc(r.get("created_at"))) is not None and created >= cutoff]


def approval_items(approvals: Sequence[dict], meta: dict[str, dict],
                   cutoff: datetime) -> list[dict]:
    """One ``approval_new`` item per pending approval created inside the window."""
    out = []
    for row in _listed_approvals(approvals, cutoff):
        created = as_utc(row.get("created_at"))
        appr_id = str(row["approval_id"])
        info = meta.get(str(row.get("run_id") or ""), {})
        out.append(_item(f"approval:{appr_id}", APPROVAL_KIND, created_at=created,
                         href=f"/approvals?id={appr_id}",
                         workflow_name=str(info.get("workflow_name") or ""),
                         step=str(row.get("step_id") or "")))
    return out


def run_items(events: Sequence[dict], approval_run_ids: set[str]) -> list[dict]:
    """Run items (repeats are already collapsed by the query), minus "waiting for
    approval" when that approval is in the feed (R-5). The key carries the audit id of
    the event, stable across polls."""
    out = []
    for ev in sorted(events, key=lambda e: int(e["id"])):
        event, run_id = str(ev["event_type"]), str(ev["run_id"])
        if event not in RUN_EVENT_KINDS or (
                event == _WAITING_FOR_APPROVAL and run_id in approval_run_ids):
            continue
        created = as_utc(ev["created_at"])
        if created is None:
            continue
        out.append(_item(f"run:{run_id}:{event}:{ev['id']}", RUN_EVENT_KINDS[event],
                         created_at=created, href=f"/runs/{run_id}",
                         workflow_name=str(ev.get("workflow_name") or ""), step=""))
    return out


def build_feed(store: Any, *, tenant_id: str, username: str, approvals: Sequence[dict],
               approval_meta: dict[str, dict], cutoff: datetime, since: datetime | None,
               limit: int, run_event_cap: int, overlap_seconds: int,
               in_app: bool) -> dict:
    """The ``GET /me/notifications`` body for one principal.

    ``approvals`` = the caller's decidable pending approvals (already filtered). ``unread``
    counts the whole window; ``items`` holds the newest ``limit`` (only those newer than
    ``since`` − overlap when a cursor is given). ``cursor`` = the newest item's time."""
    started = time.perf_counter()
    try:
        appr = approval_items(approvals, approval_meta, cutoff)
        appr_runs = {str(r.get("run_id") or "") for r in _listed_approvals(approvals, cutoff)}
        events = owned_run_events(store, tenant_id=tenant_id, owner=username,
                                  cutoff=cutoff, limit=run_event_cap)
        items = appr + run_items(events, appr_runs)
        read_keys, read_all_before = read_state(store, tenant_id=tenant_id,
                                                username=username)
    except Exception as exc:
        FEED_ERRORS.labels(op="build", kind=type(exc).__name__).inc()
        raise
    finally:
        FEED_SECONDS.labels(op="build").observe(time.perf_counter() - started)
    for it in items:
        it["read"] = it["key"] in read_keys or (
            read_all_before is not None and it["created_at"] <= read_all_before)
    items.sort(key=lambda i: (i["created_at"], i["key"]), reverse=True)
    newest = items[0]["created_at"] if items else since
    if since is not None:
        floor = since - timedelta(seconds=overlap_seconds)
        listed = [i for i in items if i["created_at"] > floor]
    else:
        listed = items
    return {
        "items": [{**i, "created_at": i["created_at"].isoformat()} for i in listed[:limit]],
        "unread": sum(1 for i in items if not i["read"]),
        "cursor": newest.isoformat() if newest else "",
        "in_app": bool(in_app),
    }


__all__ = [
    "APPROVAL_KIND", "FEED_ERRORS", "FEED_SECONDS", "RUN_EVENT_KINDS", "TITLE_KEY_PREFIX",
    "approval_items", "as_utc", "build_feed", "mark_read", "owned_run_events", "parse_cursor",
    "read_state", "run_items", "run_meta",
]
