"""The ``plan_hash`` confirmation gate on REAL Postgres (plan §2.5, B-P0-4).

These are the red-when-removed tests the plan names, and they run on a real
cloned database (``pg_conn``) because the whole guarantee is SQL: ``jsonb``
containment, a conditional single-statement UPDATE and ``NOW()`` against
``expires_at``. A sqlite double would prove nothing about any of them.

    (a) a different ``plan_hash``        ⇒ refused, nothing started
    (b) two concurrent confirms          ⇒ exactly ONE wins
    (c) an expired confirmation          ⇒ refused
    (d) a different principal            ⇒ invisible (not an existence oracle)

Plus the integrity rule: a row edited in the database cannot start a different
piece of work than the one the person approved.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg.rows import dict_row

from services.runtime.ai import chat_confirm
from services.runtime.intent.plan import JobPlan, plan_hash

TENANT = "fptshop"
OWNER = "finance.lead"


def _plan(turn_id="turn_a91c3f", params=None) -> JobPlan:
    params = {"start_date": "2026-10-20", "days": 1} if params is None else params
    return JobPlan(
        plan_id="plan_1", turn_id=turn_id, kind="run_workflow",
        target="workflow:wf_leave_request", label_source="t0", confidence=0.9,
        params=params, effects="write", delegation_level=3, gate="ask",
        plan_hash=plan_hash("run_workflow", "workflow:wf_leave_request", params))


def _park(conn, plan=None, **kw) -> str:
    return chat_confirm.create_confirmation(
        conn, tenant_id=TENANT, plan=plan or _plan(), principal_sub=OWNER,
        title="Xác nhận: Xin nghỉ phép", workflow_id="wf_leave_request",
        **kw)


def _runs(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM runs")
        return int(cur.fetchone()["n"])


# ── parking a confirmation ───────────────────────────────────────────────────

def test_a_pending_confirmation_lands_in_the_existing_human_task_inbox(pg_conn):
    """Plan AD-8: no new table — a chat confirmation IS a human task, and its
    worker is the owner of the process being started."""
    task_id = _park(pg_conn, worker_id=None)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT task_type, status, tenant_id, workflow_id, "
                    "input_fields, expires_at > NOW() AS live "
                    "FROM human_tasks WHERE id = %s", (task_id,))
        row = cur.fetchone()
    assert row["task_type"] == "chat_confirm" and row["status"] == "pending"
    assert row["tenant_id"] == TENANT and row["workflow_id"] == "wf_leave_request"
    assert row["live"] is True
    entry = row["input_fields"][0]
    assert entry["plan_hash"] == _plan().plan_hash
    assert entry["params"] == {"start_date": "2026-10-20", "days": 1}


def test_re_asking_the_same_turn_reuses_the_pending_row(pg_conn):
    """A re-rendered card must not litter the inbox with expiring twins."""
    first, second = _park(pg_conn), _park(pg_conn)
    assert first == second
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM human_tasks WHERE task_type = %s",
                    (chat_confirm.TASK_TYPE,))
        assert int(cur.fetchone()["n"]) == 1


def test_a_plan_without_a_hash_cannot_be_parked(pg_conn):
    plan = JobPlan(plan_id="p", turn_id="t", kind="run_workflow",
                   target="workflow:wf_x", label_source="t0", confidence=1.0)
    with pytest.raises(chat_confirm.ConfirmationError):
        _park(pg_conn, plan=plan)


# ── (a) the hash binds the confirmation ──────────────────────────────────────

def test_a_different_plan_hash_is_refused_and_starts_nothing(pg_conn):
    _park(pg_conn)
    before = _runs(pg_conn)
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id=TENANT, turn_id="turn_a91c3f",
            plan_hash="sha256:deadbeef", principal_sub=OWNER)
    assert caught.value.reason == chat_confirm.REASON_MISMATCH
    assert _runs(pg_conn) == before
    with pg_conn.cursor() as cur:  # still pending: a wrong hash must not burn it
        cur.execute("SELECT status FROM human_tasks WHERE task_type = %s",
                    (chat_confirm.TASK_TYPE,))
        assert cur.fetchone()["status"] == "pending"


def test_the_right_hash_is_accepted_exactly_once(pg_conn):
    _park(pg_conn)
    plan = _plan()
    consumed = chat_confirm.consume_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
        plan_hash=plan.plan_hash, principal_sub=OWNER)
    assert consumed["params"] == plan.params
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
            plan_hash=plan.plan_hash, principal_sub=OWNER)
    assert caught.value.reason == chat_confirm.REASON_CONSUMED


# ── (b) the race ─────────────────────────────────────────────────────────────

def test_two_concurrent_confirms_of_one_plan_produce_exactly_one_winner(
        pg_store, pg_conn):
    """The whole point of the single-statement UPDATE: "is it still valid?" and
    "take it" cannot be separated by a context switch. RED if the implementation
    ever splits into SELECT-then-UPDATE."""
    _park(pg_conn)
    plan = _plan()

    def _attempt() -> str:
        with psycopg.connect(pg_store.dsn, row_factory=dict_row) as conn:
            try:
                chat_confirm.consume_confirmation(
                    conn, tenant_id=TENANT, turn_id=plan.turn_id,
                    plan_hash=plan.plan_hash, principal_sub=OWNER)
                return "won"
            except chat_confirm.ConfirmationError as exc:
                return exc.reason

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: _attempt(), range(2)))
    assert outcomes.count("won") == 1, outcomes
    assert chat_confirm.REASON_CONSUMED in outcomes


# ── (c) the TTL ──────────────────────────────────────────────────────────────

def test_an_expired_confirmation_is_refused(pg_conn):
    """A preview the user walked away from must not be executable later
    (SDD ch.7.3)."""
    _park(pg_conn, ttl_seconds=1)
    with pg_conn.cursor() as cur:  # don't sleep: move the clock
        cur.execute("UPDATE human_tasks SET expires_at = NOW() - interval '1 second' "
                    "WHERE task_type = %s", (chat_confirm.TASK_TYPE,))
    pg_conn.commit()
    plan = _plan()
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
            plan_hash=plan.plan_hash, principal_sub=OWNER)
    assert caught.value.reason == chat_confirm.REASON_EXPIRED


# ── (d) the owner + the tenant ───────────────────────────────────────────────

def test_another_principal_cannot_see_or_consume_the_confirmation(pg_conn):
    _park(pg_conn)
    plan = _plan()
    assert chat_confirm.peek_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
        principal_sub="finance.other") is None
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
            plan_hash=plan.plan_hash, principal_sub="finance.other")
    assert caught.value.reason == chat_confirm.REASON_NOT_FOUND


def test_another_tenant_cannot_consume_the_confirmation(pg_conn):
    _park(pg_conn)
    plan = _plan()
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id="longchau", turn_id=plan.turn_id,
            plan_hash=plan.plan_hash, principal_sub=OWNER)
    assert caught.value.reason == chat_confirm.REASON_NOT_FOUND


def test_peek_does_not_consume_so_a_403_cannot_burn_a_confirmation(pg_conn):
    """The route peeks to learn whether ``runs.trigger`` is required; that read
    must leave the confirmation usable."""
    _park(pg_conn)
    plan = _plan()
    peeked = chat_confirm.peek_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id, principal_sub=OWNER)
    assert peeked["status"] == "pending" and peeked["kind"] == "run_workflow"
    assert chat_confirm.consume_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
        plan_hash=plan.plan_hash, principal_sub=OWNER)["task_id"]


# ── integrity of what actually runs ──────────────────────────────────────────

def test_the_rebuilt_plan_is_the_approved_plan(pg_conn):
    _park(pg_conn)
    plan = _plan()
    consumed = chat_confirm.consume_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
        plan_hash=plan.plan_hash, principal_sub=OWNER)
    rebuilt = chat_confirm.rebuild_plan(consumed, turn_id=plan.turn_id)
    assert rebuilt.plan_hash == plan.plan_hash
    assert rebuilt.params == plan.params
    assert rebuilt.target == "workflow:wf_leave_request"
    # Blast radius is re-read from the registries, never from the stored row.
    assert rebuilt.effects == "write" and rebuilt.delegation_level >= 2
    # The human answered the ask, so the plan is authorised now — otherwise a
    # caller going through ``dispatch.dispatch`` would silently re-preview it.
    assert rebuilt.gate == "allow"


def test_a_tampered_row_cannot_start_different_work(pg_conn):
    """Defence in depth: if the parked payload is edited in the database, the
    recomputed hash no longer matches and nothing runs."""
    _park(pg_conn)
    plan = _plan()
    tampered = {"plan_hash": plan.plan_hash, "turn_id": plan.turn_id,
                "kind": "run_workflow", "target": "workflow:wf_leave_request",
                "params": {"start_date": "2026-10-20", "days": 30},
                "principal_sub": OWNER}
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE human_tasks SET input_fields = %s::jsonb "
                    "WHERE task_type = %s",
                    (json.dumps([tampered]), chat_confirm.TASK_TYPE))
    pg_conn.commit()
    consumed = chat_confirm.consume_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id,
        plan_hash=plan.plan_hash, principal_sub=OWNER)
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.rebuild_plan(consumed, turn_id=plan.turn_id)
    assert caught.value.reason == chat_confirm.REASON_MISMATCH


def test_a_confirmation_that_never_existed_is_not_found(pg_conn):
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id=TENANT, turn_id="turn_ghost",
            plan_hash="sha256:whatever", principal_sub=OWNER)
    assert caught.value.reason == chat_confirm.REASON_NOT_FOUND


# ── TD-0466: Idempotency-Key makes a retry return the SAME run ───────────────

def _consume_and_record(conn, key: str, run_id: str = "run_first") -> str:
    plan = _plan()
    consumed = chat_confirm.consume_confirmation(
        conn, tenant_id=TENANT, turn_id=plan.turn_id, plan_hash=plan.plan_hash,
        principal_sub=OWNER, idempotency_key=key)
    chat_confirm.record_run(conn, task_id=consumed["task_id"], run_id=run_id)
    return consumed["task_id"]


def _replay(conn, key: str, *, owner: str = OWNER, plan_hash_value: str | None = None):
    plan = _plan()
    return chat_confirm.find_replay(
        conn, tenant_id=TENANT, turn_id=plan.turn_id,
        plan_hash=plan_hash_value or plan.plan_hash, principal_sub=owner,
        idempotency_key=key)


def test_a_retry_with_the_same_key_finds_the_run_already_started(pg_conn):
    _park(pg_conn)
    _consume_and_record(pg_conn, "key-1")
    replay = _replay(pg_conn, "key-1")
    assert replay is not None and replay["run_id"] == "run_first"
    # Same binding as the original: the plan rebuilt from it is the approved one.
    assert chat_confirm.rebuild_plan(replay, turn_id=_plan().turn_id).plan_hash == _plan().plan_hash


def test_a_different_key_does_not_replay_and_the_confirmation_stays_consumed(pg_conn):
    _park(pg_conn)
    _consume_and_record(pg_conn, "key-1")
    assert _replay(pg_conn, "key-2") is None
    plan = _plan()
    with pytest.raises(chat_confirm.ConfirmationError) as caught:
        chat_confirm.consume_confirmation(
            pg_conn, tenant_id=TENANT, turn_id=plan.turn_id, plan_hash=plan.plan_hash,
            principal_sub=OWNER, idempotency_key="key-2")
    assert caught.value.reason == chat_confirm.REASON_CONSUMED


def test_someone_elses_key_cannot_reach_the_run(pg_conn):
    _park(pg_conn)
    _consume_and_record(pg_conn, "key-1")
    assert _replay(pg_conn, "key-1", owner="finance.approver") is None
    assert _replay(pg_conn, "key-1", plan_hash_value="sha256:other") is None


def test_no_replay_before_the_run_is_recorded(pg_conn):
    """Consumed but the run not linked yet (start in flight / failed) ⇒ no replay,
    so a retry can never be answered with a run that does not exist."""
    _park(pg_conn)
    plan = _plan()
    chat_confirm.consume_confirmation(
        pg_conn, tenant_id=TENANT, turn_id=plan.turn_id, plan_hash=plan.plan_hash,
        principal_sub=OWNER, idempotency_key="key-1")
    assert _replay(pg_conn, "key-1") is None
