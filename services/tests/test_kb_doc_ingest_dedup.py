"""R-29 (T-6): re-ingest dedup excludes ``archived`` + has a way out.

Runs on REAL PostgreSQL (the autouse per-test clone of the migrated template), so
the ``kb_document.status`` CHECK (``WAVE2_DOC_STATUSES``, 8 values) and the dedup
predicate are both exercised against the real schema, not a Python stub.

What R-29 fixes and this file pins (red-when-reverted):

  * ``find_duplicate`` used to exclude ONLY ``'failed'`` (``status <> 'failed'``), so a
    document an admin ARCHIVED still blocked re-uploading the same file — "gỡ rồi nạp
    lại thì báo trùng, không có đường ra". Q27=(a): ``archived`` must NOT block (a new
    row is created, the old archived row is kept as the trail, never auto-restored),
    while ``superseded`` / ``incomplete`` / ``ocr_review`` / ``processing`` / ``ready``
    / ``link_only`` all STILL block. Revert the exclude list ⇒ ``TestExcludes`` fails.
  * ``find_duplicate`` returned a bare ``int`` (just the id), so every word on the
    admin screen about the duplicate was a guess. It now returns
    ``{"id","status","title"}`` (shape mirrors ``find_resumable``). Revert the shape
    ⇒ ``TestShape`` fails.
  * the upload caller (``ingest.ingest_document``) surfaces that status + title on the
    ``duplicate`` result (``duplicate_status`` / ``duplicate_title``) so the ingest
    job row can show them. Revert the caller ⇒ ``TestUploadCaller`` fails.

``find_duplicate`` matches by CONTENT HASH within a collection, so every fixture here
seeds a row by hash directly (status chosen per case) — the point under test is the
status predicate, not the parse/embed pipeline.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import doc_ingest
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.migrations.kb_quality_wave2 import WAVE2_DOC_STATUSES

TENANT = "fptshop"
COLL = "policy"
HASH = "a" * 32  # kb_document.hash is the 32-char sha256 prefix (_compute_hash)

DOC_MD = """Quy định QĐ-2026-310 về chế độ.

Điều 1. Phạm vi
Áp dụng cho toàn công ty.
"""


# ── helpers ──────────────────────────────────────────────────────────────────


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, "FPTShop"))
        return int(cur.fetchone()["id"])


def _collection(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_collection (tenant_id, name, source_type) VALUES (%s, %s, 'manual') "
            "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
            (TENANT, COLL))
        return int(cur.fetchone()["id"])


def _seed_doc(conn, *, status: str, content_hash: str = HASH,
              title: str = "Chế độ", doc_hash_suffix: str = "") -> int:
    """Insert one ``kb_document`` with a chosen status + content hash. Returns its id.

    Fills the columns the status's paired CHECK requires (``kb_quality_wave2``):
    ``incomplete`` needs ``error_code``, ``link_only`` needs ``external_url`` — so the
    row is a legal instance of that state, not a contrived one the DB would reject.
    """
    collection_id = _collection(conn)
    error_code = "CONTENT_INCOMPLETE" if status == "incomplete" else None
    external_url = "https://example.com/doc" if status == "link_only" else None
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_document (collection_id, source_uri, content, hash, version, "
            "title, status, error_code, external_url) "
            "VALUES (%s, '', %s, %s, 1, %s, %s, %s, %s) RETURNING id",
            (collection_id, DOC_MD, content_hash + doc_hash_suffix, title, status,
             error_code, external_url))
        doc_id = int(cur.fetchone()["id"])
    conn.commit()
    return doc_id


# ── shape ──────────────────────────────────────────────────────────────────────


class TestShape:
    def test_returns_id_status_title_dict_like_find_resumable(self):
        with kb_connection() as conn:
            collection_id = _collection(conn)
            doc_id = _seed_doc(conn, status="ready", title="Phụ cấp 2026")
            hit = doc_ingest.find_duplicate(conn, collection_id, HASH)
        assert hit == {"id": doc_id, "status": "ready", "title": "Phụ cấp 2026"}
        # same keys as find_resumable's contract, plus title
        assert set(hit) == {"id", "status", "title"}

    def test_none_when_no_row_has_the_hash(self):
        with kb_connection() as conn:
            collection_id = _collection(conn)
            _seed_doc(conn, status="ready", content_hash="b" * 32)
            assert doc_ingest.find_duplicate(conn, collection_id, HASH) is None


# ── status predicate ───────────────────────────────────────────────────────────

#: Every status the DB admits (``WAVE2_DOC_STATUSES``), split into the two that must
#: NOT block a re-ingest and the rest that must. Derived from the migration's own
#: vocabulary so a new status added there forces a decision here, never a silent gap.
_NON_BLOCKING = ("failed", "archived")
_BLOCKING = tuple(s for s in WAVE2_DOC_STATUSES if s not in _NON_BLOCKING)


class TestExcludes:
    @pytest.mark.parametrize("status", _NON_BLOCKING)
    def test_failed_and_archived_do_not_block(self, status):
        with kb_connection() as conn:
            collection_id = _collection(conn)
            _seed_doc(conn, status=status)
            assert doc_ingest.find_duplicate(conn, collection_id, HASH) is None

    @pytest.mark.parametrize("status", _BLOCKING)
    def test_every_other_status_still_blocks(self, status):
        with kb_connection() as conn:
            collection_id = _collection(conn)
            doc_id = _seed_doc(conn, status=status)
            hit = doc_ingest.find_duplicate(conn, collection_id, HASH)
            assert hit is not None and hit["id"] == doc_id and hit["status"] == status

    def test_the_two_sets_cover_the_full_vocabulary(self):
        # Guard against the vocabulary drifting out from under the parametrize above.
        assert set(_NON_BLOCKING) | set(_BLOCKING) == set(WAVE2_DOC_STATUSES)
        assert set(_NON_BLOCKING) & set(_BLOCKING) == set()

    def test_archived_and_ready_together_block_via_the_live_one(self):
        # An archived row and a live row share the hash: the live one must win, so the
        # re-ingest is still reported duplicate (not a new row) while the live copy
        # exists. Only when the live copy is gone does archived stop blocking.
        with kb_connection() as conn:
            collection_id = _collection(conn)
            _seed_doc(conn, status="archived", title="cũ")
            live = _seed_doc(conn, status="ready", title="đang dùng")
            hit = doc_ingest.find_duplicate(conn, collection_id, HASH)
        assert hit is not None and hit["id"] == live and hit["status"] == "ready"


# ── upload caller: the error has a way out ──────────────────────────────────────


class TestUploadCaller:
    def test_reingesting_an_archived_document_creates_a_new_row(self):
        """Q27=(a): gỡ (archive) rồi nạp lại ⇒ 2 row, bản cũ giữ nguyên archived."""
        with kb_connection() as conn:
            scope_id = _scope(conn)
            first = KnowledgeIngestor(conn, TENANT).ingest_document(
                collection_name=COLL, markdown=DOC_MD, title="Chế độ",
                doc_code="QĐ-2026-310", scope_ids=[scope_id], audience=[{"kind": "all"}])
            conn.commit()
            old_id = int(first["document_id"])
            # Archive it (the human "gỡ" decision).
            from services.runtime.knowledge import source_store
            source_store.archive_document(conn, TENANT, old_id)
            conn.commit()
            # Nạp lại the identical file.
            second = KnowledgeIngestor(conn, TENANT).ingest_document(
                collection_name=COLL, markdown=DOC_MD, title="Chế độ",
                doc_code="QĐ-2026-310", scope_ids=[scope_id], audience=[{"kind": "all"}])
            conn.commit()
            with conn.cursor() as cur:
                cur.execute("SELECT id, status FROM kb_document WHERE collection_id = "
                            "(SELECT id FROM kb_collection WHERE tenant_id=%s AND name=%s) "
                            "ORDER BY id", (TENANT, COLL))
                rows = [dict(r) for r in cur.fetchall()]
        assert second["status"] != "duplicate"          # not blocked
        new_id = int(second["document_id"])
        assert new_id != old_id                          # a brand new row
        by_id = {r["id"]: r["status"] for r in rows}
        assert by_id[old_id] == "archived"              # old row kept, NOT restored
        assert by_id[new_id] == "ready"                 # new row is live

    def test_reingesting_a_ready_document_is_a_duplicate_with_status_and_title(self):
        with kb_connection() as conn:
            scope_id = _scope(conn)
            first = KnowledgeIngestor(conn, TENANT).ingest_document(
                collection_name=COLL, markdown=DOC_MD, title="Chế độ hiện hành",
                doc_code="QĐ-2026-310", scope_ids=[scope_id], audience=[{"kind": "all"}])
            conn.commit()
            second = KnowledgeIngestor(conn, TENANT).ingest_document(
                collection_name=COLL, markdown=DOC_MD, title="Chế độ hiện hành",
                doc_code="QĐ-2026-310", scope_ids=[scope_id], audience=[{"kind": "all"}])
            conn.commit()
        assert second["status"] == "duplicate"
        assert second["document_id"] == first["document_id"]
        # The way out: the caller carries WHAT the duplicate is, not a bare id.
        assert second["duplicate_status"] == "ready"
        assert second["duplicate_title"] == "Chế độ hiện hành"
