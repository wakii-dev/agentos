"""SQL writers for structured KB document ingest (spec T-3; ADR-0047 §5, ADR-0054).

Split out of :mod:`services.runtime.knowledge.ingest` so each file stays inside
its code-health size budget. Every statement is parameterized; every write is
tenant-scoped (the tenant is denormalised onto the child tables so one uniform
RLS policy covers them — see ``migrations/knowledge_policy_kb.py``).

Lifecycle contract implemented here (R-01, R-02):

* ``kb_document`` is inserted as ``processing`` and **committed** — a crash or a
  parse failure must still leave an admin-visible row to flip to ``failed``.
* sections + chunks + audience + applicability + the flip to ``ready`` run in ONE
  transaction, so a partially-embedded document is never retrievable.
* supersede marks the previous version ``superseded`` **within the same tenant
  only**, by explicit ``supersedes_id`` or by a matching ``(source_id, external_id)``.
"""
from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Iterable, Sequence

from .structure import Chunk, Section

logger = logging.getLogger(__name__)

AUDIENCE_KINDS = ("all", "group", "role")


def normalize_audience(audience: Iterable[dict[str, Any]] | None) -> list[tuple[str, str]]:
    """Validate + dedupe audience entries into ``(kind, value)`` pairs.

    Fail-closed: an empty/absent list stays empty (⇒ no audience row ⇒ nobody can
    read the document). ``kind='all'`` always carries the empty value so the
    ``(document_id, kind, value)`` primary key collapses duplicates.
    """
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for entry in audience or []:
        if not isinstance(entry, dict):
            raise ValueError(f"audience entry phải là dict, nhận {type(entry).__name__}")
        kind = str(entry.get("kind") or "").strip()
        if kind not in AUDIENCE_KINDS:
            raise ValueError(
                f"audience.kind không hợp lệ: {kind!r} (chỉ nhận {AUDIENCE_KINDS})"
            )
        value = "" if kind == "all" else str(entry.get("value") or "").strip()
        if kind != "all" and not value:
            raise ValueError(f"audience.kind={kind!r} cần 'value' không rỗng")
        pair = (kind, value)
        if pair not in seen:
            seen.add(pair)
            out.append(pair)
    return out


def normalize_scope_ids(scope_ids: Sequence[Any] | None) -> list[int]:
    """Validate applicability scope ids. REQUIRED non-empty (R-17, ADR-0054 §1)."""
    if not scope_ids:
        raise ValueError(
            "Nội dung phải khai phạm vi áp dụng (scope_ids) trước khi được dùng — "
            "không có phạm vi thì không được chuyển sang trạng thái 'ready'."
        )
    out: list[int] = []
    for raw in scope_ids:
        try:
            value = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"scope_id không hợp lệ: {raw!r}") from exc
        if value not in out:
            out.append(value)
    return out


def insert_document(
    conn: Any, collection_id: int, *, content: str, content_hash: str,
    title: str, doc_code: str | None, mime_type: str | None, object_key: str | None,
    effective_from: date | None, effective_to: date | None, owner_contact: str | None,
    supersedes_id: int | None, source_id: int | None, external_id: str | None,
    source_uri: str, version: int = 1,
) -> int:
    """Insert the ``processing`` document row; returns its id. Caller commits."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_document (collection_id, source_uri, content, hash, version, "
            "doc_code, title, status, effective_from, effective_to, supersedes_id, "
            "object_key, mime_type, owner_contact, source_id, external_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'processing', %s, %s, %s, %s, %s, %s, %s, %s) "
            "RETURNING id",
            (collection_id, source_uri, content, content_hash, version, doc_code, title,
             effective_from, effective_to, supersedes_id, object_key, mime_type,
             owner_contact, source_id, external_id),
        )
        return int(cur.fetchone()["id"])


def write_sections(
    conn: Any, document_id: int, tenant_id: str, sections: Sequence[Section],
) -> dict[int, int]:
    """Insert ``kb_section`` rows; returns ``{section.ord: section_id}``."""
    ids: dict[int, int] = {}
    with conn.cursor() as cur:
        for section in sections:
            cur.execute(
                "INSERT INTO kb_section (document_id, tenant_id, section_path, "
                "content_hash, ord) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (document_id, tenant_id, section.section_path, section.content_hash,
                 section.ord),
            )
            ids[section.ord] = int(cur.fetchone()["id"])
    return ids


def write_chunks(
    conn: Any, document_id: int, chunks: Sequence[Chunk],
    section_ids: dict[int, int], embeddings: Sequence[Sequence[float]],
    metadata: dict[str, Any] | None = None,
) -> int:
    """Insert ``kb_chunk`` rows (embedding + section linkage + page). Returns count."""
    if len(chunks) != len(embeddings):
        raise ValueError(
            f"chunk/embedding mismatch: {len(chunks)} chunks vs {len(embeddings)} vectors"
        )
    meta_json = json.dumps(metadata or {})
    with conn.cursor() as cur:
        for chunk, embedding in zip(chunks, embeddings):
            cur.execute(
                "INSERT INTO kb_chunk (document_id, ord, text, embedding, metadata, "
                "section_path, page_from, section_id) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (document_id, chunk.ord, chunk.text, json.dumps(list(embedding)),
                 meta_json, chunk.section_path, chunk.page_from,
                 section_ids.get(chunk.section_ord)),
            )
    return len(chunks)


def write_audience(
    conn: Any, document_id: int, tenant_id: str, audience: Sequence[tuple[str, str]],
) -> int:
    """Insert ``kb_document_audience`` rows. Zero rows ⇒ invisible to everyone."""
    if not audience:
        logger.warning(
            "kb document %s ingested with NO audience row — fail-closed: no user can "
            "retrieve it until an audience is set (R-03)", document_id,
        )
        return 0
    with conn.cursor() as cur:
        for kind, value in audience:
            cur.execute(
                "INSERT INTO kb_document_audience (document_id, tenant_id, kind, value) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (document_id, kind, value) DO NOTHING",
                (document_id, tenant_id, kind, value),
            )
    return len(audience)


def write_applicability(
    conn: Any, document_id: int, tenant_id: str, scope_ids: Sequence[int],
) -> int:
    """Insert ``kb_applicability`` rows for ``subject_kind='document'`` (R-17)."""
    with conn.cursor() as cur:
        for scope_id in scope_ids:
            cur.execute(
                "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, tenant_id) "
                "VALUES ('document', %s, %s, %s) "
                "ON CONFLICT (subject_kind, subject_id, scope_id) DO NOTHING",
                (document_id, scope_id, tenant_id),
            )
    return len(scope_ids)


def supersede_previous(
    conn: Any, tenant_id: str, *, new_document_id: int, supersedes_id: int | None,
    source_id: int | None, external_id: str | None,
) -> list[int]:
    """Mark the previous version(s) ``superseded``; returns the affected ids.

    Two explicit grounds only (ADR-0054 §2 "thay thế chỉ khi có căn cứ tường minh"):
    an operator-supplied ``supersedes_id``, or the same source record re-ingested
    (``source_id`` + ``external_id`` match). Scoped to the SAME tenant via
    ``kb_collection`` — a cross-tenant id can never be flipped.
    """
    affected: list[int] = []
    with conn.cursor() as cur:
        if supersedes_id:
            cur.execute(
                "UPDATE kb_document d SET status='superseded', updated_at=NOW() "
                "WHERE d.id=%s AND d.id <> %s AND d.status IN ('ready', 'processing') "
                "AND EXISTS (SELECT 1 FROM kb_collection c "
                "            WHERE c.id = d.collection_id AND c.tenant_id = %s) "
                "RETURNING d.id",
                (int(supersedes_id), new_document_id, tenant_id),
            )
            affected += [int(r["id"]) for r in cur.fetchall()]
        if source_id and external_id:
            cur.execute(
                "UPDATE kb_document d SET status='superseded', updated_at=NOW() "
                "WHERE d.source_id=%s AND d.external_id=%s AND d.id <> %s "
                "AND d.status = 'ready' "
                "AND EXISTS (SELECT 1 FROM kb_collection c "
                "            WHERE c.id = d.collection_id AND c.tenant_id = %s) "
                "RETURNING d.id",
                (int(source_id), str(external_id), new_document_id, tenant_id),
            )
            affected += [int(r["id"]) for r in cur.fetchall()]
    return sorted(set(affected))


def mark_ready(conn: Any, document_id: int) -> None:
    """Flip ``processing`` → ``ready`` (same transaction as the chunk writes)."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET status='ready', error_code=NULL, updated_at=NOW() "
            "WHERE id=%s",
            (document_id,),
        )


def mark_failed(conn: Any, document_id: int, error_code: str) -> None:
    """Record a terminal ingest failure on an already-committed document row."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET status='failed', error_code=%s, updated_at=NOW() "
            "WHERE id=%s",
            (error_code[:120], document_id),
        )


def find_resumable(conn: Any, collection_id: int, object_key: str | None) -> dict | None:
    """The row a PREVIOUS attempt of this same upload left behind, if any.

    A Temporal retry (worker scaled down / killed mid-embed) re-runs the activity
    with the same ``object_key``. Without this check the retry finds its own
    half-written row by content hash, reports ``duplicate`` and leaves the row in
    ``processing`` forever. Same object key ⇒ same upload ⇒ resume it.
    """
    if not object_key:
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, status FROM kb_document WHERE collection_id=%s AND object_key=%s "
            "AND status IN ('processing', 'ready') ORDER BY id DESC LIMIT 1",
            (collection_id, object_key),
        )
        row = cur.fetchone()
    return {"id": int(row["id"]), "status": str(row["status"])} if row else None


def clear_partial(conn: Any, document_id: int) -> None:
    """Drop children a killed attempt may have written (one transaction, caller commits)."""
    with conn.cursor() as cur:
        # Children first (kb_chunk → kb_section FK). Fixed statements, no interpolation.
        cur.execute("DELETE FROM kb_chunk WHERE document_id = %s", (document_id,))
        cur.execute("DELETE FROM kb_section WHERE document_id = %s", (document_id,))
        cur.execute("DELETE FROM kb_document_audience WHERE document_id = %s", (document_id,))
        cur.execute("DELETE FROM kb_applicability WHERE subject_kind = 'document' "
                    "AND subject_id = %s", (document_id,))


def find_duplicate(conn: Any, collection_id: int, content_hash: str) -> int | None:
    """Existing document id with the same content hash in the collection, if any."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_document WHERE collection_id=%s AND hash=%s "
            "AND status <> 'failed' ORDER BY id LIMIT 1",
            (collection_id, content_hash),
        )
        row = cur.fetchone()
    return int(row["id"]) if row else None


__all__ = [
    "AUDIENCE_KINDS", "clear_partial", "find_duplicate", "find_resumable", "insert_document", "mark_failed", "mark_ready",
    "normalize_audience", "normalize_scope_ids", "supersede_previous",
    "write_applicability", "write_audience", "write_chunks", "write_sections",
]
