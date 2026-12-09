"""kb-v2-port T-11 — no ``answered`` KB turn is ever shown without a valid citation.

B, 2026-10-21: on the H100 model the share of answered turns carrying a citation fell
to 93 %. The guarantee is deterministic and sits on the ONE ``done`` door
(:func:`kb_answer_frames.emit_done`), so every tier (T1 FAQ, T2 composer, cache) is
covered: an answered verdict with zero well-formed citations becomes the standard
"không xác minh được" refusal (held, never silently passed) and is filed in the
unanswered backlog; it is never written to the answer cache either.

Each test is RED when the gate is removed from ``emit_done`` / ``cache_write``.
No DB, no model.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_cache as cache_mod
from services.runtime.ai import kb_answer_citations as gate
from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_answer_prompt as copy
from services.runtime.ai import kb_answer_stages as stages

T2_CITATION = {"chunk_id": 812, "document_id": 7, "title": "Quy chế nghỉ phép"}
T1_CITATION = {"chunk_id": None, "faq_id": 31, "document_id": 7, "title": "FAQ"}


class _Cursor:
    def __init__(self, sink):
        self._sink = sink

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._sink.append(sql)

    def fetchone(self):
        return {"id": 1}

    def fetchall(self):
        return []


class _Conn:
    def __init__(self):
        self.statements: list[str] = []

    def cursor(self):
        return _Cursor(self.statements)

    def commit(self):
        pass

    def rollback(self):
        pass


def _turn(conn=None):
    question = "nghỉ phép năm được mấy ngày"
    return SimpleNamespace(
        conn=conn or _Conn(), tenant_id="fptshop", user_sub="nv.a", turn_id="t-cite",
        conversation_id="c-cite", intent="policy_question", standalone_question="",
        search_question=question, clean_question=question, redacted_question=question,
        redacted_search_question=question,
        groups=[], roles=[], department_codes=[], elapsed=lambda: 0.01,
    )


@pytest.fixture(autouse=True)
def _no_side_effects(monkeypatch):
    written: list[dict] = []

    def insert_message(*_a, **kw):
        written.append(kw)
        return 1

    monkeypatch.setattr(frames.store, "insert_message", insert_message)
    monkeypatch.setattr(frames.kb_contact, "resolve_contact", lambda *a, **k: "")
    monkeypatch.setattr(frames.outcome_mod, "dimensions", lambda *a, **k: (None, []))
    return written


@pytest.mark.parametrize("citations", [
    [],
    None,
    [{"chunk_id": None, "document_id": 7}],          # neither chunk nor FAQ
    [{"chunk_id": 812}],                              # no document
    [{"chunk_id": "812", "document_id": "7"}],        # not ids
    [{"chunk_id": True, "document_id": 7}],           # a bool is not an id
])
@pytest.mark.parametrize("tier", [frames.TIER_COMPOSER, frames.TIER_FAQ, frames.TIER_CACHE])
def test_an_answered_turn_without_a_valid_citation_is_held(citations, tier):
    turn = _turn()
    frame = frames.emit_done(turn, reply="Anh chị được nghỉ 12 ngày.",
                             verdict=frames.VERDICT_ANSWERED, tier=tier,
                             citations=citations)
    data = frame["data"]
    assert data["verdict"] == frames.VERDICT_VERIFY_FAILED
    assert "12 ngày" not in data["reply"]
    assert copy.REFUSAL_VERIFY_FAILED[:40] in data["reply"]
    assert data["citations"] == []
    # Measurable, not silent: the held turn is filed like every verify failure.
    assert any("INSERT INTO kb_unanswered" in sql for sql in turn.conn.statements)


@pytest.mark.parametrize("citation", [T2_CITATION, T1_CITATION])
def test_an_answered_turn_with_a_valid_citation_is_shown(citation):
    frame = frames.emit_done(_turn(), reply="Anh chị được nghỉ 12 ngày.",
                             verdict=frames.VERDICT_ANSWERED, tier=frames.TIER_COMPOSER,
                             citations=[citation])
    assert frame["data"]["verdict"] == frames.VERDICT_ANSWERED
    assert frame["data"]["reply"] == "Anh chị được nghỉ 12 ngày."
    assert [c["document_id"] for c in frame["data"]["citations"]] == [7]


def test_a_malformed_entry_next_to_a_valid_one_is_dropped():
    frame = frames.emit_done(_turn(), reply="12 ngày.", verdict=frames.VERDICT_ANSWERED,
                             tier=frames.TIER_COMPOSER,
                             citations=[{"chunk_id": None, "document_id": 9}, T2_CITATION])
    assert frame["data"]["verdict"] == frames.VERDICT_ANSWERED
    assert frame["data"]["citations"] == [T2_CITATION]


def test_a_refusal_needs_no_citation():
    """The gate is about ANSWERS only — a refusal never cites."""
    frame = frames.emit_done(_turn(), reply="Chưa có tài liệu.",
                             verdict=frames.VERDICT_ABSTAINED, tier="T2_gate", citations=[])
    assert frame["data"]["verdict"] == frames.VERDICT_ABSTAINED


def test_the_composer_tier_holds_an_uncited_answer_end_to_end(monkeypatch):
    """Through ``kb_answer_stages.compose``: the composer RETURNED ``answered`` with an
    empty citation list (what the H100 regression looks like) ⇒ the done frame is the
    held refusal and nothing is cached."""
    cached: list[object] = []
    monkeypatch.setattr(stages.closure, "close", lambda conn, tenant, hits: hits)
    monkeypatch.setattr(cache_mod.ac, "put", lambda *a, **k: cached.append(k))

    def stream_compose(turn, hits, *, resolution, mock):
        yield {"event": "delta", "data": {"text": "Anh chị được nghỉ 12 ngày."}}
        return cache_mod.ComposeOutcome(
            cache_mod.ANSWERED, reply="Anh chị được nghỉ 12 ngày.",
            body="Anh chị được nghỉ 12 ngày.", citations=(), contact="")

    monkeypatch.setattr(stages.kb_answer_progressive, "stream_compose", stream_compose)
    frames_out = list(stages.compose(
        _turn(), [{"chunk_id": 812, "document_id": 7, "score": 0.9}],
        resolution=None, mock=False, cache_eligible=True))
    done = frames_out[-1]
    assert done["event"] == "done"
    assert done["data"]["verdict"] == frames.VERDICT_VERIFY_FAILED
    assert cached == []


def test_the_gate_reason_is_recorded():
    assert gate.REASON_NO_VALID_CITATION == "no_valid_citation"
    assert gate.valid_citations([T2_CITATION, {"document_id": 1}]) == [T2_CITATION]
