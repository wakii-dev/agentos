"""MCP tool policy — DATA, not code (T-16, rules.md §0 Governance + §4 "policy là data").

What a caller may invoke is decided by rows, never by a hardcoded list. Changing
what ``inside``/``ssc`` expose is an UPDATE, not a deploy. The shape mirrors
:mod:`services.runtime.ai.guard.policy_store` (the repo's reference policy-as-data
module): one read door, short-TTL cache through the unified ``sot_cache`` with an
explicit invalidate after a write, and fail-CLOSED on every ambiguity.

TWO LAYERS, INTERSECTED
=======================
The effective allow-list is the **intersection** of:

1. **platform layer** — ``mcp_server_tools``: the tool must exist for this
   ``(tenant, server)`` and carry ``enabled = TRUE``. This layer also owns the
   JSON Schemas, ``effects``, the tool's ``delegation_level`` and its idempotency
   class, so "what the tool is" and "may it be called" cannot drift apart.
2. **tenant layer** — ``mcp_servers.allow_tools``: ``NULL`` means the operator did
   not narrow this server (inherit layer 1), a JSON array narrows to exactly those
   names, and ``[]`` denies everything.

Intersection (not union, not override) is the point: neither layer can WIDEN what
the other allows, so a tenant-side edit can only ever remove capability, and a
platform-side addition still has to pass the tenant's narrowing.

Every refusal raises :class:`McpPolicyDenied` with a bounded ``reason`` — set at
the raise site so callers classify failures without substring-matching a message.

FAIL-CLOSED, enumerated
=======================
disabled server · unknown server · unknown tool · disabled tool · tool absent from
``allow_tools`` · ``allow_tools`` present but not a JSON array · a DB error while
resolving. The last one matters: ``guard_policy`` may degrade to a strict fixture
default because a fixture default is still a complete, enforcing policy. There is
no equivalent here — "which upstream systems may this tenant write to" has no safe
default — so a resolution failure is a DENIAL, never a fallback.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any

from .mcp_catalog_levels import WRITE_LEVEL, derived_level, is_destructive
from .mcp_schema_ddl import TABLE_SERVER_TOOLS, TABLE_SERVERS

logger = logging.getLogger("agentos.runtime.tools.mcp_policy")

#: sot_cache namespace. A short TTL backstops a missed invalidation; correctness
#: on an operator edit comes from the explicit :func:`invalidate_policy_cache`.
_CACHE_NAMESPACE = "mcp_policy"
_CACHE_TTL_SECONDS = 30

#: The delegation floor for *acting on* a company system through a DESTRUCTIVE (or
#: undeclared) write tool — SDD ch.7 classifies reaching into a company system as L3.
#: The value and the rule live in ``mcp_catalog_levels`` (THE level function); this
#: name is kept for the callers that cite the floor.
ACTION_FLOOR_LEVEL = WRITE_LEVEL

#: Levels at or above which a human approval must gate the step (ADR-0053).
_APPROVAL_REQUIRED_FROM = 3

#: Bounded refusal reasons (mirrors ``ApiFetchError.reason``).
DENY_REASONS: tuple[str, ...] = (
    "unknown_server", "server_disabled", "unknown_tool", "tool_disabled",
    "not_in_allow_list", "malformed_policy", "resolve_failed",
)


class McpPolicyDenied(Exception):
    """A tool call refused by policy. ``reason`` ∈ :data:`DENY_REASONS`."""

    def __init__(self, message: str, *, reason: str = "not_in_allow_list") -> None:
        self.reason = reason
        super().__init__(message)


def _level_int(level: str) -> int:
    """``'L3'`` → ``3``. An unparseable level is treated as the MAXIMUM (L5), not
    as L0 — a corrupt value must tighten the gate, never open it."""
    text = (level or "").strip().upper()
    if len(text) == 2 and text[0] == "L" and text[1].isdigit():
        return int(text[1])
    logger.warning("mcp_policy: unparseable delegation level %r — treating as L5", level)
    return 5


def effective_level(tool_level: str | None, *, effects: str = "write",
                    destructive: bool = True) -> str:
    """The delegation level that actually applies to a call — delegated to THE level
    function (:func:`~.mcp_catalog_levels.derived_level`), never a second copy of its
    floors: a destructive write ≥ L3, an undeclared write = L3, a non-destructive write
    keeps its declared level, a read keeps its declared level, a corrupt level = L5.
    ``effects``/``destructive`` default to the STRICT case, so a caller that omits them
    can never be the reason a side effect escapes its approval gate."""
    return derived_level(effects, declared=tool_level, destructive=destructive)


def requires_approval(level: str) -> bool:
    """True when ``level`` is high enough to demand a human approval ancestor."""
    return _level_int(level) >= _APPROVAL_REQUIRED_FROM


@dataclass(frozen=True)
class McpToolPolicy:
    """One fully resolved (server, tool) decision. Frozen: a caller must not be
    able to relax a field after the gate has run."""

    tenant_id: str
    server_key: str
    tool_name: str
    base_url: str
    token_strategy: str
    timeout_s: int
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    effects: str
    delegation_level: str          #: the EFFECTIVE level (already max'd)
    tool_delegation_level: str     #: as declared on the tool row (for audit)
    idempotency: str
    #: ``max(updated_at)`` of the two rows that produced this decision, ISO-8601.
    #: The revision marker an audit row records, so "which policy allowed this?"
    #: is answerable after a later edit.
    policy_revision: str
    #: Which gateway reaches the server (``mcp_servers.zone``, spec mcp-external-gateway
    #: R-8): ``external`` = vendor SaaS through ``agentos-mcp-external-gateway``.
    zone: str = "internal"
    #: Per-server wire path (``mcp_servers.transport``): ``None`` = the global
    #: ``AGENTOS_MCP_TRANSPORT``; ``'aegis'`` = ``tools/call`` at ``base_url``.
    transport: str | None = None
    #: The tool's ``destructiveHint`` (``is_destructive``; absent ⇒ ``True``, strict) —
    #: the input ``effective_level`` used, carried so a caller re-resolving the level
    #: (``ai/mcp_tool_choice.McpToolView.level``, ADR-0096) uses the same facts.
    destructive: bool = True
    #: Per-server opt-in to send the reserved tenant argument via Aegis (mail-worker AD-8).
    tenant_via_args: bool = False

    @property
    def needs_approval(self) -> bool:
        return requires_approval(self.delegation_level)

    @property
    def is_write(self) -> bool:
        return self.effects == "write"


def _fetch_rows(conn, tenant_id: str, server_key: str, tool_name: str) -> tuple[Any, Any]:
    """The server row and the tool row for this decision (either may be ``None``).

    Two statements rather than a LEFT JOIN so "unknown server" and "unknown tool"
    stay distinguishable — they are different operator mistakes and the refusal
    reason is part of the contract. All SQL parameterised.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT server_key, base_url, token_strategy, timeout_s, allow_tools, "
            f"enabled, delegation_level, transport, updated_at, zone, tenant_via_args "
            f"FROM {TABLE_SERVERS} "
            "WHERE tenant_id = %(tenant)s AND server_key = %(server)s",
            {"tenant": tenant_id, "server": server_key},
        )
        server = cur.fetchone()
        cur.execute(
            f"SELECT tool_name, description, input_schema, output_schema, effects, "
            f"delegation_level, idempotency, enabled, updated_at, annotations "
            f"FROM {TABLE_SERVER_TOOLS} "
            "WHERE tenant_id = %(tenant)s AND server_key = %(server)s "
            "  AND tool_name = %(tool)s",
            {"tenant": tenant_id, "server": server_key, "tool": tool_name},
        )
        tool = cur.fetchone()
    return server, tool


def _as_iso(value: Any) -> str:
    return value if isinstance(value, str) else (value.isoformat() if value else "")


def _check_allow_tools(allow_tools: Any, tool_name: str, server_key: str) -> None:
    """Apply the TENANT layer. ``None`` = not narrowed; anything else must be a
    list of strings containing ``tool_name``."""
    if allow_tools is None:
        return
    if not isinstance(allow_tools, list):
        raise McpPolicyDenied(
            f"Chính sách công cụ của {server_key!r} sai định dạng (cần mảng JSON).",
            reason="malformed_policy",
        )
    if tool_name not in allow_tools:
        raise McpPolicyDenied(
            f"Công cụ {tool_name!r} không nằm trong danh sách cho phép của "
            f"{server_key!r}.",
            reason="not_in_allow_list",
        )


def _resolve(conn, tenant_id: str, server_key: str, tool_name: str) -> McpToolPolicy:
    """Resolve + gate, or raise :class:`McpPolicyDenied`. No caching here."""
    server, tool = _fetch_rows(conn, tenant_id, server_key, tool_name)
    if server is None:
        raise McpPolicyDenied(
            f"Không có máy chủ công cụ {server_key!r} cho đơn vị này.",
            reason="unknown_server",
        )
    if not server["enabled"]:
        raise McpPolicyDenied(
            f"Máy chủ công cụ {server_key!r} đang tắt.", reason="server_disabled")
    if tool is None:
        raise McpPolicyDenied(
            f"Máy chủ {server_key!r} không khai báo công cụ {tool_name!r}.",
            reason="unknown_tool",
        )
    if not tool["enabled"]:
        raise McpPolicyDenied(
            f"Công cụ {server_key}.{tool_name} đang tắt.", reason="tool_disabled")
    _check_allow_tools(server["allow_tools"], tool_name, server_key)

    declared = str(tool["delegation_level"])
    effects = str(tool["effects"])
    destructive = is_destructive(tool.get("annotations"))
    return McpToolPolicy(
        tenant_id=tenant_id,
        server_key=server_key,
        tool_name=tool_name,
        base_url=str(server["base_url"]),
        token_strategy=str(server["token_strategy"]),
        timeout_s=int(server["timeout_s"]),
        input_schema=dict(tool["input_schema"] or {}),
        output_schema=dict(tool["output_schema"] or {}),
        effects=effects,
        delegation_level=effective_level(declared, effects=effects, destructive=destructive),
        tool_delegation_level=declared,
        idempotency=str(tool["idempotency"]),
        policy_revision=max(_as_iso(server["updated_at"]), _as_iso(tool["updated_at"])),
        zone=str(server.get("zone") or "internal"),
        transport=server["transport"],
        destructive=destructive,
        tenant_via_args=bool(server.get("tenant_via_args")),
    )


def resolve_tool_policy(
    conn, *, tenant_id: str, server_key: str, tool_name: str,
) -> McpToolPolicy:
    """The single read door: resolve ``(tenant, server, tool)`` to a decision.

    Cached via ``sot_cache`` (short TTL + invalidate-on-write). A refusal is NOT
    cached — it is raised straight through, so fixing the policy row takes effect
    on the next call instead of waiting out a TTL on a stale denial.

    Raises :class:`McpPolicyDenied` for any refusal, including a DB fault while
    resolving (``reason='resolve_failed'``) — there is no safe default for "may
    this tenant reach that system", so we never degrade to one.
    """
    key = f"{tenant_id}\x1f{server_key}\x1f{tool_name}"

    def _load() -> McpToolPolicy:
        return _resolve(conn, tenant_id, server_key, tool_name)

    try:
        from services.runtime.sot_cache import cached_get

        # Explicit (de)serializers: ``sot_cache`` JSON-encodes for its Redis tier,
        # and a frozen dataclass is not JSON-native. Without these the L2 write
        # raises, is swallowed as best-effort, and the shared tier silently never
        # caches — correct but permanently degraded on every replica.
        return cached_get(
            _CACHE_NAMESPACE, key, _load, ttl=_CACHE_TTL_SECONDS,
            serialize=asdict, deserialize=lambda d: McpToolPolicy(**d),
        )
    except McpPolicyDenied:
        raise
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: no safe default policy
        logger.warning(
            "mcp_policy: resolve failed for (tenant=%s, server=%s, tool=%s): %s",
            tenant_id, server_key, tool_name, exc)
        raise McpPolicyDenied(
            f"Không đọc được chính sách cho {server_key}.{tool_name}.",
            reason="resolve_failed",
        ) from exc


def invalidate_policy_cache() -> None:
    """Bust the whole namespace after an operator write, so EVERY replica
    self-invalidates on its next read instead of waiting out the TTL.
    Best-effort — the write has already committed."""
    try:
        from services.runtime.sot_cache import invalidate

        invalidate(_CACHE_NAMESPACE)
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        logger.debug("mcp_policy: cache invalidate best-effort failed", exc_info=True)


# ── activate-time structural gate (ADR-0053 step 3) ──────────────────────────


def _ancestors(steps: list[dict], step_id: str) -> set[str]:
    """Every step id that transitively precedes ``step_id`` via ``depends_on``."""
    by_id = {str(s.get("id")): s for s in steps}
    seen: set[str] = set()
    frontier = [step_id]
    while frontier:
        current = frontier.pop()
        for parent in (by_id.get(current, {}).get("depends_on") or []):
            parent_id = str(parent)
            if parent_id not in seen:
                seen.add(parent_id)
                frontier.append(parent_id)
    return seen


def assert_approval_ancestor(definition: dict, *, levels: dict[str, str]) -> None:
    """Fail LOUD at activate/seed time when an L3+ tool step has no ``approval``
    ancestor — never at run time, when the side effect is already imminent.

    ``levels`` maps ``step_id`` → effective delegation level (the caller resolved
    the policy; this function stays pure and DB-free so it is callable from the
    seed loader, from a future activate hook, and from tests alike).

    Raises ``ValueError`` (the activate path's existing structural-error type).
    """
    steps = list(definition.get("steps") or [])
    approval_ids = {
        str(s.get("id")) for s in steps if str(s.get("type")) == "approval"
    }
    for step_id, level in levels.items():
        if not requires_approval(level):
            continue
        if not (approval_ids & _ancestors(steps, step_id)):
            raise ValueError(
                f"step {step_id!r} calls an {level} tool but no 'approval' step is "
                f"an ancestor of it — an L3+ effect must be gated by a human "
                f"approval (ADR-0053). Add an approval step upstream of it."
            )


__all__ = [
    "ACTION_FLOOR_LEVEL",
    "DENY_REASONS",
    "McpPolicyDenied",
    "McpToolPolicy",
    "assert_approval_ancestor",
    "effective_level",
    "invalidate_policy_cache",
    "requires_approval",
    "resolve_tool_policy",
]
