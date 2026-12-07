"""KB lifecycle warnings — "văn bản thiếu FAQ" (BR-06) and the daily reminders (spec
kb-doc-faq-lifecycle R-14, R-15, D-8).

Governance + Observability component of the harness: deterministic SQL over
``kb_document`` / ``kb_faq`` decides which documents need a human, the Portal reads the
SAME lists (counts + items, ``routes_kb_warnings``), and the daily job hands them to
:mod:`kb_notify`. The Portal is the guaranteed channel (OQ-5): nothing here depends on a
message being delivered.

Warning kinds (:data:`WARNING_KINDS`):

* ``empty_faq_serving`` — BR-06 (a): a document "đang tra cứu" with 0 approved FAQ.
  ``empty_faq_since`` is written by :func:`serving_gate.recompute` (its ONE writer for
  serving rows); the scan only repairs drift through that same writer.
* ``empty_faq_not_serving`` — BR-06 (b): not serving, Chờ hiệu lực / Hiệu lực,
  processing done (``status = 'ready'``), 0 active FAQ (Mở / Chờ duyệt / Đã duyệt) —
  ``ai_no_faq`` documents included. ``empty_faq_since`` of NON-serving rows is written
  here (set when the row enters the list, cleared when it leaves). Documents still in
  processing or failed (UC12) are out of scope — they have their own error path.
* ``cutover_overdue`` — a CONFIRMED replacement that is Hiệu lực but still not serving
  while its predecessor still serves (BR-10 / §7) — the same rule as
  ``replacement.run_due``'s ``overdue`` (the daily job logs any drift between the two).
* ``expiring_soon`` — Hiệu lực with an expiry date within ``expiry_notice_days``.
* ``ocr_over_sla`` — Chờ duyệt OCR for more than ``ocr_sla_business_days`` business days
  (Mon–Fri; no holiday calendar), counted from ``kb_document.updated_at``.
* ``faq_over_sla`` (spec v2 R-32) — a document whose FAQ wait in the chain (Mở → Cấp 1,
  Chờ duyệt → Cấp 2) for more than ``faq_review_sla_business_days`` business days,
  counted per FAQ from its last journal entry (``kb_gate_log``: a stage move or edit;
  none ⇒ ``created_at``) — one item per document with the FAQ over SLA.
* ``audience_unmatched`` (spec kb-audience-directory-picker R-7) — a document not yet in a
  terminal state whose audience names a ``group`` / ``role`` that is not in the identity
  directory (nobody can read it). One item per document, ``unmatched`` = the
  ``[{kind, value}]`` rows; ``since`` is ``None``. It needs the directory, which this
  module never calls: the caller passes ``known_audience`` (the pairs of
  ``kb_audience_directory.options(...).known_pairs()``). Without it the kind is SKIPPED
  (absent from the result, never ``[]``): the daily job passes nothing and so never reaches
  Keycloak, and a caller whose directory is down reports "not checked", not "0".

Settings come from ``kb_lifecycle_setting`` (D-7): department row → tenant row → shared
seed; a missing key without a default raises (fail-loud, never a silent constant).
Pre-lifecycle rows (``lifecycle_status IS NULL``) are never listed.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from services.runtime.migrations._kb_vocab import (
    DOC_LIFECYCLE_TERMINAL, LIFECYCLE_EFFECTIVE, LIFECYCLE_OCR_REVIEW,
    LIFECYCLE_PENDING_EFFECTIVE,
)

from .serving_gate import ACTIVE_FAQ_STATUSES, PROCESSING_DONE_STATUS, ServingState

logger = logging.getLogger(__name__)

WARN_EMPTY_SERVING = "empty_faq_serving"
WARN_EMPTY_NOT_SERVING = "empty_faq_not_serving"
WARN_CUTOVER_OVERDUE = "cutover_overdue"
WARN_EXPIRING = "expiring_soon"
WARN_OCR_OVER_SLA = "ocr_over_sla"
WARN_FAQ_OVER_SLA = "faq_over_sla"
WARN_AUDIENCE_UNMATCHED = "audience_unmatched"
WARNING_KINDS = (WARN_EMPTY_SERVING, WARN_EMPTY_NOT_SERVING, WARN_CUTOVER_OVERDUE,
                 WARN_EXPIRING, WARN_OCR_OVER_SLA, WARN_FAQ_OVER_SLA, WARN_AUDIENCE_UNMATCHED)

#: ``kb_lifecycle_setting`` keys read here (seeded by ``kb_doc_faq_lifecycle_data``).
SETTING_OCR_SLA = "ocr_sla_business_days"
SETTING_EXPIRY_NOTICE = "expiry_notice_days"
SETTING_FAQ_SLA = "faq_review_sla_business_days"
SETTING_TIMEZONE = "daily_job_timezone"

#: Lifecycle states of BR-06 (b) — "Chờ hiệu lực / Hiệu lực".
_SCOPE_B = (LIFECYCLE_PENDING_EFFECTIVE, LIFECYCLE_EFFECTIVE)
_MISSING = object()
#: FAQ waiting in the chain (``department_access.IN_CHAIN_STATUSES``).
_PENDING_FAQ = ("candidate", "changes_requested")

_DOC_COLS = (
    "d.id AS document_id, d.display_code, d.title, d.uploader_username, d.category_id, "
    "NULLIF(c.owner_department_slug, '') AS department_slug")
_DOC_FROM = (
    "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
    "LEFT JOIN kb_category c ON c.id = d.category_id "
    "WHERE col.tenant_id = %(tenant)s AND d.lifecycle_status IS NOT NULL")
_ACTIVE_COUNT = (
    "(SELECT count(*) FROM kb_faq f WHERE f.source_document_id = d.id "
    " AND f.tenant_id = %(tenant)s AND f.status = ANY(%(active)s::text[]))")
_APPROVED_COUNT = (
    "(SELECT count(*) FROM kb_faq f WHERE f.source_document_id = d.id "
    " AND f.tenant_id = %(tenant)s AND f.status = 'published')")

_LIST_SQL: dict[str, str] = {
    WARN_EMPTY_SERVING: (
        f"SELECT {_DOC_COLS}, d.empty_faq_since AS since, d.ai_no_faq {_DOC_FROM} "
        "AND d.serving AND d.empty_faq_since IS NOT NULL ORDER BY d.empty_faq_since, d.id"),
    WARN_EMPTY_NOT_SERVING: (
        f"SELECT {_DOC_COLS}, d.empty_faq_since AS since, d.ai_no_faq {_DOC_FROM} "
        "AND NOT d.serving AND d.empty_faq_since IS NOT NULL "
        "AND d.lifecycle_status = ANY(%(scope_b)s::text[]) AND d.status = %(done)s "
        "ORDER BY d.empty_faq_since, d.id"),
    WARN_CUTOVER_OVERDUE: (
        f"SELECT {_DOC_COLS}, d.effective_from AS since, d.supersedes_id, "
        "old.display_code AS supersedes_display_code "
        "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
        "JOIN kb_document old ON old.id = d.supersedes_id "
        "LEFT JOIN kb_category c ON c.id = d.category_id "
        "WHERE col.tenant_id = %(tenant)s AND d.replace_confirmed IS TRUE "
        "AND d.lifecycle_status = %(effective)s AND NOT d.serving "
        "AND old.lifecycle_status = ANY(%(scope_b)s::text[]) AND old.serving "
        "ORDER BY d.effective_from, d.id"),
    WARN_EXPIRING: (
        f"SELECT {_DOC_COLS}, d.effective_to AS since {_DOC_FROM} "
        "AND d.lifecycle_status = %(effective)s AND d.effective_to IS NOT NULL "
        "AND d.effective_to > %(today)s ORDER BY d.effective_to, d.id"),
    WARN_OCR_OVER_SLA: (
        f"SELECT {_DOC_COLS}, d.updated_at AS since {_DOC_FROM} "
        "AND d.lifecycle_status = %(ocr)s ORDER BY d.updated_at, d.id"),
    # One row per FAQ waiting in the chain; grouped per document after the SLA filter.
    WARN_FAQ_OVER_SLA: (
        f"SELECT {_DOC_COLS}, f.id AS faq_id, f.display_seq, f.question, "
        "coalesce((SELECT max(g.created_at) FROM kb_gate_log g WHERE g.tenant_id = "
        "%(tenant)s AND g.subject_kind = 'faq' AND g.subject_id = f.id), f.created_at) "
        "AS since FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
        "JOIN kb_faq f ON f.source_document_id = d.id AND f.tenant_id = %(tenant)s "
        "LEFT JOIN kb_category c ON c.id = d.category_id "
        "WHERE col.tenant_id = %(tenant)s AND d.lifecycle_status IS NOT NULL "
        "AND f.approval_stage_id IS NOT NULL AND f.status = ANY(%(pending)s::text[]) "
        "ORDER BY d.id, f.id"),
    # One row per group / role audience entry of a not-yet-terminal document; filtered
    # against the directory set and grouped per document in Python (`_audience_unmatched`).
    WARN_AUDIENCE_UNMATCHED: (
        f"SELECT {_DOC_COLS}, NULL::timestamptz AS since, a.kind AS aud_kind, "
        "a.value AS aud_value "
        "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
        "JOIN kb_document_audience a ON a.document_id = d.id AND a.tenant_id = %(tenant)s "
        "LEFT JOIN kb_category c ON c.id = d.category_id "
        "WHERE col.tenant_id = %(tenant)s AND d.lifecycle_status IS NOT NULL "
        "AND NOT d.lifecycle_status = ANY(%(terminal)s::text[]) "
        "AND a.kind IN ('group', 'role') ORDER BY d.id, a.kind, a.value"),
}

#: BR-06 (b) enter: set ``empty_faq_since`` once. Leave: clear it for every NON-serving
#: row no longer in scope (has an active FAQ again, left the two states, or is back
#: in processing). Serving rows are :func:`serving_gate.recompute`'s.
_SET_B_SQL = (
    "UPDATE kb_document d SET empty_faq_since = NOW() FROM kb_collection col "
    "WHERE col.id = d.collection_id AND col.tenant_id = %(tenant)s "
    "AND d.lifecycle_status = ANY(%(scope_b)s::text[]) AND NOT d.serving "
    f"AND d.status = %(done)s AND d.empty_faq_since IS NULL AND {_ACTIVE_COUNT} = 0 "
    "RETURNING d.id")
_CLEAR_B_SQL = (
    "UPDATE kb_document d SET empty_faq_since = NULL FROM kb_collection col "
    "WHERE col.id = d.collection_id AND col.tenant_id = %(tenant)s "
    "AND d.lifecycle_status IS NOT NULL AND NOT d.serving "
    "AND d.empty_faq_since IS NOT NULL AND (NOT d.lifecycle_status = ANY(%(scope_b)s::text[]) "
    f"  OR d.status <> %(done)s OR {_ACTIVE_COUNT} > 0) RETURNING d.id")
#: BR-06 (a) drift between the flag and the counts — repaired by the ONE writer.
_DRIFT_A_SQL = (
    f"SELECT d.id {_DOC_FROM} AND d.serving AND ("
    f"  (d.empty_faq_since IS NULL AND {_APPROVED_COUNT} = 0) OR "
    f"  (d.empty_faq_since IS NOT NULL AND {_APPROVED_COUNT} > 0))")


def _params(tenant_id: str, today: date) -> dict[str, Any]:
    return {"tenant": tenant_id, "today": today, "active": list(ACTIVE_FAQ_STATUSES),
            "scope_b": list(_SCOPE_B), "done": PROCESSING_DONE_STATUS,
            "terminal": list(DOC_LIFECYCLE_TERMINAL), "effective": LIFECYCLE_EFFECTIVE,
            "ocr": LIFECYCLE_OCR_REVIEW, "pending": list(_PENDING_FAQ)}


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


# ── settings (D-7) ───────────────────────────────────────────────────────────


def lifecycle_setting(conn: Any, tenant_id: str, key: str, *, department: str | None = None,
                      default: Any = _MISSING) -> Any:
    """The value of ``key``: department row → tenant row → shared seed (archived rows do
    not exist: the table has no status). Missing without a ``default`` ⇒ ``KeyError``."""
    rows = _rows(conn,
                 "SELECT value FROM kb_lifecycle_setting WHERE key = %(key)s "
                 "AND (tenant_id = %(tenant)s OR tenant_id IS NULL) "
                 "AND (department_slug = %(dept)s OR department_slug IS NULL) "
                 "ORDER BY (department_slug IS NULL), (tenant_id IS NULL) LIMIT 1",
                 {"key": key, "tenant": tenant_id, "dept": department})
    if rows:
        return rows[0]["value"]  # psycopg decodes JSONB
    if default is _MISSING:
        raise KeyError(f"kb_lifecycle_setting {key!r} is not configured for tenant "
                       f"{tenant_id!r} (no shared seed either)")
    return default


def business_today(conn: Any, *, now: datetime | None = None) -> date:
    """Today's business date (BR-08: dates turn at 00:00 GMT+7) — delegates to the ONE
    clock, :func:`.business_date.business_today` (same zone as the serving predicate)."""
    from .business_date import business_today as _business_today

    return _business_today(conn, now=now)


def business_days_between(since: date, today: date) -> int:
    """Mon–Fri days in ``(since, today]`` — 2 means "waiting two full working days"."""
    if today <= since:
        return 0
    days, cursor = 0, since
    while cursor < today:
        cursor += timedelta(days=1)
        days += cursor.weekday() < 5
    return days


# ── BR-06 scan (daily job) ───────────────────────────────────────────────────


def scan_empty_faq(conn: Any, tenant_id: str, today: date) -> dict[str, Any]:
    """BR-06 for one tenant, inside the caller's transaction. Idempotent: a second run
    the same day changes nothing (``entered``/``left``/``repaired`` all empty)."""
    from . import serving_gate

    params = _params(tenant_id, today)
    repaired = []
    for row in _rows(conn, _DRIFT_A_SQL, params):
        serving_gate.recompute(conn, tenant_id, int(row["id"]))
        repaired.append(int(row["id"]))
    entered = [int(r["id"]) for r in _rows(conn, _SET_B_SQL, params)]
    left = [int(r["id"]) for r in _rows(conn, _CLEAR_B_SQL, params)]
    if repaired:
        logger.warning("kb BR-06(a) drift repaired tenant=%s documents=%s", tenant_id, repaired)
    return {"entered": sorted(entered), "left": sorted(left), "repaired": sorted(repaired)}


def on_serving_state(conn: Any, tenant_id: str, state: ServingState) -> int | None:
    """BR-06 (a) "báo ngay": call right after :func:`serving_gate.recompute` on every
    event path (FAQ cancel / remove / approve / manual add, document events).

    ``empty_faq_since`` itself is written by ``recompute`` (the ONE writer for serving
    rows). This enqueues ONE notification per empty episode (dedupe key = document +
    the episode's start), inside the caller's transaction so a rolled-back event
    leaves no message. Returns the outbox row id, or ``None`` when nothing is due."""
    if not state.serving or state.empty_faq_since is None:
        return None
    from . import kb_notify

    return kb_notify.emit(
        conn, tenant_id, kb_notify.EVENT_EMPTY_FAQ_SERVING, document_id=state.document_id,
        dedupe_key=f"{state.document_id}:{state.empty_faq_since.isoformat()}")


# ── the lists (Portal + reminders) ───────────────────────────────────────────


def _visible(rows: list[dict[str, Any]], departments: frozenset[str] | None,
             include_unowned: bool) -> list[dict[str, Any]]:
    if departments is None:
        return rows
    return [r for r in rows if (r["department_slug"] in departments)
            or (r["department_slug"] is None and include_unowned)]


def _setting_cache(conn: Any, tenant_id: str, key: str):
    cache: dict[str | None, int] = {}

    def get(department: str | None) -> int:
        if department not in cache:
            cache[department] = int(lifecycle_setting(conn, tenant_id, key,
                                                      department=department))
        return cache[department]
    return get


def _pending_faq(conn: Any, tenant_id: str, document_ids: list[int]) -> dict[int, list]:
    if not document_ids:
        return {}
    rows = _rows(conn,
                 "SELECT id, source_document_id, display_seq, question FROM kb_faq "
                 "WHERE tenant_id = %(tenant)s AND source_document_id = ANY(%(ids)s::bigint[]) "
                 "AND status = ANY(%(pending)s::text[]) ORDER BY source_document_id, id",
                 {"tenant": tenant_id, "ids": document_ids, "pending": list(_PENDING_FAQ)})
    out: dict[int, list] = {}
    for r in rows:
        out.setdefault(int(r["source_document_id"]), []).append(
            {"faq_id": int(r["id"]), "display_seq": r["display_seq"],
             "question": r["question"]})
    return out


def list_warnings(conn: Any, tenant_id: str, today: date, *, kinds: tuple[str, ...] = (),
                  departments: frozenset[str] | None = None,
                  include_unowned: bool = True,
                  known_audience: frozenset[tuple[str, str]] | None = None,
                  ) -> dict[str, list[dict[str, Any]]]:
    """``{kind: [item, …]}`` for ``kinds`` (all when empty). ``departments`` = the
    caller's departments (``None`` = all); rows of categories without an owner
    department are kept only when ``include_unowned``. ``known_audience`` = the identity
    directory's ``(kind, value)`` pairs; ``None`` ⇒ ``audience_unmatched`` is skipped
    (absent from the result). Read-only."""
    unknown = set(kinds) - set(WARNING_KINDS)
    if unknown:
        raise ValueError(f"unknown warning kind(s): {sorted(unknown)}")
    params = _params(tenant_id, today)
    out: dict[str, list[dict[str, Any]]] = {}
    for kind in kinds or WARNING_KINDS:
        if kind == WARN_AUDIENCE_UNMATCHED and known_audience is None:
            continue
        rows = _visible(_rows(conn, _LIST_SQL[kind], params), departments, include_unowned)
        if kind == WARN_EXPIRING:
            notice = _setting_cache(conn, tenant_id, SETTING_EXPIRY_NOTICE)
            rows = [r for r in rows
                    if (r["since"] - today).days <= notice(r["department_slug"])]
        elif kind == WARN_OCR_OVER_SLA:
            sla = _setting_cache(conn, tenant_id, SETTING_OCR_SLA)
            rows = [r for r in rows if business_days_between(
                _as_date(r["since"]), today) > sla(r["department_slug"])]
        elif kind == WARN_FAQ_OVER_SLA:
            rows = _faq_over_sla(rows, _setting_cache(conn, tenant_id, SETTING_FAQ_SLA), today)
        elif kind == WARN_AUDIENCE_UNMATCHED:
            rows = _audience_unmatched(rows, known_audience)
        elif kind == WARN_CUTOVER_OVERDUE:
            pending = _pending_faq(conn, tenant_id, [int(r["document_id"]) for r in rows])
            for r in rows:
                r["pending_faq"] = pending.get(int(r["document_id"]), [])
        out[kind] = [{"kind": kind, **_jsonable(r)} for r in rows]
    return out


def _audience_unmatched(rows: list[dict[str, Any]],
                        known: frozenset[tuple[str, str]]) -> list[dict[str, Any]]:
    """Per-audience-entry rows → one item per document with at least one entry the
    directory does not know (``unmatched`` = those entries)."""
    from .kb_audience_directory import unmatched

    docs: dict[int, dict[str, Any]] = {}
    for r in rows:
        bad = unmatched([(r["aud_kind"], r["aud_value"])], known)
        if bad:
            item = docs.setdefault(int(r["document_id"]), {
                **{k: r[k] for k in ("document_id", "display_code", "title",
                                     "uploader_username", "category_id", "department_slug",
                                     "since")},
                "unmatched": []})
            item["unmatched"].extend(bad)
    return list(docs.values())


def _faq_over_sla(rows: list[dict[str, Any]], sla: Any, today: date) -> list[dict[str, Any]]:
    """Per-FAQ rows → one item per document holding its FAQ over the department's SLA
    (``since`` = the oldest; ``count``; ``faq`` = id / seq / question)."""
    docs: dict[int, dict[str, Any]] = {}
    for r in rows:
        waited = business_days_between(_as_date(r["since"]), today)
        sla_days = sla(r["department_slug"])
        if waited <= sla_days:
            continue
        item = docs.setdefault(int(r["document_id"]), {
            **{k: r[k] for k in ("document_id", "display_code", "title", "uploader_username",
                                 "category_id", "department_slug")},
            "since": r["since"], "sla": sla_days, "count": 0, "faq": []})
        item["since"] = min(item["since"], r["since"])
        item["count"] += 1
        item["faq"].append({"faq_id": int(r["faq_id"]), "display_seq": r["display_seq"],
                            "question": r["question"]})
    return list(docs.values())


def counts(conn: Any, tenant_id: str, today: date, *,
           departments: frozenset[str] | None = None, include_unowned: bool = True,
           known_audience: frozenset[tuple[str, str]] | None = None) -> dict[str, int]:
    lists = list_warnings(conn, tenant_id, today, departments=departments,
                          include_unowned=include_unowned, known_audience=known_audience)
    return {kind: len(items) for kind, items in lists.items()}


def _as_date(value: Any) -> date:
    return value.date() if isinstance(value, datetime) else value


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v)
            for k, v in row.items()}


def tenants(conn: Any) -> list[str]:
    """Tenants that own at least one lifecycle document (the daily job's work list)."""
    rows = _rows(conn,
                 "SELECT DISTINCT col.tenant_id FROM kb_document d JOIN kb_collection col "
                 "ON col.id = d.collection_id WHERE d.lifecycle_status IS NOT NULL "
                 "AND col.tenant_id IS NOT NULL ORDER BY 1", {})
    return [str(r["tenant_id"]) for r in rows]


__all__ = [
    "SETTING_EXPIRY_NOTICE", "SETTING_FAQ_SLA", "SETTING_OCR_SLA", "SETTING_TIMEZONE",
    "WARNING_KINDS", "WARN_AUDIENCE_UNMATCHED", "WARN_CUTOVER_OVERDUE", "WARN_FAQ_OVER_SLA",
    "business_today", "WARN_EMPTY_NOT_SERVING", "WARN_EMPTY_SERVING", "WARN_EXPIRING",
    "WARN_OCR_OVER_SLA", "business_days_between", "counts", "lifecycle_setting", "list_warnings",
    "on_serving_state", "scan_empty_faq", "tenants",
]
