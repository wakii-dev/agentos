"""R-5 follow-up — asking an APPROVED way of asking verbatim answers at T1 (T-10, J2).

Slice 1-E gave every approved formulation of an FAQ its own vector, so the employee's
paraphrase now FINDS the right FAQ (``kb_faq_variant``, ``FaqHit.matched_text``). The
half it could not reach was one line in another slice's file: the near-exact test still
compared the question against the FAQ's CANONICAL wording
(``kb-harness-hardening-stage-1-E-done.md`` §9.1). Consequence — an employee who typed
an approved paraphrase word for word got the right FAQ and then the D-4 detour anyway:
the curated answer became mere T2 evidence, so the turn paid for a composer call and
the recall R-5 bought was handed straight back to that one canonical wording.

This suite drives the REAL cascade end to end on real Postgres + pgvector (no verifier
double, no retrieval double) and pins:

* asking the approved paraphrase VERBATIM ⇒ ``T1_faq``, verdict ``answered``, the
  curated answer contiguous in the reply, no model call at all;
* asking the canonical question still does the same (the fix cannot be a swap);
* a merely RELATED question still takes the D-4 detour (the fix is not a widening);
* and the unit truth under it: near-exactness is judged against the formulation that
  MATCHED, which for a pre-``kb_faq_variant`` row shape is still the canonical one.

The embedder is the deterministic mock (``conftest`` sets
``AGENTOS_EMBEDDING_BACKEND=mock``): hash-derived vectors, so two DIFFERENT texts are
near-orthogonal. The paraphrase here therefore shares NO content word with the
canonical question — a T1 hit for it can only have come from the variant's own vector
AND from the near-exact test reading ``matched_text``.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_answer_stages
from services.runtime.ai import kb_faq_evidence as faq_evidence
from services.runtime.ai import kb_rewrite
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge import faq_store

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

POLICY = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm.
"""

#: The FAQ as HR curated it.
CANONICAL = "Được nghỉ bao nhiêu ngày phép mỗi năm?"
#: An APPROVED way of asking the same thing, sharing no content word with the
#: canonical question — exactly the shape report G5(a) was about.
APPROVED = "Chế độ ngơi tính theo tháng ra sao?"
#: Related, but not this FAQ's question: must stay on the D-4 (T2 evidence) path.
RELATED = "thủ tục xin thôi việc gồm những giấy tờ gì"
ANSWER = "Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm."


# ── doubles (only so the T2 detour cannot reach an endpoint) ─────────────────


class _NeverComposer:
    """``complete_stream`` double that RECORDS and streams one cited sentence.

    Installed on purpose: with the fix the composer is never called, and with the
    fix reverted the turn takes the D-4 detour — this keeps that detour off a real
    endpoint while making "was the model called?" an assertion rather than a hope.
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "_NeverComposer":
        outer = self

        def fake(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            text = "Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:1]."
            return iter([
                {"type": "text", "text": text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake)
        return self


class _AllowGuard:
    """Guard double: allow every input and every output (the guard is not under test)."""

    def complete(self, *, feature: str, **_kwargs):  # noqa: ANN001 — mirrors LLMService
        return SimpleNamespace(text='{"label":"allow","category":"none"}',
                               model="gemma4:e4b", provider="openai_compat")


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    monkeypatch.setattr(
        kb_answer_stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture(autouse=True)
def _guard(monkeypatch):
    from services.runtime.ai.guard import engine

    monkeypatch.setattr(engine, "_llm_service", lambda: _AllowGuard())
    monkeypatch.setattr(engine, "_redis", lambda: None)


@pytest.fixture(autouse=True)
def _no_condition_audit(monkeypatch):
    """R-10 belongs to its own suite; a T2 detour here must not reach its endpoint."""
    from services.runtime.ai import kb_condition_audit

    monkeypatch.setattr(kb_condition_audit, "augment", lambda *a, **k: None)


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


def _section(conn, document_id: int) -> tuple[int, str]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, section_path FROM kb_section WHERE document_id = %s "
                    "ORDER BY ord LIMIT 1", (document_id,))
        row = cur.fetchone()
    assert row, f"document {document_id} has no section"
    return int(row["id"]), str(row["section_path"] or "")


def _seed(conn, *, paraphrases: list[str]) -> dict:
    """One ready document + one PUBLISHED FAQ, written through the real stores.

    Applicability is inherited from the document exactly as ``faq_publish`` does it —
    an FAQ without it is unservable by design (R-17), so skipping it would test
    nothing. ``insert_faq`` is the seam that derives the ``kb_faq_variant`` vectors.
    """
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    scope_id = _scope(conn)
    doc = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=POLICY, title="Nghỉ phép",
        scope_ids=[scope_id], audience=[{"kind": "all"}], doc_code="QĐ-2026-015",
        owner_contact="nhansu@example.com")
    section_id, section_path = _section(conn, doc["document_id"])
    faq_id = faq_store.insert_faq(
        conn, TENANT, question=CANONICAL, answer=ANSWER, answer_spans=[ANSWER],
        paraphrases=paraphrases, document_id=doc["document_id"],
        section_id=section_id, section_path=section_path, status="published",
        published_by="gate:test", embedding=faq_store.embed_question(CANONICAL))
    faq_store.write_applicability(conn, TENANT, faq_id, [scope_id])
    conn.commit()
    return {"faq_id": faq_id, "scope_id": scope_id, "document_id": doc["document_id"]}


def _conversation(conn) -> str:
    from services.runtime.ai import kb_answer_store as store

    return store.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question: str) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER,
        conversation_id=_conversation(conn), question=question,
        groups=list(GROUPS), roles=list(ROLES)))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


# ── the fix ──────────────────────────────────────────────────────────────────


def test_asking_an_approved_way_of_asking_verbatim_is_answered_at_t1(
        pg_conn, monkeypatch):
    """RED when ``is_near_exact`` is handed ``faq.question`` instead of
    ``faq.matched_text``: the FAQ is still found (R-5) but the turn drops to T2."""
    _seed(pg_conn, paraphrases=[APPROVED])
    composer = _NeverComposer().install(monkeypatch)

    data = _done(_turn(pg_conn, APPROVED))

    assert data["tier"] == kb_answer.TIER_FAQ
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    # The curated text is contiguous in the reply — the persona only wraps it (R-32).
    assert ANSWER in data["reply"]
    # T1 is LLM-free: not one composer call was made.
    assert composer.calls == []
    assert data["citations"], "a T1 answer still shows its source"


def test_the_canonical_question_still_answers_at_t1(pg_conn, monkeypatch):
    """The fix must not SWAP which wording works: ``matched_text`` is the canonical
    question whenever that is what matched."""
    _seed(pg_conn, paraphrases=[APPROVED])
    composer = _NeverComposer().install(monkeypatch)

    data = _done(_turn(pg_conn, CANONICAL))

    assert data["tier"] == kb_answer.TIER_FAQ
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert composer.calls == []


def test_a_merely_related_question_still_takes_the_d4_detour(pg_conn, monkeypatch):
    """Not a widening: a question that is NOT one of the approved formulations must
    not be served curated prose verbatim — there is no verifier after T1 (TD-0323)."""
    _seed(pg_conn, paraphrases=[APPROVED])
    _NeverComposer().install(monkeypatch)

    data = _done(_turn(pg_conn, RELATED))

    assert data["tier"] != kb_answer.TIER_FAQ


def test_an_faq_with_no_approved_formulations_is_unchanged(pg_conn, monkeypatch):
    """A corpus whose R-5 backfill has not run: ``matched_text`` is ``""`` ⇒ the
    canonical question is used, i.e. byte-for-byte the pre-fix behaviour."""
    _seed(pg_conn, paraphrases=[])
    composer = _NeverComposer().install(monkeypatch)

    assert _done(_turn(pg_conn, CANONICAL))["tier"] == kb_answer.TIER_FAQ
    assert composer.calls == []


# ── the unit under it ────────────────────────────────────────────────────────


class TestTheFormulationThatIsJudged:
    def test_the_matched_formulation_is_the_one_compared(self):
        """``matched_text`` wins; it is the row's own approved wording (R-5)."""
        hit = router.FaqHit(
            id=1, question=CANONICAL, answer=ANSWER, score=0.99, document_id=1,
            doc_code="Q", title="t", section_path="p", effective_from=None,
            owner_contact="", matched_question=APPROVED, matched_text=APPROVED)
        assert faq_evidence.is_near_exact(
            hit.matched_question or "", hit.matched_text or hit.question) is True
        # Judged against the canonical wording the SAME hit is not near-exact —
        # which is precisely the latency the fix removes.
        assert faq_evidence.is_near_exact(
            hit.matched_question or "", hit.question) is False

    def test_a_pre_variant_row_shape_falls_back_to_the_canonical_question(self):
        hit = router.FaqHit(
            id=1, question=CANONICAL, answer=ANSWER, score=0.99, document_id=1,
            doc_code="Q", title="t", section_path="p", effective_from=None,
            owner_contact="", matched_question=CANONICAL, matched_text="")
        assert (hit.matched_text or hit.question) == CANONICAL
        assert faq_evidence.is_near_exact(
            hit.matched_question or "", hit.matched_text or hit.question) is True

    def test_the_cascade_reads_the_matched_formulation(self):
        """Wiring pin: the one line in ``kb_answer_stages.t1_faq`` that decides
        verbatim-vs-evidence must consult ``matched_text``."""
        import inspect

        source = inspect.getsource(kb_answer_stages.t1_faq)
        assert "faq.matched_text or faq.question" in source
