"""#2172 (spec ams-sr-13-1 R-1…R-9) — wf_ams_sr_13_1 2.0.0 «Kiểm tra SMS/ZNS/OTP» in the W2 pack.

The workflow is a hand-written fragment that REPLACES the draft workflow of the same id (the overlay holds the draft back
with ``deploy: false``): project scope from DATA, phone + date gate, window ±2h / whole day, ``list_messages`` 1.1.0, the
decision by message count, PL + assignee from ``ams_w2_conclusions``, the message list for WF-W1-04, a ticket note without
a phone number for WF-W1-02. The behaviour (windows, decisions, texts, hand-offs, PTT error) is scored by the golden
``wf_ams_sr_13_1.jsonl`` (``test_s3_w2_golden.py``); this file pins what a golden cannot see — the shape of the pack.

Offline: the checked-in pack + the generator, no DB.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_sr_13_1"
STEM = "ams-w2-order-payment-investigation"


def _pack() -> dict:
    return json.loads((PACKS / f"{STEM}.json").read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


# ------------------------------------------------------------------------------- the workflow (R-1…R-9)
def test_the_fragment_replaces_the_draft_workflow_and_equals_the_generator():
    from services.tests._dwf_finish_support import finished_text

    overlay = json.loads((PACKS / f"authoring/{STEM}.json").read_text("utf-8"))
    assert overlay["workflows"][WF] == {"deploy": False}  # the draft is held back ...
    assert "wf_ams_sr_13_1" in overlay["include_workflows"]  # ... and the fragment carries the body
    gen = next(w for w in json.loads(finished_text(STEM))["workflows"] if w["id"] == WF)
    assert json.dumps(_wf(), ensure_ascii=False, sort_keys=True) == json.dumps(gen, ensure_ascii=False, sort_keys=True)
    assert [w["id"] for w in _pack()["workflows"]].count(WF) == 1
    assert f"workflow:{WF}" in _pack()["intent_labels"]
    assert _wf()["version"] == "2.0.2"  # #2367 (code in name); #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)


def test_the_window_comes_from_the_list_messages_1_1_0_contract_and_the_old_skill_stays():
    steps = _steps()
    assert steps["s02_list_messages"]["skill_ref"] == {"skill_id": "mcp_ptt_notify_list_messages", "version": "1.1.0"}
    assert set(steps["s02_list_messages"]["params"]) == {"phone", "date_from", "date_to"}
    library = json.loads((PACKS / "library-ptt-notify.json").read_text("utf-8"))
    versions = {(s["skill_id"], s["version"]) for s in library.get("skills") or library.get("definitions", [])}
    assert {("mcp_ptt_notify_list_messages", "1.0.0"), ("mcp_ptt_notify_list_messages", "1.1.0")} <= versions
    for other in ("wf_ams_inc_10_1",):  # the other W2 user of the tool is untouched
        body = json.dumps(next(w for w in _pack()["workflows"] if w["id"] == other)["definition"])
        assert '"mcp_ptt_notify_list_messages"' in body and '"version": "1.0.0"' in body


def test_list_messages_1_1_0_keeps_the_1_0_0_contract_so_the_seed_accepts_it():
    """R-20: the seed refuses a new version whose I/O contract differs (major) — the EKS run
    of 2026-11-18 refused library-ptt-notify 1.1.0 when it renamed date_from/date_to.
    R-20: seed từ chối bản mới đổi hợp đồng I/O; 1.1.0 phải giữ hợp đồng của 1.0.0."""
    from services.runtime.skills.versioning import infer_bump

    library = json.loads((PACKS / "library-ptt-notify.json").read_text("utf-8"))
    by_version = {s["version"]: s["spec"] for s in library["skills"]
                  if s["skill_id"] == "mcp_ptt_notify_list_messages"}
    assert infer_bump(by_version["1.0.0"], by_version["1.1.0"]) != "major"


def test_the_inputs_phone_required_date_optional_time_hhmm_and_no_pl():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert inputs["customer_phone"]["required"] is True
    assert inputs["message_date"]["required"] is False and inputs["message_date"]["type"] == "date"
    time = inputs["message_time"]
    assert time["required"] is False and re.match(time["pattern"], "09:33") and not re.match(time["pattern"], "9h33")
    assert "pl" not in inputs  # the PL now comes from the conclusions table (R-8)


def test_scope_pl_and_assignee_are_data_not_code_in_the_steps():
    """R-1 / R-8: no project, PL or person in an expression — the table rows decide."""
    logic = []  # what DECIDES: expressions, guards, rule conditions (titles / reasons are wording)
    for step in _steps().values():
        logic += [d["expr"] for d in (step.get("params") or {}).get("derivations", [])]
        logic += [step.get("guard") or ""]
        logic += [json.dumps(r["conditions"]) for r in (step.get("params") or {}).get("rules", [])]
    body = " ".join(logic)
    assert "SR-13.1" in body  # the one literal: the use case's own id (the table key)
    for literal in ("TADS", "VADS", "FADS", "PL2.3", "VietHQ3"):
        assert literal not in body, literal
    rows = [r for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions" for r in t["rows"]
            if r["use_case"] == "SR-13.1"]
    assert {(r["project"], r["conclusion"], r["pl"], r["assignee"]) for r in rows} == {
        ("TADS", "not_sent", "PL2.3", "VietHQ3"), ("VADS", "not_sent", "PL2.3", "VietHQ3")}
    assert _steps()["s04_conclusion"]["inputs"]["reference"] == "${table.ams_w2_conclusions}"


def test_the_phone_reaches_only_the_ptt_call_never_a_derive_step_or_a_handoff():
    """A derive step echoes its input rows into the run record (PII); the golden's PII gate sees the output, this pins
    the cause."""
    for sid, step in _steps().items():
        body = json.dumps({k: v for k, v in step.items() if k != "title"}, ensure_ascii=False)
        assert ("customer_phone" in body) == (sid == "s02_list_messages"), sid


def test_the_two_hand_offs_carry_the_text_built_from_the_run_and_no_phone():
    steps = _steps()
    w104 = steps["s06a_handoff_requester"]["params"]
    assert w104["target_workflow"] == "wf_ams_w1_04" and w104["allowed_targets"] == ["wf_ams_w1_04"]
    assert w104["handoff_inputs"] == {"cause": "${s05_text.rows_derived.0.requester_cause}",
                                      "issue_key": "${issue_key}",
                                      "result": "${s05_text.rows_derived.0.requester_result}"}
    w102 = steps["s06b_handoff_project"]["params"]
    assert w102["target_workflow"] == "wf_ams_w1_02" and w102["allowed_targets"] == ["wf_ams_w1_02"]
    assert w102["handoff_inputs"] == {
        "assignee": "${s05_text.rows_derived.0.handoff_assignee?}", "issue_key": "${issue_key}",
        "issue_type": "${issue_type}", "pl": "${s05_text.rows_derived.0.handoff_pl?}", "project_key": "${project_key}",
        "ticket_note": "${s05_text.rows_derived.0.ticket_note}"}
    assert steps["s06a_handoff_requester"]["guard"] == "s04_conclusion.rows_mapped.0.check_id == 'system_sent'"
    assert steps["s06b_handoff_project"]["guard"] == "s04_conclusion.rows_mapped.0.check_id == 'not_sent'"


def _w1_workflow(wf_id: str) -> dict:
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def test_every_hand_off_key_is_a_declared_input_of_the_target_and_w1_04_gets_what_its_gate_asks():
    """Boundary (both sides): the keys the hand-offs pass vs the inputs W1-04 / W1-02 declare. W1-04's reply gate
    (``s01b_reply_check``) does not compose a reply without BOTH ``result`` and ``cause`` — a hand-off with ``result``
    alone is accepted by the hub and then silently produces no comment.
    Biên hai phía: khoá bàn giao ↔ đầu vào khai báo của W1-04 / W1-02; thiếu `cause` thì W1-04 không soạn comment."""
    steps = _steps()
    for sid, target in (("s06a_handoff_requester", "wf_ams_w1_04"), ("s06b_handoff_project", "wf_ams_w1_02")):
        declared = {i["name"] for i in _w1_workflow(target)["definition"]["inputs"]}
        passed = set(steps[sid]["params"]["handoff_inputs"])
        assert passed <= declared, (sid, passed - declared)
    gate = next(s for s in _w1_workflow("wf_ams_w1_04")["definition"]["steps"] if s["id"] == "s01b_reply_check")
    missing_expr = next(d["expr"] for d in gate["params"]["derivations"] if d["as"] == "missing")
    needed = {name for name in ("result", "cause") if f"col['{name}_text']" in missing_expr}
    assert needed == {"result", "cause"}  # the gate this pin is written against
    assert needed <= set(steps["s06a_handoff_requester"]["params"]["handoff_inputs"])


def test_the_tool_messages_are_required_so_a_missing_list_fails_loud_not_zero_messages():
    """G0 inv. 4: ``s02b`` must not read ``messages`` optionally (``?`` would turn a malformed answer into 0 messages
    = ``not_sent``). s02b only runs after s02 (guard), so the optional marker is never needed.
    G0 bất biến 4: không đọc `messages` tuỳ chọn, tránh đếm thành 0 tin ⇒ not_sent."""
    rows = _steps()["s02b_count"]["inputs"]["rows"][0]
    assert rows["messages"] == "${s02_list_messages.messages}"


def test_a_step_that_could_not_run_says_why_and_a_ptt_error_is_never_not_sent():
    """R-6: no ``degrade`` / soft path around the tool call — a PTT error fails the step (golden ptt_error_fails_loud)."""
    ptt = _steps()["s02_list_messages"]
    assert "continue_on_error" not in ptt and "on_error" not in ptt
    assert ptt["degrade_when_skipped"]["reason"]  # skipped (out of scope / no date) is visible, not silent


# ------------------------------------------------------------------------------- the golden (R-1…R-6)
def test_the_golden_covers_the_window_shapes_the_decisions_and_the_two_projects():
    rows = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]
    cases = {c["id"]: c for c in map(json.loads, rows)}
    assert set(cases) == {
        "with_time_window_several_messages", "date_only_whole_day_messages", "no_message_tads_route_project",
        "no_message_vads_window_crosses_midnight", "missing_date_ask_requester", "out_of_scope_project_stops",
        "ptt_error_fails_loud"}
    got = {cid: c["expect"]["decisions"] for cid, c in cases.items()}
    scope = "outputs.s00_scope.rows_derived.0."
    assert (got["with_time_window_several_messages"][scope + "window_from"],
            got["with_time_window_several_messages"][scope + "window_to"]) == ("2026-10-19T07:33:00", "2026-10-19T11:33:00")
    assert (got["date_only_whole_day_messages"][scope + "window_from"],
            got["date_only_whole_day_messages"][scope + "window_to"]) == ("2026-10-19T00:00:00", "2026-10-19T23:59:59")
    assert got["no_message_vads_window_crosses_midnight"][scope + "window_to"] == "2026-10-20T01:10:00"
    for cid in ("no_message_tads_route_project", "no_message_vads_window_crosses_midnight"):
        assert got[cid]["outputs.s05_text.rows_derived.0.handoff_pl"] == "PL2.3"
        assert got[cid]["outputs.s05_text.rows_derived.0.handoff_assignee"] == "VietHQ3"
    assert got["ptt_error_fails_loud"]["run.status"] == "failed"
    assert got["out_of_scope_project_stops"]["calls.ptt-notify.list_messages"] == 0


@pytest.mark.parametrize("name", [WF, f"{WF}_broken"])
def test_no_phone_number_in_the_golden_texts(name):
    """R-7: the comment texts the run builds carry no phone number (the trigger input is the only place)."""
    rows = (GOLDEN / f"{name}.jsonl").read_text("utf-8").splitlines()[1:]
    for row in rows:
        case = json.loads(row)
        assert "090****131" not in json.dumps(case["expect"], ensure_ascii=False)
