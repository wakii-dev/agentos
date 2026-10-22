"""Recorded step list — noise hints + what a save may change (spec
teach-recorded-workflow-e2e R-3 / R-4 / D-4). Pure: no DB, no model.

| Test | Red when… |
|---|---|
| noise rules (5) | a D-4 rule is dropped or starts guessing without evidence |
| protected steps | a hint lands on the sign-in marker, the submit step or a bound step |
| delete + reorder renumbers and moves binds | binds keep pointing at old ``seq`` |
| deleting the submit step is refused | the R-13 commit point is re-guessed instead |
| a write without a submit point is refused | a write can be saved that never pauses |
| unknown / duplicate seq refused | the editor can invent steps |
| deleting a bound step is refused by name | a parameter silently loses its step |
"""
from __future__ import annotations

import pytest

from services.runtime.devices.step_noise import suggest_noise
from services.runtime.devices.step_recordings import (
    StepRecordingError, derive_effect, prepare_step_list, submit_point,
)

SEL_A = [{"strategy": "css", "value": "#a"}]
SEL_B = [{"strategy": "css", "value": "#b"}]
URL = "https://portal.example.test/report"


def _s(seq, action, **kw):
    return {"seq": seq, "action": action, **kw}


def test_repeated_scroll_hover_focus_hints_all_but_the_last():
    steps = [_s(1, "navigate", url=URL), _s(2, "hover", selectors=SEL_A),
             _s(3, "hover", selectors=SEL_B), _s(4, "hover", selectors=SEL_A),
             _s(5, "click", selectors=SEL_A, url=URL)]
    assert suggest_noise(steps) == [{"seq": 2, "reason": "repeated_passive"},
                                    {"seq": 3, "reason": "repeated_passive"}]


def test_a_double_recorded_click_is_hinted_once():
    steps = [_s(1, "click", selectors=SEL_A, url=URL), _s(2, "click", selectors=SEL_A, url=URL),
             _s(3, "click", selectors=SEL_B, url=URL)]
    assert suggest_noise(steps) == [{"seq": 2, "reason": "duplicate_click"}]


def test_a_click_without_effect_needs_the_recorders_evidence():
    steps = [_s(1, "click", selectors=SEL_A, url=URL, dom_changed=False),
             _s(2, "click", selectors=SEL_B, url=URL),
             _s(3, "click", selectors=SEL_A, url=URL, dom_changed=False),
             _s(4, "navigate", url=URL + "?p=2")]
    # 1: no DOM change, same URL next ⇒ hint · 2: no evidence ⇒ nothing guessed
    # 3: flagged but the URL changes at the next step ⇒ not noise
    assert suggest_noise(steps) == [{"seq": 1, "reason": "click_no_effect"}]


def test_steps_after_the_last_download_are_hinted_but_a_read_back_is_not():
    steps = [_s(1, "click", selectors=SEL_A, url=URL), _s(2, "download"),
             _s(3, "click", selectors=SEL_B, url=URL),
             _s(4, "read_text", selectors=SEL_A, result_field="so_hd")]
    assert suggest_noise(steps) == [{"seq": 3, "reason": "after_last_download"}]


def test_typed_then_cleared_hints_both_halves_unless_state_changed_between():
    steps = [_s(1, "input", selectors=SEL_A, value="abc"), _s(2, "input", selectors=SEL_A, value=""),
             _s(3, "input", selectors=SEL_B, value="x"), _s(4, "click", selectors=SEL_A, url=URL),
             _s(5, "input", selectors=SEL_B, value="")]
    assert suggest_noise(steps) == [{"seq": 1, "reason": "typed_then_cleared"},
                                    {"seq": 2, "reason": "typed_then_cleared"}]


def test_marker_submit_sensitive_and_bound_steps_are_never_hinted():
    steps = [_s(1, "download"), _s(2, "__login_phase_end"),
             _s(3, "click", selectors=SEL_A, submits=True),
             _s(4, "input", selectors=SEL_B, value="p", sensitive=True),
             _s(5, "input", selectors=SEL_B, value="d"), _s(6, "wait")]
    assert suggest_noise(steps, bound_seqs={5}) == [{"seq": 6, "reason": "after_last_download"}]


# ── save: delete / reorder / effect, validated against the edited version ────

FORM = [_s(1, "navigate", url=URL), _s(2, "input", selectors=SEL_A, value="a"),
        _s(3, "hover", selectors=SEL_B), _s(4, "click", selectors=SEL_B, submits=True),
        _s(5, "read_text", selectors=SEL_A, result_field="so")]
SCHEMA = {"schema_version": 2, "params": [
    {"key": "ma", "label": "Mã", "type": "text", "required": True, "mode": "runtime",
     "bind": {"step_seq": 2, "field": "value"}},
    {"key": "acct", "label": "TK", "type": "text", "required": True, "mode": "iterate",
     "check": {"step_seq": 5, "op": "equals"}}]}


def test_delete_and_reorder_renumber_and_move_every_bind():
    kept = [FORM[0], FORM[1], FORM[3], FORM[4]]  # drop the hover (seq 3)
    out = prepare_step_list(FORM, kept, config=SCHEMA, recording_id="rec_1")
    assert [s["seq"] for s in out["steps"]] == [1, 2, 3, 4]
    assert out["seq_map"] == {1: 1, 2: 2, 4: 3, 5: 4}
    by_key = {p["key"]: p for p in out["config"]["params"]}
    assert by_key["ma"]["bind"]["step_seq"] == 2
    assert by_key["acct"]["check"]["step_seq"] == 4
    assert out["submit_seq"] == 3  # recomputed on the NEW numbering


def test_deleting_the_submit_step_is_refused_by_name():
    with pytest.raises(StepRecordingError) as info:
        prepare_step_list(FORM, [FORM[0], FORM[1], FORM[4]], config=SCHEMA)
    assert info.value.reason == "recording_invalid"
    assert "Bước 4" in str(info.value) and "gửi" in str(info.value)


def test_a_read_recording_may_drop_its_last_click():
    read = [{**s, "effect": "read"} for s in FORM]
    out = prepare_step_list(read, [read[0], read[1], read[4]], config=SCHEMA)
    assert out["effect"] == "read" and out["submit_seq"] is None


def test_marking_a_step_write_keeps_the_effect_on_the_step():
    edited = [dict(s) for s in FORM]
    edited[3]["effect"] = "write"
    out = prepare_step_list(FORM, edited, config=[])
    assert out["effect"] == "write" and out["steps"][3]["effect"] == "write"
    assert derive_effect(FORM) is None  # unclassified = treated as write by R-13


def test_a_write_that_loses_its_submit_point_is_refused():
    only_fill = [_s(1, "navigate", url=URL, effect="write"), _s(2, "input", selectors=SEL_A,
                                                                 value="a", effect="write")]
    with pytest.raises(StepRecordingError, match="không còn bước gửi"):
        prepare_step_list(only_fill, only_fill, config=[])


@pytest.mark.parametrize("edited", [
    [FORM[0], {**FORM[1], "seq": 99}],     # a step the recording never had
    [FORM[0], FORM[0]],                     # the same step twice
    [],                                     # nothing left
])
def test_the_editor_cannot_invent_or_duplicate_steps(edited):
    with pytest.raises(StepRecordingError) as info:
        prepare_step_list(FORM, edited, config=[])
    assert info.value.reason == "recording_invalid"


def test_deleting_a_bound_step_is_refused_with_the_parameter_named():
    read = [{**s, "effect": "read"} for s in FORM]
    with pytest.raises(StepRecordingError) as info:
        prepare_step_list(read, [read[0], read[2], read[3], read[4]], config=SCHEMA)
    assert (info.value.key, info.value.field_reason) == ("ma", "bind")


def test_a_bad_effect_value_is_refused():
    with pytest.raises(StepRecordingError) as info:
        prepare_step_list(FORM, [{**FORM[0], "effect": "delete"}, *FORM[1:]], config=[])
    assert info.value.field_reason == "enum"


def test_submit_point_is_the_one_r13_algorithm():
    assert submit_point(FORM) == 4
    assert submit_point([_s(1, "navigate", url=URL)]) is None
