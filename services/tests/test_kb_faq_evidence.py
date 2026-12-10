"""FAQ as EVIDENCE, not a boxed answer — spec ``kb-faq-as-evidence`` (B's D-4).

Two things are proven here:

1. **T1 answers VERBATIM only for a near-exact question.** The gate that admits a
   FAQ at all (``router.faq_hit_is_unambiguous``) is UNCHANGED; the near-exact bar
   (:data:`kb_faq_evidence.TAU_FAQ_NEAR_EXACT`) is a stricter conjunct on top, so
   the verbatim set can only SHRINK — never admit something it refused before.
2. **A merely RELATED FAQ grounds T2 instead.** Its source section is pinned into
   the evidence pool, the composer writes in the asker's own shape, and the
   deterministic verifier still proves every figure. No second LLM path exists:
   the turn goes through the same ``T2_composer`` tier as any other answer.

Plus the FAQ serving predicate now reads the reader's VISIBLE tenant set
(ADR-0067): a subsidiary sees the holding company's FAQ, never a sibling's.

Lane: the PG fidelity lane (``pg_conn``) with the mock embedding backend, same as
``test_kb_answer_cascade.py``. Mock vectors are deterministic per TEXT, which is
what makes the "related FAQ" case constructible without a real model: a FAQ row is
stored with the embedding of the ASKED wording while its ``question`` column keeps
a DIFFERENT wording, so cosine is 1.0 (clears ``TAU_FAQ``) while the content-word
overlap lands in the evidence band. That is the same vector-pinning trick
``test_kb_frt_parent.py`` uses, and it isolates the thing under test (the overlap
axis) from embedding noise.

Red when the fix is reverted:

* drop the near-exact branch in ``kb_answer_stages.t1_faq`` ⇒ the related-FAQ
  tests see ``T1_faq`` verbatim again;
* drop the merge in ``kb_answer_stages.retrieve`` ⇒ no ``faq_pinned`` passage
  reaches the composer and the pinned-evidence tests fail;
* revert the ``faq_pinned`` arm of the support gate in ``kb_answer`` ⇒
  ``…pinned_evidence_alone_can_answer`` refuses;
* revert either ``_FAQ_SQL`` tenant predicate ⇒ the parent-visibility test loses
  its row (and a sibling leak would fail the isolation tests);
* relax the verifier ⇒ ``…ungrounded_figure_still_fails`` passes an invented number;
* revert ``rank_by`` in ``kb_faq_evidence.pinned_hits`` (#2982) ⇒ a long section pins
  its preamble and ``…reaches_past_the_preamble…`` fails.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_faq_evidence as evidence
from services.runtime.ai import kb_rewrite
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.kb_answer_verify import verify_answer
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor, _embed_text

TENANT = "fptshop"
SIBLING = "long_chau"
PARENT = "frt"
USER = "nv.fptshop"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

#: One figure, one section — the composer's only legitimate source of "12".
LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""

#: The published FAQ's own wording.
FAQ_Q = "Nhân viên được nghỉ phép năm bao nhiêu ngày?"
FAQ_SPAN = "Nhân viên được nghỉ 12 ngày phép mỗi năm."

#: Asked wordings and their MEASURED overlap against :data:`FAQ_Q`
#: (``router.faq_overlap``), one per band. Pinned as constants so a change to the
#: word-splitting rules shows up here instead of silently moving a test's band.
ASKED_EXACT = FAQ_Q                                        # 1.000 → verbatim
ASKED_NEAR = "nhân viên được nghỉ phép bao nhiêu ngày"     # 0.875 → verbatim
ASKED_RELATED = "nghỉ phép năm được mấy ngày"              # 0.444 → T2 + evidence
ASKED_FAR = "nghỉ phép mấy ngày"                           # 0.333 → plain T2


# ── doubles ─────────────────────────────────────────────────────────────────


class ScriptedLLM:
    """``LLMService.complete_stream`` → a scripted reply; records every call."""

    def __init__(self, texts: list[str] | None = None) -> None:
        self.texts = list(texts or [])
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedLLM":
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            if not outer.texts:
                raise AssertionError("LLM was called but no reply was scripted")
            text = outer.texts[min(len(outer.calls) - 1, len(outer.texts) - 1)]
            return iter([
                {"type": "text", "text": text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)
        return self


class ForbiddenLLM:
    """Fails the test if the cascade calls a model at all (the T1 assertion)."""

    def install(self, monkeypatch) -> None:
        def fake(self, **kwargs):  # noqa: ANN001
            raise AssertionError("a near-exact T1 answer must not call the LLM")

        monkeypatch.setattr(LLMService, "complete_stream", fake)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    """Rewrite OFF: it is a second, independent model call whose own behaviour is
    covered elsewhere; leaving it live would shift the scripted call indices."""
    monkeypatch.setattr(
        kb_rewrite, "_complete",
        lambda **kwargs: pytest.fail("these tests must not call the rewrite LLM"))
    monkeypatch.setattr(
        stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture(autouse=True)
def _no_guard(monkeypatch):
    """The content guard needs a model endpoint; these tests are about the FAQ
    tier, so both directions are stubbed to ``allow`` at the one shared seam."""
    from services.runtime.ai import guard as guard_mod

    allow = guard_mod.GuardVerdict(action="allow", category="", direction="input",
                                   source="fastpath", policy_version=0)
    monkeypatch.setattr(kb_answer, "check_input", lambda *a, **k: allow)
    from services.runtime.ai import kb_answer_progressive as prog

    monkeypatch.setattr(
        prog, "check_output",
        lambda *a, **k: guard_mod.GuardVerdict(
            action="allow", category="", direction="output", source="fastpath",
            policy_version=0))


# ── seeding ─────────────────────────────────────────────────────────────────


def _scope(conn, tenant: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, None, f"{tenant}·all"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, tenant: str, markdown: str = LEAVE_DOC, *, title: str = "Nghỉ phép",
            doc_code: str = "QĐ-2026-015") -> dict:
    scope_id = _scope(conn, tenant)
    doc = KnowledgeIngestor(conn, tenant).ingest_document(
        collection_name="policy", markdown=markdown, title=title, doc_code=doc_code,
        scope_ids=[scope_id], audience=[{"kind": "all"}],
        owner_contact="nhansu@example.com")
    return {"document_id": int(doc["document_id"]), "scope_id": scope_id}


def _section_of(conn, document_id: int, needle: str) -> tuple[int, int]:
    """``(section_id, chunk_id)`` of the chunk that actually carries ``needle``.

    The real publish gate grounds a FAQ to a section this way, so the fixture
    mirrors it rather than inventing an id (``test_kb_answer_cache_wiring`` asserts
    the gate leaves ``section_id`` non-NULL).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, section_id FROM kb_chunk WHERE document_id=%s AND text LIKE %s "
            "ORDER BY ord LIMIT 1", (document_id, f"%{needle}%"))
        row = cur.fetchone()
    assert row is not None and row["section_id"] is not None, "fixture: no grounded chunk"
    return int(row["section_id"]), int(row["id"])


def _faq(conn, tenant: str, *, question: str, embed_as: str, document_id: int,
         section_id: int, scope_ids: list[int], span: str = FAQ_SPAN) -> int:
    """A published FAQ whose EMBEDDING is that of ``embed_as``.

    ``embed_as == question`` is the ordinary case. Passing a different string is
    how a "related" hit is constructed: cosine 1.0 against the asked wording (so
    ``TAU_FAQ`` is cleared the way a real e5 near-neighbour would clear it) while
    the content-word overlap against ``question`` stays in the evidence band.
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq (tenant_id, question, answer, answer_spans, "
            "source_document_id, section_id, section_path, status, published_by, "
            "embedding) VALUES (%s, %s, %s, %s, %s, %s, %s, 'published', 'gate:v1', %s) "
            "RETURNING id",
            (tenant, question, span, json.dumps([span]), document_id, section_id,
             "Điều 5", json.dumps(_embed_text(embed_as, kind="passage"))))
        faq_id = int(cur.fetchone()["id"])
        for scope_id in scope_ids:
            cur.execute(
                "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, "
                "tenant_id) VALUES ('faq', %s, %s, %s)", (faq_id, scope_id, tenant))
    conn.commit()
    return faq_id


def _fixture(conn, *, question: str = FAQ_Q, embed_as: str, tenant: str = TENANT) -> dict:
    doc = _ingest(conn, tenant)
    section_id, chunk_id = _section_of(conn, doc["document_id"], "12 ngày phép")
    faq_id = _faq(conn, tenant, question=question, embed_as=embed_as,
                  document_id=doc["document_id"], section_id=section_id,
                  scope_ids=[doc["scope_id"]])
    return {**doc, "section_id": section_id, "chunk_id": chunk_id, "faq_id": faq_id}


def _turn(conn, question: str, *, tenant: str = TENANT, conversation_id: str | None = None,
          user: str = USER) -> dict:
    cid = conversation_id or kbstore.create_conversation(conn, tenant, user, title="")
    events = list(run_kb_turn(
        conn, tenant_id=tenant, user_sub=user, conversation_id=cid, question=question,
        groups=list(GROUPS), roles=list(ROLES)))
    return next(e["data"] for e in events if e["event"] == "done")


# ══════════════════════════════════════════════════════════════════════════
# R-1 — the near-exact bar is a pure, documented, STRICTER conjunct
# ══════════════════════════════════════════════════════════════════════════


def test_the_bar_is_high_relative_to_the_admission_gate():
    """A documented constant, and genuinely "high": measured at 2.3x the gate that
    merely admits a FAQ, and above the p75 (0.714) of accepted paraphrases."""
    assert evidence.TAU_FAQ_NEAR_EXACT == 0.80
    assert evidence.TAU_FAQ_NEAR_EXACT >= 2 * router.FAQ_MIN_OVERLAP
    assert evidence.TAU_FAQ_NEAR_EXACT > 0.714


@pytest.mark.parametrize("asked", [ASKED_EXACT, ASKED_NEAR])
def test_a_near_exact_wording_is_still_verbatim(asked):
    assert evidence.is_near_exact(asked, FAQ_Q) is True


@pytest.mark.parametrize("asked", [ASKED_RELATED, ASKED_FAR])
def test_a_merely_related_wording_is_not_near_exact(asked):
    assert evidence.is_near_exact(asked, FAQ_Q) is False


def test_the_bands_are_where_the_fixtures_claim_they_are():
    """Pins the MEASURED overlap of each fixture wording, so a change to the
    word-splitting rules fails here instead of silently re-banding a test."""
    assert router.faq_overlap(ASKED_EXACT, FAQ_Q) == 1.0
    assert round(router.faq_overlap(ASKED_NEAR, FAQ_Q), 3) == 0.875
    assert round(router.faq_overlap(ASKED_RELATED, FAQ_Q), 3) == 0.444
    assert round(router.faq_overlap(ASKED_FAR, FAQ_Q), 3) == 0.333
    # ASKED_RELATED clears the UNCHANGED admission gate, ASKED_FAR does not —
    # which is why only the former contributes evidence.
    assert router.faq_overlap(ASKED_RELATED, FAQ_Q) >= router.FAQ_MIN_OVERLAP
    assert router.faq_overlap(ASKED_FAR, FAQ_Q) < router.FAQ_MIN_OVERLAP


def test_the_bar_is_not_the_degenerate_identical_set_rule():
    """0.875 passing is the point: a question that differs by one content word is
    still the SAME question. Measured rejection of bar 1.0 (precision 71.4% vs
    80.0%) lives in the constant's docstring."""
    assert evidence.is_near_exact(ASKED_NEAR, FAQ_Q)
    assert router.faq_overlap(ASKED_NEAR, FAQ_Q) < 1.0


def test_near_exact_is_a_conjunct_never_a_relaxation():
    """The verbatim set must be a strict SUBSET of what the old gate served: for
    every wording, near-exact ⇒ the admission gate also accepts it."""
    rows = [{"id": 1, "question": FAQ_Q, "answer": FAQ_SPAN, "sim": 0.99}]
    for asked in (ASKED_EXACT, ASKED_NEAR, ASKED_RELATED, ASKED_FAR):
        if evidence.is_near_exact(asked, FAQ_Q):
            assert router.faq_hit_is_unambiguous(asked, rows) is True


def test_a_self_asked_faq_is_always_near_exact():
    """The primary recall leg pays ZERO: a FAQ asked in its own words has Jaccard
    1.0 by construction (measured: 2225/2225 accepted self-probes at exactly 1.0)."""
    for question in (FAQ_Q, "Đường link để tạo đơn nghỉ phép là gì?",
                     "Lương tính bao nhiêu ngày nếu sinh thường?"):
        assert router.faq_overlap(question, question) == 1.0
        assert evidence.is_near_exact(question, question) is True


def test_an_empty_side_is_never_near_exact():
    assert evidence.is_near_exact("", FAQ_Q) is False
    assert evidence.is_near_exact(FAQ_Q, "") is False
    assert evidence.is_near_exact("   ", FAQ_Q) is False


# ══════════════════════════════════════════════════════════════════════════
# R-2 — merge / remember are pure and lossless
# ══════════════════════════════════════════════════════════════════════════


def _hit(chunk_id: int, **over):
    base = {"chunk_id": chunk_id, "document_id": 7, "text": "t", "score": 0.016,
            "fts_rank": 2, "vector_rank": 1, "scope_ids": [1]}
    base.update(over)
    return base


def test_merge_puts_pinned_first_and_keeps_every_retrieved_candidate():
    hits = [_hit(1), _hit(2)]
    out = evidence.merge(hits, [_hit(9, faq_pinned=5, fts_rank=None)])
    assert [h["chunk_id"] for h in out] == [9, 1, 2]
    assert out[0]["faq_pinned"] == 5


def test_merge_never_duplicates_a_chunk_and_keeps_its_measured_ranks():
    """A pinned chunk the retriever ALSO returned keeps its real measurements and
    only gains provenance — the verifier builds ``by_id`` as a dict, so a duplicate
    ``chunk_id`` would make "which text grounds this" ambiguous."""
    hits = [_hit(1, score=0.031, fts_rank=3)]
    out = evidence.merge(hits, [_hit(1, faq_pinned=5, score=0.999, fts_rank=None)])
    assert [h["chunk_id"] for h in out] == [1]
    assert out[0]["score"] == 0.031 and out[0]["fts_rank"] == 3   # measured, not pinned
    assert out[0]["faq_pinned"] == 5                              # provenance added


def test_merge_without_a_pin_is_the_identity():
    hits = [_hit(1), _hit(2)]
    assert evidence.merge(hits, []) == hits


def test_remember_round_trips_on_the_turn():
    turn = SimpleNamespace()
    assert evidence.pinned_faq(turn) is None
    faq = router.FaqHit(id=3, question=FAQ_Q, answer="a", score=0.9, document_id=1,
                        doc_code="d", title="t", section_path="s", effective_from=None,
                        owner_contact="", section_id=11)
    evidence.remember(turn, faq)
    assert evidence.pinned_faq(turn) is faq


def test_a_faq_without_a_section_pins_nothing(pg_conn):
    """Degrade, never fail: a legacy row with no section leaves the turn on
    retrieval alone instead of raising."""
    faq = router.FaqHit(id=3, question=FAQ_Q, answer="a", score=0.9, document_id=1,
                        doc_code="d", title="t", section_path="s", effective_from=None,
                        owner_contact="", section_id=None)
    assert evidence.pinned_hits(pg_conn, TENANT, faq) == []


# ══════════════════════════════════════════════════════════════════════════
# R-2 — boundary shape: a pinned hit is indistinguishable from a retrieved one
# ══════════════════════════════════════════════════════════════════════════


def test_a_pinned_hit_carries_exactly_the_retrieval_hit_shape(pg_conn):
    """Boundary contract (§8.5): the citation builder, the verifier's ``by_id`` and
    the cache all read ONE hit shape. Compared key-by-key against the producer,
    ``hybrid._row_to_hit``, so a new retrieval key cannot silently skip the pin."""
    from services.runtime.knowledge.hybrid import _row_to_hit

    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    faq = router.FaqHit(
        id=fx["faq_id"], question=FAQ_Q, answer=FAQ_SPAN, score=0.99,
        document_id=fx["document_id"], doc_code="QĐ-2026-015", title="Nghỉ phép",
        section_path="Điều 5", effective_from=None, owner_contact="",
        section_id=fx["section_id"])
    pinned = evidence.pinned_hits(pg_conn, TENANT, faq)

    assert len(pinned) == 1
    hit = pinned[0]
    reference = _row_to_hit({"chunk_id": 1, "document_id": 1, "text": "x"})
    assert set(reference) - set(hit) == set(), "a pinned hit is missing retrieval keys"
    assert set(hit) - set(reference) == {"faq_pinned", "section_id"}

    # Every provenance field is REAL, not synthesised.
    assert hit["chunk_id"] == fx["chunk_id"]
    assert hit["document_id"] == fx["document_id"]
    assert hit["section_id"] == fx["section_id"]
    assert hit["doc_code"] == "QĐ-2026-015" and hit["title"] == "Nghỉ phép"
    assert hit["tenant_id"] == TENANT
    assert "12 ngày phép" in hit["text"]
    assert hit["scope_ids"] == [fx["scope_id"]], "unlabelled evidence ⇒ no_evidence"
    assert hit["faq_pinned"] == fx["faq_id"]
    # Not a retrieval measurement: no invented leg ranks, and a rank-1 RRF score.
    assert hit["fts_rank"] is None and hit["vector_rank"] is None
    assert hit["score"] == pytest.approx(evidence._rank_one_score())
    assert hit["score"] > kb_answer.min_rrf_score()


def test_the_pinned_figure_is_provable_from_the_original_text(pg_conn):
    """R-3 as a property: every figure in the FAQ's APPROVED span is groundable in
    the pinned section chunks — measured 1246/1246 (100%) on the real corpus, so
    pinning the section subsumes the approved spans and the verifier needs no
    relaxation."""
    from services.runtime.ai.kb_answer_verify import _claim_set

    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    faq = router.FaqHit(
        id=fx["faq_id"], question=FAQ_Q, answer=FAQ_SPAN, score=0.99,
        document_id=fx["document_id"], doc_code=None, title="", section_path="",
        effective_from=None, owner_contact="", section_id=fx["section_id"])
    pinned = evidence.pinned_hits(pg_conn, TENANT, faq)
    source = " \n ".join(str(h["text"]) for h in pinned)
    assert _claim_set(FAQ_SPAN) <= _claim_set(source)
    assert "12" in _claim_set(FAQ_SPAN)        # the case is not vacuous


# ══════════════════════════════════════════════════════════════════════════
# #2982 — a LONG section pins the chunks that carry the FAQ, not its first ones
# ══════════════════════════════════════════════════════════════════════════

#: A whole-document section (OCR / unstructured ingest): preamble first, the
#: answering clause at ord 4 — the shape of dev doc 371, where the head-by-ord cut
#: pinned "Điều 1–4" for the FAQ "Thời gian thử việc tối đa … bao lâu?".
_PREAMBLE = ["Điều 1. Mục đích. Quy định này thống nhất quản lý hợp đồng.",
             "Điều 2. Đối tượng áp dụng: toàn thể cán bộ nhân viên Công ty.",
             "Điều 3. Giải thích từ ngữ: hợp đồng, người lao động, hai bên.",
             "Điều 4. Nguyên tắc ký kết hợp đồng theo quy định pháp luật."]
_PROBATION = "Điều 9. Thời gian thử việc không quá 60 ngày đối với chức danh cao."
_PROBATION_FAQ = ("Thời gian thử việc tối đa là bao lâu?",
                  "Không quá 60 ngày đối với công việc có chức danh cao.")


def _rows(texts: list[str]) -> list[dict]:
    return [{"chunk_id": i, "text": t} for i, t in enumerate(texts)]


def test_a_long_section_keeps_the_chunk_carrying_the_faq_figure():
    rows = _rows(_PREAMBLE + [_PROBATION])
    chosen = evidence.rank_section_rows(rows, "\n".join(_PROBATION_FAQ), 3)
    assert chosen[0]["text"] == _PROBATION
    assert len(chosen) == 3


def test_without_figures_the_shared_content_words_decide():
    rows = _rows(_PREAMBLE + ["Điều 7. Hồ sơ nghỉ thai sản gồm giấy khai sinh của con."])
    chosen = evidence.rank_section_rows(
        rows, "Hồ sơ nghỉ thai sản gồm những gì?\nGiấy khai sinh của con.", 2)
    assert chosen[0]["chunk_id"] == 4


def test_a_section_within_the_budget_is_returned_whole_and_in_order():
    rows = _rows(_PREAMBLE[:2] + [_PROBATION])
    assert evidence.rank_section_rows(rows, "\n".join(_PROBATION_FAQ), 3) == rows


def test_nothing_to_rank_by_keeps_the_head_of_the_section():
    rows = _rows(_PREAMBLE + [_PROBATION])
    assert evidence.rank_section_rows(rows, "", 3) == rows[:3]


def test_equal_support_keeps_section_order():
    rows = _rows(["không liên quan một", "không liên quan hai", "không liên quan ba",
                  "không liên quan bốn"])
    chosen = evidence.rank_section_rows(rows, "thử việc bao lâu", 2)
    assert [r["chunk_id"] for r in chosen] == [0, 1]


def test_pinned_hits_reaches_past_the_preamble_of_a_long_section(pg_conn):
    """Through the real SQL door: the answering chunk sits at ord 4 of one
    section, behind four preamble chunks, and the pin still carries it."""
    doc = _ingest(pg_conn, TENANT, markdown="Quy định hợp đồng.\n\n" + _PROBATION,
                  title="Hợp đồng", doc_code="QĐ-HĐ")
    section_id, chunk_id = _section_of(pg_conn, doc["document_id"], "thử việc")
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET ord = ord + 100 WHERE document_id = %s",
                    (doc["document_id"],))
        for ord_, text in enumerate(_PREAMBLE):
            cur.execute(
                "INSERT INTO kb_chunk (document_id, ord, text, embedding, metadata, "
                "section_path, page_from, section_id, status, doc_title) "
                "SELECT document_id, %s, %s, embedding, metadata, section_path, "
                "page_from, section_id, status, doc_title FROM kb_chunk WHERE id = %s",
                (ord_, text, chunk_id))
    pg_conn.commit()
    faq = router.FaqHit(
        id=99, question=_PROBATION_FAQ[0], answer=_PROBATION_FAQ[1], score=0.95,
        document_id=doc["document_id"], doc_code="QĐ-HĐ", title="Hợp đồng",
        section_path="", effective_from=None, owner_contact="", section_id=section_id)

    pinned = evidence.pinned_hits(pg_conn, TENANT, faq)

    assert len(pinned) == evidence.MAX_PINNED_CHUNKS
    assert pinned[0]["chunk_id"] == chunk_id, "the clause answering the FAQ is pinned first"


# ══════════════════════════════════════════════════════════════════════════
# R-1/R-2 through the REAL cascade
# ══════════════════════════════════════════════════════════════════════════


def test_a_near_exact_question_is_still_answered_verbatim_with_no_llm(pg_conn, monkeypatch):
    """Unchanged behaviour, and the reason the fast path still exists."""
    ForbiddenLLM().install(monkeypatch)
    fx = _fixture(pg_conn, embed_as=ASKED_EXACT)

    data = _turn(pg_conn, ASKED_EXACT)

    assert data["tier"] == kb_answer.TIER_FAQ
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert FAQ_SPAN in data["reply"], "the curated answer stays byte-for-byte (R-32)"
    assert data["citations"][0]["faq_id"] == fx["faq_id"]


def test_a_related_question_is_not_answered_verbatim(pg_conn, monkeypatch):
    """The core of D-4: the FAQ is RELATED, so its prose must not be served as the
    answer. RED when the near-exact branch is removed (tier becomes ``T1_faq``)."""
    fx = _fixture(pg_conn, embed_as=ASKED_RELATED)
    llm = ScriptedLLM([f"Nhân viên được nghỉ 12 ngày phép mỗi năm. [c:{fx['chunk_id']}]"])
    llm.install(monkeypatch)

    data = _turn(pg_conn, ASKED_RELATED)

    assert data["tier"] != kb_answer.TIER_FAQ, "a related FAQ must not answer verbatim"
    assert data["tier"] == kb_answer.TIER_COMPOSER, "and it must reuse the T2 path"
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert llm.calls, "T2 composed the answer (one path, no second LLM route)"


def test_a_related_faq_pins_its_source_section_into_the_composer_prompt(pg_conn, monkeypatch):
    """The FAQ contributes its LOCATION, never its prose: the pinned chunk appears
    in ``<kb_context>`` and the FAQ's own answer text does not arrive as a model
    instruction. RED when the merge in ``retrieve`` is removed."""
    fx = _fixture(pg_conn, embed_as=ASKED_RELATED)
    llm = ScriptedLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm. [c:{fx['chunk_id']}]"])
    llm.install(monkeypatch)
    seen: list[list[dict]] = []
    original = stages.compose

    def spy(turn, hits, **kwargs):
        seen.append(list(hits))
        return original(turn, hits, **kwargs)

    monkeypatch.setattr(stages, "compose", spy)

    data = _turn(pg_conn, ASKED_RELATED)

    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert seen, "the composer stage ran"
    pinned = [h for h in seen[0] if h.get("faq_pinned")]
    assert pinned, "the related FAQ's section was not pinned into the pool"
    assert pinned[0]["chunk_id"] == fx["chunk_id"]
    assert pinned[0]["faq_pinned"] == fx["faq_id"]
    prompt = llm.calls[0]["user_prompt"]
    assert f'<kb_chunk id="{fx["chunk_id"]}"' in prompt
    assert data["citations"][0]["chunk_id"] == fx["chunk_id"], "cites a REAL chunk"


def test_pinned_evidence_alone_can_answer(pg_conn, monkeypatch):
    """AD-3: a pinned passage counts as lexical support. Without it a pool holding
    only pinned chunks (no ``fts_rank``) is dropped and the turn refuses. RED when
    the ``faq_pinned`` arm of the support gate is reverted."""
    fx = _fixture(pg_conn, embed_as=ASKED_RELATED)
    llm = ScriptedLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm. [c:{fx['chunk_id']}]"])
    llm.install(monkeypatch)
    faq = router.FaqHit(
        id=fx["faq_id"], question=FAQ_Q, answer=FAQ_SPAN, score=0.99,
        document_id=fx["document_id"], doc_code=None, title="", section_path="",
        effective_from=None, owner_contact="", section_id=fx["section_id"])
    # Retrieval returns NOTHING; the pin is the turn's only evidence.
    monkeypatch.setattr(
        stages, "retrieve",
        lambda turn, requested, **kw: evidence.merge(
            [], evidence.pinned_hits(turn.conn, turn.tenant_id, faq)))

    data = _turn(pg_conn, ASKED_RELATED)

    assert data["verdict"] == kb_answer.VERDICT_ANSWERED
    assert data["tier"] == kb_answer.TIER_COMPOSER


def test_an_ungrounded_figure_still_fails_the_verifier(pg_conn, monkeypatch):
    """R-3: the verifier is NOT relaxed for a pinned turn. A number that is in
    neither the original text nor the approved span is refused, even though the
    cited chunk is the reviewer-approved one."""
    fx = _fixture(pg_conn, embed_as=ASKED_RELATED)
    ScriptedLLM(
        [f"Nhân viên được nghỉ 25 ngày phép mỗi năm. [c:{fx['chunk_id']}]"]
    ).install(monkeypatch)

    data = _turn(pg_conn, ASKED_RELATED)

    assert data["verdict"] == kb_answer.VERDICT_VERIFY_FAILED
    assert "25" not in data["reply"], "unverified text must never be shown (R-4.6)"


def test_the_verifier_rejects_an_invented_number_against_pinned_evidence(pg_conn):
    """The same property as a pure unit on the pinned hit, so the guarantee is
    pinned even if the cascade wiring changes."""
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    faq = router.FaqHit(
        id=fx["faq_id"], question=FAQ_Q, answer=FAQ_SPAN, score=0.99,
        document_id=fx["document_id"], doc_code=None, title="", section_path="",
        effective_from=None, owner_contact="", section_id=fx["section_id"])
    hits = evidence.pinned_hits(pg_conn, TENANT, faq)
    assert verify_answer(f"Được nghỉ 12 ngày. [c:{fx['chunk_id']}]", hits).ok is True
    bad = verify_answer(f"Được nghỉ 25 ngày. [c:{fx['chunk_id']}]", hits)
    assert bad.ok is False and "25" in bad.detail


def test_a_question_below_the_admission_gate_pins_nothing(pg_conn, monkeypatch):
    """``ASKED_FAR`` fails the UNCHANGED gate (overlap 0.333 < 0.35), so no FAQ
    evidence is contributed — the TD-0323 safety is not quietly turned into a
    pinning mechanism."""
    fx = _fixture(pg_conn, embed_as=ASKED_FAR)
    ScriptedLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm. [c:{fx['chunk_id']}]"]
    ).install(monkeypatch)
    seen: list[list[dict]] = []
    original = stages.compose

    def spy(turn, hits, **kwargs):
        seen.append(list(hits))
        return original(turn, hits, **kwargs)

    monkeypatch.setattr(stages, "compose", spy)

    _turn(pg_conn, ASKED_FAR)

    assert seen, "the composer stage ran"
    assert not [h for h in seen[0] if h.get("faq_pinned")], \
        "a FAQ the gate refused must not be pinned as evidence"


# ══════════════════════════════════════════════════════════════════════════
# R-4 — the FAQ predicate reads the VISIBLE tenant set (ADR-0067)
# ══════════════════════════════════════════════════════════════════════════


def _find(conn, tenant: str, asked: str):
    return router.find_faq(conn, tenant, _embed_text(asked, kind="query"),
                           groups=GROUPS, roles=ROLES, question_text=asked)


def test_a_subsidiary_never_sees_a_siblings_faq(pg_conn):
    """Absolute isolation: the sibling's FAQ is a perfect cosine + overlap match
    and still must not be served."""
    _fixture(pg_conn, embed_as=FAQ_Q, tenant=SIBLING)
    assert _find(pg_conn, TENANT, FAQ_Q) is None


def test_the_isolation_holds_in_the_other_direction(pg_conn):
    _fixture(pg_conn, embed_as=FAQ_Q, tenant=TENANT)
    assert _find(pg_conn, SIBLING, FAQ_Q) is None


def test_both_subsidiaries_see_a_parent_faq(pg_conn):
    """A holding-company FAQ is stored ONCE and read by every subsidiary. RED when
    either ``_FAQ_SQL`` tenant predicate is reverted to a single slug."""
    fx = _fixture(pg_conn, embed_as=FAQ_Q, tenant=PARENT)
    for reader in (TENANT, SIBLING):
        hit = _find(pg_conn, reader, FAQ_Q)
        assert hit is not None, f"{reader} cannot see the frt FAQ"
        assert hit.id == fx["faq_id"]


def test_the_parent_does_not_read_a_child_faq(pg_conn):
    """One-way: ``frt`` reads ``frt`` only."""
    _fixture(pg_conn, embed_as=FAQ_Q, tenant=TENANT)
    assert _find(pg_conn, PARENT, FAQ_Q) is None


def test_a_parent_faq_pins_its_own_section_for_a_child_reader(pg_conn):
    """The evidence path inherits the same visibility: a child may ground T2 on the
    holding company's section."""
    fx = _fixture(pg_conn, embed_as=ASKED_RELATED, tenant=PARENT)
    faq = _find(pg_conn, TENANT, ASKED_RELATED)
    assert faq is not None and faq.section_id == fx["section_id"]
    pinned = evidence.pinned_hits(pg_conn, TENANT, faq)
    assert [h["chunk_id"] for h in pinned] == [fx["chunk_id"]]
    assert pinned[0]["tenant_id"] == PARENT


def test_a_pin_never_crosses_to_a_sibling(pg_conn):
    """Defence in depth: even handed a sibling's FAQ directly, the pin query
    returns nothing for this reader."""
    fx = _fixture(pg_conn, embed_as=FAQ_Q, tenant=SIBLING)
    faq = router.FaqHit(
        id=fx["faq_id"], question=FAQ_Q, answer=FAQ_SPAN, score=0.99,
        document_id=fx["document_id"], doc_code=None, title="", section_path="",
        effective_from=None, owner_contact="", section_id=fx["section_id"])
    assert evidence.pinned_hits(pg_conn, TENANT, faq) == []


def test_find_faq_fails_closed_on_an_empty_tenant(pg_conn):
    """``visible_tenants`` raises rather than spanning every tenant."""
    with pytest.raises(ValueError):
        _find(pg_conn, "", FAQ_Q)
