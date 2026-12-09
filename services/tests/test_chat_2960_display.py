"""#2960 — three leftovers of #2953 in the chat, on the SHIPPED packs (offline, no DB).

1. A degraded run that stopped for a business reason says so, also when one of its declared
   steps is a hand-off: a hand-off writes no ``run_steps`` row (``workflow.py`` ``handoff``
   branch), which ``recheck_offered`` read as «skipped» and added a cause the engine never had
   (run_9dbfe095c5d14f89: W1-02 ``s08k_reply_handoff``). A real stop that the person can fix
   still reads «dừng giữa chừng». Red when reverted: ``chat_run_followup._is_handoff`` /
   ``_handoff_ran`` (``test_..._hand_off_…``), ``chat_kinds._RUNS_SQL`` ``inputs_json``.
2. A table title carries no step number of the team's process sheet.
   Red when reverted: ``run_result_chat._STEP_*`` / ``_NUM_PAREN``.
3. The conversation title carries the ticket also when the key is ``ticket.key`` (W1-01 and the
   link pasted in chat). Red when reverted: ``kb_run_message`` ``ticket_key_of``.
"""
from __future__ import annotations

import json
import re

import pytest

from services.api import _kb_chat_viewer as viewer
from services.runtime import run_result_chat
from services.runtime.ai import chat_cards, chat_run_followup, kb_run_message, surface_cowork
from services.runtime.ai.chat_run_followup import recheck_offered
from services.runtime.intent import chat_kinds
from services.runtime.specs.run_terminal import degrade_causes, join_reasons
from services.runtime.workflow_versions import runtime_load
from services.tests.test_ams_w1_02_conclusion_approval import _guard, _run_vars, _wf
from services.tests.test_chat_2953_display import PACKS
from services.tests.test_chat_run_chain import USER, _Conn, _run, _Store


# ── 1. «Đã dừng giữa chừng» ───────────────────────────────────────────────────

MAP_SKIPPED = {"count": 1, "items": [None], "failed": 0, "report": [{"index": 0,
               "status": "skipped"}], "skipped": 1, "degraded": 0, "succeeded": 0}


def _w1_02_run():
    """The shape of run_9dbfe095c5d14f89 from the shipped W1-02: every step that ran has a
    row, a step skipped by its guard has a ``skipped`` record in the outputs, and the
    hand-off ``s08k_reply_handoff`` has NO row but its result in the outputs."""
    definition = _wf()["definition"]
    vars_ = _run_vars(pl_classify_only=True, reply_to_testing=True, reply_result="Không lỗi",
                      reply_cause="Đơn đúng", reply_text="Không lỗi\nĐơn đúng")
    outputs, rows = {}, []
    for step in definition["steps"]:
        sid, guard = step["id"], step.get("guard")
        if sid in vars_ and isinstance(vars_[sid], dict):
            result = vars_[sid]
        elif guard and _guard(guard, vars_) is not True:
            # an approval is skipped by its guard; a map step reports «skipped: 1» (real run)
            result = ({"skipped": True, "guard": guard} if sid.startswith("s05") else MAP_SKIPPED)
        else:
            result = {}
        vars_[sid] = outputs[sid] = result
        if sid == "s08k_reply_handoff":
            outputs[sid] = vars_[sid] = {"handoff": True, "run_id": "run_child", "reused": False}
        elif result.get("skipped") is True:
            rows.append({"step_id": sid, "status": "skipped", "outputs_json": result})
        else:
            rows.append({"step_id": sid, "status": "succeeded", "outputs_json": result})
    causes = degrade_causes(definition["steps"], outputs, vars_=vars_)
    run = {"status": "degraded", "error": join_reasons(causes), "inputs_json": {
        k: v for k, v in vars_.items() if k in ("issue_key", "monitor", "pl", "confirmed",
                                                "_handoff", "pl_classify_only",
                                                "reply_to_testing")}}
    return definition, run, rows, causes


def test_the_fixture_is_a_business_stop_of_the_shipped_w1_02():
    _definition, run, _rows, causes = _w1_02_run()
    assert causes and not any(flag for _text, flag in causes), causes
    assert run["error"]


def test_a_business_stop_of_w1_02_with_a_hand_off_step_is_not_midway():
    definition, run, rows, _causes = _w1_02_run()
    assert recheck_offered(definition, run, rows) is False


def test_without_the_hand_off_rule_the_same_run_reads_unknown(monkeypatch):
    """The proof the fixture reaches the fixed line: undo it and the answer flips."""
    definition, run, rows, _causes = _w1_02_run()
    monkeypatch.setattr(chat_run_followup, "_is_handoff", lambda step: False)
    assert recheck_offered(definition, run, rows) is True


def test_a_hand_off_whose_guard_is_false_still_counts_as_skipped():
    definition, run, rows, _causes = _w1_02_run()
    steps = [dict(s) for s in definition["steps"]]
    for step in steps:
        if step["id"] == "s08k_reply_handoff":
            step["guard"] = "false"
    # the engine would then add «Chưa chuyển phản hồi requester.» to the error
    reason = "Chưa chuyển phản hồi requester."
    skipped = {**run, "error": f"{run['error']} · {reason}"}
    assert recheck_offered({**definition, "steps": steps}, skipped, rows) is False
    assert recheck_offered({**definition, "steps": steps}, run, rows) is True  # mismatch ⇒ unknown


def test_a_real_stop_the_person_can_fix_keeps_the_plain_text():
    definition, run, rows, _causes = _w1_02_run()
    steps = [dict(s) for s in definition["steps"]]
    for step in steps:
        if step["id"] == "s07kc_jira_transition":
            declared = dict(step["degrade_when_skipped"])
            declared["cases"] = [{**c, "recheck": True} for c in declared["cases"]]
            step["degrade_when_skipped"] = declared
    changed = {**definition, "steps": steps}
    assert recheck_offered(changed, run, rows) is True


def test_a_guard_error_is_never_a_business_stop():
    definition, run, rows, _causes = _w1_02_run()
    # the engine's own sentence for a guard that broke (run_terminal._guard_error_cause)
    broken = {**run, "error": "bước 's07kc_jira_transition' không chạy vì điều kiện lỗi (boom)"}
    rows = [*rows, {"step_id": "s07kc_jira_transition", "status": "skipped",
                    "outputs_json": {"skipped": True, "guard_error": "boom"}}]
    assert recheck_offered(definition, broken, rows) is True


def test_the_transcript_card_of_that_run_says_business_stop(monkeypatch):
    definition, run, rows, _causes = _w1_02_run()

    class Store(_Store):
        def list_steps(self, run_id):
            return rows
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id="": (definition, "pinned"))
    stored = chat_cards.run_status(run_id="run_x", workflow_id="wf", phase="running")
    live = viewer._live_status(stored, Store({**run, "run_id": "run_x", "workflow_id": "wf"}))
    assert live["status_text"] == chat_cards.DEGRADED_HANDOFF_TEXT


def test_the_recent_runs_query_reads_what_the_recheck_needs():
    assert "r.inputs_json" in chat_kinds._RUNS_SQL


# ── 2. table titles ───────────────────────────────────────────────────────────

def _result_titles():
    out = {}
    for pack in sorted(PACKS.glob("*.json")):
        try:
            data = json.loads(pack.read_text("utf-8"))
        except ValueError:
            continue
        for wf in data.get("workflows", []) if isinstance(data, dict) else []:
            df = wf.get("definition") or {}
            titles = {s["id"]: str(s.get("title") or "") for s in df.get("steps", [])}
            rows = []
            for item in df.get("result_steps") or []:
                sid = item if isinstance(item, str) else item["step"]
                own = item.get("title") if isinstance(item, dict) else None
                rows.append(run_result_chat._chat_title(str(own or titles.get(sid, ""))))
            if rows:
                out[wf["id"]] = rows
    return out


def test_no_shipped_result_title_shows_a_step_number_in_chat():
    bad = {wid: [t for t in titles if re.search(r"Bước\s*\d", t)]
           for wid, titles in _result_titles().items()}
    assert not {k: v for k, v in bad.items() if v}


@pytest.mark.parametrize("wid", ["wf_ams_sr_22_1", "wf_ams_sr_22_2", "wf_ams_sr_23_2",
                                 "wf_ams_sr_13_1", "wf_ams_inc_26_1", "wf_ams_sr_01_1",
                                 "wf_ams_sr_01_2", "wf_ams_sr_09_1", "wf_ams_inc_18_1",
                                 "wf_ams_inc_12_1", "wf_ams_inc_08_1"])
def test_two_tables_of_one_use_case_keep_different_names(wid, monkeypatch):
    """Cutting the step number must not make two titles of a card equal (checked BEFORE the
    «(2)» suffix of ``_unique_titles``, which would hide it)."""
    after = _result_titles().get(wid, [])
    never = re.compile(r"(?!x)x")
    for name in ("_STEP_PAREN", "_STEP_LEAD", "_STEP_BARE", "_NUM_PAREN"):
        monkeypatch.setattr(run_result_chat, name, never)
    before = _result_titles().get(wid, [])
    assert after and len(set(after)) >= len(set(before)), (before, after)


@pytest.mark.parametrize(("title", "shown"), [
    ("Kết quả so trạng thái đơn RSA ↔ POS (Bước 4.1 + 4.3 + 4.6)",
     "Kết quả so trạng thái đơn RSA ↔ POS"),
    ("Kết luận từng đơn (Bước 5 PL / Bước 8) — mỗi đơn đúng một luật (3.1)",
     "Kết luận từng đơn — mỗi đơn đúng một luật"),
    ("Kiểm tra mục bắt buộc của Bước 4 trên ticket: mã LC (LP…)",
     "Kiểm tra mục bắt buộc trên ticket: mã LC (LP…)"),
    ("Bước 4.1: SĐT khách hàng có trên ticket chưa", "SĐT khách hàng có trên ticket chưa"),
    ("(Bước 5)", run_result_chat.GENERIC_TABLE_TITLE),
    ("Danh sách theo bước của đơn (2024)", "Danh sách theo bước của đơn (2024)"),  # no sheet number
])
def test_a_step_number_is_cut_from_a_table_title(title, shown):
    assert run_result_chat._chat_title(title) == shown


# ── 3. the conversation title ─────────────────────────────────────────────────

NAME = "WF-W1-01 - Tiếp nhận & phân loại ticket (bước 1–3)"


@pytest.fixture()
def seams(monkeypatch):
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: None)
    monkeypatch.setattr(surface_cowork, "workflow_context",
                        lambda conn, wf, tenant: {"name": NAME, "domain": "ams"})
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id="": ({"steps": [{"id": "s1"}]}, "live"))


@pytest.mark.parametrize(("inputs", "shown"), [
    ({"ticket": {"key": "FADS-53452", "summary": "x"}}, "FADS-53452 · Tiếp nhận & phân loại ticket"),
    ({"issue_key": "FADS-53452"}, "FADS-53452 · Tiếp nhận & phân loại ticket"),
    ({"ticket_key": "TADS-68578"}, "TADS-68578 · Tiếp nhận & phân loại ticket"),
    ({"ticket": {"summary": "no key"}}, "Tiếp nhận & phân loại ticket"),
    ({}, "Tiếp nhận & phân loại ticket"),
])
def test_the_conversation_title_names_the_ticket_whichever_input_carries_it(
        seams, inputs, shown):
    parent = _run("p", to={"h": "c"}, initiator=USER, workflow_name=NAME, inputs_json=inputs)
    child = _run("c", "failed", parent="p", workflow_name=NAME, error="Lỗi: Jira từ chối.")
    message = kb_run_message.message_for(_Conn(), _Store(parent, child), parent, turn_id="t1")
    assert message.title == shown
