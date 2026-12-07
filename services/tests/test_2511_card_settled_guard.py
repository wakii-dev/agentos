"""#2511 (vận hành 26/11, WF-W1-01 phiếu «Chạy tiếp ticket … và chọn Monitor?») — the card's «Nếu duyệt,
hệ thống sẽ» listed the ask comment «nhờ anh/chị bổ sung/làm rõ: .» although its guard was already false
(nothing to ask) and the step was then skipped.

Red when reverted (``egress_candidates(..., drop_settled=True)`` / ``settled_false``):
  * a downstream write whose guard names only steps that ran before the card and reads False is left off;
  * kept: no guard, a guard that reads True, a guard naming a step BELOW the card or one that has not run,
    an unevaluable guard, and every row when the patch is off (an in-flight run replays as before).
Pure; the real W1-01 guard is read from the shipped pack.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_egress_bindings import (
    SETTLED_GUARD_PATCH,
    egress_candidates,
    settled_false,
)

W1 = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"


def _write(step_id: str, guard: str | None, depends_on: list[str]) -> dict:
    step = {"id": step_id, "activity": "mcp_call", "depends_on": depends_on,
            "inputs": {"server": "jira-write", "tool": "jira_add_comment", "compiled_effects": "write",
                       "arguments": {"issue_key": "TADS-1", "body": "x"}}}
    return {**step, "guard": guard} if guard is not None else step


def _steps(guard: str | None) -> list[dict]:
    return [{"id": "s_check"}, {"id": "s_later", "depends_on": ["appr"]},
            {"id": "appr", "type": "approval", "depends_on": ["s_check"]},
            _write("s_write", guard, ["appr", "s_check"])]


def _rows(guard, vars_, drop=True):
    return egress_candidates(_steps(guard), "appr", vars_, lambda a, v, fail_loud=True: a,
                             drop_settled=drop)


RAN = {"s_check": {"blocked": 0, "ask": ""}}


def test_a_write_whose_guard_is_already_false_is_left_off_the_card():
    assert _rows("s_check.blocked > 0", RAN) == []


@pytest.mark.parametrize(("guard", "vars_"), [
    (None, RAN),                                    # no guard
    ("s_check.blocked == 0", RAN),                  # reads True
    ("s_check.blocked > 0 or s_later.ok", RAN),     # names a step below the card
    ("s_check.blocked > 0", {}),                    # the step it names has not run
    ("s_check.blocked >>> 0", RAN),                 # unevaluable
])
def test_every_other_write_stays_on_the_card(guard, vars_):
    rows = _rows(guard, vars_)
    assert [r["step_id"] for r in rows] == ["s_write"]
    assert rows[0]["conditional"] is bool(guard)


def test_without_the_patch_the_card_is_unchanged():
    assert [r["step_id"] for r in _rows("s_check.blocked > 0", RAN, drop=False)] == ["s_write"]
    assert SETTLED_GUARD_PATCH == "approval-card-settled-guard-v1"


def test_the_w1_01_ask_comment_is_settled_false_when_nothing_is_asked():
    wf = next(w for w in json.loads(W1.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_01")
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    step = steps["s05_jira_add_comment"]
    vars_ = {"s03_evaluator": {"verdict": {"blocked": 0}},
             "s05a_ask_text": {"rows_derived": [{"posted_before": 0}]},
             "s07d_fields": {"rows_derived": [{"applies": 1, "monitor": ""}]},
             "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_inc_13_1"}]},
             "s01t_tracking": {"rows_derived": [{"skip": 0}]}}
    from services.runtime.tools.mcp_egress_bindings import _frozen

    frozen = _frozen(wf["definition"]["steps"], "s06m_chat_confirm_monitor")  # monitor / pl on the card
    assert not frozen & {"s03_evaluator", "s05a_ask_text", "s07d_fields", "s07b_route", "s01t_tracking"}
    assert settled_false(step, set(steps), {"s05_jira_add_comment", "s07c_action"}, vars_, frozen) is False
    asked = {**vars_, "s03_evaluator": {"verdict": {"blocked": 1}},
             "s07d_fields": {"rows_derived": [{"applies": 1, "monitor": "longlh75"}]}}
    assert settled_false(step, set(steps), {"s05_jira_add_comment"}, asked) is False


# ── review !836 P1: an input the approver may still change never settles a guard ──────────────

def _card(guard: str, editable: list[str]) -> list[dict]:
    return [{"id": "s_check"}, {"id": "s_reads", "inputs": {"rows": [{"g": "${group?}"}]}},
            {"id": "appr", "type": "approval", "depends_on": ["s_check", "s_reads"],
             "editable_inputs": editable},
            _write("s_write", guard, ["appr", "s_check"])]


@pytest.mark.parametrize(("guard", "vars_"), [
    ("s_check.blocked == 0 and group", {"s_check": {"blocked": 0}}),     # + a bare editable input
    ("s_reads.g == 'x'", {"s_reads": {"g": None}}),                       # a step the input re-runs
    ("s_check.blocked > 0 or s_later", {"s_check": {"blocked": 0}}),      # bare step below the card
])
def test_a_guard_the_approver_can_still_turn_true_stays_on_the_card(guard, vars_):
    steps = _card(guard, ["group"]) + [{"id": "s_later", "depends_on": ["appr"]}]
    rows = egress_candidates(steps, "appr", vars_, lambda a, v, fail_loud=True: a, drop_settled=True)
    assert [r["step_id"] for r in rows] == ["s_write"]

