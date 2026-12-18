"""#3059 (spec ams-inc-12-ams-feedback) — INC-12.1 … INC-12.4 write Epic FADS-20845 on EVERY
classified branch, not only ICT5: «thiếu thông tin» (need_code / need_info), «PIS không có giao dịch»
and «không khớp luật» now go through WF-W1-02's «không lỗi» lane (``pl_classify_only`` +
``reply_only``), which hands the SAME comment on to WF-W1-04 (the #3037 shape).

Real packs through ``_golden_fake_engine``, offline, no DB. Red when reverted: ``s06f_reply_handoff``
points at WF-W1-04 again, so W1-02 never runs and no ``customfield_10101`` is written.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc121_doubles import doubles as inc121_doubles
from services.tests._w3_inc122_doubles import doubles as inc122_doubles
from services.tests.test_ams_2602_inc022_v130_chain import (
    GOLDEN_W102,
    W1_COMPILED,
    _load_golden,
    _row0,
    _run_one,
    run_w1_hops,
    w1_model,
)

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W3 = "ams-w3-finance-reconciliation"
WF121, WF122 = "wf_ams_inc_12_1", "wf_ams_inc_12_2"
EPIC, EPIC_FIELD, PL_FIELD = "FADS-20845", "customfield_10101", "customfield_10530"
ASKING = {WF121: ("need_code", "need_info", "pis_not_found", "not_matched"),
          WF122: ("need_code", "need_info", "not_matched")}
DOUBLES = {WF121: inc121_doubles, WF122: inc122_doubles}
NO_MONITOR_CASE = "c121_no_monitor_missing_code_still_asks"


def _pack(rel: str = f"{W3}.json") -> dict:
    return json.loads((PACKS / rel).read_text(encoding="utf-8"))


def _records(value) -> list:
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict:
    """``{workflow: {case id: run}}`` of every golden case of both INC-12 workflows."""
    out = {}
    for wid, doubles in DOUBLES.items():
        golden = ROOT / "services/tests/fixtures/workflow_golden" / f"{wid}.jsonl"
        where = tmp_path_factory.mktemp(wid)
        with pytest.MonkeyPatch.context() as patch:
            run_golden(golden, where, compile_workflows(_pack(), "fptshop"), tenant="fptshop",
                       **doubles(patch))
        lines = (where / "results.jsonl").read_text(encoding="utf-8").splitlines()
        out[wid] = {r["id"]: r["run"] for r in map(json.loads, lines)}
    return out


def _conclusion(run: dict) -> dict:
    rows = _records(((run["outputs"] or {}).get("s06a_detect") or {}).get("decisions"))
    return rows[0] if rows else {}


def _sent(run: dict, step: str) -> dict:
    out = (run["outputs"] or {}).get(step) or {}
    return out if out.get("target_workflow") else {}


def _asking(runs: dict, wid: str) -> list[tuple[str, dict, dict]]:
    """(case id, conclusion row, resolved s06f hand-off) of every case that answers the requester."""
    return [(cid, _conclusion(run), _sent(run, "s06f_reply_handoff"))
            for cid, run in runs[wid].items()
            if _conclusion(run).get("check_id") in ASKING[wid]
            and _sent(run, "s06f_reply_handoff")]


@pytest.mark.parametrize("wid", [WF121, WF122])
def test_every_asking_branch_goes_to_w102_with_the_epic_and_the_same_comment(runs, wid):
    sent = _asking(runs, wid)
    assert {row["check_id"] for _, row, _ in sent} == set(ASKING[wid])
    use_cases = {"INC-12.1", "INC-12.3"} if wid == WF121 else {"INC-12.2", "INC-12.4"}
    assert {row["use_case"] for _, row, _ in sent} == use_cases
    for case_id, row, handoff in sent:
        inputs = handoff["inputs"]
        assert handoff["target_workflow"] == "wf_ams_w1_02", case_id
        assert inputs["epic"] == EPIC, (case_id, row["use_case"], row["check_id"])
        assert inputs["pl_classify_only"] is True and inputs["reply_only"] is True, case_id
        assert not inputs.get("pl") and not inputs.get("assignee_team"), case_id
        # W1-02 chains WF-W1-04 only when the answer is complete (reply_ready)
        assert inputs["reply_result"] and inputs["reply_cause"] and inputs["reply_text"], case_id
        ticket_text = runs[wid][case_id]["outputs"]["s06e_ticket_text"]["rows_derived"]
        assert inputs["reply_text"] == _records(ticket_text)[0]["reply_body"], case_id
        if row["check_id"] in ("need_code", "need_info"):
            assert "nhờ anh/chị bổ sung thông tin còn thiếu:\n- " in inputs["reply_text"], case_id


@pytest.mark.parametrize("wid", [WF121, WF122])
def test_ict5_hands_the_same_conclusion_as_before(runs, wid):
    seen = 0
    for case_id, run in runs[wid].items():
        if _conclusion(run).get("check_id") != "ict5":
            continue
        assert not _sent(run, "s06f_reply_handoff"), case_id
        handoff = _sent(run, "s06g_handoff")
        if not handoff:
            continue
        inputs, seen = handoff["inputs"], seen + 1
        assert handoff["target_workflow"] == "wf_ams_w1_02", case_id
        assert (inputs["epic"], inputs["pl"]) == (EPIC, "ICT5"), case_id
        assert not inputs.get("reply_only") and not inputs.get("pl_classify_only"), case_id
        assert "reply_text" not in inputs, case_id
    assert seen > 5


def test_every_inc_12_conclusion_row_carries_the_epic():
    for rel in (f"{W3}.json", f"authoring/{W3}.json"):
        doc = _pack(rel)
        tables = (doc.get("pack") or doc)["tables"]
        table = next(t for t in tables if t["name"] == "ams_w3_conclusions")
        rows = [r for r in table["rows"] if r["use_case"].startswith("INC-12.")]
        keys = {(r["use_case"], r["conclusion"]) for r in rows}
        for use_case in ("INC-12.1", "INC-12.2", "INC-12.3", "INC-12.4"):
            wid = WF121 if use_case in ("INC-12.1", "INC-12.3") else WF122
            assert {(use_case, c) for c in (*ASKING[wid], "ict5")} <= keys, (rel, use_case)
        assert all(r["epic"] == EPIC for r in rows), rel
        assert all(r["pl"] is None for r in rows if r["conclusion"] != "ict5"), rel


@pytest.mark.parametrize("wid,conclusion", [(w, c) for w, cs in ASKING.items() for c in cs])
def test_the_w1_chain_writes_the_epic_and_posts_the_one_comment(runs, tmp_path, monkeypatch,
                                                                 wid, conclusion):
    case_id, handoff = next((cid, h) for cid, row, h in _asking(runs, wid)
                            if row["check_id"] == conclusion and cid != NO_MONITOR_CASE)
    res = run_w1_hops(handoff, tmp_path, monkeypatch, tag=case_id, tag_prefix="r1",
                      epic_field=True)
    assert [t for _, t, _ in res["hop2_writes"]] == ["jira_update_issue"], case_id
    fields = res["hop2_writes"][0][2]["fields"]
    assert fields[EPIC_FIELD] == EPIC and PL_FIELD not in fields, case_id
    assert fields["assignee"] == {"name": "70480"}, case_id  # accepted side effect, as INC-02.x
    run = _row0(res["hop2_vars"]["s00_run_inputs"])
    assert run["team_handover"] is False and run["confirmed_run"] is False
    assert res["hop2_handoff_w104"]["inputs"]["keep_status"] is True
    assert [t for _, t, _ in res["hop3_writes"]] == ["jira_add_comment"], case_id
    assert res["hop3_writes"][0][2]["comment_body"] == handoff["inputs"]["reply_text"], case_id


def _w102_without_an_ams_monitor(handoff: dict, tmp_path, monkeypatch, *, monitor: str,
                                 approvals: list) -> tuple[list, dict]:
    header, case = _load_golden(GOLDEN_W102, "no_error_conclusion_pl_classify_only_2515",
                                workflow_id="wf_ams_w1_02.fptshop")
    inputs = handoff["inputs"]
    key = inputs["issue_key"]
    ticket = {"key": key, "summary": f"Ticket {key}", "status": "0. OPEN", "issuetype": "Incident",
              "created": "2026-12-11T09:00:00.000+0700", "updated": "2026-12-11T09:05:00.000+0700",
              "labels": [], "attachments": [],
              "comments": [], "assignee": None, "monitor_name": monitor,
              "monitor_email": f"{monitor}@mock.example" if monitor else ""}
    case["trigger"]["inputs"] = {**inputs, "_handoff": {
        "parent_run_id": "r3059", "parent_started_at": "2026-12-11T09:00:00+07:00"}}
    case["mock"]["records"] = {"jira": [{"key": key, "outputs": {
        "jira_get_issue": ticket,
        "jira_get_edit_fields": {"items": [{"id": EPIC_FIELD}]}}}]}
    case["approvals"] = approvals
    case["expect"]["decisions"] = {"writes_before_approval": 0}
    _, _, writes, vars_ = _run_one(W1_COMPILED, header, case, tmp_path, monkeypatch,
                                   tag=f"mon{len(approvals)}", model=w1_model)
    return writes, vars_


@pytest.mark.parametrize("monitor", ["", "99999"], ids=["no_monitor", "outside_ams"])
def test_without_an_ams_monitor_the_comment_waits_for_the_w102_card(runs, tmp_path, monkeypatch,
                                                                     monitor):
    """Accepted, as INC-02.x: no write and no WF-W1-04 until AMS decides the W1-02 card; once AMS
    picks a Monitor there, the Epic is written and the same comment goes on to WF-W1-04."""
    handoff = _sent(runs[WF121][NO_MONITOR_CASE], "s06f_reply_handoff")
    assert handoff["target_workflow"] == "wf_ams_w1_02" and handoff["inputs"]["epic"] == EPIC

    writes, vars_ = _w102_without_an_ams_monitor(handoff, tmp_path, monkeypatch, monitor=monitor,
                                                 approvals=[])
    assert writes == [] and "s05_approval" not in vars_ and "s08_reply_handoff" not in vars_
    assert _row0(vars_["s02h_ticket_state"])["conclusion_lane"] is False

    writes, vars_ = _w102_without_an_ams_monitor(
        handoff, tmp_path, monkeypatch, monitor=monitor,
        approvals=[{"step_id": "s05_approval", "decision": "approved", "as_user": "approver",
                    "amendments": {"monitor": "70480"}}])
    fields = next(a["fields"] for _, t, a in writes if t == "jira_update_issue")
    assert fields[EPIC_FIELD] == EPIC
    assert vars_["s08_reply_handoff"]["target_workflow"] == "wf_ams_w1_04.fptshop"
    assert vars_["s08_reply_handoff"]["inputs"]["reply_body"] == handoff["inputs"]["reply_text"]
