"""Arm / disarm the declared triggers of a workflow — ONE reconcile function.

Harness component (rules.md §0): **Orchestration** (Temporal Schedules) + **Governance**
(only a ``published`` workflow is armed, factory R-13). The desired state is DATA:
the armable triggers stored in the workflow's definition (``pack_triggers``); the
materialised state is the existing tables + Temporal:

==========  ===================================================  =========================
kind        DB row (existing table)                              Temporal Schedule id
==========  ===================================================  =========================
ticket      ``trigger_cursor`` ``(tenant, "<wf>#ticket<i>")``,   ``tpoll:<tenant>:<key>``
            ``status`` active | disabled (watermark kept)
schedule    ``workflow_schedules`` id ``trg_<hash(wf)>_schedule<i>``,  ``agentos-<row id>``
            ``enabled`` = armed, ``created_by`` = worker owner   (``ScheduledRunWorkflow``)
==========  ===================================================  =========================

:func:`sync_workflow_triggers` makes both match ``status == 'published'``: every
declared trigger armed (create-or-update — deterministic ids, so a re-install never
adds a second schedule), every other row of the workflow disarmed (row kept, schedule
deleted). Idempotent; safe to run any number of times.

R-18: these runs act as the WORKER OWNER (``targets.OWNER_SQL``). A workflow with no
owner is never armed (``refused = "owner_missing"``, ERROR + audit + metric). A ticket
trigger whose OWN credential usage is not ready is not armed either (``blocked``) —
readiness scope ``trigger:<id>``; it never blocks the workflow's other entry points.

Callers (no second arming path):
* ``workflow_versions.refresh_published_examples`` — the publish door's post-commit
  half — through the post-publish hook registered at the bottom (:func:`_post_publish`);
* the archive / deprecate transitions (status leaves ``published``);
* worker boot (:func:`reconcile_all_triggers`) — the backstop when a publish happened
  with Temporal unreachable (degrade-to-resolvable: logged ERROR + metric, re-armed at
  the next boot; the poll itself never runs for a non-published workflow).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any, Callable, Iterable

from prometheus_client import Counter

from .pack_triggers import DEFINITION_KEY, definition_triggers

logger = logging.getLogger("agentos.runtime.triggers.arming")

#: ``workflow_schedules.id`` prefix of a pack-declared schedule (marks the row as ours;
#: the schedule route only mints ``sched_`` ids, so no person can create one).
SCHEDULE_ROW_PREFIX = "trg_"
#: ``ScheduleActionStartWorkflow`` id prefix of a pack schedule (Temporal appends the time).
PACK_ACTION_PREFIX = f"sched-run-{SCHEDULE_ROW_PREFIX}"

TRIGGER_SYNC = Counter(
    "agentos_factory_trigger_sync_total",
    "Trigger arming reconciles by outcome (ok | error | refused = no owner | "
    "deferred = no Temporal client)",
    ["outcome"],
)


def schedule_row_id(workflow_id: str, trigger_id: str) -> str:
    """Deterministic ``workflow_schedules.id`` of a declared schedule trigger."""
    digest = hashlib.sha256(workflow_id.encode("utf-8")).hexdigest()[:16]
    return f"{SCHEDULE_ROW_PREFIX}{digest}_{trigger_id}"


def temporal_schedule_id(row_id: str) -> str:
    return f"agentos-{row_id}"


def _definition(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _workflow(store: Any, workflow_id: str) -> dict | None:
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT id, COALESCE(tenant_id, '') AS tenant_id, status, worker_id, "
                  "definition_json "
                  "FROM workflows WHERE id = %s", (workflow_id,))
    return dict(row) if row else None


def _rows(store: Any, sql: str, params: tuple) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(conn, sql, params)]


async def _sync_tickets(client: Any, store: Any, wf: dict, declared: list, armed: bool,
                        out: dict) -> None:
    from ..migrations.trigger_cursor import TABLE_CURSOR
    from .ticket_poll import trigger_key
    from .ticket_schedule import arm_ticket_trigger, delete_schedule, schedule_id

    keep: set[str] = set()
    if armed:
        for tid, trigger in declared:
            if trigger.get("kind") != "ticket":
                continue
            blocked = _trigger_not_ready(store, wf, tid)
            if blocked:
                out["blocked"][tid] = blocked
                logger.warning("trigger %s of %s NOT armed: %s", tid, wf["id"], blocked)
                store.audit(event_type="trigger.arm_blocked", actor="platform",
                            tenant_id=wf.get("tenant_id") or "",
                            payload={"workflow_id": wf["id"], "trigger_id": tid,
                                     "reasons": blocked})
                continue
            index = int(tid[len("ticket"):])
            out["armed"].append(await arm_ticket_trigger(
                client, store, workflow_id=wf["id"], trigger=trigger, index=index))
            keep.add(trigger_key(wf["id"], index))
    for row in _rows(store, f"SELECT tenant_id, trigger_key, status FROM {TABLE_CURSOR} "
                            "WHERE workflow_id = %s", (wf["id"],)):
        if row["trigger_key"] in keep:
            continue
        sid = schedule_id(row["tenant_id"], row["trigger_key"])
        await delete_schedule(client, sid)  # the clock first, then the row (retry-safe)
        with store._conn() as conn:
            store._exec(conn, f"UPDATE {TABLE_CURSOR} SET status = 'disabled', "
                              "updated_at = NOW() WHERE tenant_id = %s AND trigger_key = %s",
                        (row["tenant_id"], row["trigger_key"]))
        out["disarmed"].append(sid)


def _trigger_not_ready(store: Any, wf: dict, trigger_id: str) -> list[str]:
    """Reasons the trigger's own usage (and the steps) are not ready — ONE readiness rule,
    scope ``trigger:<id>``. ``[]`` ⇒ may arm."""
    from ..tools.mcp_credential_gate import CredentialNotReady, assert_run_ready
    from ..workers.membership import may_run_as_subject
    from .pack_triggers import usage_id

    # The same assignment rule the poll applies: arming what every firing would refuse
    # looks live and does nothing (#1717).
    decision = may_run_as_subject(store, subject_sub=wf.get("owner_sub") or "", workflow_row=wf)
    if not decision.allowed:
        return [str(decision.reason)]
    try:
        assert_run_ready(store, tenant_id=wf["tenant_id"], workflow_id=wf["id"],
                         definition=_definition(wf.get("definition_json")),
                         scope=usage_id(trigger_id))
    except CredentialNotReady as exc:
        return [str(m.get("reason") or "") for m in exc.missing]
    return []


def effective_cron(trigger: dict) -> str:
    """The cron a schedule trigger is armed with: its optional ``test_cron`` in a test
    environment (``config_tunables.is_test_ticket_env`` — spec ams-w1-03-monitor-pat-auto
    R-9, e.g. every 5 minutes so a tester need not wait for the business cadence), else its
    declared ``cron``. Prod/dev never see ``test_cron``."""
    from services.api.config_tunables import is_test_ticket_env

    test_cron = trigger.get("test_cron")
    if test_cron and is_test_ticket_env():
        return str(test_cron)
    return str(trigger["cron"])


def _upsert_schedule_row(store: Any, wf: dict, row_id: str, trigger: dict,
                         enabled: bool) -> None:
    from ..run_param_check import DEFAULT_SCHEDULE_TZ

    cron = effective_cron(trigger)
    with store._conn() as conn:
        store._exec(
            conn,
            "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, cron_expression,"
            " timezone, enabled, schedule_mode, default_inputs, temporal_schedule_id, "
            " created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,'auto',%s::jsonb,%s,%s) "
            "ON CONFLICT (id) DO UPDATE SET cron = EXCLUDED.cron, "
            " cron_expression = EXCLUDED.cron_expression, timezone = EXCLUDED.timezone, "
            " enabled = EXCLUDED.enabled, default_inputs = EXCLUDED.default_inputs, "
            " temporal_schedule_id = EXCLUDED.temporal_schedule_id",
            (row_id, wf["tenant_id"], wf["id"], cron, cron,
             trigger.get("time_zone") or DEFAULT_SCHEDULE_TZ, enabled,
             json.dumps(trigger.get("inputs") or {}), temporal_schedule_id(row_id),
             wf["owner_sub"]))  # the runner/actor of every firing (R-18)


async def _sync_schedules(client: Any, store: Any, wf: dict, declared: list, armed: bool,
                          out: dict) -> None:
    from ..run_param_check import DEFAULT_SCHEDULE_TZ
    from ..temporal_schedule import build_scheduled_run_schedule
    from .ticket_schedule import create_or_update_schedule, delete_schedule

    keep: set[str] = set()
    if armed:
        for tid, trigger in declared:
            if trigger.get("kind") != "schedule":
                continue
            row_id = schedule_row_id(wf["id"], tid)
            _upsert_schedule_row(store, wf, row_id, trigger, enabled=True)
            await create_or_update_schedule(client, temporal_schedule_id(row_id),
                                            build_scheduled_run_schedule(
                workflow_id=wf["id"], cron=effective_cron(trigger),
                time_zone_name=trigger.get("time_zone") or DEFAULT_SCHEDULE_TZ,
                action_run_id=f"sched-run-{row_id}",  # PACK_ACTION_PREFIX + …
                default_inputs=trigger.get("inputs") or {}))
            out["armed"].append(temporal_schedule_id(row_id))
            keep.add(row_id)
    for row in _rows(store, "SELECT id, temporal_schedule_id FROM workflow_schedules "
                            "WHERE workflow_id = %s AND starts_with(id, %s)",
                     (wf["id"], SCHEDULE_ROW_PREFIX)):
        if row["id"] in keep:
            continue
        sid = row["temporal_schedule_id"] or temporal_schedule_id(row["id"])
        await delete_schedule(client, sid)
        with store._conn() as conn:
            store._exec(conn, "UPDATE workflow_schedules SET enabled = FALSE WHERE id = %s",
                        (row["id"],))
        out["disarmed"].append(sid)


async def sync_workflow_triggers(client: Any, store: Any, workflow_id: str) -> dict:
    """Make the workflow's schedules match its status. Returns ``{workflow_id, armed,
    disarmed}`` (schedule ids). A missing workflow disarms whatever rows remain."""
    wf = _workflow(store, workflow_id) or {"id": workflow_id, "tenant_id": "",
                                          "status": "", "definition_json": {}}
    from .targets import worker_owner

    declared = definition_triggers(_definition(wf.get("definition_json")))
    armed = wf.get("status") == "published"
    out: dict[str, Any] = {"workflow_id": workflow_id, "armed": [], "disarmed": [],
                           "blocked": {}}
    wf["owner_sub"] = worker_owner(store, workflow_id) if declared else ""
    if armed and declared and not wf["owner_sub"]:
        armed, out["refused"] = False, "owner_missing"  # never armed (R-18), fail loud
        TRIGGER_SYNC.labels("refused").inc()
        logger.error("triggers of %s NOT armed: the workflow's worker has no owner "
                     "(owner_sub) to act for", workflow_id)
        store.audit(event_type="trigger.arm_refused", actor="platform",
                    tenant_id=wf.get("tenant_id") or "",
                    payload={"workflow_id": workflow_id, "reason": "owner_missing"})
    await _sync_tickets(client, store, wf, declared, armed, out)
    await _sync_schedules(client, store, wf, declared, armed, out)
    if out["armed"] or out["disarmed"]:
        logger.info("triggers of %s synced: %s", workflow_id, out)
    return out


#: Workflows that have (or had) a declared trigger — the only ones worth a reconcile.
_CANDIDATES_SQL = (
    f"SELECT id AS workflow_id FROM workflows "
    f"WHERE (definition_json::jsonb) -> '{DEFINITION_KEY}' IS NOT NULL "
    "UNION SELECT workflow_id FROM trigger_cursor "
    "UNION SELECT workflow_id FROM workflow_schedules WHERE starts_with(id, %s)")


def _with_triggers(store: Any, workflow_ids: Iterable[str] | None = None) -> list[str]:
    ids = sorted({r["workflow_id"] for r in _rows(store, _CANDIDATES_SQL,
                                                  (SCHEDULE_ROW_PREFIX,))})
    if workflow_ids is None:
        return ids
    wanted = set(workflow_ids)
    return [i for i in ids if i in wanted]


async def reconcile_all_triggers(client: Any, store: Any) -> list[dict]:
    """Worker-boot backstop: sync every workflow that has declared or materialised
    triggers. One failure is logged and does not stop the others."""
    results = []
    for wf_id in _with_triggers(store):
        try:
            results.append(await sync_workflow_triggers(client, store, wf_id))
            TRIGGER_SYNC.labels("ok").inc()
        except Exception as exc:  # noqa: BLE001 - per-workflow isolation; logged ERROR
            TRIGGER_SYNC.labels("error").inc()
            logger.error("trigger reconcile of %s failed: %s", wf_id, exc)
    return results


async def sync_after_transition(client: Any, store: Any, workflow_id: str) -> dict | None:
    """For an async status transition that already holds a client (archive). Never
    raises: ``None`` client or a failure ⇒ ERROR/metric, healed at worker boot."""
    if client is None:
        TRIGGER_SYNC.labels("deferred").inc()
        return None
    try:
        out = await sync_workflow_triggers(client, store, workflow_id)
        TRIGGER_SYNC.labels("ok").inc()
        return out
    except Exception as exc:  # noqa: BLE001 - degrade-to-resolvable (boot reconcile)
        TRIGGER_SYNC.labels("error").inc()
        logger.error("trigger sync of %s failed (re-armed at next worker boot): %s",
                     workflow_id, exc)
        return None


async def _connect() -> Any:
    """A Temporal client from the config SoT, or ``None`` when Temporal is unconfigured."""
    from services.api.config import get_temporal_host, get_temporal_namespace

    host = get_temporal_host()
    if not host:
        return None
    from temporalio.client import Client

    from ..perf.payload_codec import build_data_converter
    return await Client.connect(host, namespace=get_temporal_namespace(),
                                data_converter=build_data_converter())


#: Seam for tests and for a process that already holds a client.
client_factory: Callable[[], Any] = _connect


async def _resync(store: Any, workflow_ids: list[str]) -> list[dict]:
    client = await client_factory()
    if client is None:
        TRIGGER_SYNC.labels("deferred").inc()
        logger.warning("no Temporal client: triggers of %s are armed at the next worker "
                       "boot", workflow_ids)
        return []
    out = []
    for wf_id in workflow_ids:
        out.append(await sync_workflow_triggers(client, store, wf_id))
        TRIGGER_SYNC.labels("ok").inc()
    return out


def resync_triggers(store: Any, workflow_ids: Iterable[str]) -> list[dict]:
    """Synchronous entry for a status change (publish post-commit, deprecate). Never
    raises: a failure is ERROR + metric, healed by :func:`reconcile_all_triggers`.
    Workflows without any trigger cost one query and no Temporal connection."""
    try:
        ids = _with_triggers(store, workflow_ids)
        if not ids:
            return []
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(_resync(store, ids))
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _resync(store, ids)).result()
    except Exception as exc:  # noqa: BLE001 - degrade-to-resolvable (boot reconcile)
        TRIGGER_SYNC.labels("error").inc()
        logger.error("trigger sync of %s failed (re-armed at next worker boot): %s",
                     list(workflow_ids), exc)
        return []


def pack_schedule_firing(store: Any, workflow_id: str) -> bool:
    """Is the CURRENT activity a firing of one of this workflow's pack schedules?

    Decided from the server-side action id of the firing (``activity.info().
    workflow_id`` = ``sched-run-trg_…-<time>``, which only :func:`_sync_schedules`
    mints) and a ``trg_`` row of that workflow — never from run inputs a person could
    put on a schedule of their own. Outside an activity ⇒ ``False``."""
    from temporalio import activity

    if not activity.in_activity():
        return False
    action = str(activity.info().workflow_id or "")
    if not action.startswith(PACK_ACTION_PREFIX):
        return False
    return any(action.startswith(f"sched-run-{r['id']}") for r in _rows(
        store, "SELECT id FROM workflow_schedules WHERE workflow_id = %s "
               "AND starts_with(id, %s)", (workflow_id, SCHEDULE_ROW_PREFIX)))


def _post_publish(published: list, connection: Callable[[], Any]) -> None:
    """Post-publish hook (``workflow_versions.register_post_publish_hook``)."""
    from ..store import Store

    store = getattr(connection, "__self__", None) or Store()
    resync_triggers(store, [p.workflow_id for p in published])


def _register() -> None:
    from ..workflow_versions.published import register_post_publish_hook

    register_post_publish_hook("triggers", _post_publish)


_register()


__all__ = ["PACK_ACTION_PREFIX", "SCHEDULE_ROW_PREFIX", "TRIGGER_SYNC", "pack_schedule_firing", "reconcile_all_triggers",
           "resync_triggers", "schedule_row_id", "sync_after_transition",
           "sync_workflow_triggers",
           "temporal_schedule_id"]
