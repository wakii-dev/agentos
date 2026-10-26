"""Factory Stage 3 W4 (T-31) — the INC-18.1 golden set, scored OFFLINE (R-8 gate format).

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: bound library definitions, compiled MCP steps on the real mock contract
(``rsa-by-project``, ``pos``), the generated ``keyed_reconcile`` comparison, the pack's own
bindings, the real guard evaluator and interpreter. The run on kind is the stage gate.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w4-channel-integration-check"
TENANT = "fptshop"  # INC-18.1 is FADS (template Project) → fptshop
WF = "wf_ams_inc_18_1"


def _run(tmp_path: Path, golden: Path, pack: dict | None = None):
    workflows = compile_workflows(pack or load_pack(PACK_ID), TENANT)
    return run_golden(golden, tmp_path, workflows, tenant=TENANT)


def _step(pack: dict, sid: str) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


def test_the_golden_files_load_and_are_synthetic():
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == f"{WF}.{TENANT}"
        assert golden.config["synthetic"] is True
    assert len(load_golden(GOLDEN / f"{WF}.jsonl").cases) == 3
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1


def test_the_golden_passes_every_r8_gate(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}_broken.jsonl")
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def test_a_matching_order_is_not_handed_to_w1_02(tmp_path):
    """Bước 4.2 khớp → Bước 8 (reply to the requester), NOT Bước 5: without the guard the
    matching order would be handed to WF-W1-02 for a PL — the golden goes red."""
    pack = copy.deepcopy(load_pack(PACK_ID))
    _step(pack, "s03b_handoff").pop("guard")
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl", pack)
    assert code == 1
    failed = [c["id"] for c in scores["cases"] if not c["strict"]]
    assert failed == ["inc18_rsa_and_pos_match"]


def test_an_unfinished_order_is_a_mismatch_not_a_failed_run(tmp_path):
    """RSA 'processing'/'cancelled' has no completed_at: the comparison still runs (optional
    reference) and concludes a mismatch, instead of failing the run on a missing value."""
    pack = copy.deepcopy(load_pack(PACK_ID))
    left = _step(pack, "s02b_compare")["inputs"]["left"][0]
    left["completed_at"] = left["completed_at"].replace("?}", "}")
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl", pack)
    assert code == 1
    assert sorted(c["id"] for c in scores["cases"] if not c["strict"]) == [
        "inc18_rsa_cancelled_pos_completed", "inc18_rsa_processing_pos_completed"]


#: S3i-gen: every W4 workflow (tenant of its instance) — planned servers run on their mock
#: contract; INC-06.1 pins the LOUD stop of its unbound machine step (no recording).
ALL = (("wf_ams_inc_02_1", "fptshop"), ("wf_ams_inc_02_2", "fptshop"),
       ("wf_ams_inc_02_3", "fptshop"), ("wf_ams_inc_04_1", "fptshop"),
       ("wf_ams_inc_04_2", "fptshop"), ("wf_ams_inc_06_1", "long_chau"),
       ("wf_ams_inc_09_1", "fptshop"))





@pytest.mark.parametrize(("wf", "tenant"), ALL)
def test_every_w4_golden_passes_and_its_broken_case_exits_non_zero(tmp_path, wf, tenant):
    workflows = compile_workflows(load_pack(PACK_ID), tenant)
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path / "ok", workflows,
                                 tenant=tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["unapproved_writes"] == 0 and scores["metrics"]["pii_hits"] == 0
    code, _, _ = run_golden(GOLDEN / f"{wf}_broken.jsonl", tmp_path / "broken", workflows,
                            tenant=tenant)
    assert code == 1


def test_the_nvc_machine_step_stops_loud_without_a_recording(tmp_path):
    workflows = compile_workflows(load_pack(PACK_ID), "long_chau")
    _, scores, engine = run_golden(GOLDEN / "wf_ams_inc_06_1.jsonl", tmp_path, workflows,
                                   tenant="long_chau")
    (run,) = engine.runs.values()
    assert run["status"] == "failed" and "recording_missing" in run["error"]
    assert not [s for s in run["steps"] if s["step_id"].endswith("_handoff")]
