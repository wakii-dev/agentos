"""approvals-rejected-block-failed-runs T-2 (R-3, R-5) — the "Chạy lỗi" row of a ticket-started run.

PG-only (run via ``scripts/test-eks.sh``). The hook is the real one: ``Store.set_run_status`` →
``run_waits.after_run_finished`` → ``auto_run_failure.on_run_finished``; every run is a real row
with a ``run_spawns`` ledger entry (``origin='ticket'`` for the root, ``origin='handoff'`` for a
child), every fault a real ``tool_invocations`` row.

Red when reverted (each group on its own):
  * drop the hook from ``run_waits.after_run_finished`` → every test here fails;
  * ``on_run_finished`` ignoring ``system_faults`` → ``test_a_degraded_run_with_a_lookup_fault_*``,
    ``test_a_fault_a_person_must_fix_*``;
  * dropping the ``workflow_id`` match in ``_resolve`` →
    ``test_a_child_that_passes_does_not_close_the_row_of_another_workflow``;
  * ``TICKET_MONITOR_SOURCE`` reading ``run_steps.skill_id`` (NULL on the dev DB) →
    ``test_the_monitor_is_read_through_the_ledger_step_*``;
  * letting a failure write undo the status → ``test_a_failing_row_write_never_undoes_the_status``;
  * the ``rerun_requested`` arm of ``_resolve`` without ``tenant_id`` →
    ``test_a_pass_never_closes_a_waiting_row_of_another_tenant`` (review P3-4);
  * dropping the descendant check in ``_open`` → ``test_a_parent_failing_without_a_fault_*`` (P2-3);
  * dropping the key lock in ``_apply`` → ``test_two_runs_of_one_ticket_finishing_at_once_*`` (P2-5);
  * reading the LIVE ``definition_json`` domain again → ``test_the_domain_comes_from_the_runs_*``
    (P3-1).
"""
from __future__ import annotations

import itertools
import json
import uuid

import pytest

from services.runtime.auto_run_failure import AUTO_RUN_FAILURES, TICKET_MONITOR_SOURCE
from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

TENANT = "fptshop"
TRIGGER = "wf_arf_w1#ticket0"
KEY = "TADS-67321"
_TICK = itertools.count()


@pytest.fixture
def store(pg_store):
    """W1 (domain column set), W2 (domain only in the definition), W3."""
    with pg_store._conn() as c:
        for wf, domain, definition in (("wf_arf_w1", "ams", {}),
                                       ("wf_arf_w2", "", {"domain": "ams"}),
                                       ("wf_arf_w3", "ams", {})):
            pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status, domain, "
                              "definition_json) VALUES (%s,%s,%s,'published',%s,%s::jsonb)",
                           (wf, TENANT, wf, domain, json.dumps(definition)))
    return pg_store


def _root(store, tmp_path, *, wf="wf_arf_w1", key=KEY, version="v1") -> str:
    """The run the ticket trigger started for ``key`` (a ``run_spawns`` ticket row)."""
    return mint_spawned_run(
        store, key=spawn_key("ticket", TRIGGER, key, version), tenant_id=TENANT,
        origin="ticket", source_ref=TRIGGER, item_key=key, item_version=version,
        workflow_id=wf, inputs={"chain": TENANT}, initiator="ticket",
        workspace=str(tmp_path)).run_id


def _child(store, tmp_path, parent: str, wf="wf_arf_w2", key=KEY) -> str:
    """A run a ``handoff`` step of ``parent`` started."""
    return mint_spawned_run(
        store, key=spawn_key("handoff", parent, "to_next", key), tenant_id=TENANT,
        origin="handoff", source_ref=parent, item_key=key, item_version="", workflow_id=wf,
        inputs={"chain": TENANT}, initiator="handoff", workspace=str(tmp_path),
        parent_run_id=parent).run_id


def _manual(store, tmp_path, wf="wf_arf_w1") -> str:
    return store.create_run(workflow_id=wf, workflow_version="", inputs={"chain": TENANT},
                            workspace=str(tmp_path), initiator="sub-person")


def _fault(store, run_id, step, *, reason="schema", code=None, server="lc-rsa-order-read",
           tool="getOrderHistory", sub=None, degraded=False):
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
               "server_key, tool_name, status, error_reason, error_code, degraded, identity_sub, "
               "request_redacted, finished_at) VALUES (?,?,?,?,?,?, 'failed', ?,?,?,?,?, "
               "NOW() + make_interval(secs => ?))",
            (f"k-{uuid.uuid4().hex}", TENANT, run_id, step, server, tool, reason, code,
             degraded, sub, store._json({}), float(next(_TICK))))


def _read_ticket(store, run_id, *, key=KEY, status="succeeded", skill=None,
                 step="s01a_jira_get_issue",
                 output=None, with_step_row=True):
    """The W1-01 ticket-read step as the DB keeps it: a ledger row carrying the skill + the
    ticket key, and a ``run_steps`` row whose ``skill_id`` / ``inputs_json`` are NULL."""
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
               "server_key, tool_name, status, skill_id, request_redacted, finished_at) "
               "VALUES (?,?,?,?,'jira','jira_get_issue',?,?,?, NOW())",
            (f"k-{uuid.uuid4().hex}", TENANT, run_id, step, status,
             skill or TICKET_MONITOR_SOURCE.skill_id, store._json({"issue_key": key})))
        if with_step_row:
            store._exec(
                c, "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, status, "
                   "outputs_json) VALUES (?,?,?,'activity','succeeded',?)",
                (run_id, TENANT, step, store._json(
                    output if output is not None else {"monitor_email": "nv.monitor@frt.vn",
                                                       "monitor_name": "110803"})))


def _rows(store) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT * FROM auto_run_failures ORDER BY id")]


def _count(event: str) -> float:
    return AUTO_RUN_FAILURES.labels(event)._value.get()


def _end(store, run_id: str, status: str) -> None:
    store.set_run_status(run_id, status)


# ── a run ends on a fault → an open row ──────────────────────────────────────

def test_a_failed_run_opens_one_row_with_its_ticket_and_workflow(store, tmp_path):
    before = _count("opened")
    run = _root(store, tmp_path)
    _end(store, run, "failed")
    [row] = _rows(store)
    assert (row["tenant_id"], row["item_key"], row["source_ref"], row["status"]) == (
        TENANT, KEY, TRIGGER, "open")
    assert (row["root_run_id"], row["run_id"], row["workflow_id"], row["domain"],
            row["run_status"]) == (run, run, "wf_arf_w1", "ams", "failed")
    assert (row["summary_code"], row["summary_step"], row["summary_tool"]) == (
        "run_failed", None, None)
    assert row["faults"] == [] and row["hint_code"] is None and row["monitor_email"] is None
    assert _count("opened") == before + 1


def test_a_degraded_run_with_a_lookup_fault_opens_a_row_inc03_1(store, tmp_path):
    """TADS-67321 / ``wf_ams_inc_03_1``: ``s03a_get_order_history`` (a ``for_each`` that
    continued) answered ``reason=schema``; the real run ended ``degraded`` — and still counts."""
    run = _root(store, tmp_path, wf="wf_arf_w2")
    _fault(store, run, "s03a_get_order_history[0]", reason="schema")
    _end(store, run, "degraded")
    [row] = _rows(store)
    assert (row["status"], row["run_status"], row["domain"]) == ("open", "degraded", "ams")
    assert (row["summary_code"], row["summary_step"], row["summary_tool"]) == (
        "schema", "s03a_get_order_history", "getOrderHistory")
    assert row["hint_code"] is None
    [fault] = row["faults"]
    assert (fault["step"], fault["server"], fault["reason"], fault["kind"]) == (
        "s03a_get_order_history[0]", "lc-rsa-order-read", "schema", "system")
    assert "message" not in fault and "error" not in fault      # codes only, no upstream text


@pytest.mark.parametrize("reason,code,hint", [("auth", "pat_missing", "pat"),
                                              ("sso_relogin", None, "sso")])
def test_a_fault_a_person_must_fix_carries_the_hint(store, tmp_path, reason, code, hint):
    run = _root(store, tmp_path)
    _fault(store, run, "s04_jira_add_comment", reason=reason, code=code, server="jira",
           tool="jira_add_comment", sub="nv.monitor")
    _end(store, run, "failed")
    [row] = _rows(store)
    assert row["summary_code"] == (code or reason) and row["hint_code"] == hint
    assert (row["hint_system"], row["hint_person"]) == ("jira", "nv.monitor")


def test_a_business_fault_alone_leaves_a_plain_failed_row_without_hint(store, tmp_path):
    run = _root(store, tmp_path)
    _fault(store, run, "s02", reason="http", code="not_found")
    _end(store, run, "failed")
    [row] = _rows(store)
    assert (row["summary_code"], row["faults"], row["hint_code"]) == ("run_failed", [], None)


@pytest.mark.parametrize("status", ["succeeded", "cancelled", "degraded"])
def test_a_run_without_a_fault_that_did_not_fail_opens_nothing(store, tmp_path, status):
    _end(store, _root(store, tmp_path), status)
    assert _rows(store) == []


def test_a_run_no_ticket_started_opens_nothing(store, tmp_path):
    run = _manual(store, tmp_path)
    _fault(store, run, "s03a", reason="schema")
    _end(store, run, "failed")
    assert _rows(store) == []


def test_a_child_run_of_the_chain_opens_a_row_for_the_root_ticket(store, tmp_path):
    root = _root(store, tmp_path)
    _end(store, root, "succeeded")                       # W1 handed on and ended: nothing to show
    assert _rows(store) == []
    child = _child(store, tmp_path, root)                # W2: the definition holds the domain
    _fault(store, child, "s03a_get_order_history[0]", reason="schema")
    _end(store, child, "failed")
    [row] = _rows(store)
    assert (row["root_run_id"], row["run_id"], row["workflow_id"], row["domain"]) == (
        root, child, "wf_arf_w2", "ams")
    assert (row["item_key"], row["source_ref"]) == (KEY, TRIGGER)


# ── R-5: supersede, resolve ──────────────────────────────────────────────────

def test_a_second_failure_supersedes_the_first_and_a_pass_resolves_the_open_one(store, tmp_path):
    first = _root(store, tmp_path, version="v1")
    _end(store, first, "failed")
    second = _root(store, tmp_path, version="v2")        # the ticket changed: auto ran again
    _end(store, second, "failed")
    rows = _rows(store)
    assert [(r["run_id"], r["status"]) for r in rows] == [(first, "superseded"),
                                                          (second, "open")]
    assert rows[0]["closed_at"] is not None and rows[0]["close_note"] == "Lượt sau lỗi nữa"
    before = _count("resolved_rerun")
    third = _root(store, tmp_path, version="v3")
    _end(store, third, "succeeded")
    rows = _rows(store)
    assert [r["status"] for r in rows] == ["superseded", "resolved_rerun"]
    assert rows[1]["close_note"] == "Chạy lại thành công" and rows[1]["closed_at"] is not None
    assert _count("resolved_rerun") == before + 1


def test_a_run_that_passes_with_a_system_fault_does_not_resolve(store, tmp_path):
    _end(store, _root(store, tmp_path, version="v1"), "failed")
    run = _root(store, tmp_path, version="v2")
    _fault(store, run, "s03a[0]", reason="timeout")
    _end(store, run, "succeeded")                        # a fault in the ledger: not a pass
    assert [r["status"] for r in _rows(store)] == ["superseded", "open"]


def test_a_child_that_passes_does_not_close_the_row_of_another_workflow(store, tmp_path):
    root = _root(store, tmp_path)
    _end(store, root, "failed")
    child = _child(store, tmp_path, root, wf="wf_arf_w3")
    _end(store, child, "succeeded")
    assert [(r["workflow_id"], r["status"]) for r in _rows(store)] == [("wf_arf_w1", "open")]


def _await_rerun(store, rerun_run_id: str) -> None:
    """What T-4's "Chạy lại" leaves: the row hidden, pointing at the run it started."""
    with store._conn() as c:
        store._exec(c, "UPDATE auto_run_failures SET status = 'rerun_requested', "
                       "rerun_run_id = %s, closed_by = %s, closed_at = %s WHERE status = 'open'",
                    (rerun_run_id, "operator", store._now()))


def test_a_rerun_that_passes_resolves_its_waiting_row(store, tmp_path):
    _end(store, _root(store, tmp_path, version="v1"), "failed")
    rerun = _root(store, tmp_path, version="rerun-1")
    _await_rerun(store, rerun)
    _end(store, rerun, "succeeded")
    [row] = _rows(store)
    assert (row["status"], row["close_note"]) == ("resolved_rerun", "Chạy lại thành công")


def test_a_rerun_that_fails_opens_a_new_row_and_supersedes_the_waiting_row(store, tmp_path):
    original = _root(store, tmp_path, version="v1")
    _end(store, original, "failed")
    rerun = _root(store, tmp_path, version="rerun-1")
    _await_rerun(store, rerun)
    _end(store, rerun, "failed")
    closed, opened = _rows(store)
    assert (closed["run_id"], closed["status"], closed["close_note"], closed["closed_by"]) == (
        original, "superseded", "Chạy lại vẫn chưa qua", "operator")
    assert (opened["run_id"], opened["status"], opened["rerun_of_id"], opened["rerun_count"]) == (
        rerun, "open", closed["id"], 1)


def test_a_pass_never_closes_a_waiting_row_of_another_tenant(store, tmp_path):
    """Review P3-4: the ``rerun_requested`` arm of ``_resolve`` is tenant-bound too."""
    _end(store, _root(store, tmp_path, version="v1"), "failed")
    rerun = _root(store, tmp_path, version="rerun-1")
    _await_rerun(store, rerun)
    with store._conn() as c:
        store._exec(c, "UPDATE auto_run_failures SET tenant_id = 'long_chau'")
    _end(store, rerun, "succeeded")
    assert [r["status"] for r in _rows(store)] == ["rerun_requested"]


def test_a_parent_failing_without_a_fault_keeps_the_childs_precise_row(store, tmp_path):
    """Review P2-3: W2 (handed on by W1) failed at ``s03a`` with ``schema``; W1 then ends
    ``failed`` only because its child did. The open row keeps naming the step / tool."""
    root = _root(store, tmp_path)
    child = _child(store, tmp_path, root)
    _fault(store, child, "s03a_get_order_history[0]", reason="schema")
    _end(store, child, "failed")
    before = _count("superseded")
    _end(store, root, "failed")
    [row] = _rows(store)
    assert (row["status"], row["run_id"], row["summary_code"], row["summary_step"]) == (
        "open", child, "schema", "s03a_get_order_history")
    assert _count("superseded") == before


def test_a_parent_with_a_fault_of_its_own_still_supersedes_the_childs_row(store, tmp_path):
    root = _root(store, tmp_path)
    child = _child(store, tmp_path, root)
    _end(store, child, "failed")
    _fault(store, root, "s05_jira_add_comment", reason="timeout", server="jira",
           tool="jira_add_comment")
    _end(store, root, "failed")
    assert [(r["run_id"], r["status"], r["summary_code"]) for r in _rows(store)] == [
        (child, "superseded", "run_failed"), (root, "open", "timeout")]


def test_two_runs_of_one_ticket_finishing_at_once_both_land(store, tmp_path):
    """Review P2-5: run A's row is written but not committed when run B of the same ticket
    finishes. B waits for the key, then supersedes A's row — it never hits the one-open-row
    index and loses its row."""
    import threading

    from services.runtime import auto_run_failure as arf

    first = _root(store, tmp_path, version="v1")
    second = _root(store, tmp_path, version="v2")
    errors = _count("error")
    done = threading.Event()

    def finish_second() -> None:
        arf.on_run_finished(store, second, "failed")
        done.set()

    worker = threading.Thread(target=finish_second)
    with store._conn() as conn:
        assert arf._apply(store, conn, first, "failed") == ["opened"]
        worker.start()
        assert not done.wait(1.0), "the second finish must wait for the first's transaction"
    worker.join(30)
    assert done.is_set()
    assert [(r["run_id"], r["status"]) for r in _rows(store)] == [
        (first, "superseded"), (second, "open")]
    assert _count("error") == errors


def test_the_domain_comes_from_the_runs_pinned_definition(store, tmp_path, monkeypatch):
    """Review P3-1: W2 has no domain column; the live definition now says ``finance`` but the
    run executes a pinned version that says ``AMS`` — the row is scoped like its approvals."""
    from services.runtime.workflow_versions import runtime_load

    real = runtime_load.definition_for_activity
    asked: list[tuple] = []

    def pinned(st, workflow_id, *, run_id=None):
        if workflow_id != "wf_arf_w2":
            return real(st, workflow_id, run_id=run_id)
        asked.append((workflow_id, run_id))
        return {"domain": " AMS "}, "pinned"

    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET definition_json = %s::jsonb WHERE id = 'wf_arf_w2'",
                    (json.dumps({"domain": "finance"}),))
    monkeypatch.setattr(runtime_load, "definition_for_activity", pinned)
    run = _root(store, tmp_path, wf="wf_arf_w2")
    _end(store, run, "failed")
    [row] = _rows(store)
    assert row["domain"] == "ams" and ("wf_arf_w2", run) in asked


def test_an_unreadable_definition_leaves_the_domain_unknown_not_the_row_lost(store, tmp_path,
                                                                            monkeypatch):
    from services.runtime.workflow_versions import runtime_load

    real = runtime_load.definition_for_activity

    def boom(st, workflow_id, *, run_id=None):
        if workflow_id != "wf_arf_w2":
            return real(st, workflow_id, run_id=run_id)
        raise RuntimeError("definition gone")

    monkeypatch.setattr(runtime_load, "definition_for_activity", boom)
    run = _root(store, tmp_path, wf="wf_arf_w2")
    _end(store, run, "failed")
    [row] = _rows(store)
    assert (row["status"], row["domain"]) == ("open", "")


# ── D-4: the Monitor of the ticket, from the run that read it ────────────────

def test_the_monitor_is_read_through_the_ledger_step_not_run_steps_skill(store, tmp_path):
    run = _root(store, tmp_path)
    _read_ticket(store, run)
    _end(store, run, "failed")
    [row] = _rows(store)
    assert (row["monitor_email"], row["monitor_name"]) == ("nv.monitor@frt.vn", "110803")


def test_the_monitor_is_taken_from_the_root_run_even_when_a_child_failed(store, tmp_path):
    root = _root(store, tmp_path)
    _read_ticket(store, root)
    child = _child(store, tmp_path, root)
    _end(store, child, "failed")
    assert [r["monitor_email"] for r in _rows(store)] == ["nv.monitor@frt.vn"]


_NO_MONITOR = {"monitor_email": "", "monitor_name": ""}      # the ticket as it was just created


def test_a_monitor_attached_after_the_root_read_is_taken_from_the_later_run(store, tmp_path):
    """GitLab #2682: W1-01 read the new ticket before W1-02 attached the Monitor; the child run
    read it again with the Monitor and failed — the row carries the Monitor, not NULL."""
    root = _root(store, tmp_path)
    _read_ticket(store, root, output=_NO_MONITOR)
    child = _child(store, tmp_path, root)
    _read_ticket(store, child, output={"monitor_email": "late.monitor@frt.vn",
                                       "monitor_name": "220901"})
    _fault(store, child, "s03a_get_order_history[0]", reason="schema")
    _end(store, child, "failed")
    [row] = _rows(store)
    assert (row["run_id"], row["monitor_email"], row["monitor_name"]) == (
        child, "late.monitor@frt.vn", "220901")


def test_the_failed_runs_own_read_wins_over_an_older_one_of_the_root(store, tmp_path):
    root = _root(store, tmp_path)
    _read_ticket(store, root)                                # nv.monitor@frt.vn, older
    child = _child(store, tmp_path, root)
    _read_ticket(store, child, output={"monitor_email": "new.monitor@frt.vn"})
    _end(store, child, "failed")
    assert [r["monitor_email"] for r in _rows(store)] == ["new.monitor@frt.vn"]


def test_a_newest_read_without_a_monitor_falls_back_to_the_one_before(store, tmp_path):
    run = _root(store, tmp_path)
    _read_ticket(store, run, step="s01a_jira_get_issue")     # has the Monitor
    _read_ticket(store, run, step="s01b_jira_get_issue", output=_NO_MONITOR)    # newer, blank
    _end(store, run, "failed")
    [row] = _rows(store)
    assert (row["monitor_email"], row["monitor_name"]) == ("nv.monitor@frt.vn", "110803")


def test_the_activity_result_shape_with_a_nested_output_is_read_too(store, tmp_path):
    run = _root(store, tmp_path)
    _read_ticket(store, run, output={"ok": True, "output": {"monitor_email": " a@frt.vn ",
                                                             "monitor_name": "1"}})
    _end(store, run, "failed")
    assert [(r["monitor_email"], r["monitor_name"]) for r in _rows(store)] == [("a@frt.vn", "1")]


@pytest.mark.parametrize("kw", [
    {"status": "failed", "with_step_row": False},       # the ticket read itself failed
    {"key": "TADS-1"},                                  # the read was for another ticket
    {"skill": "mcp_other_skill"},                       # another skill
    {"with_step_row": False},                           # no step record
    {"output": {"monitor_email": "  ", "monitor_name": ""}},   # blank
    {"output": {"monitor_name": "110803"}},             # no email
])
def test_no_readable_monitor_leaves_null_never_a_guess(store, tmp_path, kw):
    run = _root(store, tmp_path)
    _read_ticket(store, run, **kw)
    _end(store, run, "failed")
    [row] = _rows(store)
    assert row["monitor_email"] is None
    assert row["status"] == "open"


# ── R-7 ──────────────────────────────────────────────────────────────────────

def test_a_failing_row_write_never_undoes_the_status(store, tmp_path, monkeypatch):
    from services.runtime import auto_run_failure as arf

    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(arf, "_open", boom)
    before = _count("error")
    run = _root(store, tmp_path)
    _end(store, run, "failed")
    assert store.get_run(run)["status"] == "failed"
    assert _rows(store) == [] and _count("error") == before + 1


def test_a_store_without_the_tables_never_breaks_the_status_write(tmp_path):
    from services.runtime.run_waits import after_run_finished

    after_run_finished(object(), "run_x", "failed", [])        # no ``_conn``: logged, not raised


def test_the_event_label_set_is_closed():
    from services.runtime.auto_run_failure import count

    with pytest.raises(ValueError):
        count("made_up")
