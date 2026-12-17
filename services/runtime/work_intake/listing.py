"""Read side of ``work_intake*`` — serializers, "Việc của tôi", the manage queue and the
export read (spec work-intake R-7, R-13, T-9; mirrors ``feedback/listing.py``).

Split from :mod:`.store` (500-LOC budget); ``store`` re-exports the public names. The ONE
filter rule (:func:`filters`) serves the manage queue AND the export, so the file the
team downloads always matches the queue it filtered. Every value is a bound parameter;
vocabularies are checked first (a bad value is a 422 naming the field, never a
Postgres 500). Serialization matches ``contracts/openapi/agentos-core.yaml``
(``WorkIntake`` · ``WorkIntakeSummary`` · ``WorkIntakeEvent`` · ``WorkIntakeAttachment``),
all ``additionalProperties: false``.
"""
from __future__ import annotations

import base64
import json
import re
from datetime import datetime
from typing import Any

from . import LANES, STATUSES, WORKPLACE_MODES, WorkIntakeValidationError, workplace_options_for
from . import story as _story

MAX_LIMIT = 200
DEFAULT_LIMIT = 50
#: ``dup`` filter values: a level of an ``ok`` check, or ``unavailable``.
DUP_FILTERS = ("none", "possible", "strong", "unavailable")
MAX_QUERY = 200
#: A tenant slug (``workplace_chain`` filter): the shape is checked, the value is not.
_CHAIN_RE = re.compile(r"[a-z0-9_-]{1,64}")

#: Columns of contract ``WorkIntake`` (the row without story / questions).
INTAKE_COLUMNS = ("intake_id", "code", "tenant_id", "submitter_sub", "workplace_mode",
                  "workplace_chain", "workplace_chain_name", "title", "status", "lane", "assignee_sub", "teacher_sub", "pic_sub",
                  "duplicate_of", "teach_session_id", "workflow_id", "revision",
                  "submitted_at", "created_at", "updated_at")
_TIMES = ("submitted_at", "created_at", "updated_at")
_SUMMARY_SQL = ("SELECT wi.intake_id, wi.code, wi.tenant_id, wi.submitter_sub, "
                "wi.workplace_mode, COALESCE(wi.workplace_chain, wi.tenant_id) AS workplace_chain, "
                "wc.display_name AS workplace_chain_name, wi.title, wi.status, wi.lane, wi.assignee_sub, wi.story, "
                "wi.duplicate_check, wi.submitted_at, wi.created_at, wi.updated_at, "
                "{tenant_name} AS tenant_name FROM work_intake wi "
                "LEFT JOIN tenants wc ON wc.slug = COALESCE(wi.workplace_chain, wi.tenant_id) "
                "{join} ")


def iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def as_json(value: Any, default: Any) -> Any:
    """A JSONB column as Python (psycopg parses JSONB; text is decoded)."""
    if isinstance(value, str):
        value = json.loads(value or "null")
    return default if value is None else value


def require_enum(field: str, value: str | None, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise WorkIntakeValidationError(f"{field} không hợp lệ: {value!r} (cho phép: {allowed})")
    return value


def serialize(row: Any) -> dict:
    """A ``work_intake`` row → contract ``WorkIntake`` (exact key set)."""
    data = dict(row)
    data["workplace_chain"] = _story.chain_of(data)  # NULL (rows before #3322) = own tenant
    return {c: (iso(data.get(c)) if c in _TIMES else data.get(c)) for c in INTAKE_COLUMNS}


def serialize_summary(row: Any) -> dict:
    """A list row → contract ``WorkIntakeSummary`` (hours computed, never stored)."""
    data = dict(row)
    check = as_json(data.get("duplicate_check"), None) or {}
    return {
        "intake_id": data["intake_id"], "code": data.get("code"),
        "tenant_id": data["tenant_id"], "tenant_name": data.get("tenant_name"),
        "submitter_sub": data["submitter_sub"], "workplace_mode": data["workplace_mode"],
        "workplace_chain": data["workplace_chain"],
        "workplace_chain_name": data.get("workplace_chain_name"),
        "title": data["title"], "status": data["status"], "lane": data.get("lane"),
        "assignee_sub": data.get("assignee_sub"),
        "duplicate_level": check.get("level"), "duplicate_status": check.get("status"),
        "hours_per_month": _story.hours_per_month(as_json(data.get("story"), {})),
        **{c: iso(data.get(c)) for c in _TIMES},
    }


def serialize_event(row: Any) -> dict:
    """Contract ``WorkIntakeEvent``; ``actor_sub`` is not exposed."""
    data = dict(row)
    return {"event_id": data["event_id"], "intake_id": data["intake_id"],
            "actor_kind": data["actor_kind"], "kind": data["kind"],
            "from_status": data.get("from_status"), "to_status": data.get("to_status"),
            "body": data.get("body"), "payload": as_json(data.get("payload"), {}),
            "created_at": iso(data["created_at"])}


def serialize_attachment(row: Any) -> dict:
    """Contract ``WorkIntakeAttachment`` (no object key — downloads go through the API)."""
    data = dict(row)
    return {"attachment_id": data["attachment_id"], "intake_id": data["intake_id"],
            "event_id": data.get("event_id"), "step_key": data.get("step_key"),
            "role": data["role"], "file_name": data["file_name"],
            "content_type": data["content_type"], "size_bytes": int(data["size_bytes"]),
            "sha256": data["sha256"], "source_link": data.get("source_link"),
            "created_at": iso(data["created_at"])}


# ── keyset cursor ────────────────────────────────────────────────────────────

def encode_cursor(sort_value: Any, intake_id: str) -> str:
    raw = f"{iso(sort_value)}|{intake_id}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Inverse of :func:`encode_cursor`; any malformed value is ONE 422."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        sort_value, intake_id = raw.rsplit("|", 1)
        datetime.fromisoformat(sort_value)  # a garbage sort value is this 422, not a PG 500
    except Exception as exc:  # noqa: BLE001 — every malformed cursor is the same 422
        raise WorkIntakeValidationError("cursor không hợp lệ") from exc
    if not intake_id.startswith("wi_"):
        raise WorkIntakeValidationError("cursor không hợp lệ")
    return sort_value, intake_id


def _page(store, where: str, params: list, sort: str, cursor: str | None, limit: int,
          *, with_tenant: bool) -> tuple[list[dict], str | None, bool]:
    limit = max(1, min(int(limit), MAX_LIMIT))
    if cursor:
        value, last_id = decode_cursor(cursor)
        where += f" AND (wi.{sort}, wi.intake_id) < (%s::timestamptz, %s)"
        params = [*params, value, last_id]
    sql = _SUMMARY_SQL.format(
        tenant_name="t.display_name" if with_tenant else "NULL::text",
        join="LEFT JOIN tenants t ON t.slug = wi.tenant_id" if with_tenant else "")
    with store._conn() as c:
        rows = store._fetchall(
            c, sql + f"WHERE {where} ORDER BY wi.{sort} DESC, wi.intake_id DESC LIMIT %s",
            tuple([*params, limit + 1]))
    page = [dict(r) for r in rows]
    has_more = len(page) > limit
    page = page[:limit]
    nxt = encode_cursor(page[-1][sort], page[-1]["intake_id"]) if has_more and page else None
    return [serialize_summary(r) for r in page], nxt, has_more


def list_mine(store, tenant_id: str, submitter_sub: str, *, status: str | None = None,
              cursor: str | None = None, limit: int = DEFAULT_LIMIT
              ) -> tuple[list[dict], str | None, bool]:
    """The caller's own tickets (drafts included), most recently updated first."""
    where, params = "wi.tenant_id = %s AND wi.submitter_sub = %s", [tenant_id, submitter_sub]
    if status is not None:
        where += " AND wi.status = %s"
        params.append(require_enum("status", status, STATUSES))
    return _page(store, where, params, "updated_at", cursor, limit, with_tenant=False)


def team_scope(viewer) -> tuple[str, list]:
    """THE team read scope (D44), ONE expression for ``store._load`` and :func:`filters`:
    ``("", [])`` = no limit (internal read, or ``view_all``); otherwise the viewer's own
    tickets (submitter / teacher / PIC, same tenant) OR a ticket of the viewer's tenant
    whose ``submitter_domains`` meets the domains the viewer LEADS. An empty
    ``submitter_domains`` (old row, no domain) never meets anything — only ``view_all``."""
    if viewer is None or viewer.view_all:
        return "", []
    return ("(wi.tenant_id = %s AND (%s IN (wi.submitter_sub, wi.teacher_sub, wi.pic_sub)"
            " OR wi.submitter_domains && %s::text[]))",
            [viewer.tenant_id, viewer.sub, sorted(viewer.lead_domains)])


def filters(*, viewer=None, status: str | None = None, lane: str | None = None,
            tenant_id: str | None = None, workplace_mode: str | None = None,
            workplace_chain: str | None = None,
            assignee: str | None = None, dup: str | None = None, q: str | None = None
            ) -> tuple[str, list]:
    """THE manage filter (queue + export): submitted tickets only (a draft never sent
    has no code and is not the team's), the viewer's :func:`team_scope`, then each given
    filter. ``(where, params)``."""
    where, params = "wi.submitted_at IS NOT NULL", []
    scope, scope_params = team_scope(viewer)
    if scope:
        where += f" AND {scope}"
        params += scope_params
    for column, value, allowed in (("status", status, STATUSES), ("lane", lane, LANES),
                                   ("workplace_mode", workplace_mode, WORKPLACE_MODES)):
        if value is not None:
            where += f" AND wi.{column} = %s"
            params.append(require_enum(column, value, allowed))
    if tenant_id:
        where += " AND wi.tenant_id = %s"
        params.append(tenant_id)
    if workplace_chain is not None:
        if not _CHAIN_RE.fullmatch(workplace_chain):
            raise WorkIntakeValidationError(f"workplace_chain không hợp lệ: {workplace_chain!r}")
        where += " AND COALESCE(wi.workplace_chain, wi.tenant_id) = %s"
        params.append(workplace_chain)
    if assignee:
        where += " AND wi.assignee_sub = %s"
        params.append(assignee)
    if dup is not None:
        require_enum("dup", dup, DUP_FILTERS)
        if dup == "unavailable":
            where += " AND wi.duplicate_check->>'status' = 'unavailable'"
        else:
            where += (" AND wi.duplicate_check->>'status' = 'ok'"
                      " AND wi.duplicate_check->>'level' = %s")
            params.append(dup)
    if q is not None and q.strip():
        if len(q) > MAX_QUERY:
            raise WorkIntakeValidationError(f"q dài quá {MAX_QUERY} ký tự")
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where += " AND (wi.code ILIKE %s OR wi.title ILIKE %s)"
        params += [like, like]
    return where, params


def list_manage(store, *, cursor: str | None = None, limit: int = DEFAULT_LIMIT,
                **filter_args: Any) -> tuple[list[dict], str | None, bool]:
    """The submitted tickets the viewer's :func:`team_scope` admits, newest submit first."""
    where, params = filters(**filter_args)
    return _page(store, where, params, "submitted_at", cursor, limit, with_tenant=True)


def export_rows(store, *, max_rows: int, **filter_args: Any) -> list[dict]:
    """Up to ``max_rows + 1`` full rows of :func:`filters` (newest submit first) with
    ``tenant_name`` — the caller tells "over the cap" from the extra row."""
    where, params = filters(**filter_args)
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT wi.*, t.display_name AS tenant_name, wc.display_name AS workplace_chain_name, "
               "(SELECT count(*) FROM work_intake_attachments a WHERE a.intake_id = wi.intake_id"
               " AND a.status = 'expired') AS expired_attachments FROM work_intake wi "
               "LEFT JOIN tenants t ON t.slug = wi.tenant_id "
               "LEFT JOIN tenants wc ON wc.slug = COALESCE(wi.workplace_chain, wi.tenant_id) "
               f"WHERE {where} "
               "ORDER BY wi.submitted_at DESC, wi.intake_id DESC LIMIT %s",
            tuple([*params, int(max_rows) + 1]))
    return [dict(r) for r in rows]


def chain_names(store, slugs: list[str]) -> dict[str, str]:
    """``tenants.display_name`` of each chain slug (one query)."""
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT slug, display_name FROM tenants WHERE slug = ANY(%s)",
                               (sorted(set(slugs)),))
    return {dict(r)["slug"]: dict(r)["display_name"] for r in rows}


def workplace_settings(store, tenant_id: str | None) -> dict:
    """``WorkIntakeSettings.workplace_options`` (+ the compatible distinct ``workplace_modes``)
    of ``tenant_id``: ``chain_name`` is ``tenants.display_name`` (one query)."""
    options = workplace_options_for(tenant_id)
    names = chain_names(store, [ch for _, ch in options])
    return {"workplace_modes": list(dict.fromkeys(m for m, _ in options)),
            "workplace_options": [{"mode": m, "chain": ch, "chain_name": names.get(ch)}
                                  for m, ch in options]}


def count_rows(store, **filter_args: Any) -> int:
    """How many tickets match :func:`filters` — read only to NAME the total of an export
    over its cap."""
    where, params = filters(**filter_args)
    with store._conn() as c:
        row = store._fetchone(c, f"SELECT count(*) AS n FROM work_intake wi WHERE {where}",
                              tuple(params))
    return int(dict(row)["n"]) if row else 0


def attachments_of(store, intake_ids: list[str], *, status: str = "active") -> list[dict]:
    """Attachment rows (with ``object_key``) of these tickets, oldest first per ticket."""
    if not intake_ids:
        return []
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM work_intake_attachments WHERE intake_id = ANY(%s) "
               "AND status = %s ORDER BY intake_id, created_at, attachment_id",
            (list(intake_ids), status))
    return [dict(r) for r in rows]


__all__ = [
    "DEFAULT_LIMIT", "DUP_FILTERS", "INTAKE_COLUMNS", "MAX_LIMIT", "as_json",
    "attachments_of", "count_rows", "decode_cursor", "encode_cursor", "export_rows",
    "filters", "iso", "list_manage", "list_mine", "require_enum", "serialize",
    "serialize_attachment", "serialize_event", "serialize_summary", "team_scope",
]
