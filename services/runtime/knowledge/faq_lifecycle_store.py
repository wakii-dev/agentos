"""Writes of the ``kb_faq`` lifecycle columns (spec kb-doc-faq-lifecycle D-6, D-12, D-14).

``faq_store.update_faq`` keeps its own column allowlist for the content columns; the
columns migration ``kb_doc_faq_lifecycle`` added (provenance, cancel / removal
attributes, first decision, grounding-gate override, row version) are written HERE,
so the two allowlists cannot drift into one another and ``faq_store`` stays inside
its size budget.

Two doors:

* :func:`set_lifecycle_fields` — plain patch of the lifecycle columns (unknown names
  raise, like ``update_faq``).
* :func:`bump_row_version` — the optimistic-concurrency check of BR-19 / D-12: the
  row moves only when the caller still holds the version it read; otherwise
  :class:`StaleVersion` carries who changed it last, for the 409 the API returns.
"""
from __future__ import annotations

import json
from typing import Any

#: The lifecycle columns of ``kb_faq`` this module may write (migration
#: ``kb_doc_faq_lifecycle``; see its stage-1 handoff for types and CHECKs).
LIFECYCLE_COLUMNS = frozenset({
    "origin_kind", "ai_model_version", "prompt_version", "source_kind", "display_seq",
    "first_decided_at", "first_decision",
    "cancel_by_level", "cancel_stage", "cancel_reason_code", "cancel_note",
    "cancel_revision", "cancel_edited_before",
    "removal_code", "removal_note", "gate_override",
})


class StaleVersion(Exception):
    """The row changed since the caller read it (BR-19). ``edited_by`` / ``updated_at``
    name the last writer so the UI can say "Đã được [người] xử lý lúc [thời điểm]"."""

    def __init__(self, *, faq_id: int, expected: int, current: int | None,
                 edited_by: str | None, updated_at: Any) -> None:
        super().__init__(f"kb_faq {faq_id}: row_version {expected} is stale (now {current})")
        self.faq_id = faq_id
        self.expected = expected
        self.current = current
        self.edited_by = edited_by
        self.updated_at = updated_at


def set_lifecycle_fields(conn: Any, tenant_id: str, faq_id: int, **fields: Any) -> bool:
    """Patch lifecycle columns of one FAQ; returns whether the row exists. Caller commits."""
    unknown = set(fields) - LIFECYCLE_COLUMNS
    if unknown:
        raise ValueError(f"set_lifecycle_fields: cột không hợp lệ {sorted(unknown)}")
    if not fields:
        return True
    sets: list[str] = ["updated_at = NOW()"]
    params: dict[str, Any] = {"faq": int(faq_id), "tenant": tenant_id}
    for key, value in fields.items():
        if key == "gate_override" and value is not None:
            params[key] = json.dumps(value, ensure_ascii=False, default=str)
            sets.append(f"{key} = %({key})s::jsonb")
        else:
            params[key] = value
            sets.append(f"{key} = %({key})s")
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE kb_faq SET {', '.join(sets)} "
            "WHERE id = %(faq)s AND tenant_id = %(tenant)s RETURNING id", params)
        return cur.fetchone() is not None


def bump_row_version(conn: Any, tenant_id: str, faq_id: int, *, expected: int) -> int:
    """Advance ``row_version`` iff it still equals ``expected``; returns the new value.

    Call it FIRST inside the transaction of a write (approve, edit, cancel, remove…):
    the row lock it takes serialises concurrent writers, and a stale caller is refused
    before anything else changes.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_faq SET row_version = row_version + 1 "
            "WHERE id = %s AND tenant_id = %s AND row_version = %s RETURNING row_version",
            (int(faq_id), tenant_id, int(expected)))
        row = cur.fetchone()
        if row is not None:
            return int(row["row_version"] if isinstance(row, dict) else row[0])
        cur.execute(
            "SELECT row_version, edited_by, updated_at FROM kb_faq "
            "WHERE id = %s AND tenant_id = %s", (int(faq_id), tenant_id))
        now = cur.fetchone()
    if now is None:
        raise LookupError(f"kb_faq {faq_id} not found")
    get = (lambda k, i: now[k]) if isinstance(now, dict) else (lambda k, i: now[i])
    raise StaleVersion(faq_id=int(faq_id), expected=int(expected),
                       current=get("row_version", 0), edited_by=get("edited_by", 1),
                       updated_at=get("updated_at", 2))


def allocate_display_seq(conn: Any, tenant_id: str, *, document_id: int) -> int:
    """Next FAQ number of one document (R-21: ``VB-…-Fnnn``), never reused after a
    cancel, removal or clear — the counter only moves forward (``kb_display_seq``)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_display_seq (tenant_id, scope, scope_key, last_value) "
            "VALUES (%s, 'faq', %s, 1) ON CONFLICT (tenant_id, scope, scope_key) DO UPDATE "
            "SET last_value = kb_display_seq.last_value + 1, updated_at = NOW() "
            "RETURNING last_value", (tenant_id, str(int(document_id))))
        row = cur.fetchone()
    return int(row["last_value"] if isinstance(row, dict) else row[0])
