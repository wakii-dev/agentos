"""Factory Stage 3 W4 (T-31) — the INC-18.1 golden set, scored OFFLINE (R-8 gate format).

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: bound library definitions, compiled MCP steps on the real mock contract
(``jira-requester-read``, ``ict-order-read`` — #2307 nháp 13, INC-18.1 1.3.0), the
pack's own status map and rule table, the real guard evaluator and interpreter. The run on kind is the stage gate.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w4_inc022_doubles import doubles as _w4_doubles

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
    assert len(load_golden(GOLDEN / f"{WF}.jsonl").cases) == 35  # +1 c181_34_code_in_comment_of_anyone (#3350); #2307 nháp 14, 1.4.1 (spec R-6, AD-40..AD-43; +403 cổng, 3↔T, note > 3.900)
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


def test_a_run_without_a_w1_02_conclusion_is_not_handed_to_w1_02(tmp_path):
    """Only the lệch conclusions and ``matched`` (#2307 nháp 14, AD-39: khớp → W1-02 classify-only
    → W1-04 → 3. Testing) hand a card to WF-W1-02. With the hand-off unguarded every other run —
    the W1-04 replies (RSA 1, missing code, Monitor faults) and the no-hand-off runs — ALSO hands
    one: the golden goes red on exactly those cases (the held system faults send nothing)."""
    pack = copy.deepcopy(load_pack(PACK_ID))
    _step(pack, "s03g_handoff")["guard"] = "s03b_conclusion.rows_mapped.0.pl or True"
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl", pack)
    assert code == 1
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert failed == {
        "c181_07_rsa_unmapped", "c181_08_code_rejected", "c181_09_rsa_1", "c181_10_no_code",
        "c181_10b_two_codes", "c181_15_pos_unmapped", "c181_16_ticket_unreadable", "c181_18_rsa_403",
        "c181_18b_gate_403", "c181_22_no_monitor", "c181_26_rsa_no_order", "c181_27_nothing_read",
        "c181_28_pos_status_conflict"}


#: S3i-gen: every W4 workflow (tenant of its instance) — planned servers run on their mock
#: contract. #2025: INC-06.1 (the NVC machine step) moved to W2 (test_ams_2025_inc061_aegis).
ALL = (("wf_ams_inc_02_1", "fptshop"), ("wf_ams_inc_02_2", "fptshop"),
       ("wf_ams_inc_02_3", "fptshop"), ("wf_ams_inc_04_1", "fptshop"),
       ("wf_ams_inc_04_2", "fptshop"),
       ("wf_ams_inc_09_1", "fptshop"))





@pytest.mark.parametrize(("wf", "tenant"), ALL)
def test_every_w4_golden_passes_and_its_broken_case_exits_non_zero(tmp_path, monkeypatch, wf, tenant):
    # #2389: INC-02.2 reads the requester's App pictures — its OCR / image-read doubles (others: none)
    kw = _w4_doubles(monkeypatch, wf)
    if wf == "wf_ams_inc_02_3":  # #2895: the vision double for the page-shot comparison
        from services.tests.test_s3_w4_inc02_3 import _ui_model

        kw = {**kw, "model": _ui_model}
    workflows = compile_workflows(load_pack(PACK_ID), tenant)
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path / "ok", workflows,
                                 tenant=tenant, **kw)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["unapproved_writes"] == 0 and scores["metrics"]["pii_hits"] == 0
    code, _, _ = run_golden(GOLDEN / f"{wf}_broken.jsonl", tmp_path / "broken", workflows,
                            tenant=tenant, **kw)
    assert code == 1
