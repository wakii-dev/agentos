"""T-4 / R-11 (spec kb-harness-hardening): near-duplicate FAQs are FLAGGED, never merged.

B5 of the comparison report: a bulk-generated corpus grows FAQs that read alike. Two
of them may grant DIFFERENT things (one allowance for shop staff, one for pharmacy
staff), so the platform must not pick a winner — it flags the newer row with the pair
and the score and lets HR judge. What this suite pins:

* ≥ τ (config, default 0.90) ⇒ ``needs_dup_review`` + ``near_dup_of`` +
  ``near_dup_score`` on the NEWER row; the partner is not touched;
* **both rows survive and both keep answering** — ``kb_faq_sql.FAQ_SQL`` deliberately
  does NOT filter ``needs_dup_review`` (that would silently withdraw a correct answer
  on a suspicion);
* below τ nothing is flagged, and a question edited until it is distinct CLEARS a
  stale flag;
* the τ is configuration, not a constant in the code path;
* the candidate set is the same tenant's non-rejected FAQs — nothing else;
* the flag is a derived judgement: it must not bump ``revision`` / ``updated_at``;
* exact-duplicate dedupe (``faq_store.find_existing``) is untouched;
* the API exposes the three columns + the partner's question and filters on the flag.

Similarity is controlled by writing the question vectors BY HAND (the mock embedder is
hash-derived, so real text cannot be aimed at a given cosine). Everything else — the
writer seam, the SQL, the route — is the production path on the per-test PG clone.
"""
from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.api.config import get_embedding_dim
from services.api.config_flags_extra import KB_FAQ_NEAR_DUP_TAU_DEFAULT
from services.runtime.ai import kb_answer_router as router
from services.runtime.knowledge import faq_derived, faq_store
from services.tests._kb_doc_fixtures import TENANT, doc, scope, section_of

#: kb.admin + kb.faq.edit in tenant fptshop.
ADMIN = "finance.lead"
SIBLING_TENANT = "long_chau"

Q_SHOP = "Phụ cấp xăng xe của nhân viên shop là bao nhiêu?"
Q_PHARMACY = "Phụ cấp xăng xe của nhân viên nhà thuốc là bao nhiêu?"
A_SHOP = "Nhân viên shop được phụ cấp xăng xe 300.000 đồng mỗi tháng."
A_PHARMACY = "Nhân viên nhà thuốc được phụ cấp xăng xe 500.000 đồng mỗi tháng."


def _tilted(cos: float) -> list[float]:
    """A unit vector at exactly ``cos`` from :func:`_tilted(1.0)` (= e₀).

    Two FAQs "that read alike" is a property of their EMBEDDINGS, and the test
    embedder is a hash function — so the only honest way to test a threshold is to
    place the vectors at a known angle instead of hoping two sentences land there.
    """
    dim = get_embedding_dim()
    vec = [0.0] * dim
    vec[0] = float(cos)
    vec[1] = math.sqrt(max(0.0, 1.0 - cos * cos))
    return vec


def _insert(question: str, answer: str, *, cos: float, tenant: str = TENANT,
            status: str = "published", document_id: int | None = None,
            section_id: int | None = None, scope_ids: tuple[int, ...] = ()) -> int:
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, tenant, question=question, answer=answer, answer_spans=[answer],
            document_id=document_id, section_id=section_id, status=status,
            published_by="gate:test", embedding=_tilted(cos))
        if scope_ids:
            faq_store.write_applicability(conn, tenant, faq_id, list(scope_ids))
        conn.commit()
    return faq_id


def _row(faq_id: int, tenant: str = TENANT) -> dict:
    with kb_connection() as conn:
        return faq_store.get_faq(conn, tenant, faq_id) or {}


def _hdr(username: str = ADMIN) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def pair():
    """Two servable FAQs 0.95 apart — the R-11 case: same wording, different money."""
    scope_id = scope(TENANT)
    document_id = doc(scope_id=scope_id)
    section_id, _path = section_of(document_id)
    older = _insert(Q_SHOP, A_SHOP, cos=1.0, document_id=document_id,
                    section_id=section_id, scope_ids=(scope_id,))
    newer = _insert(Q_PHARMACY, A_PHARMACY, cos=0.95, document_id=document_id,
                    section_id=section_id, scope_ids=(scope_id,))
    return {"older": older, "newer": newer, "scope_id": scope_id}


# ── flagging ─────────────────────────────────────────────────────────────────


def test_the_newer_row_carries_the_flag_the_pair_and_the_score(pair):
    newer = _row(pair["newer"])
    assert newer["needs_dup_review"] is True
    assert newer["near_dup_of"] == pair["older"]
    assert newer["near_dup_score"] == pytest.approx(0.95, abs=1e-3)
    assert newer["near_dup_question"] == Q_SHOP, "HR must see WHAT it looks like"


def test_the_partner_is_left_alone(pair):
    older = _row(pair["older"])
    assert older["needs_dup_review"] is False
    assert older["near_dup_of"] is None and older["near_dup_score"] is None


def test_both_rows_survive_and_both_still_answer(pair):
    """The flag asks for a human look; it must not withdraw a correct answer."""
    assert "needs_dup_review" not in router._FAQ_SQL, (
        "T1 must not filter the near-duplicate flag — R-11 keeps both rows servable")
    with kb_connection() as conn:
        for faq_id, cos in ((pair["older"], 1.0), (pair["newer"], 0.95)):
            hit = router.find_faq(conn, TENANT, _tilted(cos), groups=[], roles=[],
                                  scope_ids=[pair["scope_id"]])
            assert hit is not None and hit.id == faq_id
    assert {_row(pair["older"])["status"], _row(pair["newer"])["status"]} == {"published"}


def test_a_distinct_question_is_not_flagged():
    _insert(Q_SHOP, A_SHOP, cos=1.0)
    other = _insert("Nghỉ phép năm được bao nhiêu ngày?", "12 ngày.", cos=0.5)
    row = _row(other)
    assert row["needs_dup_review"] is False
    assert row["near_dup_of"] is None and row["near_dup_score"] is None


def test_the_first_faq_of_a_tenant_has_nothing_to_duplicate():
    row = _row(_insert(Q_SHOP, A_SHOP, cos=1.0))
    assert row["needs_dup_review"] is False and row["near_dup_score"] is None


def test_editing_the_question_until_it_is_distinct_clears_the_flag(pair):
    assert _row(pair["newer"])["needs_dup_review"] is True
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, pair["newer"],
                             question="Chế độ công tác phí đi tỉnh ra sao?",
                             embedding=_tilted(0.2))
        conn.commit()
    row = _row(pair["newer"])
    assert row["needs_dup_review"] is False
    assert row["near_dup_of"] is None and row["near_dup_score"] is None


def test_the_threshold_is_configuration_not_a_constant(monkeypatch):
    """Raising τ above the pair's similarity must stop the flag — proof that the τ in
    ``config_flags_extra`` is the one the write path reads (§6.3)."""
    assert KB_FAQ_NEAR_DUP_TAU_DEFAULT == 0.90
    monkeypatch.setenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", "0.99")
    _insert(Q_SHOP, A_SHOP, cos=1.0)
    row = _row(_insert(Q_PHARMACY, A_PHARMACY, cos=0.95))
    assert row["needs_dup_review"] is False, "0.95 < τ=0.99 ⇒ nothing to review"


def test_a_lower_threshold_flags_a_more_distant_pair(monkeypatch):
    monkeypatch.setenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", "0.70")
    older = _insert(Q_SHOP, A_SHOP, cos=1.0)
    row = _row(_insert(Q_PHARMACY, A_PHARMACY, cos=0.8))
    assert row["needs_dup_review"] is True and row["near_dup_of"] == older


# ── the candidate set ────────────────────────────────────────────────────────


def test_a_rejected_faq_is_not_a_duplicate_partner():
    """The gate already threw it out; pointing HR at it would be a dead end."""
    older = _insert(Q_SHOP, A_SHOP, cos=1.0)
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_faq SET status = 'rejected' WHERE id = %s", (older,))
        conn.commit()
    row = _row(_insert(Q_PHARMACY, A_PHARMACY, cos=0.95))
    assert row["needs_dup_review"] is False and row["near_dup_of"] is None


def test_another_tenants_faq_is_not_a_duplicate_partner():
    """Cross-tenant would hand HR a review item for content they do not maintain."""
    _insert(Q_SHOP, A_SHOP, cos=1.0, tenant=SIBLING_TENANT)
    row = _row(_insert(Q_PHARMACY, A_PHARMACY, cos=0.95))
    assert row["needs_dup_review"] is False and row["near_dup_of"] is None


def test_a_degenerate_vector_yields_no_judgement_instead_of_a_failed_write():
    """An all-zero embedding makes pgvector's cosine distance NaN. Every comparison
    with NaN is False, so a ``score < tau`` phrasing falls through to the flag branch
    and tries to store NaN — which ``kb_faq_near_dup_score_chk`` refuses, turning an
    unanswerable similarity into a FAILED FAQ WRITE (how ``test_kb_faq_lifecycle``
    caught this). "No judgement possible" must mean "no flag"."""
    dim = get_embedding_dim()
    with kb_connection() as conn:
        first = faq_store.insert_faq(
            conn, TENANT, question=Q_SHOP, answer=A_SHOP, answer_spans=[A_SHOP],
            status="published", embedding=[0.0] * dim)
        second = faq_store.insert_faq(
            conn, TENANT, question=Q_PHARMACY, answer=A_PHARMACY,
            answer_spans=[A_PHARMACY], status="published", embedding=[0.0] * dim)
        conn.commit()
    for faq_id in (first, second):
        row = _row(faq_id)
        assert row["needs_dup_review"] is False
        assert row["near_dup_of"] is None and row["near_dup_score"] is None


def test_a_row_without_a_question_vector_is_never_flagged():
    _insert(Q_SHOP, A_SHOP, cos=1.0)
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=Q_PHARMACY, answer=A_PHARMACY, answer_spans=[],
            status="rejected", reject_reason="not_verbatim")
        conn.commit()
    row = _row(faq_id)
    assert row["needs_dup_review"] is False and row["near_dup_score"] is None


# ── it is a judgement, not an edit ───────────────────────────────────────────


def test_the_flag_does_not_bump_the_revision_or_the_timestamp(pair):
    before = _row(pair["newer"])
    with kb_connection() as conn:
        again = faq_derived.flag_near_duplicate(conn, TENANT, pair["newer"])
        conn.commit()
    after = _row(pair["newer"])
    assert again is not None and again["near_dup_of"] == pair["older"]
    assert after["revision"] == before["revision"]
    assert after["updated_at"] == before["updated_at"], (
        "a derived judgement must not re-sort the admin list or create a revision")


def test_exact_duplicate_dedupe_is_unchanged(pair):
    """R-11 adds a flag; it does not replace the identity-based dedupe the gate uses."""
    with kb_connection() as conn:
        found = faq_store.find_existing(conn, TENANT, question=Q_SHOP,
                                        section_id=None, document_id=None)
    assert found is not None and found["id"] == pair["older"]


# ── the API surface ──────────────────────────────────────────────────────────


def test_the_list_exposes_the_flag_the_pair_and_the_score(client, pair):
    res = client.get("/kb/faq", headers=_hdr())
    assert res.status_code == 200, res.text
    rows = {r["id"]: r for r in res.json()["faq"]}
    newer = rows[pair["newer"]]
    assert newer["needs_dup_review"] is True
    assert newer["near_dup_of"] == pair["older"]
    assert newer["near_dup_score"] == pytest.approx(0.95, abs=1e-3)
    assert newer["near_dup_question"] == Q_SHOP
    assert rows[pair["older"]]["needs_dup_review"] is False


def test_the_list_filters_on_the_flag(client, pair):
    flagged = client.get("/kb/faq?needs_dup_review=true", headers=_hdr())
    assert flagged.status_code == 200, flagged.text
    assert [r["id"] for r in flagged.json()["faq"]] == [pair["newer"]]
    clean = client.get("/kb/faq?needs_dup_review=false", headers=_hdr())
    assert [r["id"] for r in clean.json()["faq"]] == [pair["older"]]
    both = client.get("/kb/faq", headers=_hdr())
    assert len(both.json()["faq"]) == 2, "no filter ⇒ every row, flagged or not"


def test_the_detail_exposes_the_flag(client, pair):
    res = client.get(f"/kb/faq/{pair['newer']}", headers=_hdr())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["needs_dup_review"] is True and body["near_dup_question"] == Q_SHOP
