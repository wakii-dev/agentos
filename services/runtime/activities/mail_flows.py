"""Durable activities for the shared Mail worker."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from temporalio.exceptions import ApplicationError

from . import register
from .handoff import _run_row, acting_subject, allowed_target, start_handoff, tenant_instance
from ..metrics.mail_metrics import MAIL_SEND_TOTAL, MAIL_TRACK_ERRORS, MAIL_TRACK_GIVEN_UP
from ..tools.mcp_args_check import call_is_final
from .mcp_call import IDEMPOTENCY_NONE, IDEMPOTENCY_RUN_STEP, McpCallActivityError, mcp_call

logger = logging.getLogger(__name__)
#: Re-scan gap of one tracked mail; must not exceed the wf_mail_track_replies cron period
#: (mail-worker.json, #3168) or scans in between skip the mail.
SCAN_INTERVAL = timedelta(minutes=3)
BATCH_SIZE = 20
#: Failed scans of one tracked mail before it is parked (``failed_at``) for a human.
MAX_SCAN_FAILURES = 8
#: Hub reasons that mean the send request was refused before it reached the mailbox.
_REFUSED_REASONS = frozenset({"policy", "schema", "not_permitted", "auth", "ssrf"})
#: A send claim older than this whose dispatch the server never stored was abandoned
#: (worker died before the call reached the mailbox): a later run may take it over.
CLAIM_TTL = timedelta(minutes=10)
#: #3035: waits (seconds) before each re-read of a ``pending`` dispatch, ~1 min in all —
#: far inside the activity's 30 min start-to-close budget (``workflow._activity_timeout``).
CONFIRM_DELAYS_S = (2, 4, 8, 16, 30)
#: Errors one tracked row may raise without stopping the scan of the others.
_ROW_ERRORS = (ApplicationError, ValueError, KeyError, RuntimeError, TimeoutError)
#: Aegis server of each tool. Sending, reading the send status and reading replies are
#: three grants, so a reader can never send.
_SERVER_OF_TOOL = {"send_tracked_mail": "mail", "get_mail_dispatch": "mail-dispatch",
                   "list_mail_replies": "mail-replies"}
#: Fields a ``sent`` dispatch must report; tracking needs the thread fields as well.
_SENT_FIELDS = ("message_id", "sent_at")
_TRACK_FIELDS = ("mailbox", "conversation_id", "internet_message_id")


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
    # One Aegis server per permission: only "mail" may send (Aegis review K5).
    server = _SERVER_OF_TOOL[tool]
    return await mcp_call(ctx, server=server, tool=tool, arguments=args, _tenant_id=tenant,
                          step_id=ctx.get("task_id") or "mail",
                          idempotency=IDEMPOTENCY_RUN_STEP if write else IDEMPOTENCY_NONE,
                          compiled_effects="write" if write else "read")


def _with_request_id(mail: dict, run_row: dict | None) -> dict:
    """``mail`` with its send key (#2827). A key the use case passes is kept as is. Without
    one, the key comes from the ``_handoff`` stamp of this run: the calling workflow, its
    step and the item key. It holds no run id, so a re-run of this mail run or of the use
    case on the same item gets the same key and the mail is not sent twice. No stamp or an
    empty item key ⇒ refuse: nothing would stop a second send."""
    given = mail.get("request_id")
    if given is not None:
        if not isinstance(given, str) or not given.strip():
            raise ApplicationError("Missing mail input request_id", non_retryable=True)
        return mail
    from .handoff import _inputs_of

    stamp = _inputs_of((run_row or {}).get("inputs_json")).get("_handoff")
    parts = [stamp.get(k) if isinstance(stamp, dict) else None
             for k in ("from_workflow", "step_id", "item_key")]
    if not all(isinstance(p, str) and p.strip() for p in parts):
        raise ApplicationError(
            "Mail request_id missing: pass request_id, or call this flow through a handoff "
            "step with a non-empty item_key", non_retryable=True)
    return {**mail, "request_id": "handoff:" + ":".join(p.strip() for p in parts)}


def _require_human_approval(store: Any, run_id: str, step_id: str | None) -> None:
    """The send runs only behind a PERSON's approval that gates this step (#2873). The
    gate is the run's own definition (an ``approval`` ancestor via ``depends_on``), the
    same lookup ``approver_sso`` uses to pick whose token sends — so a send without a
    gate, or gated only by an auto-approve rule, never leaves."""
    from ..tools.mcp_person_pat import approver_of

    with store._conn() as conn:
        gate = approver_of(conn, run_id=run_id, step_id=step_id)
    if not gate or gate.get("auto"):
        raise ApplicationError("Mail sending requires a person's approval before the send "
                               "step", non_retryable=True)


def _validate(payload: dict, targets: list[str], tenant: str) -> None:
    for key in ("request_id", "subject", "body_ref"):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            raise ApplicationError(f"Missing mail input {key}", non_retryable=True)
    if not isinstance(payload.get("to"), list) or not payload["to"] or not all(
        isinstance(value, str) and value.strip() for value in payload["to"]
    ):
        raise ApplicationError("Missing mail recipients", non_retryable=True)
    cc = payload.get("cc")
    if cc is not None and (not isinstance(cc, list) or not all(
        isinstance(value, str) and value.strip() for value in cc
    )):
        raise ApplicationError("Invalid mail cc", non_retryable=True)
    # Approval-card only (ams-w7 R-1): read by approve_send, never sent to the mail server.
    for key in ("approver", "approval_summary"):
        if payload.get(key) is not None and not isinstance(payload[key], str):
            raise ApplicationError(f"Invalid mail input {key}", non_retryable=True)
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


def _check_sent(payload: dict, metadata: dict) -> None:
    """A ``sent`` dispatch without the fields we store is a provider contract break: the mail
    left, so retrying cannot help. Fail loud for a human instead of a KeyError loop."""
    needed = _SENT_FIELDS + (_TRACK_FIELDS if payload.get("wait_for_reply") else ())
    missing = [f for f in needed if not isinstance(metadata.get(f), str) or not metadata[f]]
    if missing:
        raise ApplicationError(
            f"Mail was sent but the provider omitted {', '.join(missing)}", non_retryable=True)
    try:
        _timestamp(metadata["sent_at"])
    except ValueError as exc:
        raise ApplicationError(f"Mail was sent with an invalid sent_at: {exc}",
                               non_retryable=True) from exc


def _record_result(store: Any, key: tuple, payload: dict, metadata: dict) -> dict:
    _check_sent(payload, metadata)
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
                    result_target, correlation_id, subject)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (tenant_id, request_id) DO NOTHING
                """, (*key, metadata["mailbox"], metadata["conversation_id"],
                      metadata["internet_message_id"], sent,
                      sent + timedelta(seconds=payload["reply_timeout_seconds"]), sent,
                      store._json(payload["to"]), payload["result_target"], payload["correlation_id"],
                      payload["subject"]))
        store._exec(conn, """
            UPDATE mail_sends SET result = ?, status = ? WHERE tenant_id = ? AND request_id = ?
            """, (store._json(result), result["status"], *key))
    return result


@register("mail_send")
async def send_mail(ctx: dict, *, mail: dict, allowed_targets: list[str]) -> dict:
    store, tenant, run_id = _scope(ctx)
    mail = _with_request_id(mail, _run_row(store, run_id))
    _validate(mail, allowed_targets, tenant)
    _require_human_approval(store, run_id, ctx.get("task_id"))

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
        stored = row["result"] if isinstance(row["result"], dict) else json.loads(row["result"])
        if stored.get("status") == "send_failed":  # #3019: a rerun stays loud too
            raise _not_sent("send_failed")
        return stored

    # The mail server persists the draft under this ID before asking Graph to send, and
    # dedupes on it. Only the claim holder sends; anyone else reconciles by lookup, and
    # takes the claim over only when the server never stored the dispatch AND the claim
    # is older than CLAIM_TTL (the holder died before its call reached the mailbox).
    dispatch_id = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    status_args = {"dispatch_id": dispatch_id}
    if claimed:
        response = await _send(ctx, store, tenant, key, mail, status_args)
    else:
        response = await _tool(ctx, tenant, "get_mail_dispatch", status_args)
        if response.get("status") == "not_found" and _take_over(store, key, run_id):
            logger.info("Mail send claim taken over (tenant=%s)", tenant)
            response = await _send(ctx, store, tenant, key, mail, status_args)
    if response is None:
        _record_failed(store, key)
        raise _not_sent("send_failed")
    response = await _confirm_pending(ctx, tenant, response, status_args)
    status = response.get("status")
    if status == "sent":
        result = _record_result(store, key, mail, response)
        MAIL_SEND_TOTAL.labels(outcome="sent").inc()
        return result
    if status == "failed":
        _record_failed(store, key)
        raise _not_sent("send_failed")
    # pending (in flight) or not_found under a live claim: a rerun reconciles, and past
    # CLAIM_TTL a not_found dispatch is sent by that rerun. #3019: the step fails loud so
    # the run never reads «succeeded» for a mail nobody knows was sent.
    MAIL_SEND_TOTAL.labels(outcome="unknown").inc()
    raise _not_sent("send_unknown")


async def _confirm_pending(ctx: dict, tenant: str, response: dict, status_args: dict) -> dict:
    """#3035 (FADS-53496): the mail server answers ``pending`` right after a send (Graph
    accepts, then delivers). Ask ``get_mail_dispatch`` again on a bounded schedule until
    the dispatch leaves ``pending``. Read-only: this loop never sends."""
    for delay in CONFIRM_DELAYS_S:
        if response.get("status") != "pending":
            return response
        await asyncio.sleep(delay)
        response = await _tool(ctx, tenant, "get_mail_dispatch", status_args)
    return response


def _not_sent(status: str) -> ApplicationError:
    """#3019 (FADS-53496): a mail that was not confirmed sent fails the step. Returning the
    status let the run end «succeeded» while no step read it."""
    message = ("Thư chưa được gửi." if status == "send_failed"
               else "Chưa xác nhận được thư đã gửi; chạy lại để đối soát.")
    return ApplicationError(message, status, type="MailNotSent", non_retryable=True)


async def _send(ctx: dict, store: Any, tenant: str, key: tuple, mail: dict,
                status_args: dict) -> dict | None:
    """Send under the claim. ``None`` = refused before the mailbox saw it (final)."""
    args = {name: mail[name] for name in ("to", "subject", "body_ref", "attachments", "cc")
            if mail.get(name) is not None}
    try:
        return await _tool(ctx, tenant, "send_tracked_mail", {**args, **status_args}, write=True)
    except McpCallActivityError as exc:
        if exc.reason in _REFUSED_REASONS or call_is_final(exc):
            logger.warning("Mail send refused (tenant=%s reason=%s)", tenant, exc.reason)
            return None
        # The outcome is unknown: the server may have acted. Reconcile, never resend here.
        return await _tool(ctx, tenant, "get_mail_dispatch", status_args)


def _take_over(store: Any, key: tuple, run_id: str) -> bool:
    """Atomically move a claim with no result to this run: at once when this run already
    holds it (its own retry after a crash), else only once older than CLAIM_TTL. The DB
    clock decides, so worker clock skew cannot shorten the TTL."""
    with store._conn() as conn:
        row = store._fetchone(conn, """
            UPDATE mail_sends SET claimed_at = now(), run_id = ?
            WHERE tenant_id = ? AND request_id = ? AND result IS NULL
              AND (run_id = ? OR claimed_at < now() - make_interval(secs => ?))
            RETURNING request_id
            """, (run_id, *key, run_id, CLAIM_TTL.total_seconds()))
    return row is not None


def _record_failed(store: Any, key: tuple) -> dict:
    result = {"request_id": key[1], "status": "send_failed"}
    with store._conn() as conn:
        store._exec(conn, """
            UPDATE mail_sends SET result = ?, status = 'send_failed'
            WHERE tenant_id = ? AND request_id = ? AND result IS NULL
            """, (store._json(result), *key))
    MAIL_SEND_TOTAL.labels(outcome="failed").inc()
    return result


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

    # #3044 (FADS-53554): the reply is an external event found hours later, not the next step
    # of the send ⇒ the result run roots a fresh chain (parentage kept for identity/lineage).
    spawned = start_handoff(store, {
        "parent_run_id": row["run_id"], "step_id": "mail_reply_result",
        "item_key": row["request_id"], "target_workflow": row["result_target"],
        "allowed_targets": targets, "inputs": row["result"],
    }, event_root=True)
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


def _row_failed(store: Any, key: tuple, row: dict, reason: str, now: datetime) -> None:
    """Count a failed scan. At MAX_SCAN_FAILURES a row whose reply was never resolved gets
    a ``tracking_failed`` result and a fresh budget, so the UC still hears about it; a row
    that already has a result (its hand-off keeps failing) is parked for a human."""
    MAIL_TRACK_ERRORS.labels(reason=reason).inc()
    with store._conn() as conn:
        counted = store._fetchone(conn, """
            UPDATE mail_pending SET scan_failures = scan_failures + 1
            WHERE tenant_id = ? AND request_id = ? RETURNING scan_failures, result
            """, key)
        if not counted or counted["scan_failures"] < MAX_SCAN_FAILURES:
            logger.warning("Mail tracking retry scheduled (tenant=%s error=%s)", key[0], reason)
            return
        if counted["result"] is None:
            result = {
                "request_id": row["request_id"], "correlation_id": row["correlation_id"],
                "sent_at": row["sent_at"].isoformat(), "expires_at": row["expires_at"].isoformat(),
                "status": "tracking_failed",
            }
            store._exec(conn, """
                UPDATE mail_pending SET result = ?, scan_failures = 0
                WHERE tenant_id = ? AND request_id = ? AND result IS NULL
                """, (store._json(result), *key))
            logger.error("Mail reply scan gave up after %d failures; handing off tracking_failed "
                         "(tenant=%s request=%s error=%s)", MAX_SCAN_FAILURES, key[0], key[1], reason)
            return
        store._exec(conn, """
            UPDATE mail_pending SET failed_at = ? WHERE tenant_id = ? AND request_id = ?
            """, (now, *key))
    MAIL_TRACK_GIVEN_UP.inc()
    logger.error("Mail result hand-off parked after %d failures (tenant=%s request=%s error=%s)",
                 MAX_SCAN_FAILURES, key[0], key[1], reason)


@register("mail_track_replies")
async def track_replies(ctx: dict, *, allowed_targets: list[str]) -> dict:
    from ..triggers.targets import SpawnRefused

    store, tenant, _ = _scope(ctx)
    now = datetime.now(timezone.utc)
    with store._conn() as conn:
        rows = store._fetchall(conn, """
            SELECT p.*, s.run_id FROM mail_pending p JOIN mail_sends s USING (tenant_id, request_id)
            WHERE p.tenant_id = ? AND p.delivered_at IS NULL AND p.failed_at IS NULL
              AND p.next_scan_at <= ?
            ORDER BY p.next_scan_at, p.request_id LIMIT ?
            """, (tenant, now, BATCH_SIZE))
    delivered = 0
    for row in rows:
        key = tenant, row["request_id"]
        with store._conn() as conn:
            leased = store._fetchone(conn, """
                UPDATE mail_pending SET next_scan_at = ? WHERE tenant_id = ? AND request_id = ?
                AND delivered_at IS NULL AND failed_at IS NULL AND next_scan_at <= ?
                RETURNING request_id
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
                if row.get("subject"):  # #3047 AD-46; rows sent before the column have none
                    result["subject"] = row["subject"]
                if reply:
                    result.update(reply_ref=reply["reply_ref"], received_at=reply["received_at"],
                                  reply_sender=reply["sender"])
                with store._conn() as conn:
                    store._exec(conn, """
                        UPDATE mail_pending SET result = ?
                        WHERE tenant_id = ? AND request_id = ? AND result IS NULL
                        """, (store._json(result), *key))
                    row = {**row, **store._fetchone(conn, """
                        SELECT result FROM mail_pending WHERE tenant_id = ? AND request_id = ?
                        """, key)}
            await _deliver(store, row, allowed_targets)
        except (*_ROW_ERRORS, SpawnRefused) as exc:  # one row; the others keep scanning
            _row_failed(store, key, row, type(exc).__name__, now)
            continue
        with store._conn() as conn:
            store._exec(conn, """
                UPDATE mail_pending SET delivered_at = ? WHERE tenant_id = ? AND request_id = ?
                """, (now, *key))
        delivered += 1
    return {"scanned": len(rows), "delivered": delivered}
