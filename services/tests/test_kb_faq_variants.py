"""T-4 / R-5 (spec kb-harness-hardening): an FAQ is scored by EVERY approved way of asking.

Report G5(a): ``kb_faq.paraphrases`` were stored, shown and text-searched but never
EMBEDDED, so ``kb_answer_router._FAQ_SQL`` only ever compared the employee's question
against the FAQ's canonical wording — an employee who asked an approved paraphrase got
no T1 hit at all (AF FPTShop #84 / #124 / #128 refused). This suite pins the fix end to
end on real Postgres + pgvector:

* every way of asking becomes one embedded ``kb_faq_variant`` row, written by the ONE
  seam every FAQ path uses (``faq_store.insert_faq`` / ``update_faq`` →
  ``faq_derived.sync``) — publish gate, manual create/edit, approval re-embed, promote
  and restore therefore cannot each forget it;
* the canonical question is NOT duplicated into that table (one home per vector), so a
  database whose backfill has not run behaves exactly as before;
* T1 takes the MAX over (canonical, ways of asking) and reports WHICH one matched, and
  the acceptance gate measures word overlap against that one;
* a withdrawn way of asking stops winning immediately;
* the backfill for the existing corpus is dry-run first, idempotent and countable.

Every FAQ row here is written through the real stores against the per-test PG clone;
the embedder is the deterministic mock (``conftest`` sets ``AGENTOS_EMBEDDING_BACKEND
= mock``), whose vectors are hash-derived — so two DIFFERENT texts are near-orthogonal
and a paraphrase hit can only come from the paraphrase's own vector. That is exactly
what makes these tests red when the variant table is left out of the scoring.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.api.config import get_embedding_dim
from services.runtime.ai import kb_answer_router as router
from services.runtime.knowledge import faq_derived, faq_store
from services.runtime.migrations.kb_harness_hardening import VARIANT_SOURCES
from services.tests._kb_doc_fixtures import TENANT, doc, scope, section_of

QUESTION = "Được nghỉ bao nhiêu ngày phép mỗi năm?"
#: Shares NO content word with QUESTION — under the mock embedder its vector is
#: unrelated, and its Jaccard overlap with QUESTION is 0.0. So a T1 hit for it proves
#: the variant was scored, not that the canonical question happened to be close.
PARAPHRASE = "Chế độ ngơi tính theo tháng ra sao?"
ANSWER = "Nhân viên được nghỉ 12 ngày phép mỗi năm."


@pytest.fixture()
def seeded():
    """One ready document + one published FAQ with a way of asking, as the gate writes it.

    Applicability is INHERITED from the document (``write_applicability``) exactly as
    ``faq_publish._publish_faq`` does it — an FAQ without it is unservable by design
    (R-17), so a fixture that skipped it would test nothing.
    """
    scope_id = scope(TENANT)
    document_id = doc(scope_id=scope_id)
    section_id, section_path = section_of(document_id)
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=QUESTION, answer=ANSWER, answer_spans=[ANSWER],
            paraphrases=[PARAPHRASE], document_id=document_id, section_id=section_id,
            section_path=section_path, status="published", published_by="gate:test",
            embedding=faq_store.embed_question(QUESTION))
        faq_store.write_applicability(conn, TENANT, faq_id, [scope_id])
        conn.commit()
    return {"faq_id": faq_id, "document_id": document_id, "scope_id": scope_id,
            "section_id": section_id}


def _other_scope() -> int:
    """A SECOND scope of the same tenant. ``_kb_doc_fixtures.scope`` upserts on
    ``(tenant, business_unit)``, so a second call with another label returns the same
    row — the business unit is what makes it a different scope."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) "
            "VALUES (%s, 'khac', 'fptshop·khac') ON CONFLICT "
            "(coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (TENANT,))
        scope_id = int(cur.fetchone()["id"])
        conn.commit()
    return scope_id


def _variants(faq_id: int) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT tenant_id, text, source, (embedding IS NOT NULL) AS has_vec "
            "FROM kb_faq_variant WHERE faq_id = %s ORDER BY id", (faq_id,))
        return [dict(r) for r in cur.fetchall()]


def _find(text: str, *, scope_id: int | None = None):
    """T1 lookup for ``text`` through the REAL router + SQL (no doubles)."""
    with kb_connection() as conn:
        return router.find_faq(
            conn, TENANT, router.embed_question(text), groups=[], roles=[],
            scope_ids=[scope_id] if scope_id else None, question_text=text)


# ── the writer seam ──────────────────────────────────────────────────────────


def test_a_way_of_asking_gets_its_own_vector_on_publish(seeded):
    rows = _variants(seeded["faq_id"])
    assert [r["text"] for r in rows] == [PARAPHRASE]
    assert rows[0]["source"] == "paraphrase" and rows[0]["has_vec"] is True
    assert rows[0]["tenant_id"] == TENANT, "RLS key must be the FAQ's own tenant"


def test_the_source_vocabulary_is_the_migrations(seeded):
    """The provenance this module writes must be one the CHECK accepts."""
    assert faq_derived.SOURCE_PARAPHRASE in VARIANT_SOURCES
    assert {r["source"] for r in _variants(seeded["faq_id"])} <= set(VARIANT_SOURCES)


def test_the_canonical_question_is_not_copied_into_the_variant_table(seeded):
    """One home per vector: the question's own is ``kb_faq.embedding``, which the
    serving SQL reads directly — a second copy here would index the same vector twice
    and give the ``embedding IS NOT NULL`` fail-closed lock a way around itself."""
    assert QUESTION not in [r["text"] for r in _variants(seeded["faq_id"])]


def test_a_rejected_faq_gets_no_ways_of_asking():
    """The gate writes a refused proposal WITHOUT an embedding on purpose; giving its
    paraphrases vectors would put them in the ANN index for an unservable answer."""
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=QUESTION, answer=ANSWER, answer_spans=[],
            paraphrases=[PARAPHRASE], status="rejected", reject_reason="not_verbatim")
        conn.commit()
    assert _variants(faq_id) == []


def test_editing_the_paraphrases_rewrites_the_vectors(seeded):
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, seeded["faq_id"],
                             paraphrases=["Nghỉ phép năm mấy ngày?", PARAPHRASE])
        conn.commit()
    assert [r["text"] for r in _variants(seeded["faq_id"])] == [
        PARAPHRASE, "Nghỉ phép năm mấy ngày?"], "kept rows are not re-inserted"


def test_a_status_flip_does_not_rerun_the_derivation(seeded, monkeypatch):
    """A retract/needs_review write must not pay for an embedding pass: the derived
    rows are a function of question + paraphrases + embedding only."""
    calls: list[str] = []
    monkeypatch.setattr(faq_derived, "sync",
                        lambda *a, **k: calls.append("sync"))
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, seeded["faq_id"], status="retracted")
        faq_store.update_faq(conn, TENANT, seeded["faq_id"], needs_review=True,
                             needs_review_reason="source_changed")
        assert calls == []
        faq_store.update_faq(conn, TENANT, seeded["faq_id"], question=QUESTION)
        conn.rollback()
    assert calls == ["sync"], "a question rewrite MUST re-derive"


# ── T1 scoring (the R-5 acceptance) ──────────────────────────────────────────


def test_asking_a_way_of_asking_verbatim_hits_the_faq_at_t1(seeded):
    """R-5 acceptance: FAQ has paraphrase P, the employee asks exactly P ⇒ T1 hits it.

    RED without the ``kb_faq_variant`` leg in ``kb_faq_sql.FAQ_SQL`` (the paraphrase's
    vector is unrelated to the canonical question's, so there is no candidate at all),
    and RED without ``matched_formulation`` in the acceptance gate (P shares no content
    word with the canonical question, so the 0.35 Jaccard bar would reject the hit).
    """
    hit = _find(PARAPHRASE)
    assert hit is not None and hit.id == seeded["faq_id"]
    assert hit.score >= router.TAU_FAQ
    assert hit.matched_text == PARAPHRASE, "the hit must say WHICH wording matched"
    assert hit.question == QUESTION, "the FAQ's canonical question is unchanged"
    assert hit.answer == ANSWER


def test_the_canonical_question_still_hits(seeded):
    hit = _find(QUESTION)
    assert hit is not None and hit.id == seeded["faq_id"]
    assert hit.matched_text == QUESTION


def test_a_question_matching_nothing_still_misses(seeded):
    assert _find("Giá cổ phiếu FRT hôm nay thế nào?") is None


def test_every_serving_filter_still_applies_to_a_variant_match(seeded):
    """A way of asking must not become a back door around the lifecycle: the row is
    retracted, its variant is untouched, and T1 must still refuse."""
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, seeded["faq_id"], status="retracted")
        conn.commit()
    assert [r["text"] for r in _variants(seeded["faq_id"])] == [PARAPHRASE]
    assert _find(PARAPHRASE) is None
    assert _find(QUESTION) is None


def test_a_needs_review_row_is_out_of_t1_for_its_variants_too(seeded):
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, seeded["faq_id"], needs_review=True,
                             needs_review_reason="source_changed")
        conn.commit()
    assert _find(PARAPHRASE) is None


def test_a_variant_without_a_vector_is_skipped_not_scored_as_zero(seeded):
    """A provider failure leaves ``embedding IS NULL``; the row is unservable, and it
    must not displace the canonical question as "the formulation that matched"."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_faq_variant SET embedding = NULL WHERE faq_id = %s",
                    (seeded["faq_id"],))
        conn.commit()
    assert _find(PARAPHRASE) is None
    hit = _find(QUESTION)
    assert hit is not None and hit.matched_text == QUESTION


def test_a_degenerate_vector_is_refused_not_served_with_a_nan_score(seeded):
    """Same NaN trap on the serving side: an all-zero stored vector scores NaN, and
    ``score < TAU_FAQ`` would NOT refuse it — T1 answers verbatim with no verifier
    behind it, so the threshold check must be written positively."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_faq WHERE tenant_id = %s", (TENANT,))
        assert int(cur.fetchone()["n"]) == 1, "only the seeded FAQ may be a candidate"
        cur.execute("UPDATE kb_faq SET embedding = %s::vector WHERE id = %s",
                    (faq_store._vector_literal([0.0] * get_embedding_dim()),
                     seeded["faq_id"]))
        cur.execute("DELETE FROM kb_faq_variant WHERE faq_id = %s", (seeded["faq_id"],))
        conn.commit()
    assert _find(QUESTION) is None


def test_a_withdrawn_way_of_asking_stops_winning_t1(seeded):
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, seeded["faq_id"], paraphrases=[])
        conn.commit()
    assert _variants(seeded["faq_id"]) == []
    assert _find(PARAPHRASE) is None
    assert _find(QUESTION) is not None, "the FAQ itself is still servable"


def test_the_requested_scope_still_gates_a_variant_match(seeded):
    assert _find(PARAPHRASE, scope_id=seeded["scope_id"]) is not None
    assert _find(PARAPHRASE, scope_id=_other_scope()) is None


# ── pure helpers ─────────────────────────────────────────────────────────────


def test_ways_of_asking_drops_blanks_repeats_and_the_question_itself():
    got = faq_derived.ways_of_asking(
        "Phép năm bao nhiêu ngày?",
        ["  Phép  năm   bn ngày? ", "phép năm bn ngày", "", "   ",
         "phép năm bao nhiêu ngày", "Nghỉ phép?"])
    assert got == ("Phép năm bn ngày?", "Nghỉ phép?"), got


def test_ways_of_asking_keeps_the_no_diacritics_wording():
    """Folding diacritics would delete the way of asking people actually type."""
    assert faq_derived.ways_of_asking("Phép năm bn ngày?", ["Phep nam bn ngay?"]) == (
        "Phep nam bn ngay?",)


def test_the_acceptance_gate_measures_the_formulation_that_matched():
    """Pure half of the R-5 fix: RED if ``faq_hit_is_unambiguous`` goes back to
    measuring the asker's words against the canonical question."""
    row = {"id": 1, "question": QUESTION, "answer": ANSWER, "sim": 0.99,
           "matched_text": PARAPHRASE}
    assert router.faq_overlap(PARAPHRASE, QUESTION) < router.FAQ_MIN_OVERLAP
    assert router.faq_hit_is_unambiguous(PARAPHRASE, [row]) is True
    assert router.matched_formulation(row) == PARAPHRASE
    # A row shape with no variant leg (pre-wave / the measured fixtures in
    # test_kb_intent_routing) must behave exactly as before.
    assert router.matched_formulation({"question": QUESTION}) == QUESTION
    assert router.faq_hit_is_unambiguous(
        PARAPHRASE, [{"id": 1, "question": QUESTION, "answer": ANSWER, "sim": 0.99}]
    ) is False


def test_two_formulations_of_one_faq_are_never_an_ambiguity(seeded):
    """The SQL returns one row per FAQ, so the runner-up margin always compares two
    DIFFERENT answers — otherwise adding a paraphrase would block its own FAQ."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(router._FAQ_SQL, {
            "tenants": [TENANT], "qvec": router._vector_literal(
                router.embed_question(PARAPHRASE)),
            "groups": [], "roles": [], "scope_ids": None, "top_k": router.FAQ_TOP_K})
        rows = [dict(r) for r in cur.fetchall()]
    assert [r["id"] for r in rows] == [seeded["faq_id"]]
    assert rows[0]["matched_text"] == PARAPHRASE


# ── backfill for the existing corpus ─────────────────────────────────────────


def _drop_variants(faq_id: int) -> None:
    """The pre-wave state: an FAQ whose paraphrases were never embedded."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM kb_faq_variant WHERE faq_id = %s", (faq_id,))
        conn.commit()


def test_the_backfill_dry_run_counts_without_writing(seeded):
    _drop_variants(seeded["faq_id"])
    with kb_connection() as conn:
        report = faq_derived.backfill(conn, tenant_id=TENANT)
    assert report["apply"] is False
    assert report["faq"] >= 1 and report["missing"] >= 1
    assert report["added"] == 0 and _variants(seeded["faq_id"]) == []


def test_the_backfill_is_idempotent_and_countable(seeded):
    _drop_variants(seeded["faq_id"])
    with kb_connection() as conn:
        first = faq_derived.backfill(conn, apply=True, tenant_id=TENANT)
        second = faq_derived.backfill(conn, apply=True, tenant_id=TENANT)
    assert first["added"] >= 1
    assert second["added"] == 0 and second["missing"] == 0
    assert second["present"] == first["added"]
    assert [r["text"] for r in _variants(seeded["faq_id"])] == [PARAPHRASE]
    assert _find(PARAPHRASE) is not None, "backfilled rows serve T1"


def test_the_backfill_skips_another_tenant(seeded):
    _drop_variants(seeded["faq_id"])
    with kb_connection() as conn:
        report = faq_derived.backfill(conn, apply=True, tenant_id="long_chau")
    assert report["added"] == 0
    assert _variants(seeded["faq_id"]) == []


def test_plan_reports_a_stale_row_without_touching_it(seeded):
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq_variant (tenant_id, faq_id, text, source, embedding) "
            "VALUES (%s, %s, %s, 'paraphrase', %s::vector)",
            (TENANT, seeded["faq_id"], "cách hỏi đã bị gỡ",
             faq_store._vector_literal(faq_store.embed_question("cách hỏi đã bị gỡ"))))
        conn.commit()
    with kb_connection() as conn:
        todo = faq_derived.plan(conn, TENANT, seeded["faq_id"])
    assert todo.stale == ("cách hỏi đã bị gỡ",) and todo.missing == ()
    assert len(_variants(seeded["faq_id"])) == 2, "plan() writes nothing"
    with kb_connection() as conn:
        counts = faq_derived.sync_variants(conn, TENANT, seeded["faq_id"])
        conn.commit()
    assert counts == {"added": 0, "removed": 1, "present": 1}
    assert [r["text"] for r in _variants(seeded["faq_id"])] == [PARAPHRASE]
