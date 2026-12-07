"""Durable activities for the shared Mail worker."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from temporalio.exceptions import ApplicationError

from . import register
from .handoff import _run_row, acting_subject, allowed_target, start_handoff, tenant_instance
from .mcp_call import McpCallActivityError, mcp_call

logger = logging.getLogger(__name__)
SCAN_INTERVAL = timedelta(minutes=15)
BATCH_SIZE = 20


def _timestamp(value: str) -> datetime:
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("Timestamp must include its time zone")
    return result.astimezone(timezone.utc)


def _scope(ctx: dict) -> tuple[Any, str, str]:
    store, run_id = ctx["store"], ctx["run_id"]
    with store._conn() as conn:
        row = store._fetchone(conn, "SELECT tenant_id FROM runs WHERE run_id = ?", (run_id,))
    if not row or not row["tenant_id"]:
        raise ApplicationError("Mail run tenant missing", non_retryable=True)
    return store, row["tenant_id"], run_id


async def _tool(ctx: dict, tenant: str, tool: str, args: dict, *, write: bool = False) -> dict:
    server = "mail-replies" if tool == "list_mail_replies" else "mail"
    return await mcp_call(ctx, server=server, tool=tool, arguments=args, _tenant_id=tenant,
                          step_id=ctx.get("task_id") or "mail", idempotency="none",
                          compiled_effects="write" if write else "read")


def _validate(payload: dict, targets: list[str], tenant: str) -> None:
    for key in ("request_id", "subject", "body_ref"):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            raise ApplicationError(f"Missing mail input {key}", non_retryable=True)
    if not isinstance(payload.get("to"), list) or not payload["to"] or not all(
        isinstance(value, str) and value.strip() for value in payload["to"]
    ):
        raise ApplicationError("Missing mail recipients", non_retryable=True)
    wait = payload.get("wait_for_reply", False)
    if not isinstance(wait, bool):
        raise ApplicationError("Invalid wait_for_reply", non_retryable=True)
    if wait:
        timeout = payload.get("reply_timeout_seconds")
        if type(timeout) is not int or not 0 < timeout <= 31 * 86400:
            raise ApplicationError("Invalid reply timeout", non_retryable=True)
        for key in ("result_target", "correlation_id"):
            if not isinstance(payload.get(key), str) or not payload[key].strip():
                raise ApplicationError(f"Missing mail input {key}", non_retryable=True)
        allowed_target({"allowed_targets": targets}, payload["result_target"], tenant)


def _record_result(store: Any, key: tuple, payload: dict, metadata: dict) -> dict:
    sent = _timestamp(metadata["sent_at"])
    wait = payload.get("wait_for_reply", False)
    result = {
        "request_id": key[1], "status": "waiting_for_reply" if wait else "sent",
        "message_id": metadata["message_id"],
    }
    with store._conn() as conn:
        if wait:
            store._exec(conn, """
                INSERT INTO mail_pending (tenant_id, request_id, mailbox, conversation_id,
                    internet_message_id, sent_at, expires_at, next_scan_at, recipients,
                    result_target, correlation_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (tenant_id, request_id) DO NOTHING
                """, (*key, metadata["mailbox"], metadata["conversation_id"],
                      metadata["internet_message_id"], sent,
                      sent + timedelta(seconds=payload["reply_timeout_seconds"]), sent,
                      store._json(payload["to"]), payload["result_target"], payload["correlation_id"]))
        store._exec(conn, """
            UPDATE mail_sends SET result = ?, status = ? WHERE tenant_id = ? AND request_id = ?
            """, (store._json(result), result["status"], *key))
    return result


@register("mail_send")
async def send_mail(ctx: dict, *, mail: dict, allowed_targets: list[str]) -> dict:
    store, tenant, run_id = _scope(ctx)
    _validate(mail, allowed_targets, tenant)
    if (ctx.get("approval_decision") or {}).get("status") != "approved":
        raise ApplicationError("Mail sending requires approval", non_retryable=True)

    if mail.get("wait_for_reply"):
        from ..triggers.targets import assert_target_runnable, load_target

        target_id = tenant_instance(store, mail["result_target"], tenant)
        target = load_target(store, target_id)
        assert_target_runnable(store, target, tenant_id=tenant,
                               subject_sub=acting_subject(_run_row(store, run_id)))

    key = tenant, mail["request_id"]
    fingerprint = hashlib.sha256(json.dumps(mail, sort_keys=True).encode()).hexdigest()
    with store._conn() as conn:
        claimed = store._fetchone(conn, """
            INSERT INTO mail_sends (tenant_id, request_id, input_hash, run_id, status)
            VALUES (?, ?, ?, ?, 'send_unknown')
            ON CONFLICT (tenant_id, request_id) DO NOTHING RETURNING request_id
            """, (*key, fingerprint, run_id))
        row = store._fetchone(conn, """
            SELECT input_hash, result FROM mail_sends WHERE tenant_id = ? AND request_id = ?
            """, key)
    if row["input_hash"] != fingerprint:
        raise ApplicationError("Mail request_id already has different input", non_retryable=True)
    if row["result"]:
        return row["result"]

    # The mail server persists the draft under this ID before asking Graph to send.
    # A competing run or a retry only performs lookup, never a second send.
    dispatch_id = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    status_args = {"dispatch_id": dispatch_id}
    if claimed:
        args = {name: mail[name] for name in ("to", "subject", "body_ref", "attachments", "cc_profile")
                if mail.get(name) is not None}
        try:
            response = await _tool(ctx, tenant, "send_tracked_mail", {**args, **status_args}, write=True)
        except McpCallActivityError:
            response = await _tool(ctx, tenant, "get_mail_dispatch", status_args)
    else:
        response = await _tool(ctx, tenant, "get_mail_dispatch", status_args)
    status = response.get("status")
    if status == "sent":
        return _record_result(store, key, mail, response)
    if status == "failed":
        result = {"request_id": key[1], "status": "send_failed"}
        with store._conn() as conn:
            store._exec(conn, """
                UPDATE mail_sends SET result = ?, status = 'send_failed'
                WHERE tenant_id = ? AND request_id = ? AND result IS NULL
                """, (store._json(result), *key))
        return result
    return {"request_id": key[1], "status": "send_unknown"}


def _match(reply: dict, row: dict) -> bool:
    parent = reply.get("in_reply_to")
    # References is ordered ancestor to parent. Earlier ancestors are not the target.
    references = reply.get("references") or []
    original = parent or (references[-1] if references else None)
    return (
        original == row["internet_message_id"]
        and not reply.get("automatic")
        and reply["sender"].casefold() in {address.casefold() for address in row["recipients"]}
        and row["sent_at"] < _timestamp(reply["received_at"]) <= row["expires_at"]
    )


async def _find_reply(ctx: dict, tenant: str, row: dict) -> dict | None:
    args = {"mailbox": row["mailbox"], "conversation_id": row["conversation_id"],
            "since": row["sent_at"].isoformat(), "until": row["expires_at"].isoformat()}
    best = None
    seen = set()
    while True:
        page = await _tool(ctx, tenant, "list_mail_replies", args)
        for reply in page["messages"]:
            if _match(reply, row) and (best is None or _reply_order(reply) < _reply_order(best)):
                best = reply
        cursor = page.get("cursor")
        if not cursor:
            return best
        if cursor in seen:
            raise ValueError("Repeated mail pagination cursor")
        seen.add(cursor)
        args["cursor"] = cursor


def _reply_order(reply: dict) -> tuple:
    return _timestamp(reply["received_at"]), reply["id"]


async def _deliver(store: Any, row: dict, targets: list[str]) -> None:
    from temporalio.common import WorkflowIDReusePolicy
    from temporalio.exceptions import WorkflowAlreadyStartedError

    from ..triggers.arming import client_factory
    from ..triggers.spawn import mark_dispatched
    from ..triggers.workflows import RUN_WORKFLOW, TASK_QUEUE

    spawned = start_handoff(store, {
        "parent_run_id": row["run_id"], "step_id": "mail_reply_result",
        "item_key": row["request_id"], "target_workflow": row["result_target"],
        "allowed_targets": targets, "inputs": row["result"],
    })
    if spawned.get("dispatched"):
        return
    client = await client_factory()
    if client is None:
        raise RuntimeError("Temporal unavailable for mail result hand-off")
    run_id = spawned["run_id"]
    inputs = {**spawned["inputs"], "run_id": run_id, "initiator": "handoff"}
    try:
        await client.start_workflow(
            RUN_WORKFLOW, args=[run_id, spawned["workflow_id"], inputs], id=run_id,
            task_queue=TASK_QUEUE, id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE)
    except WorkflowAlreadyStartedError:
        pass
    mark_dispatched(store, [spawned["spawn_key"]])


@register("mail_track_replies")
async def track_replies(ctx: dict, *, allowed_targets: list[str]) -> dict:
    store, tenant, _ = _scope(ctx)
    now = datetime.now(timezone.utc)
    with store._conn() as conn:
        rows = store._fetchall(conn, """
            SELECT p.*, s.run_id FROM mail_pending p JOIN mail_sends s USING (tenant_id, request_id)
            WHERE p.tenant_id = ? AND p.delivered_at IS NULL AND p.next_scan_at <= ?
            ORDER BY p.next_scan_at, p.request_id LIMIT ?
            """, (tenant, now, BATCH_SIZE))
    delivered = 0
    for row in rows:
        key = tenant, row["request_id"]
        with store._conn() as conn:
            leased = store._fetchone(conn, """
                UPDATE mail_pending SET next_scan_at = ? WHERE tenant_id = ? AND request_id = ?
                AND delivered_at IS NULL AND next_scan_at <= ? RETURNING request_id
                """, (now + SCAN_INTERVAL, *key, now))
        if not leased:
            continue
        try:
            if row["result"] is None:
                reply = await _find_reply(ctx, tenant, row)
                if reply is None and now < row["expires_at"]:
                    continue
                result = {
                    "request_id": row["request_id"], "correlation_id": row["correlation_id"],
                    "sent_at": row["sent_at"].isoformat(), "expires_at": row["expires_at"].isoformat(),
                    "status": "replied" if reply else "timeout",
                }
                if reply:
                    result.update(reply_ref=reply["reply_ref"], received_at=reply["received_at"])
                with store._conn() as conn:
                    store._exec(conn, """
                        UPDATE mail_pending SET result = ?
                        WHERE tenant_id = ? AND request_id = ? AND result IS NULL
                        """, (store._json(result), *key))
                    row = {**row, **store._fetchone(conn, """
                        SELECT result FROM mail_pending WHERE tenant_id = ? AND request_id = ?
                        """, key)}
            await _deliver(store, row, allowed_targets)
        except Exception as exc:  # Isolate a failed mailbox or callback; retry on the next scan.
            logger.warning("Mail tracking retry scheduled (tenant=%s error=%s)", tenant, type(exc).__name__)
            continue
        with store._conn() as conn:
            store._exec(conn, """
                UPDATE mail_pending SET delivered_at = ? WHERE tenant_id = ? AND request_id = ?
                """, (now, *key))
        delivered += 1
    return {"scanned": len(rows), "delivered": delivered}
