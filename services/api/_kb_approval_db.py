"""The DB layer behind ``GET/POST/PATCH /kb/approval/stages`` (R-13 (2)).

Same split as :mod:`_kb_categories_db` behind ``/kb/categories``: the route owns HTTP
(gate, bodies, status codes) and this module owns the SQL + the write-time refusals,
so ``routes_kb_approval`` stays inside its 400-LOC budget and the engine
(:mod:`services.runtime.knowledge.approval_chain`) keeps only what a VERDICT needs.

**The chain is configuration, and configuration is edited — not released.** Moving HR
from three levels to two, giving finance its own release step, or switching a step to
"must be a different person" are DATA edits on this surface. The column list comes
from the engine (:data:`approval_chain.STAGE_COLUMNS`) so the admin screen and the
resolver can never disagree about what a step IS.

Two rules this module will not bend:

* **A tenant admin only ever writes a row OWNED BY THAT TENANT.** The shared
  (``tenant_id IS NULL``) floor belongs to every unit and is seeded by the migration;
  overriding a shared step = ``POST`` the same ``stage_key`` for yourself, exactly as
  a shared category is re-worded by posting its slug.
* **There is no DELETE.** ``status='archived'`` is the soft-delete (rules §5.3):
  ``kb_gate_log`` rows and FAQ waiting at a step must keep naming a row that exists.
  Archiving a tenant row is also how a unit DROPS a shared step — the resolver reads
  both statuses for that purpose.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from services.runtime.knowledge import approval_chain as chain

logger = logging.getLogger("agentos.api.kb_approval_db")

#: ``stage_key`` travels on ``?stage=`` and in saved queue links ⇒ ASCII kebab-case
#: (rules §13.1): a Vietnamese label can never be pasted into the machine id.
_KEY_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
#: ``kb_approval_stage.role`` must be a role IDENTITY — the same shape the migration's
#: CHECK enforces (R-12), refused HERE so the admin gets a Vietnamese sentence instead
#: of a Postgres constraint name, and so a pasted display label can never create a
#: step nobody is able to decide.
_ROLE_RE = re.compile(chain.ROLE_ID_PATTERN)


def _one(conn: Any, tenant_id: str, stage_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {chain.STAGE_COLUMNS} {chain.STAGE_FROM} "
                    "WHERE s.id = %s AND (s.tenant_id IS NULL OR s.tenant_id = %s)",
                    (int(stage_id), tenant_id))
        row = cur.fetchone()
    return None if row is None else dict(row)


def get_stage(conn: Any, tenant_id: str, stage_id: int) -> dict[str, Any] | None:
    """One row VISIBLE to this tenant (its own or shared); ``None`` ⇒ 404."""
    return _one(conn, tenant_id, stage_id)


def list_stages(conn: Any, tenant_id: str, *,
                include_archived: bool = False) -> list[dict[str, Any]]:
    """Every configured row this tenant can see, in ``(category, ord)`` display order.

    The CONFIGURATION, not a resolved chain: the screen has to show the shared floor
    and the per-category rows side by side, because which steps exist and which of
    them a category actually gets is precisely what the admin is deciding.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {chain.STAGE_COLUMNS} {chain.STAGE_FROM} "
            "WHERE (s.tenant_id IS NULL OR s.tenant_id = %s) "
            "  AND (%s OR s.status = 'active') "
            "ORDER BY coalesce(cat.ord, -1), coalesce(s.category_id, 0), s.ord, s.id",
            (tenant_id, bool(include_archived)))
        return [dict(r) for r in cur.fetchall()]


def resolve_category(conn: Any, tenant_id: str, slug: str) -> int | None:
    """``kb_category.id`` for ``slug`` in this tenant's scope; ``""`` ⇒ ``None`` = the floor.

    A tenant override of a shared slug wins — the two-level rule the catalog itself
    uses — so a step pinned to ``finance-accounting`` follows the row that tenant's
    documents are actually filed under. An unknown slug is REFUSED: silently filing
    the step under "every category" would hand one department's content to a chain
    nobody chose for it.
    """
    text = str(slug or "").strip()
    if not text:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_category WHERE slug = %s "
                    "  AND (tenant_id IS NULL OR tenant_id = %s) "
                    "ORDER BY (tenant_id IS NULL), id LIMIT 1", (text, tenant_id))
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"Không tìm thấy danh mục “{text}” — hãy tạo danh mục ở tab "
                         "Danh mục trước khi gắn chuỗi duyệt cho nó.")
    return int(row["id"])


def _validate(*, stage_key: str = "", role: str = "", granularity: str = "",
              status: str = "", sod_mode: str = "", ord_: Any = None) -> None:
    """Refuse, in Vietnamese, exactly what the DB CHECKs refuse in Postgres prose.

    Same values and the SAME vocabularies (imported from the migrations that own the
    CHECKs, never re-spelled here) — what is added is a message the admin can act on.
    """
    if stage_key and not _KEY_RE.fullmatch(stage_key):
        raise ValueError("Mã bước phải là tiếng Anh, chữ thường, nối bằng dấu “-” "
                         "(ví dụ: lead-review) — mã này đi trên đường dẫn.")
    if role and not _ROLE_RE.fullmatch(role):
        raise ValueError(f"Vai “{role}” không phải một định danh vai (ví dụ: hr.lead) "
                         "— điền nhãn hiển thị vào đây sẽ tạo ra một bước KHÔNG AI "
                         "quyết được.")
    if granularity and granularity not in chain.STAGE_GRANULARITIES:
        raise ValueError(f"Mức duyệt chỉ nhận {sorted(chain.STAGE_GRANULARITIES)}.")
    if status and status not in chain.STAGE_STATUSES:
        raise ValueError(f"Trạng thái bước chỉ nhận {sorted(chain.STAGE_STATUSES)}.")
    if sod_mode and sod_mode not in chain.SOD_MODES:
        raise ValueError("Chế độ phân tách nhiệm vụ chỉ nhận "
                         f"{sorted(chain.SOD_MODES)}.")
    if ord_ is not None and int(ord_) <= 0:
        raise ValueError("Thứ tự bước phải là số nguyên dương (1, 2, 3…).")


def _ord_taken(ord_: Any, category_id: Any) -> ValueError:
    where = f"danh mục #{category_id}" if category_id else "chuỗi dùng chung"
    return ValueError(f"Thứ tự {ord_} đã có một bước khác dùng trong {where} — mỗi "
                      "bước một thứ tự, để “bước kế tiếp” không bao giờ là may rủi.")


def create_stage(conn: Any, tenant_id: str, *, stage_key: str, label: str, role: str,
                 granularity: str = chain.GRANULARITY_PER_QUESTION,
                 can_edit: bool = False, ord_: int = 10,
                 category_id: int | None = None, sod_mode: str = chain.SOD_OFF,
                 status: str = chain.STATUS_ACTIVE) -> dict[str, Any]:
    """Create — or re-configure — one step owned by THIS tenant.

    Re-posting an existing ``(category, stage_key)`` EDITS that row: the documented way
    to override a shared step for one unit, the same contract ``POST /kb/categories``
    has. The upsert infers the WIDENED key ``(tenant, category, stage_key)``, so this
    writer is also what proves the migration's key is in place.
    """
    import psycopg

    key = str(stage_key or "").strip()
    text_label = " ".join(str(label or "").split())
    _validate(stage_key=key, role=str(role or "").strip(), granularity=granularity,
              status=status, sod_mode=sod_mode, ord_=ord_)
    if not key or not text_label:
        raise ValueError("Mã bước và nhãn hiển thị đều bắt buộc.")
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_approval_stage (tenant_id, category_id, stage_key, "
                "    label, role, granularity, can_edit, ord, status, sod_mode) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(category_id, 0), "
                "    stage_key) DO UPDATE SET label = EXCLUDED.label, "
                "    role = EXCLUDED.role, granularity = EXCLUDED.granularity, "
                "    can_edit = EXCLUDED.can_edit, ord = EXCLUDED.ord, "
                "    status = EXCLUDED.status, sod_mode = EXCLUDED.sod_mode, "
                "    updated_at = NOW() RETURNING id",
                (tenant_id, category_id, key, text_label, str(role).strip(),
                 granularity, bool(can_edit), int(ord_), status, sod_mode))
            new_id = int(cur.fetchone()["id"])
    except psycopg.errors.UniqueViolation:
        raise _ord_taken(ord_, category_id)
    row = _one(conn, tenant_id, new_id)
    if row is None:  # pragma: no cover — written in this transaction
        raise ValueError("Không đọc lại được bước vừa ghi.")
    logger.info("kb approval stage upsert tenant=%s key=%s category=%s ord=%s",
                tenant_id, key, category_id, ord_)
    return row


def update_stage(conn: Any, tenant_id: str, stage_id: int, *, label: str | None = None,
                 role: str | None = None, granularity: str | None = None,
                 can_edit: bool | None = None, ord_: int | None = None,
                 status: str | None = None,
                 sod_mode: str | None = None) -> dict[str, Any] | None:
    """Edit a step THIS tenant owns; ``None`` = not ours (the route then tells 404 from
    409 by reading the row back, exactly as ``PATCH /kb/categories`` does).

    ``stage_key`` and ``category_id`` are deliberately NOT patchable: both identify the
    queue people have open (``?stage=``), and rewriting them under a waiting FAQ would
    move it to a step nobody is looking at. Archive the row and create the new one.
    """
    import psycopg

    fields: dict[str, Any] = {}
    if label is not None:
        text = " ".join(str(label).split())
        if not text:
            raise ValueError("Nhãn hiển thị của bước không được để trống.")
        fields["label"] = text
    for name, value in (("role", role), ("granularity", granularity),
                        ("status", status), ("sod_mode", sod_mode)):
        if value is not None:
            fields[name] = str(value).strip()
    if can_edit is not None:
        fields["can_edit"] = bool(can_edit)
    if ord_ is not None:
        fields["ord"] = int(ord_)
    if not fields:
        return _one(conn, tenant_id, stage_id)
    _validate(role=fields.get("role", ""), granularity=fields.get("granularity", ""),
              status=fields.get("status", ""), sod_mode=fields.get("sod_mode", ""),
              ord_=fields.get("ord"))
    assignments = ", ".join(f"{name} = %s" for name in fields)
    try:
        # A SAVEPOINT, so a taken ``ord`` leaves the transaction usable for the read
        # that names the category in the 422 (it used to fail as a 500).
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                f"UPDATE kb_approval_stage SET {assignments}, updated_at = NOW() "
                "WHERE id = %s AND tenant_id = %s RETURNING id",
                (*fields.values(), int(stage_id), tenant_id))
            if cur.fetchone() is None:
                return None
    except psycopg.errors.UniqueViolation:
        existing = _one(conn, tenant_id, stage_id) or {}
        raise _ord_taken(fields.get("ord"), existing.get("category_id"))
    logger.info("kb approval stage patch tenant=%s id=%s fields=%s",
                tenant_id, stage_id, sorted(fields))
    return _one(conn, tenant_id, stage_id)


def vocabularies() -> dict[str, list[str]]:
    """Ship the vocabularies WITH the data so the screen does not re-spell them.

    The lists live in the migrations that own the CHECKs; a second copy in FE code is
    how the two drift into disagreeing about what is valid (``/kb/categories`` ships
    its ``statuses`` for the same reason).
    """
    return {"granularities": list(chain.STAGE_GRANULARITIES),
            "statuses": list(chain.STAGE_STATUSES),
            "sod_modes": list(chain.SOD_MODES)}


__all__ = ["create_stage", "get_stage", "list_stages", "resolve_category",
           "update_stage", "vocabularies"]
