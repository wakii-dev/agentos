"""INC-02.1 on Web/App FPTShop promotions + Portal Promotion + order/payment reads through aegis
(spec ams-inc-02-1-aegis R-1..R-14, AD-1..AD-14; draft 4 aligned with docs/ams-e2e-flow-standard.md).

Pack + golden: one hand-off per run (W1-02 for a business conclusion, W1-04 to the requester or to the
Monitor), the input gates hand W1-04 a question for the requester instead of a silent degrade, and the
golden covers every ticket-level conclusion. Rules / identity / cards: test_ams_2321_inc021_monitor.py.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w4_inc022_doubles import inc021_doubles

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_1"
TENANT = "fptshop"
W102 = {"payment_error_logged", "promo_not_found", "promo_not_loaded_on_web",
        "promo_condition_mismatch", "web_display_mismatch"}
W104 = {"config_ok", "need_media", "need_input", "input_unresolved", "lookup_error"}
NO_HANDOFF = {"ticket_unreadable", "no_monitor"}
CID = "outputs.s08a_detect.decisions.0.check_id"


def _lines(name: str) -> list[dict]:
    return [json.loads(x) for x in (GOLDEN / name).read_text(encoding="utf-8").splitlines() if x]


ON_GOLDEN = GOLDEN.parent / "workflow_golden_switch_on" / f"{WF}_display.jsonl"  # #3204 switch ON
OFF_GOLDEN = GOLDEN.parent / "workflow_golden_switch_off" / f"{WF}.jsonl"  # #3243: the pre-ON golden, pins the OFF path
SWITCH = "display_conclusion_on"


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in _lines(f"{WF}.jsonl")[1:]}


def _on_cases() -> dict[str, dict]:
    return {c["id"]: c for c in (json.loads(x) for x in ON_GOLDEN.read_text("utf-8").splitlines() if x)
            if "golden_config" not in c}


def _switch_on(steps: dict[str, dict]) -> None:
    steps["s00b_media_check"]["inputs"]["rows"][0][SWITCH] = True


def _switch_off(steps: dict[str, dict]) -> None:
    steps["s00b_media_check"]["inputs"]["rows"][0][SWITCH] = False


def _wf(pack: dict) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == WF)


def _steps(pack: dict) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _run_golden(tmp_path, mutate=None):
    pack = copy.deepcopy(load_pack(PACK_ID))
    if mutate:
        mutate(_steps(pack))
    with inc021_doubles() as kw:  # #3204: the claim extract + the checkout pictures
        code, scores, engine = run_golden(
            GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, TENANT), tenant=TENANT, **kw
        )
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}, engine


def test_version_and_status():
    wf = _wf(load_pack(PACK_ID))
    assert wf["version"] == "1.9.0"  # #3350 link/SKU từ bình luận người (1.9.0); 1.8.5 #3251 lỗi đọc hiển thị không đổi kết luận; 1.8.0 #3243 cờ BẬT; 1.7.4 #3204 hotfix publish; #3204 đọc ảnh + lời báo ⇒ web_display_mismatch; 1.6.2 #3188 chưa thu tiền ≠ lỗi thanh toán; 1.6.1 #3183 link đơn + đối chiếu số tiền; 1.5.3 #3043 greeting; #3037; #3024 Epic; #2999 PL ICT2.1; T-9 (#2321): published; 1.2.1 AD-25; 1.2.0 draft 4 Monitor identity + one hand-off per conclusion
    assert wf["status"] == "published"  # AD-5 (draft 6): published after the live read of getProductPromotions


def test_the_golden_covers_every_ticket_conclusion_with_one_hand_off_and_zero_writes():
    wf = _wf(load_pack(PACK_ID))
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    config = _lines(f"{WF}.jsonl")[0]["golden_config"]
    assert config["workflow_id"] == f"{WF}.{TENANT}" and config["synthetic"] is True
    cases = _cases()
    assert len(cases) == 45  # +1 inc021_link_in_comment_of_anyone (#3350); 33 + the 11 inc021_display_* cases of #3204 (shipped = switch ON since #3243)
    seen = {c["expect"]["decisions"][CID] for c in cases.values()}
    assert seen == W102 | W104 | NO_HANDOFF  # ON: the new conclusion is in the shipped golden
    on = _on_cases()
    assert len(on) == 11 and {c["expect"]["decisions"][CID] for c in on.values()} >= {"web_display_mismatch"}
    for cid, case in {**cases, **on}.items():
        d = case["expect"]["decisions"]
        assert d["writes"] == 0 and d["writes_before_approval"] == 0, cid
        to_w102 = d.get("outputs.s08e_handoff.target_workflow") == "wf_ams_w1_02"
        to_reply = d.get("outputs.s08f_handoff.target_workflow") == "wf_ams_w1_02"
        held = d.get("steps.s08f_handoff.status") == "failed"
        assert to_w102 + to_reply + held <= 1, cid
        if d[CID] in W102:
            assert to_w102, cid
        elif d[CID] in NO_HANDOFF:
            assert not (to_w102 or to_reply) and d["run.status"] == "degraded", cid
        elif d["run.status"] == "failed":  # a system fault: the platform holds the hand-off
            assert held and d[CID] == "lookup_error", cid
        else:
            assert to_reply, cid
        if d[CID] == "lookup_error" and d["run.status"] != "failed":
            assert d["run.status"] == "degraded", cid
        if d[CID] in {"need_media", "need_input", "input_unresolved", "config_ok"}:
            assert d["run.status"] == "succeeded", cid  # asking the requester is not degraded


def test_the_display_switch_ships_on_and_the_golden_holds_in_both_states(tmp_path):
    """#3243 (owner 2026-12-16): ON = the shipped pack passes ``wf_ams_inc_02_1.jsonl`` (web_display_mismatch) and the
    display golden; OFF (forced) passes the pre-ON golden (the old conclusions, the display difference only a secondary note)."""
    assert _steps(load_pack(PACK_ID))["s00b_media_check"]["inputs"]["rows"][0][SWITCH] is True
    code, failed, _ = _run_golden(tmp_path / "on-shipped")
    assert code == 0 and not failed
    with inc021_doubles() as kw:
        code, scores, _ = run_golden(ON_GOLDEN, tmp_path / "on", compile_workflows(load_pack(PACK_ID), TENANT),
                                     tenant=TENANT, **kw)
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    pack = copy.deepcopy(load_pack(PACK_ID))
    _switch_off(_steps(pack))
    with inc021_doubles() as kw:
        code, scores, _ = run_golden(OFF_GOLDEN, tmp_path / "off", compile_workflows(pack, TENANT), tenant=TENANT, **kw)
    assert code == 0 and len(scores["cases"]) == 44, [c["id"] for c in scores["cases"] if not c["strict"]]
    # red when the switch is turned OFF: the display golden (ON expectations) goes red on all 11 display cases
    with inc021_doubles() as kw:
        code, scores, _ = run_golden(ON_GOLDEN, tmp_path / "on-but-off", compile_workflows(pack, TENANT),
                                     tenant=TENANT, **kw)
    assert code == 1 and len([c for c in scores["cases"] if not c["strict"]]) == 11
    # red when the shipped golden is run OFF: the same 11 cases
    with inc021_doubles() as kw:
        code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path / "shipped-but-off", compile_workflows(pack, TENANT),
                                     tenant=TENANT, **kw)
    assert code == 1 and len([c for c in scores["cases"] if not c["strict"]]) == 11


def test_every_run_reads_as_the_monitor_or_reads_nothing():
    for cid, case in _cases().items():
        d = case["expect"]["decisions"]
        items = "outputs.s00c_inputs_extract.rows_derived.0.lookup_items"
        assert (d.get(items + ".0.monitor_email") == "monitor.mau01@mock.example"
                or d.get(items) == []), cid


def test_broken_golden_fails(tmp_path):
    with inc021_doubles() as kw:
        code, _scores, _engine = run_golden(
            GOLDEN / f"{WF}_broken.jsonl",
            tmp_path,
            compile_workflows(load_pack(PACK_ID), TENANT),
            tenant=TENANT,
            **kw,
        )
    assert code == 1


def test_no_legacy_mock_steps_and_no_approval_step():
    steps = _steps(load_pack(PACK_ID))
    text = json.dumps(list(steps.values()))
    assert "fptshop-web" not in text and "mcp_promotion_get_promotion" not in text
    assert "s02_approval" not in steps
    assert "s08c_evidence" in steps and steps["s08c_evidence"]["skill_ref"]["skill_id"] == "table_evidence_image"
    assert "run_id" not in steps["s08c_evidence"]["inputs"]["source_note"]  # #2361 user text


def test_removing_the_media_gate_breaks_the_no_media_cases(tmp_path):
    def _no_gate(steps: dict[str, dict]) -> None:
        facts = steps["s07c_facts"]["params"]["derivations"]
        state = next(d for d in facts if d["as"] == "state")
        state["expr"] = state["expr"].replace("not col['has_media']", "False")

    code, failed, _ = _run_golden(tmp_path, _no_gate)
    assert code == 1 and {"inc021_no_media", "inc021_only_pdf"} <= failed


def test_removing_the_w1_02_guard_breaks_the_config_ok_case(tmp_path):
    def _no_guard(steps: dict[str, dict]) -> None:
        steps["s08e_handoff"]["guard"] = "s08a_detect.decisions.0.check_id"

    code, failed, _ = _run_golden(tmp_path, _no_guard)
    assert code == 1 and "inc021_config_ok_sku" in failed


def test_removing_the_w1_04_guard_breaks_a_w1_02_case(tmp_path):
    def _no_guard(steps: dict[str, dict]) -> None:
        steps["s08f_handoff"]["guard"] = "s08a_detect.decisions.0.check_id"

    code, failed, _ = _run_golden(tmp_path, _no_guard)
    assert code == 1 and "inc021_promo_not_loaded_on_web" in failed


def test_dropping_the_monitor_degrade_case_breaks_the_forbidden_case(tmp_path):
    """A 403 lookup error hands W1-04 a note for the Monitor AND the run is degraded (§3.1)."""
    def _drop(steps: dict[str, dict]) -> None:
        dws = steps["s08e_handoff"]["degrade_when_skipped"]
        dws["cases"] = [c for c in dws["cases"] if "lookup_error" not in c["when"]]
        dws["unless"] = dws["unless"].replace("'config_ok'", "'config_ok', 'lookup_error'")

    code, failed, _ = _run_golden(tmp_path, _drop)
    assert code == 1 and {"inc021_lookup_forbidden", "inc021_lookup_blocked_sso"} <= failed
