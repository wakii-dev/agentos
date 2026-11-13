"""Read/write class of a device step (MCP R-13) — proposed by the composer, kept by a
step-list save (spec ``teach-recorded-workflow-e2e``; TD-0931, TD-0932).

* TD-0931: a download-only device step is PROPOSED ``read`` on its card (the person still
  confirms it on "Loại thao tác"); a recorded form submit is proposed ``write``.
* TD-0932: ``recording_lifecycle.save_step_list`` keeps the stored class when no kept step
  carries its own mark — deleting a noise step must not tighten ``read`` to write; a step
  that IS marked still decides; a ``write`` left without a commit point stays NULL.

Pure tests (the PG path of the save is ``test_teach_rec_steplist_api``). Red when the
``proposed_effect`` line / ``_keep_stored_effect`` is removed.
"""
from __future__ import annotations

from services.runtime.ai._device_source import (
    build_device_action_skill,
    build_device_skill,
    device_card_config,
)
from services.runtime.skills.recording_lifecycle import _keep_stored_effect


def test_a_download_is_proposed_read_and_a_form_submit_write():
    fetch, _ = build_device_skill(0, {"name": "Tải báo cáo", "kind": "device"})
    submit, _ = build_device_action_skill(0, {"name": "Nộp tờ khai",
                                              "access_method": "device_recording"})
    assert device_card_config(fetch)["proposed_effect"] == "read"
    assert device_card_config(submit)["proposed_effect"] == "write"
    assert device_card_config({"operations": [{"kind": "transform", "params": {}}]}) == {}


def _prepared(steps, effect, submit_seq):
    return {"steps": steps, "effect": effect, "submit_seq": submit_seq, "config": None,
            "seq_map": {}, "session_phase_end": None}


UNMARKED = [{"seq": 0, "action": "click"}, {"seq": 1, "action": "download"}]


def test_no_mark_keeps_the_stored_read_and_drops_the_commit_point():
    out = _keep_stored_effect({"effect": "read"}, _prepared(UNMARKED, None, 1))
    assert out["effect"] == "read" and out["submit_seq"] is None


def test_no_mark_keeps_a_stored_write_with_its_commit_point():
    out = _keep_stored_effect({"effect": "write"}, _prepared(UNMARKED, None, 1))
    assert out["effect"] == "write" and out["submit_seq"] == 1


def test_a_write_without_a_commit_point_stays_unclassified():
    out = _keep_stored_effect({"effect": "write"}, _prepared(UNMARKED, None, None))
    assert out["effect"] is None


def test_an_explicit_step_mark_still_decides():
    marked = [{**UNMARKED[0], "effect": "write"}, UNMARKED[1]]
    out = _keep_stored_effect({"effect": "read"}, _prepared(marked, "write", 0))
    assert out["effect"] == "write" and out["submit_seq"] == 0


def test_nothing_stored_and_nothing_marked_stays_null():
    assert _keep_stored_effect({"effect": None}, _prepared(UNMARKED, None, 1))["effect"] is None
