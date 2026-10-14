"""Incremental source sync: classify, stage, archive, report (T-15, ADR-0055 §2).

The logic behind the ``kb_sync_source`` activity, kept out of the activity module so
each file stays inside its size budget and so the decision rules are unit-testable
without Temporal.

What a run does, and WHY in this order:

1. **list** — ``connector.list_changes(since)``, where ``since`` is
   ``kb_source.sync_cursor``. Paging lives in the connector.
2. **classify** against ``kb_sync_state`` — the CHEAP check first
   (``external_version`` / ``updated_at``): a record whose change signal is
   unchanged is reported ``unchanged`` and never downloaded. ADR-0055 §2 exists
   exactly so an unchanged corpus costs nothing.
3. **stage** — fetch the bytes, hash them, and compare with the stored
   ``content_hash``. This is the AUTHORITATIVE check: a source that does not keep a
   version field would otherwise re-embed everything every run. Unchanged ⇒ skip.
   Changed ⇒ upload the original to MinIO under the tenant-scoped key and build the
   payload for the EXISTING ingest path.
4. **ingest** — the caller (the workflow) starts :class:`KbIngestWorkflow` per
   staged record. Nothing is re-implemented here: same parse (Part A), same
   sections/chunks/audience/applicability, same supersede-by-``(source_id,
   external_id)``, same FAQ derivation.
5. **archive** — a record the source marked deleted, or (on a FULL listing only)
   one that disappeared, archives its document and gets a tombstone.
6. **report** — counts + errors into ``kb_sync_run``; the cursor advances only
   after a successful listing.

Idempotency, by construction: run twice with no upstream change ⇒ step 2 or 3
classifies every record ``unchanged``, nothing is uploaded, no document is touched,
and the report shows zeros.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .connectors.base import ConnectorError, SourceRecord

logger = logging.getLogger("agentops.kb.sync")

#: Max records STAGED (downloaded + uploaded + queued for ingest) in one run. A
#: first full sync of a large QMS would otherwise build a Temporal payload beyond
#: the server's limit and hold one activity for hours. The remainder is reported as
#: ``pending_remaining`` and picked up by the next run — the cursor only advances
#: when the whole listing was consumed, so nothing is skipped.
MAX_STAGED_PER_RUN = 200

#: Max records a connector may return from ONE ``list_changes`` pass. THE SINGLE
#: SOURCE OF TRUTH for this number: the REST adapter imports it as its own cap, and
#: :func:`detect_vanished` uses it to tell a complete listing from a truncated one.
#: Were the two numbers to drift, a truncated listing would look complete and the
#: tail of the corpus would be archived as "deleted at source".
MAX_LISTED_RECORDS = 5_000

#: Outcome keys of a sync report (mirrors ``SYNC_OUTCOMES`` in the migration).
OUTCOMES = ("new", "updated", "unchanged", "archived", "failed")

#: Fallback extension for a record whose content came inline (no filename, no
#: download url). Markdown is a first-class Part A format, so the text is parsed
#: with structure instead of being treated as an opaque blob.
INLINE_SUFFIX = ".md"


def content_hash(data: bytes) -> str:
    """SHA-256 of the ORIGINAL bytes — the authoritative change signal.

    Deliberately NOT the hash ``kb_document.hash`` stores (that one is over the
    redacted Markdown, after Part A). Hashing the source bytes lets the sync skip a
    record before parsing, and keeps the two layers independent: a change in the
    parser must not look like a change at the source.
    """
    return hashlib.sha256(data).hexdigest()


def record_to_wire(record: SourceRecord) -> dict[str, Any]:
    """JSON-safe form of a record (Temporal payloads are JSON)."""
    return {
        "external_id": record.external_id, "title": record.title,
        "external_version": record.external_version,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
        "deleted": record.deleted, "content": record.content,
        "download_url": record.download_url, "content_type": record.content_type,
        "filename": record.filename, "doc_code": record.doc_code,
        "effective_from": record.effective_from, "effective_to": record.effective_to,
    }


@dataclass
class SyncReport:
    """Mutable tally of one run — becomes ``kb_sync_run.counts`` / ``.errors``."""

    counts: dict[str, int] = field(
        default_factory=lambda: {key: 0 for key in OUTCOMES})
    errors: list[dict[str, str]] = field(default_factory=list)
    pending_remaining: int = 0

    def bump(self, outcome: str, count: int = 1) -> None:
        self.counts[outcome] = self.counts.get(outcome, 0) + count

    def fail(self, external_id: str, message: str, *, reason: str = "error") -> None:
        self.bump("failed")
        self.errors.append({"external_id": external_id, "reason": reason,
                            "message": str(message)[:300]})

    @property
    def changed(self) -> int:
        return self.counts.get("new", 0) + self.counts.get("updated", 0)

    def as_dict(self) -> dict[str, Any]:
        return {**self.counts, "pending_remaining": self.pending_remaining}


def classify(record: SourceRecord, state: dict[str, Any] | None, *,
             trust_signal: bool = True) -> str:
    """``new`` | ``updated`` | ``unchanged`` | ``archived`` for one listed record.

    ``unchanged`` is only returned when the source gave a change signal AND it
    matches AND we already hold a live document for the record. Without a signal
    the verdict is deferred to the content hash (the record is treated as
    ``updated`` and skipped later if the bytes are identical) — never guessed.

    ``trust_signal=False`` disables the cheap short-circuit entirely, so every
    record is downloaded and compared by CONTENT. That is what a FULL pass does
    (first sync, or an admin "sync lại từ đầu" that cleared the watermark): it is
    the only way to catch a source that changed a document WITHOUT advertising it,
    and the only remedy an operator has for one. An incremental pass keeps trusting
    the signal — it has to, since a source that does not move ``updated_at`` would
    not even appear in an ``updated_since`` listing.
    """
    if record.deleted:
        return "archived"
    if not state or not state.get("document_id"):
        return "new"
    if state.get("deleted_at"):
        # Re-appeared at the source after a tombstone ⇒ ingest it again.
        return "new"
    signal = record.change_key
    if not trust_signal or not signal:
        return "updated"
    stored = str(state.get("external_version") or "")
    if not stored and state.get("external_updated_at"):
        stored = _iso(state["external_updated_at"])
    return "unchanged" if stored and stored == signal else "updated"


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value or "")


def staged_filename(record: SourceRecord) -> str:
    """A safe filename for the staged original.

    Precedence: the mapped ``filename`` → the ``download_url`` basename → the
    external id. Always sanitised through the shared ``object_keys.safe_filename``
    (no traversal, no separators, no dot-prefix) because every field of a record is
    SOURCE-controlled input.

    An extension is appended ONLY when it is KNOWN (the source's own name carries
    one, the content-type maps to one, or the content arrived inline as text).
    ``content_formats.classify_content`` trusts the extension ABOVE the
    content-type and the magic bytes, so inventing one would actively mis-parse the
    document; leaving the name extension-less lets Part A classify by content-type
    and then by sniffing, and fail loud if neither is conclusive.
    """
    from .object_keys import safe_filename

    raw = (record.filename or "").strip()
    if not raw and record.download_url:
        raw = str(record.download_url).split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    if not raw:
        raw = record.external_id
    name = safe_filename(raw, fallback="document")
    if "." in name:
        return name
    suffix = suffix_from_mime(record.content_type)
    if suffix:
        return f"{name}{suffix}"
    return f"{name}{INLINE_SUFFIX}" if record.content is not None else name


#: content-type → extension, restricted to formats document-ingestion Part A can
#: actually materialise (``source_parse.SUPPORTED_FORMATS`` + plain text).
_MIME_SUFFIX = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "text/markdown": ".md",
    "text/html": ".html",
    "text/plain": ".txt",
}


def suffix_from_mime(content_type: str | None) -> str:
    """Extension for a KNOWN content-type, else ``''`` (never a guess)."""
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    return _MIME_SUFFIX.get(mime, "")


def ingest_payload(
    record: SourceRecord, *, tenant_id: str, source_id: int, object_key: str,
    filename: str, source: dict[str, Any],
) -> dict[str, Any]:
    """The payload for the EXISTING ``kb_ingest_document`` activity.

    Only keys that activity reads — the sync's own bookkeeping (run id, content
    hash) stays on this side of the boundary and is written to ``kb_sync_state`` /
    ``kb_document.sync_run_id`` at commit time.

    Applicability + audience come from the source's ``defaults`` (ADR-0055 §3.1:
    deterministic per source, never guessed from the content). Dates are ISO
    strings because Temporal JSON-serialises the workflow argument and the activity
    re-parses them (``kb_ingest._as_date``).
    """
    defaults = dict((source.get("config") or {}).get("defaults") or {})
    audience = list(defaults.get("audience") or [{"kind": "all"}])
    return {
        "tenant_id": tenant_id,
        "object_key": object_key,
        "filename": filename,
        "title": (record.title or "").strip() or filename,
        "collection_name": (defaults.get("collection_name")
                            or source.get("collection_name") or "policy"),
        "doc_code": record.doc_code or None,
        "content_type": record.content_type or None,
        "mime_type": record.content_type or None,
        "effective_from": record.effective_from or None,
        "effective_to": record.effective_to or None,
        "audience": audience,
        "scope_ids": [int(s) for s in defaults.get("scope_ids") or []],
        "owner_contact": defaults.get("owner_contact") or None,
        "supersedes_id": None,
        # The pair that makes a re-ingest SUPERSEDE instead of duplicate
        # (``doc_ingest.supersede_previous``).
        "source_id": int(source_id),
        "external_id": record.external_id,
        "source_uri": record.download_url or f"kb-source://{source_id}/{record.external_id}",
    }


def stage_object_key(tenant_id: str, filename: str) -> tuple[str, str]:
    """``(object_key, uid)`` under ``kb/<tenant>/<uid>/`` — the same tenant-scoped
    layout the upload route uses (TD-0198), so one validator guards both doors."""
    from .object_keys import kb_object_key

    uid = uuid.uuid4().hex[:16]
    return kb_object_key(tenant_id, uid, filename), uid


def detect_vanished(
    listed: set[str], live: list[str], *, full_listing: bool, truncated: bool,
) -> list[str]:
    """External ids that disappeared from the source, or ``[]`` when unknowable.

    Only a FULL, UNTRUNCATED listing can prove absence. On an incremental listing
    (``updated_since`` / cursor) a record is absent simply because it did not
    change, and on a truncated listing the tail was never seen — treating either as
    "deleted at source" would archive a live corpus. Fail-safe by construction:
    when in doubt, archive nothing.
    """
    if not full_listing or truncated:
        return []
    return sorted(set(live) - listed)


async def stage_record(
    conn: Any, connector: Any, record: SourceRecord, state: dict[str, Any] | None, *,
    tenant_id: str, source_id: int, source: dict[str, Any], upload: Any,
) -> dict[str, Any] | None:
    """Download + hash + upload one record; ``None`` when the bytes are unchanged.

    Raises :class:`ConnectorError` on a fetch failure (the caller records it in the
    report and continues with the next record — one broken document must not abort
    the whole sync).
    """
    data = await connector.fetch(record)
    if not data:
        raise ConnectorError(
            f"Nguồn trả nội dung rỗng cho bản ghi {record.external_id!r}.",
            reason="payload")
    digest = content_hash(data)
    if state and state.get("content_hash") == digest and state.get("document_id") \
            and not state.get("deleted_at"):
        # Bytes identical to what we already ingested ⇒ nothing to do. Refresh the
        # change signal so the CHEAP check can short-circuit the next run.
        from . import source_store

        source_store.upsert_state(
            conn, tenant_id, source_id, record.external_id,
            external_version=record.external_version,
            external_updated_at=record.updated_at, content_hash=digest,
            external_title=record.title, last_error=None)
        return None
    filename = staged_filename(record)
    object_key, _uid = stage_object_key(tenant_id, filename)
    await upload(object_key, data)
    # ``object_key`` is NOT repeated at this level: it already lives inside
    # ``payload`` (which the ingest activity reads), and two homes for the same
    # value is how a boundary drifts.
    return {
        "external_id": record.external_id,
        "content_hash": digest,
        "payload": ingest_payload(
            record, tenant_id=tenant_id, source_id=source_id, object_key=object_key,
            filename=filename, source=source),
        "record": record_to_wire(record),
    }


def archive_record(conn: Any, tenant_id: str, source_id: int, external_id: str,
                   state: dict[str, Any] | None, *, title: str = "") -> bool:
    """Archive the document behind a deleted/vanished record + tombstone its state.

    Returns True when a live document was actually archived, so a second run over
    the same deletion reports ``0`` changes (idempotent). Caller commits.
    """
    from . import source_store

    document_id = (state or {}).get("document_id")
    archived = bool(document_id) and source_store.archive_document(
        conn, tenant_id, int(document_id))
    source_store.upsert_state(
        conn, tenant_id, source_id, external_id, external_title=title,
        deleted=True, last_error=None)
    return archived


__all__ = [
    "INLINE_SUFFIX", "MAX_LISTED_RECORDS", "MAX_STAGED_PER_RUN", "OUTCOMES",
    "SyncReport", "archive_record", "classify", "content_hash", "detect_vanished",
    "ingest_payload", "record_to_wire", "stage_object_key", "stage_record",
    "staged_filename", "suffix_from_mime",
]
