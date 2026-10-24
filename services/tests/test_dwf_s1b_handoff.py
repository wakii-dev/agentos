"""digital-worker-factory S1b — dynamic handoff target behind an allowlist (OQ-S1a-1).

The W1 "chuyển sang workflow use case tương ứng" step hands each ticket to the workflow
a previous step chose. Generic rule (``activities/handoff_compile`` + ``handoff``):
``target_workflow`` may be ONE ``${<step>.<field>}`` binding resolved at run time, only
with an explicit ``allowed_targets`` (the worker's own workflows); a resolved value
outside the list is refused (``HandoffTargetNotAllowed``), a binding without a list is
refused at compile, bind, lint and run. Loop / depth rules are unchanged. PG-only.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from services.runtime.activities.handoff_compile import (HandoffStepError,
                                                         compile_handoff_step)

ROOT = Path(__file__).resolve().parents[2]
TENANT = "fptshop"
ACTOR = "sub-actor-s1b"
WORKER = "wk_s1b_ho"
DEF = {"inputs": [{"name": "ticket", "type": "object", "required": True}],
       "steps": [{"id": "s1", "type": "noop"}]}
DYN = "${s06_detect.target_workflow}"


def _skill(params: dict) -> dict:
    return {"id": "s07_handoff", "type": "ai_generated", "depends_on": ["s06_detect"],
            "config": {"skill_spec": {"skill_id": "workflow_handoff", "skill_type": "action",
                                      "operations": [{"id": "handoff", "kind": "workflow_call",
                                                      "params": params}]}}}


# ── compile (seed / activate seam) ───────────────────────────────────────────


def test_a_dynamic_target_compiles_with_its_allowlist():
    step = compile_handoff_step(_skill({"target_workflow": DYN, "inputs": {"t": "${ticket}"},
                                        "allowed_targets": ["wf_a", "wf_b"]}))
    assert step["type"] == "handoff"
    assert step["inputs"] == {"target_workflow": DYN, "inputs": {"t": "${ticket}"},
                              "item_key": "", "allowed_targets": ["wf_a", "wf_b"]}
    again = compile_handoff_step(step)  # a stored handoff step is re-validated the same way
    assert again["inputs"] == step["inputs"]


@pytest.mark.parametrize("params,match", [
    ({"target_workflow": DYN}, "needs 'allowed_targets'"),
    ({"target_workflow": DYN, "allowed_targets": []}, "non-empty list"),
    ({"target_workflow": DYN, "allowed_targets": "wf_a"}, "non-empty list"),
    ({"target_workflow": DYN, "allowed_targets": ["wf_a", "${x.y}"]}, "literal workflow ids"),
    ({"target_workflow": DYN, "allowed_targets": ["wf_a", "wf_a"]}, "twice"),
    ({"target_workflow": "wf_c", "allowed_targets": ["wf_a"]}, "not in 'allowed_targets'"),
])
def test_a_handoff_without_a_valid_allowlist_fails_loud(params, match):
    with pytest.raises(HandoffStepError, match=match):
        compile_handoff_step(_skill(params))
    stored = {"id": "h", "type": "handoff", "inputs": params}
    with pytest.raises(HandoffStepError, match=match):
        compile_handoff_step(stored)


def test_a_literal_target_needs_no_allowlist():
    step = compile_handoff_step(_skill({"target_workflow": "wf_a"}))
    assert "allowed_targets" not in step["inputs"]


def test_the_skill_spec_schema_requires_the_allowlist_for_a_binding():
    from services.runtime.specs.validator import validate_skill_spec

    def errors(params: dict) -> list[str]:
        spec = {"skill_id": "sk_h", "skill_type": "action", "name": "Chuyển giao", "version": 1,
                "inputs": [], "outputs": [{"name": "run_id", "type": "string"}],
                "operations": [{"id": "h", "kind": "workflow_call", "params": params}]}
        return [str(e.path) for e in validate_skill_spec(spec).errors]

    assert errors({"target_workflow": DYN, "allowed_targets": ["wf_a"]}) == []
    assert any("operations" in e for e in errors({"target_workflow": DYN}))
    assert any("allowed_targets" in e for e in errors({"target_workflow": "wf_a",
                                                       "allowed_targets": ["bad id!"]}))


# ── the workflow side forwards the allowlist ─────────────────────────────────


def test_the_handoff_step_sends_the_allowlist_and_its_binding(monkeypatch):
    from services.runtime.triggers import workflows as tw

    calls: list = []

    async def execute(name, arg, **_kw):
        calls.append((name, arg))
        return {"spawn_key": "k", "run_id": "run_c", "workflow_id": arg["target_workflow"],
                "inputs": {}, "dispatched": True}

    monkeypatch.setattr(tw.workflow, "execute_activity", execute)
    step = {"id": "s07", "inputs": {"target_workflow": DYN, "allowed_targets": ["wf_a"]}}
    asyncio.run(tw.run_handoff_step(step, {"target_workflow": "wf_a", "inputs": {},
                                           "allowed_targets": ["wf_a"]}, run_id="run_p"))
    assert calls[0][1]["allowed_targets"] == ["wf_a"]
    assert calls[0][1]["target_binding"] == DYN
    assert "HandoffTargetNotAllowed" in tw.NON_RETRYABLE


# ── run time (PG) ────────────────────────────────────────────────────────────


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'',%s)", (WORKER, TENANT, ACTOR))
    return pg_store


def _wf(store, wf: str) -> str:
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                          "created_by, definition_json) VALUES (%s,%s,%s,'published',%s,%s,"
                          "%s::jsonb)", (wf, TENANT, wf, WORKER, ACTOR, json.dumps(DEF)))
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


def _handoff(store, parent: str, target, allowed, **kw) -> dict:
    from services.runtime.activities.handoff import start_handoff

    payload = {"parent_run_id": parent, "step_id": "s07", "target_workflow": target,
               "inputs": {"ticket": {"key": "AMS-1"}}, "target_binding": DYN, **kw}
    if allowed is not None:
        payload["allowed_targets"] = allowed
    return start_handoff(store, payload)


def _refused(fn, code: str) -> None:
    from services.runtime.triggers.targets import SpawnRefused

    with pytest.raises(SpawnRefused) as exc:
        fn()
    assert exc.value.code == code, exc.value


def test_a_listed_dynamic_target_hands_off(store, tmp_path):
    parent = _run(store, _wf(store, "wf_s1b_w1_01"), tmp_path)
    _wf(store, "wf_s1b_inc_01")
    out = _handoff(store, parent, "wf_s1b_inc_01", ["wf_s1b_inc_01", "wf_s1b_inc_05"])
    assert out["workflow_id"] == "wf_s1b_inc_01" and out["run_id"]


def test_a_canonical_id_reaches_its_tenant_instance_in_the_list(store, tmp_path):
    """HO-shared pack: the allowlist is re-pointed at ``<id>.<tenant>``; a lookup table
    yields the canonical id — the activity maps it through ``pack_v2.instance_id``."""
    parent = _run(store, _wf(store, f"wf_s1b_w1_01.{TENANT}"), tmp_path)
    _wf(store, f"wf_s1b_inc_01.{TENANT}")
    out = _handoff(store, parent, "wf_s1b_inc_01", [f"wf_s1b_inc_01.{TENANT}"])
    assert out["workflow_id"] == f"wf_s1b_inc_01.{TENANT}"


def test_an_unlisted_target_is_refused_even_when_it_exists(store, tmp_path):
    parent = _run(store, _wf(store, "wf_s1b_w1_01"), tmp_path)
    _wf(store, "wf_s1b_other")
    _refused(lambda: _handoff(store, parent, "wf_s1b_other", ["wf_s1b_inc_01"]),
             "HandoffTargetNotAllowed")
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT 1 FROM runs WHERE workflow_id='wf_s1b_other'", ())
    assert rows == []


def test_a_binding_without_an_allowlist_is_refused_at_run(store, tmp_path):
    parent = _run(store, _wf(store, "wf_s1b_w1_01"), tmp_path)
    _wf(store, "wf_s1b_inc_01")
    _refused(lambda: _handoff(store, parent, "wf_s1b_inc_01", None), "HandoffInputInvalid")


@pytest.mark.parametrize("value", [None, "", {"id": "wf_s1b_inc_01"}, ["wf_s1b_inc_01"]])
def test_an_unusable_resolved_target_is_refused(store, tmp_path, value):
    parent = _run(store, _wf(store, "wf_s1b_w1_01"), tmp_path)
    _refused(lambda: _handoff(store, parent, value, ["wf_s1b_inc_01"]), "HandoffInputInvalid")


def test_loop_and_depth_rules_are_unchanged_behind_the_allowlist(store, tmp_path):
    a, b = _wf(store, "wf_s1b_a"), _wf(store, "wf_s1b_b")
    root = _run(store, a, tmp_path)
    _refused(lambda: _handoff(store, root, a, [a, b]), "HandoffLoop")
    wfs = [_wf(store, f"wf_s1b_d{i}") for i in range(5)]
    r0 = _run(store, wfs[0], tmp_path)
    r1 = _run(store, wfs[1], tmp_path, parent=r0)
    r2 = _run(store, wfs[2], tmp_path, parent=r1)
    assert _handoff(store, r2, wfs[3], wfs)["run_id"]
    r3 = _run(store, wfs[3], tmp_path, parent=r2)
    _refused(lambda: _handoff(store, r3, wfs[4], wfs), "HandoffDepthExceeded")


# ── shared-pack instance + lint ──────────────────────────────────────────────


def _pack(allowed, target=DYN) -> dict:
    step = {"id": "s07_action", "depends_on": [], "type": "ai_generated",
            "skill_ref": {"skill_id": "workflow_handoff", "version": "1.0.0"},
            "params": {"target_workflow": target, "handoff_inputs": {"ticket": "${ticket}"},
                       **({} if allowed is None else {"allowed_targets": allowed})}}
    wf = lambda wid, steps: {"id": wid, "definition": {"workflow_id": wid, "steps": steps}}  # noqa: E731
    return {"pack_id": "ams-w9-s1b", "schema": 2,
            "deployment": {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]},
            "worker": {"worker_id": "wk_s1b"},
            "workflows": [wf("wf_s1b_w1_01", [step]),
                          {**wf("wf_s1b_inc_01", []), "definition": {  # declares what it gets
                              "workflow_id": "wf_s1b_inc_01", "steps": [],
                              "inputs": [{"name": "ticket", "type": "object",
                                          "required": True}]}}]}


def test_a_shared_instance_re_points_the_allowlist():
    from services.runtime.workforce_seed.pack_v2 import instance_view

    view = instance_view(_pack(["wf_s1b_inc_01", "wf_elsewhere"]), "long_chau")
    params = view["workflows"][0]["definition"]["steps"][0]["params"]
    assert params["allowed_targets"] == ["wf_s1b_inc_01.long_chau", "wf_elsewhere"]
    assert params["target_workflow"] == DYN


def _lint(pack: dict) -> list:
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_checks import resolve_usages
    from _pack_lint_context import build_context
    from _pack_lint_workflow import check_handoffs

    ctx = build_context()
    steps, _ = resolve_usages(pack["workflows"][0], ctx, "$.workflows[0]")
    return check_handoffs(pack, steps, "$.workflows[0]")


def test_lint_requires_the_allowlist_for_a_dynamic_target():
    findings = _lint(_pack(None))
    assert [f.check for f in findings] == ["handoff"]
    assert "declare 'allowed_targets'" in findings[0].message


def test_lint_requires_allowed_targets_to_be_the_workers_own_workflows():
    findings = _lint(_pack(["wf_s1b_inc_01", "wf_not_mine"]))
    assert [(f.check, "wf_not_mine" in f.message) for f in findings] == [("handoff", True)]
    assert _lint(_pack(["wf_s1b_inc_01"])) == []
    assert _lint(_pack("TODO_AUTHOR")) == []  # left to the todo check
