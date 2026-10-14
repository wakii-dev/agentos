"""T-2 (spec kb-policy-chatbot R-05): the re-embed CLI rebuilds every KB vector table
with the SAME prefix contract as the live write path, and never revives a FAQ the
publish gate rejected.
"""
from __future__ import annotations

import json

from services.runtime.knowledge import faq_store, reembed
from services.runtime.knowledge.ingest import _embed_batch

TENANT = "fptshop"


def _doc(conn) -> int:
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


def _vec(conn, table: str, row_id: int):
    v = conn.execute(f"SELECT embedding::text AS v FROM {table} WHERE id = %s",
                     (row_id,)).fetchone()["v"]
    return None if v is None else json.loads(v)


def test_table_contract_matches_the_live_write_paths():
    kinds = {t.name: (t.text_col, t.kind) for t in reembed.TABLES}
    assert kinds == {
        "kb_chunk": ("text", "passage"),          # knowledge/ingest.py
        "kb_faq": ("question", "query"),          # faq_store.embed_question
        "kb_intent_example": ("text", "query"),   # intent_seed.bootstrap
    }


def test_reembed_rebuilds_with_the_right_kind_and_skips_rejected_faq(pg_conn):
    doc = _doc(pg_conn)
    with pg_conn.cursor() as cur:
        # NULL vector — the state a dim-resize migration leaves behind.
        cur.execute("INSERT INTO kb_chunk (document_id, ord, text, section_path) "
                    "VALUES (%s, 0, 'Nghỉ phép năm 12 ngày', '') RETURNING id", (doc,))
        chunk = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_intent_example (tenant_id, intent, text, origin) "
                    "VALUES (%s, 'smalltalk', 'xin chào', 'seed') RETURNING id", (TENANT,))
        intent = int(cur.fetchone()["id"])
    pg_conn.commit()
    published = faq_store.insert_faq(
        pg_conn, TENANT, question="Phép năm mấy ngày?", answer="12 ngày",
        answer_spans=["12 ngày"], document_id=doc, status="published",
        published_by="gate:v1", embedding=[0.0] * 768)
    rejected = faq_store.insert_faq(
        pg_conn, TENANT, question="Câu bị cổng loại", answer="x", answer_spans=["x"],
        document_id=doc, status="rejected", reject_reason="span_missing")
    pg_conn.commit()

    for t in reembed.TABLES:
        reembed.reembed_table(pg_conn, t, batch_size=2)

    # pgvector stores float32 ⇒ compare by cosine, not bit-for-bit.
    def same(stored, text, kind):
        return reembed._cos(stored, _embed_batch([text], kind=kind)[0]) > 0.9999

    assert same(_vec(pg_conn, "kb_chunk", chunk), "Nghỉ phép năm 12 ngày", "passage")
    assert same(_vec(pg_conn, "kb_faq", published), "Phép năm mấy ngày?", "query")
    assert same(_vec(pg_conn, "kb_intent_example", intent), "xin chào", "query")
    assert _vec(pg_conn, "kb_faq", rejected) is None, "a rejected FAQ must stay unservable"

    # After a rebuild the store matches the configured model ⇒ no drift.
    for t in reembed.TABLES:
        assert reembed.check_drift(pg_conn, t)["drift"] is False
