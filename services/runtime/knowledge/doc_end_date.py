"""Ngày hết hiệu lực của văn bản BỊ THAY THẾ (#2778, góp ý HR 3.3).

HR: "chưa cho cập nhật ngày kết thúc hiệu lực của văn bản cũ khi có văn bản mới thay
thế, kể cả ngày trong quá khứ". Two gaps, both here:

* **Cutover never wrote it.** The old document became "Bị thay thế" with its end date
  still empty (or a date AFTER its successor started), so the record said it was still in
  force. :func:`end_at_cutover` closes it at the successor's effective date — the day the
  successor takes over (``effective_to`` is the FIRST day not in force, BR-07).
* **Nobody could correct it.** A terminal document refuses every action
  (``DOCUMENT_TERMINAL``). :func:`edit_end_date` is the ONE edit a "Bị thay thế" document
  accepts: its end date only, by Cấp 2 of its department, a past date allowed, after its
  own effective date and not after its successor's (no overlap). Nothing else moves: the
  state stays terminal (R-1 "no way out" holds), it serves nothing, its FAQ were already
  removed with ``CASCADE_THAY_THE`` — so a past date cannot cascade or expire anything.
* **The successor's date moved alone.** :func:`follow_successor` keeps the replaced
  document's end date on its successor's effective date when Cấp 2 edits the latter.

The end date may EQUAL the successor's effective date (B 2026-12-08): ``effective_to`` is
the first day no longer in force (BR-07), so the two never overlap.

An OPEN document keeps BR-07 (``validate_dates``: end date after today): a past end date
there would be expired by the 00:05 job with ``CASCADE_HET_HL`` instead of being replaced.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Sequence

from services.runtime.migrations import _kb_vocab as V

from .doc_lifecycle_rules import validate_dates


def is_superseded(doc: dict[str, Any]) -> bool:
    return str(doc.get("lifecycle_status") or "") == V.LIFECYCLE_SUPERSEDED


def successor_from(conn: Any, tenant_id: str, document_id: int) -> date | None:
    """Effective date of the confirmed document that replaced ``document_id``."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.effective_from FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE c.tenant_id = %s AND d.supersedes_id = %s AND d.replace_confirmed IS TRUE "
            "ORDER BY d.id DESC LIMIT 1",
            (tenant_id, int(document_id)),
        )
        row = cur.fetchone()
    return row["effective_from"] if row else None


def validate_end_date(
    effective_from: date | None, effective_to: date | None, successor: date | None
) -> None:
    """A superseded document's end date: present, after its own effective date (BR-07,
    :func:`validate_dates` without the after-today rule), not after its successor's
    (``ValueError`` ⇒ 422). Past dates are the point (backdate)."""
    if effective_to is None:
        raise ValueError("Văn bản bị thay thế phải có ngày hết hiệu lực — không bỏ trống.")
    validate_dates(effective_from, effective_to, today=date.min, check_expiry=False)
    if successor is not None and effective_to > successor:
        raise ValueError(
            f"Ngày hết hiệu lực không được sau ngày hiệu lực của văn bản thay thế "
            f"({successor:%d/%m/%Y}) — hai văn bản không được cùng hiệu lực."
        )


def end_at_cutover(
    conn: Any, tenant_id: str, old: dict[str, Any], new_id: int, *, actor: str
) -> date | None:
    """At cutover: end the old document the day its successor starts, unless it already
    ends earlier. Returns the date written, ``None`` when nothing changed."""
    from .doc_lifecycle_journal import journal_event

    successor = _from_of(conn, new_id)
    current = old.get("effective_to")
    start = old.get("effective_from")
    if (
        successor is None
        or (current is not None and current <= successor)
        or (start is not None and successor <= start)
    ):
        return None
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET effective_to = %s, updated_at = NOW() WHERE id = %s",
            (successor, int(old["id"])),
        )
    journal_event(
        conn,
        tenant_id,
        verb="dates_edited",
        document_id=int(old["id"]),
        actor=actor,
        facts={
            "effective_to": [current, successor],
            "reason": f"thay thế bởi văn bản #{int(new_id)}",
        },
    )
    return successor


def _from_of(conn: Any, document_id: int) -> date | None:
    with conn.cursor() as cur:
        cur.execute("SELECT effective_from FROM kb_document WHERE id = %s", (int(document_id),))
        row = cur.fetchone()
    return row["effective_from"] if row else None


def edit_end_date(
    conn: Any,
    tenant_id: str,
    doc: dict[str, Any],
    *,
    actor: str,
    effective_from: date | None,
    effective_to: date | None,
    clear_effective_to: bool,
) -> dict[str, Any]:
    """The UC11 door for a "Bị thay thế" document (``doc`` already claimed + Cấp 2 checked
    by ``doc_lifecycle_actions.edit_dates``). Only the end date moves; no transition."""
    from .doc_lifecycle_journal import journal_event

    if effective_from is not None and effective_from != doc["effective_from"]:
        raise ValueError("Văn bản bị thay thế chỉ sửa được ngày hết hiệu lực.")
    new_to = (
        None
        if clear_effective_to
        else (effective_to if effective_to is not None else doc["effective_to"])
    )
    if new_to == doc["effective_to"]:
        raise ValueError("Ngày hết hiệu lực không đổi.")
    validate_end_date(
        doc["effective_from"], new_to, successor_from(conn, tenant_id, int(doc["id"]))
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET effective_to = %s, row_version = row_version + 1, "
            "updated_at = NOW() WHERE id = %s",
            (new_to, int(doc["id"])),
        )
    journal_event(
        conn,
        tenant_id,
        verb="dates_edited",
        document_id=int(doc["id"]),
        actor=actor,
        facts={
            "row_version": int(doc["row_version"]) + 1,
            "effective_to": [doc["effective_to"], new_to],
        },
    )
    return {"document_id": int(doc["id"]), "transition": None}


def follow_successor(
    conn: Any,
    tenant_id: str,
    successor: dict[str, Any],
    new_from: date,
    *,
    actor: str,
    level: int,
) -> date | None:
    """``successor``'s effective date moves to ``new_from``: the "Bị thay thế" document it
    replaced must not silently keep the old cut-over day. Its end date follows when it was
    tied to that day (or would now overlap the successor); an end date set EARLIER on
    purpose stays — it already never overlaps. Moving it is the end-date edit, so the same
    rule applies (Cấp 2, after the old document's own start ⇒ ``DocumentForbidden`` /
    ``ValueError``; the caller's transaction rolls back). Returns the date written."""
    from . import doc_lifecycle as lc
    from .doc_lifecycle_actions import require_lead
    from .doc_lifecycle_journal import journal_event

    old_id = successor.get("supersedes_id")
    if old_id is None or successor.get("replace_confirmed") is not True:
        return None
    old = lc.load(conn, tenant_id, int(old_id), lock=True)
    if old is None or not is_superseded(old):
        return None
    current = old["effective_to"]
    tied = current is None or current == successor["effective_from"] or current > new_from
    if not tied or current == new_from:
        return None
    rule_end_date(old, level, require_lead)
    validate_end_date(old["effective_from"], new_from, None)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET effective_to = %s, row_version = row_version + 1, "
            "updated_at = NOW() WHERE id = %s",
            (new_from, int(old_id)),
        )
    journal_event(
        conn,
        tenant_id,
        verb="dates_edited",
        document_id=int(old_id),
        actor=actor,
        facts={
            "row_version": int(old["row_version"]) + 1,
            "effective_to": [current, new_from],
            "reason": f"ngày hiệu lực của văn bản thay thế #{int(successor['id'])} đổi",
        },
    )
    return new_from


def rule_end_date(doc: dict[str, Any], level: int, require_lead: Any) -> None:
    """Who may edit a superseded document's end date: Cấp 2 of its department."""
    require_lead(level, "sửa ngày hết hiệu lực của văn bản đã bị thay thế")


__all__: Sequence[str] = (
    "edit_end_date",
    "end_at_cutover",
    "follow_successor",
    "is_superseded",
    "rule_end_date",
    "successor_from",
    "validate_end_date",
)
