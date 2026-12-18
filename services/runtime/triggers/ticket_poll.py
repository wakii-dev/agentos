"""Ticket trigger — registration + the ``poll_ticket_trigger`` activity (T-5, R-6c).

A pack workflow declaring ``{"kind": "ticket", "server", "tool", "query",
"interval_s"}`` gets ONE ``trigger_cursor`` row (:func:`register_ticket_trigger`)
and ONE Temporal Schedule (``ticket_schedule.arm_ticket_trigger``) that fires
``TicketPollWorkflow`` every ``interval_s``. Each firing runs this activity:

1. the target must be ``published`` — otherwise the poll is skipped (no call, no
   run, watermark untouched): a ``tested`` workflow neither routes nor runs (R-13);
2. the run acts for the WORKER OWNER (R-18): assignment + readiness checked through
   ``targets.assert_target_runnable``;
3. rows of an earlier batch that were minted but never dispatched are returned again
   (a crash between mint and dispatch loses nothing);
4. ONE read call through the hub (``mcp_client_hub.call_tool``) with the owner's
   ``skill_owner_secret`` binding of the TRIGGER's own usage
   (``trigger:<trigger_id>``, ``pack_triggers.usage_id``) — never a step's binding.
   The trigger must be declared in the target's definition; its binding is part of
   the readiness gate (step 2), so an unbound trigger refuses before any call;
5. a ticket with an ACTIVE scan block (a person rejected an approval of its earlier run,
   ``ticket_scan_block``) is skipped — counted ``skipped_rejected``, listed in the audit;
   every other ticket → ``spawn.mint_spawned_run`` under ``spawn_key("ticket", tenant,
   trigger, key, version)`` ⇒ two polls of the same batch give one run per ticket;
5b. a ticket with an OPEN chain a person started (chat / Portal) is HELD, not minted a second
   chain (``ticket_hold``, #2947): a ledger row without a run; the watermark still moves; the
   ticket is read AGAIN (key query) once its chain ended and runs with its current version;
6. the watermark advances to the newest version ONLY after every ticket of the
   batch has its ledger row.

Returns ``{"items": [dispatch dicts], "watermark", "skipped"?}``.
"""
from __future__ import annotations

import logging
from datetime import timezone
from typing import Any
from zoneinfo import ZoneInfo

from temporalio import activity

from ..migrations.trigger_cursor import TABLE_CURSOR
from ..factory_metrics import record_run
from .spawn import mint_spawned_run, open_spawned_run, pending_spawns, spawn_key
from .targets import (SpawnRefused, application_error, assert_target_runnable,
                      check_declared_inputs, load_target)
from . import ticket_hold
from .ticket_query import (build_key_arguments, build_poll_arguments, can_read_by_key,
                           next_watermark, parse_ts, split_items, summary_prefix_matcher)
from .ticket_scan_block import blocked_keys

logger = logging.getLogger("agentos.runtime.triggers.ticket_poll")

ORIGIN = "ticket"
INITIATOR = "ticket_poll"
#: Run input the ticket lands in (the target declares it in ``definition.inputs``).
TICKET_INPUT = "ticket"
DEFAULT_INTERVAL_S = 180
MIN_INTERVAL_S, MAX_INTERVAL_S = 120, 300


def trigger_key(workflow_id: str, index: int) -> str:
    """Stable id of the ``index``-th ticket trigger of a workflow."""
    return f"{workflow_id}#ticket{int(index)}"


def register_ticket_trigger(store: Any, *, workflow_id: str, trigger: dict[str, Any],
                            index: int = 0) -> dict[str, Any]:
    """Upsert the cursor row for one pack ``ticket`` trigger; the watermark is kept.

    Returns ``{"tenant_id", "trigger_key", "interval_s"}`` for the schedule.
    """
    if (trigger or {}).get("kind") != "ticket":
        raise ValueError("register_ticket_trigger needs a trigger of kind 'ticket'")
    fields = {k: str(trigger.get(k) or "").strip() for k in ("server", "tool", "query")}
    missing = [k for k, v in fields.items() if not v]
    if missing:
        raise ValueError(f"ticket trigger of {workflow_id!r} misses {missing}")
    interval = int(trigger.get("interval_s") or DEFAULT_INTERVAL_S)
    if not MIN_INTERVAL_S <= interval <= MAX_INTERVAL_S:
        raise ValueError(f"ticket trigger interval_s {interval} outside 120–300")
    target = load_target(store, workflow_id)
    key = trigger_key(workflow_id, index)
    with store._conn() as conn:
        store._exec(
            conn,
            f"INSERT INTO {TABLE_CURSOR} (tenant_id, trigger_key, workflow_id, server_key, "
            "tool_name, query, interval_s) VALUES (%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id, trigger_key) DO UPDATE SET "
            "server_key = EXCLUDED.server_key, tool_name = EXCLUDED.tool_name, "
            "query = EXCLUDED.query, interval_s = EXCLUDED.interval_s, "
            "status = 'active', updated_at = NOW()",
            (target.tenant_id, key, workflow_id, fields["server"], fields["tool"],
             fields["query"], interval))
    return {"tenant_id": target.tenant_id, "trigger_key": key, "interval_s": interval}


def _cursor(store: Any, tenant_id: str, key: str) -> dict[str, Any] | None:
    with store._conn() as conn:
        row = store._fetchone(
            conn, f"SELECT * FROM {TABLE_CURSOR} WHERE tenant_id = %s AND trigger_key = %s",
            (tenant_id, key))
    return dict(row) if row else None


def poll_usage(definition: dict[str, Any], key: str, server_key: str) -> str:
    """The trigger's OWN usage (``trigger:<trigger_id>``) whose owner binding the poll
    presents. The trigger must be declared in the definition on ``server_key``."""
    from .pack_triggers import trigger_id_of_key, trigger_usages

    tid = trigger_id_of_key(key)
    for usage in trigger_usages(definition):
        if usage["trigger_id"] == tid and usage["server_key"] == server_key:
            return usage["usage_id"]
    raise SpawnRefused(
        f"bộ kích hoạt {tid!r} gọi {server_key} không được khai trong quy trình — không có "
        "lượt dùng để gắn kết nối của chủ sở hữu", code="TicketPollNoUsage")


def _since(cursor: dict[str, Any]):
    """Watermark, else the arm time in the default tenant zone (only NEW tickets)."""
    from ..run_param_check import DEFAULT_SCHEDULE_TZ

    ts = parse_ts(cursor.get("watermark"))
    if ts is not None:
        return ts
    armed = cursor["created_at"]
    armed = armed if armed.tzinfo else armed.replace(tzinfo=timezone.utc)
    return armed.astimezone(ZoneInfo(DEFAULT_SCHEDULE_TZ))


def poll_invocation_key(trigger_key: str) -> str:
    """The ``tool_invocations`` key of ONE poll call: scoped to the trigger (prefix
    ``trigger:<trigger_key>:``, queryable per trigger) and unique per call — a read is
    never collapsed into an earlier answer (a retried firing must read again)."""
    import uuid

    return f"trigger:{trigger_key}:{uuid.uuid4().hex}"


async def _search(store: Any, cursor: dict[str, Any], target: Any,
                  keys: list[str] | None = None) -> tuple[dict, Any]:
    """One READ call through the hub as the worker owner. Returns ``(output, identity)``.

    Ledgered in ``tool_invocations`` like every step call (claimed BEFORE the call,
    closed after it with the identity it ran as): ``run_id`` NULL (no run yet),
    ``step_id`` = the trigger key, key = :func:`poll_invocation_key`."""
    from ..activities.mcp_call import _claim_or_reuse, _finish, _redact
    from ..session_vault import SessionVault
    from ..tools.mcp_client_hub import McpCallError, call_tool
    from ..tools.mcp_policy import McpPolicyDenied, resolve_tool_policy

    tenant, server, tool = target.tenant_id, cursor["server_key"], cursor["tool_name"]
    usage_id = poll_usage(target.definition, cursor["trigger_key"], server)
    with store._conn() as conn:
        try:
            policy = resolve_tool_policy(conn, tenant_id=tenant, server_key=server,
                                         tool_name=tool)
        except McpPolicyDenied as exc:
            raise SpawnRefused(str(exc), code="TicketPollForbidden") from exc
        if policy.is_write:
            raise SpawnRefused(f"{server}.{tool} là công cụ ghi — không dùng để quét ticket",
                               code="TicketPollForbidden")
        from services.api.config_tunables import get_ticket_poll_summary_prefixes
        if keys:  # a held ticket read again with the trigger's own condition (#2947)
            arguments = build_key_arguments(policy.input_schema, query=cursor["query"], keys=keys,
                                            test_prefixes=get_ticket_poll_summary_prefixes())
        else:
            arguments = build_poll_arguments(policy.input_schema, query=cursor["query"],
                                             since=_since(cursor),
                                             test_prefixes=get_ticket_poll_summary_prefixes())
            # What :func:`poll_once` needs to tell a FULL page (more tickets than one call
            # returns) from a complete one, and whether the server was told the order.
            cursor["_page_limit"] = arguments.get("top_k")
            cursor["_ordered"] = "jql" in arguments  # build_poll_arguments adds ORDER BY ASC
            cursor["_recheck"] = can_read_by_key(policy.input_schema)  # a ticket can be held
        key = poll_invocation_key(cursor["trigger_key"])
        _claim_or_reuse(store, conn, key=key, tenant_id=tenant, run_id=None,
                        step_id=cursor["trigger_key"], server_key=server, tool_name=tool,
                        principal_sub=target.owner_sub,
                        request_redacted=_redact(dict(arguments), tenant))
        try:
            outcome = await call_tool(
                conn, tenant_id=tenant, server_key=server, tool_name=tool,
                arguments=arguments, vault=SessionVault(), worker_id=target.worker_id or None,
                principal_sub=target.owner_sub, compiled_effects="read",
                workflow_id=target.id, usage_id=usage_id)
        except McpCallError as exc:
            _finish(store, conn, key=key, status="failed", error_reason=exc.reason)
            conn.commit()  # the failed row survives the raise below
            if exc.reason in ("auth", "policy", "not_permitted", "schema", "ssrf"):
                raise SpawnRefused(str(exc), code="TicketPollRefused") from exc
            raise  # transient (http/timeout): the activity retry policy retries it
        _finish(store, conn, key=key, status="succeeded",
                response_redacted=_redact(dict(outcome.output), tenant),
                latency_ms=getattr(outcome, "latency_ms", None), identity=outcome.identity)
    return dict(outcome.output), outcome.identity


def _advance(store: Any, cursor: dict[str, Any], watermark: str | None) -> None:
    with store._conn() as conn:
        store._exec(
            conn, f"UPDATE {TABLE_CURSOR} SET watermark = %s, last_polled_at = NOW(), "
                  "updated_at = NOW() WHERE tenant_id = %s AND trigger_key = %s",
            (watermark, cursor["tenant_id"], cursor["trigger_key"]))


async def _read_again(store: Any, cursor: dict[str, Any], target: Any, keys: list[str],
                      wanted: Any) -> tuple[list[Any], list[str], list[str]]:
    """Read held tickets AGAIN with the trigger's own condition (#2947) → ``(tickets, gone,
    failed)``: ``gone`` = read fine, no longer matches; ``failed`` = could not be read. A failing
    read (Jira refuses ``key in (X)`` for a deleted / unviewable X) must not stop the poll: the
    held rows stay, the poll goes on. Batches stay within ``top_k`` (a cut answer is never read as
    "gone"); a failed batch is retried key by key so one bad key blocks no other."""
    from ..tools.mcp_client_hub import McpCallError

    if not keys:
        return [], [], []
    size = max(1, int(cursor.get("_page_limit") or 50))
    back: list[Any] = []
    gone: list[str] = []
    failed: list[str] = []

    async def read(batch: list[str]) -> None:
        try:
            out, _ = await _search(store, cursor, target, keys=batch)
            got = [it for it in split_items(out)[0] if wanted is None or wanted(it.item)]
        except (McpCallError, SpawnRefused) as exc:
            logger.warning("held tickets %s: read again failed (%s)", batch, exc)
            record_run(worker=target.worker_id, workflow=target.id, trigger=ORIGIN,
                       outcome="read_again_failed")
            if len(batch) > 1:
                for one in batch:
                    await read([one])
            else:
                failed.extend(batch)
            return
        back.extend(got)
        seen = {it.key for it in got}
        gone.extend(k for k in batch if k not in seen)

    for i in range(0, len(keys), size):
        await read(keys[i:i + size])
    return back, gone, failed


async def poll_once(store: Any, *, tenant_id: str, key: str, workspace: str) -> dict:
    """The activity body, store-injectable for tests. Raises :class:`SpawnRefused`."""
    from ..session_runner_gate import RUN_ACTOR_INPUT_KEY, TRIGGER_INPUT_KEY

    cursor = _cursor(store, tenant_id, key)
    if cursor is None or cursor["status"] != "active":
        return {"items": [], "watermark": None, "skipped": "trigger_inactive"}
    target = load_target(store, cursor["workflow_id"])
    from .pack_triggers import trigger_id_of_key, usage_id

    # readiness: the steps (every door) + THIS trigger's own usage (stage-0c-wire scope)
    try:
        assert_target_runnable(store, target, tenant_id=tenant_id, subject_sub=target.owner_sub,
                               scope=usage_id(trigger_id_of_key(key)))
    except SpawnRefused as exc:
        if exc.code != "TargetNotReady":  # the one rule's other refusals stay loud
            raise
        return {"items": [], "watermark": cursor.get("watermark"), "skipped": "not_published"}
    batch = [s.as_dispatch() for s in pending_spawns(
        store, tenant_id=tenant_id, origin=ORIGIN, source_ref=key)]
    output, identity = await _search(store, cursor, target)
    items, no_key = split_items(output)
    for bad in no_key:  # one bad ticket must not abort the poll (TD-2049): skip + count + audit
        record_run(worker=target.worker_id, workflow=target.id, trigger=ORIGIN,
                   outcome="skipped_no_key")
        logger.warning("ticket trigger %s: ticket #%s has no %s — skipped", key,
                       bad["position"], "/".join(bad["missing"]))
    # A TEST environment only starts runs for tickets opened for testing (#1752); the
    # skipped ones still move the watermark, so they are not re-read every poll.
    from services.api.config_tunables import get_ticket_poll_summary_prefixes
    wanted = summary_prefix_matcher(get_ticket_poll_summary_prefixes())
    kept = items if wanted is None else [it for it in items if wanted(it.item)]
    held: list[dict[str, Any]] = []
    # #2947: a ticket whose chain a PERSON started (chat / Portal) and that is still open is
    # held, not minted a second chain. The watermark moves on; the held ticket is a ledger row
    # and is read AGAIN once its chain ended (``ticket_hold``).
    holds = ticket_hold.held_rows(store, tenant_id=tenant_id, source_ref=key)
    person_open = ticket_hold.open_chain_keys(
        store, tenant_id=tenant_id, workflow_id=target.id,
        keys=[it.key for it in kept] + [h["item_key"] for h in holds])
    page_keys = {it.key for it in kept}
    due = [h["item_key"] for h in holds
           if h["item_key"].upper() not in person_open and h["item_key"] not in page_keys]
    by_prefix = len(items) - len(kept)
    back, gone, failed = await _read_again(store, cursor, target, sorted(set(due)), wanted)
    kept = kept + [it for it in back if it.key not in page_keys]
    for k in gone:  # read fine and no longer matches the trigger's query: nothing to run
        ticket_hold.settle(store, tenant_id=tenant_id, source_ref=key, item_key=k)
    dropped = ticket_hold.drop_unreadable(store, holds, failed, tenant_id=tenant_id,
                                          source_ref=key)
    held_chain: list[str] = []
    # R-1: a ticket whose approval a person rejected is not scanned again until released.
    # ONE batched read, NOT guarded: an unreadable table fails the poll (activity retry),
    # it never reads as "not blocked" (R-7). The watermark still moves past these tickets.
    blocked = blocked_keys(store, tenant_id, [it.key for it in kept])
    skipped_rejected = [it.key for it in kept if it.key in blocked]
    for it in kept:
        if it.key in blocked:
            record_run(worker=target.worker_id, workflow=target.id, trigger=ORIGIN,
                       outcome="skipped_rejected")
            ticket_hold.settle(store, tenant_id=tenant_id, source_ref=key, item_key=it.key)
            continue
        # R-8: a run for this ticket still open ⇒ a newer VERSION waits (no second run);
        # it spawns on a later poll once that run is terminal (the ticket's next update).
        open_run = open_spawned_run(store, tenant_id=tenant_id, origin=ORIGIN, source_ref=key,
                                    item_key=it.key, exclude_version=it.version)
        if open_run:
            # #3353 P1: the newer version is HELD (same ledger row as the person-chain hold), so
            # it is read again by the ``due`` path once the open run ends — NOT left to the
            # watermark, which another ticket's update may already have moved past it.
            if cursor.get("_recheck"):
                ticket_hold.hold(store, key=spawn_key(ORIGIN, tenant_id, key, it.key, it.version),
                                 tenant_id=tenant_id, source_ref=key, item_key=it.key,
                                 item_version=it.version, workflow_id=target.id)
            held.append({"item_key": it.key, "version": it.version,
                         "open_run_id": open_run["run_id"], "status": open_run["status"]})
            record_run(worker=target.worker_id, workflow=target.id, trigger=ORIGIN,
                       outcome="skipped_open_run")
            logger.info("ticket trigger %s: %s v%s held — run %s still %s", key, it.key,
                        it.version, open_run["run_id"], open_run["status"])
            continue
        if it.key.upper() in person_open and cursor.get("_recheck"):
            ticket_hold.hold(store, key=spawn_key(ORIGIN, tenant_id, key, it.key, it.version),
                             tenant_id=tenant_id, source_ref=key, item_key=it.key,
                             item_version=it.version, workflow_id=target.id)
            held_chain.append(it.key)
            record_run(worker=target.worker_id, workflow=target.id, trigger=ORIGIN,
                       outcome="held_person_chain")
            continue
        ticket_inputs = {TICKET_INPUT: it.item}
        check_declared_inputs(target.definition, ticket_inputs, store=store,
                              tenant_id=target.tenant_id)
        spawned = mint_spawned_run(
            store, key=spawn_key(ORIGIN, tenant_id, key, it.key, it.version),
            tenant_id=tenant_id, origin=ORIGIN, source_ref=key, item_key=it.key,
            item_version=it.version, workflow_id=target.id,
            inputs={**ticket_inputs, "chain": tenant_id,
                    RUN_ACTOR_INPUT_KEY: target.owner_sub,
                    TRIGGER_INPUT_KEY: {"kind": ORIGIN, "trigger_key": key}},
            initiator=INITIATOR, workspace=workspace)
        if spawned.created:
            record_run(worker=target.worker_id, workflow=target.id, trigger=ORIGIN,
                       outcome="started")
        ticket_hold.settle(store, tenant_id=tenant_id, source_ref=key, item_key=it.key,
                           minted_key=spawned.spawn_key)
        if not spawned.dispatched and spawned.spawn_key not in {b["spawn_key"] for b in batch}:
            batch.append(spawned.as_dispatch())
    # A FULL page may hide tickets the call did not return. Ordered oldest-first (JQL),
    # the newest seen is still a safe watermark; in an unknown order (``updated_since``
    # tools) advancing could skip the unreturned middle, so the watermark HOLDS and the
    # audit flags it (the ledger absorbs re-reads) — degrade-to-resolvable, never a loss.
    limit = cursor.get("_page_limit")
    saturated = isinstance(limit, int) and limit > 0 and len(items) + len(no_key) >= limit
    watermark = (cursor.get("watermark") if saturated and not cursor.get("_ordered")
                 else next_watermark(cursor.get("watermark"), items))
    _advance(store, cursor, watermark)  # only after EVERY ticket has its ledger row
    store.audit(
        event_type="trigger.ticket.polled", actor=target.owner_sub, tenant_id=tenant_id,
        payload={"trigger_key": key, "workflow_id": target.id, "seen": len(items),
                 "skipped_no_key": len(no_key), "skipped_no_key_items": no_key,
                 "skipped_by_prefix": by_prefix,
                 "held_open_run": held, "skipped_rejected": skipped_rejected,
                 "held_person_chain": held_chain, "read_again": due, "held_gone": gone,
                 "read_again_failed": failed, "held_dropped_unreadable": dropped,
                 "to_dispatch": len(batch), "watermark": watermark, "saturated": saturated,
                 "server": cursor["server_key"], "tool": cursor["tool_name"],
                 "requester": target.owner_sub,
                 "acting_as": getattr(identity, "sub", None),
                 "credential_id": getattr(identity, "credential_id", None)})
    return {"items": batch, "watermark": watermark}


def _workspace() -> str:
    from pathlib import Path

    from services.api.config import WORKSPACE_DIR

    path = Path(WORKSPACE_DIR) / "temporal"
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


@activity.defn(name="poll_ticket_trigger")
async def poll_ticket_trigger(tenant_id: str, trigger_key: str) -> dict:
    """Temporal seam of :func:`poll_once`; a refusal is terminal for this firing."""
    from ..store import Store

    store = Store()
    try:
        return await poll_once(store, tenant_id=tenant_id, key=trigger_key,
                               workspace=_workspace())
    except SpawnRefused as exc:
        logger.warning("ticket poll %s refused (%s): %s", trigger_key, exc.code, exc)
        store.audit(event_type="trigger.ticket.refused", actor="platform", tenant_id=tenant_id,
                    payload={"trigger_key": trigger_key, "code": exc.code, "reason": str(exc)})
        record_run(worker=None, workflow=trigger_key.split("#", 1)[0], trigger=ORIGIN,
                   outcome="refused")
        raise application_error(exc) from exc


__all__ = ["INITIATOR", "ORIGIN", "TICKET_INPUT", "poll_invocation_key", "poll_once",
           "poll_ticket_trigger", "poll_usage", "register_ticket_trigger", "trigger_key"]
