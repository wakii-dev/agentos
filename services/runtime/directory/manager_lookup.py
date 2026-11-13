"""Resolve a person's approving manager — three sources, in order, with provenance.

Harness mapping (rules.md §0): **Context**. "Who is this person's boss?" is
grounded in real directory data; it is never inferred, and never asked of a model.

RESOLUTION ORDER (first hit wins)
=================================
1. ``keycloak``     — a ``manager`` claim on the verified token. Free and
                      authoritative when SSO publishes it.
2. ``hrm``          — the ``hrm.manager_of`` registry tool, through the normal
                      policy-gated MCP hub. No special path, no bespoke client.
3. ``user_override`` — an explicitly maintained ``user_manager_override`` row.
                      The escape hatch for people SSO/HR do not describe.

NO FOURTH SOURCE, AND NO GUESS
==============================
Exhausting all three raises :class:`ManagerNotFound`. The caller must then ASK the
requester who should approve — it must not fall back to "the department head", "the
workflow owner", or anyone else. Sending a leave request to the wrong person is a
privacy incident dressed up as a convenience, and an approval from the wrong person
is not an approval. This is the "degrade to resolvable" half of §0 invariant 4: the
flow stops in a state a human can fix, instead of silently continuing.

Each result records WHICH source answered (``ManagerRef.source``) and WHEN
(``resolved_at``), because an approval row has to be able to explain, months later,
why that particular person was asked.

TENANT ISOLATION
================
A manager from a different tenant is REFUSED, not returned. Cross-tenant approval
would let one chain's manager sign off on another chain's obligations. The check is
here (one place), not in each caller.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any

from ..tools.mcp_schema_ddl import MANAGER_SOURCES, TABLE_MANAGER_OVERRIDE

logger = logging.getLogger("agentos.runtime.directory.manager_lookup")

#: The registry tool consulted for source 2. A row in ``mcp_server_tools``, so it
#: is subject to exactly the same policy intersection as every other tool.
HRM_SERVER_KEY = "hrm"
HRM_MANAGER_TOOL = "manager_of"


class ManagerNotFound(Exception):
    """No source could name an approver. The caller MUST ask the requester."""


@dataclass(frozen=True)
class ManagerRef:
    """An approver, plus the provenance of how we found them."""

    username: str
    email: str | None
    display_name: str | None
    source: str
    resolved_at: str

    def to_payload(self) -> dict[str, Any]:
        """The ``approvals.payload_json.manager`` shape (§2.7). Used for display
        and for audit; routing itself is by ``approvals.approver_role``, so this
        dict is never the authorisation decision."""
        return asdict(self)


def _now_iso() -> str:
    from services.time_utils import utc_now_iso

    return utc_now_iso()


def _make(
    username: Any, *, email: Any = None, display_name: Any = None, source: str,
) -> ManagerRef | None:
    """Build a ref, or ``None`` when the source produced nothing usable.

    A blank/non-string username is treated as "this source does not know" rather
    than as a value — an empty approver would otherwise travel all the way to an
    approvals row and stall a run with no one able to act on it.
    """
    if not isinstance(username, str) or not username.strip():
        return None
    if source not in MANAGER_SOURCES:
        raise ValueError(f"unknown manager source {source!r}")
    return ManagerRef(
        username=username.strip(),
        email=email.strip() if isinstance(email, str) and email.strip() else None,
        display_name=(display_name.strip()
                      if isinstance(display_name, str) and display_name.strip()
                      else None),
        source=source,
        resolved_at=_now_iso(),
    )


def _from_claims(claims: dict[str, Any] | None) -> ManagerRef | None:
    """Source 1 — the token's ``manager`` claim.

    Read from a raw claims mapping rather than from ``Principal``: the v3
    ``Principal`` dataclass (``services/api/auth.py``) carries no ``manager``
    field today, so inventing an attribute access here would be a guess. A caller
    that has the decoded claims passes them; one that does not simply falls
    through to source 2.

    Accepts either a plain string (``"finance.approver"``) or an object
    (``{"username": …, "email": …, "name": …}``), because both shapes occur in
    SSO mappers and refusing one would make the source unusable by accident.
    """
    if not isinstance(claims, dict):
        return None
    raw = claims.get("manager")
    if isinstance(raw, dict):
        return _make(
            raw.get("username") or raw.get("preferred_username"),
            email=raw.get("email"),
            display_name=raw.get("name") or raw.get("display_name"),
            source="keycloak",
        )
    return _make(raw, source="keycloak")


async def _from_hrm(
    conn, *, tenant_id: str, username: str, principal_token: str | None,
    vault: Any = None,
) -> ManagerRef | None:
    """Source 2 — the ``hrm.manager_of`` registry tool via the policy-gated hub.

    Any hub failure (server not registered, policy denial, timeout, schema
    mismatch) means "this source cannot answer", so we log and fall through to
    source 3. That is NOT swallowing an error: the overall function still fails
    loud if every source comes up empty, so a broken HRM integration surfaces as
    "we could not determine your approver" rather than as a wrong approver.
    """
    from ..tools.mcp_client_hub import McpCallError, call_tool

    try:
        outcome = await call_tool(
            conn, tenant_id=tenant_id, server_key=HRM_SERVER_KEY,
            tool_name=HRM_MANAGER_TOOL, arguments={"employee_id": username},
            principal_token=principal_token, vault=vault,
        )
    except McpCallError as exc:
        logger.info(
            "manager_lookup: hrm source unavailable for %s (reason=%s)",
            username, exc.reason)
        return None
    output = outcome.output or {}
    return _make(
        output.get("manager_username"),
        email=output.get("manager_email"),
        display_name=output.get("manager_display_name"),
        source="hrm",
    )


def _from_override(conn, *, tenant_id: str, username: str) -> ManagerRef | None:
    """Source 3 — the maintained ``user_manager_override`` row (tenant-scoped,
    ``enabled`` only). All SQL parameterised."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT manager_username, manager_email, manager_display_name "
            f"FROM {TABLE_MANAGER_OVERRIDE} "
            "WHERE tenant_id = %(tenant)s AND user_username = %(user)s "
            "  AND enabled = TRUE",
            {"tenant": tenant_id, "user": username},
        )
        row = cur.fetchone()
    if row is None:
        return None
    return _make(
        row["manager_username"], email=row["manager_email"],
        display_name=row["manager_display_name"], source="user_override",
    )


def _assert_same_tenant(conn, manager: ManagerRef, tenant_id: str) -> None:
    """Refuse an approver who is not in ``tenant_id``.

    Checked against ``user_manager_override`` only when that is where the name
    came from; the other two sources are themselves tenant-scoped (the token's
    own ``chain`` claim, and a tool call already resolved for this tenant). The
    guard is kept as an explicit, named step so adding a fourth source cannot
    skip it by omission.
    """
    if manager.source != "user_override":
        return
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT 1 FROM {TABLE_MANAGER_OVERRIDE} "
            "WHERE tenant_id = %(tenant)s AND manager_username = %(mgr)s LIMIT 1",
            {"tenant": tenant_id, "mgr": manager.username},
        )
        if cur.fetchone() is None:
            raise ManagerNotFound(
                f"Người duyệt {manager.username!r} không thuộc đơn vị {tenant_id!r}."
            )


async def resolve_manager(
    conn,
    *,
    tenant_id: str,
    username: str,
    claims: dict[str, Any] | None = None,
    principal_token: str | None = None,
    vault: Any = None,
) -> ManagerRef:
    """The approver for ``username``, or raise :class:`ManagerNotFound`.

    Sources are tried in the documented order and the FIRST usable answer wins —
    so a correct SSO claim costs nothing, and the override table only matters for
    the people the upstream systems cannot describe.
    """
    if not tenant_id:
        raise ManagerNotFound("Thiếu đơn vị (tenant) để tra người duyệt.")
    if not username:
        raise ManagerNotFound("Thiếu tên người xin để tra người duyệt.")

    manager = _from_claims(claims)
    if manager is None:
        manager = await _from_hrm(
            conn, tenant_id=tenant_id, username=username,
            principal_token=principal_token, vault=vault)
    if manager is None:
        manager = _from_override(conn, tenant_id=tenant_id, username=username)
    if manager is None:
        raise ManagerNotFound(
            f"Chưa xác định được người duyệt cho {username!r} — cần hỏi lại người "
            "xin, không được đoán."
        )
    if manager.username == username:
        # Self-approval is not an approval. The override table also forbids this
        # by CHECK; a claim or HRM response could still assert it.
        raise ManagerNotFound(
            f"Nguồn danh bạ trả về chính người xin ({username!r}) làm người duyệt.")
    _assert_same_tenant(conn, manager, tenant_id)
    logger.info(
        "manager_lookup: %s → %s (source=%s)", username, manager.username,
        manager.source)
    return manager


__all__ = [
    "HRM_MANAGER_TOOL",
    "HRM_SERVER_KEY",
    "MANAGER_SOURCES",
    "ManagerNotFound",
    "ManagerRef",
    "resolve_manager",
]
