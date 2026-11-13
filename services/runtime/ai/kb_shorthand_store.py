"""Persistence for ``kb_shorthand`` — the KB dictionary (ADR-0078 amended by ADR-0098).

ONE DOOR to the table. Every way in — the form, the file import, the AI suggestions,
"tìm từ mới" — goes through this module and :mod:`kb_synonym_sets` (the synonym-SET half
of the same door, split for the 500-LOC budget), so the v2 rules live in one place:

1. **an abbreviation is 1-1** — a term has at most one row per tenant (the unique key
   ``(coalesce(tenant_id,''), term)``); a second meaning is 409 ``TERM_EXISTS``, a
   change of meaning is an edit of the row (audited);
2. **a synonym set is 2–10 equal terms** (:mod:`kb_synonym_sets`);
3. **a term belongs to at most one set** — 409 ``SYNONYM_TERM_TAKEN``, never a merge;
4. **shared entries are read-only** — ``tenant_id IS NULL`` rows (the seed) are never
   written through the API, and a tenant may not create a row whose term is an ACTIVE
   shared term or a member of an active shared set (409 ``SHARED_ENTRY_READONLY``; the
   AD-5 override of ADR-0078 is gone);
5. **a rejected ("Đã bỏ") row is reused**, never duplicated (the key forbids it anyway);
6. **an active row has a meaning** — 422 ``EXPANSION_REQUIRED`` here, the DB CHECK
   ``kb_shorthand_active_expansion_chk`` as the last net;
7. **machines only propose** — :func:`propose_rows` writes ``proposed`` and never over an
   existing row.

Every write is audited in the SAME transaction (``audit_events``: actor, time, before /
after). Statements are parameterized and tenant-scoped; the dictionary cache is
invalidated AFTER the commit. Who may call which write is :mod:`knowledge.dictionary_access`.
"""
from __future__ import annotations

import logging
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Sequence

# Vocabulary owned by the schema that enforces it (``migrations/kb_shorthand``) and
# re-exported so ``kb_shorthand_store.*`` stays the one import surface.
from services.runtime.migrations.kb_shorthand import (
    DEFAULT_KIND,
    KIND_ABBREVIATION,
    KIND_SYNONYM,
    KINDS,
    SOURCES,
    STATUSES,
)

logger = logging.getLogger("agentos.runtime.ai.kb_shorthand_store")

STATUS_ACTIVE, STATUS_PROPOSED, STATUS_REJECTED = "active", "proposed", "rejected"
if set(STATUSES) != {STATUS_ACTIVE, STATUS_PROPOSED, STATUS_REJECTED}:
    raise RuntimeError(f"kb_shorthand.status drifted: {STATUSES}")

#: Longest term / meaning a write accepts (the API body caps are the same numbers).
MAX_TERM_CHARS = 64
MAX_EXPANSION_CHARS = 200

#: Redacted example question kept with a proposal (``kb_unanswered.question_redacted``
#: is already redacted, ADR-0050 §5).
NOTE_CHARS = 300
#: Admin list page size + hard ceiling (bounded admin pagination, ADR-0007).
LIST_LIMIT = 200
MAX_LIST_LIMIT = 500

#: The row's version for optimistic concurrency (spec v2 API ``row_version``): the
#: microsecond epoch of ``updated_at``; every write stamps ``clock_timestamp()``.
_VERSION = "(extract(epoch FROM updated_at) * 1000000)::bigint AS row_version"
_COLUMNS = ("id", "tenant_id", "term", "expansion", "kind", "status", "source", "note",
            "created_by", "source_document_id", "group_id", "created_at", "updated_at")
_SELECT = ", ".join(_COLUMNS) + ", " + _VERSION
#: The write timestamp (monotonic across transactions, unlike ``NOW()``).
STAMP = "clock_timestamp()"

#: ``audit_events.event_type`` of every dictionary write (BR-14).
AUDIT_WRITE = "kb.shorthand.write"
AUDIT_REVIEW = "kb.shorthand.review"
#: Terms listed in one audit payload; a bigger batch records the count.
AUDIT_MAX_TERMS = 200

# ── rule errors (one envelope for every way in) ──────────────────────────────

CODE_TERM_EXISTS = "TERM_EXISTS"
CODE_SHARED_READONLY = "SHARED_ENTRY_READONLY"
CODE_TERM_TAKEN = "SYNONYM_TERM_TAKEN"
CODE_SET_SIZE = "SYNONYM_SET_SIZE"
CODE_EXPANSION_REQUIRED = "EXPANSION_REQUIRED"
CODE_STALE = "STALE_VERSION"
CODE_INVALID_TRANSITION = "INVALID_TRANSITION"
_STATUS_OF = {CODE_TERM_EXISTS: 409, CODE_SHARED_READONLY: 409, CODE_TERM_TAKEN: 409,
              CODE_SET_SIZE: 422, CODE_EXPANSION_REQUIRED: 422, CODE_STALE: 409,
              CODE_INVALID_TRANSITION: 409}


class DictionaryRuleError(Exception):
    """A v2 dictionary rule refused the write. ``status`` (409 / 422) + ``code`` +
    ``extra`` (``term``, ``group_id`` …) are the HTTP envelope; nothing was written."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.status = _STATUS_OF[code]
        self.extra = {k: v for k, v in extra.items() if v is not None}

    def body(self) -> dict[str, Any]:
        return {"error": self.code, "message_vi": str(self), **self.extra}


def norm_term(text: Any) -> str:
    """The stored form of a term: trimmed, single-spaced, lower-case. Too long ⇒
    ``ValueError`` (a sentence in the dictionary would widen every question)."""
    term = " ".join(str(text or "").split()).lower()
    if len(term) > MAX_TERM_CHARS:
        raise ValueError(f"từ dài quá {MAX_TERM_CHARS} ký tự: {term[:20]!r}…")
    return term


def connection() -> AbstractContextManager[Any]:
    """A pooled ``dict_row`` connection for a caller that has none (the KB cascade
    normalises inside ``KbTurn.__post_init__``). A non-Postgres DSN raises so the
    caller degrades to the in-code dictionary instead of silently reading nothing."""
    from services.api.config import get_db_url
    from services.runtime._store_base import is_postgres_dsn
    from services.runtime.db_pool import pooled_connection

    dsn = get_db_url()
    if not is_postgres_dsn(dsn):
        raise RuntimeError(f"kb_shorthand needs a postgresql:// DSN, got {dsn!r}")
    return pooled_connection(dsn)


def _clamp(limit: Any) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return LIST_LIMIT
    return max(1, min(value, MAX_LIST_LIMIT))


def invalidate() -> None:
    """Drop the cached dictionary AFTER a committed write (best-effort)."""
    from .kb_query_norm import invalidate_cache

    invalidate_cache()


def audit(cur: Any, tenant_id: str, actor: str, event_type: str,
          payload: dict[str, Any]) -> None:
    """One ``audit_events`` row in the caller's transaction."""
    from psycopg.types.json import Jsonb
    from services.runtime.tenant_stamp import HO_TENANT  # TD-1207: never tenant ''
    cur.execute(
        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, "
        "created_at, tenant_id) VALUES (NULL, %s, %s, %s, NOW(), %s)",
        (actor or "system", event_type, Jsonb(payload), tenant_id or HO_TENANT),
    )


def snapshot(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """The audited value of a row (before / after)."""
    if not row:
        return None
    return {k: row.get(k) for k in ("id", "term", "expansion", "kind", "status",
                                    "group_id")}


# ── reads ────────────────────────────────────────────────────────────────────


def active_rows(conn: Any, tenant_id: str | None) -> list[dict[str, Any]]:
    """ACTIVE rows visible to ``tenant_id`` (shared first, tenant rows last) — the read
    behind ``kb_query_norm``. ``kind`` decides replace vs widen; a synonym row's
    ``expansion`` is an edge inside its set, so the closure of the edges is the set."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT tenant_id, term, expansion, kind FROM kb_shorthand "
            "WHERE status = 'active' AND (tenant_id IS NULL OR tenant_id = %s) "
            "ORDER BY (tenant_id IS NULL) DESC, term",
            (tenant_id,),
        )
        return [dict(r) for r in cur.fetchall()]


def list_shorthand(
    conn: Any, tenant_id: str, *, status: str | None = None, kind: str | None = None,
    limit: int = LIST_LIMIT,
) -> list[dict[str, Any]]:
    """Rows visible to ``tenant_id`` (shared + own) for the admin screen, by term."""
    clauses = ""
    params: list[Any] = [tenant_id]
    if status:
        clauses += " AND status = %s"
        params.append(status)
    if kind:
        clauses += " AND kind = %s"
        params.append(kind)
    params.append(_clamp(limit))
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SELECT} FROM kb_shorthand "
            f"WHERE (tenant_id IS NULL OR tenant_id = %s){clauses} "
            "ORDER BY term, (tenant_id IS NULL) DESC LIMIT %s",
            tuple(params),
        )
        return [dict(r) for r in cur.fetchall()]


def get_shorthand(conn: Any, tenant_id: str, row_id: int) -> dict[str, Any] | None:
    """One row visible to ``tenant_id`` (shared or own), or ``None``."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SELECT} FROM kb_shorthand "
            "WHERE id = %s AND (tenant_id IS NULL OR tenant_id = %s)",
            (int(row_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


@dataclass
class Holder:
    """Who holds a term in a tenant: ``shared`` (an active shared term or a member of an
    active shared set), the tenant's own ``row``, and ``edge_group`` — the set of an
    own non-rejected synonym row whose EDGE names the term without a row of its own (a
    pre-v2 pair), so even that term is "in a set"."""

    term: str
    shared: bool = False
    row: dict[str, Any] | None = None
    edge_group: int | None = None


def holders(cur: Any, tenant_id: str, terms: Sequence[str]) -> dict[str, Holder]:
    """:class:`Holder` per normalised term — ONE read for every rule of a write."""
    wanted = sorted({t for t in (norm_term(x) for x in terms) if t})
    out = {t: Holder(t) for t in wanted}
    if not wanted:
        return out
    cur.execute(
        f"SELECT {_SELECT}, lower(btrim(expansion)) AS edge FROM kb_shorthand "
        "WHERE (tenant_id IS NULL AND status = 'active' AND (term = ANY(%(t)s) OR "
        "       (kind = 'synonym' AND lower(btrim(expansion)) = ANY(%(t)s)))) "
        "   OR (tenant_id = %(tenant)s AND (term = ANY(%(t)s) OR (kind = 'synonym' "
        "       AND status <> 'rejected' AND lower(btrim(expansion)) = ANY(%(t)s))))",
        {"t": wanted, "tenant": tenant_id},
    )
    for raw in cur.fetchall():
        row = dict(raw)
        edge = str(row.pop("edge") or "")
        if row["tenant_id"] is None:
            for key in (row["term"], edge):
                if key in out:
                    out[key].shared = True
            continue
        if row["term"] in out:
            out[row["term"]].row = row
        if edge in out and edge != row["term"]:
            out[edge].edge_group = int(row["group_id"] or row["id"])
    return out


def refuse_held(holder: Holder, *, own_group: int | None = None) -> None:
    """Raise the rule a held term breaks for a NEW use (a rejected own row is free:
    it will be reused). ``own_group`` = the set being edited (its members are free)."""
    t = holder.term
    if holder.shared:
        raise DictionaryRuleError(
            CODE_SHARED_READONLY,
            f"“{t}” là mục dùng chung (chỉ đọc) — không tạo, sửa hay ghi đè được.", term=t)
    row = holder.row
    if row is not None and row["status"] != STATUS_REJECTED:
        group = int(row["group_id"] or row["id"]) if row["kind"] == KIND_SYNONYM else None
        if group is not None and group == own_group:
            return
        if group is not None:
            raise DictionaryRuleError(
                CODE_TERM_TAKEN, f"“{t}” đã thuộc một bộ đồng nghĩa — sửa bộ đang có.",
                term=t, group_id=group)
        raise DictionaryRuleError(
            CODE_TERM_EXISTS, f"“{t}” đã có nghĩa trong từ điển — sửa dòng đang có.",
            term=t, id=int(row["id"]))
    if holder.edge_group is not None and holder.edge_group != own_group and row is None:
        raise DictionaryRuleError(
            CODE_TERM_TAKEN, f"“{t}” đã thuộc một bộ đồng nghĩa — sửa bộ đang có.",
            term=t, group_id=holder.edge_group)


# ── single-row writes (abbreviations, proposals) ─────────────────────────────


def _need_meaning(status: str, expansion: str, term: str) -> None:
    if status == STATUS_ACTIVE and not expansion.strip():
        raise DictionaryRuleError(
            CODE_EXPANSION_REQUIRED,
            f"“{term}” chưa có nghĩa — điền nghĩa trước khi đưa vào Đang dùng.", term=term)


def put_abbreviation(
    cur: Any, tenant_id: str, *, term: str, expansion: str, status: str, actor: str,
    source: str = "admin", note: str = "", overwrite: bool = False,
) -> dict[str, Any]:
    """Create (or reuse a rejected row for) ONE abbreviation in the caller's transaction.

    ``overwrite=True`` is the import's Ghi đè: an own abbreviation changes meaning in
    place (status kept). Otherwise an existing own term is 409 (1-1)."""
    t, meaning = norm_term(term), " ".join(str(expansion or "").split())
    if not t:
        raise ValueError("term không được rỗng")
    if len(meaning) > MAX_EXPANSION_CHARS:
        raise ValueError(f"nghĩa dài quá {MAX_EXPANSION_CHARS} ký tự")
    if status not in STATUSES or source not in SOURCES:
        raise ValueError(f"status/source không hợp lệ: {status!r}/{source!r}")
    _need_meaning(status, meaning, t)
    holder = holders(cur, tenant_id, [t])[t]
    row = holder.row
    if overwrite and row is not None and row["kind"] == KIND_ABBREVIATION \
            and row["status"] != STATUS_REJECTED and not holder.shared:
        _need_meaning(str(row["status"]), meaning, t)
        cur.execute(f"UPDATE kb_shorthand SET expansion = %s, updated_at = {STAMP} "
                    f"WHERE id = %s RETURNING {_SELECT}", (meaning, int(row["id"])))
        after = dict(cur.fetchone())
        audit(cur, tenant_id, actor, AUDIT_WRITE, {"action": "overwrite",
              "before": snapshot(row), "after": snapshot(after)})
        return after
    refuse_held(holder)
    if row is not None:   # a rejected own row: reuse it (ADR-0098 §1, D-19)
        cur.execute(
            "UPDATE kb_shorthand SET expansion = %s, kind = %s, status = %s, source = %s, "
            f"note = %s, created_by = %s, group_id = NULL, updated_at = {STAMP} "
            f"WHERE id = %s RETURNING {_SELECT}",
            (meaning, KIND_ABBREVIATION, status, source, note[:NOTE_CHARS], actor,
             int(row["id"])))
        action = "reuse"
    else:
        cur.execute(
            "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, source, "
            "note, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            f"ON CONFLICT (coalesce(tenant_id, ''), term) DO NOTHING RETURNING {_SELECT}",
            (tenant_id, t, meaning, KIND_ABBREVIATION, status, source, note[:NOTE_CHARS],
             actor))
        action = "create"
    landed = cur.fetchone()
    if landed is None:   # lost a race to another writer of the same term
        raise DictionaryRuleError(CODE_TERM_EXISTS, f"“{t}” vừa được thêm.", term=t)
    after = dict(landed)
    audit(cur, tenant_id, actor, AUDIT_WRITE, {"action": action, "source": source,
          "before": snapshot(row), "after": snapshot(after)})
    return after


def create_shorthand(
    conn: Any, tenant_id: str, *, term: str, expansion: str, status: str = STATUS_ACTIVE,
    created_by: str = "", source: str = "admin", note: str = "",
) -> dict[str, Any]:
    """ONE abbreviation through the rules (form). Commits + invalidates."""
    with conn.cursor() as cur:
        row = put_abbreviation(cur, tenant_id, term=term, expansion=expansion,
                               status=status, actor=created_by, source=source, note=note)
    conn.commit()
    if row["status"] == STATUS_ACTIVE:
        invalidate()
    return row


def update_shorthand(
    conn: Any, tenant_id: str, row_id: int, *, status: str | None = None,
    expansion: str | None = None, kind: str | None = None, actor: str = "",
) -> dict[str, Any] | None:
    """Review / edit ONE own row (approve, reject, reuse, fix the meaning, re-kind).

    ``None`` when no OWN row matched (absent, or shared ⇒ read-only). A member of a
    synonym set is decided as part of its set (:mod:`kb_synonym_sets`); re-kinding a
    row INTO a synonym is refused — a synonym is a set, created as one."""
    from . import kb_synonym_sets as sets

    if status is not None and status not in STATUSES:
        raise ValueError(f"status phải thuộc {STATUSES}, nhận {status!r}")
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind phải thuộc {KINDS}, nhận {kind!r}")
    if status is None and expansion is None and kind is None:
        raise ValueError("cần ít nhất một trong: status, expansion, kind")
    stored = get_shorthand(conn, tenant_id, row_id)
    if stored is None or stored["tenant_id"] is None:
        return None
    if stored["kind"] == KIND_SYNONYM and sets.is_member(conn, tenant_id, stored):
        if expansion is not None or (kind is not None and kind != KIND_SYNONYM):
            raise ValueError("thành viên của bộ đồng nghĩa: sửa cả bộ qua "
                             "PUT /kb/shorthand/synonym-sets/{group_id}")
        if status is None:
            raise ValueError("cần status")
        return sets.decide_member(conn, tenant_id, stored, status=status, actor=actor)
    if kind == KIND_SYNONYM and stored["kind"] != KIND_SYNONYM:
        raise ValueError("bộ đồng nghĩa tạo bằng POST /kb/shorthand/synonym-sets")
    final_status = status or str(stored["status"])
    final_meaning = (" ".join(expansion.split()) if expansion is not None
                     else str(stored["expansion"] or ""))
    _need_meaning(final_status, final_meaning, str(stored["term"]))
    with conn.cursor() as cur:
        if final_status != STATUS_REJECTED and stored["status"] == STATUS_REJECTED or (
                final_status == STATUS_ACTIVE and stored["status"] != STATUS_ACTIVE):
            holder = holders(cur, tenant_id, [stored["term"]])[str(stored["term"])]
            holder.row = None    # the row itself is the one being decided
            refuse_held(holder, own_group=int(stored["group_id"] or stored["id"]))
        cur.execute(
            "UPDATE kb_shorthand SET status = %s, expansion = %s, kind = %s, "
            "group_id = CASE WHEN %s = 'synonym' THEN group_id END, "
            f"updated_at = {STAMP} WHERE id = %s AND tenant_id = %s RETURNING {_SELECT}",
            (final_status, final_meaning, kind or stored["kind"], kind or stored["kind"],
             int(row_id), tenant_id))
        row = dict(cur.fetchone())
        audit(cur, tenant_id, actor, AUDIT_REVIEW, {
            "action": "review", "before": snapshot(stored), "after": snapshot(row)})
    conn.commit()
    invalidate()
    return row


def propose_rows(
    conn: Any, tenant_id: str, rows: Sequence[Any], *, source: str, created_by: str = "",
    kind: str = DEFAULT_KIND, source_document_id: int | None = None,
) -> list[dict[str, Any]]:
    """Machine PROPOSALS (``status='proposed'``) in ONE transaction — "tìm từ mới".

    Never touches an existing row (``ON CONFLICT DO NOTHING``: a human decision — an
    active meaning or a rejection — sticks) and skips a term held by a shared entry
    (ADR-0098 §4). Returns the rows that LANDED, so a re-run proposes only what is new."""
    if source not in SOURCES or kind not in KINDS:
        raise ValueError(f"source/kind không hợp lệ: {source!r}/{kind!r}")
    prepared = []
    for item in rows:
        data = dict(item or {})
        term = norm_term(data.get("term"))
        if not term:
            raise ValueError("term không được rỗng")
        prepared.append((term, " ".join(str(data.get("expansion") or "").split()),
                         str(data.get("note") or "")[:NOTE_CHARS]))
    landed: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        held = holders(cur, tenant_id, [p[0] for p in prepared])
        for term, expansion, note in prepared:
            if held[term].shared or held[term].edge_group is not None:
                continue
            cur.execute(
                "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, "
                "source, note, created_by, source_document_id) "
                "VALUES (%s, %s, %s, %s, 'proposed', %s, %s, %s, %s) "
                f"ON CONFLICT (coalesce(tenant_id, ''), term) DO NOTHING RETURNING {_SELECT}",
                (tenant_id, term, expansion, kind, source, note, created_by,
                 source_document_id))
            row = cur.fetchone()
            if row is not None:
                landed.append(dict(row))
        if landed:
            audit(cur, tenant_id, created_by, AUDIT_WRITE, {
                "action": "propose", "source": source, "count": len(landed),
                "terms": [str(r["term"]) for r in landed][:AUDIT_MAX_TERMS]})
    conn.commit()
    return landed


__all__ = [
    "AUDIT_MAX_TERMS", "AUDIT_REVIEW", "AUDIT_WRITE", "CODE_EXPANSION_REQUIRED",
    "CODE_INVALID_TRANSITION", "CODE_SET_SIZE", "CODE_SHARED_READONLY", "CODE_STALE",
    "CODE_TERM_EXISTS", "CODE_TERM_TAKEN", "DEFAULT_KIND", "DictionaryRuleError", "Holder",
    "KINDS", "KIND_ABBREVIATION", "KIND_SYNONYM", "LIST_LIMIT", "MAX_EXPANSION_CHARS",
    "MAX_LIST_LIMIT", "MAX_TERM_CHARS",
    "NOTE_CHARS", "SOURCES", "STAMP", "STATUSES", "STATUS_ACTIVE", "STATUS_PROPOSED",
    "STATUS_REJECTED", "active_rows", "audit", "connection", "create_shorthand",
    "get_shorthand", "holders", "invalidate", "list_shorthand", "norm_term",
    "propose_rows", "put_abbreviation", "refuse_held", "snapshot", "update_shorthand",
]
