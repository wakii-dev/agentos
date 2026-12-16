"""Knowledge ingestion pipeline.

Supports: Confluence URLs, runbook MD files, domain docs, past-run artifacts.
Calls redactor (incl HRRedactor for HR namespace) before storage.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from typing import Any

from services.runtime.knowledge.embedding import EmbedKind
from services.runtime.knowledge.guard_plane_scan import stamp_chunks, stamped_metas
from services.runtime.ai.redactor import (
    HRRedactor,
    PolicyRegistry,
    Redactor,
    RedactionPolicy,
    UnknownPolicyError,
)

logger = logging.getLogger(__name__)

# Chunk size in characters
CHUNK_SIZE = 512
CHUNK_OVERLAP = 64


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks."""
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start = end - overlap
        if start >= len(text):
            break
    return chunks


def _compute_hash(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()[:32]


def _embed_text(text: str, *, kind: EmbedKind = "query") -> list[float]:
    """Embed a single text via the configured provider (Wave B1, R-01).

    Replaces the former MD5 pseudo-embedding (which made similarity meaningless
    hash-noise). Production uses a local sentence-transformers multilingual
    model; tests/CI use a deterministic mock. The backend is config-driven
    (:mod:`services.api.config`), never a scattered env read.
    """
    from .embedding import get_embedding_provider

    return _embed_batch([text], get_embedding_provider(), kind=kind)[0]


def _embed_batch(
    texts: list[str], provider: Any = None, *, kind: EmbedKind = "passage",
) -> list[list[float]]:
    """Embed many texts in one provider call, timed for observability (R-10).

    ``kind='passage'`` for stored chunks (default), ``'query'`` for search text."""
    from services.api.config import get_embedding_backend
    from .embedding import get_embedding_provider
    from . import metrics as _m

    if provider is None:
        provider = get_embedding_provider()
    if not texts:
        return []
    # Label by the stable backend kind (mock|local), NOT the model id — that keeps
    # the metric's label cardinality bounded and stable across model swaps (R-10).
    with _m.measure_embedding(backend=get_embedding_backend()):
        return provider.embed(texts, kind=kind)


class KnowledgeIngestor:
    """Ingests documents into the knowledge base with redaction and chunking."""

    def __init__(self, conn: Any, tenant_id: str, namespace: str = "general"):
        # Fail-closed tenant (R-03): never accept a None/empty tenant — that was
        # the shared-bucket bug. A tenant-less caller is a misconfiguration, not
        # a "default" namespace to write into.
        if not tenant_id:
            raise ValueError(
                "KnowledgeIngestor requires a non-empty tenant_id (fail-closed: "
                "no shared/None bucket)"
            )
        self.conn = conn
        self.tenant_id = tenant_id
        self.namespace = namespace

    def _get_redactor(self) -> Redactor:
        """Return HRRedactor for HR namespace, base Redactor otherwise."""
        if self.namespace.startswith("hr"):
            return HRRedactor()
        return Redactor()

    def _get_redaction_policy(self) -> RedactionPolicy | None:
        """Get redaction policy for namespace."""
        registry = PolicyRegistry.get_instance()
        try:
            if self.namespace.startswith("hr"):
                return registry.get("hr", "hr_full")
            elif self.namespace.startswith("finance"):
                return registry.get("finance", "r1_nl_to_dsl")
            return None
        except UnknownPolicyError:
            return None

    def ensure_collection(self, name: str, source_type: str = "manual") -> int:
        """Create or get collection. Returns collection_id."""
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM kb_collection WHERE tenant_id=%s AND name=%s",
                (self.tenant_id, name),
            )
            row = cur.fetchone()
            if row:
                return row["id"]
            cur.execute(
                "INSERT INTO kb_collection (tenant_id, name, source_type) VALUES (%s, %s, %s) RETURNING id",
                (self.tenant_id, name, source_type),
            )
            cid = cur.fetchone()["id"]
        self.conn.commit()
        return cid

    def ingest(
        self,
        collection_name: str,
        content: str,
        source_uri: str = "",
        source_type: str = "manual",
        metadata: dict | None = None,
    ) -> dict[str, Any]:
        """Ingest a document: redact → chunk → embed → store.

        Returns dict with document_id, chunk_count, redacted flag.
        """
        from .rls import set_tenant_scope

        set_tenant_scope(self.conn, self.tenant_id)  # RLS defense-in-depth (R-03)
        content_hash = _compute_hash(content)
        collection_id = self.ensure_collection(collection_name, source_type)

        # Check for duplicate
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM kb_document WHERE collection_id=%s AND hash=%s",
                (collection_id, content_hash),
            )
            if cur.fetchone():
                return {"document_id": None, "chunk_count": 0, "skipped": True}

        # Redact before storage
        redacted = False
        policy = self._get_redaction_policy()
        if policy:
            redactor = self._get_redactor()
            content, _token_map = redactor.redact(content, policy)
            redacted = True

        # Chunk, embed and Guardian-stamp BEFORE the write transaction opens: the
        # sequential engine calls must not idle inside it. The commit ends the
        # dedup read's transaction; the tenant scope is re-set before the writes.
        self.conn.commit()
        chunks = _chunk_text(content)
        embeddings = _embed_batch(chunks, kind="passage")
        stamps = stamp_chunks(chunks, f"kb:{content_hash}")

        set_tenant_scope(self.conn, self.tenant_id)
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_document (collection_id, source_uri, content, hash, version) "
                "VALUES (%s, %s, %s, %s, 1) RETURNING id",
                (collection_id, source_uri, content, content_hash),
            )
            doc_id = cur.fetchone()["id"]
        with self.conn.cursor() as cur:
            for i, (chunk_text, embedding) in enumerate(zip(chunks, embeddings)):
                meta_json = json.dumps(
                    {**(metadata or {}), **({"guard_scan": stamps[i]} if stamps[i] else {})})
                cur.execute(
                    "INSERT INTO kb_chunk (document_id, ord, text, embedding, metadata) VALUES (%s, %s, %s, %s, %s)",
                    (doc_id, i, chunk_text, json.dumps(embedding), meta_json),
                )

        self.conn.commit()
        return {"document_id": doc_id, "chunk_count": len(chunks), "redacted": redacted, "skipped": False}

    # ── Structured document ingest (spec kb-policy-chatbot T-3) ───────────────

    def ingest_document(
        self,
        *,
        collection_name: str,
        markdown: str,
        title: str,
        scope_ids: list[int],
        audience: list[dict[str, Any]] | None = None,
        doc_code: str | None = None,
        mime_type: str | None = None,
        object_key: str | None = None,
        effective_from: date | None = None,
        effective_to: date | None = None,
        owner_contact: str | None = None,
        supersedes_id: int | None = None,
        source_id: int | None = None,
        external_id: str | None = None,
        source_uri: str = "",
        source_type: str = "upload",
        metadata: dict | None = None,
        provenance: str | None = None,
        source_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        """Ingest already-materialized Markdown as a lifecycle-managed document.

        Structure-aware counterpart of :meth:`ingest` (R-01, R-02, R-04, R-17):
        splits by Vietnamese legal structure / Markdown headings, writes
        ``kb_section`` + ``kb_chunk`` (with ``section_path``/``page_from`` and
        ``passage:``-prefixed embeddings), the visibility rows
        (``kb_document_audience``) and the applicability rows (``kb_applicability``),
        then supersedes the previous version.

        Chunks are packed one level coarser than sections (``kb-harness-hardening``
        R-8): a short ``Điều`` is one chunk rather than one per ``Khoản``, and the
        vector is built from ``section_path + body`` while ``kb_chunk.text`` keeps the
        body alone. Section rows are unchanged by that packing, so every FAQ pointer
        (``kb_faq.section_ord``) still resolves.

        Contracts:

        * ``scope_ids`` is REQUIRED — content without applicability must never reach
          ``ready`` (ADR-0054 §1); an empty list raises ``ValueError``.
        * ``audience`` may be empty: that is **fail-closed**, not "public" — no
          audience row means no user can retrieve the document. The API layer passes
          ``[{"kind": "all"}]`` explicitly when a document is tenant-wide (R-03).
        * the namespace redaction policy of :meth:`ingest` is applied unchanged.
        * status walks ``processing`` → (chunks written) → ``ready`` in one
          transaction; any exception records ``failed`` + ``error_code`` and re-raises.
        * ``provenance`` is the ``ParsedSource.provenance`` the parse step reported
          (``None`` for every text-layer path, ``"ocr"`` for a scanned PDF the vision
          tier read). It is handed to :func:`doc_ingest.mark_ready`, which parks
          OCR-derived text on ``ocr_review`` instead of ``ready`` — unverified
          machine-read text must never become retrievable without a human
          (spec ``kb-ocr-scanned-pdf`` R-7).
        * ``source_bytes`` is the ORIGINAL file the Markdown was parsed from. Given,
          the document's tables are read as a grid and stored into ``kb_table`` in
          the same transaction as the sections (R-1/R-6 — see
          :mod:`.table_ingest`); absent (a caller that only has Markdown, e.g. the
          golden fixture pack), that step is skipped and nothing else changes.
          Tables need the grid, and the grid only exists in the source file.

        Returns ``{document_id, chunk_count, section_count, redacted, skipped,
        superseded_ids, status}`` where ``status`` is the status actually written
        (``ready`` | ``ocr_review``), not an assumption — callers (the ingest
        activity's job row) must not have to re-derive it.
        """
        from . import metrics as _m
        from .doc_ingest import (
            clear_partial, find_duplicate, find_resumable, insert_document, mark_failed,
            mark_ready,
            normalize_audience, normalize_scope_ids, supersede_previous,
            write_applicability, write_audience, write_chunks, write_sections,
        )
        from .chunk_pack import chunk_embedding_text
        from .rls import set_tenant_scope
        from .structure import split_document
        from . import doc_quality, faq_lifecycle, kb_events, table_ingest, tenant_vocabulary

        scopes = normalize_scope_ids(scope_ids)
        audience_pairs = normalize_audience(audience)
        if not (markdown or "").strip():
            raise ValueError("Nội dung tài liệu rỗng — không có gì để nạp.")

        set_tenant_scope(self.conn, self.tenant_id)  # RLS defense-in-depth (R-03)
        collection_id = self.ensure_collection(collection_name, source_type)
        # ensure_collection commits, which ends the transaction and therefore drops
        # the transaction-local `app.tenant` GUC — re-assert it so every write below
        # still carries the RLS scope (harmless today since RLS is ENABLE-not-FORCE,
        # required the day it is FORCEd).
        set_tenant_scope(self.conn, self.tenant_id)

        content = markdown
        redacted = False
        policy = self._get_redaction_policy()
        if policy:
            content, _token_map = self._get_redactor().redact(content, policy)
            redacted = True

        content_hash = _compute_hash(content)
        resumable = find_resumable(self.conn, collection_id, object_key)
        if resumable is not None and resumable["status"] == "ready":
            # A previous attempt of THIS upload already finished — idempotent success.
            return {"document_id": resumable["id"], "chunk_count": 0, "section_count": 0,
                    "redacted": redacted, "skipped": True, "superseded_ids": [],
                    "status": "ready"}
        duplicate = None if resumable else find_duplicate(
            self.conn, collection_id, content_hash)
        if duplicate is not None:
            # Report WHICH document already holds this content AND its state + title,
            # so the caller (job row / admin UI) can point at it with real words
            # instead of a bare id (R-29). ``duplicate_status``/``duplicate_title``
            # ride the result the activity returns; the ingest-job ``status`` stays
            # the four-value vocabulary (``duplicate``), these two carry the detail.
            return {"document_id": duplicate["id"], "chunk_count": 0,
                    "section_count": 0, "redacted": redacted, "skipped": True,
                    "superseded_ids": [], "status": "duplicate",
                    "duplicate_status": duplicate["status"],
                    "duplicate_title": duplicate["title"]}

        if resumable is not None:
            # Same upload, killed mid-way: wipe its partial children and continue on
            # the SAME row (ids the job row already points at stay valid).
            doc_id = resumable["id"]
            clear_partial(self.conn, doc_id)
            # The row keeps its id but takes THIS run's text: a re-upload (UC6) / OCR
            # edit resumes the same row with a new file, and `content` is what the
            # FAQ gate, section split and date extraction read (same hash rule).
            with self.conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET content = %s, hash = %s, "
                            "updated_at = NOW() WHERE id = %s",
                            (content, content_hash, doc_id))
        else:
            doc_id = insert_document(
                self.conn, collection_id, content=content, content_hash=content_hash,
                title=title or "", doc_code=doc_code, mime_type=mime_type,
                object_key=object_key, effective_from=effective_from,
                effective_to=effective_to, owner_contact=owner_contact,
                supersedes_id=supersedes_id, source_id=source_id, external_id=external_id,
                source_uri=source_uri,
            )
        # Commit the `processing` row on its own so a later failure still has a row
        # to flip to `failed` (the admin screen must show WHY an upload failed). The
        # commit drops the transaction-local RLS GUC; it is re-asserted right before
        # the writes — NOT here: setting it opens a transaction, and holding that
        # transaction idle across the minutes-long embed trips the pool's
        # idle_in_transaction_session_timeout and kills the connection (incident
        # 2026-10-09, 900-row Q&A workbook).
        self.conn.commit()

        try:
            with _m.measure_ingest("structure"):
                sections, chunks = split_document(content)
            # Embed BEFORE opening the write transaction: a long document's embed is
            # CPU-minutes, and holding kb_section/kb_chunk row locks across it is
            # exactly what stalled a live chat turn (the idempotent boot DDL that
            # every ``Store()`` runs then waits for AccessExclusive). Nothing in the
            # embed step touches the DB, so it belongs outside the write window.
            #
            # The VECTOR is built from breadcrumb + body (R-8), the stored/cited text
            # stays the body — through the one composer the re-embed CLI also uses, so
            # the two can never embed different text for the same row.
            with _m.measure_ingest("embed"):
                embeddings = _embed_batch(
                    [chunk_embedding_text(c.section_path, c.text, title or "") for c in chunks],
                    kind="passage",
                )
            # Tables, like the embed above, are CPU over the SOURCE FILE and must be
            # read BEFORE the write window opens (PyMuPDF `find_tables` on a long
            # policy PDF is seconds, and `kb_section` locks must not be held across
            # it). Only the SQL half runs inside the transaction below. Without
            # `source_bytes` there is no grid to read, so the step is skipped.
            tables: tuple[Any, ...] = ()
            if source_bytes:
                with _m.measure_ingest("tables"):
                    tables = table_ingest.read_tables(
                        source_bytes, (object_key or "").rsplit("/", 1)[-1])
            # The per-chunk Guardian scan is slow too (sequential engine calls): stamp
            # BEFORE the write window, which then only writes.
            with _m.measure_ingest("stamp"):
                metas = stamped_metas(metadata, chunks, doc_id)
            with _m.measure_ingest("store"):
                set_tenant_scope(self.conn, self.tenant_id)
                section_ids = write_sections(self.conn, doc_id, self.tenant_id, sections)
                write_chunks(self.conn, doc_id, chunks, section_ids, embeddings, metadata,
                             doc_title=title or "", metas=metas)
                # kb_table in the SAME transaction as the sections: `kb_table.section_id`
                # points at a row written two lines up, so a table can neither outlive
                # nor precede its section. The gate decides each table's status
                # (published | quarantined) — this call site cannot override it.
                if tables:
                    table_ingest.persist_tables(
                        self.conn, self.tenant_id, document_id=doc_id, tables=tables,
                        sections=sections, section_ids=section_ids, scope_ids=scopes,
                        doc_title=title or "")
                    doc_quality.record_table_flags(
                        self.conn, doc_id, verdicts=table_ingest.verdicts_of(tables))
                write_audience(self.conn, doc_id, self.tenant_id, audience_pairs)
                write_applicability(self.conn, doc_id, self.tenant_id, scopes)
                # ORDER IS LOAD-BEARING (TD-0374). `mark_ready` first: it CHOOSES the
                # terminal status (R-7 — OCR text goes to `ocr_review`, everything
                # else to `ready`), and `supersede_previous` only retires a previous
                # version while THIS document is already `ready`. Reversed — as it
                # was — a scanned PDF retired the live version and then parked itself
                # on `ocr_review`, leaving the `doc_code` with nothing retrievable
                # until a human approved. For an OCR document the retire therefore
                # returns [] here and is taken later by `doc_ingest.resolve_ocr_review`.
                # Status is read back rather than assumed, so the job row downstream
                # reports what the DB actually holds.
                status = mark_ready(self.conn, doc_id, provenance=provenance)
                superseded = supersede_previous(
                    self.conn, self.tenant_id, new_document_id=doc_id,
                    supersedes_id=supersedes_id, source_id=source_id,
                    external_id=external_id,
                )
                # R-9 (kb-learning-loop): the tenant's capitalised wording, so the
                # redactor stops masking its own place/programme names. SAVEPOINT-ed;
                # a miss only means more masking (read requires a serving document).
                tenant_vocabulary.index_document_safely(self.conn, self.tenant_id, doc_id)
                self.conn.commit()
                tenant_vocabulary.invalidate_vocabulary(self.tenant_id)
        except Exception as exc:  # noqa: BLE001 - record `failed` for ANY cause, then
            # RE-RAISE. The status row is the admin's only signal that an upload died
            # (R-01), so it must be written whatever broke: parse, embed, or SQL.
            self.conn.rollback()
            set_tenant_scope(self.conn, self.tenant_id)
            mark_failed(self.conn, doc_id, type(exc).__name__)
            # R-1 (spec kb-golden-90): a RE-ingest reaches here on a document that
            # was already `ready` with published FAQ (``find_resumable`` accepts
            # `ready`), and `failed` is not servable — so the derived rows are
            # retracted in the same transaction as the status write. Applied here
            # because `doc_ingest.mark_failed` carries no tenant and its module is at
            # the 500-LOC budget; ``faq_lifecycle.STATUS_WRITER_MODULES`` registers
            # this module so the contract test holds the call in place.
            faq_lifecycle.sync_for_document(self.conn, doc_id,
                                            tenant_id=self.tenant_id)
            kb_events.processing_failed(self.conn, self.tenant_id, doc_id,
                                        type(exc).__name__)   # BR-15, same transaction
            self.conn.commit()
            kb_events.flush_now()   # R-16: deliver the committed notice at once
            logger.exception("kb ingest failed for document %s", doc_id)
            raise

        return {"document_id": doc_id, "chunk_count": len(chunks),
                "section_count": len(sections), "redacted": redacted, "skipped": False,
                "superseded_ids": superseded, "status": status}
