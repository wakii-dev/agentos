"""Licensed service identity for a digital worker (v3-teach-byot O-6).

Harness component (rules.md §0): **Governance**. BYOT is the default — a tool call
presents the REQUESTING PERSON's token (``token_strategy='user'``), so the company
system applies its own authorisation to the real human. A platform service identity
(``client_credentials``) is the exception, and an exception needs a licence:

    one row in ``worker_service_grants`` per (tenant, worker, server, tool),
    read-only, with an accountable human and an expiry.

Three gates, all fail-loud, all in this module so they cannot disagree:

* :func:`assert_no_service_identity_write` — STRUCTURAL, at seed/activate time. A
  server configured ``client_credentials`` that publishes a ``write`` tool is refused
  before anything is installed. Decided in the spec (OQ-2): a write tool is ALWAYS
  BYOT, with no per-tenant exception. Catching it at seed time is the point — at run
  time the side effect is one line away.
* :func:`resolve_declared_effects` — at GRANT time. The licensed tool's effects are
  read from the policy data, so the admin surface cannot issue (and the ledger cannot
  record) a read-only licence for a tool the data calls ``write``.
* :func:`assert_service_identity_allowed` — RUN TIME, inside the hub's credential
  resolution. Rejects a write (defence in depth, in case a row predates the structural
  gate) and requires a live grant for this exact worker+tool.

Deliberately NOT here: minting the token. That stays in the canonical vault door
(``api_credentials.load_api_secret`` via ``mcp_client_hub._resolve_token``) — this
module decides whether the platform MAY use it, never where secrets live.

Matching rule: a grant for ``tool_name='*'`` licenses every READ tool of that server
(the common "this worker may read this directory" case); an exact tool row licenses
only that tool. Nothing else matches — no prefixes, no regex, so "what does this grant
cover" is answerable by reading one row.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from ..migrations.worker_service_grants import GRANTABLE_EFFECTS, TABLE_SERVICE_GRANTS

logger = logging.getLogger("agentos.runtime.tools.service_grants")

#: Grant scope meaning "every read tool of this server".
ANY_TOOL = "*"

#: Bounded refusal reasons (the hub maps these onto its own ``CALL_REASONS``).
GRANT_DENY_REASONS: tuple[str, ...] = (
    "write_tool_requires_user_token", "no_grant", "grant_expired", "grant_revoked",
)

#: Hard ceiling on how long one grant may live. A service identity that outlives the
#: review cycle is ambient authority with extra steps; a renewal is one INSERT.
MAX_GRANT_DAYS = 180


class ServiceGrantDenied(Exception):
    """A ``client_credentials`` call refused. ``reason`` ∈ :data:`GRANT_DENY_REASONS`."""

    def __init__(self, message: str, *, reason: str = "no_grant") -> None:
        self.reason = reason
        super().__init__(message)


class ServiceGrantInvalid(ValueError):
    """A grant that must never be stored (write effects, missing accountability, …).

    ``ValueError`` so the seed/activate path treats it like every other structural
    refusal (``mcp_policy.assert_approval_ancestor`` raises the same type).
    """


@dataclass(frozen=True)
class ServiceGrant:
    """One live licence. Frozen: a caller cannot relax a field after the gate ran."""

    id: str
    tenant_id: str
    worker_id: str
    server_key: str
    tool_name: str
    effects: str
    accountable_sub: str
    granted_by: str
    expires_at: Any
    reason: str = ""

    @property
    def covers_every_read_tool(self) -> bool:
        return self.tool_name == ANY_TOOL


# ── structural gate (seed / activate) ────────────────────────────────────────

def assert_no_service_identity_write(
    server_key: str, token_strategy: str, tools: list[dict] | tuple[dict, ...],
) -> None:
    """Refuse a ``client_credentials`` server that publishes a WRITE tool.

    Pure (no DB) so the seed loader, a future activate hook and the tests all call the
    same function. ``tools`` are the raw pack entries (``{"name", "effects", …}``).

    Raises :class:`ServiceGrantInvalid` naming every offending tool at once — an
    operator fixing a pack wants the whole list, not one error per pass.
    """
    if (token_strategy or "user") != "client_credentials":
        return
    offenders = sorted(
        str(t.get("name") or "?") for t in (tools or [])
        if str(t.get("effects") or "write") == "write"
    )
    if offenders:
        raise ServiceGrantInvalid(
            f"server {server_key!r} uses token_strategy='client_credentials' but "
            f"publishes write tool(s) {offenders}: a tool that changes state upstream "
            f"is always called with the requesting person's own token (BYOT). Split the "
            f"write tools onto a token_strategy='user' server."
        )


def validate_grant_request(
    *, worker_id: str, server_key: str, tool_name: str, effects: str,
    accountable_sub: str, granted_by: str, expires_at: datetime,
) -> None:
    """Refuse an ungrantable licence BEFORE it reaches the database.

    The schema enforces the same invariants (read-only, accountable, granter), so this
    is the actionable-message layer, not the authority: a caller that bypasses it still
    cannot write a bad row.
    """
    for name, value in (("worker_id", worker_id), ("server_key", server_key),
                        ("tool_name", tool_name), ("accountable_sub", accountable_sub),
                        ("granted_by", granted_by)):
        if not str(value or "").strip():
            raise ServiceGrantInvalid(f"{name} is required for a service-identity grant")
    if effects != GRANTABLE_EFFECTS:
        raise ServiceGrantInvalid(
            f"effects={effects!r} cannot be granted to a service identity: only "
            f"{GRANTABLE_EFFECTS!r} tools may run as the platform (a write tool is "
            f"always BYOT)."
        )
    now = datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        raise ServiceGrantInvalid("expires_at must be timezone-aware (UTC)")
    if expires_at <= now:
        raise ServiceGrantInvalid("expires_at must be in the future")
    if expires_at > now + timedelta(days=MAX_GRANT_DAYS):
        raise ServiceGrantInvalid(
            f"expires_at exceeds the {MAX_GRANT_DAYS}-day ceiling for a service "
            f"identity grant; re-grant instead of extending indefinitely"
        )


# ── store (policy as DATA) ───────────────────────────────────────────────────

def resolve_declared_effects(
    conn, *, tenant_id: str, server_key: str, tool_name: str,
) -> str | None:
    """What the POLICY DATA declares this tool does, or ``None`` when it says nothing.

    Why this exists (E2E v3-e2e-api, O-6): :func:`validate_grant_request` can only
    judge the effects it is TOLD, and every caller told it the default — the API's
    ``GrantBody`` has no ``effects`` field at all. So ``POST /workers/{id}/service-
    grants`` happily licensed ``ssc.ticket_create`` (``effects='write'``,
    ``delegation_level='L3'``) and stored the row as ``read``. Nothing unsafe RAN,
    because :func:`assert_service_identity_allowed` re-reads ``policy.effects`` per
    call and refuses a write outright — but the governance surface answered "ok" to
    something that can never work, and the ledger recorded a write tool as read-only.
    Resolving the effects HERE, through the canonical policy door
    (``mcp_policy.resolve_tool_policy`` — the same one the run-time gate uses), is
    what makes the grant surface agree with the gate instead of contradicting it.

    ``None`` — caller keeps its read-only default — when the policy genuinely does
    not describe one tool: :data:`ANY_TOOL` (a server-wide licence covers *read*
    tools by definition, and which tools exist is resolved per call), or an
    unknown / disabled / not-allow-listed server or tool. Such a licence is inert:
    the run-time gate resolves the policy on every call and finds nothing to run.
    Refusing it here would only stop an admin pre-licensing a tool that is about to
    be declared, and would make this read a second, stricter policy authority.

    A policy that cannot be READ (``resolve_failed`` = DB fault) is NOT "nothing to
    see": we cannot prove the tool is read-only, so it is refused (fail-closed —
    rules §0 invariant 4, no silent-wrong at a governance boundary).
    """
    if tool_name == ANY_TOOL:
        return None
    from .mcp_policy import McpPolicyDenied, resolve_tool_policy

    try:
        policy = resolve_tool_policy(
            conn, tenant_id=tenant_id, server_key=server_key, tool_name=tool_name)
    except McpPolicyDenied as exc:
        if exc.reason == "resolve_failed":
            raise ServiceGrantInvalid(
                f"không đọc được chính sách của {server_key}.{tool_name} nên chưa thể "
                f"cấp phép danh tính dịch vụ ({exc})") from exc
        logger.info(
            "service-identity grant for %s.%s: policy declares nothing (%s) — "
            "keeping the read-only default", server_key, tool_name, exc.reason)
        return None
    return str(policy.effects)


def grant_service_identity(
    store: Any, *, tenant_id: str, worker_id: str, server_key: str,
    tool_name: str, accountable_sub: str, granted_by: str,
    expires_at: datetime, reason: str = "", effects: str = GRANTABLE_EFFECTS,
) -> str:
    """Issue (or re-issue) a licence; returns its id.

    The licensed tool's ``effects`` come from the POLICY DATA
    (:func:`resolve_declared_effects`), not from the caller: ``effects`` here is only
    the fallback for a tool the policy does not describe (see that function). A tool
    the data calls ``write`` is therefore refused at this surface, with the same
    message :func:`validate_grant_request` already gives — one refusal path, not a
    second rule.

    Re-granting the same (tenant, worker, server, tool) REVOKES the live row first so
    the partial-unique index holds and the forensic trail keeps both: who granted what,
    and who replaced it.
    """
    grant_id = f"wsg_{uuid4().hex[:12]}"
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        declared = resolve_declared_effects(
            conn, tenant_id=tenant_id, server_key=server_key, tool_name=tool_name)
        effects = declared or effects
        # Still BEFORE any write: a refusal leaves no row, exactly as before.
        validate_grant_request(
            worker_id=worker_id, server_key=server_key, tool_name=tool_name,
            effects=effects, accountable_sub=accountable_sub, granted_by=granted_by,
            expires_at=expires_at)
        store._exec(  # noqa: SLF001
            conn,
            f"UPDATE {TABLE_SERVICE_GRANTS} SET revoked_at = NOW(), revoked_by = ? "
            "WHERE tenant_id = ? AND worker_id = ? AND server_key = ? "
            "  AND tool_name = ? AND revoked_at IS NULL",
            (granted_by, tenant_id, worker_id, server_key, tool_name),
        )
        store._exec(  # noqa: SLF001
            conn,
            f"INSERT INTO {TABLE_SERVICE_GRANTS} "
            "(id, tenant_id, worker_id, server_key, tool_name, effects, "
            " accountable_sub, granted_by, reason, expires_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (grant_id, tenant_id, worker_id, server_key, tool_name, effects,
             accountable_sub, granted_by, reason, expires_at),
        )
        conn.commit()
    logger.info(
        "service-identity grant issued id=%s tenant=%s worker=%s tool=%s.%s "
        "accountable=%s expires=%s",
        grant_id, tenant_id, worker_id, server_key, tool_name, accountable_sub,
        expires_at.isoformat())
    return grant_id


def revoke_service_identity(
    store: Any, *, tenant_id: str, grant_id: str, revoked_by: str,
) -> bool:
    """Soft-delete one licence. ``False`` when nothing live matched (idempotent)."""
    if not str(revoked_by or "").strip():
        raise ServiceGrantInvalid("revoked_by is required")
    with store._conn() as conn:  # noqa: SLF001
        row = store._fetchone(  # noqa: SLF001
            conn,
            f"UPDATE {TABLE_SERVICE_GRANTS} SET revoked_at = NOW(), revoked_by = ? "
            "WHERE id = ? AND tenant_id = ? AND revoked_at IS NULL RETURNING id",
            (revoked_by, grant_id, tenant_id),
        )
        conn.commit()
    return row is not None


def list_service_grants(
    store: Any, *, tenant_id: str, worker_id: str | None = None,
    include_revoked: bool = False,
) -> list[dict]:
    """Licences for governance review, newest first. Expiry is reported, not hidden —
    an expired row is still the evidence of what was once allowed."""
    clauses = ["tenant_id = ?"]
    params: list[Any] = [tenant_id]
    if worker_id:
        clauses.append("worker_id = ?")
        params.append(worker_id)
    if not include_revoked:
        clauses.append("revoked_at IS NULL")
    with store._conn() as conn:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            conn,
            f"SELECT id, tenant_id, worker_id, server_key, tool_name, effects, "
            f"accountable_sub, granted_by, reason, granted_at, expires_at, "
            f"revoked_at, revoked_by, (revoked_at IS NULL AND expires_at > NOW()) "
            f"AS is_live FROM {TABLE_SERVICE_GRANTS} "
            f"WHERE {' AND '.join(clauses)} ORDER BY granted_at DESC",
            tuple(params),
        )
    return [dict(r) for r in (rows or [])]


def find_live_grant(
    conn, *, tenant_id: str, worker_id: str, server_key: str, tool_name: str,
) -> ServiceGrant | None:
    """The live licence covering this call, or ``None``.

    Prefers the EXACT tool row over the server-wide ``*`` row so a narrower licence is
    what gets recorded in the audit (``ORDER BY`` puts the exact match first).
    ``expires_at > NOW()`` is evaluated by the DATABASE, not by comparing to a Python
    clock — a worker with a skewed clock must not be able to extend a grant.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT id, tenant_id, worker_id, server_key, tool_name, effects, "
            f"accountable_sub, granted_by, reason, expires_at "
            f"FROM {TABLE_SERVICE_GRANTS} "
            "WHERE tenant_id = %(tenant)s AND worker_id = %(worker)s "
            "  AND server_key = %(server)s AND tool_name IN (%(tool)s, %(any)s) "
            "  AND revoked_at IS NULL AND expires_at > NOW() "
            "ORDER BY (tool_name = %(tool)s) DESC, expires_at DESC LIMIT 1",
            {"tenant": tenant_id, "worker": worker_id, "server": server_key,
             "tool": tool_name, "any": ANY_TOOL},
        )
        row = cur.fetchone()
    if row is None:
        return None
    data = dict(row)
    return ServiceGrant(
        id=str(data["id"]), tenant_id=str(data["tenant_id"]),
        worker_id=str(data["worker_id"]), server_key=str(data["server_key"]),
        tool_name=str(data["tool_name"]), effects=str(data["effects"]),
        accountable_sub=str(data["accountable_sub"]),
        granted_by=str(data["granted_by"]), expires_at=data["expires_at"],
        reason=str(data.get("reason") or ""),
    )


def assert_service_identity_allowed(
    conn, *, tenant_id: str, worker_id: str | None, server_key: str,
    tool_name: str, effects: str,
) -> ServiceGrant:
    """The run-time gate. Returns the grant that authorised the call, or raises.

    Order is the contract — the write refusal comes FIRST and needs no row, so no
    licence, misconfiguration or DB state can make a state-changing call run under a
    shared platform identity:

    1. ``effects == 'write'`` ⇒ :class:`ServiceGrantDenied` (``write_tool_requires_user_token``)
    2. no ``worker_id`` ⇒ there is nobody to hold a licence ⇒ denied
    3. no live row ⇒ denied (``no_grant``) — absent, revoked and expired all land here,
       with the message naming what to do; the distinction is in the ledger, not in a
       widened permission.
    """
    if effects == "write":
        raise ServiceGrantDenied(
            f"Công cụ {server_key}.{tool_name} có tác động ghi nên luôn phải dùng "
            f"thông tin đăng nhập của chính người chạy (BYOT) — không dùng danh tính "
            f"dịch vụ của nền tảng.",
            reason="write_tool_requires_user_token")
    if not str(worker_id or "").strip():
        raise ServiceGrantDenied(
            f"Không xác định được nhân viên số cho lời gọi {server_key}.{tool_name} "
            f"nên không có bản ghi cấp phép nào để đối chiếu.", reason="no_grant")
    grant = find_live_grant(
        conn, tenant_id=tenant_id, worker_id=str(worker_id),
        server_key=server_key, tool_name=tool_name)
    if grant is None:
        raise ServiceGrantDenied(
            f"Nhân viên số {worker_id!r} chưa được cấp phép (hoặc đã hết hạn/bị thu "
            f"hồi) để gọi {server_key}.{tool_name} bằng danh tính dịch vụ. Quản trị "
            f"cần cấp phép cho đúng công cụ đọc này, có người chịu trách nhiệm và "
            f"hạn dùng.", reason="no_grant")
    return grant


__all__ = [
    "ANY_TOOL",
    "GRANT_DENY_REASONS",
    "MAX_GRANT_DAYS",
    "ServiceGrant",
    "ServiceGrantDenied",
    "ServiceGrantInvalid",
    "assert_no_service_identity_write",
    "assert_service_identity_allowed",
    "find_live_grant",
    "grant_service_identity",
    "list_service_grants",
    "resolve_declared_effects",
    "revoke_service_identity",
    "validate_grant_request",
]
