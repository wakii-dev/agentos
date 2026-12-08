"""The people's doors onto the document lifecycle (spec kb-doc-faq-lifecycle R-1, R-4,
R-12, R-13, R-17; business doc UC3–UC6, UC11, UC12, BR-07, BR-13, BR-19).

Governance component. Each action runs the same three checks before it touches the row,
in this order, then hands the state change to :func:`doc_lifecycle.transition`:

1. **Who** — :func:`acting_level`: the level the TOKEN gives in the category's
   department (``department_access.scope_roles``, D-5). Cấp 1 = ``kb.author``,
   Cấp 2 = ``kb.lead`` (legacy ``hr.operator`` / ``hr.lead`` count, D-3). A platform
   admin without a level there reads and configures only (D-15 ``ADMIN_READ_ONLY``).
2. **Which version** — :func:`claim`: the ``row_version`` the client saw, under the row
   lock; stale ⇒ :class:`DocumentStaleVersion` naming who acted last (BR-19, D-12).
3. **Which state** — the action's own precondition (serving, lifecycle, dates).

Every function is pure DB inside the caller's transaction; the caller commits.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any, Sequence

from services.runtime.migrations import _kb_vocab as V

from . import doc_end_date, doc_lifecycle as lc
from .doc_lifecycle_rules import (  # noqa: F401 — re-exported (upload doors import here)
    MissingRequired,
    require_doc_code,
    require_effective_from,
    validate_dates,
)
from .faq_lifecycle_store import StaleVersion

logger = logging.getLogger(__name__)

CODE_FORBIDDEN_LEVEL = "FORBIDDEN_LEVEL"
CODE_LEAD_ONLY = "LEAD_ONLY"
#: 422 — an OCR text edit still carries the redactor's «TYPE_N» placeholders: saving it
#: would overwrite the original text with masked tokens (data loss, R-12 UC3).
CODE_OCR_TEXT_REDACTED = "OCR_TEXT_REDACTED"
REUPLOAD_STATES = (V.LIFECYCLE_OCR_REVIEW, V.LIFECYCLE_PENDING_EFFECTIVE,
                   V.LIFECYCLE_EFFECTIVE)
REASON_MAX = 500


class DocumentForbidden(PermissionError):
    """403 — not Cấp 1 / Cấp 2 of this document's department, or Cấp 2 required."""

    def __init__(self, message: str, *, code: str, department: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.department = department
        self.stage = None


class RedactedText(ValueError):
    """422 ``OCR_TEXT_REDACTED`` — never carries the text itself."""

    code = CODE_OCR_TEXT_REDACTED


def redaction_placeholders(text: str) -> int:
    """How many redactor placeholders (``«TYPE_N»``, ``ai.redactor``'s ONE token format)
    the text holds — the redactor's own leftover check, not a second pattern."""
    from services.runtime.ai.redactor import Redactor

    return len(Redactor().validate_no_leftover_tokens(str(text or "")))


class DocumentStaleVersion(StaleVersion):
    """409 STALE_VERSION for a document (same attributes as the FAQ one)."""

    def __init__(self, *, document_id: int, expected: int, current: int | None,
                 edited_by: str | None, updated_at: Any) -> None:
        Exception.__init__(self, f"kb_document {document_id}: row_version {expected} "
                                 f"is stale (now {current})")
        self.faq_id = None
        self.document_id = document_id
        self.expected, self.current = expected, current
        self.edited_by, self.updated_at = edited_by, updated_at


# ── who · which version ──────────────────────────────────────────────────────


def acting_level(conn: Any, tenant_id: str, doc: dict[str, Any], *, actor: str,
                 roles: Sequence[str]) -> int:
    """1 (Cấp 1), 2 (Cấp 2) — or a 403 (department / admin read-only / no level)."""
    from . import department_access as access
    from .approval_chain import ADMIN_ROLE, CODE_ADMIN_READ_ONLY, held_roles

    department = access.owner_department(conn, tenant_id, doc.get("category_id"))
    scoped = access.scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                department=department)
    level = max((access.LEVEL_RANK[r] for r in scoped if r in access.LEVEL_RANK), default=0)
    if level:
        return level
    if ADMIN_ROLE in held_roles(roles):
        raise DocumentForbidden(
            "Quản trị nền tảng chỉ xem và cấu hình — không thao tác văn bản thay phòng ban.",
            code=CODE_ADMIN_READ_ONLY, department=department or "")
    raise DocumentForbidden(
        "Chỉ Nhân viên soạn hoặc Trưởng bộ phận của phòng ban sở hữu văn bản mới thao tác "
        "được.", code=CODE_FORBIDDEN_LEVEL, department=department or "")


def require_lead(level: int, what: str) -> None:
    if level < 2:
        raise DocumentForbidden(f"Chỉ Trưởng bộ phận được {what}.", code=CODE_LEAD_ONLY)


def _last_actor(conn: Any, tenant_id: str, document_id: int) -> tuple[str | None, Any]:
    with conn.cursor() as cur:
        cur.execute("SELECT actor, created_at FROM kb_gate_log WHERE tenant_id = %s "
                    "AND document_id = %s AND actor <> '' ORDER BY id DESC LIMIT 1",
                    (tenant_id, int(document_id)))
        row = cur.fetchone()
    return (None, None) if row is None else (str(row["actor"]), row["created_at"])


def claim(conn: Any, tenant_id: str, document_id: int, row_version: int) -> dict[str, Any]:
    """Lock the row and check the client's version (D-12). Returns the locked row;
    ``LookupError`` when it is not in the tenant. The write that follows bumps it."""
    doc = lc.load(conn, tenant_id, document_id, lock=True)
    if doc is None:
        raise LookupError(f"kb_document {document_id} not found")
    if int(doc["row_version"]) != int(row_version):
        actor, when = _last_actor(conn, tenant_id, document_id)
        raise DocumentStaleVersion(document_id=int(document_id), expected=int(row_version),
                                   current=int(doc["row_version"]), edited_by=actor,
                                   updated_at=when)
    return doc


def prepare(conn: Any, tenant_id: str, document_id: int, *, actor: str,
            roles: Sequence[str], row_version: int) -> tuple[dict[str, Any], int]:
    """Version first (BR-19), then who. Returns ``(locked row, level)``."""
    doc = claim(conn, tenant_id, document_id, row_version)
    return doc, acting_level(conn, tenant_id, doc, actor=actor, roles=roles)


def guard_metadata_patch(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                         roles: Sequence[str], category_id: int | None = None,
                         clear_category: bool = False) -> None:
    """``PATCH /kb/documents/{id}`` on a lifecycle-managed document (R-4, D-12): a level in
    the document's department, and in the TARGET category's department when the category
    moves (admin without a level ⇒ ``ADMIN_READ_ONLY``); bumps ``row_version`` so a screen
    holding the previous version gets 409. Legacy (non-managed) rows: unchanged."""
    doc = lc.load(conn, tenant_id, document_id, lock=True)
    if doc is None or doc.get("lifecycle_status") is None:
        return
    acting_level(conn, tenant_id, doc, actor=actor, roles=roles)
    target = None if clear_category else category_id
    if (clear_category or category_id is not None) and target != doc.get("category_id"):
        acting_level(conn, tenant_id, {**doc, "category_id": target}, actor=actor, roles=roles)
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET row_version = row_version + 1 WHERE id = %s",
                    (int(document_id),))


def _reason(text: str | None, *, what: str) -> str:
    value = " ".join(str(text or "").split())
    if not value:
        raise ValueError(f"{what} bắt buộc nhập lý do.")
    if len(value) > REASON_MAX:
        raise ValueError(f"Lý do tối đa {REASON_MAX} ký tự.")
    return value


# ── the state + level rules (shared by the doors and ``doc_actions``) ─────────
# Each rule raises exactly what its door answers (403 / 409); ``doc_actions`` asks
# the SAME rule to decide which buttons a row offers, so a button can never be shown
# for a write the endpoint refuses (R-12 / R-25, test_kb_doc_actions_matrix).


def rule_dates(doc: dict[str, Any], level: int) -> None:
    """UC11 / BR-13: open document; serving ⇒ Cấp 2. A "Bị thay thế" document takes its
    end date only, from Cấp 2 (:mod:`doc_end_date`, #2778)."""
    if doc_end_date.is_superseded(doc):
        return doc_end_date.rule_end_date(doc, level, require_lead)
    lc.check_open(doc)
    if doc["serving"]:
        require_lead(level, "sửa ngày của văn bản đang tra cứu")


def rule_remove(doc: dict[str, Any], level: int, actor: str) -> None:
    """UC5 Cấp 2 / UC12 the current uploader of a document whose processing failed."""
    lc.check_open(doc)
    if doc["status"] == "processing":   # the ingest would land on a terminal row (D-1)
        raise lc.InvalidTransition("DOCUMENT_PROCESSING", "Văn bản đang xử lý — đợi xử lý "
                                   "xong rồi mới gỡ.")
    own_failed = (doc["status"] == "failed"
                  and str(doc.get("uploader_username") or "").lower() == actor.lower())
    if not own_failed:
        require_lead(level, "gỡ văn bản (người tải lên chỉ tự gỡ khi văn bản lỗi xử lý)")


def rule_reupload(doc: dict[str, Any], level: int) -> None:
    """UC6: Cấp 2; Chờ duyệt OCR / Chờ hiệu lực / Hiệu lực; not serving."""
    lc.check_managed(doc)
    require_lead(level, "tải lại file văn bản")
    if doc["lifecycle_status"] not in REUPLOAD_STATES:
        raise lc.InvalidTransition(
            "INVALID_TRANSITION", "Chỉ tải lại file được khi văn bản ở Chờ duyệt OCR, Chờ "
            "hiệu lực hoặc Hiệu lực.")
    if doc["serving"]:
        raise lc.InvalidTransition(
            "DOCUMENT_SERVING", "Văn bản đang tra cứu — không tải lại file được; hãy dùng "
            "văn bản thay thế (UC8).")


def rule_ocr(doc: dict[str, Any]) -> None:
    """UC3 / UC4 (approve · reject · edit text · read the original text): the document
    waits at Chờ duyệt OCR. Who (Cấp 1 or 2) is :func:`acting_level`."""
    lc.check_managed(doc)
    if doc["lifecycle_status"] != V.LIFECYCLE_OCR_REVIEW:
        raise lc.InvalidTransition("DOCUMENT_NOT_IN_OCR_REVIEW",
                                   "Văn bản không ở Chờ duyệt OCR.")


def rule_ocr_approve(doc: dict[str, Any], today: date) -> None:
    """UC3 + BR-07: blocked once the expiry date has passed (fix the date first)."""
    rule_ocr(doc)
    if doc["effective_to"] is not None and doc["effective_to"] <= today:
        raise lc.InvalidTransition(
            "EXPIRY_PASSED", "Ngày hết hiệu lực đã qua — hãy sửa ngày trước khi duyệt OCR.")


# ── BR-07 · UC11 dates ───────────────────────────────────────────────────────


def edit_dates(conn: Any, tenant_id: str, document_id: int, *, actor: str,
               roles: Sequence[str], row_version: int, effective_from: date | None = None,
               effective_to: date | None = None, clear_effective_to: bool = False,
               ) -> dict[str, Any]:
    """UC11 / BR-13. Not serving: Cấp 1 or 2; serving: Cấp 2. Only a changed date is
    validated (BR-07). Moving the effective date re-derives Chờ hiệu lực ↔ Hiệu lực —
    to the future while serving ⇒ the document leaves serving (§3.2)."""
    from . import kb_events
    from .doc_lifecycle_journal import journal_event

    doc, level = prepare(conn, tenant_id, document_id, actor=actor, roles=roles,
                         row_version=row_version)
    rule_dates(doc, level)
    if doc_end_date.is_superseded(doc):   # #2778: end date only, past allowed
        return doc_end_date.edit_end_date(conn, tenant_id, doc, actor=actor,
                                          effective_from=effective_from,
                                          effective_to=effective_to,
                                          clear_effective_to=clear_effective_to)
    new_from = effective_from if effective_from is not None else doc["effective_from"]
    new_to = None if clear_effective_to else (
        effective_to if effective_to is not None else doc["effective_to"])
    require_effective_from(new_from)   # past dates allowed, never cleared (R-28)
    if (new_from, new_to) == (doc["effective_from"], doc["effective_to"]):
        raise ValueError("Ngày hiệu lực và ngày hết hiệu lực không đổi.")
    today = lc.db_today(conn)
    validate_dates(new_from, new_to, today=today,
                   check_expiry=new_to != doc["effective_to"])
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET effective_from = %s, effective_to = %s, "
                    "row_version = row_version + 1, updated_at = NOW() WHERE id = %s",
                    (new_from, new_to, int(document_id)))
    journal_event(conn, tenant_id, verb="dates_edited", document_id=int(document_id),
                  actor=actor, facts={
                      "row_version": int(doc["row_version"]) + 1,
                      "effective_from": [doc["effective_from"], new_from],
                      "effective_to": [doc["effective_to"], new_to]})
    if new_from != doc["effective_from"]:   # #2778: the replaced document follows
        doc_end_date.follow_successor(conn, tenant_id, doc, new_from, actor=actor,
                                      level=level)
    moved = None
    if doc["lifecycle_status"] in lc.ACTIVE_STATES:
        target = lc.state_by_date(new_from, today)
        if target != doc["lifecycle_status"]:
            moved = lc.transition(conn, tenant_id, document_id, target, actor=actor,
                                  reason="sửa ngày hiệu lực")
    if moved is None:
        kb_events.after_serving_change(conn, tenant_id, int(document_id), actor=actor)
    return {"document_id": int(document_id), "transition": moved}


# ── UC5 / UC12 remove ────────────────────────────────────────────────────────


def remove(conn: Any, tenant_id: str, document_id: int, *, actor: str,
           roles: Sequence[str], row_version: int, reason: str) -> dict[str, Any]:
    """UC5: Cấp 2 removes a non-terminal document (reason required) → Đã gỡ, every active
    FAQ CASCADE_VB_GO. UC12: the CURRENT uploader may remove their own document whose
    processing failed."""
    text = _reason(reason, what="Gỡ văn bản")
    doc, level = prepare(conn, tenant_id, document_id, actor=actor, roles=roles,
                         row_version=row_version)
    rule_remove(doc, level, actor)
    return lc.transition(conn, tenant_id, document_id, V.LIFECYCLE_REMOVED, actor=actor,
                         reason=text)


# ── UC6 re-upload ────────────────────────────────────────────────────────────


def reupload_counts(conn: Any, tenant_id: str, document_id: int) -> dict[str, int]:
    """"Sẽ gỡ N FAQ, trong đó M FAQ thêm thủ công" (R-13)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n, count(*) FILTER (WHERE origin_kind = ANY(%s::text[])) "
            "AS m FROM kb_faq WHERE tenant_id = %s AND source_document_id = %s "
            "AND status = ANY(%s::text[])",
            ([V.ORIGIN_MANUAL_AUTHOR, V.ORIGIN_MANUAL_LEAD], tenant_id, int(document_id),
             list(lc.ACTIVE_FAQ)))
        row = cur.fetchone()
    return {"active_faq": int(row["n"]), "manual_faq": int(row["m"])}


def reupload_check(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                   roles: Sequence[str], row_version: int) -> dict[str, Any]:
    """UC6 preconditions (Cấp 2; Chờ duyệt OCR / Chờ hiệu lực / Hiệu lực; not serving)
    + the warning counts. Returns the locked row under ``document``."""
    doc, level = prepare(conn, tenant_id, document_id, actor=actor, roles=roles,
                         row_version=row_version)
    rule_reupload(doc, level)
    require_effective_from(doc.get("effective_from"))   # R-28: set it via UC11 first
    counts = reupload_counts(conn, tenant_id, document_id)
    n, m = counts["active_faq"], counts["manual_faq"]
    return {"document": doc, **counts,
            "message_vi": f"Sẽ gỡ {n} FAQ, trong đó {m} FAQ thêm thủ công."}


def reupload_apply(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                   roles: Sequence[str], row_version: int, object_key: str,
                   mime_type: str | None) -> dict[str, Any]:
    """UC6 confirmed: active FAQ → Đã gỡ CLEAR_TAI_LAI_FILE (not Huỷ), the actor becomes
    the uploader with the levels their token holds NOW (``uploader_levels``, ADR-0097 ⇒
    new FAQ origin LEAD for a Cấp 2), ``file_revision`` + 1, the row goes back to
    ``processing`` on the new object so the ingest resume path rewrites THE SAME id. While
    processing the lifecycle is the by-date value (the pairing CHECK forbids
    ``ocr_review`` with ``processing``); ingest re-classifies it (image ⇒ Chờ duyệt OCR)."""
    import json

    from . import department_access as access
    from . import kb_events
    from .doc_lifecycle_journal import journal_event
    from .kb_claims import level_snapshot

    checked = reupload_check(conn, tenant_id, document_id, actor=actor, roles=roles,
                             row_version=row_version)
    doc = checked["document"]
    cleared = lc.retract_active_faq(conn, tenant_id, int(document_id),
                                    code=V.REMOVAL_CLEAR_REUPLOAD, actor=actor)
    interim = lc.state_by_date(doc["effective_from"], lc.db_today(conn))
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET status = 'processing', lifecycle_status = %s, "
            "object_key = %s, mime_type = COALESCE(%s, mime_type), uploader_username = %s, "
            "uploader_levels = %s::jsonb, "
            "file_revision = file_revision + 1, ai_no_faq = FALSE, error_code = NULL, "
            "row_version = row_version + 1, updated_at = NOW() WHERE id = %s "
            "RETURNING file_revision, row_version",
            (interim, object_key, mime_type, actor,
             json.dumps(level_snapshot(access.token_claims(roles))), int(document_id)))
        row = cur.fetchone()
    journal_event(conn, tenant_id, verb="reuploaded", document_id=int(document_id),
                  actor=actor, facts={"from": doc["lifecycle_status"], "to": interim,
                                      "row_version": int(row["row_version"]),
                                      "file_revision": int(row["file_revision"]),
                                      "faq_removed": len(cleared)})
    kb_events.after_serving_change(conn, tenant_id, int(document_id), actor=actor)
    return {"document_id": int(document_id), "cleared_faq": cleared,
            "file_revision": int(row["file_revision"]),
            "row_version": int(row["row_version"])}


# ── UC3 / UC4 OCR ────────────────────────────────────────────────────────────


def ocr_check(conn: Any, tenant_id: str, document_id: int, *, actor: str,
              roles: Sequence[str], row_version: int) -> dict[str, Any]:
    """Cấp 1 or 2 of the department, document at Chờ duyệt OCR. Returns the locked row."""
    doc, _ = prepare(conn, tenant_id, document_id, actor=actor, roles=roles,
                     row_version=row_version)
    rule_ocr(doc)
    return doc


def ocr_approve(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                roles: Sequence[str], row_version: int) -> dict[str, Any]:
    """UC3: blocked when the expiry date has passed (BR-07 — fix the date first); else
    Chờ hiệu lực / Hiệu lực by date. No replacement is cut and nothing is retired by
    doc code here (OQ-3): a same-code peer only gets a proposal."""
    from . import replacement

    doc = ocr_check(conn, tenant_id, document_id, actor=actor, roles=roles,
                    row_version=row_version)
    today = lc.db_today(conn)
    rule_ocr_approve(doc, today)
    result = lc.transition(conn, tenant_id, document_id,
                           lc.state_by_date(doc["effective_from"], today), actor=actor,
                           reason="duyệt OCR", verb="ocr_approved")
    result["proposal_ids"] = replacement.propose(conn, tenant_id, int(document_id))
    return result


def ocr_reject(conn: Any, tenant_id: str, document_id: int, *, actor: str,
               roles: Sequence[str], row_version: int, note: str = "") -> dict[str, Any]:
    """UC4: Từ chối duyệt OCR — terminal; no FAQ was ever derived."""
    ocr_check(conn, tenant_id, document_id, actor=actor, roles=roles,
              row_version=row_version)
    return lc.transition(conn, tenant_id, document_id, V.LIFECYCLE_OCR_REJECTED,
                         actor=actor, reason=" ".join(str(note or "").split()) or None)


def ocr_edit_prepare(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                     roles: Sequence[str], row_version: int, text: str) -> dict[str, Any]:
    """UC3 "chỉnh text OCR": the corrected text replaces ``content`` and the row goes back
    to ``processing`` (by-date lifecycle, pairing CHECK) so the ingest resume path
    re-chunks it; ingest lands it on Chờ duyệt OCR again (provenance ocr). Returns the
    ingest arguments for :func:`ocr_edit_ingest`."""
    from .ingest import _compute_hash
    from .doc_lifecycle_journal import journal_event
    from .kb_reingest import _payload

    body = str(text or "").strip()
    if not body:
        raise ValueError("Nội dung OCR không được để trống.")
    masked = redaction_placeholders(body)
    if masked:
        raise RedactedText(
            f"Nội dung còn {masked} chỗ đã che thông tin cá nhân («…») — lưu sẽ ghi đè bản "
            "gốc. Hãy mở lại chữ OCR gốc rồi sửa.")
    doc = ocr_check(conn, tenant_id, document_id, actor=actor, roles=roles,
                    row_version=row_version)
    with conn.cursor() as cur:
        cur.execute("SELECT c.name AS collection_name, c.tenant_id FROM kb_collection c "
                    "WHERE c.id = %s", (doc["collection_id"],))
        coll = dict(cur.fetchone())
        cur.execute(
            "UPDATE kb_document SET status = 'processing', lifecycle_status = %s, "
            "content = %s, hash = %s, row_version = row_version + 1, updated_at = NOW() "
            "WHERE id = %s",
            (lc.state_by_date(doc["effective_from"], lc.db_today(conn)), body,
             _compute_hash(body), int(document_id)))
    payload = _payload(conn, {**doc, **coll, "source_uri": None, "owner_contact": None,
                              "mime_type": None, "source_id": None, "external_id": None})
    journal_event(conn, tenant_id, verb="ocr_edited", document_id=int(document_id),
                  actor=actor, facts={"row_version": int(doc["row_version"]) + 1,
                                      "chars": len(body)})
    return {"markdown": body, "payload": payload}


def ocr_text_read(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                  roles: Sequence[str]) -> dict[str, Any]:
    """The ORIGINAL OCR text (``kb_document.content``) for the edit box — only to Cấp 1 /
    Cấp 2 of the document's department (a platform admin without a level there is
    ``ADMIN_READ_ONLY``), only while it waits at Chờ duyệt OCR. The caller audits the
    read; the text is never logged."""
    doc = lc.load(conn, tenant_id, document_id)
    if doc is None:
        raise LookupError(f"kb_document {document_id} not found")
    acting_level(conn, tenant_id, doc, actor=actor, roles=roles)
    rule_ocr(doc)
    with conn.cursor() as cur:
        cur.execute("SELECT content FROM kb_document WHERE id = %s", (int(document_id),))
        text = str((cur.fetchone() or {}).get("content") or "")
    return {"document_id": int(document_id), "row_version": int(doc["row_version"]),
            "text": text, "chars": len(text),
            "redaction_placeholders": redaction_placeholders(text)}


def ocr_edit_ingest(conn: Any, tenant_id: str, prepared: dict[str, Any]) -> dict[str, Any]:
    """Re-chunk + re-embed the corrected text on THE SAME row through the canonical
    ingestor (resume path). Its own commits; lands on ``ocr_review`` (provenance ocr)."""
    from .ingest import KnowledgeIngestor

    p = prepared["payload"]
    return KnowledgeIngestor(conn, tenant_id).ingest_document(
        collection_name=p["collection_name"], markdown=prepared["markdown"],
        title=p.get("title") or "", scope_ids=p["scope_ids"], audience=p["audience"],
        doc_code=p.get("doc_code"), object_key=p["object_key"],
        effective_from=p.get("effective_from"), effective_to=p.get("effective_to"),
        supersedes_id=p.get("supersedes_id"), provenance="ocr")


__all__ = [
    "CODE_FORBIDDEN_LEVEL", "CODE_LEAD_ONLY", "CODE_OCR_TEXT_REDACTED", "DocumentForbidden",
    "DocumentStaleVersion", "RedactedText", "ocr_text_read", "redaction_placeholders",
    "rule_dates", "rule_ocr", "rule_ocr_approve", "rule_remove", "rule_reupload",
    "REUPLOAD_STATES", "acting_level", "claim", "edit_dates", "ocr_approve", "ocr_check",
    "ocr_edit_ingest", "ocr_edit_prepare", "ocr_reject", "prepare", "remove",
    "require_lead", "reupload_apply", "reupload_check", "reupload_counts",
    "validate_dates", "MissingRequired", "require_doc_code", "require_effective_from",
]
