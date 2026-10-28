"""T-19/T-22/T-23/T-24 — multi-turn conversation + account scope, on REAL Postgres.

The companion of ``test_kb_answer_cascade.py``: that file covers ONE turn, this
one covers everything that only exists ACROSS turns, where the dangerous bugs are
(the server remembering the wrong thing, or re-asking forever).

Lane: ``pg_conn`` (cloned, fully-migrated DB) + mock embeddings; the composer is
scripted at ``LLMService.complete_stream`` and the R-29 rewrite at
``kb_rewrite._complete`` — two independent seams, so a test can script one and
forbid the other.

Covered
  R-29 (T-22)  rewrite a follow-up before retrieval; the ``rewrite`` frame;
               ``done.standalone_question``; persistence; deterministic rejection
               of an invented number / BU; the model's "not sure"; provider down
  R-30 (T-23)  the server KEEPS the scope; naming another BU switches it for good;
               ``done`` carries ``conversation_id`` + ``message_id``
  R-26 (T-19)  account scope: 1 BU answers, 2 BU asks back, unmapped asks back
  R-31 (T-24)  section ask-back + closed options, picking one answers from THAT
               section, and the 5-ask-back budget
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_prompt as kbcopy
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_clarify, kb_persona, kb_rewrite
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

VACCINE_DOC = """Quy định QĐ-2026-700 nghỉ phép khối Vaccine.

Điều 2. Nghỉ phép hằng năm
Nhân viên khối Vaccine được nghỉ 14 ngày phép mỗi năm.
"""

#: Two sections of ONE document describing two different CASES — the R-31 shape.
TWO_CASE_DOC = """Nội quy QĐ-2026-900 về trực cuối tuần.

Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức
Nhân sự chính thức trực cuối tuần được phụ cấp 300.000 đồng mỗi ngày.

Điều 8. Phụ cấp trực cuối tuần cho cộng tác viên thời vụ
Cộng tác viên thời vụ trực cuối tuần được phụ cấp 150.000 đồng mỗi ngày.
"""


# ── doubles ──────────────────────────────────────────────────────────────────


class ScriptedLLM:
    """Scripted ``complete_stream`` (the composer). ``texts[i]`` = reply of call i."""

    def __init__(self, texts: list[str] | None = None) -> None:
        self.texts = list(texts or [])
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedLLM":
        outer = self

        def fake(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            if not outer.texts:
                raise AssertionError("composer called but no reply was scripted")
            text = outer.texts[min(len(outer.calls) - 1, len(outer.texts) - 1)]
            return iter([
                {"type": "text", "text": text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake)
        return self


class ScriptedRewrite:
    """Scripted ``kb_rewrite._complete`` — the R-29 injection seam.

    ``raise_with`` simulates a provider outage so the degradation path is covered.
    """

    def __init__(self, texts: list[str] | None = None, *, raise_with: Exception | None = None):
        self.texts = list(texts or [])
        self.calls: list[dict] = []
        self.raise_with = raise_with

    def install(self, monkeypatch) -> "ScriptedRewrite":
        outer = self

        def fake(**kwargs):
            outer.calls.append(kwargs)
            if outer.raise_with is not None:
                raise outer.raise_with
            if not outer.texts:
                raise AssertionError("rewrite called but no text was scripted")
            return outer.texts[min(len(outer.calls) - 1, len(outer.texts) - 1)]

        monkeypatch.setattr(kb_rewrite, "_complete", fake)
        return self


def _no_rewrite_call(monkeypatch) -> None:
    """Assert the rewrite model is NEVER called (first turn / mock mode)."""
    monkeypatch.setattr(kb_rewrite, "_complete", lambda **kw: pytest.fail(
        "the rewrite LLM must not be called here"))


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


# ── seeding ──────────────────────────────────────────────────────────────────


def _scope(conn, business_unit=None, *, tenant=TENANT, label=None, aliases=(),
           departments=()) -> int:
    """One ``kb_scope`` row. ``business_unit`` comes FIRST because every call here
    is about the asker's own tenant — passing a tenant positionally by mistake
    would make the scope invisible and silently change what the test proves."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label, aliases = EXCLUDED.aliases, "
            "  source_department_codes = EXCLUDED.source_department_codes RETURNING id",
            (tenant, business_unit, label or f"{tenant or 'FRT'}·{business_unit or 'all'}",
             list(aliases), list(departments)),
        )
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, markdown, *, title, scope_ids, tenant=TENANT, **kwargs) -> dict:
    return KnowledgeIngestor(conn, tenant).ingest_document(
        collection_name="policy", markdown=markdown, title=title,
        scope_ids=scope_ids, audience=[{"kind": "all"}], **kwargs)


def _conversation(conn) -> str:
    return kbstore.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question, *, conversation_id, scope_id=None, section_id=None,
          departments=()) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(GROUPS), roles=list(ROLES),
        department_codes=list(departments), chosen_scope_id=scope_id,
        section_id=section_id,
    ))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


def _chunk_with(conn, document_id: int, needle: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_chunk WHERE document_id=%s AND text LIKE %s "
                    "ORDER BY ord", (document_id, f"%{needle}%"))
        rows = cur.fetchall()
    assert rows, f"no chunk of {document_id} contains {needle!r}"
    return int(rows[0]["id"])


def _assistant_rows(conn, conversation_id: str) -> list[dict]:
    return [m for m in kbstore.list_messages(conn, TENANT, conversation_id)
            if m["role"] == "assistant"]


def _answerable(conn) -> tuple[int, dict, int]:
    """One ready document in one scope + the chunk carrying the figure."""
    scope_id = _scope(conn, label="Long Châu")
    doc = _ingest(conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id],
                  doc_code="QĐ-2026-015", owner_contact="nhansu@example.com")
    return scope_id, doc, _chunk_with(conn, doc["document_id"], "12 ngày")


# ── R-29 / T-22: follow-up rewrite ───────────────────────────────────────────


def test_first_turn_is_not_rewritten_and_costs_no_call(pg_conn, monkeypatch):
    """R-29 applies "khi hội thoại đã có lượt trước" — turn 1 has no thread."""
    _scope_id, _doc, chunk = _answerable(pg_conn)
    _no_rewrite_call(monkeypatch)
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    cid = _conversation(pg_conn)

    events = _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=cid)
    assert "rewrite" not in [e["event"] for e in events]
    assert _done(events)["standalone_question"] is None


def test_follow_up_is_rewritten_before_retrieval(pg_conn, monkeypatch):
    """The whole point: the standalone question is what gets SEARCHED, so a
    follow-up that names nothing still finds the right passage."""
    _scope_id, _doc, chunk = _answerable(pg_conn)
    llm = ScriptedLLM([
        f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}].",
        f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}].",
    ]).install(monkeypatch)
    rewrite = ScriptedRewrite(["nghỉ phép hằng năm được bao nhiêu ngày"]).install(monkeypatch)
    cid = _conversation(pg_conn)

    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=cid)
    events = _turn(pg_conn, "vậy còn hằng năm thì sao", conversation_id=cid)

    assert len(rewrite.calls) == 1  # exactly ONE extra call, on the follow-up only
    frames = [e["event"] for e in events]
    assert frames[0] == "rewrite"
    assert events[0]["data"] == {
        "standalone_question": "nghỉ phép hằng năm được bao nhiêu ngày"}
    data = _done(events)
    assert data["standalone_question"] == "nghỉ phép hằng năm được bao nhiêu ngày"
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    # The composer saw the REWRITTEN question, not "vậy còn hằng năm thì sao".
    assert "nghỉ phép hằng năm được bao nhiêu ngày" in llm.calls[-1]["user_prompt"]
    # …and it is persisted per message (R-29 + the reopened-transcript contract).
    rows = _assistant_rows(pg_conn, cid)
    assert rows[0]["standalone_question"] is None
    assert rows[1]["standalone_question"] == "nghỉ phép hằng năm được bao nhiêu ngày"


def test_rewrite_history_and_question_are_redacted(pg_conn, monkeypatch):
    """R-08 / ADR-0050 §6: the rewrite is an LLM call like any other, so the PII
    in the question AND in the thread must be masked before it leaves."""
    _scope_id, _doc, chunk = _answerable(pg_conn)
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."] * 2).install(monkeypatch)
    rewrite = ScriptedRewrite(["nghỉ phép hằng năm được bao nhiêu ngày"]).install(monkeypatch)
    cid = _conversation(pg_conn)

    _turn(pg_conn, "Nguyễn Văn Tèo nghỉ phép hằng năm bao nhiêu ngày?", conversation_id=cid)
    _turn(pg_conn, "còn Nguyễn Văn Tèo thì sao?", conversation_id=cid)

    sent = json.dumps(rewrite.calls[0], ensure_ascii=False, default=str)
    assert "Nguyễn Văn Tèo" not in sent
    assert "«NAME_" in sent
    assert rewrite.calls[0]["metadata"]["redaction_applied"] is True


def test_rewrite_that_invents_a_number_is_rejected_and_asks_back(pg_conn, monkeypatch):
    """Deterministic Validation, not prompt trust: an invented figure would
    silently retarget retrieval, so the turn asks the user to restate (R-29/R-31)."""
    _answerable(pg_conn)
    ScriptedRewrite(["nghỉ phép 30 ngày mỗi năm có đúng không"]).install(monkeypatch)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "a rejected rewrite must not reach the composer"))
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    data = _done(_turn(pg_conn, "vậy thì sao", conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY
    assert data["reply"] == kbcopy.REWRITE_UNCLEAR_REPLY
    assert data["clarify_options"] == []
    assert data["standalone_question"] is None  # never shown; never searched


def test_rewrite_that_invents_a_business_unit_is_rejected(pg_conn, monkeypatch):
    """Swapping the unit would change WHICH documents are applicable — the worst
    possible silent failure (ADR-0054)."""
    all_lc = _scope(pg_conn, label="Long Châu")
    _scope(pg_conn, "vaccine", label="Long Châu · Vaccine", aliases=["vaccine"])
    _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[all_lc])
    ScriptedRewrite(["nghỉ phép khối vaccine bao nhiêu ngày"]).install(monkeypatch)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "a rejected rewrite must not reach the composer"))
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    data = _done(_turn(pg_conn, "vậy thì sao", conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY
    assert data["reply"] == kbcopy.REWRITE_UNCLEAR_REPLY


def test_model_unsure_asks_back_instead_of_guessing(pg_conn, monkeypatch):
    _answerable(pg_conn)
    ScriptedRewrite([f"  {kb_rewrite.NOT_SURE_TOKEN}  "]).install(monkeypatch)
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    data = _done(_turn(pg_conn, "còn cái kia?", conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY
    assert kb_rewrite.NOT_SURE_TOKEN not in data["reply"]


def test_rewrite_provider_failure_degrades_to_the_raw_question(pg_conn, monkeypatch):
    """Degrade-to-resolvable: an outage in an OPTIONAL stage must not fail the
    turn. The raw question still goes through the evidence gate + verifier.

    The question MUST be an anaphoric follow-up ("vậy còn … thì sao") so it
    reaches the rewrite model (a bare-standalone question is skipped by the
    deterministic gate before any call — T-6 — which would not exercise this
    degradation path)."""
    _scope_id, _doc, chunk = _answerable(pg_conn)
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."] * 2).install(monkeypatch)
    rewrite = ScriptedRewrite(raise_with=RuntimeError("provider down")).install(monkeypatch)
    cid = _conversation(pg_conn)
    _seed_turn(pg_conn, cid)

    events = _turn(pg_conn, "vậy còn nghỉ phép hằng năm thì sao", conversation_id=cid)
    assert len(rewrite.calls) == 1  # the model WAS reached (not gated) and then failed
    assert "error" not in [e["event"] for e in events]
    assert "rewrite" not in [e["event"] for e in events]
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert data["standalone_question"] is None


def test_mock_mode_never_calls_the_rewrite_model(pg_conn, monkeypatch):
    """``LLM_MOCK`` must stay fully deterministic + offline (the keyless demo path)."""
    monkeypatch.setenv("LLM_MOCK", "1")
    _answerable(pg_conn)
    _no_rewrite_call(monkeypatch)
    cid = _conversation(pg_conn)

    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=cid)
    data = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=cid))
    assert data["standalone_question"] is None


def _seed_turn(conn, conversation_id: str) -> None:
    """One prior assistant turn, written directly — so a rewrite test does not
    depend on the composer to establish "the conversation has history"."""
    kbstore.insert_message(conn, TENANT, conversation_id, role="user",
                           content="nghỉ phép hằng năm bao nhiêu ngày")
    kbstore.insert_message(conn, TENANT, conversation_id, role="assistant",
                           content="Nhân viên được nghỉ 12 ngày phép mỗi năm.",
                           verdict=kb_answer.VERDICT_ANSWERED, tier=kb_answer.TIER_COMPOSER)


# ── R-30 / T-23: the server keeps the scope ──────────────────────────────────


def _two_scope_kb(conn) -> tuple[int, int, dict, dict]:
    all_lc = _scope(conn, label="Long Châu")
    vaccine = _scope(conn, "vaccine", label="Long Châu · Vaccine",
                     aliases=["vaccine", "tiêm chủng"])
    general = _ingest(conn, LEAVE_DOC, title="Nghỉ phép chung", scope_ids=[all_lc])
    vac = _ingest(conn, VACCINE_DOC, title="Nghỉ phép Vaccine", scope_ids=[vaccine])
    return all_lc, vaccine, general, vac


def test_chosen_scope_is_kept_for_the_next_turn_without_the_client(pg_conn, monkeypatch):
    """R-30 exit criterion #1: choose once, keep answering in that scope."""
    _all_lc, vaccine, _general, vac = _two_scope_kb(pg_conn)
    vac_chunk = _chunk_with(pg_conn, vac["document_id"], "14 ngày")
    ScriptedLLM([f"Khối Vaccine được nghỉ 14 ngày phép mỗi năm [c:{vac_chunk}]."] * 2
                ).install(monkeypatch)
    ScriptedRewrite(["nghỉ phép hằng năm bao nhiêu ngày"]).install(monkeypatch)
    cid = _conversation(pg_conn)

    first = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày",
                        conversation_id=cid, scope_id=vaccine))
    assert first["scope"]["id"] == vaccine
    assert kbstore.get_conversation(pg_conn, TENANT, cid)["scope_id"] == vaccine

    # Follow-up sends NO scope_id — the server supplies the kept scope.
    second = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày",
                         conversation_id=cid))
    assert second["verdict"] == kb_answer.VERDICT_ANSWERED
    assert second["scope"]["id"] == vaccine


def test_naming_another_business_unit_switches_the_conversation_for_good(
        pg_conn, monkeypatch):
    """R-30 exit criterion #2 (B 2026-10-09): "còn Vaccine?" switches, and the
    turn AFTER that stays switched."""
    all_lc, vaccine, general, vac = _two_scope_kb(pg_conn)
    general_chunk = _chunk_with(pg_conn, general["document_id"], "12 ngày")
    vac_chunk = _chunk_with(pg_conn, vac["document_id"], "14 ngày")
    ScriptedLLM([
        f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{general_chunk}].",
        f"Khối Vaccine được nghỉ 14 ngày phép mỗi năm [c:{vac_chunk}].",
        f"Khối Vaccine được nghỉ 14 ngày phép mỗi năm [c:{vac_chunk}].",
    ]).install(monkeypatch)
    ScriptedRewrite(["nghỉ phép hằng năm ở khối vaccine bao nhiêu ngày",
                     "nghỉ phép hằng năm ở khối vaccine bao nhiêu ngày"]).install(monkeypatch)
    cid = _conversation(pg_conn)

    first = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày",
                        conversation_id=cid, scope_id=all_lc))
    assert first["scope"]["id"] == all_lc

    switched = _done(_turn(pg_conn, "còn khối vaccine thì sao", conversation_id=cid))
    assert switched["scope"]["id"] == vaccine
    assert kbstore.get_conversation(pg_conn, TENANT, cid)["scope_id"] == vaccine

    stays = _done(_turn(pg_conn, "trực cuối tuần thì sao", conversation_id=cid))
    assert stays["scope"]["id"] == vaccine


def test_done_carries_the_ids_the_fe_needs(pg_conn, monkeypatch):
    """T-23: no transcript round-trip — ``done`` addresses the row directly."""
    _scope_id, _doc, chunk = _answerable(pg_conn)
    ScriptedLLM([f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=cid))
    assert data["conversation_id"] == cid
    assert data["message_id"] == _assistant_rows(pg_conn, cid)[0]["id"]


def test_a_kept_scope_without_evidence_still_refuses(pg_conn, monkeypatch):
    """R-30: an inherited scope goes through candidate grouping, so it can never
    manufacture an answer (B: "no-evidence still refuses")."""
    all_lc, vaccine, _general, _vac = _two_scope_kb(pg_conn)
    kbstore.set_conversation_scope(pg_conn, TENANT, cid := _conversation(pg_conn), vaccine)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "no evidence in the kept scope ⇒ no LLM call"))

    data = _done(_turn(pg_conn, "quy trình mua sắm tài sản cố định", conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert all_lc not in [o["id"] for o in data["scope_options"]]


# ── R-26 / T-19: scope from the account ──────────────────────────────────────


def test_one_business_unit_account_answers_without_asking_back(pg_conn, monkeypatch):
    """R-26 exit criterion #1: one mapped department ⇒ answer in that BU."""
    _all_lc = _scope(pg_conn, label="Long Châu")
    vaccine = _scope(pg_conn, "vaccine", label="Long Châu · Vaccine",
                     aliases=["vaccine"], departments=["LC-VX"])
    _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép chung", scope_ids=[_all_lc])
    vac = _ingest(pg_conn, VACCINE_DOC, title="Nghỉ phép Vaccine", scope_ids=[vaccine])
    vac_chunk = _chunk_with(pg_conn, vac["document_id"], "14 ngày")
    ScriptedLLM([f"Khối Vaccine được nghỉ 14 ngày phép mỗi năm [c:{vac_chunk}]."]
                ).install(monkeypatch)
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày",
                       conversation_id=cid, departments=["LC-VX"]))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert data["scope"]["id"] == vaccine


def test_two_business_unit_account_asks_back(pg_conn, monkeypatch):
    """R-26 exit criterion #2: electing one of the asker's units would be a guess."""
    all_lc = _scope(pg_conn, label="Long Châu", departments=["LC-NT"])
    vaccine = _scope(pg_conn, "vaccine", label="Long Châu · Vaccine",
                     aliases=["vaccine"], departments=["LC-VX"])
    _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép chung", scope_ids=[all_lc])
    _ingest(pg_conn, VACCINE_DOC, title="Nghỉ phép Vaccine", scope_ids=[vaccine])
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "an ask-back must not call the composer"))
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày",
                       conversation_id=cid, departments=["LC-NT", "LC-VX"]))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_SCOPE
    assert sorted(o["id"] for o in data["scope_options"]) == sorted([all_lc, vaccine])


def test_unmapped_department_asks_back(pg_conn, monkeypatch):
    """R-26 exit criterion #3: a department nobody mapped is not a basis."""
    all_lc = _scope(pg_conn, label="Long Châu")
    vaccine = _scope(pg_conn, "vaccine", label="Long Châu · Vaccine", aliases=["vaccine"])
    _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép chung", scope_ids=[all_lc])
    _ingest(pg_conn, VACCINE_DOC, title="Nghỉ phép Vaccine", scope_ids=[vaccine])
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày",
                       conversation_id=cid, departments=["LC-CHUA-ANH-XA"]))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_SCOPE


def test_named_unit_beats_the_account_unit(pg_conn, monkeypatch):
    """ADR-0054 §2: asking about another unit (or on its behalf) must win."""
    all_lc = _scope(pg_conn, label="Long Châu")
    vaccine = _scope(pg_conn, "vaccine", label="Long Châu · Vaccine",
                     aliases=["vaccine"], departments=["LC-VX"])
    general = _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép chung", scope_ids=[all_lc])
    _ingest(pg_conn, VACCINE_DOC, title="Nghỉ phép Vaccine", scope_ids=[vaccine])
    general_chunk = _chunk_with(pg_conn, general["document_id"], "12 ngày")
    ScriptedLLM([f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{general_chunk}]."]
                ).install(monkeypatch)
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "nghỉ phép hằng năm ở Long Châu bao nhiêu ngày",
                       conversation_id=cid, departments=["LC-VX"]))
    assert data["scope"]["id"] == all_lc


# ── R-31 / T-24: section ask-back + budget ───────────────────────────────────


#: R-14 — the tenant's DECLARED general contact, held on the ``other`` ("Khác")
#: category. An ask-back cites nothing, so the owner of a document that merely sat in
#: the retrieved pool is no longer a basis for the contact hint (that was the
#: un-cited-pool defect, spec ``kb-harness-wave-3`` §Context 5). What an ask-back may
#: still hand over is this, said explicitly as the general contact.
GENERAL_CONTACT = "aix@longchau.example.vn"


def _declare_general_contact(conn, contact: str = GENERAL_CONTACT) -> None:
    """Give this tenant a general contact, through the ADMIN door the screen uses."""
    from services.api import _kb_categories_db as catdb
    from services.runtime.ai.kb_contact import TENANT_DEFAULT_SLUG

    catdb.create_category(conn, TENANT, slug=TENANT_DEFAULT_SLUG, label="Khác",
                          owner_contact=contact, owner_department_slug="hr")  # R-25


def _two_case_kb(conn) -> tuple[int, dict]:
    scope_id = _scope(conn, label="Long Châu")
    doc = _ingest(conn, TWO_CASE_DOC, title="Nội quy trực cuối tuần",
                  scope_ids=[scope_id], doc_code="QĐ-2026-900",
                  owner_contact="nhansu@example.com")
    _declare_general_contact(conn)
    return scope_id, doc


def test_two_cases_in_one_scope_ask_which_case(pg_conn, monkeypatch):
    """R-31: closed list of section headings, no LLM call, no backlog row."""
    _scope_id, doc = _two_case_kb(pg_conn)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "a clarify ask-back must not call the composer"))
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "trực cuối tuần được phụ cấp bao nhiêu",
                       conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY
    assert data["tier"] == kb_answer.TIER_CLARIFY
    assert len(data["clarify_options"]) >= 2
    assert set(data["clarify_options"][0]) == {"section_id", "label", "document_title"}
    assert any("chính thức" in o["label"] for o in data["clarify_options"])
    assert any("cộng tác viên" in o["label"].lower() for o in data["clarify_options"])
    # R-14: NOT "nhansu@example.com" — that document was retrieved, never cited, and
    # a contact resolved from the pool is the silent-wrong this wave removes.
    assert data["contact"] == GENERAL_CONTACT
    assert kbstore.list_unanswered(pg_conn, TENANT) == []
    # Persisted, so reopening the conversation offers the same buttons.
    row = _assistant_rows(pg_conn, cid)[0]
    assert row["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY
    assert kb_clarify.options_from_rows(row["clarify_options"])


def test_picking_a_section_answers_from_that_section_only(pg_conn, monkeypatch):
    _scope_id, doc = _two_case_kb(pg_conn)
    cid = _conversation(pg_conn)
    asked = _done(_turn(pg_conn, "trực cuối tuần được phụ cấp bao nhiêu",
                        conversation_id=cid))
    picked = next(o for o in asked["clarify_options"]
                  if "cộng tác viên" in o["label"].lower())
    ctv_chunk = _chunk_with(pg_conn, doc["document_id"], "150.000")
    ScriptedLLM([f"Cộng tác viên thời vụ được phụ cấp 150.000 đồng mỗi ngày [c:{ctv_chunk}]."]
                ).install(monkeypatch)
    ScriptedRewrite(["trực cuối tuần được phụ cấp bao nhiêu"]).install(monkeypatch)

    data = _done(_turn(pg_conn, "trực cuối tuần được phụ cấp bao nhiêu",
                       conversation_id=cid, section_id=picked["section_id"]))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert "150.000" in data["reply"]
    assert [c["chunk_id"] for c in data["citations"]] == [ctv_chunk]


def test_an_unknown_section_refuses_instead_of_widening(pg_conn, monkeypatch):
    """Fail-closed: a forged ``section_id`` must not fall back to the whole scope."""
    _two_case_kb(pg_conn)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "an unknown section must not reach the composer"))
    cid = _conversation(pg_conn)

    data = _done(_turn(pg_conn, "trực cuối tuần được phụ cấp bao nhiêu",
                       conversation_id=cid, section_id=987654))
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["citations"] == []


def test_the_sixth_ask_back_stops_with_a_contact_hint(pg_conn, monkeypatch):
    """R-31 exit criterion #3: five ask-backs is the budget; the 6th hands over."""
    _two_case_kb(pg_conn)
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: pytest.fail(
        "the ask-back path must not call the composer"))
    ScriptedRewrite(["trực cuối tuần được phụ cấp bao nhiêu"] * 10).install(monkeypatch)
    cid = _conversation(pg_conn)

    verdicts = [
        _done(_turn(pg_conn, "trực cuối tuần được phụ cấp bao nhiêu",
                    conversation_id=cid))["verdict"]
        for _ in range(kb_clarify.MAX_CLARIFY)
    ]
    assert verdicts == [kb_answer.VERDICT_NEEDS_CLARIFY] * kb_clarify.MAX_CLARIFY

    data = _done(_turn(pg_conn, "trực cuối tuần được phụ cấp bao nhiêu",
                       conversation_id=cid))
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED
    assert data["tier"] == kb_answer.TIER_ASK_LIMIT
    assert kbcopy.ASK_BACK_LIMIT_REPLY.split(".")[0] in data["reply"]
    # R-14: the hand-over hint comes from the tenant's DECLARED general contact (the
    # turn cited nothing), and the reply SAYS it is the general one — otherwise a
    # fallback address reads as "the team that owns your question".
    assert data["contact"] == GENERAL_CONTACT
    assert kb_persona.GENERIC_CONTACT_NOTE.strip() in data["reply"]
    # A question asked about six times and never answered IS a documentation gap.
    assert kbstore.list_unanswered(pg_conn, TENANT)[0]["reason"] == \
        kb_answer.REASON_ASK_BACK_LIMIT


def test_answering_once_resets_the_ask_back_budget(pg_conn, monkeypatch):
    """"Consecutive since the last answered turn" — not a lifetime counter."""
    cid = _conversation(pg_conn)
    for _ in range(kb_clarify.MAX_CLARIFY):
        kbstore.insert_message(pg_conn, TENANT, cid, role="assistant", content="?",
                               verdict=kb_answer.VERDICT_NEEDS_CLARIFY,
                               tier=kb_answer.TIER_CLARIFY)
    assert kbstore.count_ask_backs(pg_conn, TENANT, cid,
                                   verdicts=kb_clarify.ASK_BACK_VERDICTS) == 5
    kbstore.insert_message(pg_conn, TENANT, cid, role="assistant", content="ok",
                           verdict=kb_answer.VERDICT_ANSWERED,
                           tier=kb_answer.TIER_COMPOSER)
    assert kbstore.count_ask_backs(pg_conn, TENANT, cid,
                                   verdicts=kb_clarify.ASK_BACK_VERDICTS) == 0


def test_scope_ask_backs_count_towards_the_same_budget(pg_conn):
    """From the user's side "which unit?" and "which case?" are the same
    experience, so R-31 caps them together."""
    cid = _conversation(pg_conn)
    for verdict in (kb_answer.VERDICT_NEEDS_SCOPE, kb_answer.VERDICT_NEEDS_CLARIFY,
                    kb_answer.VERDICT_NEEDS_SCOPE):
        kbstore.insert_message(pg_conn, TENANT, cid, role="assistant", content="?",
                               verdict=verdict, tier=kb_answer.TIER_SCOPE)
    assert kbstore.count_ask_backs(pg_conn, TENANT, cid,
                                   verdicts=kb_clarify.ASK_BACK_VERDICTS) == 3
