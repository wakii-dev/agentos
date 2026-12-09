"""INC-26.01 has its own workflow ``wf_ams_inc_26_1`` (#2681, spec ams-inc-26-1-aegis, chủ chọn (b) 07/12).

W1 hands a TADS Incident ticket straight to ``wf_ams_inc_26_1``. The platform has no synchronous
sub-workflow call, so the two workflows share ONE step definition: this file forces the steps,
inputs and result cards of ``wf_ams_inc_26_1`` to equal those of ``wf_ams_sr_13_1`` (a fix made
in one and not the other turns it red), and checks that only the identity, the chat examples and
the golden differ. ``wf_ams_sr_13_1`` still routes by issue type, so a misrouted ticket is safe
in both directions.
INC-26.01 có workflow riêng; các bước phải giống hệt wf_ams_sr_13_1 (sửa một bên là test đỏ).

Offline: the checked-in pack + the generator, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
STEM = "ams-w2-order-payment-investigation"
SR, INC = "wf_ams_sr_13_1", "wf_ams_inc_26_1"


def _pack() -> dict:
    return json.loads((PACKS / f"{STEM}.json").read_text("utf-8"))


def _wf(pack: dict, wid: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _fragment(wid: str) -> dict:
    return json.loads((PACKS / f"authoring/fragments/{wid}.json").read_text("utf-8"))


def test_inc_26_1_is_its_own_published_fragment_and_equals_the_generator():
    """Fragment included, finished body = the generator's (as wf_ams_sr_13_1). / Fragment riêng, khớp bộ sinh."""
    from services.tests._dwf_finish_support import finished_text

    overlay = json.loads((PACKS / f"authoring/{STEM}.json").read_text("utf-8"))
    assert INC in overlay["include_workflows"] and INC not in (overlay.get("workflows") or {})
    pack = _pack()
    gen = _wf(json.loads(finished_text(STEM)), INC)
    assert json.dumps(_wf(pack, INC), ensure_ascii=False, sort_keys=True) == json.dumps(
        gen, ensure_ascii=False, sort_keys=True)
    assert [w["id"] for w in pack["workflows"]].count(INC) == 1
    assert f"workflow:{INC}" in pack["intent_labels"]
    me = _wf(pack, INC)
    assert (me["version"], me["status"], me["definition"]["workflow_id"]) == ("1.0.2", "published", INC)
    assert me["source_ref"] == "AMS-Top20-v02!Worker-Workflow-Skill:INC-26.01"
    assert me["golden"] == f"services/tests/fixtures/workflow_golden/{INC}.jsonl"


def test_the_two_workflows_share_one_step_definition():
    """Steps, inputs and result cards are identical — the shared logic exists once in behaviour.
    Bước, đầu vào, thẻ kết quả giống hệt."""
    pack = _pack()
    sr, inc = _wf(pack, SR)["definition"], _wf(pack, INC)["definition"]
    for key in ("steps", "result_steps", "tenant_timezone"):
        assert json.dumps(inc[key], ensure_ascii=False, sort_keys=True) == json.dumps(
            sr[key], ensure_ascii=False, sort_keys=True), key
    # Inputs the finisher widens from the GENERATED dispatcher (handoff_only) may differ; the declared ones may not
    # Đầu vào bộ finish tự nới (handoff_only) có thể khác; đầu vào khai báo thì không
    assert [i for i in inc["inputs"] if not i.get("handoff_only")] == [
        i for i in sr["inputs"] if not i.get("handoff_only")]
    # Same in the fragments the authors edit / Giống cả trong fragment tác giả sửa
    fsr, finc = _fragment(SR)["workflow"], _fragment(INC)["workflow"]
    assert finc["definition"]["steps"] == fsr["definition"]["steps"]
    assert finc["definition"]["inputs"] == fsr["definition"]["inputs"]
    assert finc["definition"]["result_steps"] == fsr["definition"]["result_steps"]
    assert (finc["data_classes"], finc["data_purpose"], finc["triggers"], finc["approver_role"]) == (
        fsr["data_classes"], fsr["data_purpose"], fsr["triggers"], fsr["approver_role"])
    assert _fragment(INC)["external_tables"] == _fragment(SR)["external_tables"]


def test_a_drift_in_one_workflow_is_caught():
    """Mutation proof: a changed step of one side no longer equals the other. / Đổi một bước một bên là lệch."""
    sr = _fragment(SR)["workflow"]["definition"]["steps"]
    inc = json.loads(json.dumps(_fragment(INC)["workflow"]["definition"]["steps"]))
    inc[0]["title"] += " (sửa một bên)"
    assert inc != sr


def test_both_still_route_by_issue_type_so_a_misrouted_ticket_is_safe():
    """Both read the use case from ams_w2_use_case_variants (not from text). / Cả hai rẽ theo loại ticket."""
    for wid in (SR, INC):
        s00v = next(s for s in _wf(_pack(), wid)["definition"]["steps"] if s["id"] == "s00v_use_case")
        row = s00v["inputs"]["rows"][0]
        assert (row["project"], row["issue_type"], row["variants"]) == (
            "${project_key}", "${issue_type}", "${table.ams_w2_use_case_variants}")


def test_only_the_identity_and_the_chat_examples_differ():
    """Chat examples do not overlap, so a chat request picks one workflow. / Câu mẫu chat không trùng."""
    pack = _pack()
    sr, inc = _wf(pack, SR), _wf(pack, INC)
    assert set(sr["intent"]["examples"]).isdisjoint(inc["intent"]["examples"])
    assert set(inc["intent"]["examples"]).isdisjoint(sr["intent"]["negative_examples"])
    assert sr["version"] == "2.5.2" and sr["name"] != inc["name"]


def test_each_workflow_has_its_golden_and_a_broken_one():
    """INC-26.01 golden: Incident cases + one Support Request run by hand that stays SR-13.1.
    Golden INC-26.01: ca Incident + một ca Support Request chạy tay vẫn theo SR-13.1."""
    rows = (GOLDEN / f"{INC}.jsonl").read_text("utf-8").splitlines()
    head = json.loads(rows[0])["golden_config"]
    assert (head["workflow_id"], head["pack_id"], head["synthetic"]) == (INC, STEM, True)
    cases = {c["id"]: c for c in map(json.loads, rows[1:])}
    sr_case = cases["support_request_run_here_stays_sr131"]
    assert sr_case["trigger"]["inputs"]["issue_type"] == "Support Request"
    assert sr_case["expect"]["decisions"]["outputs.s03_detect.decisions"][0]["check_id"] == "not_sent"
    broken = (GOLDEN / f"{INC}_broken.jsonl").read_text("utf-8").splitlines()
    assert json.loads(broken[0])["golden_config"]["workflow_id"] == INC and len(broken) == 2
