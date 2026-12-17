"""Requester-identity readiness: a company system needs a COMPANY sign-in.

Harness component (rules.md §0): **Governance** — a fail-closed readiness gate in front
of a ``token_strategy="user"`` call, beside the owner-credential gate
(:mod:`.mcp_credential_gate`).

The rule. A ``transport='aegis'`` server is the company's own system (Inside): it
authorises the REAL person behind the forwarded bearer. A person who signed in to
AgentOS with a local username + password has no company identity behind that bearer
(no brokered IdP), so the call can only fail — later, mid-run, as an opaque "auth"
error. Instead it is refused up front with a sentence telling the person to sign in
again through one of the company SSO buttons (the labels are DATA,
``sso_provider_store``, so the message names exactly the buttons on the login page).

Two doors, one rule (a read declared ``on_tool_error = "degrade"`` is not checked at the run
door — it is refused at its call and degrades, ``tools/mcp_soft_read``, #2094):

* run start (chat confirm, ``POST /runs``) — :func:`assert_requester_identity`, from
  ``Principal.identity_provider`` (the verified access token's ``identity_provider``);
* the call itself (``mcp_client_hub._resolve_token``) — :func:`token_signed_in_via_sso`
  on the forwarded bearer, so a path with no run door (slot choices) says the same.

A company sign-in can also be refused AFTER the call (#1877): the gateway reads the company
token Keycloak stored at login, and answers 403 ``token exchange failed`` when it cannot use
it — :func:`stale_sign_in_refusal` (the reason list: ``mcp_gateway_deny``
``UNUSABLE_SIGN_IN_REASONS``). Nothing AgentOS holds can predict this: the bearer carries no
expiry of that stored token, so it is classified from the gateway's answer, never guessed
from the age of the session.

Not an authorisation decision: the company system still authorises the person. This only
refuses a call that cannot succeed, and names the fix.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from .mcp_credentials_ddl import TABLE_USAGE_STRATEGIES
from .mcp_schema_ddl import TABLE_SERVERS

#: ``McpCallError.reason`` / ``CredentialNotReady.missing[].reason`` of this refusal.
REASON_SSO_REQUIRED = "sso_required"
#: ``McpCallError.reason`` of a company sign-in the gateway could not use (#1877).
REASON_SSO_RELOGIN = "sso_relogin"
#: Both are fixed only by the person signing in again: a retry cannot help.
SIGN_IN_REASONS = frozenset({REASON_SSO_REQUIRED, REASON_SSO_RELOGIN})
#: The wire path whose servers authorise the real person (spec mcp-aegis-inside).
COMPANY_TRANSPORT = "aegis"


def requires_company_identity(*, token_strategy: str | None, transport: str | None,
                              zone: str | None = "internal") -> bool:
    """True when a usage forwards the person's own bearer to a company system."""
    return (token_strategy == "user" and transport == COMPANY_TRANSPORT
            and (zone or "internal") != "external")


def requester_identity(policy: Any, *, principal_token: str | None, principal_sub: str | None,
                       conn: Any) -> Any:
    """The ``user`` identity: the requesting person's own bearer, refused up front when it
    has no company sign-in behind it and the server is a company system (one rule for the
    ``user`` strategy and ``approver_sso``'s read before any approval, ADR-0111)."""
    from .mcp_client_hub import CallIdentity, McpCallError

    if not principal_token:
        raise McpCallError(
            "Thiếu thông tin đăng nhập của người dùng để gọi công cụ "
            f"{policy.server_key}.{policy.tool_name}. Anh chị đăng nhập lại bằng tài "
            "khoản công ty rồi thử lại.", reason="auth")
    if (requires_company_identity(token_strategy=policy.token_strategy,
                                  transport=policy.transport, zone=policy.zone)
            and not token_signed_in_via_sso(principal_token)):
        # A password sign-in has no company identity: the company system can only
        # refuse it — say so, and which button to sign in with (one rule, both doors).
        names = server_display_names(conn, tenant_id=policy.tenant_id,
                                     server_keys=[policy.server_key])
        raise McpCallError(sso_required_message(conn, names), reason=REASON_SSO_REQUIRED)
    return CallIdentity(kind="user", sub=principal_sub, token=principal_token)


def token_signed_in_via_sso(token: str | None) -> bool:
    """Whether a forwarded bearer carries a brokered IdP (``identity_provider`` claim).

    The bearer was verified when it entered the API; this only READS a claim to choose
    between "call" and "refuse with a fix", never to grant anything — so the signature
    is not re-checked here. A token that is not a JWT at all has no company identity."""
    import jwt

    if not token:
        return False
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError:
        return False
    idp = claims.get("identity_provider")
    return isinstance(idp, str) and bool(idp.strip())


class _ConnStore:
    """``tenant_config_store`` reads through a raw connection (dict rows)."""

    def __init__(self, conn: Any) -> None:
        self._c = conn

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        yield self._c

    @staticmethod
    def _fetchone(conn: Any, sql: str, params: tuple) -> Any:
        from psycopg.rows import dict_row

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def _provider_labels(target: Any) -> list[str]:
    """Labels of the enabled company SSO buttons (``[]`` when none can be read)."""
    from ..sso_provider_store import SsoProviderStoreCorrupt, enabled_providers

    if target is None:
        return []
    store = target if hasattr(target, "_fetchone") else _ConnStore(target)
    try:
        return [p["label"] for p in enabled_providers(store)]
    except (SsoProviderStoreCorrupt, ValueError):
        # Unreadable list (the login page / API boot fail loud on it): the sentence
        # still says "company account" rather than losing the refusal itself.
        return []


def _sign_in_how(target: Any) -> str:
    """Which button to sign in with (the labels on the login page)."""
    labels = _provider_labels(target)
    if len(labels) > 1:
        return ", ".join(f"«{x}»" for x in labels[:-1]) + f" hoặc «{labels[-1]}»"
    return f"«{labels[0]}»" if labels else "tài khoản công ty"


def _systems(server_names: list[str]) -> str:
    return ", ".join(dict.fromkeys(n for n in server_names if n)) or "Hệ thống công ty"


def sso_required_message(target: Any, server_names: list[str]) -> str:
    """The person-facing sentence: which system, why, and which button to use."""
    return (f"{_systems(server_names)} chỉ nhận yêu cầu từ tài khoản công ty, nhưng anh chị "
            "đang đăng nhập bằng tên đăng nhập và mật khẩu. Anh chị đăng xuất rồi đăng nhập "
            f"lại bằng {_sign_in_how(target)} để em làm tiếp nhé.")


def sso_relogin_message(target: Any, server_names: list[str]) -> str:
    """The sentence for a company sign-in the gateway could not use. It says "thường do", and
    names the way out if signing in again does not help: the gateway's bare refusal also
    covers causes a sign-in cannot fix (a missing group, a broker fault)."""
    return (f"{_systems(server_names)} chưa nhận được phiên đăng nhập công ty hiện tại của "
            "anh chị, thường do phiên đã cũ. Anh chị đăng xuất rồi đăng nhập lại bằng "
            f"{_sign_in_how(target)}, sau đó chạy lại quy trình giúp em nhé. Nếu đăng nhập "
            "lại vẫn gặp lỗi này, anh chị báo quản trị hệ thống giúp em.")


def stale_sign_in_refusal(exc: Any, conn: Any, policy: Any) -> Any:
    """``exc`` unchanged, unless it is the gateway refusing the company token behind a
    ``user`` call: then a FINAL :class:`McpCallError` (reason :data:`REASON_SSO_RELOGIN`) that
    tells the person how to resolve it. The gateway's reason stays on ``gateway_reason`` for
    the log; the sentence carries none of the gateway's text and nothing of the token."""
    from .mcp_client_hub import McpCallError
    from .mcp_gateway_deny import (  # the ONE reason list (#2082)
        GATEWAY_UNAUTHENTICATED, gateway_cannot_use_sign_in,
    )

    if (getattr(exc, "code", "") == GATEWAY_UNAUTHENTICATED and requires_company_identity(
            token_strategy=policy.token_strategy, transport=policy.transport, zone=policy.zone)):
        exc.person_bearer_refused = True  # #3310: whose bearer the 401 is about; same error
        return exc
    if (not gateway_cannot_use_sign_in(exc) or policy.token_strategy != "user"
            or not requires_company_identity(token_strategy="user", transport=policy.transport,
                                             zone=policy.zone)):
        return exc
    names = server_display_names(conn, tenant_id=policy.tenant_id,
                                 server_keys=[policy.server_key])
    refused = McpCallError(sso_relogin_message(conn, names), reason=REASON_SSO_RELOGIN,
                           code=exc.code, gateway_reason=exc.gateway_reason)
    refused.final = True  # type: ignore[attr-defined]  # only a new sign-in helps
    return refused


# ``name`` is the person-facing display name only: a server without one is NULL, never its
# machine ``server_key`` (#1711) — ``sso_required_message`` then says "Hệ thống công ty".
_COMPANY_SERVERS_SQL = f"""
    SELECT s.server_key, NULLIF(s.display_name, '') AS name
      FROM {TABLE_SERVERS} s
      LEFT JOIN {TABLE_USAGE_STRATEGIES} u ON u.tenant_id = s.tenant_id
           AND u.server_key = s.server_key AND u.workflow_id = %s
     WHERE s.tenant_id = %s AND s.transport = %s AND s.zone <> 'external'
       AND COALESCE(u.token_strategy, s.token_strategy) = 'user'
"""


_SERVER_NAMES_SQL = f"""
    SELECT server_key, NULLIF(display_name, '') AS name
      FROM {TABLE_SERVERS} WHERE tenant_id = %s AND server_key = ANY(%s)
"""


def server_display_names(conn: Any, *, tenant_id: str, server_keys: list[str]) -> list[str]:
    """Display names of ``server_keys`` (in that order) for the person-facing sentence —
    the call door (``mcp_client_hub``) knows only the key. A server without a display
    name, or no connection to read it, gives no name (never the machine key)."""
    from psycopg.rows import dict_row

    if conn is None or not server_keys:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SERVER_NAMES_SQL, (tenant_id, list(server_keys)))
        names = {r["server_key"]: r["name"] for r in cur.fetchall()}
    return [names[k] for k in server_keys if names.get(k)]


def _company_servers(conn: Any, *, tenant_id: str, workflow_id: str) -> dict[str, str | None]:
    """``{server_key: display name}`` of the servers this workflow's usages reach with the
    person's bearer on the company transport (AD-S5-1 usage strategy, then server)."""
    with conn.cursor() as cur:
        cur.execute(_COMPANY_SERVERS_SQL, (workflow_id or "", tenant_id, COMPANY_TRANSPORT))
        return {r["server_key"]: r["name"] for r in cur.fetchall()}


def assert_requester_identity(target: Any, *, tenant_id: str, workflow_id: str,
                              definition: Any, identity_provider: str | None) -> None:
    """Run-door form: raise ``CredentialNotReady`` (reason ``sso_required``) when the
    requester signed in without a company IdP and a step calls a company system — unless
    that step is a read declared ``on_tool_error = "degrade"`` (it degrades at its call).

    ``target`` = Store or connection (as ``mcp_credential_gate.assert_run_ready``)."""
    from .mcp_credential_gate import (
        CredentialNotReady, _as_definition, _conn_of, _usages_or_refuse,
    )

    if identity_provider or not tenant_id:
        return
    # A read that declared it degrades (``optional``, ``tools/mcp_soft_read``) is not this
    # door's business, exactly as for the owner-credential door: its call is still refused at
    # the hub (nothing is sent), audited, and the step ends with ``tool_error`` (#2094).
    from .mcp_soft_read import mandatory_usages

    usages = mandatory_usages(_usages_or_refuse(_as_definition(definition) or {},
                                                workflow_id=workflow_id))
    if not usages:
        return
    with _conn_of(target) as conn:
        company = _company_servers(conn, tenant_id=tenant_id, workflow_id=workflow_id)
        hits = [u for u in usages if u["server_key"] in company]
        if not hits:
            return
        message = sso_required_message(target, [company[u["server_key"]] for u in hits])
    raise CredentialNotReady([{**u, "reason": REASON_SSO_REQUIRED, "message": message}
                              for u in hits[:1]], workflow_id=workflow_id)


def assert_person_run_ready(target: Any, *, tenant_id: str, workflow_id: str,
                            definition: Any, identity_provider: str | None,
                            inputs: dict | None = None) -> None:
    """The doors a PERSON starts a run through (chat confirm, ``POST /runs``): the owner
    credential gate (``mcp_credential_gate.assert_run_ready``), then this requester gate.
    A schedule / handoff has no requester and keeps calling ``assert_run_ready`` alone.
    ``inputs`` = this run's inputs, for the gate's per-run checks (``assert_run_ready``)."""
    from .mcp_credential_gate import assert_run_ready

    assert_run_ready(target, tenant_id=tenant_id, workflow_id=workflow_id,
                     definition=definition, inputs=inputs)
    assert_requester_identity(target, tenant_id=tenant_id, workflow_id=workflow_id,
                              definition=definition, identity_provider=identity_provider)


__all__ = [
    "COMPANY_TRANSPORT", "REASON_SSO_RELOGIN", "REASON_SSO_REQUIRED", "SIGN_IN_REASONS",
    "assert_person_run_ready", "assert_requester_identity",
    "requires_company_identity", "server_display_names", "sso_relogin_message",
    "sso_required_message", "stale_sign_in_refusal", "token_signed_in_via_sso",
]
