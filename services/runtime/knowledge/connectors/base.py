"""Adapter contract every KB source connector implements (spec T-16, ADR-0055 §1).

Two methods, nothing else:

* ``list_changes(since)`` → an iterable of :class:`SourceRecord` — the records the
  source says changed since the watermark. May page internally; the caller only
  sees records.
* ``fetch(record)`` → the document BYTES for one record (inline content encoded, or
  the ``download_url`` downloaded).

Why a contract at all when the plan is "config, not code": a system that does not
speak REST/JSON (SOAP, a file export, a DB view) still has to be ingestible, and
ADR-0055 §1 fixes this ONE interface for both the declarative REST adapter
(:mod:`.rest`) and any future hand-written adapter. The sync runner
(:mod:`services.runtime.knowledge.sync_runner`) is written against this protocol
only, so adding an adapter never touches the sync/ingest path.

Deliberately NOT in this contract:

* **parsing** — bytes go through document-ingestion Part A
  (``knowledge.source_parse.to_markdown``) exactly like an upload. A connector that
  returned Markdown would be a second parse path (ADR-0055 A1, rejected).
* **credentials** — a connector receives a ``credential_ref`` (a vault key) and
  loads the secret itself through the shared ``SessionVault``; the raw secret is
  never part of the config nor of any record.
* **persistence** — connectors are stateless. The resume watermark lives in
  ``kb_source.sync_cursor`` and the per-record state in ``kb_sync_state``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Protocol, runtime_checkable


class ConnectorError(Exception):
    """A connector could not talk to its source, or the source answered nonsense.

    Carries a bounded ``reason`` category set at the raise site (``config`` /
    ``auth`` / ``http`` / ``payload`` / ``ssrf`` / ``oversize`` / ``transient``) so
    the sync report and the metric label classify a failure WITHOUT substring-
    matching the message. ``transient`` is the ONLY retryable category (429/5xx and
    transport faults); everything else is a property of the request, not of the
    moment, and the sync activity must not retry it.
    """

    def __init__(self, message: str, *, reason: str = "http") -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class SourceRecord:
    """One external record as the source described it — BEFORE any fetch.

    ``external_id`` is the source's own stable identity and is the half of
    ``(source_id, external_id)`` that makes a re-ingest SUPERSEDE the previous
    version instead of creating a duplicate (``doc_ingest.supersede_previous``).

    ``external_version`` / ``updated_at`` are the CHEAP change signals: they decide
    whether the bytes are worth downloading at all. They are advisory — the
    authoritative "did this change?" is the content hash computed after the fetch,
    because a source that does not maintain a version field would otherwise make
    every sync re-embed everything.

    Exactly one content route must be present: ``content`` (the body was already in
    the listing) or ``download_url``. ``deleted`` records need neither — they are
    archived, never fetched.
    """

    external_id: str
    title: str = ""
    external_version: str | None = None
    updated_at: datetime | None = None
    deleted: bool = False
    content: str | None = None
    download_url: str | None = None
    content_type: str | None = None
    filename: str | None = None
    doc_code: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    #: Raw mapped values kept for the sync report / debugging. NEVER used for
    #: control flow — a connector must not smuggle behaviour through it.
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not (self.external_id or "").strip():
            raise ConnectorError(
                "Bản ghi từ nguồn thiếu external_id — không thể đối chiếu phiên bản.",
                reason="payload",
            )
        if not self.deleted and not (self.content or self.download_url):
            raise ConnectorError(
                f"Bản ghi {self.external_id!r} không có nội dung: cần 'content' hoặc "
                "'download_url' trong ánh xạ trường.",
                reason="payload",
            )

    @property
    def change_key(self) -> str:
        """The cheap change signal, as one comparable string (``''`` when the source
        reports neither a version nor a timestamp ⇒ always re-fetch and let the
        content hash decide)."""
        if self.external_version:
            return str(self.external_version)
        return self.updated_at.isoformat() if self.updated_at else ""


@runtime_checkable
class Connector(Protocol):
    """What the sync runner needs from any source adapter.

    ``list_changes`` / ``fetch`` are **async**: the shared SSRF-pinned HTTP gateway
    (``tools.http_gateway.fetch``) is async, and the sync runner already lives
    inside an async Temporal activity. An adapter whose transport is blocking
    (a DB view, a file export) wraps it in ``asyncio.to_thread`` itself.
    """

    #: Bounded label for metrics / the sync report (``rest`` for the declarative one).
    kind: str

    async def list_changes(self, since: str | None) -> Iterable[SourceRecord]:
        """Records changed since ``since`` (an opaque watermark this connector
        itself produced, or ``None`` for a full first pass)."""
        ...

    def next_cursor(self) -> str | None:
        """The watermark to persist after a SUCCESSFUL pass over
        :meth:`list_changes` — stored in ``kb_source.sync_cursor``.

        Read AFTER ``list_changes`` returned: for a cursor-paginated source it is
        the last ``next`` token, for an ``updated_since`` source the newest record
        timestamp seen. Returning ``None`` keeps the previous watermark, which makes
        the next run re-list the same window (safe: the content hash then reports
        everything as ``unchanged``).
        """
        ...

    async def fetch(self, record: SourceRecord) -> bytes:
        """The document bytes for ``record`` (raises :class:`ConnectorError`)."""
        ...


__all__ = ["Connector", "ConnectorError", "SourceRecord"]
