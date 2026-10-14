"""T-11 (spec kb-policy-chatbot R-13): T0 intent-example seeding.

An EMPTY ``kb_intent_example`` makes ``route_intent`` return ``policy_question`` for
everything (TD-0265): fail-safe, but the router does no work and a greeting costs a
full retrieval. These tests pin the seeding contract:

* the hand-written seed set covers the intents no document can produce (smalltalk,
  the Phase-2 action intent, out-of-scope) and every label is a member of the router's
  CLOSED set;
* generated examples come only from PUBLISHED FAQ questions — a rejected or retracted
  wording must not teach the router;
* everything is idempotent (safe to re-run on every ingest) and embedded with
  ``kind='query'`` so it is comparable with the embedded user question.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer_router as router
from services.runtime.knowledge import faq_store, intent_seed

TENANT = "fptshop"


def _rows(conn, tenant=TENANT) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT intent, text, origin, (embedding IS NOT NULL) AS has_vec "
                    "FROM kb_intent_example WHERE tenant_id = %s ORDER BY id", (tenant,))
        return [dict(r) for r in cur.fetchall()]


def _document(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'policy') "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = 'policy' "
                    "RETURNING id", (TENANT,))
        cid = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_document (collection_id, content, status) "
                    "VALUES (%s, 'x', 'ready') RETURNING id", (cid,))
        doc = int(cur.fetchone()["id"])
    conn.commit()
    return doc


def test_seed_labels_are_all_in_the_routers_closed_set():
    assert set(intent_seed.SEED_EXAMPLES) <= set(router.INTENTS)
    assert router.INTENT_SMALLTALK in intent_seed.SEED_EXAMPLES
    assert router.INTENT_OUT_OF_SCOPE in intent_seed.SEED_EXAMPLES
    assert router.INTENT_ACTION_LEAVE in intent_seed.SEED_EXAMPLES


def test_seed_inserts_embedded_rows_and_is_idempotent(pg_conn):
    added = intent_seed.ensure_intent_seed(pg_conn, TENANT)
    pg_conn.commit()
    expected = sum(len(v) for v in intent_seed.SEED_EXAMPLES.values())
    assert added == expected

    rows = _rows(pg_conn)
    assert len(rows) == expected
    assert all(r["origin"] == "seed" for r in rows)
    assert all(r["has_vec"] for r in rows), "an unembedded example is invisible to kNN"

    # Re-running (every ingest does) changes nothing.
    assert intent_seed.ensure_intent_seed(pg_conn, TENANT) == 0
    pg_conn.commit()
    assert len(_rows(pg_conn)) == expected


def test_seed_rejects_a_label_outside_the_closed_set(pg_conn):
    with pytest.raises(ValueError, match="không thuộc tập nhãn đóng"):
        intent_seed.ensure_intent_seed(pg_conn, TENANT, {"chitchat": ("xin chào",)})
    pg_conn.rollback()


def test_generated_examples_come_from_published_faq_only(pg_conn):
    doc = _document(pg_conn)
    published = faq_store.insert_faq(
        pg_conn, TENANT, question="Nghỉ phép hằng năm mấy ngày?", answer="12 ngày",
        answer_spans=["12 ngày"], paraphrases=["số ngày phép", "phép năm"],
        document_id=doc, status="published", published_by="gate:v1",
        embedding=[0.0] * 768)
    faq_store.insert_faq(
        pg_conn, TENANT, question="Câu hỏi bị cổng từ chối?", answer="x",
        answer_spans=["x"], document_id=doc, status="rejected")
    faq_store.insert_faq(
        pg_conn, TENANT, question="Câu hỏi đã gỡ?", answer="x", answer_spans=["x"],
        document_id=doc, status="retracted")
    pg_conn.commit()
    assert published

    added = intent_seed.sync_from_published_faq(pg_conn, TENANT)
    pg_conn.commit()
    texts = {r["text"] for r in _rows(pg_conn)}
    assert added == 3, "the question + its two paraphrases"
    assert "Nghỉ phép hằng năm mấy ngày?" in texts
    assert "số ngày phép" in texts and "phép năm" in texts
    assert "Câu hỏi bị cổng từ chối?" not in texts
    assert "Câu hỏi đã gỡ?" not in texts
    assert all(r["intent"] == router.INTENT_POLICY
               for r in _rows(pg_conn) if r["origin"] == "generated")


def test_needs_review_faq_does_not_seed_the_router(pg_conn):
    doc = _document(pg_conn)
    faq_id = faq_store.insert_faq(
        pg_conn, TENANT, question="Câu hỏi cần xem lại?", answer="x",
        answer_spans=["x"], document_id=doc, status="published",
        published_by="gate:v1", embedding=[0.0] * 768)
    faq_store.update_faq(pg_conn, TENANT, faq_id, needs_review=True,
                         needs_review_reason="source_changed")
    pg_conn.commit()
    assert intent_seed.sync_from_published_faq(pg_conn, TENANT) == 0


def test_bootstrap_does_both_halves(pg_conn):
    doc = _document(pg_conn)
    faq_store.insert_faq(pg_conn, TENANT, question="Công tác phí bao nhiêu?",
                         answer="450.000 đồng", answer_spans=["450.000 đồng"],
                         document_id=doc, status="published",
                         published_by="gate:v1", embedding=[0.0] * 768)
    pg_conn.commit()
    out = intent_seed.bootstrap(pg_conn, TENANT)
    pg_conn.commit()
    assert out["seeded"] == sum(len(v) for v in intent_seed.SEED_EXAMPLES.values())
    assert out["generated"] == 1
    # Second call is a no-op — the derive activity runs this on every ingest.
    assert intent_seed.bootstrap(pg_conn, TENANT) == {"seeded": 0, "generated": 0}


def test_router_uses_the_seed_to_label_a_greeting(pg_conn):
    """End-to-end over the real kNN: a seeded greeting must route to smalltalk.

    The mock embedding backend is hash-based, so only an EXACT text match reaches
    cosine 1.0 — which is precisely what proves the seed row is the one being found
    (and that the vector was stored with the same instruction kind the router embeds
    the question with).
    """
    intent_seed.ensure_intent_seed(pg_conn, TENANT)
    pg_conn.commit()
    decision = router.route_intent(pg_conn, TENANT,
                                   router.embed_question("xin chào"))
    assert decision.intent == router.INTENT_SMALLTALK
    assert decision.path == "knn" and decision.score >= router.TAU_INTENT


def test_router_ignores_an_example_with_a_label_outside_the_closed_set(pg_conn):
    """A row carrying an unknown intent must never be trusted, even at cosine 1.0.

    (Deliberately NOT asserting "unknown text ⇒ policy_question": with the CI mock
    embedding backend, vectors are hash-derived and all-positive, so cosine between
    unrelated strings is high by construction. That would test the mock's numerics,
    not the router. The real τ behaviour belongs to the golden intent set, T-8.)
    """
    intent_seed.ensure_intent_seed(pg_conn, TENANT)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example (tenant_id, intent, text, origin, embedding) "
            "VALUES (%s, 'chitchat', 'nhãn lạ', 'seed', %s::vector)",
            (TENANT, "[" + ",".join(["0.0"] * 768) + "]"))
    pg_conn.commit()
    decision = router.route_intent(pg_conn, TENANT, router.embed_question("nhãn lạ"))
    assert decision.intent != "chitchat"
    assert decision.intent in router.INTENTS


def test_seed_is_tenant_scoped(pg_conn):
    intent_seed.ensure_intent_seed(pg_conn, TENANT)
    pg_conn.commit()
    assert _rows(pg_conn, "long_chau") == []
