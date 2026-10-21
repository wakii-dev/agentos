"""G1 — Tím's frame is plumbed from the CONVERSATION, not re-drawn every turn.

The unit rules live in ``test_kb_persona.py`` (which pool, when, never repeat).
What is proven HERE is the wiring, because that is what broke in production: the
policy can be perfect and the thread still reads like a form letter if the stages
never hand it the conversation's prior replies.

Two seams, both on the real path:

* :func:`kb_answer_stages.t1_faq` through the real cascade door
  (``run_kb_turn``) on the PG fidelity lane — a verbatim FAQ answered twice in
  ONE conversation must greet once and then answer body-first;
* :func:`kb_answer_stages.history_rows` — the transcript window is read ONCE per
  turn and shared by every consumer (the rewrite, the model prompt, the frame
  policy), so adding the frame policy added no DB query.

No model is called: T1 is LLM-free by contract (R-14) and the rewrite seam is
patched out, exactly as ``test_kb_answer_cascade`` does it.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_rewrite
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor, _embed_text

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm. Nhân viên phải báo trước 3 ngày làm việc.
"""

#: Two different questions, so the second turn cannot be served from the
#: verified-answer cache (R-1 keys on the question) — the only thing that may
#: differ between the two replies is the persona frame.
Q1 = "nghỉ phép hằng năm được bao nhiêu ngày"
A1 = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
Q2 = "xin nghỉ phép phải báo trước mấy ngày"
A2 = "Nhân viên phải báo trước 3 ngày làm việc."

ALL_OPENERS = (*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS)


# ── fixtures / doubles ───────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    """T1 is LLM-free (R-14) and the R-29 rewrite is a separate model call — both
    would make this test depend on an endpoint, so both are closed off."""
    def forbidden(self, **kwargs):  # noqa: ANN001 — bound to LLMService
        raise AssertionError("the frame policy must not need a model call")

    monkeypatch.setattr(LLMService, "complete_stream", forbidden)
    monkeypatch.setattr(
        stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


# ── seeding ──────────────────────────────────────────────────────────────────


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, None, f"{TENANT}·all", [], []))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _faq(conn, *, question: str, answer: str, document_id: int, scope_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq (tenant_id, question, answer, answer_spans, "
            "source_document_id, section_path, status, published_by, embedding) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'published', 'gate:v1', %s) RETURNING id",
            (TENANT, question, answer, json.dumps([answer]), document_id, "Điều 5",
             json.dumps(_embed_text(question, kind="passage"))))
        faq_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, "
            "tenant_id) VALUES ('faq', %s, %s, %s)", (faq_id, scope_id, TENANT))
    conn.commit()
    return faq_id


def _two_faq_fixture(conn) -> None:
    scope_id = _scope(conn)
    doc = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
        scope_ids=[scope_id], audience=[{"kind": "all"}], doc_code="QĐ-2026-015",
        owner_contact="nhansu@example.com")
    _faq(conn, question=Q1, answer=A1, document_id=doc["document_id"],
         scope_id=scope_id)
    _faq(conn, question=Q2, answer=A2, document_id=doc["document_id"],
         scope_id=scope_id)


def _turn(conn, question: str, *, conversation_id: str, turn_id: str | None = None) -> dict:
    events = list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(GROUPS), roles=list(ROLES), turn_id=turn_id))
    return next(e["data"] for e in events if e["event"] == "done")


def _frame_lines(reply: str) -> list[str]:
    return [line.strip() for line in reply.splitlines()
            if line.strip() in persona.PERSONA_FRAME_LINES]


# ── T1 FAQ: the thread is greeted once ───────────────────────────────────────


def test_t1_faq_greets_once_then_answers_body_first(pg_conn):
    """Two FAQ answers in ONE conversation: opener on the first, content first on
    the second — and no frame line shown twice (G1).

    Red when the ``prior_replies=...`` argument is dropped in
    ``kb_answer_stages.t1_faq``: the second reply then opens with a canned line
    again, which is exactly the defect B hit on a 15-turn thread.
    """
    _two_faq_fixture(pg_conn)
    conversation_id = kbstore.create_conversation(pg_conn, TENANT, USER, title="")

    first = _turn(pg_conn, Q1, conversation_id=conversation_id)
    second = _turn(pg_conn, Q2, conversation_id=conversation_id)

    assert first["tier"] == "T1_faq" and second["tier"] == "T1_faq"
    # R-32 is untouched: each curated answer is still verbatim and contiguous.
    assert A1 in first["reply"] and A2 in second["reply"]

    assert first["reply"].startswith(tuple(ALL_OPENERS))
    assert not second["reply"].startswith(tuple(ALL_OPENERS))
    assert second["reply"].startswith(A2)        # body first, no blank lead-in

    shown = _frame_lines(first["reply"]) + _frame_lines(second["reply"])
    assert len(shown) == len(set(shown)), shown


def test_t1_faq_frame_survives_a_reopened_transcript(pg_conn):
    """The reply PERSISTED on the ``kb_message`` row is the framed one, so
    reopening the conversation shows the same thread the user saw (the frame is
    not re-drawn at render time)."""
    _two_faq_fixture(pg_conn)
    conversation_id = kbstore.create_conversation(pg_conn, TENANT, USER, title="")
    first = _turn(pg_conn, Q1, conversation_id=conversation_id)
    second = _turn(pg_conn, Q2, conversation_id=conversation_id)

    stored = [row["content"] for row
              in kbstore.list_messages(pg_conn, TENANT, conversation_id)
              if row["role"] == "assistant"]
    assert stored == [first["reply"], second["reply"]]


def test_a_long_thread_greets_exactly_once(pg_conn):
    """The thread-memory half of G1: SIX answers in one conversation (12+
    ``kb_message`` rows) carry exactly ONE opener — including the answers given
    after the greeting has scrolled out of the model's 6-message window.

    This is the second root cause B's replay exposed (``kbc_0403855f64a1``): the
    frame policy was reading ``history_for_model`` (last ``HISTORY_WINDOW``=6
    messages, leading assistant rows popped), so from turn 4 on the first answer —
    the one carrying the greeting — was simply not in the list, the policy concluded
    "first answered reply" and greeted again (observed: turn 1 "Tím vừa tra xong…",
    turn 4 "Cái này Tím có sẵn trong văn bản nha:").

    Red when ``history_rows`` goes back to the model window: turns 4–6 re-greet
    (3 extra openers). The turn ids are fixed so no CLOSER is due on turns 2–6
    (``kb_persona._closer_due`` is False for all six), which isolates the assertion
    on the opener instead of letting a sparse closer mask the regression.
    """
    _two_faq_fixture(pg_conn)
    conversation_id = kbstore.create_conversation(pg_conn, TENANT, USER, title="")

    questions = [Q1, Q2, Q1, Q2, Q1, Q2]
    replies = [
        _turn(pg_conn, q, conversation_id=conversation_id,
              turn_id=f"kbt_thread_{i}")["reply"]
        for i, q in enumerate(questions, start=1)
    ]

    stored = [row["content"] for row
              in kbstore.list_messages(pg_conn, TENANT, conversation_id)
              if row["role"] == "assistant"]
    assert stored == replies                      # 6 answers really did land
    assert len(kbstore.list_messages(pg_conn, TENANT, conversation_id)) == 12

    opened = [r for r in replies if r.startswith(tuple(ALL_OPENERS))]
    assert len(opened) == 1, [r.splitlines()[0] for r in replies]
    assert opened[0] == replies[0]                # and it is the FIRST answer
    # Every later answer starts with the curated FAQ text itself.
    for reply, question in list(zip(replies, questions))[1:]:
        assert reply.startswith(A1 if question == Q1 else A2), reply[:60]
    # B's rule, now true for a long thread: no frame line is ever shown twice.
    shown = [line for reply in replies for line in _frame_lines(reply)]
    assert len(shown) == len(set(shown)), shown


# ── the transcript is read ONCE per turn, at the FRAME lookback ──────────────


def _fake_turn():
    return SimpleNamespace(
        conn=object(), tenant_id=TENANT, conversation_id="kbc_1",
        turn_id="kbt_1", security_events=[],
        red=SimpleNamespace(token_map={}, redact_text=lambda s: s),
    )


def _patch_thread(monkeypatch, rows: list[dict], calls: list | None = None):
    """Double BOTH transcript seams with the same thread.

    ``list_messages`` is what the stages read now (the whole conversation, bounded
    by ``FRAME_LOOKBACK``); ``history_for_model`` is the narrow model window they
    read before this change (``kb_answer._guard_context`` too, until TD-0332).
    Patching both keeps the model-window assertion below a true BEFORE/AFTER
    comparison: it must hold on either implementation.
    """
    def fake_list(conn, tenant_id, conversation_id, **kwargs):
        if calls is not None:
            calls.append((tenant_id, conversation_id, kwargs.get("limit")))
        return [dict(r) for r in rows]

    def fake_window(conn, tenant_id, conversation_id, *, window=kbstore.HISTORY_WINDOW):
        msgs = [{"role": r["role"], "content": str(r["content"] or "")}
                for r in rows if str(r.get("content") or "").strip()]
        msgs = msgs[-max(1, int(window)):]
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    monkeypatch.setattr(stages.store, "list_messages", fake_list)
    monkeypatch.setattr(stages.store, "history_for_model", fake_window)


def test_history_window_is_read_once_per_turn(monkeypatch):
    """Every consumer shares one read (``history_rows`` memoizes on the turn), so
    the frame policy costs no extra ``kb_message`` query.

    Red when the memo is removed: three consumers ⇒ three reads.
    """
    calls: list[tuple] = []
    _patch_thread(monkeypatch, [
        {"role": "user", "content": "nghỉ phép mấy ngày"},
        {"role": "assistant", "content": f"{persona.FAQ_OPENERS[0]}\n\n{A1}"},
        {"role": "user", "content": "còn báo trước thì sao"},  # this turn
    ], calls)
    turn = _fake_turn()

    assert stages.prior_assistant_replies(turn) == [
        f"{persona.FAQ_OPENERS[0]}\n\n{A1}"]
    assert [row["role"] for row in stages.model_history(turn)] == \
        ["user", "assistant"]
    assert stages.history_rows(turn) is stages.history_rows(turn)
    assert calls == [(TENANT, "kbc_1", kbstore.FRAME_LOOKBACK)]


#: A 7-message thread: the model window (last ``HISTORY_WINDOW``=6, trimmed to
#: start on a user turn, this turn's own question dropped) is a strict subset of it,
#: and the FIRST answer — the one that would carry a greeting — falls outside.
_THREAD_7 = [
    {"role": "user", "content": "q1"},
    {"role": "assistant", "content": "a1"},
    {"role": "user", "content": "q2"},
    {"role": "assistant", "content": "a2"},
    {"role": "user", "content": "q3"},
    {"role": "assistant", "content": "a3"},
    {"role": "user", "content": "q4 (this turn)"},
]


def test_model_history_window_is_unchanged_by_the_wider_read(monkeypatch):
    """Boundary: widening the READ must not widen what the MODEL sees.

    The expected value is pinned literally and holds on BOTH the pre-change
    implementation (``store.history_for_model``) and the new one
    (``store.trim_history_window`` over the wider rows) — ``_patch_thread`` doubles
    both seams, so this test is the no-regression evidence rather than a
    re-statement of the new code.
    """
    _patch_thread(monkeypatch, _THREAD_7)
    assert stages.model_history(_fake_turn()) == [
        {"role": "user", "content": "q2"},
        {"role": "assistant", "content": "a2"},
        {"role": "user", "content": "q3"},
        {"role": "assistant", "content": "a3"},
    ]


def test_the_frame_policy_sees_a_greeting_that_left_the_model_window(monkeypatch):
    """…and the other half: the frame policy DOES see the first answer, which the
    model window had already dropped.

    Red before the fix: ``prior_assistant_replies`` returned only the 2 replies
    inside the 6-message window, so ``frames_used`` was empty and the next answer
    greeted again.
    """
    _patch_thread(monkeypatch, [
        _THREAD_7[0],
        {"role": "assistant", "content": f"{persona.FAQ_OPENERS[0]}\n\n{A1}"},
        *_THREAD_7[2:],
    ])
    turn = _fake_turn()
    prior = stages.prior_assistant_replies(turn)
    assert len(prior) == 3, prior
    assert persona.frames_used(prior) == {persona.FAQ_OPENERS[0]}
    assert persona.frame_for(turn.turn_id, prior_replies=prior)[0] == ""


def test_prior_assistant_replies_feed_the_frame_policy(monkeypatch):
    """The plumbed list is exactly what makes the next answer open body-first."""
    opened = f"{persona.FAQ_OPENERS[0]}\n\n{A1}"
    _patch_thread(monkeypatch, [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": opened},
    ])
    turn = _fake_turn()
    prior = stages.prior_assistant_replies(turn)
    assert persona.frames_used(prior) == {persona.FAQ_OPENERS[0]}
    assert persona.frame_for(turn.turn_id, prior_replies=prior)[0] == ""


def test_a_fresh_conversation_still_gets_its_greeting(monkeypatch):
    """The other side of the rule: an empty thread DOES open."""
    _patch_thread(monkeypatch, [{"role": "user", "content": "nghỉ phép mấy ngày"}])
    turn = _fake_turn()
    prior = stages.prior_assistant_replies(turn)
    assert prior == []
    assert persona.frame_for(turn.turn_id, prior_replies=prior)[0] in \
        persona.FAQ_OPENERS


# ── boundary: frame policy ↔ the output verifier's closed-list exemption ─────


def test_a_body_first_reply_still_verifies(monkeypatch):
    """Now that most answers have NO opener, line 1 of a reply is a CONTENT
    sentence — the verifier must accept that (it already requires a marker on
    every content sentence) and must still accept a framed reply.

    This is the boundary that would break silently: the frame policy decides what
    uncited lines exist, the verifier decides which uncited lines are legal. One
    value traced across both.
    """
    from services.runtime.ai.kb_answer_verify import verify_answer

    hits = [{"chunk_id": 1, "text": A1}]
    body = f"{A1} [c:1]"

    assert verify_answer(body, hits).ok                      # no frame at all
    framed = persona.faq_reply(body, turn_id="kbt_v", prior_replies=[])
    assert framed.splitlines()[0] in persona.PERSONA_FRAME_LINES  # it did open
    assert verify_answer(framed, hits).ok                    # frame still exempt
    # Every NEW pool line is covered by the closed-list exemption, not just the
    # ones that existed when the carve-out was written.
    for line in (*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS):
        assert verify_answer(f"{line}\n\n{body}", hits).ok, line
    for line in (c for c in persona.FAQ_CLOSERS if c):
        assert verify_answer(f"{body}\n\n{line}", hits).ok, line


# ── a LONG thread: the window is the conversation's TAIL, never its head ────────


def test_a_thread_longer_than_the_lookback_reads_its_newest_rows(pg_conn):
    """Reviewer finding (kb-alpha-release review): ``list_messages`` is oldest-first
    with ``LIMIT``, so a thread longer than the read width returned its FIRST rows.
    Every history consumer assumes the LAST row is this turn's own question
    (``model_history`` drops it, the unit switch drops it), so from turn 26
    (``FRAME_LOOKBACK``=50) — turn 13 for ``history_for_model`` (6×4=24) — the
    rewrite + model saw the conversation's OPENING turns as "recent context" and the
    turn being answered was silently missing. Red when ``newest=True`` is removed.
    """
    conversation_id = kbstore.create_conversation(pg_conn, TENANT, USER, title="")
    total = kbstore.FRAME_LOOKBACK + 11  # odd ⇒ the newest row is a user turn
    for i in range(total):
        kbstore.insert_message(pg_conn, TENANT, conversation_id,
                               role="user" if i % 2 == 0 else "assistant",
                               content=f"msg-{i:03d}")
    pg_conn.commit()
    newest = f"msg-{total - 1:03d}"

    turn = SimpleNamespace(conn=pg_conn, tenant_id=TENANT,
                           conversation_id=conversation_id)
    rows = stages.history_rows(turn)
    assert len(rows) == kbstore.FRAME_LOOKBACK
    assert rows[-1]["content"] == newest                       # the tail …
    assert [r["content"] for r in rows] == sorted(r["content"] for r in rows)  # … oldest-first
    window = kbstore.history_for_model(pg_conn, TENANT, conversation_id)
    assert window[-1]["content"] == newest
    assert window[0]["role"] == "user"


def test_guard_context_shares_the_turn_read(monkeypatch):
    """TD-0332 — RED when ``kb_answer._guard_context`` reads ``history_for_model``
    again: the guard context then costs a second ``kb_message`` query per turn."""
    from services.runtime.ai import kb_answer

    calls: list[tuple] = []
    _patch_thread(monkeypatch, [
        {"role": "user", "content": "nghỉ phép mấy ngày"},
        {"role": "assistant", "content": A1},
        {"role": "user", "content": "còn báo trước thì sao"},  # this turn
    ], calls)

    def no_second_read(*a, **k):
        raise AssertionError("guard context must reuse history_rows")

    monkeypatch.setattr(kbstore, "history_for_model", no_second_read)
    turn = _fake_turn()
    stages.history_rows(turn)
    context = kb_answer._guard_context(turn)
    assert context and "nghỉ phép mấy ngày" in context and A1[:20] in context
    assert len(calls) == 1
