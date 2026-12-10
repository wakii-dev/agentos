"""Run-time resolution + readiness of owner credentials per skill usage (mcp-enabler R-7).

Harness component (rules.md §0): **Governance** + **Security**. ONE rule decides whether a
skill usage may present an owner credential, and both the run-time hub
(:func:`resolve_owner_credential`, called from ``mcp_client_hub._resolve_token``) and the
publish/run readiness gate (:func:`missing_credentials`, plugged into
``workflow_versions.set_published`` / ``dispatch.start_run`` by Stage 0B) ask it through
:func:`_usage_state`. They cannot disagree.

A usage is ``(tenant_id, workflow_id, usage_id = step id, server_key)``. Whether it
needs an owner credential at all is :func:`usage_strategy` (AD-S5-1: the strategy the
workflow's pack declared for the server, else the server default). Only the
binding row of THAT usage is consulted — never another usage of the same shared skill,
never the requesting person (R-7: "không mượn lượt dùng khác, không rơi về người yêu
cầu"). Every refusal is fail-closed with a sentence that names the skill and system.

Nothing in this module reads the secret: it returns the vault reference; the hub reads
the value through ``api_credentials.load_api_secret`` inside the ``mcp_call`` activity
(R-12: the PAT never travels in activity input/output or Temporal history).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .mcp_credentials_ddl import TABLE_BINDINGS, TABLE_CREDENTIALS, TABLE_USAGE_STRATEGIES
from .mcp_schema_ddl import TABLE_SERVERS

#: The token strategy this module serves.
STRATEGY = "skill_owner_secret"

#: Bounded readiness/refusal reasons (UI + gate switch on these, never on a sentence).
USAGE_REASONS: tuple[str, ...] = (
    "missing", "binding_revoked", "credential_revoked", "expired", "owner_changed",
    "server_mismatch", "no_credential_headers",
)

#: Header names a credential may NEVER fill: transport, identity and protocol headers
#: the hub/gateway own. ``Authorization`` stays the caller JWT on the gateway path.
RESERVED_HEADERS = frozenset({
    "authorization", "proxy-authorization", "cookie", "host", "content-type",
    "content-length", "accept", "connection", "transfer-encoding", "idempotency-key",
    "mcp-protocol-version", "mcp-method", "mcp-name", "mcp-session-id",
    "x-agentos-acting-as",  # attribution header (mcp_gateway_identity.ACTING_AS_HEADER)
    "x-agentos-tenant",  # the call's tenant (object_key_scope.TENANT_HEADER, S2b)
    "x-agentos-run",  # the call's run (object_key_scope.RUN_HEADER, D-4)
})
_HEADER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
#: Most header names one server may declare.
MAX_CREDENTIAL_HEADERS = 4
#: The only value template: the header carries the raw secret.
HEADER_VALUE_SECRET = "secret"


class CredentialUnavailable(Exception):
    """A usage cannot present an owner credential. ``reason`` ∈ :data:`USAGE_REASONS`.
    The message never contains a secret (none is read here)."""

    def __init__(self, message: str, *, reason: str) -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class OwnerCredential:
    """What the hub needs to read the PAT and audit the call — no secret value."""

    credential_id: str
    vault_ref: str
    owner_sub: str
    worker_id: str
    workflow_id: str
    usage_id: str
    skill_id: str | None


def _one(conn, sql: str, params: tuple) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row is not None else None


def _all(conn, sql: str, params: tuple) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def credential_headers(conn, *, tenant_id: str, server_key: str) -> dict[str, str]:
    """The validated ``{header: "secret"}`` allow-list of a server. Empty ⇒ refused:
    a ``skill_owner_secret`` server that names no header has nowhere safe to put it."""
    row = _one(conn, f"SELECT credential_headers FROM {TABLE_SERVERS} "
               "WHERE tenant_id = %s AND server_key = %s", (tenant_id, server_key))
    return check_credential_headers((row or {}).get("credential_headers") or {},
                                    server_key=server_key)


def check_credential_headers(spec: Any, *, server_key: str) -> dict[str, str]:
    """THE rule for a ``credential_headers`` spec — used at run time (above) and by the
    admin server door (``mcp_server_admin``), so a header the hub would refuse can never
    be saved: non-empty ``{name: "secret"}``, name ``^[A-Za-z0-9][A-Za-z0-9-]{0,63}$``,
    not in :data:`RESERVED_HEADERS` (case-insensitive), at most
    :data:`MAX_CREDENTIAL_HEADERS` names."""
    if not isinstance(spec, dict) or not spec:
        raise CredentialUnavailable(
            f"Máy chủ {server_key} chưa khai header nhận thông tin xác thực "
            "(credential_headers).", reason="no_credential_headers")
    if len(spec) > MAX_CREDENTIAL_HEADERS:
        raise CredentialUnavailable(
            f"Máy chủ {server_key}: tối đa {MAX_CREDENTIAL_HEADERS} header thông tin xác thực.",
            reason="no_credential_headers")
    for name, value in spec.items():
        if (not _HEADER_NAME.match(str(name)) or str(name).lower() in RESERVED_HEADERS
                or value != HEADER_VALUE_SECRET):
            raise CredentialUnavailable(
                f"Máy chủ {server_key}: header thông tin xác thực {name!r} không hợp lệ.",
                reason="no_credential_headers")
    return {str(k): str(v) for k, v in spec.items()}


def credential_header_rules() -> dict[str, Any]:
    """The same rule as data, for the admin form (validate before submit, no copy)."""
    return {"pattern": _HEADER_NAME.pattern, "reserved": sorted(RESERVED_HEADERS),
            "max": MAX_CREDENTIAL_HEADERS}


def build_credential_headers(spec: dict[str, str], secret: str) -> dict[str, str]:
    """Fill ONLY the allow-listed headers with the secret."""
    return {name: secret for name, value in spec.items() if value == HEADER_VALUE_SECRET}


def vendor_token_header(spec: dict[str, str], auth: dict[str, Any], *, server_key: str) -> str:
    """The ONE header an external-zone vendor token travels on: the profile's
    ``auth.token_header``, which the server's ``credential_headers`` must allow. A spec that
    names the profile's ``auth.account_header`` is refused — filling it would send the token
    as the vendor account (even into a URL path). Fail-closed: ``CredentialUnavailable``
    (``no_credential_headers``) — a refusal before any secret is read."""
    allowed = {str(k).lower() for k, v in spec.items() if v == HEADER_VALUE_SECRET}
    account = str(auth.get("account_header") or "").lower()
    if account and account in {str(k).lower() for k in spec}:
        raise CredentialUnavailable(
            f"Máy chủ {server_key}: header tài khoản ({auth['account_header']}) không được "
            "khai là header nhận khoá (credential_headers).", reason="no_credential_headers")
    token = str(auth.get("token_header") or "")
    if not token or token.lower() not in allowed:
        raise CredentialUnavailable(
            f"Máy chủ {server_key}: hồ sơ hãng không nêu header nhận khoá (token_header) "
            "hoặc header đó không có trong credential_headers.", reason="no_credential_headers")
    return token


def serves_server(credential_server: str, credential_system: str | None, server_key: str,
                  server_system: str | None) -> bool:
    """THE rule "an owner credential serves this server" (spec
    owner-binding-credential-system, R-12: one connection per system): the credential's
    own server, or a server sharing its NON-NULL ``credential_system``. ``NULL`` ⇒ its own
    server only — never widened to another system. Mirrored by the Portal's
    ``servesServer`` (``ui-v2/src/lib/mcpCredentialsApi.ts``)."""
    return credential_server == server_key or (
        bool(credential_system) and credential_system == server_system)


def credential_serves(conn, *, tenant_id: str, credential_server: str,
                      server_key: str) -> bool:
    """:func:`serves_server` with both systems read from ``mcp_servers`` (writer side)."""
    if credential_server == server_key:
        return True
    rows = _all(conn, f"SELECT server_key, credential_system FROM {TABLE_SERVERS} "
                "WHERE tenant_id = %s AND server_key = ANY(%s)",
                (tenant_id, [credential_server, server_key]))
    systems = {r["server_key"]: r["credential_system"] for r in rows}
    return serves_server(credential_server, systems.get(credential_server), server_key,
                         systems.get(server_key))


def _labels(conn, *, tenant_id: str, workflow_id: str, server_key: str) -> tuple[str, str]:
    wf = _one(conn, "SELECT name FROM workflows WHERE id = %s", (workflow_id,))
    sv = _one(conn, f"SELECT display_name FROM {TABLE_SERVERS} "
              "WHERE tenant_id = %s AND server_key = %s", (tenant_id, server_key))
    return ((wf or {}).get("name") or workflow_id,
            (sv or {}).get("display_name") or server_key)


def _message(conn, *, tenant_id: str, workflow_id: str, usage_label: str,
             server_key: str, reason: str, usage_id: str | None = None) -> str:
    from ..triggers.pack_triggers import USAGE_PREFIX, is_trigger_usage

    wf_name, server_name = _labels(
        conn, tenant_id=tenant_id, workflow_id=workflow_id, server_key=server_key)
    if is_trigger_usage(usage_id):  # a trigger is its own usage (stage-0c-wire)
        label = usage_label.removeprefix(USAGE_PREFIX)
        head = f"Bộ kích hoạt '{label}' của quy trình '{wf_name}'"
    else:
        head = f"Kỹ năng '{usage_label}' của quy trình '{wf_name}'"
    tail = {
        "missing": f"chưa có kết nối {server_name} — chủ sở hữu cần đăng ký",
        "binding_revoked": f"đã bị gỡ kết nối {server_name} — chủ sở hữu cần gắn lại",
        "credential_revoked": f"dùng kết nối {server_name} đã bị thu hồi — chủ sở hữu "
                              "cần đăng ký lại",
        "expired": f"dùng kết nối {server_name} đã hết hạn — chủ sở hữu cần thay mới",
        "owner_changed": f"gắn kết nối {server_name} của chủ sở hữu cũ — chủ sở hữu "
                         "mới cần gắn lại",
        "server_mismatch": f"gắn nhầm kết nối không thuộc {server_name}",
    }[reason]
    return f"{head} {tail}."


_STATE_SQL = f"""
    SELECT b.status AS b_status, b.owner_sub AS b_owner, b.worker_id, b.skill_id,
           b.credential_id, b.bound_by AS b_bound_by, c.status AS c_status,
           c.owner_sub AS c_owner,
           c.server_key AS c_server, c.vault_ref, (c.expires_at <= NOW()) AS c_expired,
           cs.credential_system AS c_system, us.credential_system AS u_system,
           COALESCE(NULLIF(wk.owner_sub, ''), NULLIF(w.owner_sub, '')) AS current_owner
      FROM {TABLE_BINDINGS} b
      JOIN {TABLE_CREDENTIALS} c ON c.tenant_id = b.tenant_id AND c.id = b.credential_id
      JOIN workflows w ON w.id = b.workflow_id
      LEFT JOIN workers wk ON wk.worker_id = w.worker_id
      LEFT JOIN {TABLE_SERVERS} cs ON cs.tenant_id = c.tenant_id AND cs.server_key = c.server_key
      LEFT JOIN {TABLE_SERVERS} us ON us.tenant_id = b.tenant_id AND us.server_key = b.server_key
     WHERE b.tenant_id = %s AND b.workflow_id = %s AND b.usage_id = %s
       AND b.server_key = %s
"""


def _usage_state(conn, *, tenant_id: str, workflow_id: str, usage_id: str,
                 server_key: str) -> tuple[str | None, dict | None]:
    """``(None, row)`` when the usage is ready, else ``(reason, row-or-None)``."""
    row = _one(conn, _STATE_SQL, (tenant_id, workflow_id, usage_id, server_key))
    if row is None:
        return "missing", None
    if row["b_status"] != "active":
        return "binding_revoked", row
    if row["c_status"] == "revoked":
        return "credential_revoked", row
    if row["c_status"] == "expired" or row["c_expired"]:
        return "expired", row
    if not serves_server(row["c_server"], row["c_system"], server_key, row["u_system"]):
        return "server_mismatch", row
    owner = row["current_owner"]
    # The credential is the owner's own, or (R-11) the admin's own that the admin bound
    # (``mcp_credentials.may_bind_credential``); the binding's owner must still be current.
    if (not owner or owner != row["b_owner"]
            or row["c_owner"] not in (owner, row["b_bound_by"])):
        return "owner_changed", row
    return None, row


def _run_workflow(conn, *, tenant_id: str, run_id: str) -> str | None:
    row = _one(conn, "SELECT workflow_id FROM runs WHERE run_id = %s AND tenant_id = %s",
               (run_id, tenant_id))
    return (row or {}).get("workflow_id")


def resolve_owner_credential(
    conn, *, tenant_id: str, server_key: str, usage_id: str | None,
    workflow_id: str | None = None, run_id: str | None = None,
    worker_id: str | None = None, binding_server: str | None = None,
) -> OwnerCredential:
    """The credential bound to THIS usage, or :class:`CredentialUnavailable`.

    ``binding_server`` (#2511): the server the usage's binding is keyed by when the call
    reads a SIBLING server of the same connection system (an approval-card choices source
    reads ``jira`` with the owner credential of a gated ``jira-write`` step —
    ``mcp_options.owner_usage``). The binding of THIS usage is still the only one read (R-7),
    and its credential must serve ``server_key`` (R-12) — else ``server_mismatch``. Absent ⇒
    the binding is keyed by ``server_key`` (every other caller, unchanged).

    ``workflow_id`` may be omitted when ``run_id`` is given (the activity knows the run,
    the run row knows its workflow). A run worker that differs from the binding's worker
    is refused: the vault key is bound to the binding's worker, never widened.
    """
    if not workflow_id and run_id:
        workflow_id = _run_workflow(conn, tenant_id=tenant_id, run_id=run_id)
    if not workflow_id or not usage_id:
        raise CredentialUnavailable(
            f"Không xác định được lượt dùng kỹ năng gọi {server_key} (thiếu quy trình "
            "hoặc bước) — không thể chọn kết nối của chủ sở hữu.", reason="missing")
    keyed = binding_server or server_key
    reason, row = _usage_state(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                               usage_id=usage_id, server_key=keyed)
    if reason is None and keyed != server_key and not credential_serves(
            conn, tenant_id=tenant_id, credential_server=str(row["c_server"]),
            server_key=server_key):
        reason = "server_mismatch"
    if reason is None and worker_id and row["worker_id"] != worker_id:
        reason = "owner_changed"
    if reason is not None:
        label = (row or {}).get("skill_id") or usage_id
        raise CredentialUnavailable(
            _message(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                     usage_label=label, server_key=server_key, reason=reason,
                     usage_id=usage_id),
            reason=reason)
    return OwnerCredential(
        credential_id=row["credential_id"], vault_ref=row["vault_ref"],
        owner_sub=row["c_owner"], worker_id=row["worker_id"], workflow_id=workflow_id,
        usage_id=usage_id, skill_id=row.get("skill_id"))


def definition_usages(definition: dict) -> list[dict[str, Any]]:
    """Every MCP tool usage of a definition: ``[{usage_id, server_key, skill_id}]``, plus
    ``optional: True`` for a read that degrades on failure (``tools/mcp_soft_read``).

    Reuses the compiler (``ai.mcp_step.compile_mcp_steps``) so an uncompiled skill step
    and a stored compiled ``mcp_call`` step yield the same usage — one reading of
    "which step calls which server". A declared ``ticket`` trigger is a usage of its
    own (``usage_id = "trigger:<trigger_id>"``, + ``trigger_id``/``label``), so binding,
    the readiness gate and the poll all read it here (``triggers.pack_triggers``).
    A step whose server is chosen at run time (``tools/mcp_targets``) yields one usage
    per distinct server of its ``allowed_targets`` — same ``usage_id`` (the step id).
    """
    from ..ai.mcp_step import compile_mcp_steps
    from ..triggers.pack_triggers import trigger_usages
    from .mcp_activity_usages import activity_usages
    from .mcp_gate import MCP_ACTIVITY, MCP_ORIGIN_KEY
    from .mcp_soft_read import declared_optional
    from .mcp_targets import target_servers

    out: list[dict[str, Any]] = []
    for step in compile_mcp_steps(list((definition or {}).get("steps") or [])):
        if not isinstance(step, dict) or step.get("activity") != MCP_ACTIVITY:
            out.extend(activity_usages(step))  # #3019: MCP called inside an activity
            continue
        inputs = step.get("inputs") or {}
        origin = step.get(MCP_ORIGIN_KEY) or {}
        # R-6/AD-5: a run-time server is one usage per server of its allowed_targets;
        # a server the tenant has no row for is skipped by every reader (usage_strategies).
        for server_key in target_servers(inputs):
            out.append({"usage_id": str(inputs.get("step_id") or step.get("id")),
                        "server_key": server_key, "skill_id": origin.get("skill_id"),
                        **({"optional": True} if declared_optional(step) else {})})
    return out + trigger_usages(definition)


_STRATEGY_SQL = f"""
    SELECT s.server_key, COALESCE(u.token_strategy, s.token_strategy) AS token_strategy
      FROM {TABLE_SERVERS} s
      LEFT JOIN {TABLE_USAGE_STRATEGIES} u ON u.tenant_id = s.tenant_id
           AND u.server_key = s.server_key AND u.workflow_id = %s
     WHERE s.tenant_id = %s
"""


def usage_strategies(conn, *, tenant_id: str, workflow_id: str | None) -> dict[str, str]:
    """AD-S5-1 — THE reading of "which token strategy does a usage present":
    ``{server_key: strategy}`` as seen by the usages of ``workflow_id`` — the strategy
    its pack declared for that server (``mcp_usage_strategies``), else the server's
    default (``mcp_servers.token_strategy``). ``workflow_id=None`` ⇒ defaults only."""
    rows = _all(conn, _STRATEGY_SQL, (workflow_id or "", tenant_id))
    return {r["server_key"]: str(r["token_strategy"]) for r in rows}


def usage_strategy(conn, *, tenant_id: str, server_key: str, workflow_id: str | None = None,
                   run_id: str | None = None) -> str | None:
    """The strategy of ONE usage (``None`` = unknown server). ``run_id`` names the
    workflow when ``workflow_id`` is not given (the activity knows only the run)."""
    if not workflow_id and run_id:
        workflow_id = _run_workflow(conn, tenant_id=tenant_id, run_id=run_id)
    row = _one(conn, _STRATEGY_SQL + " AND s.server_key = %s",
               (workflow_id or "", tenant_id, server_key))
    return str(row["token_strategy"]) if row else None


def owner_secret_server_keys(conn, tenant_id: str) -> set[str]:
    """Servers at least one usage of the tenant reaches with an owner credential (server
    default OR a workflow's declaration) — the servers a person may register a PAT for."""
    rows = _all(conn, f"SELECT server_key FROM {TABLE_SERVERS} WHERE tenant_id = %s "
                "AND token_strategy = %s UNION SELECT server_key FROM "
                f"{TABLE_USAGE_STRATEGIES} WHERE tenant_id = %s AND token_strategy = %s",
                (tenant_id, STRATEGY, tenant_id, STRATEGY))
    return {r["server_key"] for r in rows}


def item_actor_server_keys(conn, tenant_id: str) -> set[str]:
    """Servers at least one usage of the tenant reaches with ``item_actor_pat`` (spec
    ams-w1-03-monitor-pat-auto) — the servers whose PAT needs the auto-comment consent."""
    rows = _all(conn, f"SELECT server_key FROM {TABLE_SERVERS} WHERE tenant_id = %s "
                "AND token_strategy = %s UNION SELECT server_key FROM "
                f"{TABLE_USAGE_STRATEGIES} WHERE tenant_id = %s AND token_strategy = %s",
                (tenant_id, "item_actor_pat", tenant_id, "item_actor_pat"))
    return {r["server_key"] for r in rows}


#: Strategies that present a PAT registered in "Kết nối của tôi": the owner's per usage
#: (``skill_owner_secret``), the acting person's own (``mcp_person_pat``, R-11), and the
#: per-item actor's (``item_actor_pat``, spec ams-w1-03-monitor-pat-auto — e.g. a ticket's
#: Monitor), so a person may register a PAT for a server any of them reaches.
PAT_STRATEGIES: tuple[str, ...] = (STRATEGY, "runner_pat", "approver_pat", "item_actor_pat")


def pat_server_keys(conn, tenant_id: str) -> set[str]:
    """Servers a person may register a PAT for: reached by at least one usage of the
    tenant (server default OR a workflow's declaration) with a :data:`PAT_STRATEGIES`
    strategy. :func:`owner_secret_server_keys` stays the owner-binding subset."""
    rows = _all(conn, f"SELECT server_key FROM {TABLE_SERVERS} WHERE tenant_id = %s "
                "AND token_strategy = ANY(%s) UNION SELECT server_key FROM "
                f"{TABLE_USAGE_STRATEGIES} WHERE tenant_id = %s AND token_strategy = ANY(%s)",
                (tenant_id, list(PAT_STRATEGIES), tenant_id, list(PAT_STRATEGIES)))
    return {r["server_key"] for r in rows}


#: Readiness scopes (orchestrator decision, stage-0c-wire). Step usages gate EVERY entry
#: point; a trigger usage gates only the arming and firing of THAT trigger.
SCOPE_ALL = "all"            # readiness STATUS: every usage, triggers included
SCOPE_WORKFLOW = "workflow"  # publish / activate / chat / schedule / handoff: step usages
TRIGGER_SCOPE_PREFIX = "trigger:"  # "trigger:<trigger_id>": step usages + that trigger


def _in_scope(usage_id: str, scope: str) -> bool:
    from ..triggers.pack_triggers import is_trigger_usage

    if scope == SCOPE_ALL or not is_trigger_usage(usage_id):
        return True
    if scope == SCOPE_WORKFLOW:
        return False
    if scope.startswith(TRIGGER_SCOPE_PREFIX):
        return usage_id == scope  # the trigger usage id IS "trigger:<trigger_id>"
    raise ValueError(f"unknown readiness scope {scope!r}")


def missing_credentials(
    conn, *, workflow_version_id: str | None = None, tenant_id: str | None = None,
    workflow_id: str | None = None, definition: dict | None = None,
    scope: str = SCOPE_ALL,
) -> list[dict[str, Any]]:
    """Readiness gate input (R-7): every ``skill_owner_secret`` usage that is NOT ready.

    Call with ``workflow_version_id`` (loads definition + workflow + tenant), or with
    ``tenant_id`` + ``workflow_id`` + ``definition``. Returns
    ``[{usage_id, server_key, skill_id, reason, message}]`` — empty ⇒ ready. Stage 0B
    raises on a non-empty list in ``set_published`` / ``start_run`` / schedule / handoff.
    ``scope`` picks the usages that count (:data:`SCOPE_ALL` for a status view,
    :data:`SCOPE_WORKFLOW` for the run/publish doors, ``"trigger:<id>"`` for a trigger).
    """
    if scope not in (SCOPE_ALL, SCOPE_WORKFLOW) and not scope.startswith(TRIGGER_SCOPE_PREFIX):
        raise ValueError(f"unknown readiness scope {scope!r}")
    if workflow_version_id:
        row = _one(conn, "SELECT workflow_id, tenant_id, definition_json "
                   "FROM workflow_versions WHERE id = %s", (workflow_version_id,))
        if row is None:
            raise ValueError(f"không có phiên bản quy trình {workflow_version_id!r}")
        workflow_id, tenant_id = row["workflow_id"], row["tenant_id"]
        definition = row["definition_json"] or {}
    if not tenant_id or not workflow_id or definition is None:
        raise ValueError("missing_credentials cần workflow_version_id hoặc "
                         "(tenant_id, workflow_id, definition)")
    servers = {key for key, strategy in usage_strategies(
        conn, tenant_id=tenant_id, workflow_id=workflow_id).items() if strategy == STRATEGY}
    from .mcp_soft_read import mandatory_usages

    usages = definition_usages(definition)
    if scope != SCOPE_ALL:  # no credential ⇒ an optional call is refused and degrades
        usages = mandatory_usages(usages)
    missing: list[dict[str, Any]] = []
    for usage in usages:
        if usage["server_key"] not in servers or not _in_scope(usage["usage_id"], scope):
            continue
        reason, row = _usage_state(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                   usage_id=usage["usage_id"],
                                   server_key=usage["server_key"])
        if reason is None:
            continue
        label = (usage.get("skill_id") or usage.get("label") or (row or {}).get("skill_id")
                 or usage["usage_id"])
        missing.append({**usage, "reason": reason, "message": _message(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, usage_label=label,
            server_key=usage["server_key"], reason=reason, usage_id=usage["usage_id"])})
    return missing


__all__ = [
    "HEADER_VALUE_SECRET",
    "MAX_CREDENTIAL_HEADERS",
    "PAT_STRATEGIES",
    "RESERVED_HEADERS",
    "SCOPE_ALL",
    "SCOPE_WORKFLOW",
    "STRATEGY",
    "TRIGGER_SCOPE_PREFIX",
    "USAGE_REASONS",
    "CredentialUnavailable",
    "OwnerCredential",
    "build_credential_headers",
    "check_credential_headers",
    "credential_header_rules",
    "credential_headers",
    "credential_serves",
    "definition_usages",
    "item_actor_server_keys",
    "missing_credentials",
    "owner_secret_server_keys",
    "pat_server_keys",
    "resolve_owner_credential",
    "serves_server",
    "usage_strategies",
    "usage_strategy",
]
