"""digital-worker-factory T-6 — the ``handoff`` step (ADR-0093, Proposed).

PG-only. Proves the exit gate: bad input fails loud, a loop fails, the call is
idempotent, the target's permission is checked — plus the ``workflow_call`` compiler
and the workflow-side dispatcher (exactly-once child start).
"""
from __future__ import annotations

import asyncio
import json

import pytest

TENANT = "fptshop"
ACTOR = "sub-actor-dwf"
WORKER = "wk_dwf_ho"
TARGET_DEF = {"inputs": [{"name": "ticket", "type": "object", "required": True},
                         {"name": "note", "type": "string"},
                         {"name": "lane", "type": "enum", "values": ["a", "b"]}],
              "steps": [{"id": "s1", "type": "noop"}]}


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'',%s)", (WORKER, TENANT, ACTOR))
    return pg_store


def _wf(store, wf: str, *, status: str = "published", tenant: str = TENANT,
        definition: dict | None = None) -> str:
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                          "created_by, definition_json) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)",
                    (wf, tenant, wf, status, WORKER, ACTOR,
                     json.dumps(definition or TARGET_DEF)))
    return wf


def _run(store, wf: str, tmp_path, parent: str | None = None) -> str:
    run_id = store.create_run(workflow_id=wf, workflow_version="",
                              inputs={"chain": TENANT, "_on_behalf_of": ACTOR},
                              workspace=str(tmp_path), initiator=ACTOR)
    if parent:
        with store._conn() as conn:
            store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s",
                        (parent, run_id))
    return run_id


def _handoff(store, parent: str, target: str, inputs: dict | None = None, **kw) -> dict:
    from services.runtime.activities.handoff import start_handoff

    return start_handoff(store, {"parent_run_id": parent, "step_id": "to_next",
                                 "target_workflow": target,
                                 "inputs": {"ticket": {"key": "AMS-1"}} if inputs is None
                                 else inputs, **kw})


def _refused(fn, code: str) -> None:
    from services.runtime.triggers.targets import SpawnRefused

    with pytest.raises(SpawnRefused) as exc:
        fn()
    assert exc.value.code == code, exc.value


@pytest.mark.parametrize("inputs", [
    {"ticket": {"key": "AMS-1"}, "undeclared": 1},   # unknown key
    {"note": "x"},                                   # required missing
    {"ticket": "AMS-1"},                             # wrong type
    {"ticket": {}, "lane": "c"},                     # outside enum
])
def test_bad_input_fails_loud(store, tmp_path, inputs):
    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    _refused(lambda: _handoff(store, parent, "wf_ho_b", inputs), "HandoffInputInvalid")


def test_activity_maps_a_refusal_to_a_non_retryable_error(store, tmp_path, monkeypatch):
    from temporalio.exceptions import ApplicationError

    from services.runtime.activities import handoff
    from services.runtime import store as store_mod

    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    monkeypatch.setattr(store_mod, "Store", lambda: store)
    with pytest.raises(ApplicationError) as exc:
        asyncio.run(handoff.start_handoff_run(
            {"parent_run_id": parent, "step_id": "s", "target_workflow": "wf_ho_b",
             "inputs": {"x": 1}}))
    assert exc.value.non_retryable and exc.value.type == "HandoffInputInvalid"


def test_handing_off_to_a_workflow_already_in_the_chain_fails(store, tmp_path):
    a, b = _wf(store, "wf_ho_a"), _wf(store, "wf_ho_b")
    root = _run(store, a, tmp_path)
    _refused(lambda: _handoff(store, root, a), "HandoffLoop")           # self
    child = _run(store, b, tmp_path, parent=root)
    _refused(lambda: _handoff(store, child, a), "HandoffLoop")          # A → B → A


def _chain(store, tmp_path, n: int, prefix: str = "wf_ho_d") -> list[str]:
    """``n`` runs, each the child of the previous one, workflows ``prefix0..``."""
    runs: list[str] = []
    for i in range(n):
        runs.append(_run(store, _wf(store, f"{prefix}{i}"), tmp_path,
                         parent=runs[-1] if runs else None))
    return runs


def test_depth_is_capped_at_the_segment_constant(store, tmp_path):
    """The per-segment cap is ``handoff.MAX_DEPTH`` (3): a chain of 3 runs may hand on, 4 may not."""
    from services.runtime.activities.handoff import MAX_DEPTH

    assert MAX_DEPTH == 3
    runs = _chain(store, tmp_path, MAX_DEPTH + 1)
    _wf(store, "wf_ho_next")
    assert _handoff(store, runs[MAX_DEPTH - 1], "wf_ho_next")["run_id"]
    _refused(lambda: _handoff(store, runs[MAX_DEPTH], "wf_ho_next"), "HandoffDepthExceeded")


def _hop(store, parent_run: str, target: str, tmp_path, **kw) -> str:
    """Hand ``parent_run`` → ``target`` and return the minted child run id."""
    return _handoff(store, parent_run, target, **kw)["run_id"]


def test_reentry_is_a_continuation_boundary(store, tmp_path):
    """#2373: W1-01 → W1-02 →(allow_reentry) W1-01' → UC → W1-02' → W1-04 is one valid chain
    (5 hands). Red when reverted: without the boundary the loop check refuses W1-01' and W1-02'."""
    from services.runtime.activities.handoff import MAX_CHAIN_DEPTH

    w01, w02, uc, w04 = (_wf(store, w) for w in ("wf_ho_w01", "wf_ho_w02", "wf_ho_uc", "wf_ho_w04"))
    r = _run(store, w01, tmp_path)
    r = _hop(store, r, w02, tmp_path)
    r = _hop(store, r, w01, tmp_path, allow_reentry=True)       # boundary
    r = _hop(store, r, uc, tmp_path)
    r = _hop(store, r, w02, tmp_path)                           # W1-02 again: new segment
    r = _hop(store, r, w04, tmp_path)
    assert MAX_CHAIN_DEPTH == 6
    from services.runtime.activities.handoff import _inputs_of

    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT inputs_json FROM runs")
    stamps = [(_inputs_of(x["inputs_json"]).get("_handoff") or {}).get("reentry") for x in rows]
    assert stamps.count(True) == 1                              # only the boundary child


def test_inside_the_new_segment_loops_and_depth_still_refuse(store, tmp_path):
    w01, w02, uc = (_wf(store, w) for w in ("wf_ho_w01", "wf_ho_w02", "wf_ho_uc"))
    r = _hop(store, _run(store, w01, tmp_path), w02, tmp_path)
    cont = _hop(store, r, w01, tmp_path, allow_reentry=True)    # W1-01' roots the segment
    _refused(lambda: _handoff(store, cont, w01), "HandoffLoop")
    mid = _hop(store, cont, uc, tmp_path)                       # segment [UC, W1-01']
    _refused(lambda: _handoff(store, mid, w01), "HandoffLoop")  # UC → W1-01 again
    _refused(lambda: _handoff(store, mid, uc), "HandoffLoop")
    last = _hop(store, mid, w02, tmp_path)                      # segment of 3: last hand allowed
    assert _hop(store, last, _wf(store, "wf_ho_w04"), tmp_path)
    deep = _hop(store, last, _wf(store, "wf_ho_x"), tmp_path, item_key="x")   # but not a 4th run in the segment
    _refused(lambda: _handoff(store, deep, _wf(store, "wf_ho_y")), "HandoffDepthExceeded")


def test_a_second_boundary_in_one_chain_is_a_loop(store, tmp_path):
    w01, w02, uc = (_wf(store, w) for w in ("wf_ho_w01", "wf_ho_w02", "wf_ho_uc"))
    r = _hop(store, _run(store, w01, tmp_path), w02, tmp_path)
    cont = _hop(store, r, w01, tmp_path, allow_reentry=True)
    again = _hop(store, _hop(store, cont, uc, tmp_path), w02, tmp_path)
    _refused(lambda: _handoff(store, again, w01, allow_reentry=True), "HandoffLoop")
    _refused(lambda: _handoff(store, cont, uc, allow_reentry=True), "HandoffLoop")


def test_without_the_flag_nothing_changes(store, tmp_path):
    w01, w02 = _wf(store, "wf_ho_w01"), _wf(store, "wf_ho_w02")
    r = _hop(store, _run(store, w01, tmp_path), w02, tmp_path)
    _refused(lambda: _handoff(store, r, w01), "HandoffLoop")
    _refused(lambda: _handoff(store, r, w01, allow_reentry=False), "HandoffLoop")


def test_a_non_boolean_allow_reentry_is_refused(store, tmp_path):
    a = _wf(store, "wf_ho_a")
    root = _run(store, a, tmp_path)
    child = _run(store, _wf(store, "wf_ho_b"), tmp_path, parent=root)
    _refused(lambda: _handoff(store, child, a, allow_reentry="yes"), "HandoffInputInvalid")


def test_allow_reentry_travels_in_the_step_payload():
    """Red when reverted: ``handoff_payload`` drops the flag ⇒ the engine never sees it."""
    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.triggers.workflows import handoff_payload

    step = {"id": "s", "type": "handoff",
            "inputs": {"target_workflow": "wf_ho_a", "inputs": {}, "allow_reentry": True}}
    compiled = compile_handoff_step(step)
    assert compiled["inputs"]["allow_reentry"] is True
    assert handoff_payload(compiled, compiled["inputs"], run_id="r")["allow_reentry"] is True
    plain = {"id": "s", "type": "handoff", "inputs": {"target_workflow": "wf_ho_a"}}
    assert "allow_reentry" not in handoff_payload(plain, plain["inputs"], run_id="r")


def test_handoff_is_idempotent_per_run_step_item(store, tmp_path):
    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    first = _handoff(store, parent, "wf_ho_b")
    again = _handoff(store, parent, "wf_ho_b")
    assert again["run_id"] == first["run_id"] and not again["dispatched"]
    other = _handoff(store, parent, "wf_ho_b", item_key="AMS-2")
    assert other["run_id"] != first["run_id"]
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT run_id, parent_run_id, inputs_json FROM runs "
                                     "WHERE workflow_id='wf_ho_b'", ())
        audits = store._fetchall(conn, "SELECT 1 FROM audit_events WHERE run_id=%s "
                                       "AND event_type='run.handoff'", (parent,))
    assert len(rows) == 2 and all(r["parent_run_id"] == parent for r in rows)
    child = next(r for r in rows if r["run_id"] == first["run_id"])["inputs_json"]
    assert child["_on_behalf_of"] == ACTOR and child["chain"] == TENANT
    assert child["_handoff"]["from_workflow"] == "wf_ho_a"
    assert len(audits) == 2


def test_platform_keys_in_the_step_inputs_never_reach_the_child(store, tmp_path):
    """Senior review 2026-10-25: ``_``-prefixed keys skipped the input contract and were
    spread into the child run, which trusts ``_run_chain`` / ``_session_worker_map``."""
    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    out = _handoff(store, parent, "wf_ho_b",
                   {"ticket": {"key": "AMS-1"}, "_run_chain": "other_tenant",
                    "_session_worker_map": {"k": "wk_x"}, "_on_behalf_of": "intruder"})
    with store._conn() as conn:
        child = store._fetchone(conn, "SELECT inputs_json FROM runs WHERE run_id=%s",
                                (out["run_id"],))["inputs_json"]
    assert "_run_chain" not in child and "_session_worker_map" not in child
    assert child["_on_behalf_of"] == ACTOR and child["chain"] == TENANT


def test_target_permission_is_checked(store, tmp_path):
    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_tested", status="tested")
    _refused(lambda: _handoff(store, parent, "wf_ho_tested"), "TargetNotReady")
    _wf(store, "wf_ho_other_tenant", tenant="long_chau")
    _refused(lambda: _handoff(store, parent, "wf_ho_other_tenant"), "TargetForbidden")
    _refused(lambda: _handoff(store, parent, "wf_ho_missing"), "TargetNotFound")
    _wf(store, "wf_ho_b")
    with store._conn() as conn:  # a roster without the acting person ⇒ not assigned
        store._exec(conn, "INSERT INTO worker_members (id, worker_id, member_kind, member_ref,"
                          " role) VALUES ('wm_dwf_ho', %s, 'user', 'someone-else', 'user')",
                    (WORKER,))
    _refused(lambda: _handoff(store, parent, "wf_ho_b"), "TargetForbidden")


def test_readiness_gate_is_called_for_the_target(store, tmp_path, monkeypatch):
    from services.runtime.tools import mcp_credential_gate as gate

    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    seen: dict = {}

    def not_ready(target, **kw):
        seen.update(kw)
        raise gate.CredentialNotReady([{"message": "chưa có kết nối Jira"}])

    monkeypatch.setattr(gate, "assert_run_ready", not_ready)
    _refused(lambda: _handoff(store, parent, "wf_ho_b"), "CredentialNotReady")
    assert seen["workflow_id"] == "wf_ho_b" and seen["tenant_id"] == TENANT


def _skill_step(ops: list[dict], skill_type: str = "action") -> dict:
    return {"id": "to_next", "type": "ai_generated", "depends_on": ["read"],
            "config": {"skill_spec": {"skill_id": "sk_handoff", "skill_type": skill_type,
                                      "operations": ops}}}


def test_workflow_call_op_compiles_to_a_handoff_step():
    from services.runtime.activities.handoff_compile import (HandoffStepError,
                                                             compile_handoff_step)

    op = {"id": "h", "kind": "workflow_call",
          "params": {"target_workflow": "wf_b", "inputs": {"ticket": "${ticket}"},
                     "item_key": "${ticket.key}"}}
    step = compile_handoff_step(_skill_step([op]))
    assert step["type"] == "handoff" and step["depends_on"] == ["read"]
    assert step["inputs"] == {"target_workflow": "wf_b", "inputs": {"ticket": "${ticket}"},
                              "item_key": "${ticket.key}"}
    assert step["outputs"] == ["run_id", "target_workflow"] and "config" not in step
    with pytest.raises(HandoffStepError):  # must be the skill's only op
        compile_handoff_step(_skill_step([op, {"id": "x", "kind": "report", "params": {}}]))
    with pytest.raises(HandoffStepError):  # op owned by action, not fetch
        compile_handoff_step(_skill_step([op], skill_type="fetch"))
    with pytest.raises(HandoffStepError):
        compile_handoff_step({"id": "h", "type": "handoff", "inputs": {"inputs": {}}})
    other = {"id": "n", "type": "noop"}
    assert compile_handoff_step(other) is other


def test_library_workflow_handoff_1_1_0_carries_item_key_through_compile():
    """R-23: the shipped ``workflow_handoff@1.1.0`` library definition resolved with an
    ``item_key`` value carries it into the compiled handoff inputs; absent (optional input
    left out) compiles to ``""`` (no dedupe) \u2014 never the literal ``${item_key}`` nor an error."""
    import json as _json
    from pathlib import Path as _Path

    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.workforce_seed.skill_library import apply_params

    pack = _json.loads((_Path(__file__).resolve().parents[1]
                        / "runtime/workforce_seed/packs/library-workflow.json")
                       .read_text(encoding="utf-8"))
    spec = next(e["spec"] for e in pack["skills"]
                if e["skill_id"] == "workflow_handoff" and e["version"] == "1.1.0")
    usage = {"target_workflow": "wf_b", "handoff_inputs": {"ticket": "${ticket}"},
             "allowed_targets": ["wf_b"]}

    with_key = apply_params(spec, {**usage, "item_key": "${ticket.key}"}, "u")
    step = compile_handoff_step({"id": "h", "type": "ai_generated",
                                 "config": {"skill_spec": with_key}})
    assert step["inputs"]["item_key"] == "${ticket.key}"

    without_key = apply_params(spec, usage, "u")
    assert "item_key" not in without_key["operations"][0]["params"]  # optional, left out
    step2 = compile_handoff_step({"id": "h", "type": "ai_generated",
                                  "config": {"skill_spec": without_key}})
    assert step2["inputs"]["item_key"] == ""


def test_workflow_call_op_passes_the_skill_spec_schema():
    from services.runtime.specs.validator import validate_skill_spec

    spec = {"skill_id": "sk_handoff", "skill_type": "action", "name": "Chuyển giao",
            "inputs": [], "outputs": [{"name": "run_id", "type": "string"}],
            "operations": [{"id": "h", "kind": "workflow_call",
                            "params": {"target_workflow": "wf_b", "inputs": {}}}]}
    result = validate_skill_spec(spec)
    errors = [e for e in result.errors if "operations" in str(e.path)]
    assert errors == [], errors


def test_handoff_is_an_executable_step_type():
    from services.runtime.dsl import WorkflowStep
    from services.runtime.specs.step_vocab import EXECUTABLE_STEP_TYPES

    assert "handoff" in EXECUTABLE_STEP_TYPES
    assert WorkflowStep(id="h", type="handoff").type == "handoff"


def test_dispatcher_starts_each_child_once_and_marks_the_ledger(monkeypatch):
    from temporalio.common import WorkflowIDReusePolicy
    from temporalio.exceptions import WorkflowAlreadyStartedError
    from temporalio.workflow import ParentClosePolicy

    from services.runtime.triggers import workflows as tw

    started, marked = [], []

    async def start(name, *, args, id, task_queue, parent_close_policy, id_reuse_policy):
        assert name == "RunWorkflow" and id == args[0]
        assert parent_close_policy == ParentClosePolicy.ABANDON
        assert id_reuse_policy == WorkflowIDReusePolicy.REJECT_DUPLICATE
        if id == "run_b":
            raise WorkflowAlreadyStartedError(id, "RunWorkflow")
        started.append(args)

    async def execute(name, arg, **_kw):
        assert name == tw.MARK_ACTIVITY
        marked.extend(arg)

    monkeypatch.setattr(tw.workflow, "start_child_workflow", start)
    monkeypatch.setattr(tw.workflow, "execute_activity", execute)
    items = [{"spawn_key": "k1", "run_id": "run_a", "workflow_id": "wf", "inputs": {"x": 1}},
             {"spawn_key": "k2", "run_id": "run_b", "workflow_id": "wf", "inputs": {}}]
    out = asyncio.run(tw.dispatch_spawned(items, initiator="ticket_poll"))
    assert out == ["run_a", "run_b"] and marked == ["k1", "k2"]
    assert started == [["run_a", "wf", {"x": 1, "initiator": "ticket_poll", "run_id": "run_a"}]]


def test_handoff_step_mints_then_dispatches(monkeypatch):
    from services.runtime.triggers import workflows as tw

    calls: list = []

    async def execute(name, arg, **_kw):
        calls.append((name, arg))
        if name == tw.HANDOFF_ACTIVITY:
            return {"spawn_key": "k", "run_id": "run_c", "workflow_id": arg["target_workflow"],
                    "inputs": {}, "dispatched": False}
        return {}

    async def start(*_a, **_k):
        calls.append(("start", _k["id"]))

    monkeypatch.setattr(tw.workflow, "execute_activity", execute)
    monkeypatch.setattr(tw.workflow, "start_child_workflow", start)
    out = asyncio.run(tw.run_handoff_step(
        {"id": "to_next"}, {"target_workflow": "wf_b", "inputs": {"a": 1}, "item_key": "K"},
        run_id="run_p"))
    assert out == {"run_id": "run_c", "target_workflow": "wf_b", "handoff": True,
                   "reused": False}
    assert calls[0][1] == {"parent_run_id": "run_p", "step_id": "to_next",
                           "target_workflow": "wf_b", "inputs": {"a": 1}, "item_key": "K"}
    assert [c[0] for c in calls] == [tw.HANDOFF_ACTIVITY, "start", tw.MARK_ACTIVITY]


def test_handoff_counts_a_started_run_once(store, tmp_path):
    from services.runtime.factory_metrics import FACTORY_RUNS

    def value(outcome: str) -> float:
        return FACTORY_RUNS.labels(WORKER if outcome == "started" else "none", "wf_ho_b",
                                   "handoff", outcome)._value.get()

    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    before = value("started")
    _handoff(store, parent, "wf_ho_b")
    _handoff(store, parent, "wf_ho_b")          # idempotent replay: not a second start
    assert value("started") == before + 1


def test_the_same_item_is_not_handed_twice_from_another_parent_run(store, tmp_path):
    """#1835: the ticket poll re-spawns the intake run on every ticket update — each new
    parent run must reuse the live/succeeded hand of that item, never mint a 2nd child."""
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="AMS-7")
    again = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="AMS-7")
    assert again["run_id"] == first["run_id"]
    assert first["reused"] is False and again["reused"] is True  # #2239 R-2
    assert again["reuse_reason"] == "no_version" and again["child_status"] == "running"
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='succeeded' WHERE run_id=%s",
                    (first["run_id"],))
    done = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="AMS-7")
    assert done["run_id"] == first["run_id"]
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='failed' WHERE run_id=%s",
                    (first["run_id"],))
    retry = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="AMS-7")
    assert retry["run_id"] != first["run_id"]  # a failed hand may be made again
    other = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="AMS-8")
    assert other["run_id"] not in (first["run_id"], retry["run_id"])
    with store._conn() as conn:
        reused = store._fetchall(conn, "SELECT 1 FROM audit_events "
                                       "WHERE event_type='run.handoff.reused'", ())
    assert len(reused) == 2


def test_a_rejected_hand_is_made_again_only_when_its_inputs_change(store, tmp_path):
    """ams-w1: a hand whose run the approver REJECTED blocks only that same proposal — the
    next poll with unchanged inputs reuses it (no re-ask every scan), changed inputs mint
    a new run (a new card)."""
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b",
                     inputs={"ticket": {"key": "AMS-9"}, "note": "v1"}, item_key="AMS-9")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='succeeded', outcome='rejected' "
                          "WHERE run_id=%s", (first["run_id"],))
    same = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b",
                    inputs={"ticket": {"key": "AMS-9"}, "note": "v1"}, item_key="AMS-9")
    assert same["run_id"] == first["run_id"]
    changed = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b",
                       inputs={"ticket": {"key": "AMS-9"}, "note": "v2"}, item_key="AMS-9")
    assert changed["run_id"] != first["run_id"]
    # the new hand is live — a further poll with the new inputs reuses it
    again = _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b",
                     inputs={"ticket": {"key": "AMS-9"}, "note": "v2"}, item_key="AMS-9")
    assert again["run_id"] == changed["run_id"]


def test_opted_in_handoff_uses_derived_value_before_required_check(store, tmp_path):
    parent = _run(store, _wf(store, 'wf_ho_derive_parent'), tmp_path)
    definition = {'inputs': [
        {'name': 'issue_key', 'type': 'string', 'required': True},
        {'name': 'project_key', 'type': 'string', 'required': True,
         'x-agentos-derive': {'on_handoff': True,
                             'from_slot': {'slot': 'issue_key',
                                           'pattern': r'^(?P<value>[A-Z]+)-'}}}],
        'steps': [{'id': 's1', 'type': 'noop'}]}
    _wf(store, 'wf_ho_derive_target', definition=definition)
    out = _handoff(store, parent, 'wf_ho_derive_target', {'issue_key': 'AMS-1'})
    with store._conn() as conn:
        row = store._fetchone(conn, 'SELECT inputs_json FROM runs WHERE run_id=%s',
                             (out['run_id'],))
    assert row['inputs_json']['project_key'] == 'AMS'
    assert row['inputs_json']['_on_behalf_of'] == ACTOR



def test_a_read_outage_never_re_proposes_a_rejected_hand(store, tmp_path, monkeypatch):
    """#2167 merge review P2: rejection → read outage (retryable refusal, no new spawn) →
    recovery (the rejected run is reused). Red when reverted: the outage hand has no
    space_key, differs from the rejected inputs and mints a second card."""
    from services.runtime.intent import config, slot_derive
    from services.runtime.tools.mcp_client_hub import McpCallError

    link = 'https://wiki.example.test/x/TBhZF'
    definition = {'inputs': [
        {'name': 'access_request', 'type': 'string'},
        {'name': 'space_key', 'type': 'string', 'required': False,
         'x-agentos-derive': {
             'on_handoff': True,
             'from_url': {'hosts_config': 'wiki', 'decoder': 'confluence_tiny',
                          'path': ['/display/{value}', '/spaces/{value}/']},
             'from_tool': [{'server': 'wiki', 'tool': 'confluence_get_page',
                            'args': {'page_id': '{query.pageId}'}, 'take': '/space'}]}}],
        'steps': [{'id': 's1', 'type': 'noop'}]}
    _wf(store, 'wf_ho_read_parent')
    _wf(store, 'wf_ho_read_target', definition=definition)
    monkeypatch.setattr(config, 'derive_hosts', lambda *_: frozenset({'wiki.example.test'}))
    up = {'on': True}

    async def read(*a, **kw):
        if not up['on']:
            raise McpCallError('gateway 503', reason='http')
        return {'space': 'AIN'}
    monkeypatch.setattr(slot_derive, 'call_read_tool', read)

    def hand():
        return _handoff(store, _run(store, 'wf_ho_read_parent', tmp_path), 'wf_ho_read_target',
                        {'access_request': link}, item_key='AMS-7')

    def spawns():
        with store._conn() as conn:
            return len(store._fetchall(conn, "SELECT 1 FROM run_spawns WHERE item_key=%s",
                                       ('AMS-7',)))

    first = hand()
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='succeeded', outcome='rejected' "
                          "WHERE run_id=%s", (first['run_id'],))
    up['on'] = False
    _refused(hand, 'HandoffInputReadFailed')
    assert spawns() == 1
    up['on'] = True
    assert hand()['run_id'] == first['run_id'] and spawns() == 1

# ── #2190: the dedupe is per item VERSION (spec ams-inc-03-1-aegis R-19, TADS-67103) ─────────

T_END = "2026-11-17T03:00:00+00:00"          # the old hand's run finished (10:00 VN)
BEFORE = "2026-11-17T09:30:00.000+0700"      # Jira ``updated`` before that end
AFTER = "2026-11-17T10:36:00.000+0700"       # the requester changed the image after it


def _finish(store, run_id: str, at: str = T_END, status: str = "succeeded") -> None:
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status=%s, finished_at=%s::timestamptz "
                          "WHERE run_id=%s", (status, at, run_id))


def _audits(store, event: str) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT payload_json::text AS j FROM audit_events "
                                     "WHERE event_type=%s ORDER BY id", (event,))
    return [json.loads(r["j"]) for r in rows or []]


def _versioned(store, tmp_path, version: str | None, **kw) -> dict:
    extra = {} if version is None else {"item_version": version}
    return _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="TADS-1",
                    **extra, **kw)


def test_an_item_updated_after_its_hand_ended_is_handed_again(store, tmp_path):
    """Red without the version rule: the succeeded hand was reused forever (#1835 only)."""
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _versioned(store, tmp_path, None)     # a hand made before #2190: no version
    _finish(store, first["run_id"])
    again = _versioned(store, tmp_path, AFTER)
    assert again["run_id"] != first["run_id"]
    with store._conn() as conn:
        row = store._fetchone(conn, "SELECT item_version FROM run_spawns WHERE run_id=%s",
                              (again["run_id"],))
    assert row["item_version"] == AFTER
    started = _audits(store, "run.handoff")[-1]
    assert (started["item_version"], started["supersedes_run_id"]) == (AFTER, first["run_id"])
    # the new hand is live: a re-scan of the same version reuses it (#1835 kept)
    assert _versioned(store, tmp_path, AFTER)["run_id"] == again["run_id"]


def test_the_same_version_reuses_whatever_the_clock_says(store, tmp_path):
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _versioned(store, tmp_path, AFTER)
    _finish(store, first["run_id"])               # ended BEFORE its own version's moment
    assert _versioned(store, tmp_path, AFTER)["run_id"] == first["run_id"]
    assert _audits(store, "run.handoff.reused")[-1]["reuse_reason"] == "same_version"


def test_an_update_written_by_the_chain_itself_does_not_reopen_the_item(store, tmp_path):
    """W1-04 (a child of the use-case run) writes its comment after its parent finished; that
    comment bumps Jira ``updated``. Red when the chain is not read (parent's end only)."""
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    _wf(store, "wf_ho_c")
    first = _versioned(store, tmp_path, BEFORE)
    _finish(store, first["run_id"])                                   # use case ends 10:00 VN
    child = _run(store, "wf_ho_c", tmp_path, parent=first["run_id"])  # W1-04, still open
    assert _versioned(store, tmp_path, AFTER)["run_id"] == first["run_id"]
    assert _audits(store, "run.handoff.reused")[-1]["reuse_reason"] == "live"
    _finish(store, child, at="2026-11-17T03:40:00+00:00")             # comment at 10:40 VN
    assert _versioned(store, tmp_path, AFTER)["run_id"] == first["run_id"]   # 10:36 < 10:40
    assert _audits(store, "run.handoff.reused")[-1]["reuse_reason"] == "not_newer"
    later = _versioned(store, tmp_path, "2026-11-17T10:51:00.000+0700")      # the requester
    assert later["run_id"] != first["run_id"]


@pytest.mark.parametrize(("version", "reason"), [
    (None, "no_version"), ("", "no_version"), ("not a moment", "version_unparsed"),
    (BEFORE, "not_newer")])
def test_an_unknown_or_older_version_keeps_the_old_reuse(store, tmp_path, version, reason):
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _versioned(store, tmp_path, None)
    _finish(store, first["run_id"])
    assert _versioned(store, tmp_path, version)["run_id"] == first["run_id"]
    reused = _audits(store, "run.handoff.reused")[-1]
    assert reused["reuse_reason"] == reason
    assert reused["item_version"] == (version or "").strip()


def test_a_rejected_hand_ignores_the_version(store, tmp_path):
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _versioned(store, tmp_path, BEFORE)
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='succeeded', outcome='rejected', "
                          "finished_at=%s::timestamptz WHERE run_id=%s",
                    (T_END, first["run_id"]))
    assert _versioned(store, tmp_path, AFTER)["run_id"] == first["run_id"]
    assert _audits(store, "run.handoff.reused")[-1]["reuse_reason"] == "rejected_same_inputs"


def test_a_non_string_item_version_fails_loud(store, tmp_path):
    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    _refused(lambda: _handoff(store, parent, "wf_ho_b", item_key="K", item_version=20261117),
             "HandoffInputInvalid")


def test_the_payload_and_the_compiled_step_carry_item_version_only_when_named():
    from services.runtime.activities.handoff_compile import HandoffStepError, compile_handoff_step
    from services.runtime.triggers.workflows import handoff_payload

    step = {"id": "h", "inputs": {"target_workflow": "wf_b"}}
    base = {"target_workflow": "wf_b", "inputs": {}, "item_key": "K"}
    assert "item_version" not in handoff_payload(step, base, run_id="r")
    assert "item_version" not in handoff_payload(step, {**base, "item_version": ""}, run_id="r")
    assert handoff_payload(step, {**base, "item_version": AFTER}, run_id="r")[
        "item_version"] == AFTER
    stored = {"id": "h", "type": "handoff",
              "inputs": {"target_workflow": "wf_b", "item_key": "${ticket.key}",
                         "item_version": "${ticket.updated}"}}
    assert compile_handoff_step(stored)["inputs"]["item_version"] == "${ticket.updated}"
    assert "item_version" not in compile_handoff_step(
        {"id": "h", "type": "handoff", "inputs": {"target_workflow": "wf_b"}})["inputs"]
    with pytest.raises(HandoffStepError):
        compile_handoff_step({"id": "h", "type": "handoff",
                              "inputs": {"target_workflow": "wf_b", "item_version": 1}})


# ── #2379: the target went up a version since the run that would be reused ───────────────────
# Opt-in per step: ``rerun_on_target_upgrade`` (W1-01's use-case hand only). No flag ⇒ #2345 as ever.

RERUN = {"rerun_on_target_upgrade": True}


def _publish(store, wf: str, version: str) -> None:
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
                          "definition_json, definition_hash, changelog, published_by) "
                          "VALUES (%s,%s,%s,%s,%s::jsonb,%s,'t',%s)",
                    (f"wfv_{wf}_{version}", wf, TENANT, version, json.dumps(TARGET_DEF),
                     f"h{version}", ACTOR))


def _upgrade_setup(store, tmp_path, status="succeeded", **kw):
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    _publish(store, "wf_ho_b", "2.9.0")
    first = _versioned(store, tmp_path, BEFORE, **kw)
    if status:
        _finish(store, first["run_id"], status=status)
    return first


OLDER = "2026-11-17T09:00:00.000+0700"       # before BEFORE: reuse_reason would be ``not_newer``


@pytest.mark.parametrize(("status", "version"), [
    ("succeeded", BEFORE), ("succeeded", OLDER), ("succeeded", None),   # same_version / not_newer / no_version
    ("degraded", BEFORE), ("degraded", OLDER)])
def test_a_finished_hand_of_an_older_target_version_runs_again(store, tmp_path, status, version):
    """Red without ``handoff_version.target_upgraded``: TADS-67352 reused the 2.9.0 conclusion
    (``not_newer``) after 2.10.0 fixed it."""
    first = _upgrade_setup(store, tmp_path, status, **RERUN)
    _publish(store, "wf_ho_b", "2.10.0")            # numeric order: 2.10.0 > 2.9.0
    again = _versioned(store, tmp_path, version, **RERUN)
    assert again["run_id"] != first["run_id"] and again["reused"] is False
    assert again["reuse_reason"] == "target_upgraded"
    assert _audits(store, "run.handoff")[-1]["reuse_reason"] == "target_upgraded"
    with store._conn() as conn:
        ran = store._fetchone(conn, "SELECT workflow_version FROM runs WHERE run_id=%s",
                              (again["run_id"],))
    assert ran["workflow_version"] == "2.10.0"


@pytest.mark.parametrize("kw", [{}, {"rerun_on_target_upgrade": False}])
def test_without_the_flag_the_ticket_lock_is_unchanged(store, tmp_path, kw):
    first = _upgrade_setup(store, tmp_path)
    _publish(store, "wf_ho_b", "2.10.0")
    again = _versioned(store, tmp_path, OLDER, **kw)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "not_newer"


def test_the_same_published_version_keeps_the_ticket_lock(store, tmp_path):
    first = _upgrade_setup(store, tmp_path, **RERUN)
    for version, reason in ((BEFORE, "same_version"), (OLDER, "not_newer")):
        again = _versioned(store, tmp_path, version, **RERUN)
        assert again["run_id"] == first["run_id"] and again["reused"] is True
        assert again["reuse_reason"] == reason


def test_a_live_hand_of_an_older_target_version_is_still_reused(store, tmp_path):
    first = _upgrade_setup(store, tmp_path, status=None, **RERUN)     # still running
    _publish(store, "wf_ho_b", "2.10.0")
    again = _versioned(store, tmp_path, AFTER, **RERUN)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "live"


def test_a_finished_hand_whose_descendant_still_runs_is_not_duplicated(store, tmp_path):
    """The use case ended but its W1-02 / W1-04 child runs: ``live`` — no second chain."""
    _wf(store, "wf_ho_c")
    first = _upgrade_setup(store, tmp_path, **RERUN)
    child = _run(store, "wf_ho_c", tmp_path, parent=first["run_id"])
    _publish(store, "wf_ho_b", "2.10.0")
    for version, reason in ((BEFORE, "same_version"), (OLDER, "live"), (AFTER, "live")):
        again = _versioned(store, tmp_path, version, **RERUN)   # reused, whatever the reason
        assert again["run_id"] == first["run_id"] and again["reuse_reason"] == reason
    _finish(store, child)                            # the chain ended: now it runs again
    assert _versioned(store, tmp_path, OLDER, **RERUN)["reuse_reason"] == "target_upgraded"


@pytest.mark.parametrize("ran", ["not a version", ""])
def test_a_run_without_a_readable_version_is_reused(store, tmp_path, ran):
    first = _upgrade_setup(store, tmp_path, **RERUN)
    _publish(store, "wf_ho_b", "2.10.0")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET workflow_version=%s WHERE run_id=%s",
                    (ran, first["run_id"]))
    again = _versioned(store, tmp_path, OLDER, **RERUN)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "not_newer"


def test_a_rejected_hand_is_still_reused_on_an_upgrade(store, tmp_path):
    first = _upgrade_setup(store, tmp_path, status=None, **RERUN)
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='succeeded', outcome='rejected', "
                          "finished_at=%s::timestamptz WHERE run_id=%s", (T_END, first["run_id"]))
    _publish(store, "wf_ho_b", "2.10.0")
    again = _versioned(store, tmp_path, AFTER, **RERUN)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "rejected_same_inputs"


def test_a_newer_requester_activity_still_hands_it_again_without_an_upgrade(store, tmp_path):
    first = _upgrade_setup(store, tmp_path, **RERUN)
    again = _versioned(store, tmp_path, AFTER, **RERUN)
    assert again["run_id"] != first["run_id"] and "reuse_reason" not in again


SINGLE = {"single_card": True, "business_keys": ["ticket"], **RERUN}


def test_a_single_card_target_runs_again_only_once_its_card_is_finished(store, tmp_path):
    """A finished card has nothing open to close; a card still open (running) is never replaced."""
    first = _upgrade_setup(store, tmp_path, status=None, **SINGLE)     # card / run still open
    _publish(store, "wf_ho_b", "2.10.0")
    again = _versioned(store, tmp_path, OLDER, **SINGLE)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "single_card_running"
    _finish(store, first["run_id"])
    fresh = _versioned(store, tmp_path, OLDER, **SINGLE)
    assert fresh["run_id"] != first["run_id"] and fresh["reuse_reason"] == "target_upgraded"
    with store._conn() as conn:
        open_runs = store._fetchall(conn, "SELECT run_id FROM runs WHERE workflow_id='wf_ho_b' "
                                          "AND status='running'")
    assert [r["run_id"] for r in open_runs] == [fresh["run_id"]]


def test_a_non_boolean_rerun_flag_fails_loud(store, tmp_path):
    parent = _run(store, _wf(store, "wf_ho_a"), tmp_path)
    _wf(store, "wf_ho_b")
    _refused(lambda: _handoff(store, parent, "wf_ho_b", item_key="K",
                              rerun_on_target_upgrade="yes"), "HandoffInputInvalid")
