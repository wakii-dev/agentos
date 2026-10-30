"""T-1 (spec ``kb-learning-loop``) — the KB cascade carries ONE structured ``TurnTrace``.

Two halves:

* **Pure** — :meth:`TurnTrace.to_dict` is redaction-safe by construction (ids, scores,
  enums, counts; never the question or passage text), the first stop wins, and the
  terminal frame's tier/verdict land on it.
* **Cascade on real PostgreSQL** (same harness as ``test_kb_answer_cascade``): a turn
  that stops at each stage yields the right ``stop`` stage + reason, and — the T-2
  contract — the trace is already complete when the refusal door writes the
  ``kb_unanswered`` row.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_stages
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_turn_outcome as outcome
from services.runtime.ai import kb_turn_trace as tt
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    LEAVE_DOC, VACCINE_DOC, ForbiddenLLM, ScriptedLLM, _chunk_with, _conversation, _done,
    _faq, _ingest, _intent_example, _no_ambient_mock, _no_rewrite, _scope, _turn,
)

TENANT = "long_chau"
PASSAGE = "Nhân viên được nghỉ 12 ngày phép mỗi năm."


# ── pure ─────────────────────────────────────────────────────────────────────


@dataclass
class _Decision:
    intent: str
    score: float = 0.9
    path: str = "knn"


@dataclass
class _Turn:
    turn_id: str = "kbt_unit"
    search_question: str = "Nguyễn Văn Tèo được nghỉ phép bao nhiêu ngày"
    standalone_question: str = ""


def _dump(trace: tt.TurnTrace) -> str:
    return json.dumps(trace.to_dict(), ensure_ascii=False)


def test_to_dict_never_carries_the_question_or_passage_text():
    turn = _Turn()
    trace = tt.trace_of(turn)
    trace.note_query(turn)
    # A recorder bug that copies prose into an enum slot must still not leak it.
    trace.note_intent(_Decision(intent=turn.search_question))
    trace.note_retrieval([{"chunk_id": 1, "document_id": 2, "score": 0.03, "text": PASSAGE,
                           "title": "Quy định nghỉ phép", "fts_rank": 1,
                           "semantic_rerank_score": 0.8}], top_n=5)
    trace.stop(tt.STAGE_ADMISSION, "Câu hỏi có văn bản thật")
    dumped = _dump(trace)
    for forbidden in (turn.search_question, "Nguyễn", "Tèo", PASSAGE, "12 ngày",
                      "Quy định", "văn bản"):
        assert forbidden not in dumped
    data = trace.to_dict()
    assert data["intent"]["intent"] == tt.DROPPED
    assert data["stop"]["reason"] == tt.DROPPED
    assert data["query"]["words"] == 9 and len(data["query"]["sha12"]) == 12
    assert data["retrieval"]["hits"][0] == {
        "chunk_id": 1, "document_id": 2, "section_id": None, "score": 0.03,
        "fts_rank": 1, "vector_rank": None, "vector_score": None, "lexical": True,
        "semantic": False, "reranked": True, "rerank_score": 0.8, "rerank_rank": None,
        "faq_pinned": False}
    assert data["backends"]["rerank"] == "applied"


def test_shape_has_every_section_and_is_json():
    data = json.loads(_dump(tt.TurnTrace(turn_id="t")))
    assert set(data) == {
        "v", "turn_id", "query", "stages", "timings_ms", "intent", "faq", "scope",
        "cache", "retrieval", "admission", "coverage", "scope_resolution", "evidence_gate",
        "clarify",
        "conflicts", "conflict_documents", "compose", "backends", "redaction", "stop"}
    assert data["v"] == tt.TRACE_VERSION


def test_first_stop_wins_and_finish_adds_tier_and_verdict():
    trace = tt.TurnTrace()
    trace.stop(tt.STAGE_SCOPE, "needs_scope")
    trace.stop(tt.STAGE_INFRA, "later")  # an inner door cannot rewrite where it ended
    trace.finish({"tier": "S_ask_limit", "verdict": "abstained"})
    assert trace.stopped == {"stage": tt.STAGE_SCOPE, "reason": "needs_scope",
                             "tier": "S_ask_limit", "verdict": "abstained"}


@pytest.mark.parametrize("tier,stage", [
    ("paused", tt.STAGE_KILL_SWITCH), ("G_input", tt.STAGE_GUARD), ("busy", tt.STAGE_INFRA)])
def test_a_door_outside_the_body_is_named_by_its_tier(tier, stage):
    trace = tt.TurnTrace()
    trace.finish({"tier": tier, "verdict": "x"})
    assert trace.stopped["stage"] == stage


def test_stage_records_order_and_time_and_redaction_counts_kinds():
    trace = tt.TurnTrace()
    with trace.stage(tt.STAGE_INTENT):
        pass
    with trace.stage(tt.STAGE_RETRIEVAL):
        pass
    assert trace.stages == [tt.STAGE_INTENT, tt.STAGE_RETRIEVAL]
    assert set(trace.timings_ms) == {tt.STAGE_INTENT, tt.STAGE_RETRIEVAL}
    trace.note_redaction("«NAME_1» và «NAME_2» gọi «PHONE_1»")
    assert trace.redaction == {"placeholders": 3, "kinds": ["NAME", "PHONE"]}


def test_coverage_counts_the_question_topic_words_in_the_pool_and_never_carries_one():
    from services.runtime.ai import kb_answer_evidence as ev

    question = "nghỉ phép hằng năm được bao nhiêu ngày"  # topic: nghi phep hang nam ngay
    admitted = [
        {"chunk_id": 1, "document_id": 7, "score": 0.05, "text": PASSAGE,
         "section_path": "Điều 5. Nghỉ phép hằng năm", "title": "Nghỉ phép"},
        {"chunk_id": 2, "document_id": 8, "score": 0.03, "text": "| Ca | Mức |\n| Đêm | 1 |",
         "section_path": "Phụ cấp", "title": "Phụ cấp"},
    ]
    other = {"chunk_id": 3, "document_id": 9, "score": 0.01, "text": "Ngày lễ", "title": "x"}
    cov = ev.coverage(question, admitted, [*admitted, other])
    assert cov == {"terms": 5, "topk": ev.COVERAGE_TOP_K, "topk_terms": 5, "topk_ratio": 1.0,
                   "best_ratio": 1.0, "pool_terms": 5, "pool_ratio": 1.0, "documents": 2,
                   "score_gap": 0.02, "top_table": False}
    low = ev.coverage(question, [admitted[1]], [admitted[1], other])
    assert (low["topk_terms"], low["pool_terms"], low["top_table"]) == (0, 1, True)
    assert ev.coverage("bao nhiêu?", [], [])["terms"] == 0  # question words only
    trace = tt.TurnTrace()
    trace.note_coverage({**cov, "words": ["nghi", "phep"], "terms_text": "nghỉ phép",
                         "best_ratio": "nghỉ phép",  # a recorder bug: words never get in
                         "unknown_count": 3})  # … nor a key outside COVERAGE_KEYS
    assert set(trace.coverage) == set(cov) - {"best_ratio"}
    dumped = _dump(trace)
    for forbidden in ("nghi", "phep", "nghỉ", "Nhân viên"):
        assert forbidden not in dumped


def test_trace_of_never_fails_on_a_frozen_stand_in():
    @dataclass(frozen=True)
    class Frozen:
        turn_id: str = "f"

    assert isinstance(tt.trace_of(Frozen()), tt.TurnTrace)


# ── cascade (PG) ─────────────────────────────────────────────────────────────


@pytest.fixture
def captured(monkeypatch):
    """The turn of each run + a snapshot of its trace AT the kb_unanswered write."""
    box: dict = {"turns": [], "at_backlog": []}
    real_tracing, real_log = tt.tracing, kbstore.log_unanswered

    def tracing(turn, frames):
        box["turns"].append(turn)
        return real_tracing(turn, frames)

    def log_unanswered(*args, **kwargs):
        box["at_backlog"].append(tt.trace_of(box["turns"][-1]).to_dict())
        return real_log(*args, **kwargs)

    monkeypatch.setattr(tt, "tracing", tracing)
    monkeypatch.setattr(kbstore, "log_unanswered", log_unanswered)
    return box


def _trace(box) -> dict:
    return tt.trace_of(box["turns"][-1]).to_dict()


def test_smalltalk_stops_at_the_closing_check(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    _intent_example(pg_conn, TENANT, "smalltalk", "xin chào bạn")
    data = _done(_turn(pg_conn, "xin chào bạn", conversation_id=_conversation(pg_conn)))
    stop = _trace(captured)["stop"]
    assert stop == {"stage": tt.STAGE_CLOSING, "reason": "smalltalk",
                    "tier": data["tier"], "verdict": data["verdict"]}


def test_out_of_scope_stops_at_intent(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    _intent_example(pg_conn, TENANT, "out_of_scope", "thời tiết hôm nay thế nào")
    _turn(pg_conn, "thời tiết hôm nay thế nào", conversation_id=_conversation(pg_conn))
    data = _trace(captured)
    assert data["stop"]["stage"] == tt.STAGE_INTENT
    assert data["stop"]["reason"] == kb_answer.REASON_OUT_OF_SCOPE
    assert data["intent"]["intent"] == "out_of_scope"


def test_no_hits_trace_is_complete_at_the_backlog_write(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    _scope(pg_conn, TENANT)
    question = "Nguyễn Văn Tèo được nghỉ bao nhiêu ngày?"
    _turn(pg_conn, question, conversation_id=_conversation(pg_conn))
    [at_write] = captured["at_backlog"]  # T-2 contract: trace ready when the row is written
    # An empty pool passes admission; the scope grouping finds no evidence.
    assert at_write["stop"]["stage"] == tt.STAGE_SCOPE_RESOLUTION
    assert at_write["stop"]["reason"] == kb_answer.REASON_NO_HITS
    assert at_write["scope_resolution"]["status"] == "no_evidence"
    assert at_write["redaction"]["placeholders"] >= 1
    assert "NAME" in at_write["redaction"]["kinds"]
    assert at_write["retrieval"]["count"] == 0
    dumped = json.dumps(at_write, ensure_ascii=False)
    assert "Nguyễn" not in dumped and "Tèo" not in dumped and question not in dumped


def test_weak_evidence_stops_at_the_gate_without_passage_text(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    monkeypatch.setattr(kb_answer, "min_rrf_score", lambda: 10.0)
    scope_id = _scope(pg_conn, TENANT)
    doc = _ingest(pg_conn, TENANT, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id])
    _turn(pg_conn, "nghỉ phép mấy ngày", conversation_id=_conversation(pg_conn))
    data = _trace(captured)
    assert data["stop"]["stage"] == tt.STAGE_EVIDENCE_GATE
    assert data["stop"]["reason"] == kb_answer.REASON_WEAK_EVIDENCE
    assert data["evidence_gate"]["heuristic_weak"] is True
    assert data["evidence_gate"]["min_rrf"] == 10.0
    assert {h["document_id"] for h in data["retrieval"]["hits"]} == {doc["document_id"]}
    assert data["admission"]["admitted"] >= 1
    assert data["scope_resolution"]["scope_id"] == scope_id
    assert data["clarify"]["kind"] == "topics"
    assert data["backends"]["rerank"] in ("applied", "not_applied", "skipped")
    for stage in (tt.STAGE_RETRIEVAL, tt.STAGE_ADMISSION, tt.STAGE_EVIDENCE_GATE):
        assert stage in data["stages"] and stage in data["timings_ms"]
    dumped = json.dumps(data, ensure_ascii=False)
    assert "12 ngày" not in dumped and "nghỉ phép" not in dumped


def test_faq_verbatim_stops_at_t1(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    scope_id = _scope(pg_conn, TENANT)
    doc = _ingest(pg_conn, TENANT, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id])
    question = "nghỉ phép hằng năm được bao nhiêu ngày"
    faq_id = _faq(pg_conn, TENANT, question=question, spans=[PASSAGE],
                  document_id=doc["document_id"], scope_ids=[scope_id])
    _turn(pg_conn, question, conversation_id=_conversation(pg_conn))
    data = _trace(captured)
    assert data["stop"]["stage"] == tt.STAGE_FAQ and data["stop"]["reason"] == "faq_verbatim"
    assert data["faq"]["hit_id"] == faq_id and data["faq"]["served"] is True
    assert data["faq"]["near_exact"] is True and data["faq"]["score"] >= data["faq"]["tau"]
    assert data["retrieval"] is None  # T1 ended the turn before retrieval


def test_two_scopes_stop_at_scope_resolution(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    all_lc = _scope(pg_conn, TENANT, None, label="Long Châu")
    vaccine = _scope(pg_conn, TENANT, "vaccine", label="Long Châu · Vaccine",
                     aliases=["vaccine"])
    _ingest(pg_conn, TENANT, LEAVE_DOC, title="Nghỉ phép chung", scope_ids=[all_lc])
    _ingest(pg_conn, TENANT, VACCINE_DOC, title="Nghỉ phép Vaccine", scope_ids=[vaccine])
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    data = _trace(captured)
    assert data["stop"]["stage"] == tt.STAGE_SCOPE_RESOLUTION
    assert data["stop"]["reason"] == "needs_scope"
    assert sorted(data["scope_resolution"]["options"]) == sorted([all_lc, vaccine])


def _t2(pg_conn):
    scope_id = _scope(pg_conn, TENANT)
    doc = _ingest(pg_conn, TENANT, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id])
    return doc, _chunk_with(pg_conn, doc["document_id"], "12 ngày")


def test_answered_turn_stops_at_compose(pg_conn, monkeypatch, captured):
    _doc, chunk = _t2(pg_conn)
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    data = _trace(captured)
    assert data["stop"] == {"stage": tt.STAGE_COMPOSE, "reason": "answered",
                            "tier": kb_answer.TIER_COMPOSER,
                            "verdict": kb_answer.VERDICT_ANSWERED}
    assert data["compose"] == {"outcome": "answered", "reason": None}
    assert data["conflicts"] == [] and "compose_stream" in data["timings_ms"]
    assert captured["at_backlog"] == []


def test_admission_records_evidence_coverage_counts(pg_conn, monkeypatch, captured):
    _doc, chunk = _t2(pg_conn)
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    cov = _trace(captured)["coverage"]
    assert cov["terms"] == 5 and cov["topk_terms"] == 5 and cov["best_ratio"] == 1.0
    assert cov["documents"] == 1 and cov["top_table"] is False
    assert "nghi" not in json.dumps(cov)


def test_verify_failed_stops_at_compose_with_the_verifier_reason(pg_conn, monkeypatch,
                                                                  captured):
    _t2(pg_conn)
    ScriptedLLM(["Bạn được nghỉ 99 ngày phép mỗi năm [c:999999]."]).install(monkeypatch)
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    [at_write] = captured["at_backlog"]
    assert at_write["stop"]["stage"] == tt.STAGE_COMPOSE
    assert at_write["compose"]["outcome"] == "verify_failed"
    assert at_write["stop"]["reason"] == at_write["compose"]["reason"] != "verify_failed"
    assert _trace(captured)["stop"]["verdict"] == kb_answer.VERDICT_VERIFY_FAILED


def test_open_conflict_stops_at_the_conflict_gate(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    doc, _chunk = _t2(pg_conn)
    monkeypatch.setattr(
        kb_answer.conflict_gate, "blocking_conflicts",
        lambda conn, tenant_id, **kw: [{"conflict_id": 77,
                                        "document_ids": [doc["document_id"]]}])
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    [at_write] = captured["at_backlog"]
    assert at_write["stop"]["stage"] == tt.STAGE_CONFLICT
    assert at_write["stop"]["reason"] == kb_answer.REASON_OPEN_CONFLICT
    assert at_write["conflicts"] == [77]


def test_a_failed_harness_leg_stops_at_infra(pg_conn, monkeypatch, captured):
    ForbiddenLLM().install(monkeypatch)
    _t2(pg_conn)

    def broken(turn, requested, *, top_n):
        raise outcome.InfraFailure(outcome.STAGE_EMBEDDING, "down")

    monkeypatch.setattr(kb_answer_stages, "retrieve", broken)
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    data = _trace(captured)
    assert data["stop"]["stage"] == tt.STAGE_INFRA
    assert data["stop"]["verdict"] == outcome.OUTCOME_INFRA_ERROR
    assert captured["at_backlog"] == []  # an outage is not a documentation gap
