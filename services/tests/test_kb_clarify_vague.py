"""R-11 (spec ``kb-learning-loop`` T-8) — a vague question asks WHICH policy.

RCA 2026-10-29 group D: a vague question ("ghi lại ở đâu") passed the evidence gate,
went to the composer and was refused. :func:`kb_clarify.vague_topics` reuses the #19
topic options (:func:`kb_clarify.topics` — one door, every topic-gate condition kept)
and asks back only when the question is short AND the evidence ties across documents.

Red-when-removed: drop the ``vague_topics`` call in ``kb_answer_evidence`` and
``test_the_cascade_asks_back_instead_of_composing`` answers; drop condition (a) or
(b) and the "clear winner" / "specific question" tests ask back.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_evidence
from services.runtime.ai import kb_answer_stages
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai import kb_rewrite
from services.tests.test_kb_progressive import (
    QUESTION,
    PieceStreamLLM,
    SeqGuard,
    _conversation,
    _done,
    _install_guard,
    _leave_fixture,
    _turn,
)


def _hit(document_id: int, *, score: float, title: str, text: str) -> dict:
    return {"document_id": document_id, "section_id": document_id * 10,
            "chunk_id": document_id * 100, "score": score, "title": title,
            "section_path": title, "text": text}


_VAGUE = "ghi lại ở đâu"
_TIED = [
    _hit(1, score=0.50, title="Quy trình bàn giao ca",
         text="Nhân viên ghi lại tình trạng tủ thuốc vào sổ bàn giao."),
    _hit(2, score=0.48, title="Quy trình nhập hàng",
         text="Thủ kho ghi lại số lượng hàng nhận vào phần mềm."),
]


class TestVagueTopics:

    def test_a_vague_question_over_tied_documents_asks_which_policy(self):
        options = clarify.vague_topics(_TIED, question=_VAGUE)
        assert clarify.may_ask(options)
        assert [o.label for o in clarify.real_options(options)] == [
            "Quy trình bàn giao ca", "Quy trình nhập hàng"]
        assert clarify.is_escape(options[-1].section_id)  # R-4 — never a dead end

    def test_the_options_are_the_topics_door_not_a_second_list(self):
        assert clarify.vague_topics(_TIED, question=_VAGUE) == clarify.topics(
            _TIED, question=_VAGUE)

    def test_a_clear_winner_is_answered(self):
        hits = [dict(_TIED[0]), dict(_TIED[1], score=0.30)]
        assert clarify.vague_topics(hits, question=_VAGUE) == ()

    def test_a_specific_question_is_answered(self):
        question = "ghi lại tình trạng tủ thuốc khi bàn giao ca ở đâu"
        assert len(clarify.topic_terms(question)) > clarify.VAGUE_MAX_TERMS
        assert clarify.vague_topics(_TIED, question=question) == ()

    def test_a_question_with_no_topic_word_never_asks(self):
        """The wave-1 topic gate is kept: nothing to check coverage against."""
        assert clarify.vague_topics(_TIED, question="ở đâu vậy") == ()

    def test_an_off_topic_document_is_never_a_choice(self):
        hits = [_TIED[0], _hit(3, score=0.49, title="Quy chế thưởng",
                                text="Thưởng quý theo doanh số.")]
        assert clarify.vague_topics(hits, question=_VAGUE) == ()

    def test_a_question_naming_one_document_is_answered(self):
        assert clarify.vague_topics(_TIED, question="ghi nhập ở đâu") == ()


# ── wiring: the cascade asks back at the branch point, before the composer ────


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.setattr(
        kb_answer_stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


def test_the_cascade_asks_back_instead_of_composing(pg_conn, monkeypatch):
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    llm = PieceStreamLLM([f"Nhân viên chính thức được nghỉ 12 ngày phép [c:{chunk}]."])
    llm.install(monkeypatch)
    options = (clarify.ClarifyOption(11, "Quy trình A", ""),
               clarify.ClarifyOption(12, "Quy trình B", ""), clarify.escape_option())
    monkeypatch.setattr(kb_answer_evidence.clarify, "vague_topics",
                        lambda hits, *, question: options)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY
    assert [o["label"] for o in data["clarify_options"]][:2] == ["Quy trình A", "Quy trình B"]
    assert llm.calls == []  # never composed


def test_no_vague_options_composes_as_before(pg_conn, monkeypatch):
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]
                   ).install(monkeypatch)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
