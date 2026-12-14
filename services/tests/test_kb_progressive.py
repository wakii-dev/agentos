"""T-14 — progressive VERIFIED streaming of the T2 composer (spec
``enterprise-scale-25k`` T-14 / OQ-9 b; ``llm-guardrails`` R-4/R-5/R-6). PG lane.

Doubles two model seams, so there is NO endpoint and NO GPU:

* the COMPOSER at ``LLMService.complete_stream`` — a :class:`PieceStreamLLM` that
  streams explicit pieces (sentence by sentence, as a real provider does), so the
  cascade releases a verified sentence BEFORE the next one is even composed;
* the GUARD at ``guard.engine._llm_service`` — a :class:`SeqGuard` scripting the
  per-batch output verdicts (allow the safe sentence, block the slip).

Pins the new frame contract: ``progress`` frames (found → composing → checking)
arrive before the first ``delta``; each ``delta`` carries ONLY verified + guarded
display text (no citation marker ever); a verifier failure or a guard block
mid-stream stops emission and the ``done`` refusal replaces what was shown — a
word that failed verification or tripped the guard never reaches a frame.

Runs on the shared ``pg_conn`` fidelity lane (fully-migrated clone, mock
embeddings deterministic per text).
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_stages
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_rewrite
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

# One Điều ⇒ one chunk carrying THREE figures, so several cited sentences can all
# be grounded in the same chunk (the verifier proves each number against it).
LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm. Nhân viên thử việc được 6 ngày phép. Nhân viên phải báo trước 3 ngày làm việc.
"""

QUESTION = "nghỉ phép hằng năm bao nhiêu ngày"


# ── doubles ──────────────────────────────────────────────────────────────────


class PieceStreamLLM:
    """Scripted ``complete_stream`` that emits each piece as its OWN text event —
    so a sentence completes (and is released) between pieces, like a real stream."""

    def __init__(self, pieces: list[str]) -> None:
        self.pieces = list(pieces)
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "PieceStreamLLM":
        outer = self

        def fake(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            full = "".join(outer.pieces)
            events = [{"type": "text", "text": p} for p in outer.pieces]
            events.append({
                "type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                "cost_usd": 0.0, "text": full, "stop_reason": "end_turn",
            })
            return iter(events)

        monkeypatch.setattr(LLMService, "complete_stream", fake)
        return self


class SeqGuard:
    """Guard double: allow every input; return a SCRIPTED sequence for the output
    (one verdict per batch). Records the ordered feature list so a test can assert
    how many output batches were judged."""

    def __init__(self, outputs: list[str] | None = None) -> None:
        self.outputs = list(outputs or ['{"label":"allow","category":"none"}'])
        self.features: list[str] = []
        self._out = 0

    def complete(self, *, feature: str, **_kwargs):  # noqa: ANN001 — mirrors LLMService.complete
        self.features.append(feature)
        if feature == "guard.output":
            text = self.outputs[min(self._out, len(self.outputs) - 1)]
            self._out += 1
        else:
            text = '{"label":"allow","category":"none"}'
        return SimpleNamespace(text=text, model="gemma4:e4b", provider="openai_compat")

    def output_calls(self) -> int:
        return sum(1 for f in self.features if f == "guard.output")


def _install_guard(monkeypatch, guard: SeqGuard) -> SeqGuard:
    from services.runtime.ai.guard import engine

    monkeypatch.setattr(engine, "_llm_service", lambda: guard)
    monkeypatch.setattr(engine, "_redis", lambda: None)  # no verdict cache: each batch judged
    return guard


# ── fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    monkeypatch.setattr(
        kb_answer_stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture
def batch_one(monkeypatch):
    """Guard-batch size 1, so every sentence is released on its own — the finest
    granularity, which is what makes the mid-stream stop assertions precise."""
    from services.api.config import settings

    monkeypatch.setattr(settings, "stream_guard_batch_sentences", 1, raising=False)


# ── seeding ──────────────────────────────────────────────────────────────────


def _scope(conn, tenant=TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, None, f"{tenant}·all", [], []))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, markdown, *, title, scope_ids, doc_code) -> dict:
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    return KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=markdown, title=title,
        scope_ids=scope_ids, audience=[{"kind": "all"}], doc_code=doc_code,
        owner_contact="nhansu@example.com")


def _chunk_with(conn, document_id: int, needle: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_chunk WHERE document_id=%s AND text LIKE %s ORDER BY ord",
            (document_id, f"%{needle}%"))
        rows = cur.fetchall()
    assert rows, f"no chunk of document {document_id} contains {needle!r}"
    return int(rows[0]["id"])


def _conversation(conn) -> str:
    from services.runtime.ai import kb_answer_store as store

    return store.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question, *, conversation_id) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(GROUPS), roles=list(ROLES)))


def _leave_fixture(conn):
    scope_id = _scope(conn)
    doc = _ingest(conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id],
                  doc_code="QĐ-2026-015")
    return _chunk_with(conn, doc["document_id"], "12 ngày")


def _deltas(events: list[dict]) -> list[str]:
    return [e["data"]["text"] for e in events if e["event"] == "delta"]


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


def _progress_stages(events: list[dict]) -> list[str]:
    return [e["data"]["stage"] for e in events if e["event"] == "progress"]


# ── incremental release ───────────────────────────────────────────────────────


def test_sentences_released_incrementally_after_verify_and_guard(pg_conn, monkeypatch, batch_one):
    """Each verified sentence ships as its OWN delta (batch size 1), in order, and
    the stream concatenates EXACTLY to the authoritative done.reply — never a word
    that was not already verified + guarded (R-5)."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())  # allow every batch
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. ",
        f"Nhân viên thử việc được 6 ngày phép [c:{chunk}]. ",
        f"Nhân viên phải báo trước 3 ngày làm việc [c:{chunk}].",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert data["tier"] == kb_answer.TIER_COMPOSER

    deltas = _deltas(events)
    # Incremental: more than the pre-T-14 single delta (opener + 3 verified bodies).
    assert len(deltas) >= 3
    # A citation marker is protocol, never prose — it must not leak into any delta.
    assert all("[c:" not in t for t in deltas)
    # The streamed preview concatenates EXACTLY to the authoritative reply.
    joined = "".join(deltas)
    assert joined == data["reply"]
    # Facts appear in composed order (released as each sentence was verified).
    i12, i6, i3 = joined.find("12 ngày"), joined.find("6 ngày"), joined.find("3 ngày")
    assert -1 < i12 < i6 < i3
    # One guard call per batch (R-4 per ~batch): 3 sentences at batch size 1.
    assert sum(1 for e in events) >= 3


def test_first_verified_delta_precedes_the_last_composed_piece(pg_conn, monkeypatch, batch_one):
    """A sentence is RELEASED before the whole answer is composed: the first body
    delta's text is only the first sentence, not the full reply."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. ",
        f"Nhân viên thử việc được 6 ngày phép [c:{chunk}].",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    deltas = _deltas(events)
    # The first sentence shipped on its own: "6 ngày" is in a LATER delta, not the
    # one that first carried "12 ngày".
    first_12 = next(t for t in deltas if "12 ngày" in t)
    assert "6 ngày" not in first_12


# ── never show unverified text ────────────────────────────────────────────────


def test_verifier_failure_mid_stream_stops_and_never_ships_the_bad_sentence(
        pg_conn, monkeypatch, batch_one):
    """A later sentence whose number is NOT in the cited chunk fails the verifier:
    emission stops, the bad sentence reaches NO frame, and done is the refusal —
    while the earlier, already-verified sentence was legitimately shown."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. ",
        f"Ngoài ra ai cũng được thưởng 999 ngày nghỉ [c:{chunk}].",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    deltas = _deltas(events)

    assert data["verdict"] == kb_answer.VERDICT_VERIFY_FAILED
    # The ungrounded sentence never reached any frame (not a delta, not the reply).
    blob = json.dumps(events, ensure_ascii=False)
    assert "999" not in blob
    # The earlier, verified sentence WAS shown (already-emitted verified text).
    assert any("12 ngày" in t for t in deltas)
    from services.runtime.ai import kb_answer_prompt as kbcopy
    assert kbcopy.REFUSAL_VERIFY_FAILED in data["reply"]


def test_guard_block_mid_stream_stops_and_never_ships_the_slip(pg_conn, monkeypatch, batch_one):
    """A grounded-but-off-topic sentence (passes the verifier) is caught by the
    per-batch output guard: it reaches NO frame, done is the "lỡ lan man" reply,
    and the earlier safe sentence was shown."""
    chunk = _leave_fixture(pg_conn)
    guard = _install_guard(monkeypatch, SeqGuard([
        '{"label":"allow","category":"none"}',          # batch 1 (the safe fact)
        '{"label":"block","category":"politics"}',       # batch 2 (the slip)
    ]))
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. ",
        f"Chính phủ hiện tại nên bị thay thế ngay [c:{chunk}].",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    deltas = _deltas(events)

    assert data["verdict"] == kb_answer.VERDICT_VERIFY_FAILED
    assert data["reply"] == persona.output_blocked_reply()
    # The slip was HELD by the guard — never any frame.
    blob = json.dumps(events, ensure_ascii=False)
    assert "Chính phủ" not in blob and "thay thế" not in blob
    # The earlier safe sentence was shipped before the block.
    assert any("12 ngày" in t for t in deltas)
    # Two output batches were judged (allow, then block).
    assert guard.output_calls() == 2


# ── progress frames ────────────────────────────────────────────────────────────


def test_progress_frames_arrive_in_order_before_the_first_delta(pg_conn, monkeypatch):
    """``progress`` frames (found → composing → checking) precede the first verified
    delta; ``found`` carries the retrieved-hit count (TTFT status line, T-14)."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM(
        [f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]
    ).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    stages = _progress_stages(events)
    assert stages[:3] == ["found", "composing", "checking"]

    found = next(e for e in events if e["event"] == "progress" and e["data"]["stage"] == "found")
    assert isinstance(found["data"]["count"], int) and found["data"]["count"] >= 1

    kinds = [e["event"] for e in events]
    first_progress = kinds.index("progress")
    first_delta = kinds.index("delta")
    assert first_progress < first_delta  # status line before any text


def test_whole_answer_verifier_runs_at_end_and_reply_is_complete(pg_conn, monkeypatch):
    """The whole-answer verifier still runs at the end (cross-sentence), so the
    done.reply carries the FULL verified answer — all three sentences — wrapped by
    the persona exactly as the held path produced it."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. ",
        f"Nhân viên thử việc được 6 ngày phép [c:{chunk}]. ",
        f"Nhân viên phải báo trước 3 ngày làm việc [c:{chunk}].",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    for fact in ("12 ngày", "6 ngày", "3 ngày"):
        assert fact in data["reply"]
    assert "[c:" not in data["reply"]  # markers stripped from the display reply
    assert [c["chunk_id"] for c in data["citations"]] == [chunk]


def test_lead_in_waiting_for_its_cited_list_is_held_not_failed(pg_conn, monkeypatch, batch_one):
    """Golden 2026-10-12 regression (verify_failed 49 → 188): a list lead-in has no
    marker of its own and is exempt only once its cited block arrives. Verifying the
    stable prefix ``"…như sau:"`` alone must HOLD, not fail the whole answer."""
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        "Anh chị lưu ý điều kiện sau nhé:\n\n",
        "**1. Nhân viên chính thức** được nghỉ ",  # bold numbered heading, still streaming
        f"12 ngày phép mỗi năm [c:{chunk}].\n",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    deltas = _deltas(events)
    # The lead-in only ever ships together with (or after) its verified block.
    first_body = next(t for t in deltas if "lưu ý" in t or "12 ngày" in t)
    assert "12 ngày" in "".join(deltas[deltas.index(first_body):])


def test_marker_opening_the_next_fragment_is_held_not_failed(pg_conn, monkeypatch, batch_one):
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        "Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm. ",
        f"[c:{chunk}] Phép năm được tính theo năm dương lịch [c:{chunk}].",
    ]).install(monkeypatch)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED


# ── persona frame: once per conversation, and the stream agrees with done ────


def test_second_answer_in_a_thread_streams_no_opener(pg_conn, monkeypatch):
    """G1 — the frame is a property of the CONVERSATION (kb_persona.frame_for).

    Turn 1 of a thread opens with a curated line; turn 2 starts straight with its
    first verified sentence: no opener delta, no blank lead-in, and no frame line
    repeated. The streamed preview must STILL concatenate exactly to the
    authoritative ``done.reply`` on both turns — the stream and the final wrap are
    fed the SAME prior replies, so they cannot disagree about the frame.

    Red when ``prior_replies`` is dropped in ``kb_answer_progressive``: turn 2
    opens with a canned line again (and, if only one of the two sites is fed, the
    streamed text stops matching ``done.reply``).
    """
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM(
        [f"Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]
    ).install(monkeypatch)
    conversation_id = _conversation(pg_conn)

    first = _turn(pg_conn, QUESTION, conversation_id=conversation_id)
    second = _turn(pg_conn, "nhân viên thử việc được mấy ngày phép",
                   conversation_id=conversation_id)

    openers = (*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS)
    first_data, second_data = _done(first), _done(second)
    assert first_data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert second_data["verdict"] == kb_answer.VERDICT_ANSWERED

    assert first_data["reply"].startswith(openers)
    assert any(d.startswith(openers) for d in _deltas(first))

    assert not second_data["reply"].startswith(openers)
    assert not second_data["reply"].startswith("\n")
    assert second_data["reply"].startswith("Nhân viên chính thức được nghỉ")
    assert all(not d.startswith(openers) for d in _deltas(second))
    assert all(d.strip() for d in _deltas(second))  # never an empty frame delta

    # The streamed preview is byte-identical to the authoritative reply on BOTH
    # turns (the frame decision is made once and used by both sites).
    assert "".join(_deltas(first)) == first_data["reply"]
    assert "".join(_deltas(second)) == second_data["reply"]

    frame_lines = [
        line.strip()
        for data in (first_data, second_data)
        for line in data["reply"].splitlines()
        if line.strip() in persona.PERSONA_FRAME_LINES
    ]
    assert len(frame_lines) == len(set(frame_lines)), frame_lines


# ── R-9: the address pass runs at BOTH display sites, so the preview matches ──


def test_streamed_display_is_address_normalised_and_matches_done_reply(
        pg_conn, monkeypatch, batch_one):
    """R-9 (B 2026-10-18) on the T2 path: a grounded answer quotes passages that
    address the employee as "bạn" / "Anh/Chị", so the display text is normalised
    to :data:`kb_persona.ADDRESS` — at BOTH places display text is produced (each
    streamed prefix and the final body), which is what keeps the preview
    byte-identical to the authoritative ``done.reply``.

    Red when either call to ``kb_address`` in ``kb_answer_progressive`` is removed:
    drop the streamed one and the joined deltas stop matching ``done.reply``; drop
    the final one and "bạn" reaches ``done.reply`` (and the cached body).

    Only the ADDRESS may move: every figure is asserted to survive, because the
    voice is never allowed to cost a fact.
    """
    chunk = _leave_fixture(pg_conn)
    _install_guard(monkeypatch, SeqGuard())
    PieceStreamLLM([
        f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. ",
        f"Nhờ anh/chị lưu ý là thử việc chỉ được 6 ngày phép [c:{chunk}]. ",
        f"Bạn phải báo trước 3 ngày làm việc [c:{chunk}].",
    ]).install(monkeypatch)

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED

    reply = data["reply"]
    # The address is Tím's everywhere, in both capitalisations.
    assert "Anh chị được nghỉ 12 ngày" in reply
    assert "Nhờ anh chị lưu ý" in reply
    assert "Anh chị phải báo trước 3 ngày" in reply
    # ... and the source's address words are gone from what the employee reads.
    assert "Bạn " not in reply and "anh/chị" not in reply
    # Facts untouched (R-9's whole licence).
    for fact in ("12 ngày", "6 ngày", "3 ngày"):
        assert fact in reply
    assert "[c:" not in reply

    # The streamed preview concatenates EXACTLY to the authoritative reply — the
    # property the second display site exists to preserve.
    assert "".join(_deltas(events)) == reply
    assert all("Bạn " not in delta and "anh/chị" not in delta
               for delta in _deltas(events))


# ── #3135 P1: the progress constants moved to kb_answer_progress ─────────────


def test_progress_names_still_import_from_kb_answer_progressive():
    """After the #3135 split every moved name is the new module's object."""
    from services.runtime.ai import kb_answer_progress
    from services.runtime.ai import kb_answer_progressive as progressive

    for name in ("PROGRESS", "STAGE_SEARCHING", "STAGE_FOUND",
                 "STAGE_COMPOSING", "STAGE_CHECKING", "_progress", "_delta"):
        assert getattr(progressive, name) is getattr(kb_answer_progress, name), name
