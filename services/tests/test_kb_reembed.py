"""The re-embed CLI rebuilds every KB vector column with the SAME text + prefix
contract as the live write path, never revives a FAQ the publish gate rejected, and
(kb-v2-port T-8, R-6/R-28) offers a read-only ``--check`` drift report plus a
``--target`` column rebuild that is idempotent and resumable.

Since v2 kb-harness-wave-3 R-15 a table may carry SEVERAL ``(text → vector)`` pairs:
``kb_intent_example`` has ``text → embedding`` and ``text_folded → embedding_folded``.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai.kb_scope import fold
from services.runtime.knowledge import faq_store, reembed
from services.runtime.knowledge.chunk_pack import chunk_embedding_text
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


def _vec(conn, table: str, row_id: int, column: str = "embedding"):
    v = conn.execute(f"SELECT {column}::text AS v FROM {table} WHERE id = %s",
                     (row_id,)).fetchone()["v"]
    return None if v is None else json.loads(v)


def test_table_contract_matches_the_live_write_paths():
    """ONE owner for "which text is embedded into which column, with which prefix"."""
    contract = {t.name: (t.kind, tuple((p.text_col, p.vector_col) for p in t.pairs))
                for t in reembed.TABLES}
    assert contract == {
        "kb_chunk": ("passage", (("text", "embedding"),)),           # ingest.py
        "kb_faq": ("query", (("question", "embedding"),)),           # faq_store
        "kb_intent_example": ("query", (("text", "embedding"),       # intent_seed
                                        ("text_folded", "embedding_folded"))),
        "kb_faq_variant": ("query", (("text", "embedding"),)),       # FAQ variants
    }
    # The breadcrumb is a property of the PAIR that needs it (ingest embeds
    # section_path + body for chunks), not of the table.
    assert reembed._BY_NAME["kb_chunk"].pairs[0].context_col == "section_path"
    assert all(p.context_col == "" for t in reembed.TABLES if t.name != "kb_chunk"
               for p in t.pairs)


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
    assert same(_vec(pg_conn, "kb_intent_example", intent, "embedding_folded"),
                fold("xin chào"), "query")
    assert _vec(pg_conn, "kb_faq", rejected) is None, "a rejected FAQ must stay unservable"

    # After a rebuild the store matches the configured model ⇒ no drift.
    for t in reembed.TABLES:
        assert reembed.check_drift(pg_conn, t)["drift"] is False


# ── kb-v2-port T-8: breadcrumb, variants, --check, --target, resume ───────────

def _chunk(conn, doc: int, text: str, section_path: str = "", ord_: int = 0) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_chunk (document_id, ord, text, section_path) "
                    "VALUES (%s, %s, %s, %s) RETURNING id", (doc, ord_, text, section_path))
        row = int(cur.fetchone()["id"])
    conn.commit()
    return row


def _same(stored, text, kind) -> bool:
    return reembed._cos(stored, _embed_batch([text], kind=kind)[0]) > 0.9999


def test_a_chunk_is_rebuilt_with_its_breadcrumb_like_ingest(pg_conn):
    """Red when the context column is dropped: ingest embeds section_path + body, so a
    body-only rebuild would silently depress every chunk score."""
    doc = _doc(pg_conn)
    row = _chunk(pg_conn, doc, "Nhân viên được nghỉ 12 ngày", "Chương II › Điều 7")
    reembed.reembed_table(pg_conn, reembed._BY_NAME["kb_chunk"])
    stored = _vec(pg_conn, "kb_chunk", row)
    assert _same(stored, chunk_embedding_text("Chương II › Điều 7",
                                              "Nhân viên được nghỉ 12 ngày"), "passage")
    assert not _same(stored, "Nhân viên được nghỉ 12 ngày", "passage")


def test_faq_variants_are_a_vector_home(pg_conn):
    doc = _doc(pg_conn)
    faq = faq_store.insert_faq(
        pg_conn, TENANT, question="Phép năm mấy ngày?", answer="12 ngày",
        answer_spans=["12 ngày"], document_id=doc, status="published",
        published_by="gate:v1", embedding=[0.0] * 768)
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_faq_variant (tenant_id, faq_id, text) "
                    "VALUES (%s, %s, 'được nghỉ phép năm bao lâu') RETURNING id",
                    (TENANT, faq))
        var = int(cur.fetchone()["id"])
    pg_conn.commit()
    table = reembed._BY_NAME["kb_faq_variant"]
    assert reembed.check_drift(pg_conn, table)["drift"] is True  # NULL vector = missing
    reembed.reembed_table(pg_conn, table)
    assert _same(_vec(pg_conn, "kb_faq_variant", var), "được nghỉ phép năm bao lâu", "query")
    assert reembed.check_drift(pg_conn, table)["drift"] is False


def test_check_reports_drift_per_vector_column(pg_conn):
    """A correct ``embedding`` next to a stale ``embedding_folded`` must be named."""
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_intent_example (tenant_id, intent, text, origin) "
                    "VALUES (%s, 'smalltalk', 'cảm ơn bạn', 'seed') RETURNING id",
                    (TENANT,))
        row = int(cur.fetchone()["id"])
    pg_conn.commit()
    table = reembed._BY_NAME["kb_intent_example"]
    reembed.reembed_table(pg_conn, table, batch_size=8)
    assert reembed.check_drift(pg_conn, table)["drift"] is False
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_intent_example SET embedding_folded = %s::vector "
                    "WHERE id = %s",
                    (json.dumps(_embed_batch(["một câu hoàn toàn khác"], kind="query")[0]),
                     row))
    pg_conn.commit()
    report = reembed.check_drift(pg_conn, table)
    by_col = {c["vector_col"]: c for c in report["columns"]}
    assert report["drift"] is True
    assert by_col["embedding"]["drift"] is False
    assert (by_col["embedding_folded"]["drift"], by_col["embedding_folded"]["reason"]) == (
        True, "cosine")


def test_check_counts_null_vectors_and_writes_nothing(pg_conn):
    doc = _doc(pg_conn)
    _chunk(pg_conn, doc, "a", ord_=0)
    _chunk(pg_conn, doc, "b", ord_=1)
    table = reembed._BY_NAME["kb_chunk"]
    col = reembed.check_drift(pg_conn, table)["columns"][0]
    assert (col["missing"], col["column_dim"], col["drift"], col["reason"]) == (
        2, 768, True, "missing")
    assert pg_conn.execute("SELECT count(*) AS n FROM kb_chunk "
                           "WHERE embedding IS NOT NULL").fetchone()["n"] == 0


def test_an_archived_row_is_neither_checked_nor_missing_nor_rebuilt(pg_conn):
    """AD-S4-5 (T-20 real data): ETL-archived chunks carry v2's stale vectors (or none)
    and are never served — they must not fail ``--check`` nor be rebuilt; a served row
    with the same defect still must."""
    doc = _doc(pg_conn)
    stale = _chunk(pg_conn, doc, "nội dung cũ", ord_=0)
    other = _embed_batch(["một câu hoàn toàn khác"], kind="passage")[0]
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET embedding = %s::vector, status = 'archived' "
                    "WHERE id = %s", (json.dumps(other), stale))
        cur.execute("INSERT INTO kb_chunk (document_id, ord, text, status) "
                    "VALUES (%s, 1, 'không vector', 'archived')", (doc,))
    pg_conn.commit()
    table = reembed._BY_NAME["kb_chunk"]
    report = reembed.check_drift(pg_conn, table)
    assert (report["drift"], report["sampled"], report["columns"][0]["missing"]) == (
        False, 0, 0)
    assert reembed.reembed_table(pg_conn, table)["rows"] == 0
    assert _vec(pg_conn, "kb_chunk", stale) == pytest.approx(other, abs=1e-6)
    with pg_conn.cursor() as cur:  # the same stale vector on a SERVED row is drift
        cur.execute("UPDATE kb_chunk SET status = 'active' WHERE id = %s", (stale,))
    pg_conn.commit()
    assert reembed.check_drift(pg_conn, table)["columns"][0]["reason"] == "cosine"


def _add_target(conn, table: str, column: str, dim: int) -> None:
    conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} vector({dim})")
    conn.commit()


def test_target_naming_and_validation():
    pair, folded = reembed._BY_NAME["kb_intent_example"].pairs
    assert reembed.target_column(pair, None) == "embedding"
    assert reembed.target_column(pair, "embedding_v2") == "embedding_v2"
    assert reembed.target_column(folded, "embedding_v2") == "embedding_v2_folded"
    assert reembed.target_column(pair, "embedding") == "embedding"  # = in-place rebuild
    for bad in ("v2", "embedding_v2; DROP TABLE kb_chunk", "Embedding_V2"):
        with pytest.raises(reembed.ReembedTargetError):
            reembed.target_column(pair, bad)


def test_target_is_validated_before_any_write(pg_conn):
    tables = [reembed._BY_NAME["kb_chunk"]]
    with pytest.raises(reembed.ReembedTargetError, match="does not exist"):
        reembed.validate_target(pg_conn, tables, "embedding_v2", 768)
    _add_target(pg_conn, "kb_chunk", "embedding_v2", 1024)
    with pytest.raises(reembed.ReembedTargetError, match=r"vector\(1024\)"):
        reembed.validate_target(pg_conn, tables, "embedding_v2", 768)
    # --check reports the width mismatch without sampling.
    col = reembed.check_drift(pg_conn, tables[0], target="embedding_v2")["columns"][0]
    assert (col["column_dim"], col["drift"], col["reason"]) == (1024, True, "dim")


def test_target_rebuild_is_idempotent_and_resumable(pg_conn):
    doc = _doc(pg_conn)
    rows = [_chunk(pg_conn, doc, f"đoạn {i}", ord_=i) for i in range(5)]
    _add_target(pg_conn, "kb_chunk", "embedding_v2", 768)
    table = reembed._BY_NAME["kb_chunk"]
    reembed.validate_target(pg_conn, [table], "embedding_v2", 768)

    first = reembed.reembed_table(pg_conn, table, batch_size=2, target="embedding_v2")
    assert first == {"rows": 5, "last_id": rows[-1]}
    assert all(_same(_vec(pg_conn, "kb_chunk", r, "embedding_v2"), f"đoạn {i}", "passage")
               for i, r in enumerate(rows))
    # The live column is untouched while the new one is built.
    assert all(_vec(pg_conn, "kb_chunk", r) is None for r in rows)
    # Re-run = 0 writes; an interrupted run resumes on the rows still NULL.
    assert reembed.reembed_table(pg_conn, table, target="embedding_v2")["rows"] == 0
    pg_conn.execute("UPDATE kb_chunk SET embedding_v2 = NULL WHERE id = %s", (rows[3],))
    pg_conn.commit()
    assert reembed.reembed_table(pg_conn, table, target="embedding_v2")["rows"] == 1
    assert reembed.check_drift(pg_conn, table, target="embedding_v2")["drift"] is False


def test_in_place_rebuild_resumes_after_an_id(pg_conn):
    doc = _doc(pg_conn)
    rows = [_chunk(pg_conn, doc, f"đoạn {i}", ord_=i) for i in range(4)]
    out = reembed.reembed_table(pg_conn, reembed._BY_NAME["kb_chunk"], after_id=rows[1])
    assert out == {"rows": 2, "last_id": rows[-1]}
    assert [_vec(pg_conn, "kb_chunk", r) is None for r in rows] == [True, True, False, False]


@pytest.fixture
def cli_conn(pg_conn, monkeypatch):
    """Point the CLI's ``psycopg.connect`` at the per-test clone (not closed by it)."""
    import contextlib

    import psycopg

    monkeypatch.setattr(psycopg, "connect",
                        lambda *a, **k: contextlib.nullcontext(pg_conn))
    return pg_conn


def test_cli_check_is_read_only_and_exits_on_drift(cli_conn, capsys):
    pg_conn = cli_conn
    doc = _doc(pg_conn)
    _chunk(pg_conn, doc, "a")
    assert reembed.main(["--check", "--table", "kb_chunk"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert (report["dim"], report["target"]) == (768, "embedding")
    assert report["tables"][0]["columns"][0]["missing"] == 1
    assert reembed.main(["--table", "kb_chunk"]) == 0
    capsys.readouterr()
    assert reembed.main(["--check", "--table", "kb_chunk"]) == 0


def test_cli_refuses_a_missing_target_before_writing(cli_conn, capsys):
    pg_conn = cli_conn
    doc = _doc(pg_conn)
    row = _chunk(pg_conn, doc, "a")
    assert reembed.main(["--table", "kb_chunk", "--target", "embedding_v9"]) == 2
    assert "does not exist" in capsys.readouterr().err
    assert _vec(pg_conn, "kb_chunk", row) is None
    assert reembed.main(["--after-id", "3"]) == 2  # resume needs exactly one table
