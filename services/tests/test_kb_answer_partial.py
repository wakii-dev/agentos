"""R-10 (spec ``kb-learning-loop`` T-8) — the composer's PARTIAL-answer contract.

The composer may answer the part the passages support and end with
``[[THIEU: <missing part>]]``. Code removes the marker before verification, proves
the phrase fact-free, and appends persona copy. Two lanes:

* pure — :mod:`kb_answer_partial` (parse, validate) and the prompt contract;
* PG cascade (``pg_conn``) — through ``run_kb_turn`` with the composer + guard
  doubled (no endpoint, no GPU), reusing ``test_kb_progressive``'s doubles.

Red-when-removed: drop ``partial_mod.body_of`` in ``kb_answer_progressive`` and the
gap marker is judged as an uncited sentence (``verify_failed``); drop
:func:`kb_answer_partial.valid_gap` and a phrase carrying a figure or a negation is
shown; drop the "no content sentence" check and a bare gap marker is ANSWERED.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_partial as partial
from services.runtime.ai import kb_answer_prompt as copy
from services.runtime.ai import kb_answer_stages
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_rewrite
from services.runtime.ai import kb_tone
from services.tests.test_kb_progressive import (
    QUESTION,
    PieceStreamLLM,
    SeqGuard,
    _conversation,
    _deltas,
    _done,
    _install_guard,
    _leave_fixture,
    _turn,
)

_Q = "lương ngày lễ của khối văn phòng và khối cửa hàng tính thế nào"


# ── pure: parse + validate ───────────────────────────────────────────────────


class TestGapMarker:

    def test_the_prompt_states_the_marker_the_parser_reads(self):
        assert copy.GAP_MARKER_FORMAT in copy.BASE_RULES
        assert partial.GAP_RE.search(copy.GAP_MARKER_FORMAT)

    def test_split_removes_the_marker_and_keeps_the_phrase(self):
        raw = "Khối cửa hàng được nhân 3 [c:1].\n[[THIEU: khối văn phòng]]"
        got = partial.split(raw, question=_Q)
        assert got.body == "Khối cửa hàng được nhân 3 [c:1]."
        assert got.gap == "khối văn phòng"
        assert "khối văn phòng" in got.gap_line()

    def test_a_full_answer_is_not_partial(self):
        got = partial.split("Khối cửa hàng được nhân 3 [c:1].", question=_Q)
        assert got.gap is None and got.gap_line() == ""

    def test_mid_stream_a_marker_still_arriving_is_held(self):
        assert partial.body_of("Câu một [c:1].\n[[THI", final=False) == "Câu một [c:1].\n"
        assert partial.body_of("Câu một [c:1].\n[[THIEU: khối văn phòng]", final=False) \
            == "Câu một [c:1].\n"
        assert partial.body_of("Câu một [c:1].\n[[THIEU: khối [c:1]", final=False) \
            == "Câu một [c:1].\n"

    @pytest.mark.parametrize("phrase", [
        "mức 200.000 cho khối văn phòng",      # a figure
        "khối văn phòng không được hưởng",     # a negation = a claim
        "khối văn phòng [c:1]",                # a marker
        "phụ cấp ăn trưa",                     # words the asker never used
        "«NAME_1»",                            # a redaction sentinel
        "",                                    # nothing
    ])
    def test_a_phrase_that_could_state_a_fact_is_not_shown(self, phrase):
        assert partial.valid_gap(phrase, _Q) is False
        got = partial.split(f"Khối cửa hàng được nhân 3 [c:1].\n[[THIEU: {phrase}]]",
                            question=_Q)
        assert got.gap == ""
        assert got.gap_line() == persona.PARTIAL_GAP_REPLY

    def test_two_markers_fall_back_to_the_generic_line(self):
        raw = "A [c:1].\n[[THIEU: khối văn phòng]]\n[[THIEU: khối cửa hàng]]"
        assert partial.split(raw, question=_Q).gap == ""

    def test_the_gap_copy_is_in_tims_voice(self):
        for line in (persona.PARTIAL_GAP_REPLY, persona.partial_gap_line("khối văn phòng")):
            assert kb_tone.lint(line) == []


# ── PG cascade: a partial answer ships; a bad one does not ───────────────────


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    monkeypatch.setattr(
        kb_answer_stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


def test_a_partial_answer_is_answered_with_the_gap_line(pg_conn, monkeypatch):
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}].\n",
        "[[THIEU: nghỉ phép hằng năm]]",
    ]).install(monkeypatch)
    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert persona.partial_gap_line("nghỉ phép hằng năm") in data["reply"]
    assert "THIEU" not in data["reply"] and "[[" not in data["reply"]
    assert all("THIEU" not in t and "[[" not in t for t in _deltas(events))
    assert "".join(_deltas(events)) == data["reply"]


def test_a_gap_marker_alone_is_still_a_no_answer(pg_conn, monkeypatch):
    _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM(["[[THIEU: nghỉ phép hằng năm]]"]).install(monkeypatch)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] != kb_answer.VERDICT_ANSWERED


def test_a_gap_marker_with_no_content_sentence_is_a_no_answer(pg_conn, monkeypatch):
    """A lone marker id verifies (no claim, nothing uncited) — it is not an answer."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([f"[c:{chunk}]\n", "[[THIEU: nghỉ phép hằng năm]]"]).install(monkeypatch)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] != kb_answer.VERDICT_ANSWERED


def test_a_cited_gap_marker_never_streams_as_text(pg_conn, monkeypatch):
    """A marker inside the gap line would make it "cited": it must still never ship."""
    from services.api.config import settings

    monkeypatch.setattr(settings, "stream_guard_batch_sentences", 1, raising=False)
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}].\n",
        f"[[THIEU: nghỉ phép hằng năm [c:{chunk}]]]\n",
        f"Nhân viên thử việc được 6 ngày phép [c:{chunk}].",
    ]).install(monkeypatch)
    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    assert all("THIEU" not in t and "[[" not in t for t in _deltas(events))
    assert "THIEU" not in _done(events)["reply"]


def test_an_ungrounded_figure_in_a_partial_answer_is_still_rejected(pg_conn, monkeypatch):
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 15 ngày phép mỗi năm [c:{chunk}].\n",
        "[[THIEU: nghỉ phép hằng năm]]",
    ]).install(monkeypatch)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] != kb_answer.VERDICT_ANSWERED
    assert "15 ngày" not in data["reply"]
