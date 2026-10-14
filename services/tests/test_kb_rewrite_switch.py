"""Deterministic "Còn <ngành khác> thì sao?" resolution (R-29/R-30, kb_rewrite_switch).

Pure functions — no DB, no model.
"""
from __future__ import annotations

from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai.kb_rewrite_switch import switch_unit_question
from services.runtime.ai.kb_scope import ScopeRow

SCOPES = [
    ScopeRow(1, "fptshop", "ict", "FPTShop · ICT", ("ICT",)),
    ScopeRow(2, "fptshop", "dien_may", "FPTShop · Điện máy", ("Điện máy", "dien may")),
]
HISTORY = [
    {"role": "user", "content": "Nhân viên ICT trực cuối tuần được nghỉ bù mấy ngày?"},
    {"role": "assistant", "content": "Nhân viên ICT trực cuối tuần được nghỉ bù 1 ngày."},
]


def test_switch_replaces_only_the_unit_span():
    out = switch_unit_question("Còn Điện máy thì sao?", HISTORY, SCOPES)
    assert out == "Nhân viên Điện máy trực cuối tuần được nghỉ bù mấy ngày?"


def test_switch_keeps_the_users_spelling_without_diacritics():
    out = switch_unit_question("con dien may thi sao", HISTORY, SCOPES)
    assert out == "Nhân viên dien may trực cuối tuần được nghỉ bù mấy ngày?"


def test_no_unit_named_is_not_a_switch():
    assert switch_unit_question("Vậy còn ngày lễ thì sao?", HISTORY, SCOPES) is None


def test_same_unit_is_not_a_switch():
    assert switch_unit_question("Còn ICT thì sao?", HISTORY, SCOPES) is None


def test_two_units_named_is_ambiguous():
    assert switch_unit_question("ICT và Điện máy thì sao?", HISTORY, SCOPES) is None


def test_base_turn_must_name_exactly_one_unit():
    history = [{"role": "user", "content": "Trực cuối tuần được nghỉ bù mấy ngày?"}]
    assert switch_unit_question("Còn Điện máy thì sao?", history, SCOPES) is None


def test_looks_back_past_a_follow_up_without_a_unit():
    history = HISTORY + [
        {"role": "user", "content": "Vậy có được trả lương không?"},
        {"role": "assistant", "content": "..."},
    ]
    out = switch_unit_question("Còn Điện máy thì sao?", history, SCOPES)
    assert out == "Nhân viên Điện máy trực cuối tuần được nghỉ bù mấy ngày?"


def test_mock_mode_resolves_a_switch_without_a_model(monkeypatch):
    def boom(**_):  # the model must not be called in mock mode
        raise AssertionError("model called")

    monkeypatch.setattr(rw, "_complete", boom)
    out = rw.rewrite_question(
        question="Còn Điện máy thì sao?", history=HISTORY, scopes=SCOPES,
        tenant_id="fptshop", conversation_id="kbc_t", turn_id="kbt_t", mock=True)
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.detail == (rw.DETAIL_UNIT_SWITCH,)
    assert "Điện máy" in out.question and "ICT" not in out.question


def test_unsure_model_falls_back_to_the_switch(monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: rw.NOT_SURE_TOKEN)
    out = rw.rewrite_question(
        question="Còn Điện máy thì sao?", history=HISTORY, scopes=SCOPES,
        tenant_id="fptshop", conversation_id="kbc_t", turn_id="kbt_t")
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.standalone_question == "Nhân viên Điện máy trực cuối tuần được nghỉ bù mấy ngày?"


def test_unsure_model_without_a_switch_still_asks_back(monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: rw.NOT_SURE_TOKEN)
    out = rw.rewrite_question(
        question="Thế còn cái kia?", history=HISTORY, scopes=SCOPES,
        tenant_id="fptshop", conversation_id="kbc_t", turn_id="kbt_t")
    assert out.needs_clarify


def test_bare_switch_does_not_call_the_model(monkeypatch):
    def boom(**_):
        raise AssertionError("model called for a bare unit switch")

    monkeypatch.setattr(rw, "_complete", boom)
    out = rw.rewrite_question(
        question="Còn Điện máy thì sao?", history=HISTORY, scopes=SCOPES,
        tenant_id="fptshop", conversation_id="kbc_t", turn_id="kbt_t")
    assert out.standalone_question == "Nhân viên Điện máy trực cuối tuần được nghỉ bù mấy ngày?"


def test_switch_works_with_label_only_scopes():
    """Real kind scopes: alias is the code 'dien_may', the name lives in the label."""
    scopes = [ScopeRow(2, "fptshop", "ict", "FPTShop · ICT", ("ict",)),
              ScopeRow(3, "fptshop", "dien_may", "FPTShop · Điện máy", ("dien_may",))]
    out = switch_unit_question("Còn Điện máy thì sao?", HISTORY, scopes)
    assert out == "Nhân viên Điện máy trực cuối tuần được nghỉ bù mấy ngày?"
