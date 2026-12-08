"""Văn bản thay thế (spec kb-doc-faq-lifecycle R-11, R-22, D-9, OQ-3; business doc §7,
UC8, BR-09, BR-10, BR-11 layer 1).

Replaces the automatic supersede: nothing retires a lifecycle-managed document because
another one carries the same doc code or a later date. A person picks the old document
at upload (``kb_document.supersedes_id``); the new one runs the normal flow with
``replace_confirmed = FALSE``; a Cấp 2 of the department confirms or rejects it at
document level. Same doc code / same file without a pick ⇒ a WARNING (layer 1) and a
proposal row in ``kb_conflict`` — never a silent replacement.

Cutover (BR-10) = ONE transaction, the caller's: old → Bị thay thế (its active FAQ
CASCADE_THAY_THE, through :func:`doc_lifecycle.transition`), then
``serving_gate.recompute`` of the new one. Any error rolls the whole thing back.

Deferred cutover: confirmed while the old one is serving and the new one does not meet
§3.1 yet ⇒ nothing moves; the cut happens on the first event that makes the new one
enter serving (:func:`after_event`, called by every lifecycle path) or in the daily job
(:func:`run_due`). Proposal rows use ``proposal:document:<id>`` subjects so the conflict
gate (``^document:[0-9]+$``) never mistakes them for a contradiction to refuse on.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any, Sequence

from services.runtime.migrations import _kb_vocab as V

from . import doc_lifecycle as lc

logger = logging.getLogger(__name__)

PROPOSAL_PREFIX = "proposal:document:"
OUTCOME_CUT_OVER = "cut_over"
OUTCOME_DEFERRED = "deferred"
OUTCOME_INDEPENDENT = "independent"

#: Documents layer 1 compares against: not in a terminal state — lifecycle-managed
#: ones by lifecycle, pre-lifecycle ones by their old status.
_OPEN_DOC = (
    "((d.lifecycle_status IS NOT NULL AND d.lifecycle_status <> ALL(%(terminal)s::text[])) "
    " OR (d.lifecycle_status IS NULL AND d.status NOT IN ('archived', 'superseded', "
    "     'failed', 'link_only')))")

#: Same file = same parsed text (``kb_document.hash``) or same uploaded bytes (the
#: ``kb_ingest_job.file_sha256`` the upload recorded, v2 R-31 — what the browser's
#: pre-upload check can compute). Only within ``%(dept)s`` (v2 R-31; NULL = unscoped).
_SAME_FILE = (
    "((%(hash)s <> '' AND d.hash = %(hash)s) OR (%(sha)s <> '' AND EXISTS (SELECT 1 FROM "
    "kb_ingest_job j WHERE j.document_id = d.id AND j.tenant_id = %(tenant)s "
    "AND j.file_sha256 = %(sha)s)))")
_SAME_CODE = "(%(code)s <> '' AND lower(btrim(d.doc_code)) = lower(btrim(%(code)s)))"
_DUPLICATE_SQL = (
    "SELECT d.id, d.display_code, d.title, d.doc_code, d.lifecycle_status, d.status, "
    f"       {_SAME_FILE} AS same_file, {_SAME_CODE} AS same_code "
    "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
    "LEFT JOIN kb_category cat ON cat.id = d.category_id "
    "WHERE c.tenant_id = %(tenant)s AND d.id <> ALL(%(exclude)s::bigint[]) AND "
    "(%(dept)s::text IS NULL OR cat.owner_department_slug = %(dept)s) AND "
    + _OPEN_DOC + f" AND ({_SAME_FILE} OR {_SAME_CODE}) ORDER BY d.id LIMIT 20")

_IN_PROGRESS_SQL = (
    "SELECT d.id FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
    "WHERE c.tenant_id = %(tenant)s AND d.supersedes_id = %(old)s "
    "  AND d.id <> ALL(%(exclude)s::bigint[]) AND d.replace_confirmed IS NOT NULL "
    "  AND d.lifecycle_status <> ALL(%(terminal)s::text[]) ORDER BY d.id")

_DEFERRED_SQL = (
    "SELECT n.id AS new_id, o.id AS old_id FROM kb_document n "
    "JOIN kb_collection c ON c.id = n.collection_id "
    "JOIN kb_document o ON o.id = n.supersedes_id "
    "WHERE c.tenant_id = %(tenant)s AND n.replace_confirmed IS TRUE "
    "  AND n.lifecycle_status <> ALL(%(terminal)s::text[]) "
    "  AND o.lifecycle_status = ANY(%(active)s::text[]) ORDER BY n.id")


def _terminal() -> list[str]:
    return list(V.DOC_LIFECYCLE_TERMINAL)


# ── layer 1 · proposals ──────────────────────────────────────────────────────


def duplicates(conn: Any, tenant_id: str, *, content_hash: str, doc_code: str | None,
               exclude_ids: Sequence[int] = (), department: str | None = None,
               file_sha256: str | None = None) -> list[dict[str, Any]]:
    """BR-11 layer 1: open documents with the same file (content hash or uploaded-file
    SHA-256) or the same doc code, the replaced one excluded, IN ``department`` only
    (v2 R-31: another department's document is never a duplicate). A warning list —
    never a refusal (R-22)."""
    with conn.cursor() as cur:
        cur.execute(_DUPLICATE_SQL, {
            "tenant": tenant_id, "hash": content_hash or "", "code": (doc_code or "").strip(),
            "sha": (file_sha256 or "").strip().lower(), "dept": department,
            "exclude": [int(i) for i in exclude_ids if i] or [0], "terminal": _terminal()})
        rows = [dict(r) for r in cur.fetchall()]
    return [{"document_id": int(r["id"]), "display_code": r["display_code"],
             "title": r["title"], "doc_code": r["doc_code"],
             "lifecycle_status": r["lifecycle_status"],
             "match": [k for k in ("same_file", "same_code") if r[k]],
             "suggest_replacement": r["lifecycle_status"] in lc.ACTIVE_STATES,
             "message_vi": "Trùng " + " và ".join(
                 t for k, t in (("same_file", "tệp"), ("same_code", "số hiệu")) if r[k])
             + f" với văn bản {r['display_code'] or '#' + str(r['id'])} — nếu đây là bản "
               "mới của văn bản đó, hãy dùng chức năng Văn bản thay thế."}
            for r in rows]


def warnings_for(conn: Any, tenant_id: str, document_id: int) -> list[dict[str, Any]]:
    """Layer-1 warnings of an uploaded document (shown on its detail, R-22)."""
    with conn.cursor() as cur:
        cur.execute("SELECT d.hash, d.doc_code, d.supersedes_id, d.lifecycle_status, "
                    "NULLIF(cat.owner_department_slug, '') AS department, "
                    "(SELECT j.file_sha256 FROM kb_ingest_job j WHERE j.document_id = d.id "
                    " ORDER BY j.created_at DESC LIMIT 1) AS file_sha256 "
                    "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
                    "LEFT JOIN kb_category cat ON cat.id = d.category_id "
                    "WHERE d.id = %s AND c.tenant_id = %s", (int(document_id), tenant_id))
        row = cur.fetchone()
    if row is None or row["lifecycle_status"] is None or lc.is_terminal(
            row["lifecycle_status"]):
        return []
    return duplicates(conn, tenant_id, content_hash=str(row["hash"] or ""),
                      doc_code=row["doc_code"], department=row["department"],
                      file_sha256=row["file_sha256"],
                      exclude_ids=[int(document_id), int(row["supersedes_id"] or 0)])


def propose(conn: Any, tenant_id: str, document_id: int) -> list[int]:
    """D-9: a same-doc-code open document becomes a ``kb_conflict`` PROPOSAL (never a
    retire). Re-filing the same pair refreshes one row. Returns the proposal ids."""
    from .kb_lifecycle_sql import UPSERT_CONFLICT
    from .supersede import CONFLICT_KIND_DOC_DATE

    ids: list[int] = []
    for hit in warnings_for(conn, tenant_id, document_id):
        if "same_code" not in hit["match"] or not hit["suggest_replacement"]:
            continue
        with conn.cursor() as cur:
            cur.execute(UPSERT_CONFLICT, (
                tenant_id, None, f"replacement:{hit['doc_code']}",
                f"{PROPOSAL_PREFIX}{int(document_id)}",
                f"{PROPOSAL_PREFIX}{hit['document_id']}", CONFLICT_KIND_DOC_DATE,
                f"proposal: {hit['message_vi']} Hệ thống không tự thay thế."[:500]))
            ids.append(int(cur.fetchone()["id"]))
    return ids


# ── upload-time link ─────────────────────────────────────────────────────────


def validate_target(conn: Any, tenant_id: str, old_id: int, *,
                    exclude_ids: Sequence[int] = (),
                    department: str | None = None) -> dict[str, Any]:
    """BR-09 at upload: the old document is in this tenant, in ``department`` (the new
    one's, when known — v2 R-31: 403 ``FORBIDDEN_DEPARTMENT`` otherwise), Chờ hiệu lực /
    Hiệu lực, and has no other replacement in progress.
    :class:`doc_lifecycle.InvalidTransition` / ``department_access.DepartmentDenied``."""
    from . import department_access as access

    old = lc.load(conn, tenant_id, int(old_id))
    if old is None:
        raise lc.InvalidTransition("REPLACE_TARGET_NOT_FOUND",
                                   f"Không tìm thấy văn bản cũ #{old_id}.")
    old_department = access.owner_department(conn, tenant_id, old.get("category_id"))
    if department is not None and old_department != department:
        raise access.DepartmentDenied(
            f"Văn bản cũ #{old_id} thuộc phòng ban “{old_department or '—'}”, không cùng "
            f"phòng ban “{department}” của văn bản mới — chỉ thay thế trong cùng phòng ban.",
            code=access.CODE_FORBIDDEN_DEPARTMENT, department=old_department or "")
    if old["lifecycle_status"] not in lc.ACTIVE_STATES:
        raise lc.InvalidTransition(
            "REPLACE_TARGET_STATE",
            "Chỉ thay thế được văn bản đang Chờ hiệu lực hoặc Hiệu lực.")
    with conn.cursor() as cur:
        cur.execute(_IN_PROGRESS_SQL, {"tenant": tenant_id, "old": int(old_id),
                                       "exclude": [int(i) for i in exclude_ids] or [0],
                                       "terminal": _terminal()})
        other = cur.fetchone()
    if other is not None:
        raise lc.InvalidTransition(
            "REPLACEMENT_IN_PROGRESS",
            f"Văn bản này đã có bản thay thế #{other['id']} đang xử lý — mỗi văn bản chỉ "
            "có tối đa một bản thay thế đang xử lý.")
    return old


# ── confirm · reject · cutover ───────────────────────────────────────────────


def _counts(conn: Any, tenant_id: str, document_id: int) -> tuple[int, int, list[int]]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, status FROM kb_faq WHERE tenant_id = %s "
                    "AND source_document_id = %s AND status = ANY(%s::text[]) ORDER BY id",
                    (tenant_id, int(document_id), list(lc.ACTIVE_FAQ)))
        rows = cur.fetchall()
    pending = [int(r["id"]) for r in rows if r["status"] != "published"]
    return len(rows), len(rows) - len(pending), pending


def rule_replacement(new: dict[str, Any], level: int, what: str) -> None:
    """UC8 confirm / reject: an open replacement document, Cấp 2."""
    from .doc_lifecycle_actions import require_lead

    lc.check_open(new)
    require_lead(level, what)
    if not new.get("supersedes_id"):
        raise lc.InvalidTransition("NOT_A_REPLACEMENT", "Văn bản này không thay thế văn "
                                   "bản nào.")


def rule_confirm(new: dict[str, Any], active: int, approved: int) -> None:
    """UC8 confirm: not confirmed yet; processed, Chờ hiệu lực / Hiệu lực, ≥ 1 active FAQ
    and every one of them Đã duyệt (``active`` / ``approved`` FAQ counts)."""
    if new["replace_confirmed"] is True:
        raise lc.InvalidTransition("ALREADY_CONFIRMED", "Thay thế đã được xác nhận.")
    if (new["lifecycle_status"] not in lc.ACTIVE_STATES or new["status"] != "ready"
            or active == 0 or approved != active):
        raise lc.InvalidTransition(
            "REPLACEMENT_NOT_READY",
            "Chưa xác nhận được: bản mới phải xử lý xong, ở Chờ hiệu lực / Hiệu lực, có ít "
            f"nhất 1 FAQ và mọi FAQ đã duyệt (đang có {active} FAQ, {active - approved} "
            "chưa duyệt).")


def rule_reject(new: dict[str, Any], old_state: str | None, *, old_exists: bool) -> None:
    """UC8 reject: refused once the replacement is done (confirmed and the old one ended)."""
    if new["replace_confirmed"] is True and (not old_exists or lc.is_terminal(old_state)):
        raise lc.InvalidTransition(
            "REPLACEMENT_RESOLVED", "Thay thế đã hoàn tất (văn bản cũ đã kết thúc) — dùng "
            "Gỡ văn bản nếu cần kết thúc bản mới.")


def _load_replacement(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                      roles: Sequence[str], row_version: int, what: str) -> dict:
    from .doc_lifecycle_actions import prepare

    new, level = prepare(conn, tenant_id, document_id, actor=actor, roles=roles,
                         row_version=row_version)
    rule_replacement(new, level, what)
    return new


def cutover(conn: Any, tenant_id: str, old_id: int, new_id: int, *, actor: str) -> dict:
    """BR-10: old → Bị thay thế (+ CASCADE_THAY_THE), then the new one's §3.1 — in the
    caller's transaction, so a failure anywhere rolls back every step."""
    from . import doc_end_date, kb_events

    before = lc.load(conn, tenant_id, int(old_id)) or {"id": int(old_id)}
    moved = lc.transition(conn, tenant_id, int(old_id), V.LIFECYCLE_SUPERSEDED,
                          actor=actor, reason=f"thay thế bởi văn bản #{int(new_id)}")
    # #2778: the record says when it stopped — the day its successor takes over.
    doc_end_date.end_at_cutover(conn, tenant_id, before, int(new_id), actor=actor)
    state = kb_events.after_serving_change(conn, tenant_id, int(new_id), actor=actor,
                                          cutover=False)
    logger.info("kb cutover tenant=%s old=%s new=%s new_serving=%s faq_removed=%s",
                tenant_id, old_id, new_id, state.serving, len(moved["retracted_faq"]))
    return {"outcome": OUTCOME_CUT_OVER, "old_id": int(old_id), "new_id": int(new_id),
            "retracted_faq": moved["retracted_faq"], "new_serving": state.serving}


def confirm(conn: Any, tenant_id: str, document_id: int, *, actor: str,
            roles: Sequence[str], row_version: int) -> dict[str, Any]:
    """UC8 confirm (Cấp 2). The new document must be ready to serve once confirmed —
    processed, Chờ hiệu lực / Hiệu lực, ≥ 1 active FAQ and all of them Đã duyệt. Then
    (§7): old already ended ⇒ independent; old open ⇒ cutover now, unless the old one is
    serving and the new one does not meet §3.1 yet ⇒ deferred."""
    from . import kb_events
    from .doc_lifecycle_journal import journal_event

    new = _load_replacement(conn, tenant_id, document_id, actor=actor, roles=roles,
                            row_version=row_version, what="xác nhận thay thế")
    active, approved, _pending = _counts(conn, tenant_id, document_id)
    rule_confirm(new, active, approved)
    old = lc.load(conn, tenant_id, int(new["supersedes_id"]), lock=True)
    if old is not None and old["lifecycle_status"] in lc.ACTIVE_STATES:
        from .doc_lifecycle_actions import acting_level, require_lead

        # R-4: the cutover ends the OLD document too — Cấp 2 of ITS department as well.
        require_lead(acting_level(conn, tenant_id, old, actor=actor, roles=roles),
                     "xác nhận thay thế văn bản cũ")
        validate_target(conn, tenant_id, int(old["id"]), exclude_ids=[int(document_id)])
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET replace_confirmed = TRUE, "
                    "row_version = row_version + 1, updated_at = NOW() WHERE id = %s",
                    (int(document_id),))
    journal_event(conn, tenant_id, verb="replace_confirmed", document_id=int(document_id),
                  actor=actor, facts={"replaces": new["supersedes_id"],
                                      "row_version": int(new["row_version"]) + 1})
    state = kb_events.after_serving_change(conn, tenant_id, int(document_id), actor=actor,
                                          cutover=False)
    if old is None or lc.is_terminal(old["lifecycle_status"]):
        return {"outcome": OUTCOME_INDEPENDENT, "old_id": new["supersedes_id"],
                "new_id": int(document_id), "new_serving": state.serving}
    if old["serving"] and not state.serving:
        logger.info("kb replacement deferred tenant=%s old=%s new=%s", tenant_id,
                    old["id"], document_id)
        return {"outcome": OUTCOME_DEFERRED, "old_id": int(old["id"]),
                "new_id": int(document_id), "new_serving": False}
    return cutover(conn, tenant_id, int(old["id"]), int(document_id), actor=actor)


def reject(conn: Any, tenant_id: str, document_id: int, *, actor: str,
           roles: Sequence[str], row_version: int, reason: str) -> dict[str, Any]:
    """UC8 reject (Cấp 2, reason required), any time before cutover — also while the new
    document is still at Chờ duyệt OCR. New → Từ chối thay thế, its FAQ
    CASCADE_TU_CHOI_THAY_THE; the old document and its FAQ stay as they are."""
    text = " ".join(str(reason or "").split())
    if not text:
        raise ValueError("Từ chối thay thế bắt buộc nhập lý do.")
    if len(text) > 500:
        raise ValueError("Lý do tối đa 500 ký tự.")
    new = _load_replacement(conn, tenant_id, document_id, actor=actor, roles=roles,
                            row_version=row_version, what="từ chối thay thế")
    old = lc.load(conn, tenant_id, int(new["supersedes_id"]))
    rule_reject(new, None if old is None else old["lifecycle_status"],
                old_exists=old is not None)
    return lc.transition(conn, tenant_id, document_id, V.LIFECYCLE_REPLACE_REJECTED,
                         actor=actor, reason=text)


# ── deferred cutover ─────────────────────────────────────────────────────────


def after_event(conn: Any, tenant_id: str, document_id: int, *, actor: str) -> list[dict]:
    """Run after any event that may have changed ``document_id``'s serving / lifecycle:

    * it is a CONFIRMED replacement whose old document is still open and it now serves
      ⇒ cut over (BR-10 "theo sự kiện");
    * it just ended and was the OLD side of confirmed replacements ⇒ those become
      independent (§7: no cutover any more) — their §3.1 is re-checked now.
    """
    from . import kb_events

    doc = lc.load(conn, tenant_id, document_id)
    if doc is None or doc["lifecycle_status"] is None:
        return []
    done: list[dict] = []
    if doc["replace_confirmed"] is True and doc["supersedes_id"] and doc["serving"]:
        old = lc.load(conn, tenant_id, int(doc["supersedes_id"]))
        if old is not None and old["lifecycle_status"] in lc.ACTIVE_STATES:
            done.append(cutover(conn, tenant_id, int(old["id"]), int(document_id),
                                actor=actor))
    if lc.is_terminal(doc["lifecycle_status"]):
        with conn.cursor() as cur:
            cur.execute("SELECT d.id FROM kb_document d WHERE d.supersedes_id = %s "
                        "AND d.replace_confirmed IS TRUE "
                        "AND d.lifecycle_status <> ALL(%s::text[])",
                        (int(document_id), _terminal()))
            for row in cur.fetchall():
                kb_events.after_serving_change(conn, tenant_id, int(row["id"]), actor=actor,
                                               cutover=False)
    return done


def run_due(conn: Any, tenant_id: str, today: date) -> dict[str, list]:
    """Daily job (BR-08/BR-10): every confirmed replacement whose old document is still
    open — cut over when the new one now meets §3.1 (or the old one no longer serves);
    otherwise, once the new one is Hiệu lực, it is OVERDUE (reminder with the FAQ still
    awaiting approval). Idempotent: a cut pair is not selected again."""
    from . import kb_events

    with conn.cursor() as cur:
        cur.execute(_DEFERRED_SQL, {"tenant": tenant_id, "terminal": _terminal(),
                                    "active": list(lc.ACTIVE_STATES)})
        pairs = [(int(r["new_id"]), int(r["old_id"])) for r in cur.fetchall()]
    out: dict[str, list] = {"cut_over": [], "overdue": []}
    for new_id, old_id in pairs:
        state = kb_events.after_serving_change(conn, tenant_id, new_id,
                                               actor=lc.SYSTEM_ACTOR, cutover=False)
        old = lc.load(conn, tenant_id, old_id)
        if state.serving or not (old or {}).get("serving"):
            out["cut_over"].append(cutover(conn, tenant_id, old_id, new_id,
                                           actor=lc.SYSTEM_ACTOR))
        elif state.lifecycle_status == V.LIFECYCLE_EFFECTIVE:
            _, _, pending = _counts(conn, tenant_id, new_id)
            out["overdue"].append({"new_id": new_id, "old_id": old_id,
                                   "pending_faq_ids": pending,
                                   "as_of": today.isoformat()})
    return out


__all__ = [
    "OUTCOME_CUT_OVER", "OUTCOME_DEFERRED", "OUTCOME_INDEPENDENT", "PROPOSAL_PREFIX",
    "after_event", "confirm", "cutover", "duplicates", "propose", "reject", "rule_confirm",
    "rule_reject", "rule_replacement", "run_due", "validate_target", "warnings_for",
]
