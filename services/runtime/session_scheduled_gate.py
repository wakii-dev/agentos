"""Scheduled (Autopilot) session gate — the same keyed producer, before the run row.

MR !394 package 2B (operation 3). A scheduled firing had NO liveness gate at all: it
resolved a pre-authorized service session, inserted the ``runs`` row and started the DAG,
so a dead portal login produced a run that failed deep inside a fetch/replay activity
(and, at cron cadence, produced one such failed run per firing).

This module runs the SAME gate the interactive and Mode-B trial lanes run
(``session_run_gate.evaluate_session_gate``) BEFORE ``store.create_run``, and converts a
refusal into a **non-retryable** ``ApplicationError`` typed with the canonical code
(``SESSION_EXPIRED`` / ``SESSION_NOT_READY``). Non-retryable is deliberate: a dead login
does not heal by retrying an activity, and the previous behaviour (a retry storm on an
undispatchable run) is exactly what the orphan-schedule guard above it exists to prevent.
The keyed ``session_outcomes`` rows travel as the error's first detail so the failure
record carries the same typed rows the HTTP lanes put in their problem body.

Bounded module (not inlined in ``workflow.py``) so the already-oversized workflow owner
does not grow, and so the scheduled lane cannot drift from the shared gate.

Device branch (spec teach-recorded-workflow-e2e R-13 / R-20c / D-11). A machine step's
login lives in the person's own browser, not in the vault, so this gate cannot SEE it;
instead it CHECKS it on the machine: :func:`probe_upcoming_firings` (called by the
device housekeeping loop) queues a ``session_probe`` per (machine, origin, profile) once
a firing is within the lead time (tenant data, default 30 min), and the firing itself
re-asserts the same probes (:func:`assert_device_sessions_checked`, idempotent through
the per-firing unique index). A dead login notifies once and opens the sign-in page;
the device branch never refuses a firing — the run parks ``awaiting_login`` on the
machine step instead (BYOT O-5), bounded by the login wait.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from .redis_keys import SCHEDULED_ALERT_SUPPRESSION_TTL_S, scheduled_alert_suppression_key
from .session_probe_metrics import record_error

logger = logging.getLogger("agentos.runtime.session_scheduled_gate")

# Alert suppression window — senior review 2026-07-27. The interactive lane is paced by a
# HUMAN pressing Run; this lane is paced by CRON. An unbounded mirror of the interactive
# alert turns one dead login on a 5-minute schedule into ~288 identical FPTChat messages a
# day, and a channel people mute is not an alert any more — the same reasoning that already
# excludes ``retry`` rows to avoid a browser-pool outage becoming a storm. So a given
# (workflow, session, reason) alerts at most once per window; the refusal itself is still
# raised, logged and counted on EVERY firing, so nothing becomes invisible.
# TD-0141: the window is SHARED across worker pods — a Redis key claimed SET NX EX (CACHE
# client from ``services.runtime.cache``, key from ``redis_keys``). Only when Redis is not
# configured / unreachable does it degrade to the per-process table below, LOUDLY (WARNING
# + ``agentos_session_probe_errors_total{phase="scheduled_alert_suppression"}``): the
# degraded mode can only over-alert (once per pod), never suppress a first alert.
_ALERT_SUPPRESSION_SECONDS = float(SCHEDULED_ALERT_SUPPRESSION_TTL_S)
_ALERT_TRACKING_CAP = 512
_SUPPRESSION_PHASE = "scheduled_alert_suppression"
_alerted_at: dict[tuple[str, str, str], float] = {}


def _outside_suppression_window(fingerprint: tuple[str, str, str], *, now: float) -> bool:
    last = _alerted_at.get(fingerprint)
    return last is None or (now - last) >= _ALERT_SUPPRESSION_SECONDS


def _remember_alerts(fingerprints: list[tuple[str, str, str]], *, now: float) -> None:
    """Stamp dispatched alerts. Called only AFTER a successful send, so a failed alert
    retries on the next firing instead of being suppressed for a whole window."""
    for fingerprint in fingerprints:
        _alerted_at[fingerprint] = now
    overflow = len(_alerted_at) - _ALERT_TRACKING_CAP
    if overflow > 0:
        for fingerprint, _ in sorted(_alerted_at.items(), key=lambda kv: kv[1])[:overflow]:
            _alerted_at.pop(fingerprint, None)


def _degrade(kind: str, detail: object) -> None:
    logger.warning(
        "scheduled-lane alert suppression degraded to a per-process window (%s: %s) — "
        "each worker pod may alert once per window until Redis is reachable", kind, detail,
    )
    record_error(_SUPPRESSION_PHASE, kind)


def _suppression_client() -> Any | None:
    """The canonical CACHE-purpose Redis client (``services.runtime.cache``), or ``None``."""
    from .cache import get_cache_client

    return get_cache_client()


def _claim_fresh(rows: list, fingerprints: dict, *, tenant_id: str,
                 now: float) -> tuple[list, list[str] | None]:
    """Return (rows to alert now, Redis keys claimed for them — ``None`` when the
    per-process window was used). SYNC (Redis I/O): call it via ``asyncio.to_thread``."""
    client = _suppression_client()
    if client is None:
        _degrade("redis_unavailable", "no CACHE client (unconfigured or down)")
    else:
        from redis.exceptions import RedisError

        ttl = max(1, int(_ALERT_SUPPRESSION_SECONDS))
        fresh, claimed = [], []
        try:
            for row in rows:
                key = scheduled_alert_suppression_key(tenant_id, *fingerprints[row.session_key])
                if client.set(key, "1", nx=True, ex=ttl):
                    fresh.append(row)
                    claimed.append(key)
            return fresh, claimed
        except (RedisError, OSError) as exc:
            _release_claims(client, claimed)
            _degrade("redis_error", type(exc).__name__)
    return [r for r in rows if _outside_suppression_window(fingerprints[r.session_key],
                                                           now=now)], None


def _release_claims(client: Any, keys: list[str]) -> None:
    """Drop claims whose alert was NOT sent so the next firing retries it."""
    if not keys or client is None:
        return
    from redis.exceptions import RedisError

    try:
        client.delete(*keys)
    except (RedisError, OSError) as exc:  # the TTL still bounds the over-suppression
        logger.warning("scheduled-lane alert claim release failed: %s", type(exc).__name__)
        record_error(_SUPPRESSION_PHASE, "release_failed")


def _alert_label(definition: Any, workflow_def_id: str) -> str:
    """Human workflow name for the alert, falling back to the definition id.

    The interactive lane passes ``workflows.name``; this activity only loads
    ``definition_json``, which carries the same human name for wizard-built workflows (the
    ones that actually get schedules). Without this the owner received an alert naming
    ``wf_951b733d8617`` instead of the workflow they recognise.
    """
    if isinstance(definition, dict):
        name = str(definition.get("name") or "").strip()
        if name:
            return name
    return workflow_def_id


_DEVICE_PHASE = "scheduled_device_probe"


def _schedule_rows(store: Any, *, workflow_id: str | None = None,
                   tenant_ids: list[str] | None = None) -> list[dict]:
    # The runner whose machine is checked (AD-S1D-2): ONE definition shared with the
    # manual check (``session_probe.RUNNER_SQL``, review DEV-13); the tenant: the
    # schedule's, else the workflow's. The schedule writers (teach activation, schedule
    # editor) record neither (T-11 lane), so a taught schedule was never checked.
    from .devices.session_probe import RUNNER_SQL

    tenant_sql = "COALESCE(NULLIF(s.tenant_id, ''), w.tenant_id)"
    sql = (f"SELECT s.id, {tenant_sql} AS tenant_id, "
           "s.workflow_id, COALESCE(NULLIF(s.cron, ''), s.cron_expression) AS cron, "
           f"s.timezone, {RUNNER_SQL} AS created_by FROM workflow_schedules s "
           "LEFT JOIN workflows w ON w.id = s.workflow_id "
           "WHERE s.enabled AND s.status = 'active'")
    params: tuple = ()
    if workflow_id:
        sql += " AND s.workflow_id = ?"
        params = (*params, workflow_id)
    if tenant_ids is not None:
        sql += f" AND {tenant_sql} = ANY(?)"
        params = (*params, list(tenant_ids))
    with store._conn() as connection:  # noqa: SLF001
        return [dict(r) for r in store._fetchall(  # noqa: SLF001
            connection, sql + " ORDER BY s.id", params)]


def _firing(row: dict, now: datetime, *, upcoming: bool) -> datetime | None:
    """The schedule's next firing (``upcoming``) or the one just due, tz-aware."""
    from zoneinfo import ZoneInfo

    from croniter import croniter

    cron = str(row.get("cron") or "").strip()
    if not cron or not croniter.is_valid(cron):
        return None
    local = now.astimezone(ZoneInfo(str(row.get("timezone") or "Asia/Ho_Chi_Minh")))
    if upcoming:
        return croniter(cron, local).get_next(datetime)
    return croniter(cron, local + timedelta(seconds=60)).get_prev(datetime)


def _probe_firing(store: Any, row: dict, firing_at: datetime) -> list[str]:
    """Queue the probes of one firing; returns the offline probe ids to notify."""
    from .devices import session_probe

    lead_s = session_probe.lead_minutes(store, row["tenant_id"]) * 60
    try:
        with store._conn() as connection:  # noqa: SLF001
            items = session_probe.create_probes(
                store, connection, tenant_id=row["tenant_id"], owner_sub=row["created_by"],
                workflow_id=row["workflow_id"], firing_at=firing_at, queue_offline=True,
                job_timeout_s=max(300, lead_s))
    except session_probe.ProbeError as exc:
        logger.warning("device probe skipped for %s: %s", row["workflow_id"], exc)
        record_error(_DEVICE_PHASE, "no_machine")
        return []
    return [i["probe_id"] for i in items if i["result"] == "offline" and not i["notified_at"]]


def _firing_checked(store: Any, row: dict, firing_at: datetime) -> bool:
    """A probe row of this (workflow, firing) exists: an earlier pass checked it, so a
    re-sent tick does not re-read the definition, recordings and param sets (DEV-16)."""
    with store._conn() as connection:  # noqa: SLF001
        return store._fetchone(  # noqa: SLF001
            connection, "SELECT 1 FROM device_session_probes WHERE tenant_id = ? "
            "AND workflow_id = ? AND firing_at = ? LIMIT 1",
            (row["tenant_id"], row["workflow_id"], firing_at)) is not None


def _sweep_row(store: Any, row: dict, now: datetime) -> bool:
    """Probe one schedule's upcoming firing if it is inside the lead time. True when
    this pass queued (or re-read) its probes."""
    from .devices import session_probe

    if not row.get("created_by"):
        return False
    firing_at = _firing(row, now, upcoming=True)
    lead = timedelta(minutes=session_probe.lead_minutes(store, row["tenant_id"]))
    if firing_at is None or firing_at - now > lead or _firing_checked(store, row, firing_at):
        return False
    _probe_firing(store, row, firing_at)
    return True


def probe_upcoming_firings(store: Any, *, now: datetime | None = None,
                           tenant_ids: list[str] | None = None) -> int:
    """Check machine logins of every firing now within its tenant's lead time, then
    send every probe notice still owed (``login_notice.owed_probe_notices`` — offline
    machines found now, checks that expired unanswered). SYNC (call it from a worker
    thread); returns how many firings this pass checked.

    One schedule is one unit of work: a schedule that cannot be read (bad zone, bad
    param-set row, a DB fault on its rows) is logged + counted and the sweep goes on —
    one poison row must not stop every other tenant's early warning (review DEV-6)."""
    from .devices import login_notice

    now = now or datetime.now(timezone.utc)
    touched = 0
    for row in _schedule_rows(store, tenant_ids=tenant_ids):
        try:
            touched += int(_sweep_row(store, row, now))
        except Exception as exc:  # noqa: BLE001 — isolate the row, never the sweep
            logger.warning("device probe sweep: schedule %s skipped: %s", row.get("id"), exc)
            record_error(_DEVICE_PHASE, type(exc).__name__)
    for probe_id in login_notice.owed_probe_notices(store, tenant_ids=tenant_ids):
        try:
            asyncio.run(login_notice.notify_probe(store, probe_id))
        except Exception as exc:  # noqa: BLE001 — one notice must not stop the others
            logger.warning("device probe notice %s failed: %s", probe_id, exc)
            record_error(_DEVICE_PHASE, "notice_failed")
    return touched


def _fired_schedule(rows: list[dict], now: datetime) -> tuple[dict, datetime] | None:
    """The schedule that fired now — of every active schedule of the workflow, the one
    whose just-due firing is the latest (DEV-13: ``LIMIT 1 ORDER BY id`` could pick a
    schedule that did not fire, and the wrong ``firing_at`` broke the de-dup)."""
    due = [(row, f) for row in rows if row.get("created_by")
           for f in [_firing(row, now, upcoming=False)] if f is not None]
    return max(due, key=lambda pair: pair[1]) if due else None


async def assert_device_sessions_checked(store: Any, *, workflow_def_id: str) -> None:
    """At the firing: make sure this firing's machine logins were checked (the lead-time
    pass may not have run). Never refuses the firing — see the module docstring."""
    from .devices import login_notice

    try:
        rows = await asyncio.to_thread(_schedule_rows, store, workflow_id=workflow_def_id)
        fired = _fired_schedule(rows, datetime.now(timezone.utc))
        if fired is None:
            return
        offline = await asyncio.to_thread(_probe_firing, store, *fired)
        for probe_id in offline:
            await login_notice.notify_probe(store, probe_id)
    except Exception as exc:  # noqa: BLE001 — an early warning must never block the firing
        logger.warning("device session check at firing failed (wf=%s): %s",
                       workflow_def_id, exc)
        record_error(_DEVICE_PHASE, type(exc).__name__)


async def assert_scheduled_sessions_live(
    store: Any,
    definition: Any,
    run_inputs: dict,
    *,
    tenant_id: str,
    workflow_def_id: str,
    extra_keys: Any = (),
    vault: Any = None,
) -> None:
    """Refuse a scheduled firing whose required login sessions are dead/unverifiable.

    ``extra_keys`` carries the resolved tenant-level service-session keys (they are not
    referenced as ``*_session_key`` inputs, so the structural derivation cannot see them).
    Raises ``ApplicationError(non_retryable=True)`` — the caller must not have created the
    run row yet.
    """
    from temporalio.exceptions import ApplicationError

    from .session_run_gate import GateLane, evaluate_session_gate, required_session_keys

    await assert_device_sessions_checked(store, workflow_def_id=workflow_def_id)
    keys = required_session_keys(store, run_inputs, definition, tenant_id=tenant_id)
    keys |= {k for k in (extra_keys or ()) if k}
    if not keys:
        return
    if vault is None:
        from .session_vault import SessionVault

        vault = SessionVault()
    verdict = await evaluate_session_gate(
        vault, keys, tenant_id=tenant_id, lane=GateLane.SCHEDULED
    )
    if not verdict.blocked:
        return
    summary = ", ".join(
        f"{row.session_key}={row.status.value}/{row.reason.value}" for row in verdict.blocking
    )
    logger.warning(
        "scheduled firing of %s refused before the run row (%s): %s",
        workflow_def_id, verdict.code, summary,
    )
    # Owner alert — 2026-07-27 audit finding. This lane refuses BEFORE ``store.create_run``,
    # so there is no run row for anyone to notice: before this gate existed a dead login
    # produced a visible failed run, and afterwards autopilot went silent. Only
    # OWNER-ACTIONABLE rows are alerted (a ``retry`` row is infra degradation the owner
    # cannot fix, and would turn a browser-pool outage into an alert storm), each row alerts
    # at most once per suppression window because this lane fires on CRON, and the alert is
    # best-effort so it can never mask the refusal.
    from .session_gate import resolve_and_alert_dead_sessions
    from .session_run_outcome import RecommendedAction

    now = time.monotonic()
    owner_rows = [
        row for row in verdict.blocking
        if row.recommended_action is not RecommendedAction.RETRY
    ]
    fingerprints = {
        row.session_key: (workflow_def_id, row.session_key, row.reason.value)
        for row in owner_rows
    }
    fresh_rows, claimed = await asyncio.to_thread(
        _claim_fresh, owner_rows, fingerprints, tenant_id=tenant_id, now=now)
    if fresh_rows:
        try:
            # TD-0124: resolve owners (blocking vault read) + alert INSIDE the thread
            # via the shared helper — the sync ``session_owner`` read no longer runs on
            # the event loop (it used to, in the list-comprehension building the arg).
            await asyncio.to_thread(
                resolve_and_alert_dead_sessions,
                vault, fresh_rows, tenant_id=tenant_id,
                workflow_name=_alert_label(definition, workflow_def_id),
            )
            if claimed is None:
                _remember_alerts([fingerprints[row.session_key] for row in fresh_rows], now=now)
        except Exception as exc:  # noqa: BLE001 - the refusal below is what matters
            logger.warning("scheduled-lane owner alert failed: %s", exc)
            if claimed:
                await asyncio.to_thread(_release_claims, _suppression_client(), claimed)
    raise ApplicationError(
        f"{verdict.code}: scheduled run of {workflow_def_id} refused — {summary}",
        verdict.payload(),
        type=verdict.code,
        non_retryable=True,
    )


__all__ = ["assert_device_sessions_checked", "assert_scheduled_sessions_live",
           "probe_upcoming_firings"]
