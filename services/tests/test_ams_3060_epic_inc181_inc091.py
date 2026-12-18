"""#3060 (spec ams-epic-inc181-inc091) — INC-18.1 / INC-09.1 write their Epic on EVERY hand-off: the
fault conclusions, and the ones with no fault, a question to the requester or a note to the Monitor,
which go through WF-W1-02's «không lỗi» lane before WF-W1-04 (khuôn #3037).

Real packs through ``_golden_fake_engine``, offline, no DB. Red when reverted: no ``epic`` on the
hand-offs, the non-fault ones point at WF-W1-04 again, and the scan-time rows are gone.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_ams_2602_inc022_v130_chain import run_w1_hops
from services.tests.test_s1_w1_pack import EXTRACTION_FIELDS, draft

GOLDEN_DIR = Path(__file__).parent / "fixtures" / "workflow_golden"
W4, W1 = "ams-w4-channel-integration-check", "ams-w1-ticket-coordination"
EPIC_FIELD = "customfield_10101"
PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
TABLES_3060 = ("ams_w4_inc_09_1_guidance", "ams_w4_inc_18_1_conclusions")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
CASES = {
    "wf_ams_inc_18_1": ("FADS-7651", "s03f_reply_handoff", "s03g_handoff"),
    "wf_ams_inc_09_1": ("FADS-27169", "s06f_reply_handoff", "s06g_handoff"),
}


@pytest.fixture(scope="module")
def sent(tmp_path_factory) -> dict[str, dict[str, list[dict]]]:
    """workflow → hand-off step → every resolved hand-off of the use case's golden cases."""
    out: dict[str, dict[str, list[dict]]] = {}
    for wf, (_, *steps) in CASES.items():
        code, _scores, engine = run_golden(
            GOLDEN_DIR / f"{wf}.jsonl", tmp_path_factory.mktemp(wf),
            compile_workflows(load_pack(W4), "fptshop"), tenant="fptshop")
        assert code == 0
        out[wf] = {step: [] for step in steps}
        for state in engine._state.values():
            if state["compiled"].canonical.split(".")[0] != wf:
                continue
            for step in steps:
                handoff = state["vars"].get(step) or {}
                if handoff.get("target_workflow"):
                    out[wf][step].append(handoff)
    return out


@pytest.mark.parametrize("wf", CASES)
def test_every_hand_off_goes_to_w102_with_the_use_cases_epic(sent, wf):
    epic, reply_step, fault_step = CASES[wf]
    for step in (reply_step, fault_step):
        assert sent[wf][step], step  # the golden exercises both lanes
        for handoff in sent[wf][step]:
            assert handoff["target_workflow"] == "wf_ams_w1_02", step
            assert handoff["inputs"]["epic"] == epic, step
    for handoff in sent[wf][reply_step]:
        inputs = handoff["inputs"]
        assert inputs["pl_classify_only"] and inputs["reply_only"] and "pl" not in inputs
        # W1-02 only chains WF-W1-04 (and posts nothing itself) when both are non-empty
        assert inputs["reply_result"] and inputs["reply_cause"], inputs


@pytest.mark.parametrize("wf", CASES)
def test_a_non_fault_run_writes_the_epic_and_posts_one_comment(sent, wf, tmp_path, monkeypatch):
    epic, reply_step, _ = CASES[wf]
    for i, handoff in enumerate(sent[wf][reply_step]):
        inputs = handoff["inputs"]
        (tmp_path / str(i)).mkdir()
        res = run_w1_hops(handoff, tmp_path / str(i), monkeypatch, tag=f"c{i}",
                          tag_prefix="r1", epic_field=True)
        assert [t for _, t, _ in res["hop2_writes"] if t != "jira_add_attachment"] == [
            "jira_update_issue"]
        assert res["hop2_writes"][-1][2]["fields"][EPIC_FIELD] == epic
        assert res["hop2_handoff_w104"]["inputs"]["keep_status"] is True
        assert [t for _, t, _ in res["hop3_writes"]] == ["jira_add_comment"]
        body = res["hop3_writes"][0][2]["comment_body"]
        wanted = [inputs["reply_text"]] if inputs.get("reply_text") else [
            inputs[k] for k in ("reply_greeting", "reply_result", "reply_cause", "reply_action")]
        for line in "\n".join(str(w or "") for w in wanted).splitlines():
            assert line.strip() in body, line


@pytest.mark.parametrize("wf", CASES)
def test_a_ticket_of_another_project_gets_no_epic(wf):
    """The Epic belongs to FADS: the same expressions over a TADS ticket give nothing."""
    steps = {s["id"]: s for w in load_pack(W4)["workflows"] if w["id"] == wf
             for s in w["definition"]["steps"]}
    tables = {t["name"]: t["rows"] for t in load_pack(W4)["tables"]}
    if wf == "wf_ams_inc_18_1":
        expr = next(d["expr"] for d in steps["s03e_ticket_text"]["params"]["derivations"]
                    if d["as"] == "handoff_epic")
        assert "cell_text(col['project_key'])" in expr
        projects = {r["project"] for r in tables["ams_w4_inc_18_1_conclusions"]}
        assert projects == {"FADS"}
    else:
        expr = next(d["expr"] for d in steps["s06b_pick"]["params"]["derivations"]
                    if d["as"] == "epic")
        assert "cell_text(col['project_key']) + '-'" in expr
        assert {r["epic"] for r in tables["ams_w4_inc_09_1_guidance"]} == {"FADS-27169"}


def test_the_scan_rows_carry_the_epic_and_nothing_else():
    table = next(t for t in load_pack(W1)["tables"] if t["name"] == "ams_use_case_fields")
    rows = {(r["project"], r["use_case"]): r for r in table["rows"]}
    inc181, inc091 = rows[("FADS", "INC-18.1")], rows[("FADS", "INC-09.1")]
    assert (inc181["epic"], inc181["assignee"], inc181["pl"]) == ("FADS-7651", "monitor", "")
    assert json.dumps(inc091, sort_keys=True) == json.dumps({
        "project": "FADS", "use_case": "INC-09.1", "pl": "", "epic": "FADS-27169", "assignee": "",
        "monitor_only": False, "monitor_ams_required": False, "ack_comment": "",
        "required_in_use_case": False, "labels": [], "final_assign_manual": False}, sort_keys=True)


# ── W1-01: the new FADS · INC-09.1 row changes the Epic and nothing else ─────────────────────────
SCAN_CASES = {  # case → (description, has a video attachment, Monitor)
    "complete": ("Đơn 000000000000000000000011 lỗi", True, "70480"),
    "asks_the_requester": ("Trả hàng lỗi", False, "70480"),
    "no_monitor": ("Đơn 000000000000000000000011 lỗi", True, None),
}


def _scan_golden(tmp_path: Path, case_id: str) -> Path:
    """One INC-09.1 ticket on the pack's own first W1-01 golden case."""
    head, base = (json.loads(x) for x in (GOLDEN_DIR / "wf_ams_w1_01.jsonl")
                  .read_text("utf-8").splitlines()[:2])
    head["golden_config"]["workflow_id"] = "wf_ams_w1_01.fptshop"
    description, video, monitor = SCAN_CASES[case_id]
    case = copy.deepcopy(base) | {"id": case_id, "tenant": "fptshop"}
    summary = "Hủy hợp đồng boltech thất bại khi trả hàng"
    case["trigger"]["inputs"]["ticket"].update(key="FADS-9101", summary=summary)
    record = case["mock"]["records"]["jira"][0]
    record["key"] = "FADS-9101"
    issue = record["outputs"]["jira_get_issue"]
    # #3260 R-15: the ticket is received in the real Jira Open status (ams_open_statuses)
    issue.update(key="FADS-9101", summary=summary, description=description, assignee=None,
                 status="0. OPEN",
                 attachments=[{"id": "9001", "filename": "loi.mp4", "mime_type": "video/mp4",
                               "size": 68}] if video else [])
    if monitor is None:
        issue.pop("monitor_name", None)
    case["expect"] = {"decisions": {"run.status": "succeeded"},
                      "evidence": [{"conclusion": "run.status", "tools": ["jira.jira_get_issue"]}]}
    golden = tmp_path / "scan.jsonl"
    golden.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in (head, case)), "utf-8")
    return golden


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    if "extract" in {op["kind"] for op in spec["operations"]}:
        return {"extraction": {"data": {f: None for f in EXTRACTION_FIELDS}}}
    return draft(vars_, step, spec)


# the Epic, the «no PL/Epic configured» note, the table / row the plan skill echoes, clocks
SCAN_NOISE = ("epic", "fields_note", "fields_cfg", "uc_fields", "uc_rows", "cfg",
              "_column_lineage", "_param_clock")


def _without_epic(value):
    """Everything a run produced, minus the Epic, the «no PL/Epic configured» note and clocks."""
    if isinstance(value, dict):
        return {k: _without_epic(v) for k, v in value.items()
                if k not in SCAN_NOISE}
    if isinstance(value, list):
        return [_without_epic(v) for v in value]
    return value


def _scan(tmp_path: Path, case_id: str, *, with_row: bool) -> dict:
    pack = load_pack(W1)
    if not with_row:
        table = next(t for t in pack["tables"] if t["name"] == "ams_use_case_fields")
        table["rows"] = [r for r in table["rows"] if r["use_case"] != "INC-09.1"]
    tmp_path.mkdir()
    _code, _scores, engine = run_golden(
        _scan_golden(tmp_path, case_id), tmp_path / "run", compile_workflows(pack, "fptshop"),
        tenant="fptshop", model=_model)
    result = json.loads((tmp_path / "run" / "results.jsonl").read_text("utf-8").splitlines()[0])
    runs = {s["compiled"].canonical: s["vars"] for s in engine._state.values()}
    ran = result.get("run") or {}  # a run parked on an unscripted card has no run record
    return {"vars": runs["wf_ams_w1_01"], "error": ran.get("error") or result.get("error"),
            "approvals": ran.get("approvals"), "mock": result.get("mock")}


@pytest.mark.parametrize("case_id", SCAN_CASES)
def test_w1_01_treats_an_inc_09_1_ticket_the_same_apart_from_the_epic(case_id, tmp_path):
    new = _scan(tmp_path / "with", case_id, with_row=True)
    old = _scan(tmp_path / "without", case_id, with_row=False)
    for key in ("vars", "error", "approvals", "mock"):
        assert json.dumps(_without_epic(new[key]), sort_keys=True, default=str) == json.dumps(
            _without_epic(old[key]), sort_keys=True, default=str), key
    # not vacuous: the ticket is INC-09.1's, the question is asked, and only the row has the Epic
    asked = (new["vars"].get("s05a_ask_text") or {}).get("ask_text") or json.dumps(
        new["vars"].get("s05a_ask_text"), ensure_ascii=False)
    if case_id == "asks_the_requester":
        assert "mã đơn hàng" in asked and not new["vars"]["s03r_required"].get("skipped")
    sent = new["vars"]["s07e_fields_handoff"]
    if case_id == "no_monitor":
        assert sent["inputs"]["epic"] == "FADS-27169"
        assert old["vars"]["s07e_fields_handoff"]["inputs"]["epic"] == ""
    else:
        # #2993 R-13: AMS Monitor + empty Assignee ⇒ s07e sends Assignee = Monitor;
        # the Epic still comes from the use case, not from this hand-off
        assert not sent.get("skipped") and sent["inputs"]["assignee"] == "70480"


def test_the_authoring_overlay_still_builds_what_the_pack_ships():
    """A rebuild from the overlay must not drop #3060: both workflows and both tables match."""
    from _pack_from_template_finish import _apply_steps

    draft_pack, overlay, built = (
        json.loads((PACKS / sub / f"{W4}.json").read_text(encoding="utf-8"))
        for sub in ("drafts", "authoring", "."))
    by_id = {wf["id"]: wf for wf in built["workflows"]}
    for wf in CASES:
        authored = overlay["workflows"][wf]
        steps = copy.deepcopy(next(w for w in draft_pack["workflows"] if w["id"] == wf)
                              ["definition"]["steps"])
        _apply_steps(steps, authored["steps"], wf)
        if authored.get("include_blocks"):  # #3334: the shared bot-comment block (ams_agent_comments)
            import _pack_from_template_blocks as BLOCKS

            host = {"definition": {"steps": steps, "inputs": by_id[wf]["definition"]["inputs"]}}
            BLOCKS.insert_blocks({"tables": [], "mcp_servers": []}, host, authored["include_blocks"], wf)
        assert steps == by_id[wf]["definition"]["steps"], wf
        assert authored["version"] == by_id[wf]["version"], wf
    tables = {t["name"]: t for t in built["tables"]}
    for entry in overlay["pack"]["tables"]:
        if entry["name"] in TABLES_3060:
            assert {k: tables[entry["name"]][k] for k in entry} == entry, entry["name"]
