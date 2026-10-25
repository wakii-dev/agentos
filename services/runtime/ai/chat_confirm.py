"""Confirmations bound to ``plan_hash`` — created, then consumed ONCE (G-19).

Harness component: **Governance**. This is the gate between "here is what I
would do" and the first effect: a plan that reached ``gate="ask"`` is parked as a
row, and the only way it can run is a later turn presenting the SAME
``plan_hash`` (plan decision B-P0-4 / SDD ch.7.3).

Storage is the EXISTING ``human_tasks`` inbox (plan AD-8 — no new table): a chat
confirmation is a human task with ``task_type='chat_confirm'``, the plan in
``input_fields`` and the TTL in ``expires_at``. ``worker_id`` is the digital
worker that owns the target workflow, which is what closes wave-1 IR-9 ("a chat
turn has no worker"): it does — the owner of the process being started.

Why the SQL lives here and not behind ``human_inbox.create_task``: that writer is
``async``, keyed on a ``Store`` (it reaches into ``store._conn``), and its
``store=None`` path returns an id WITHOUT persisting — a silent-wrong this gate
must not be built on. Consumption also needs a conditional single-statement
UPDATE that ``human_inbox.complete_task`` does not implement (it has no TTL,
tenant, owner or hash predicate). Both halves therefore live in ONE module, on
the caller's psycopg connection, with parameterised SQL (rules.md §6.5).

**The consume rule** (plan §2.5). One statement does the whole check:

    UPDATE … SET status='completed' …
     WHERE status='pending' AND expires_at > NOW() AND tenant_id = …
       AND input_fields @> '[{"turn_id":…,"plan_hash":…,"principal_sub":…}]'

so "is it still valid?" and "take it" cannot be separated by a context switch.
Two concurrent confirms of the same plan ⇒ exactly ONE gets a row back
(``status='pending'`` is false for the loser); an expired, re-used, mismatched or
someone-else's confirmation returns zero rows and nothing runs. The classifying
SELECT afterwards only chooses the ERROR MESSAGE — the decision is already made.

``principal_sub`` is stored even though plan §2.5 lists only five payload keys:
the same section's red-when-removed test (d) requires "a different principal ⇒
404", and ``human_tasks`` has no owner column, so the owner has to live in the
payload or the check cannot exist. Recorded in the handoff.
"""
from __future__ import annotations

import json
import logging
import secrets
from typing import Any, Mapping

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.ai.chat_confirm")

#: ``human_tasks.task_type`` of a chat confirmation.
TASK_TYPE = "chat_confirm"
#: TTL of a confirmation (SDD ch.7.3: a preview the user left behind must not be
#: executable an hour later).
DEFAULT_TTL_SECONDS = 900
#: Plan kinds that start a durable run — these additionally require the
#: ``runs.trigger`` permission at the chat surface (plan AD-9). ``sheet_page_read``
#: (spec cowork-sheet-row-enrich) starts its run through ``ai/page_read_plan.start``.
RUN_KINDS: frozenset[str] = frozenset({"run_workflow", "run_skill", "sheet_page_read"})


def is_startable(kind: str, target: str = "") -> bool:
    """May a chat confirmation of this plan start a run? A run kind, or an ``action`` on a
    catalog MCP tool (mcp-enablement R-7 — it compiles to an ephemeral workflow, so it
    needs ``runs.trigger`` exactly like a run kind). Any other tool stays preview-only."""
    from .mcp_chat_plan import is_tool_plan

    return kind in RUN_KINDS or is_tool_plan(kind, target)


#: Outcome counter (rules.md §6.7). ``outcome`` is a closed vocabulary, so the
#: cardinality is five series, and "confirmations are being replayed" is visible
#: without reading logs.
CHAT_CONFIRM = Counter(
    "agentos_chat_confirm_total",
    "Chat confirmations by outcome (consumed or refused)",
    ["outcome"],
)

REASON_NOT_FOUND = "not_found"
REASON_CONSUMED = "consumed"
REASON_EXPIRED = "expired"
REASON_MISMATCH = "mismatch"


class ConfirmationError(Exception):
    """A confirmation that may not run. ``reason`` picks the HTTP mapping."""

    def __init__(self, reason: str, message_vi: str) -> None:
        self.reason = reason
        self.message_vi = message_vi
        super().__init__(f"{reason}: {message_vi}")


def _payload(plan: Any, *, principal_sub: str) -> list[dict[str, Any]]:
    return [{
        "plan_hash": str(getattr(plan, "plan_hash", "")),
        "turn_id": str(getattr(plan, "turn_id", "")),
        "kind": str(getattr(plan, "kind", "")),
        "target": str(getattr(plan, "target", "")),
        "params": dict(getattr(plan, "params", {}) or {}),
        "principal_sub": str(principal_sub),
    }]


def create_confirmation(
    conn: Any, *, tenant_id: str, plan: Any, principal_sub: str,
    title: str, worker_id: str | None = None, workflow_id: str | None = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> str:
    """Park ``plan`` as a pending confirmation; returns the task id.

    Idempotent per (tenant, turn, plan_hash): re-asking the same turn re-uses the
    existing pending row instead of leaving a second one to expire, so "the user
    pressed back and the card re-rendered" cannot litter the inbox.
    """
    if not str(getattr(plan, "plan_hash", "")):
        raise ConfirmationError(
            REASON_MISMATCH, "Kế hoạch chưa có dấu xác thực (plan_hash).")
    payload = _payload(plan, principal_sub=principal_sub)
    probe = json.dumps([{k: payload[0][k] for k in ("turn_id", "plan_hash")}],
                       ensure_ascii=False)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM human_tasks WHERE tenant_id = %s AND task_type = %s "
            "AND status = 'pending' AND input_fields @> %s::jsonb LIMIT 1",
            (tenant_id, TASK_TYPE, probe))
        row = cur.fetchone()
        if row is not None:
            return str(row["id"])
        task_id = "htask_" + secrets.token_hex(6)
        cur.execute(
            "INSERT INTO human_tasks (id, task_type, title, description, "
            "input_fields, status, tenant_id, worker_id, workflow_id, "
            "created_at, expires_at) VALUES (%s, %s, %s, %s, %s::jsonb, "
            "'pending', %s, %s, %s, NOW(), "
            "NOW() + make_interval(secs => %s))",
            (task_id, TASK_TYPE, str(title)[:200],
             "Xác nhận trước khi chạy việc (Cổng ý định)",
             json.dumps(payload, ensure_ascii=False, default=str), tenant_id,
             worker_id or None, workflow_id or None, int(ttl_seconds)))
    conn.commit()
    CHAT_CONFIRM.labels(outcome="created").inc()
    return task_id


def peek_confirmation(
    conn: Any, *, tenant_id: str, turn_id: str, principal_sub: str,
    plan_hash: str | None = None,
) -> dict[str, Any] | None:
    """The stored plan for (turn, owner), WITHOUT consuming it.

    Needed before consumption for one reason: the route must know whether the
    plan starts a run, because that requires the ``runs.trigger`` permission as
    well (plan AD-9) — and a 403 must not burn the user's confirmation.

    ``plan_hash`` is deliberately OPTIONAL and normally omitted: scoping the peek
    by hash would turn "you sent the wrong hash" into "no such confirmation"
    (404) when the contract says that case is a 409 mismatch. The hash is checked
    exactly once, by the consuming UPDATE.
    """
    probe: dict[str, Any] = {"turn_id": str(turn_id),
                             "principal_sub": str(principal_sub)}
    if plan_hash:
        probe["plan_hash"] = str(plan_hash)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, status, expires_at, worker_id, workflow_id, input_fields "
            "FROM human_tasks WHERE tenant_id = %s AND task_type = %s "
            "AND input_fields @> %s::jsonb ORDER BY created_at DESC LIMIT 1",
            (tenant_id, TASK_TYPE,
             json.dumps([probe], ensure_ascii=False)))
        row = cur.fetchone()
    if row is None:
        return None
    entry = (row["input_fields"] or [{}])[0]
    return {"task_id": row["id"], "status": row["status"],
            "expires_at": row["expires_at"], "worker_id": row["worker_id"],
            "workflow_id": row["workflow_id"], **dict(entry)}


def consume_confirmation(
    conn: Any, *, tenant_id: str, turn_id: str, plan_hash: str,
    principal_sub: str, idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Take the confirmation for (turn, hash, owner) exactly once.

    Returns the stored plan payload. Raises :class:`ConfirmationError` with
    ``reason`` ∈ ``not_found`` | ``consumed`` | ``expired`` | ``mismatch`` — and
    in every one of those cases NOTHING has been started, because this UPDATE is
    the only door to dispatch.

    ``idempotency_key`` (TD-0466) is stamped on the row in the SAME statement, so
    a retry carrying the same key can be answered with the run this consumption
    started (:func:`find_replay`) instead of a 409.
    """
    probe = json.dumps([{"turn_id": str(turn_id), "plan_hash": str(plan_hash),
                         "principal_sub": str(principal_sub)}],
                       ensure_ascii=False)
    stamp = json.dumps({"idempotency_key": str(idempotency_key)}) if idempotency_key else None
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE human_tasks SET status = 'completed', completed_at = NOW(), "
            "completed_by = %s, response_data = %s::jsonb "
            "WHERE task_type = %s AND status = 'pending' "
            "AND expires_at > NOW() AND tenant_id = %s "
            "AND input_fields @> %s::jsonb "
            "RETURNING id, input_fields, worker_id, workflow_id",
            (str(principal_sub), stamp, TASK_TYPE, tenant_id, probe))
        rows = cur.fetchall()
    conn.commit()
    if len(rows) > 1:
        # Cannot happen through create_confirmation (it re-uses a pending row);
        # log loudly rather than pretend one of them was "the" confirmation.
        logger.warning("chat confirm: %d pending rows for turn %s — consumed all",
                       len(rows), turn_id)
    if rows:
        row = rows[0]
        entry = (row["input_fields"] or [{}])[0]
        CHAT_CONFIRM.labels(outcome="consumed").inc()
        return {"task_id": row["id"], "worker_id": row["worker_id"],
                "workflow_id": row["workflow_id"], **dict(entry)}
    raise _classify(conn, tenant_id=tenant_id, turn_id=turn_id,
                    plan_hash=plan_hash, principal_sub=principal_sub)


def find_replay(
    conn: Any, *, tenant_id: str, turn_id: str, plan_hash: str,
    principal_sub: str, idempotency_key: str,
) -> dict[str, Any] | None:
    """The run a previous consumption with the SAME key started, or ``None``.

    A retry of ``POST /chat`` (dropped connection, double click) must answer with
    the run it already started, not a 409 and never a second run. The match is
    the full binding — same tenant, turn, plan hash, OWNER and key — so a key
    alone (or someone else's key) cannot reach another person's run. READ-ONLY.
    """
    if not idempotency_key:
        return None
    probe = json.dumps([{"turn_id": str(turn_id), "plan_hash": str(plan_hash),
                         "principal_sub": str(principal_sub)}],
                       ensure_ascii=False)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, input_fields, worker_id, workflow_id, response_data "
            "FROM human_tasks WHERE task_type = %s AND tenant_id = %s "
            "AND status = 'completed' AND input_fields @> %s::jsonb "
            "AND response_data ->> 'idempotency_key' = %s "
            "AND response_data ? 'run_id' "
            "ORDER BY completed_at DESC LIMIT 1",
            (TASK_TYPE, tenant_id, probe, str(idempotency_key)))
        row = cur.fetchone()
    if row is None:
        return None
    CHAT_CONFIRM.labels(outcome="replayed").inc()
    entry = (row["input_fields"] or [{}])[0]
    return {"task_id": row["id"], "worker_id": row["worker_id"],
            "workflow_id": row["workflow_id"],
            "run_id": str(row["response_data"]["run_id"]), **dict(entry)}


def record_run(conn: Any, *, task_id: str, run_id: str,
               workflow_id: str | None = None) -> None:
    """Attach the started run to its consumed confirmation (for :func:`find_replay`).

    ``workflow_id`` — a plan whose workflow only exists once it starts (a
    ``sheet_page_read`` plan activates its process at confirm) records it here, so a
    same-key replay relays the right workflow; an existing value is never replaced."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE human_tasks SET response_data = COALESCE(response_data, '{}'::jsonb) "
            "|| jsonb_build_object('run_id', %s::text), "
            "workflow_id = COALESCE(workflow_id, %s) "
            "WHERE id = %s AND task_type = %s AND status = 'completed'",
            (str(run_id), workflow_id or None, str(task_id), TASK_TYPE))
    conn.commit()


def _classify(
    conn: Any, *, tenant_id: str, turn_id: str, plan_hash: str,
    principal_sub: str,
) -> ConfirmationError:
    """Why the UPDATE matched nothing. READ-ONLY — the refusal already happened.

    Scoped to (tenant, turn, owner): a confirmation belonging to someone else is
    indistinguishable from one that never existed, which is the right answer to
    give (no existence oracle across principals).
    """
    probe = json.dumps([{"turn_id": str(turn_id),
                         "principal_sub": str(principal_sub)}],
                       ensure_ascii=False)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, expires_at <= NOW() AS expired, input_fields "
            "FROM human_tasks WHERE tenant_id = %s AND task_type = %s "
            "AND input_fields @> %s::jsonb ORDER BY created_at DESC LIMIT 1",
            (tenant_id, TASK_TYPE, probe))
        row = cur.fetchone()
    if row is None:
        CHAT_CONFIRM.labels(outcome=REASON_NOT_FOUND).inc()
        return ConfirmationError(
            REASON_NOT_FOUND,
            "Không tìm thấy việc cần xác nhận này (có thể đã hết hạn).")
    if str(row["status"]) != "pending":
        CHAT_CONFIRM.labels(outcome=REASON_CONSUMED).inc()
        return ConfirmationError(
            REASON_CONSUMED, "Việc này đã được xác nhận trước đó rồi.")
    if row["expired"]:
        CHAT_CONFIRM.labels(outcome=REASON_EXPIRED).inc()
        return ConfirmationError(
            REASON_EXPIRED, "Xác nhận đã hết hạn — anh chị cho em hỏi lại nhé.")
    # Still pending, still live, still the owner's ⇒ the hash is the only thing
    # left that can differ. Fail-closed on anything else for the same reason.
    CHAT_CONFIRM.labels(outcome=REASON_MISMATCH).inc()
    return ConfirmationError(
        REASON_MISMATCH,
        "Nội dung việc đã thay đổi so với lúc anh chị xem — em xin xác nhận lại.")


def rebuild_plan(stored: Mapping[str, Any], *, turn_id: str) -> Any:
    """Rebuild the typed ``JobPlan`` from a consumed confirmation.

    Integrity is re-proved, not assumed: ``plan_hash`` is recomputed from the
    stored ``(kind, target, params)`` with the SAME function that minted it
    (``intent/plan.py::plan_hash``) and compared to the stored value, so a row
    edited in the database cannot start a different piece of work than the one
    the person approved. ``effects`` / ``delegation_level`` are recomputed from
    the registries (``intent/gate.py::effect_and_level``) rather than stored —
    the blast radius of a capability is a property of the capability, and
    re-reading it means a capability that was tightened since the preview is
    honoured now.
    """
    from services.runtime.intent.gate import effect_and_level
    from services.runtime.intent.labels import kind_of
    from services.runtime.intent.plan import GATE_ALLOW, JobPlan, plan_hash

    kind = str(stored.get("kind") or "")
    target = str(stored.get("target") or "")
    params = dict(stored.get("params") or {})
    expected = str(stored.get("plan_hash") or "")
    actual = plan_hash(kind, target, params)
    if expected != actual:
        raise ConfirmationError(
            REASON_MISMATCH,
            "Dữ liệu xác nhận không khớp dấu xác thực — em không chạy việc này.")
    effects, level = effect_and_level(target, kind=kind_of(target))
    # ``gate=allow``: S5 said "ask", a human answered, so the plan is authorised
    # NOW. Leaving it at ``ask`` would make a future caller that goes through
    # ``dispatch.dispatch`` silently re-preview an approved plan instead of
    # running it — the same work asked twice is a silent-wrong, not a safeguard.
    return JobPlan(
        plan_id="plan_" + secrets.token_hex(6), turn_id=str(turn_id), kind=kind,
        target=target, label_source="confirmed", confidence=1.0, params=params,
        missing=(), effects=effects, delegation_level=level, gate=GATE_ALLOW,
        plan_hash=actual)


__all__ = [
    "CHAT_CONFIRM", "DEFAULT_TTL_SECONDS", "REASON_CONSUMED", "REASON_EXPIRED",
    "REASON_MISMATCH", "REASON_NOT_FOUND", "RUN_KINDS", "TASK_TYPE",
    "ConfirmationError", "consume_confirmation", "create_confirmation",
    "is_startable", "peek_confirmation", "rebuild_plan",
]
