"""Who may act for WHICH department, and the preconditions of every FAQ write (spec
kb-doc-faq-lifecycle D-5 rev., D-12, D-15, R-4, R-17; ADR-0097).

Governance component of the harness — the ONE gate (``department_access``) between the
identity token and the KB lifecycle rules. :mod:`approval_chain` answers "which STEP does
this role decide"; this module answers the other half of D-5's rule

    may act  =  level for the category's department, read from the identity token

* **Department** = ``kb_category.owner_department_slug`` of the FAQ's source document.
  Every category has one (spec v2 R-25 / D-17). There is NO "no department ⇒ by role"
  branch any more: a write whose department is unknown is refused
  (``DEPARTMENT_REQUIRED``, fail-closed), and the technical department ``eval`` (golden
  category, measurement only) is refused for everyone, admin included — no token holds
  a level there (:func:`kb_claims.grants_levels`).
* **Level per department** = the token claims (:mod:`kb_claims`): groups
  ``kb/<department>/<author|lead>``; else the roles ``kb.author`` / ``kb.lead`` (legacy
  ``hr.*``) × the SSO ``departments`` claim. AgentOS stores NO membership (ADR-0097;
  the old Portal-managed membership table is deprecated and unread). The level REPLACES
  the token's level roles in that department: a person who is ``kb.lead`` by role but
  ``kb/hr/author`` by group acts in ``hr`` as ``kb.author``.
* **platform.admin** reads and configures everything but gives no verdict (D-15): a
  write by an admin with no level in the department answers ``ADMIN_READ_ONLY``.
* System actors (``seed:<name>``, :mod:`approval_seed`) are not people and carry no
  claims — they keep the role they act as. IdP user names never contain ``:``.
* Offline lookups ("who is Cấp 2 of department X", no token) go through
  :func:`level_holders` — the identity directory (:mod:`kb_directory`), never a table.

Callers pass the token claims as ``roles`` (:class:`kb_claims.KbClaims`, built by
``kb_claims.claims_of(principal)``); a plain role list where a department decision is
needed raises ``TypeError`` (a door that forgot the claims is a bug, not "no access").

The write preconditions every FAQ transition shares live here too, so the engine
(:mod:`faq_approval`), the cancel / remove ends (:mod:`faq_delete`) and the edit
screen (``api._kb_faq_db``) apply ONE reading of them:

* :func:`load_faq` — the ``faq_store`` row + the lifecycle columns and document facts
  the rules read (``row_version``, ``origin_kind``, cancel / removal codes, the
  document's ``serving`` flag and owner department);
* :func:`is_terminal` — Huỷ / Đã gỡ written by THIS lifecycle (a code is set) have no
  way out, so their attributes stay immutable (R-7, BR-16);
* :func:`final_stage_only` — owner-lock (D-4) + "văn bản đang tra cứu" (BR-04): only
  the final stage acts;
* :func:`claim` — optimistic concurrency (D-12): the version check runs FIRST.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Sequence

from services.runtime.migrations._kb_vocab import ORIGIN_LEAD
from services.runtime.migrations.kb_doc_faq_lifecycle_data import LEGACY_ROLE_EQUIVALENTS

from . import faq_store
from .approval_chain import ADMIN_ROLE, CODE_ADMIN_READ_ONLY, held_roles
from .faq_lifecycle_store import StaleVersion, bump_row_version
from .kb_claims import (
    LEVEL_GROUP_LEAF,
    LEVEL_RANK,
    KbAuthority,
    KbClaims,
    grants_levels,
    resolve,
)

if TYPE_CHECKING:
    from .approval_chain import Stage

logger = logging.getLogger(__name__)

CODE_FORBIDDEN_DEPARTMENT = "FORBIDDEN_DEPARTMENT"
#: The write's department is unknown (no category / category without owner, R-25).
CODE_DEPARTMENT_REQUIRED = "DEPARTMENT_REQUIRED"
CODE_STALE_VERSION = "STALE_VERSION"
#: Prefix of a system approver (``approval_seed.SEED_ACTOR_PREFIX``).
SYSTEM_ACTOR_PREFIX = "seed:"
#: ``GET /kb/me/permissions`` notice: authorization is not managed in AgentOS.
#: Clients translate the stable CODE (``notice_code``); ``notice`` is the Vietnamese text
#: kept for older clients (#1672).
PERMISSIONS_NOTICE_CODE = "permissions_from_sso"
PERMISSIONS_NOTICE = ("Quyền Nhân viên soạn / Trưởng bộ phận do SSO/IAM cấp cho tài khoản "
                      "của anh chị. Muốn thay đổi, liên hệ quản trị định danh (SSO/IAM).")
#: "Inside the chain, waiting for a stage" (``faq_approval.IN_CHAIN_STATUSES``).
IN_CHAIN_STATUSES: tuple[str, ...] = (faq_store.STATUS_CANDIDATE,
                                      faq_store.STATUS_CHANGES_REQUESTED)

_CONTEXT_SQL = (
    "SELECT f.row_version, f.origin_kind, f.source_kind, f.display_seq, "
    "       f.ai_model_version, f.prompt_version, "
    "       f.first_decided_at, f.first_decision, f.cancel_reason_code, "
    "       f.removal_code, f.gate_override, f.cancel_by_level, f.cancel_stage, "
    "       f.cancel_note, f.cancel_revision, f.cancel_edited_before, f.removal_note, "
    "       d.serving AS document_serving, d.lifecycle_status AS document_lifecycle, "
    "       d.uploader_username AS document_uploader, "
    "       c.owner_department_slug AS department_slug "
    "FROM kb_faq f LEFT JOIN kb_document d ON d.id = f.source_document_id "
    "LEFT JOIN kb_category c ON c.id = d.category_id "
    "WHERE f.id = %s AND f.tenant_id = %s")


class DepartmentDenied(PermissionError):
    """403: the caller may not write for this department (``FORBIDDEN_DEPARTMENT``) or
    is a platform admin with no level there (``ADMIN_READ_ONLY``)."""

    def __init__(self, message: str, *, code: str, department: str) -> None:
        super().__init__(message)
        self.code = code
        self.department = department
        self.stage = None   # same attribute set as ChainRoleError for the 403 envelope


def is_system_actor(actor: str) -> bool:
    return str(actor or "").startswith(SYSTEM_ACTOR_PREFIX)


def owner_department(conn: Any, tenant_id: str, category_id: Any) -> str | None:
    """``kb_category.owner_department_slug`` (shared or this tenant's), or ``None``."""
    if category_id is None:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT owner_department_slug FROM kb_category WHERE id = %s "
                    "AND (tenant_id IS NULL OR tenant_id = %s)", (int(category_id), tenant_id))
        row = cur.fetchone()
    slug = str((row or {}).get("owner_department_slug") or "").strip()
    return slug or None


def token_claims(roles: Sequence[str]) -> KbClaims:
    """The token claims a KB door passed as ``roles``; a plain role list is refused."""
    if isinstance(roles, KbClaims):
        return roles
    raise TypeError("department_access needs the token claims "
                    "(kb_claims.claims_of(principal)), not a plain role list")


def authority(roles: Sequence[str]) -> KbAuthority:
    """The per-department levels of the token (:func:`kb_claims.resolve`)."""
    return resolve(token_claims(roles))


def department_level(roles: Sequence[str], department: str | None) -> str | None:
    """The highest level the token holds in ``department`` (``None`` / ``eval`` ⇒ none)."""
    return authority(roles).level(department)


def claim_departments(roles: Sequence[str]) -> frozenset[str]:
    """Departments in which the token holds a level."""
    return authority(roles).departments()


def scope_roles(conn: Any, tenant_id: str, *, actor: str, roles: Sequence[str],
                department: str | None) -> tuple[str, ...]:
    """The roles ``actor`` may use for ``department`` (D-5). Raises
    :class:`DepartmentDenied` when the token gives no level there."""
    held = held_roles(roles)
    if is_system_actor(actor):
        return tuple(sorted(held))
    admin = ADMIN_ROLE in held
    if department is None:   # R-25: no "by role alone" branch — fail-closed
        raise DepartmentDenied(
            "Văn bản / FAQ này chưa thuộc danh mục có phòng ban sở hữu — không ai thao tác "
            "được cho tới khi Quản trị gán phòng ban cho danh mục.",
            code=CODE_DEPARTMENT_REQUIRED, department="")
    if not grants_levels(department):   # eval: measurement only (D-17)
        raise DepartmentDenied(
            f"Phòng ban “{department}” là phòng ban kỹ thuật dùng để đo — không ai thao tác "
            "trên văn bản / FAQ của phòng ban này.",
            code=CODE_FORBIDDEN_DEPARTMENT, department=department)
    levels = authority(roles).levels_for(department)
    if not levels:
        logger.info("kb department refusal: actor=%s department=%s admin=%s",
                    actor, department, admin)
        if admin:
            raise DepartmentDenied(
                "Quản trị nền tảng chỉ xem và cấu hình — không duyệt, sửa, huỷ, gỡ hay "
                "thêm FAQ thay phòng ban. Quyền thao tác do SSO/IAM cấp theo phòng ban.",
                code=CODE_ADMIN_READ_ONLY, department=department)
        raise DepartmentDenied(
            f"Tài khoản của anh chị không có quyền Nhân viên soạn / Trưởng bộ phận ở phòng "
            f"ban “{department}” sở hữu văn bản này (quyền do SSO/IAM cấp) — chỉ xem được.",
            code=CODE_FORBIDDEN_DEPARTMENT, department=department)
    # The token's level roles (and their legacy equivalents) are REPLACED by the level(s)
    # it holds in THIS department; every other role passes through.
    kept = {r for r in held if r not in LEVEL_RANK
            and LEGACY_ROLE_EQUIVALENTS.get(r, r) not in set(LEVEL_RANK) - levels}
    return tuple(sorted(kept | levels))


def scope_roles_any(conn: Any, tenant_id: str, *, actor: str,
                    roles: Sequence[str]) -> tuple[str, ...]:
    """The roles ``actor`` holds in ANY of the token's departments — for a READ that has
    no department (the floor chain's ``can_act`` badges). Never an authorization: every
    write re-checks the row's own department with :func:`scope_roles`."""
    if is_system_actor(actor):
        return tuple(sorted(held_roles(roles)))
    held: set[str] = set()
    for department in claim_departments(roles):
        held |= set(scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                department=department))
    return tuple(sorted(held))


def scope_roles_for_row(conn: Any, tenant_id: str, row: dict[str, Any], *, actor: str,
                        roles: Sequence[str]) -> tuple[str, ...]:
    """:func:`scope_roles` for the department of an FAQ row from :func:`load_faq`."""
    return scope_roles(conn, tenant_id, actor=actor, roles=roles,
                       department=row.get("department_slug") or None)


def visible_departments(conn: Any, tenant_id: str, *, actor: str,
                        roles: Sequence[str]) -> frozenset[str] | None:
    """Departments whose worklists ``actor`` sees; ``None`` = all (platform admin —
    reads stay open, D-15). ``eval`` is never one of them (no level exists there)."""
    if ADMIN_ROLE in held_roles(roles) or is_system_actor(actor):
        return None
    return claim_departments(roles)


def my_permissions(roles: Sequence[str]) -> dict[str, Any]:
    """``GET /kb/me/permissions``: what the token lets this person do, read-only."""
    auth = authority(roles)
    departments = [{"department": d, "level": LEVEL_GROUP_LEAF[auth.level(d) or ""]}
                   for d in sorted(auth.departments())]
    admin = ADMIN_ROLE in held_roles(roles)
    return {"source": auth.source, "departments": departments,
            "admin_read_only": admin and not departments and not auth.by_role,
            "notice": PERMISSIONS_NOTICE, "notice_code": PERMISSIONS_NOTICE_CODE}


def level_holders(tenant_id: str, department: str, level: str, **kwargs: Any) -> list[str]:
    """Who holds ``level`` in ``department`` without a token (notification recipients) —
    the identity directory (:func:`kb_directory.level_holders`). Raises
    ``keycloak_client.DirectoryUnavailableError`` when the directory cannot answer."""
    from .kb_directory import level_holders as lookup

    return lookup(tenant_id, department, level, **kwargs)


def pending_counts(conn: Any, tenant_id: str, *,
                   departments: frozenset[str] | None = None) -> dict[int, int]:
    """Per-stage badges; ``departments`` (from ``department_access.visible_departments``)
    narrows them to the caller's departments (R-25: nothing is counted for everyone)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT f.approval_stage_id AS stage_id, count(*) AS total FROM kb_faq f "
            "LEFT JOIN kb_document d ON d.id = f.source_document_id "
            "LEFT JOIN kb_category c ON c.id = d.category_id "
            "WHERE f.tenant_id = %s AND f.approval_stage_id IS NOT NULL "
            "  AND f.status = ANY(%s::text[]) AND (%s::text[] IS NULL "
            "       OR c.owner_department_slug = ANY(%s::text[])) GROUP BY 1",
            (tenant_id, list(IN_CHAIN_STATUSES),
             None if departments is None else sorted(departments),
             None if departments is None else sorted(departments)))
        return {int(r["stage_id"]): int(r["total"]) for r in cur.fetchall()}


def pending_for_stage(conn: Any, tenant_id: str, stage: Stage, *,
                      document_id: int | None = None, limit: int = 100,
                      departments: frozenset[str] | None = None) -> list[dict[str, Any]]:
    """Rows waiting at ``stage`` (its alias ids included) via ``faq_store.list_faq``;
    ``departments`` hides other departments' rows (R-4 worklist)."""
    return faq_store.list_faq(conn, tenant_id, approval_stage_ids=stage.ids, pending=True,
                              document_id=document_id, limit=limit, departments=departments)


# ── write preconditions shared by every FAQ transition ────────────────────────


def load_faq(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any] | None:
    """``faq_store.get_faq`` + the lifecycle columns and document facts (one read)."""
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    with conn.cursor() as cur:
        cur.execute(_CONTEXT_SQL, (int(faq_id), tenant_id))
        extra = cur.fetchone() or {}
    return {**row, **dict(extra)}


def is_terminal(row: dict[str, Any]) -> bool:
    """Huỷ / Đã gỡ written by the lifecycle (a code is recorded): no way out (R-2)."""
    return bool(row.get("cancel_reason_code") or row.get("removal_code"))


def final_stage_only(row: dict[str, Any]) -> bool:
    """owner-lock (D-4): FAQ generated for a document the final-stage holder uploaded
    (``origin_kind = LEAD``), and every FAQ of a document "đang tra cứu" (BR-04: there
    level 1 only adds) — only the final stage may act."""
    return str(row.get("origin_kind") or "") == ORIGIN_LEAD or bool(row.get("document_serving"))


def _last_actor(conn: Any, tenant_id: str, faq_id: int) -> tuple[str | None, Any]:
    with conn.cursor() as cur:
        cur.execute("SELECT actor, created_at FROM kb_gate_log WHERE tenant_id = %s AND "
                    "subject_kind = 'faq' AND subject_id = %s AND actor <> '' "
                    "ORDER BY id DESC LIMIT 1", (tenant_id, int(faq_id)))
        row = cur.fetchone()
    return (None, None) if row is None else (str(row["actor"]), row["created_at"])


def claim(conn: Any, tenant_id: str, faq_id: int, row_version: int | None) -> int:
    """Take the row for this write (D-12) — call FIRST, before anything else changes.

    ``row_version`` is the version the client saw: stale ⇒ :class:`StaleVersion` naming
    who last decided / edited the row and when. ``None`` (a legacy caller that does not
    send one yet) still advances the version so every client that DOES send it detects
    this write.
    """
    if row_version is None:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_faq SET row_version = row_version + 1 WHERE id = %s "
                        "AND tenant_id = %s RETURNING row_version", (int(faq_id), tenant_id))
            row = cur.fetchone()
        if row is None:
            raise LookupError(f"kb_faq {faq_id} not found")
        return int(row["row_version"])
    try:
        return bump_row_version(conn, tenant_id, faq_id, expected=int(row_version))
    except StaleVersion as exc:
        actor, when = _last_actor(conn, tenant_id, faq_id)
        if actor:
            exc.edited_by, exc.updated_at = actor, when or exc.updated_at
        raise


__all__ = [
    "CODE_DEPARTMENT_REQUIRED", "CODE_FORBIDDEN_DEPARTMENT", "CODE_STALE_VERSION", "IN_CHAIN_STATUSES", "LEVEL_RANK",
    "pending_counts", "pending_for_stage", "SYSTEM_ACTOR_PREFIX",
    "DepartmentDenied", "StaleVersion", "claim", "final_stage_only",
    "PERMISSIONS_NOTICE", "PERMISSIONS_NOTICE_CODE", "authority", "claim_departments", "department_level",
    "is_system_actor", "is_terminal", "level_holders", "load_faq", "my_permissions",
    "owner_department", "scope_roles", "scope_roles_any", "scope_roles_for_row", "token_claims",
    "visible_departments",
]
