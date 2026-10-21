"""Pure input validators for structured KB document ingest.

Split out of :mod:`services.runtime.knowledge.doc_ingest` so each file stays
inside its code-health size budget (rules §6.2). These are the two boundary
validators the ingest writers run before touching the database — no DB, no I/O,
fail-closed. Re-exported from ``doc_ingest`` so every caller/test keeps importing
``doc_ingest.normalize_audience`` / ``doc_ingest.normalize_scope_ids`` /
``doc_ingest.AUDIENCE_KINDS`` unchanged.
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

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


__all__ = ["AUDIENCE_KINDS", "normalize_audience", "normalize_scope_ids"]
