"""O-5 (second half) — a shift that needs a login WAITS instead of ending.

Spec: ``docs/specs/v3-teach-byot.html`` O-5 — *"thiếu phiên ⇒ ca làm dừng, báo người
đó đăng nhập (Portal/Cowork), đăng nhập xong chạy tiếp"*, Design: *"trạng thái
``awaiting_login`` (degrade-to-resolvable), thông báo Portal + Cowork, tiếp tục bằng
signal"*.

Harness component (rules.md §0): **Validation/Governance** — the deterministic
"degrade-to-resolvable" wrapper around a step whose precondition only a HUMAN can
satisfy. Invariant 4: a boundary either fails loud or degrades to a state a person
can resolve. ``session_runner_gate`` makes the refusal loud (never another person's
session); this module makes it RESOLVABLE.

The three parts
===============
1. :func:`park_and_raise_awaiting_login` (activity side, has DB) — writes the
   "Cần đăng nhập <hệ thống>" task into the EXISTING human-in-the-loop inbox and
   flips the run to ``awaiting_login``, then raises the typed error.
2. :func:`frontier_with_login_waits` (workflow side, deterministic) — catches that
   error, waits for the login signal, and re-enters the frontier with ONLY the steps
   that never finished, so the shift continues **from that step**.
3. :func:`pending_login_waits` / :func:`resolve_login_wait` (API side) — what the
   post-capture hook in ``routes_sessions`` calls once the person has logged in.

Reuse, not a second path (§13.1.3)
==================================
* inbox          → ``human_inbox.create_task`` / ``complete_task`` (the ONE writer
                   of ``human_tasks``; ``GET /tasks/pending`` already lists it, and
                   Cowork reads the same inbox).
* run status     → ``Store.set_run_status`` (the ONE guarded status writer).
* resume signal  → the workflow's EXISTING ``approve`` signal + ``_signal_seq``
                   counter, delivered by the API's existing
                   ``_signal_workflow_approve`` (SignalWithStart, heals a lost
                   handle). The key is NAMESPACED (:func:`login_wait_key` →
                   ``login:<run_id>``) so it can never collide with an approval id,
                   and the workflow re-derives it from ``run_id`` alone — nothing has
                   to be plumbed through the Temporal failure payload.
                   WHY this channel and not a new ``@workflow.signal``: ``workflow.py``
                   is exactly at its size ceiling (2547 LOC) so its integration is a
                   NET-ZERO line swap; the mechanism being reused is identical ("a
                   human completed the thing this run waits on, keyed by id"), only
                   the key namespace differs. A dedicated signal name is the better
                   long-term shape and is logged as debt, not smuggled in here.
* step retry     → re-entering ``_run_frontier`` with the unfinished steps. The
                   frontier already filters ``depends_on`` to the ids it was GIVEN,
                   so finished steps simply vanish from the graph while their outputs
                   stay in ``vars_`` for ``${ref}`` resolution. No new scheduler.

Determinism (why no ``workflow.patched`` gate)
==============================================
On a run that never parks, this wrapper issues the SAME commands in the SAME order
as calling ``_run_frontier`` directly — the ``try``/list-comprehension are pure
Python and emit nothing — so an in-flight run replays byte-identically. The parking
branch is reachable ONLY through the ``AwaitingLoginError`` that this spec
introduces, so no recorded history can diverge against it. The wait itself is a
``wait_condition`` + durable timer (replayed from history, never a wall clock).

Sandbox safety: module level imports NOTHING but ``temporalio``/stdlib typing —
``store``/``psycopg``/``human_inbox`` are imported INSIDE the DB-side functions, so
the Temporal workflow sandbox (which rejects pandas & friends) can import this
module from the workflow body.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

logger = logging.getLogger("agentos.runtime.session_resume")

#: ``human_tasks.task_type`` of a login request (see ``migrations/run_awaiting_login``).
LOGIN_TASK_TYPE = "login_required"

#: The non-terminal run status a parked shift carries.
AWAITING_LOGIN_STATUS = "awaiting_login"

#: Namespace for the resume key on the shared ``approve`` signal channel. The colon
#: cannot appear in an approval id, so the two key spaces are disjoint.
LOGIN_WAIT_PREFIX = "login:"

#: How long a parked shift waits for its person before it gives up and fails for
#: real. Kept WELL under the 4h stale-run reaper (``_STALE_RUN_REAP_SECONDS``) so the
#: timeout is OURS — an honest "nobody logged in" failure with a cause — instead of
#: the reaper silently failing the row out from under the wait.
LOGIN_WAIT_TIMEOUT = timedelta(hours=2)

#: A shift may park at most this many times. Bounded on purpose: if the person logs
#: in to the WRONG portal the step fails the same way again, and an unbounded loop
#: would park/resume forever. On the last strike the original error propagates.
MAX_LOGIN_WAITS = 3


def login_wait_key(run_id: str) -> str:
    """The signal key for "this run is waiting for a login" — derived from the run
    id alone, so the workflow and the API compute it independently (nothing travels
    through the Temporal failure payload, which only preserves type + message)."""
    return f"{LOGIN_WAIT_PREFIX}{run_id}"


def login_signal_payload(run_id: str, *, resolved_by: str, task_id: str = "",
                         source_system: str = "") -> dict:
    """Payload for the ``approve``-channel resume signal.

    ``approval_id`` IS the namespaced login key (that is the field the signal handler
    keys its counter by). The rest is audit breadcrumbs for the workflow history:
    who logged in, which inbox task this clears, which portal."""
    return {"approval_id": login_wait_key(run_id), "status": "session_ready",
            "terminal": True, "decided_by": resolved_by, "task_id": task_id,
            "source_system": source_system, "run_id": run_id}


def login_task_title(source_system: str | None) -> str:
    """Inbox/Cowork headline. Names the portal, because "action required" without the
    system name is not actionable."""
    return f"Cần đăng nhập {source_system or 'hệ thống nguồn'}"


def _login_task_fields(target_url: str | None, session_key: str | None) -> list[dict]:
    """``human_tasks.input_fields`` for a login request.

    The inbox renders fields from this list; a login needs no typed input (the user
    logs in through the EXISTING session flow), so the entries are read-only hints
    that give the UI its call-to-action target. Shaped like the OTP/manual entries
    the inbox already renders, so no consumer needs a special case."""
    return [
        {"name": "login", "label": "Đăng nhập hệ thống", "type": "session_login",
         "required": True, "target_url": target_url or "", "session_key": session_key or ""},
    ]


async def park_login_wait(
    store: Any, *, run_id: str, tenant_id: str, step_id: str | None,
    on_behalf_of: str | None, source_system: str | None, target_url: str | None,
    session_key: str | None = None, worker_id: str | None = None,
    workflow_id: str | None = None, message: str = "", title: str | None = None,
    wait_cause: str | None = None,
) -> str | None:
    """Park ``run_id``: one inbox task + the ``awaiting_login`` run status.

    Returns the task id, or ``None`` when the run cannot be parked (no ``run_id`` —
    a direct unit call of the activity — or the DB write failed). ``None`` means the
    caller's raise stays a plain terminal failure: today's behaviour, never a silent
    success.

    Idempotent per (run, step): a Temporal activity retry of the same step must not
    pile up identical "please log in" notices, so an existing PENDING task is
    returned instead of inserting a second one.

    ``wait_cause`` (#3070) = which sign-in clears the wait, in its OWN column
    (``human_tasks.wait_cause``; NULL = any live bearer — ``mcp_person_session``); a re-park
    with another cause restates the pending task (``human_inbox.restate_task``).
    """
    if not run_id:
        return None
    try:
        existing = _pending_task_for_step(store, run_id=run_id, step_id=step_id)
        task_id = existing
        if task_id is None:
            from .human_inbox import create_task
            task_id = await create_task(
                task_type=LOGIN_TASK_TYPE,
                title=title or login_task_title(source_system),
                description=message or "",
                input_fields=_login_task_fields(target_url, session_key),
                # The task must outlive the workflow's own wait, or the inbox would
                # expire the notice while the run is still waiting for it.
                timeout_seconds=int(LOGIN_WAIT_TIMEOUT.total_seconds()) + 600,
                tenant_id=tenant_id or "",
                worker_id=worker_id or "",
                workflow_id=workflow_id,
                run_id=run_id,
                step_id=step_id,
                assignee=on_behalf_of,
                source_system=source_system,
                wait_cause=wait_cause,
                store=store,
            )
        else:  # #3070: parked again while pending — the newest refusal names the cause
            from .human_inbox import restate_task
            restate_task(store, task_id, description=message or "", wait_cause=wait_cause)
        # Non-terminal by design (migrations/run_awaiting_login): the run keeps the
        # awaiting_login → running → succeeded transitions it needs.
        store.set_run_status(run_id, AWAITING_LOGIN_STATUS, None, message or None)
        store.audit(run_id=run_id, event_type="run.awaiting_login",
                    payload={"task_id": task_id, "step_id": step_id,
                             "on_behalf_of": on_behalf_of,
                             "source_system": source_system, "wait_cause": wait_cause})
        # #2327 H-27: no username in the log — the task id names the person's inbox item.
        logger.info("run %s parked awaiting_login (step=%s system=%s task=%s)",
                    run_id, step_id, source_system, task_id)
        return task_id
    except Exception as exc:  # noqa: BLE001 — see docstring: degrade to today's hard fail
        logger.warning("could not park run %s awaiting_login: %s", run_id, exc)
        return None


def _pending_task_for_step(store: Any, *, run_id: str, step_id: str | None) -> str | None:
    """Id of the PENDING login task already open for this (run, step), if any."""
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        row = store._fetchone(  # noqa: SLF001
            conn,
            "SELECT id FROM human_tasks WHERE run_id=? AND task_type=? "
            "AND status='pending' AND COALESCE(step_id,'')=COALESCE(?,'') "
            "ORDER BY created_at DESC LIMIT 1",
            (run_id, LOGIN_TASK_TYPE, step_id),
        )
    return dict(row)["id"] if row else None


def login_wait(store: Any, run_id: str) -> tuple[str | None, str | None]:
    """Why ``run_id`` waits for a person and WHO must act (#2374, #2418): ``("session", person)``
    when its newest pending login task is a session wait (``mcp_person_session.is_session_wait``
    — a sign-in lapsed; ``person`` = the per-item acting person of an ``:actor:`` wait, else
    ``None``), ``("connection", None)`` for any other login wait, ``(None, None)`` with no
    pending task. ONE rule for every chat card (``chat_stream`` relay, ``_kb_chat_viewer``
    reload): the wait's ``source_system`` is the only source."""
    from .tools.mcp_person_session import is_session_wait, session_wait_actor

    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        row = store._fetchone(  # noqa: SLF001
            conn,
            "SELECT source_system FROM human_tasks WHERE run_id=%s AND task_type=%s "
            "AND status='pending' ORDER BY created_at DESC LIMIT 1",
            (run_id, LOGIN_TASK_TYPE),
        )
    if not row:
        return None, None
    source = dict(row).get("source_system")
    if not is_session_wait(source):
        return "connection", None
    return "session", session_wait_actor(source)


def login_wait_kind(store: Any, run_id: str) -> str | None:
    """``login_wait``'s kind alone (#2374 callers)."""
    return login_wait(store, run_id)[0]


async def park_and_raise_awaiting_login(
    store: Any, *, run_id: str, tenant_id: str, step_id: str | None = None,
    on_behalf_of: str | None, source_system: str | None = None,
    target_url: str | None = None, session_key: str | None = None,
    worker_id: str | None = None, recording_id: str | None = None,
    op_id: str | None = None, workflow_id: str | None = None,
    message: str | None = None, title: str | None = None, wait_cause: str | None = None,
) -> None:
    """The ONE call an activity makes when the person it acts for must act first.

    Parks the shift (inbox + status) and THEN raises — in that order, so a run is
    never left failed-without-a-notice. The raise itself stays in
    ``session_runner_gate`` (one owner of the error type and its message), this
    function only guarantees the resolvable half happens first. ``message`` / ``title``
    replace the portal-login wording when the one action is another (e.g. registering a
    personal access token — ``tools/mcp_person_pat``); default = today's login text.
    """
    from .session_runner_gate import awaiting_login_message, raise_awaiting_login

    message = message or awaiting_login_message(
        on_behalf_of=on_behalf_of, source_system=source_system, target_url=target_url)
    await park_login_wait(
        store, run_id=run_id, tenant_id=tenant_id, step_id=step_id,
        on_behalf_of=on_behalf_of, source_system=source_system, target_url=target_url,
        session_key=session_key, worker_id=worker_id, workflow_id=workflow_id,
        message=message, title=title, wait_cause=wait_cause,
    )
    raise_awaiting_login(
        on_behalf_of=on_behalf_of, source_system=source_system, target_url=target_url,
        worker_id=worker_id, recording_id=recording_id, op_id=op_id,
        session_key=session_key, message=message,
    )


def park_context(ctx: dict) -> dict:
    """Pull the park facts out of an activity ctx (one reader, every call site).

    Mirrors ``live_fetch._resolve_run_chain`` / ``session_runner_gate._from_inputs``:
    the in-process executor puts run inputs at ``ctx["inputs"]``, the Temporal worker
    nests them under ``_inputs``. Missing pieces degrade to "cannot park" rather than
    inventing an id (``park_login_wait`` returns ``None``)."""
    inputs = ctx.get("inputs") or {}
    nested = inputs.get("_inputs") if isinstance(inputs.get("_inputs"), dict) else {}
    from .session_runner_gate import resolve_run_actor
    return {
        "store": ctx.get("store"),
        "run_id": str(ctx.get("run_id") or inputs.get("run_id")
                      or (nested or {}).get("run_id") or ""),
        "tenant_id": str(ctx.get("tenant_id") or inputs.get("chain")
                         or (nested or {}).get("chain") or ""),
        "step_id": ctx.get("task_id") or ctx.get("step_id"),
        "on_behalf_of": resolve_run_actor(ctx),
    }


# ── Workflow side (deterministic) ───────────────────────────────────────────

def is_awaiting_login_failure(exc: BaseException) -> bool:
    """True when a step failed ONLY because its person has no live login session.

    Matches on the Temporal failure TYPE, which is the one piece of the activity's
    exception that survives the boundary (``ApplicationError(type=type(exc).__name__)``
    in ``_run_step_with_retry``) — hence the dedicated ``AwaitingLoginError`` class
    rather than a message substring, which would break the first time the copy is
    reworded. Walks the ``__cause__`` chain because the workflow body sees an
    ``ActivityError`` wrapping the ``ApplicationError``.
    """
    from .session_runner_gate import AWAITING_LOGIN_TYPE
    seen = 0
    cur: BaseException | None = exc
    while cur is not None and seen < 10:
        if type(cur).__name__ == AWAITING_LOGIN_TYPE:
            return True
        if getattr(cur, "type", None) == AWAITING_LOGIN_TYPE:
            return True
        cur = cur.__cause__ or getattr(cur, "cause", None)
        seen += 1
    return False


async def frontier_with_login_waits(
    wf: Any, steps: list[dict], vars_: dict, outputs: dict, **kw: Any,
) -> str:
    """``_run_frontier`` + "a missing login parks the shift instead of ending it".

    Behaviour, in one sentence: run the frontier; if a step failed because the person
    the run acts for has no live session, wait (bounded) for the login signal and
    re-enter the frontier with only the steps that never produced an output — so the
    shift resumes FROM THAT STEP and everything already done stays done.

    Pruning is by ``outputs`` ONLY, because every exit path of ``_execute_step``
    (success, guard-skip, governance verdict, pre-action block) writes
    ``outputs[step_id]`` while the step that raised never does. ``vars_`` is NOT used
    as the done-marker: it starts as a copy of the run INPUTS, so an input that
    happened to share a step's id would silently skip that step.

    Known, accepted re-work: when a PARALLEL batch fails, the siblings that finished
    in that batch had not been merged into ``outputs`` yet (the frontier merges after
    ``gather``), so they re-dispatch on resume. Side-effecting steps are barriers
    (they never share a batch), so what re-runs is idempotent reads — and the
    alternative today is re-running the ENTIRE shift by hand.
    """
    from temporalio import workflow

    import asyncio

    run_id = str(kw.get("run_id") or "")
    pending = list(steps)
    for attempt in range(MAX_LOGIN_WAITS + 1):
        try:
            return await wf._run_frontier(pending, vars_, outputs, **kw)  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001 — only awaiting_login is handled
            if not is_awaiting_login_failure(exc) or not run_id:
                raise
            if attempt >= MAX_LOGIN_WAITS:
                workflow.logger.warning(
                    "run %s stayed unresolvable after %d login waits — failing",
                    run_id, MAX_LOGIN_WAITS)
                raise
            key = login_wait_key(run_id)
            seen = wf._signal_seq.get(key, 0)  # noqa: SLF001 - shared signal counter
            workflow.logger.info(
                "run %s awaiting login (wait %d/%d, key=%s)",
                run_id, attempt + 1, MAX_LOGIN_WAITS, key)
            # The activity already wrote the inbox task + the awaiting_login status
            # (it owns the DB); the workflow only waits. A timeout is NOT an error
            # here — it means nobody logged in, so we loop once more and the next
            # frontier attempt fails for real with the original cause.
            #
            # Caught NARROWLY: ``workflow.wait_condition`` is backed by
            # ``asyncio.wait_for`` and raises ``asyncio.TimeoutError`` on timeout
            # (Context7, temporalio/sdk-python 1.30.0 — "A ``timeout`` can optionally
            # be provided which will throw a ``asyncio.TimeoutError`` if reached").
            # A blanket ``except Exception`` here would also swallow a
            # ``NondeterminismError`` raised during replay and re-report it as
            # "nobody logged in" — masking a replay bug as a user-fixable one. A
            # ``CancelledError`` is a ``BaseException``, so run cancellation
            # propagates either way.
            try:
                await workflow.wait_condition(
                    lambda: wf._signal_seq.get(key, 0) > seen,  # noqa: SLF001
                    timeout=LOGIN_WAIT_TIMEOUT,
                )
            except asyncio.TimeoutError:
                workflow.logger.warning(
                    "run %s was not unblocked within %s — failing with the original cause",
                    run_id, LOGIN_WAIT_TIMEOUT)
                raise exc from None
            # Resume FROM the step that parked: everything with an output is done.
            pending = [s for s in pending if s["id"] not in outputs]
            if not pending:
                return "done"
    raise AssertionError("unreachable: the loop above always returns or raises")


# ── run end: a finished shift waits for nobody (#1616) ──────────────────────

def close_login_waits(store: Any, run_id: str, run_status: str) -> list[str]:
    """Cancel ``run_id``'s pending login waits once the run reached ``run_status``
    (terminal). Called by the ONE run-status writer (``Store.set_run_status``), so every
    way a shift ends — the cancel route, the wait timing out, ``MAX_LOGIN_WAITS``, the
    stale-run reaper — closes its "Cần đăng nhập …" notice, and a later login can no
    longer "resume" a finished run. Writes through ``human_inbox`` (the one task writer)
    and audits ``run.login_wait_closed`` when it closed anything."""
    from .human_inbox import cancel_run_tasks

    closed = cancel_run_tasks(store, run_id, task_types=(LOGIN_TASK_TYPE,),
                              reason=f"run_{run_status}")
    if closed:
        store.audit(run_id=run_id, event_type="run.login_wait_closed",
                    payload={"task_ids": closed, "run_status": run_status})
    return closed


# ── API side: the post-login hook ───────────────────────────────────────────

def pending_login_waits(
    store: Any, *, tenant_id: str, assignee: str, source_system: str | None = None,
) -> list[dict]:
    """Shifts parked waiting for THIS person (optionally on THIS portal).

    Scoped by tenant AND assignee: a login clears only the waits that asked for that
    person — which is the BYOT rule restated on the resume side (somebody else
    logging in must never unblock a run that needs this person's session).
    """
    if not assignee:
        return []
    # A wait whose run already ended is no wait (#1616): rows left pending before
    # ``close_login_waits`` existed must never "resume" — i.e. re-start — a finished run.
    sql = ("SELECT id, run_id, step_id, source_system, worker_id, assignee, wait_cause, "
           "created_at FROM human_tasks WHERE tenant_id=? AND assignee=? AND task_type=? "
           "AND status='pending' AND NOT EXISTS (SELECT 1 FROM runs r WHERE "
           "r.run_id = human_tasks.run_id AND r.status = ANY(?))")
    from .store import _RUN_TERMINAL_STATUSES
    params: list[Any] = [tenant_id, assignee, LOGIN_TASK_TYPE, list(_RUN_TERMINAL_STATUSES)]
    if source_system:
        sql += " AND COALESCE(source_system,'')=?"
        params.append(source_system)
    sql += " ORDER BY created_at"
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        rows = store._fetchall(conn, sql, tuple(params))  # noqa: SLF001
    return [dict(r) for r in rows]


async def resolve_login_wait(
    store: Any, task_id: str, *, run_id: str, resolved_by: str,
    session_key: str | None = None,
) -> bool:
    """Clear one login wait: complete the inbox task, un-park the run.

    Returns True when THIS call was the one that cleared it. ``complete_task``
    updates ``WHERE status='pending'`` and reports whether the row actually
    transitioned, so two captures racing for the same wait cannot both claim it (the
    loser would otherwise send a second, meaningless resume signal) — and the status
    write moves the run back to ``running`` so the resumed shift is not displayed as
    still-waiting.

    The Temporal signal is NOT sent here: transport belongs to the API layer (which
    owns the Temporal client and its no-wedge recovery). This function is the DB half
    only — see the hook in ``routes_sessions.session_capture``.
    """
    from .human_inbox import complete_task

    cleared = await complete_task(
        task_id, {"session_key": session_key or "", "resolved_by": resolved_by},
        resolved_by, store=store)
    if not cleared:
        return False
    if run_id:
        store.set_run_status(run_id, "running")
        # ``step_id`` names the parked step (review UI-8): a client closes only that
        # step's "Tôi đã đăng nhập" box — the task row is the one source, for both doors.
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            row = store._fetchone(conn, "SELECT step_id FROM human_tasks WHERE id=?",  # noqa: SLF001
                                  (task_id,))
        store.audit(run_id=run_id, event_type="run.login_resolved",
                    payload={"task_id": task_id, "resolved_by": resolved_by,
                             "session_key": session_key,
                             "step_id": (dict(row).get("step_id") if row else None) or None})
    return True


__all__ = [
    "AWAITING_LOGIN_STATUS",
    "close_login_waits",
    "LOGIN_TASK_TYPE",
    "LOGIN_WAIT_TIMEOUT",
    "MAX_LOGIN_WAITS",
    "frontier_with_login_waits",
    "is_awaiting_login_failure",
    "login_signal_payload",
    "login_task_title",
    "login_wait_key",
    "park_and_raise_awaiting_login",
    "park_context",
    "park_login_wait",
    "pending_login_waits",
    "resolve_login_wait",
]
