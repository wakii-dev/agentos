"""approvals-rejected-block-failed-runs T-1 — a rejected approval stops the ticket re-scan.

PG-only (run via ``scripts/test-eks.sh``). The MCP call of the poll is replaced by the same
output the jira mock returns (as in ``test_dwf_trigger_ticket_poll``); what is proven is the
feature's own contract: R-1 (block per tenant + ticket, any trigger, any chain depth), the
"does not block" cases, R-2 (release only opens the block), R-7 (a failing block never undoes
the decision; an unreadable block table fails the poll, it never reads as "not blocked").

Red when reverted (each gate on its own):
  * drop ``block_on_rejection`` from ``Store._apply_decision`` → every ``blocked`` test fails;
  * drop ``blocked_keys`` from ``ticket_poll.poll_once`` → ``test_poll_of_another_trigger_*``,
    ``test_release_*`` fail;
  * make ``ticket_root`` stop at the first run → ``test_rejection_deep_in_a_handoff_chain_*`` fails;
  * wrap ``blocked_keys`` in a try/except → ``test_an_unreadable_block_table_fails_the_poll`` fails;
  * drop the SAVEPOINT / the broad catch in ``block_on_rejection`` →
    ``test_a_failing_block_write_never_undoes_the_decision`` fails;
  * count / audit the block inside the decision's transaction again (review P2-6) →
    ``test_a_decision_that_rolls_back_counts_and_audits_nothing`` fails.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.factory_metrics import (FACTORY_RUNS, TICKET_SCAN_BLOCKS, run_labels)
from services.tests.test_dwf_trigger_ticket_poll import (  # noqa: F401 - fixture reuse
    BATCH, OWNER, TENANT, TRIGGER, WF, WORKER, _fake_search, _issue, _mark, _poll, _register,
    _runs, _seed, store)

WF2 = "wf_dwf_tp_target_b"
V1 = {"issues": [_issue("AMS-101", "2026-10-24T09:00:00.000+0700")], "total": 1}
V2 = {"issues": [_issue("AMS-101", "2026-10-24T10:00:00.000+0700")], "total": 1}


def _start(store, monkeypatch, tmp_path, output=V1) -> tuple[str, str]:
    """Arm trigger 1, let the poll mint (and dispatch) the ticket's run → (trigger key, run id)."""
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [output])
    batch = _poll(store, key, tmp_path)
    _mark(store, batch)
    return key, batch["items"][0]["run_id"]


def _reject(store, run_id: str, *, step: str = "approve", by: str = "u1",
            comment: str = "no") -> str:
    appr = store.create_approval(run_id, step, "ams.approver", {})
    store.decide_approval(appr, "rejected", decided_by=by, comment=comment)
    return appr


def _handoff_child(store, parent: str, step: str, tmp_path) -> str:
    """A run a ``handoff`` step minted for the same ticket (``origin='handoff'``, parent set)."""
    from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

    return mint_spawned_run(
        store, key=spawn_key("handoff", parent, step, "AMS-101"), tenant_id=TENANT,
        origin="handoff", source_ref=step, item_key="AMS-101", item_version="",
        workflow_id=WF, inputs={"chain": TENANT}, initiator="handoff",
        workspace=str(tmp_path), parent_run_id=parent).run_id


def _blocks(store) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT * FROM ticket_scan_blocks ORDER BY id")]


def _audits(store, event_type: str) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT run_id, actor, tenant_id, payload_json FROM audit_events "
               "WHERE event_type = %s ORDER BY id", (event_type,))]


def _runs_of(store, wf: str) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT run_id, inputs_json FROM runs WHERE workflow_id = %s "
               "ORDER BY started_at", (wf,))]


def _skipped(wf: str) -> float:
    return FACTORY_RUNS.labels(*run_labels(worker=WORKER, workflow=wf, trigger="ticket",
                                           outcome="skipped_rejected"))._value.get()


def _event(event: str) -> float:
    return TICKET_SCAN_BLOCKS.labels(event)._value.get()


# ── R-1: a rejection blocks the ticket ──────────────────────────────────────

def test_rejection_in_the_ticket_run_blocks_the_ticket(store, monkeypatch, tmp_path):
    key, run_id = _start(store, monkeypatch, tmp_path)
    before = _event("blocked")
    appr = _reject(store, run_id)
    [block] = _blocks(store)
    assert (block["tenant_id"], block["item_key"], block["source_ref"], block["status"]) == (
        TENANT, "AMS-101", key, "active")
    assert (block["approval_id"], block["run_id"], block["root_run_id"]) == (appr, run_id, run_id)
    assert (block["decided_by"], block["reason"]) == ("u1", "no")
    assert store.get_approval(appr)["status"] == "rejected"  # the decision itself stands
    assert _event("blocked") == before + 1


def test_rejection_deep_in_a_handoff_chain_blocks_the_root_ticket(store, monkeypatch, tmp_path):
    """W1 → child → grandchild: the grandchild's card is rejected; the ticket of the ROOT run
    (the one the trigger started) is the one blocked."""
    key, root = _start(store, monkeypatch, tmp_path)
    child = _handoff_child(store, root, "hand_a", tmp_path)
    grandchild = _handoff_child(store, child, "hand_b", tmp_path)
    appr = _reject(store, grandchild)
    [block] = _blocks(store)
    assert (block["item_key"], block["source_ref"], block["approval_id"]) == ("AMS-101", key, appr)
    assert (block["run_id"], block["root_run_id"]) == (grandchild, root)


def test_poll_of_another_trigger_skips_the_blocked_ticket_only(store, monkeypatch, tmp_path):
    """The block is per (tenant, ticket), not per trigger: a SECOND trigger of the tenant that
    reads the same ticket mints nothing for it, still mints the ticket next to it."""
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [BATCH])
    first = _poll(store, key, tmp_path)
    _mark(store, first)
    run_101 = next(i["run_id"] for i in first["items"] if i["inputs"]["ticket"]["key"] == "AMS-101")
    _reject(store, run_101)

    from services.runtime.triggers.ticket_poll import register_ticket_trigger

    _seed(store, wf=WF2)
    key2 = register_ticket_trigger(store, workflow_id=WF2, trigger=TRIGGER)["trigger_key"]
    before = _skipped(WF2)
    out = _poll(store, key2, tmp_path)

    assert [i["inputs"]["ticket"]["key"] for i in out["items"]] == ["AMS-102"]
    assert [r["inputs_json"]["ticket"]["key"] for r in _runs_of(store, WF2)] == ["AMS-102"]
    assert _skipped(WF2) == before + 1
    assert _audits(store, "trigger.ticket.polled")[-1]["payload_json"]["skipped_rejected"] == [
        "AMS-101"]
    assert out["watermark"] == "2026-10-24T09:05:00.000+0700"  # the blocked ticket does not hold it


def test_a_block_is_scoped_to_its_tenant(store, monkeypatch, tmp_path):
    from services.runtime.triggers.ticket_scan_block import blocked_keys

    _, run_id = _start(store, monkeypatch, tmp_path)
    _reject(store, run_id)
    assert blocked_keys(store, TENANT, ["AMS-101", "AMS-102"]) == {"AMS-101"}
    assert blocked_keys(store, "long_chau", ["AMS-101"]) == set()
    assert blocked_keys(store, TENANT, []) == set()


def test_a_second_rejection_of_the_same_ticket_adds_no_row(store, monkeypatch, tmp_path):
    _, run_id = _start(store, monkeypatch, tmp_path)
    first = _reject(store, run_id, step="a", by="u1")
    kept_before = _event("kept")
    _reject(store, run_id, step="b", by="u2", comment="again")
    [block] = _blocks(store)
    assert block["approval_id"] == first and block["decided_by"] == "u1"
    assert _event("kept") == kept_before + 1
    [audit] = _audits(store, "trigger.ticket.block_kept")
    assert audit["actor"] == "u2" and audit["payload_json"]["item_key"] == "AMS-101"


# ── what does NOT block ─────────────────────────────────────────────────────

def test_a_cancelled_approval_does_not_block(store, monkeypatch, tmp_path):
    """Its run ended before anyone decided (R-1b): ``cancelled`` is not a person's "no"."""
    _, run_id = _start(store, monkeypatch, tmp_path)
    appr = store.create_approval(run_id, "approve", "ams.approver", {})
    store.set_run_status(run_id, "cancelled")
    assert store.get_approval(appr)["status"] == "cancelled"
    store.decide_approval(appr, "rejected", decided_by="u1")  # a late decision is a no-op
    assert _blocks(store) == []


def test_an_approval_does_not_block(store, monkeypatch, tmp_path):
    _, run_id = _start(store, monkeypatch, tmp_path)
    appr = store.create_approval(run_id, "approve", "ams.approver", {})
    store.decide_approval(appr, "approved", decided_by="u1")
    assert _blocks(store) == []


def test_a_run_no_ticket_started_blocks_nothing(store, tmp_path):
    """R-1e: a run started by a person (no ``run_spawns`` ticket row at the root)."""
    _seed(store)
    run_id = store.create_run(WF, "1", {"chain": TENANT}, workspace=str(tmp_path),
                              initiator="finance.lead")
    before = _event("blocked")
    _reject(store, run_id)
    assert _blocks(store) == [] and _event("blocked") == before


# ── R-2: release only opens the block ───────────────────────────────────────

def test_release_reopens_the_ticket_and_a_new_rejection_blocks_again(store, monkeypatch, tmp_path):
    from services.runtime.triggers.ticket_scan_block import blocked_keys, release

    key, run1 = _start(store, monkeypatch, tmp_path, V1)
    _reject(store, run1)
    store.set_run_status(run1, "failed")  # the run is over, so its version no longer holds V2
    _fake_search(monkeypatch, [V2])
    held = _poll(store, key, tmp_path)
    assert held["items"] == [] and len(_runs(store)) == 1  # blocked: nothing minted

    done = release(store, tenant_id=TENANT, item_key="AMS-101", released_by="lead",
                   note="đã sửa ticket")
    assert done.changed and done.row["status"] == "released"
    assert (done.row["released_by"], done.row["release_note"]) == ("lead", "đã sửa ticket")
    assert done.row["released_at"] is not None
    assert len(_runs(store)) == 1, "release only opens the block — it starts no run (OQ-5)"
    again = release(store, tenant_id=TENANT, item_key="AMS-101", released_by="other")
    assert not again.changed and again.row["released_by"] == "lead"
    assert len(_audits(store, "trigger.ticket.unblocked")) == 1
    assert blocked_keys(store, TENANT, ["AMS-101"]) == set()

    out = _poll(store, key, tmp_path)  # the ticket updated after the release
    assert len(out["items"]) == 1 and len(_runs(store)) == 2
    _reject(store, out["items"][0]["run_id"])
    assert [b["status"] for b in _blocks(store)] == ["released", "active"]


def test_release_of_a_ticket_that_was_never_blocked(store):
    from services.runtime.triggers.ticket_scan_block import release

    result = release(store, tenant_id=TENANT, item_key="AMS-404", released_by="lead")
    assert result.changed is False and result.row is None


# ── R-7: fail loud / never undo the decision ────────────────────────────────

def _db_error(st, conn, run_id):  # a real SQL failure: aborts the transaction state
    st._exec(conn, "SELECT 1 FROM table_that_does_not_exist")


def _plain_error(st, conn, run_id):
    raise RuntimeError("lineage broke")


@pytest.mark.parametrize("broken", [_db_error, _plain_error])
def test_a_failing_block_write_never_undoes_the_decision(store, monkeypatch, tmp_path, broken):
    from services.runtime.triggers import ticket_scan_block

    _, run_id = _start(store, monkeypatch, tmp_path)
    monkeypatch.setattr(ticket_scan_block, "ticket_root", broken)
    before = _event("error")
    appr = _reject(store, run_id)  # must not raise
    row = store.get_approval(appr)
    assert row["status"] == "rejected" and row["decided_by"] == "u1"
    assert _blocks(store) == []
    assert _event("error") == before + 1


@pytest.mark.parametrize("already_blocked", [False, True])
def test_a_decision_that_rolls_back_counts_and_audits_nothing(store, monkeypatch, tmp_path,
                                                              already_blocked):
    """Review P2-6: the block's metric and the ``kept`` audit leave only AFTER the decision's
    transaction committed. A decision that fails after the block was written (here: the final
    read of the row) rolls everything back — nothing counted, nothing audited."""
    _, run_id = _start(store, monkeypatch, tmp_path)
    if already_blocked:
        _reject(store, run_id, step="a")           # the next rejection would be "kept"
    event = "kept" if already_blocked else "blocked"
    before, blocks = _event(event), _blocks(store)
    appr = store.create_approval(run_id, "b", "ams.approver", {})
    real = store._fetchone

    def boom(conn, sql, params=()):
        if sql == "SELECT * FROM approvals WHERE approval_id=%s":
            raise RuntimeError("the decision never commits")
        return real(conn, sql, params)

    monkeypatch.setattr(store, "_fetchone", boom)
    with pytest.raises(RuntimeError):
        store.decide_approval(appr, "rejected", decided_by="u2")
    monkeypatch.setattr(store, "_fetchone", real)
    assert store.get_approval(appr)["status"] == "pending"     # rolled back
    assert _blocks(store) == blocks
    assert _event(event) == before
    assert _audits(store, "trigger.ticket.block_kept") == []


def test_an_unreadable_block_table_fails_the_poll(store, monkeypatch, tmp_path):
    """Never "not blocked" on a read error: the poll raises (its activity retries), mints
    nothing, and does not move the watermark."""
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [V1])
    real = store._fetchall

    def boom(conn, sql, params=()):
        if "ticket_scan_blocks" in sql:
            raise psycopg.OperationalError("block table unreadable")
        return real(conn, sql, params)

    monkeypatch.setattr(store, "_fetchall", boom)
    with pytest.raises(psycopg.OperationalError):
        _poll(store, key, tmp_path)
    monkeypatch.undo()
    assert _runs(store) == []
    with store._conn() as c:
        assert store._fetchone(c, "SELECT watermark FROM trigger_cursor WHERE trigger_key=%s",
                               (key,))["watermark"] is None


# ── lineage ─────────────────────────────────────────────────────────────────

def test_ticket_root_walks_up_and_gives_none_for_a_chain_without_a_ticket(store, monkeypatch,
                                                                          tmp_path):
    from services.runtime.run_lineage import ticket_root

    key, root = _start(store, monkeypatch, tmp_path)
    child = _handoff_child(store, root, "hand_a", tmp_path)
    manual = store.create_run(WF, "1", {"chain": TENANT}, workspace=str(tmp_path), initiator="x")
    with store._conn() as c:
        found = ticket_root(store, c, child)
        assert (found.tenant_id, found.item_key, found.source_ref, found.root_run_id) == (
            TENANT, "AMS-101", key, root)
        assert ticket_root(store, c, root).root_run_id == root
        assert ticket_root(store, c, manual) is None
        assert ticket_root(store, c, "run_does_not_exist") is None
        assert ticket_root(store, c, None) is None


def test_ticket_root_survives_a_cycle_in_parent_run_id(store, tmp_path):
    from services.runtime.run_lineage import ticket_root

    _seed(store)
    a = store.create_run(WF, "1", {"chain": TENANT}, workspace=str(tmp_path), initiator="x")
    b = store.create_run(WF, "1", {"chain": TENANT}, workspace=str(tmp_path), initiator="x")
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET parent_run_id = %s WHERE run_id = %s", (b, a))
        store._exec(c, "UPDATE runs SET parent_run_id = %s WHERE run_id = %s", (a, b))
        assert ticket_root(store, c, a) is None  # terminates


def test_the_spawn_origin_the_lineage_looks_for_is_the_one_the_poll_writes():
    from services.runtime.run_lineage import TICKET_ORIGIN
    from services.runtime.triggers.ticket_poll import ORIGIN

    assert TICKET_ORIGIN == ORIGIN


# ── schema ──────────────────────────────────────────────────────────────────

def test_migration_twice_and_its_shape(store):
    from services.runtime.migrations import _status_vocab as vocab
    from services.runtime.migrations import approvals_ticket_guard as migration

    with store._conn() as c:
        migration.apply_postgres(c)
        migration.apply_postgres(c)  # idempotent: a second pass is a no-op
        cols = {r["column_name"]: dict(r) for r in store._fetchall(
            c, "SELECT column_name, is_nullable, column_default FROM information_schema.columns "
               "WHERE table_name = 'tool_invocations' AND column_name IN ('error_code', "
               "'degraded')")}
        rls = {r["relname"]: r["relrowsecurity"] for r in store._fetchall(
            c, "SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(%s)",
            (["ticket_scan_blocks", "auto_run_failures"],))}
        checks = {r["conname"]: r["def"] for r in store._fetchall(
            c, "SELECT conname, pg_get_constraintdef(oid) AS def FROM pg_constraint "
               "WHERE contype = 'c' AND conrelid::regclass::text = ANY(%s)",
            (["ticket_scan_blocks", "auto_run_failures"],))}
    assert set(cols) == {"error_code", "degraded"}
    assert cols["degraded"]["is_nullable"] == "NO" and "false" in cols["degraded"]["column_default"]
    assert cols["error_code"]["is_nullable"] == "YES"
    assert rls == {"ticket_scan_blocks": True, "auto_run_failures": True}
    for table, column in (("ticket_scan_blocks", "status"), ("auto_run_failures", "status"),
                          ("auto_run_failures", "hint_code")):
        definition = checks[vocab.constraint_name(table, column)]
        assert all(f"'{v}'" in definition for v in vocab.values(table, column))


def test_one_active_block_and_one_open_failure_per_key_is_a_database_guarantee(
        store, monkeypatch, tmp_path):
    _, run_id = _start(store, monkeypatch, tmp_path)
    appr = _reject(store, run_id)
    insert_block = ("INSERT INTO ticket_scan_blocks (tenant_id, item_key, source_ref, "
                    "approval_id, status) VALUES (%s,'AMS-101','s',%s,%s)")
    with pytest.raises(psycopg.errors.UniqueViolation):
        with store._conn() as c:
            store._exec(c, insert_block, (TENANT, appr, "active"))
    with store._conn() as c:  # history rows are not limited
        store._exec(c, insert_block, (TENANT, appr, "released"))

    insert_failure = ("INSERT INTO auto_run_failures (tenant_id, item_key, source_ref, run_id, "
                      "workflow_id, run_status, summary_code, status) "
                      "VALUES (%s,'AMS-101','s',%s,%s,'failed','run_failed',%s)")
    with store._conn() as c:
        store._exec(c, insert_failure, (TENANT, run_id, WF, "open"))
        store._exec(c, insert_failure, (TENANT, run_id, WF, "superseded"))
    with pytest.raises(psycopg.errors.UniqueViolation):
        with store._conn() as c:
            store._exec(c, insert_failure, (TENANT, run_id, WF, "open"))
