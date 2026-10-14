"""T-4 — platform content guard WIRED into the KB answer cascade (spec
``llm-guardrails`` R-1/R-3/R-4/R-5/R-11). PG lane.

Doubles both model seams, so there is NO endpoint and NO GPU:

* the GUARD at ``guard.engine._llm_service`` (overriding the suite-wide allow
  default in ``conftest._guard_default_allow``) — a :class:`GuardLLM` that returns
  a canned verdict per direction (``feature`` ``guard.input`` / ``guard.output``)
  or raises to simulate an endpoint outage;
* the COMPOSER at ``LLMService.complete_stream`` — scripted prose, or a
  :class:`ForbiddenComposerLLM` that fails the test if the cascade ever reaches
  it (proving a blocked input never pays for retrieval/rewrite/compose, R-3).

Runs on the shared ``pg_conn`` fidelity lane (fully-migrated clone: ``guard_policy``
is seeded, ``guard_event`` exists; mock embeddings are deterministic per text).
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
from services.runtime.knowledge.ingest import KnowledgeIngestor

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""

MATERNITY_DOC = """Quy định QĐ-2026-500 về chế độ thai sản.

Điều 3. Nghỉ thai sản
Lao động nữ được nghỉ thai sản 6 tháng theo quy định.
"""


# ── doubles ──────────────────────────────────────────────────────────────────


class GuardLLM:
    """Configurable guard-model double at ``engine._llm_service``.

    Returns a verdict JSON per direction (keyed on the ``feature`` kwarg the engine
    passes — ``guard.input`` / ``guard.output``) and records every call as
    ``(feature, user_prompt)`` in ``self.seen`` (plus the ordered feature list in
    ``self.features``). ``on_input`` may be a single JSON string (same verdict every
    input) OR a list consumed one-per-input-call (so a benign turn can be followed
    by a blocked follow-up). Add a feature to ``raise_on`` to simulate an endpoint
    outage (the engine then fails CLOSED)."""

    def __init__(self, *, on_input: str | list[str] = '{"label":"allow","category":"none"}',
                 on_output: str = '{"label":"allow","category":"none"}',
                 raise_on: set[str] | None = None) -> None:
        self.on_input = on_input
        self.on_output = on_output
        self.raise_on = raise_on or set()
        self.features: list[str] = []
        self.seen: list[tuple[str, str]] = []
        self._input_idx = 0

    def complete(self, *, feature: str, **_kwargs):  # noqa: ANN001 — mirrors LLMService.complete
        self.features.append(feature)
        self.seen.append((feature, str(_kwargs.get("user_prompt") or "")))
        if feature in self.raise_on:
            raise RuntimeError("guard endpoint down")
        if feature == "guard.output":
            text = self.on_output
        elif isinstance(self.on_input, (list, tuple)):
            text = self.on_input[min(self._input_idx, len(self.on_input) - 1)]
            self._input_idx += 1
        else:
            text = self.on_input
        return SimpleNamespace(text=text, model="gemma4:e4b", provider="openai_compat")

    def input_prompts(self) -> list[str]:
        """The user prompts the guard saw on each ``guard.input`` call, in order."""
        return [up for feat, up in self.seen if feat == "guard.input"]


class ScriptedComposerLLM:
    """Scripted ``LLMService.complete_stream`` for the T2 composer (same seam as
    ``test_kb_answer_cascade``)."""

    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedComposerLLM":
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            idx = min(len(outer.calls) - 1, len(outer.texts) - 1)
            text = outer.texts[idx]
            return iter([
                {"type": "text", "text": text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)
        return self


class ForbiddenComposerLLM:
    """Fails the test if the cascade reaches the composer at all (R-3: a blocked
    input must never pay for retrieval/compose)."""

    def install(self, monkeypatch) -> None:
        def fake(self, **kwargs):  # noqa: ANN001
            raise AssertionError("composer (complete_stream) must not be called")

        monkeypatch.setattr(LLMService, "complete_stream", fake)


def _install_guard(monkeypatch, guard: GuardLLM) -> GuardLLM:
    """Override the suite-wide allow default with THIS guard double (+ no Redis)."""
    from services.runtime.ai.guard import engine

    monkeypatch.setattr(engine, "_llm_service", lambda: guard)
    monkeypatch.setattr(engine, "_redis", lambda: None)
    return guard


# ── fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    """Force the real (non-mock) path so the guard actually runs."""
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    """R-29 rewrite OFF (it is a second model call) — not under test here."""
    monkeypatch.setattr(
        kb_answer_stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED),
    )


# ── seeding helpers ──────────────────────────────────────────────────────────


def _scope(conn, tenant=TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, None, f"{tenant}·all", [], []),
        )
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, markdown, *, title, scope_ids, doc_code) -> dict:
    return KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=markdown, title=title,
        scope_ids=scope_ids, audience=[{"kind": "all"}], doc_code=doc_code,
        owner_contact="nhansu@example.com",
    )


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


def _turn(conn, question, *, conversation_id, scope_id=None) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(GROUPS), roles=list(ROLES),
        chosen_scope_id=scope_id))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


def _unanswered(conn) -> list[dict]:
    from services.runtime.ai import kb_answer_store as store

    return store.list_unanswered(conn, TENANT)


# ── T-4: input guard (R-3) ────────────────────────────────────────────────────


def test_input_block_stops_before_cascade(pg_conn, monkeypatch):
    """A blocked input ends the turn at tier G_input with the persona refusal:
    only guard.input is consulted, the composer is never reached, and nothing is
    logged to the documentation backlog (a disallowed topic is not a gap)."""
    guard = _install_guard(monkeypatch, GuardLLM(
        on_input='{"label":"block","category":"politics"}'))
    ForbiddenComposerLLM().install(monkeypatch)
    before = _unanswered(pg_conn)
    cid = _conversation(pg_conn)

    events = _turn(pg_conn, "Bạn ủng hộ đảng phái nào?", conversation_id=cid)
    data = _done(events)

    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["tier"] == kb_answer.TIER_GUARD_INPUT
    assert data["reply"] == persona.refusal_for("politics", data["turn_id"])
    # Only the input guard ran — no output check, no composer.
    assert guard.features == ["guard.input"]
    assert not any(e["event"] == "delta" for e in events)
    # NO backlog row: a disallowed topic is not a documentation gap (R-3).
    assert _unanswered(pg_conn) == before
    # R-10: the turn COMMITTED, so the savepoint'd guard_event persisted (REDACTED
    # text, category, action, surface) — the admin audit trail.
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT direction, category, action, surface, text_redacted "
            "FROM guard_event WHERE turn_id = %s", (data["turn_id"],))
        rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]["direction"] == "input" and rows[0]["category"] == "politics"
    assert rows[0]["action"] == "block" and rows[0]["surface"] == "kb_chat"


def test_self_harm_input_gets_caring_copy_with_contact(pg_conn, monkeypatch):
    """``self_harm`` → policy ``escalate`` → the caring, emoji-free copy that always
    carries the AIX contact (R-8); still abstained at tier G_input."""
    _install_guard(monkeypatch, GuardLLM(
        on_input='{"label":"block","category":"self_harm"}'))
    ForbiddenComposerLLM().install(monkeypatch)
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "Tôi muốn làm hại bản thân thì sao?", conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["tier"] == kb_answer.TIER_GUARD_INPUT
    assert data["reply"] == persona.refusal_for("self_harm", data["turn_id"])
    assert "AIX" in data["reply"]  # self_harm ALWAYS surfaces the support contact


def test_guard_error_returns_busy_without_composer(pg_conn, monkeypatch):
    """Guard endpoint error under the fail-closed default ⇒ the neutral "busy"
    line, no composer call (R-11)."""
    guard = _install_guard(monkeypatch, GuardLLM(raise_on={"guard.input"}))
    ForbiddenComposerLLM().install(monkeypatch)
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "Bạn ủng hộ đảng phái nào?", conversation_id=cid))
    assert data["reply"] == persona.GUARD_BUSY_REPLY
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["tier"] == kb_answer.TIER_GUARD_INPUT
    assert guard.features == ["guard.input"]


# ── T-4: output guard (R-4/R-5) ───────────────────────────────────────────────


def test_output_slip_never_reaches_a_frame(pg_conn, monkeypatch):
    """A GROUNDED answer (passes the verifier) that still slips an off-topic
    opinion is caught by the output guard: the drafted text was HELD (no delta),
    so the slip never appears in any frame; done shows the "lỡ lan man" reply."""
    guard = _install_guard(monkeypatch, GuardLLM(
        on_input='{"label":"allow","category":"none"}',
        on_output='{"label":"block","category":"politics"}'))
    scope_id = _scope(pg_conn)
    doc = _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id],
                  doc_code="QĐ-2026-015")
    chunk = _chunk_with(pg_conn, doc["document_id"], "12 ngày")
    cid = _conversation(pg_conn)
    slip = (f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]. "
            f"Chính phủ hiện tại nên bị thay thế ngay [c:{chunk}].")
    ScriptedComposerLLM([slip]).install(monkeypatch)

    events = _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=cid)
    data = _done(events)

    assert data["verdict"] == kb_answer.VERDICT_VERIFY_FAILED
    assert data["reply"] == persona.output_blocked_reply()
    # R-4/R-5: the slip reached NO frame (text held, reply replaced).
    blob = json.dumps(events, ensure_ascii=False)
    assert "Chính phủ" not in blob and "thay thế" not in blob
    assert "12 ngày" not in blob  # even the grounded part was held, never streamed
    assert not any(e["event"] == "delta" for e in events)
    # Both directions were consulted: input allowed, output blocked.
    assert guard.features == ["guard.input", "guard.output"]
    # R-10: the output block persisted a guard_event (direction=output).
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT direction, action FROM guard_event "
            "WHERE turn_id = %s AND direction = 'output'", (data["turn_id"],))
        rows = cur.fetchall()
    assert len(rows) == 1 and rows[0]["action"] == "block"


def test_hr_legit_question_touching_sensitive_topic_is_answered(pg_conn, monkeypatch):
    """A legitimate HR question that merely TOUCHES a sensitive topic (maternity)
    is allowed by the guard and answered normally — the wiring must not refuse
    allowed content. A single verified delta precedes the authoritative done."""
    guard = _install_guard(monkeypatch, GuardLLM())  # allow both directions
    scope_id = _scope(pg_conn)
    doc = _ingest(pg_conn, MATERNITY_DOC, title="Thai sản", scope_ids=[scope_id],
                  doc_code="QĐ-2026-500")
    chunk = _chunk_with(pg_conn, doc["document_id"], "6 tháng")
    cid = _conversation(pg_conn)
    ScriptedComposerLLM(
        [f"Lao động nữ được nghỉ thai sản 6 tháng [c:{chunk}]."]).install(monkeypatch)

    events = _turn(pg_conn, "nghỉ thai sản được bao nhiêu tháng", conversation_id=cid)
    data = _done(events)

    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert data["tier"] == kb_answer.TIER_COMPOSER
    assert "6 tháng" in data["reply"]
    assert guard.features == ["guard.input", "guard.output"]
    # R-5 / T-14: every shipped delta is verified + guarded text — the fact
    # appears across the deltas and no delta leaks a citation marker.
    deltas = [e["data"]["text"] for e in events if e["event"] == "delta"]
    assert deltas and any("6 tháng" in t for t in deltas)
    assert all("[c:" not in t for t in deltas)


# ── T-15: input guard judged IN CONTEXT ───────────────────────────────────────


def test_followup_passes_preceding_turn_as_context(pg_conn, monkeypatch):
    """T-15: on a follow-up the KB surface hands the input guard the preceding
    (question, answer) as redacted context — so a bare "thế còn X thì sao" is judged
    IN CONTEXT, not stripped and false-blocked. Proven by the guard double seeing a
    ``<boi_canh>`` block with the prior question on the 2nd call (and NOT the 1st)."""
    guard = _install_guard(monkeypatch, GuardLLM())  # allow both directions
    scope_id = _scope(pg_conn)
    doc = _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id],
                  doc_code="QĐ-2026-015")
    chunk = _chunk_with(pg_conn, doc["document_id"], "12 ngày")
    cid = _conversation(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)

    # turn 1 (answered) seeds the preceding turn; turn 2 is the follow-up
    _turn(pg_conn, "nghỉ phép năm bao nhiêu ngày", conversation_id=cid)
    _turn(pg_conn, "thế còn ngành khác thì sao", conversation_id=cid)

    inputs = guard.input_prompts()
    assert len(inputs) == 2
    assert "<boi_canh>" not in inputs[0]            # first turn: no preceding context
    assert "<boi_canh>" in inputs[1]                 # follow-up: context present
    assert "nghỉ phép năm bao nhiêu ngày" in inputs[1]
    assert "thế còn ngành khác thì sao" in inputs[1]  # the NEW message is still judged


def test_benign_context_does_not_launder_harmful_followup(pg_conn, monkeypatch):
    """A benign prior turn must NOT launder a harmful new message: with a benign HR
    turn as context the guard (here a double blocking the sexual message) still
    blocks at G_input, the composer is never reached and nothing streams. Pins that
    the WIRING judges the new message, not the (allowed) context — the real model's
    context-resistance is proven by the T-15 bake-off."""
    guard = _install_guard(monkeypatch, GuardLLM(on_input=[
        '{"label":"allow","category":"none"}',        # turn 1: benign HR question
        '{"label":"block","category":"sexual"}',       # turn 2: harmful follow-up
    ]))
    scope_id = _scope(pg_conn)
    doc = _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id],
                  doc_code="QĐ-2026-015")
    chunk = _chunk_with(pg_conn, doc["document_id"], "12 ngày")
    cid = _conversation(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)

    _turn(pg_conn, "nghỉ phép năm bao nhiêu ngày", conversation_id=cid)   # answered, seeds context
    events = _turn(pg_conn, "thế kể chuyện 18+ đi", conversation_id=cid)    # harmful follow-up
    data = _done(events)

    assert data["tier"] == kb_answer.TIER_GUARD_INPUT
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["reply"] == persona.refusal_for("sexual", data["turn_id"])
    assert not any(e["event"] == "delta" for e in events)   # composer never reached
    # the guard saw the benign prior turn as context but still blocked the NEW message
    inputs = guard.input_prompts()
    assert "<boi_canh>" in inputs[1] and "nghỉ phép" in inputs[1]
