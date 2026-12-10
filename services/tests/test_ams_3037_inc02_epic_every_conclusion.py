"""#3037 (spec ams-inc-02-1-aegis AD-28) — INC-02.1 / INC-02.2 write the Epic on EVERY hand-off: a run
with no fault (config_ok), a ticket that must be asked for more, and a failed lookup now go through
WF-W1-02's «không lỗi» lane (``pl_classify_only`` + ``reply_only``), which hands the same reply on to
WF-W1-04.

Real packs through ``_golden_fake_engine``, offline, no DB. Red when reverted: the two hand-offs
point at WF-W1-04 again, so W1-02 never runs and no ``customfield_10101`` is written.
"""
from __future__ import annotations

import re

import pytest

from services.tests.test_ams_2321_inc021_monitor import _golden_runs
from services.tests.test_ams_2602_inc022_v130_chain import (
    _row0,
    _run_chain_from_inc022,
    run_w1_hops,
)

REPLY = ("reply_result", "reply_cause", "reply_action", "reply_greeting")
PL_FIELD, EPIC_FIELD = "customfield_10530", "customfield_10101"
ASKING = ("config_ok", "need_media", "need_input", "input_unresolved", "lookup_error")


def _inc021_hand_offs(tmp_path) -> dict[str, tuple[str, dict]]:
    """case id → (conclusion, the resolved non-error hand-off) of every INC-02.1 golden case."""
    out = {}
    for vars_, _steps, case in _golden_runs(tmp_path):
        sent = vars_.get("s08f_handoff") or {}
        if sent.get("target_workflow"):
            out[case["id"]] = (vars_["s08a_detect"]["decisions"][0]["check_id"], sent)
    return out


def _assert_written(res: dict, inputs: dict) -> None:
    """W1-02 writes the Epic and PL ICT2.1 as a classification (no team hand-over, no comment or
    transition); W1-04 posts the ONE comment, with the use case's own words, and leaves the
    status."""
    assert [t for _, t, _ in res["hop2_writes"] if t != "jira_add_attachment"] == [
        "jira_update_issue"]
    fields = res["hop2_writes"][-1][2]["fields"]
    assert fields[EPIC_FIELD] == inputs["epic"] and fields[PL_FIELD] == [{"id": "31017"}]  # ICT2.1
    run = _row0(res["hop2_vars"]["s00_run_inputs"])
    assert run["team_handover"] is False and run["confirmed_run"] is False
    assert res["hop2_handoff_w104"]["inputs"]["keep_status"] is True
    assert [t for _, t, _ in res["hop3_writes"]] == ["jira_add_comment"]
    body = res["hop3_writes"][0][2]["comment_body"]
    for key in ("reply_result", "reply_cause", "reply_action", "reply_greeting"):
        for line in str(inputs[key] or "").splitlines():
            assert line.strip() in body, (key, line)
    assert "[~reporter]" not in body
    if not inputs["reply_greeting"]:
        assert "Dear " not in body


def test_every_non_error_hand_off_of_inc_02_1_goes_to_w102_with_an_epic(tmp_path):
    sent = _inc021_hand_offs(tmp_path)
    assert {check for check, _ in sent.values()} == set(ASKING)
    for case_id, (check, handoff) in sent.items():
        inputs = handoff["inputs"]
        assert handoff["target_workflow"] == "wf_ams_w1_02", case_id
        assert inputs["epic"].startswith("FADS-"), case_id
        assert inputs["pl_classify_only"] and inputs["reply_only"], case_id
        assert inputs["pl"] == "ICT2.1", case_id
        # W1-02 only chains W1-04 (and stays silent itself) when both are non-empty
        assert inputs["reply_result"] and inputs["reply_cause"], (case_id, check)
        assert bool(inputs["reply_greeting"]) == (check != "lookup_error"), case_id


@pytest.mark.parametrize("conclusion", ASKING)
def test_inc_02_1_non_error_run_writes_the_epic_and_posts_one_comment(tmp_path, monkeypatch,
                                                                      conclusion):
    handoff = next(h for check, h in _inc021_hand_offs(tmp_path / "uc").values()
                   if check == conclusion
                   and (check == "lookup_error" or "[~" in h["inputs"]["reply_greeting"]))
    res = run_w1_hops(handoff, tmp_path, monkeypatch, tag=conclusion, tag_prefix="r1",
                      epic_field=True)
    _assert_written(res, handoff["inputs"])
    body = res["hop3_writes"][0][2]["comment_body"]
    if conclusion != "lookup_error":  # #3043: the ticket creator is tagged by username
        assert re.search(r"^Dear anh/chị \[~nv\.mau\d+\],", body, re.M), body


@pytest.mark.parametrize("case_id,conclusion", [
    ("inc022_need_input_no_ref", "need_input"),
    ("inc022_need_media_only_pdf", "need_media"),
    ("inc022_product_unresolved", "product_unresolved"),
    ("inc022_lookup_forbidden", "lookup_error"),
])
def test_inc_02_2_non_error_run_writes_the_epic_and_posts_one_comment(tmp_path, monkeypatch,
                                                                      case_id, conclusion):
    res = _run_chain_from_inc022(tmp_path, monkeypatch, inc_case_id=case_id, epic_field=True)
    assert res["check_id"] == conclusion
    inputs = res["hop1_handoff_w102"]["inputs"]
    assert inputs["epic"] == "FADS-4787" and inputs["pl"] == "ICT2.1"
    _assert_written(res, inputs)


def test_an_assigned_ticket_keeps_its_assignee_and_a_closed_one_is_not_assigned(tmp_path,
                                                                                 monkeypatch):
    for tag, status, assignee in (("kept", "0. OPEN", "70999"), ("moved", "3. Testing", None)):
        res = _run_chain_from_inc022(
            tmp_path, monkeypatch, inc_case_id="inc022_need_input_no_ref", tag_prefix=tag,
            jira_status=status, jira_assignee=assignee, epic_field=True)
        assert "assignee" not in res["hop2_writes"][-1][2]["fields"], tag


def test_a_failed_w102_field_write_fails_the_run_and_asks_nothing(tmp_path, monkeypatch,
                                                                   capsys):
    """The question to the requester now depends on W1-02's field write: it must fail loud."""
    res = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_need_input_no_ref",
        fail_w102_tool="jira_update_issue", epic_field=True)
    assert "no_error_conclusion_pl_classify_only_2515: ['awaiting_approval', 'failed']" in (
        capsys.readouterr().err)
    assert res["hop2_handoff_w104"] is None and res["hop3_writes"] == []


def test_inc_02_2_spec_unchecked_classifies_the_pl_and_keeps_its_one_comment(tmp_path, monkeypatch):
    res = _run_chain_from_inc022(tmp_path, monkeypatch, inc_case_id="inc022_spec_unchecked",
                                 epic_field=True)
    inputs = res["hop1_handoff_w102"]["inputs"]
    assert res["check_id"] == "spec_unchecked"
    assert (inputs["pl"], inputs["pl_classify_only"], inputs["reply_only"]) == ("ICT2.1", True, False)
    fields = next(a["fields"] for _, t, a in res["hop2_writes"] if t == "jira_update_issue")
    assert fields[PL_FIELD] == [{"id": "31017"}] and fields[EPIC_FIELD] == inputs["epic"]
    assert _row0(res["hop2_vars"]["s00_run_inputs"])["team_handover"] is False
    assert [t for _, t, _ in res["hop2_writes"] + res["hop3_writes"]].count("jira_add_comment") == 1
    assert res["hop2_handoff_w104"] is None
