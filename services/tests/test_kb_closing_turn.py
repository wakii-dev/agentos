"""A closing remark late in a thread ("cảm ơn nha") ends at T0, BEFORE the R-29 rewrite.

Golden run 2026-10-10: 360 of 5,075 turns were a thank-you at the end of a
multi-turn conversation that came back ``needs_clarify`` — the rewriter (correctly)
could not turn "cảm ơn" into a standalone policy question, so the user was asked to
restate their thanks. The fix runs the existing deterministic T0 kNN on the raw
message first; only the smalltalk label short-circuits, so real follow-ups keep the
rewrite path (pinned below).

Lane: ``pg_conn`` + mock embeddings — the mock embedder is a hash, so the intent
example and the question are the SAME string to guarantee the kNN hit.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_prompt as kbcopy
from services.runtime.ai import kb_persona
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import _embed_text
from services.tests.test_kb_conversation import (  # shared seeding, one source
    TENANT, ScriptedLLM, ScriptedRewrite, _answerable, _conversation, _done,
    _no_rewrite_call, _seed_turn, _turn,
)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


def _smalltalk_example(conn, text: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example (tenant_id, intent, text, embedding) "
            "VALUES (%s, 'smalltalk', %s, %s) ON CONFLICT DO NOTHING",
            (TENANT, text, json.dumps(_embed_text(text, kind="query"))))
    conn.commit()


def test_thanks_late_in_a_thread_is_smalltalk_not_a_rewrite_ask_back(pg_conn, monkeypatch):
    _answerable(pg_conn)
    _smalltalk_example(pg_conn, "cảm ơn nha")
    _no_rewrite_call(monkeypatch)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "a closing remark must not reach the composer"))
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    data = _done(_turn(pg_conn, "cảm ơn nha", conversation_id=cid))
    assert data["tier"] == kb_answer.TIER_SMALLTALK
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["reply"] != kbcopy.REWRITE_UNCLEAR_REPLY


def test_a_closing_thanks_is_answered_with_the_thanks_copy(pg_conn, monkeypatch):
    """The reply is the THANKS class, never the introduction (2026-10-13).

    The tier was already right — the turn ends at ``T0_smalltalk`` — but the words
    were the intro ("Hiii, Tím đây nè 💜 Tím là trợ lý…"), because
    ``kb_persona.smalltalk_reply`` had no thanks class. Red when that class is
    removed.
    """
    _answerable(pg_conn)
    _smalltalk_example(pg_conn, "cảm ơn nha")
    _no_rewrite_call(monkeypatch)
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    data = _done(_turn(pg_conn, "cảm ơn nha", conversation_id=cid))
    assert data["reply"] == kb_persona.SMALLTALK_THANKS_REPLY
    assert data["reply"] != kb_persona.SMALLTALK_REPLY


def test_a_thanks_on_the_FIRST_turn_also_ends_at_t0_with_the_thanks_copy(
        pg_conn, monkeypatch):
    """No thread-length condition: the T0 check runs on EVERY turn (R-29 ordering).

    ``_turn_body`` embeds the raw question and runs the deterministic T0 kNN
    before the rewrite unconditionally, so a conversation whose very first message
    is "cảm ơn nha" must behave exactly like a late one. Pinning it here stops a
    future "only check this late in a thread" optimisation from re-opening the
    hole from the other side.
    """
    _answerable(pg_conn)
    _smalltalk_example(pg_conn, "cảm ơn nha")
    _no_rewrite_call(monkeypatch)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "a closing remark must not reach the composer"))
    cid = _conversation(pg_conn)  # NO _seed_turn: this is the thread's first message

    data = _done(_turn(pg_conn, "cảm ơn nha", conversation_id=cid))
    assert data["tier"] == kb_answer.TIER_SMALLTALK
    assert data["reply"] == kb_persona.SMALLTALK_THANKS_REPLY


def test_a_real_follow_up_is_still_rewritten(pg_conn, monkeypatch):
    """R-29 unchanged: anything that is not smalltalk goes through the rewrite."""
    _scope_id, _doc, chunk = _answerable(pg_conn)
    _smalltalk_example(pg_conn, "cảm ơn nha")
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    rewrite = ScriptedRewrite(["nghỉ phép hằng năm được bao nhiêu ngày"]).install(monkeypatch)
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    events = _turn(pg_conn, "vậy còn phép năm thì sao", conversation_id=cid)
    assert len(rewrite.calls) == 1
    assert "rewrite" in [e["event"] for e in events]
    assert _done(events)["verdict"] == kb_answer.VERDICT_ANSWERED
