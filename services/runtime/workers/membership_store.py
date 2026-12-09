"""Roster CRUD for ``worker_members`` — the writes behind ``/workers/{id}/members``.

Split out of :mod:`services.runtime.workers.membership` purely for the 500-LOC
code-health budget (rules §6.2): that module owns the authorisation RULE (reads),
this one owns the assignment lifecycle (writes + the list the UI renders). Both use
the same connection plumbing (``membership.fetch_rows`` / ``fetch_one``) and the
same vocabulary tuples as the DDL, so there is one schema path and one vocabulary —
no second definition to drift.

Deletion is SOFT (``revoked_at``), per rules §5.3: revoking an assignment is an
audit fact — "X could run this until 14:02" has to stay readable.
"""
from __future__ import annotations

import logging
import secrets
from typing import Any

from ..migrations.worker_members import MEMBER_KINDS, MEMBER_ROLES
from .membership import fetch_one, fetch_rows

logger = logging.getLogger("agentos.runtime.workers.membership_store")

#: Columns the API projects for one assignment — one list, used by every read here
#: so the shape the route documents cannot diverge between endpoints.
MEMBER_COLS = ("id", "worker_id", "tenant_id", "member_kind", "member_ref", "role",
               "granted_by", "granted_at", "revoked_at")

_SELECT = ", ".join(MEMBER_COLS)


class MemberValidationError(ValueError):
    """An assignment field is outside the vocabulary (the route maps it to 422)."""


def _write_one(target: Any, sql: str, params: dict[str, Any]) -> dict[str, Any]:
    """Run a write…RETURNING and make sure it is COMMITTED on both target shapes.

    ``Store._conn()`` commits on clean exit, so the API path needs nothing extra. A
    raw psycopg connection does NOT — without this, a grant would look successful
    and vanish on rollback (silent-wrong at the DB boundary, rules §0 inv. 4). A
    ``Store`` is told apart by its ``_conn`` helper; only the bare connection is
    committed here, so the API path is never double-committed.
    """
    row = fetch_one(target, sql, params)
    commit = getattr(target, "commit", None)
    if callable(commit) and not hasattr(target, "_conn"):
        commit()
    return row


def validate_member(member_kind: str, member_ref: str, role: str
                    ) -> tuple[str, str, str]:
    """Normalise + validate one assignment against the DB's OWN vocabulary.

    The tuples come from the migration module, so this check and the ``CHECK``
    constraint in Postgres can never disagree — a value that passes here is a value
    Postgres accepts, and a typo is a 422 instead of a row nobody ever matches.
    """
    kind = str(member_kind or "").strip()
    ref = str(member_ref or "").strip()
    member_role = str(role or "").strip() or "user"
    if kind not in MEMBER_KINDS:
        raise MemberValidationError(
            f"member_kind phải là một trong {list(MEMBER_KINDS)}")
    if member_role not in MEMBER_ROLES:
        raise MemberValidationError(f"role phải là một trong {list(MEMBER_ROLES)}")
    if not ref:
        raise MemberValidationError("member_ref không được rỗng")
    if kind == "role":
        # A role nobody can hold would arm the roster and match no one (fail-loud: 422).
        from services.api.auth import VALID_ROLES

        if ref not in VALID_ROLES:
            raise MemberValidationError(f"vai trò '{ref}' không tồn tại trong hệ thống")
    return kind, ref, member_role


def list_members(target: Any, worker_id: str, *, include_revoked: bool = False
                 ) -> tuple[dict[str, Any], ...]:
    """Assignments of ``worker_id``; live only unless ``include_revoked``."""
    sql = f"SELECT {_SELECT} FROM worker_members WHERE worker_id = %(wid)s"
    if not include_revoked:
        sql += " AND revoked_at IS NULL"
    sql += " ORDER BY revoked_at NULLS FIRST, role, member_kind, member_ref"
    return tuple(fetch_rows(target, sql, {"wid": str(worker_id)}))


def has_roster(target: Any, worker_id: str) -> bool:
    """Whether ``worker_id`` has ANY live assignment.

    The UI needs this to say "chưa giao cho ai" honestly: with no roster the
    worker's workflows keep the pre-O-3 behaviour (see ``membership.may_run``), and
    hiding that from the manager would make the gate look broken.
    """
    return bool(fetch_one(
        target, "SELECT 1 AS ok FROM worker_members WHERE worker_id = %(wid)s "
                "AND revoked_at IS NULL LIMIT 1", {"wid": str(worker_id)}))


def add_member(target: Any, *, worker_id: str, member_kind: str, member_ref: str,
               role: str, granted_by: str, tenant_id: str = "") -> dict[str, Any]:
    """Grant one assignment. Idempotent: re-granting a LIVE row returns it as-is.

    ``created`` in the result tells the route whether to answer 201 or 200 — a
    repeated grant must neither mint a second row (the partial unique index would
    reject it) nor look like a failure in the UI.
    """
    kind, ref, member_role = validate_member(member_kind, member_ref, role)
    keys = {"wid": str(worker_id), "kind": kind, "ref": ref, "role": member_role}
    existing = fetch_one(
        target,
        f"SELECT {_SELECT} FROM worker_members WHERE worker_id = %(wid)s "
        "AND member_kind = %(kind)s AND member_ref = %(ref)s AND role = %(role)s "
        "AND revoked_at IS NULL", keys)
    if existing:
        return {**existing, "created": False}
    row = _write_one(
        target,
        "INSERT INTO worker_members (id, worker_id, tenant_id, member_kind, "
        "member_ref, role, granted_by) VALUES (%(id)s, %(wid)s, %(tenant)s, "
        f"%(kind)s, %(ref)s, %(role)s, %(by)s) RETURNING {_SELECT}",
        {**keys, "id": "wm_" + secrets.token_hex(6), "tenant": tenant_id or "",
         "by": str(granted_by or "")})
    return {**row, "created": True}


def revoke_member(target: Any, *, worker_id: str, member_id: str
                  ) -> dict[str, Any] | None:
    """Soft-delete one assignment. Idempotent; ``None`` when there is no such row.

    Scoped by ``worker_id`` as well as ``member_id`` so a guessed id belonging to
    ANOTHER worker cannot be revoked through this worker's endpoint.
    ``COALESCE(revoked_at, NOW())`` keeps the ORIGINAL revocation time on a repeat
    call — the audit fact is when access actually ended, not when somebody clicked
    again.
    """
    row = _write_one(
        target,
        "UPDATE worker_members SET revoked_at = COALESCE(revoked_at, NOW()) "
        f"WHERE id = %(id)s AND worker_id = %(wid)s RETURNING {_SELECT}",
        {"id": str(member_id), "wid": str(worker_id)})
    return row or None


def is_worker_owner(target: Any, worker_id: str, sub: str) -> bool:
    """Whether ``sub`` holds an explicit ``owner`` assignment on this worker.

    Complements ``roster_store.may_write`` (``workers.owner_sub`` /
    ``manager_sub``): the roster columns carry the ONE owner of record, while an
    ``owner``-role assignment is how that owner delegates roster management to
    somebody else without handing over the worker itself.
    """
    if not str(sub or "").strip():
        return False
    return bool(fetch_one(
        target,
        "SELECT 1 AS ok FROM worker_members WHERE worker_id = %(wid)s "
        "AND role = 'owner' AND member_kind = 'user' AND member_ref = %(sub)s "
        "AND revoked_at IS NULL", {"wid": str(worker_id), "sub": str(sub)}))


__all__ = [
    "MEMBER_COLS", "MemberValidationError", "add_member", "has_roster",
    "is_worker_owner", "list_members", "revoke_member", "validate_member",
]
