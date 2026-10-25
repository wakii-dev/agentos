"""Factory Stage 3 — W5 "Hỗ trợ dữ liệu khách hàng & tiêm chủng" goldens, scored OFFLINE.

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: compiled MCP steps on the real mock contract (default / named fixture
modes), the real ``keyed_reconcile`` op for the "2 mã KH cùng một KH?" check, the real guard
evaluator, approvals by realm users and the terminal status. All data is synthetic (mock
codes, masked profiles, no phone number). The real run on kind is the stage gate, not this.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden
from services.tests._golden_fake_engine import (
    compile_workflows, load_pack_file, realm_roles, run_golden,
)

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w5-customer-vaccination-data.json"
WORKFLOWS = ("wf_ams_sr_01_1", "wf_ams_sr_01_2", "wf_ams_sr_04_1", "wf_ams_sr_04_2",
             "wf_ams_sr_11_1", "wf_ams_sr_14_1", "wf_ams_sr_15_1", "wf_ams_sr_16_1",
             "wf_ams_sr_18_1", "wf_ams_sr_18_2", "wf_ams_sr_19_1")


@pytest.fixture(scope="module")
def workflows():
    return compile_workflows(load_pack_file(PACK_FILE))  # one tenant (long_chau) pack


def _steps(wf_id: str) -> dict[str, dict]:
    pack = load_pack_file(PACK_FILE)
    wf = next(w for w in pack["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_every_workflow_has_a_golden_and_a_broken_set():
    pack = load_pack_file(PACK_FILE)
    assert sorted(w["id"] for w in pack["workflows"]) == sorted(WORKFLOWS)
    for wf in pack["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        assert (GOLDEN / f"{wf['id']}_broken.jsonl").is_file()


@pytest.mark.parametrize("wf_id", WORKFLOWS)
def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers(wf_id):
    roles = realm_roles()
    step_role = {sid: s.get("approver_role") for sid, s in _steps(wf_id).items()}
    for name in (wf_id, f"{wf_id}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["synthetic"] is True and golden.config["workflow_id"] == wf_id
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                user = golden.config["users"][appr["as_user"]]
                assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    assert len(load_golden(GOLDEN / f"{wf_id}.jsonl").cases) >= 3


@pytest.mark.parametrize("wf_id", WORKFLOWS)
def test_golden_passes_and_the_broken_set_exits_non_zero(wf_id, workflows, tmp_path):
    code, scores, _ = run_golden(GOLDEN / f"{wf_id}.jsonl", tmp_path / "ok", workflows)
    assert code == 0, json.dumps(scores["cases"], ensure_ascii=False)[:2000]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0
    code, scores, _ = run_golden(GOLDEN / f"{wf_id}_broken.jsonl", tmp_path / "bad", workflows)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


@pytest.mark.parametrize("wf_id", ("wf_ams_sr_01_1", "wf_ams_sr_01_2"))
def test_two_codes_of_different_customers_neither_ask_nor_write(wf_id):
    """No mock mode answers two codes differently yet (handoff IR-3), so the mismatch path
    is pinned on the comparison op + the guard the approval AND the write share."""
    from services.runtime.specs.guard import eval_guard_strict, eval_guard_tristate
    from services.tests._golden_fake_engine import _interpret, _raise

    steps = _steps(wf_id)
    compiled = {s["id"]: s for s in workflows_of(wf_id)["steps"]}
    spec = compiled["s02c_compare"]["config"]["skill_spec"]
    out = _interpret(spec, {"left": [{"full_name_masked": "Ng*** V** M**",
                                      "phone_masked": "090****123"}],
                            "right": [{"full_name_masked": "Tr** T** M**",
                                       "phone_masked": "091****456"}]}, "run_t", "s02c")
    assert [r["_match"] for r in out["reconciled"]] == ["missing_right", "missing_left"]
    state = {"s02c_compare": out}
    assert eval_guard_tristate(steps["s03_approval"]["guard"], state) is False
    for sid in [s for s in steps if s.startswith("s04") and s.endswith("update_customer")]:
        assert not eval_guard_strict(steps[sid]["guard"], state, raise_with=_raise)
        assert steps[sid]["degrade_when_skipped"]["reason"]


def workflows_of(wf_id: str) -> dict:
    from services.tests._golden_fake_engine import compiled_definition

    return compiled_definition(load_pack_file(PACK_FILE), wf_id)


def test_the_project_checks_the_system_log_only_when_nothing_was_sent():
    """SR-15.1 Bước 6 'Nếu Step 4 NOT OK': the person step runs only when PTT AND RSA show
    no message and no call (the default mock always has both — handoff IR-3)."""
    from services.runtime.specs.guard import eval_guard_tristate

    guard = _steps("wf_ams_sr_15_1")["s03_human_task"]["guard"]
    nothing = {"s02a_list_messages": {"messages": []}, "s02b_list_calls": {"calls": []}}
    assert eval_guard_tristate(guard, nothing) is True
    for sent in ({"s02a_list_messages": {"messages": [{"status": "failed"}]},
                  "s02b_list_calls": {"calls": []}},
                 {"s02a_list_messages": {"messages": []},
                  "s02b_list_calls": {"calls": [{"status": "missed"}]}}):
        assert eval_guard_tristate(guard, sent) is False
