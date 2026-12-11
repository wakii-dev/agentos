"""#2373 — W1-02: after AMS attaches the Monitor on the card (lane ``fields_only``, the ticket had
no Monitor) the flow continues AT ONCE: ``s09_continue_w1_01`` hands to W1-01 again (no ~12 min wait
for the scanner). Offline, no DB: the pack's own guard/params through the #2226 test helpers.

Red when reverted: the step missing or unguarded (hands on a conclusion lane, a failed/rejected
write, a ticket that already had a Monitor, transition_only/assign_only), ``allow_reentry`` gone
from the step (the engine refuses W1-01 → W1-02 → W1-01 as a loop), the pinned skill without the
param, or the version/changelog not bumped.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import (
    KEY, MONITOR, _guard, _resolve, _run_vars, _steps, _wf,
)

SID = "s09_continue_w1_01"


def _vars(*, ticket_monitor: str = "", monitor_ok: bool = True, rejected: bool = False,
          written: int | None = 1, **inputs) -> dict:
    inputs = {"fields_only": True, "pl": "", **inputs}
    vars_ = _run_vars(ticket_monitor=ticket_monitor, **inputs)
    vars_["s02a_jira_get_issue"] = {**vars_["s02a_jira_get_issue"], "monitor_name": ticket_monitor,
                                    "updated": "2026-11-20T10:00:00.000+0700"}
    vars_["s02e_transform"] = {"rows_derived": [{"fields": {"customfield_11114": MONITOR},
                                                 "monitor_ok": monitor_ok}]}
    vars_["s05_approval"] = {"status": "rejected" if rejected else "approved"}
    if written is not None:
        vars_["s06c_jira_update_issue"] = {"succeeded": written, "failed": 0 if written else 1}
        vars_["s06hc_jira_update_issue"] = {"skipped": True}  # #2380: the chat lane's write
    return vars_


def _hands(**kw) -> bool | None:
    return _guard(_steps()[SID]["guard"], _vars(**kw))


def test_fields_only_with_the_monitor_written_hands_to_w1_01():
    assert _hands() is True


def test_a_conclusion_lane_never_hands():
    # an AMS Monitor already on the ticket + a hand-off with a conclusion ⇒ the conclusion card
    assert _hands(ticket_monitor=MONITOR, fields_only=False) is False
    assert _hands(ticket_monitor=MONITOR) is False


@pytest.mark.parametrize("kw", [
    {"written": None},                       # s06c skipped (nothing to write)
    {"written": 0},                          # s06c ran, no item succeeded (write failed)
    {"rejected": True, "written": None},     # card rejected
    {"monitor_ok": False},                   # no valid Monitor was part of the write
], ids=["write_skipped", "write_failed", "rejected", "no_monitor_in_write"])
def test_no_monitor_written_means_no_hand(kw):
    assert not _hands(**kw)


@pytest.mark.parametrize("kw", [{"transition_only": True}, {"assign_only": True},
                                {"fields_only": False}],
                         ids=["transition_only", "assign_only", "not_fields_only"])
def test_other_lanes_never_hand(kw):
    assert not _hands(**kw)


@pytest.mark.parametrize("had", ["abc12", "nhanvienmau01", MONITOR])
def test_a_ticket_that_already_had_a_monitor_never_hands(had):
    """The guard reads the Monitor BEFORE the write (s02a): the hand fires once, no ping-pong."""
    assert not _hands(ticket_monitor=had)


def test_the_step_is_one_explicit_reentry_into_w1_01_with_its_own_keys():
    from services.tests._pack_step_params import resolved_spec

    spec_params = resolved_spec(_steps()[SID])["operations"][0]["params"]
    assert _steps()[SID]["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.4.0"}
    assert spec_params["allow_reentry"] is True
    own = _steps()[SID]["params"]
    assert own["allow_reentry"] is True
    assert own["target_workflow"] == "wf_ams_w1_01" and own["allowed_targets"] == ["wf_ams_w1_01"]
    assert own["handoff_inputs"] == {"ticket": {"key": "${issue_key}"}}
    assert own["item_key"] == "${issue_key}:continue"
    assert "single_card" not in own and own["item_version"].startswith("${s02a_jira_get_issue.")
    assert _resolve(own["handoff_inputs"], _vars()) == {"ticket": {"key": KEY}}
    assert _steps()[SID]["depends_on"] == ["s07c_jira_transition", "s07hc_jira_transition"]  # #2380


def test_the_step_compiles_to_a_handoff_that_carries_allow_reentry():
    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.triggers.workflows import handoff_payload
    from services.tests._pack_step_params import resolved_spec

    step = _steps()[SID]
    compiled = compile_handoff_step({"id": SID, "type": "ai_generated",
                                     "config": {"skill_spec": resolved_spec(step)}})
    assert compiled["inputs"]["allow_reentry"] is True
    resolved = {"target_workflow": "wf_ams_w1_01", "inputs": {}, "item_key": f"{KEY}:continue",
                "allow_reentry": True}
    assert handoff_payload(compiled, resolved, run_id="run_x")["allow_reentry"] is True


def test_no_other_w1_02_step_reenters():
    others = [s["id"] for s in _wf()["definition"]["steps"]
              if (s.get("params") or {}).get("allow_reentry") and s["id"] != SID]
    assert others == []


def test_version_and_changelog():
    from services.tests.test_ams_w1_02_conclusion_approval import _pack

    assert _wf()["version"] == "1.69.0"  # #2934: W1-02 1.65.0 (câu mẫu AMS dòng 5/6); #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2310: W1-02 1.39.0
    assert any(c.startswith("#2373") and "s09_continue_w1_01" in c for c in _pack()["_comment"])
