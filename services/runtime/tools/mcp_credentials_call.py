"""``skill_owner_secret`` at call time — the hub's side (mcp-enabler R-7, R-12).

Harness component (rules.md §0): **Security**. Called only from
``mcp_client_hub._resolve_token`` / ``call_tool`` (lazy import: the hub owns the error
type and the identity dataclass). Kept beside the other ``mcp_credentials*`` modules so
the hub stays a thin "call once" primitive.
"""
from __future__ import annotations

from typing import Any

from .mcp_client_hub import CallIdentity, McpCallError

#: What a credential value is replaced with if an upstream error echoes it (R-12).
SECRET_MASK = "[đã ẩn]"


def resolve_owner_identity(
    policy: Any, *, principal_token: str | None, vault: Any, worker_id: str | None,
    conn: Any, usage: dict[str, Any],
) -> CallIdentity:
    """The owner credential bound to THIS skill usage only.

    No fallback: a missing/expired/revoked binding, or an owner change, raises
    ``reason="auth"`` with a sentence naming the skill + system — never the person's
    token, never another usage's binding (R-7). The value is read here, inside the
    ``mcp_call`` activity, through the one vault door, and travels only in
    ``CallIdentity.headers`` (``repr=False``) — never in activity input/output or
    Temporal history (R-12). ``token`` stays the caller's bearer for the gateway
    (``jwtAuth``); it may be empty on ``legacy_http`` (no ``Authorization`` sent).
    """
    from ..api_credentials import load_api_secret
    from .mcp_credentials import vault_op_ref
    from .mcp_credentials_resolve import (
        CredentialUnavailable,
        build_credential_headers,
        credential_headers,
        resolve_owner_credential,
    )

    if conn is None or vault is None:
        raise McpCallError(
            "Không có kết nối dữ liệu/vault để đọc kết nối của chủ sở hữu.", reason="auth")
    try:
        spec = credential_headers(conn, tenant_id=policy.tenant_id,
                                  server_key=policy.server_key)
        bound = resolve_owner_credential(
            conn, tenant_id=policy.tenant_id, server_key=policy.server_key,
            usage_id=usage.get("usage_id"), workflow_id=usage.get("workflow_id"),
            run_id=usage.get("run_id"), worker_id=worker_id,
            binding_server=usage.get("usage_server") or None)
    except CredentialUnavailable as exc:
        reason = "policy" if exc.reason == "no_credential_headers" else "auth"
        raise McpCallError(str(exc), reason=reason) from None
    try:
        secret = load_api_secret(
            vault, tenant_id=policy.tenant_id, op_ref=vault_op_ref(bound.credential_id),
            kind="token", caller_kind="service", caller_worker_id=bound.worker_id)
    except PermissionError as exc:
        raise McpCallError(
            f"Kết nối của chủ sở hữu cho {policy.server_key} không đọc được ({exc}).",
            reason="auth") from None
    if not secret:
        raise McpCallError(
            f"Kết nối của chủ sở hữu cho {policy.server_key} không còn trong vault — "
            "chủ sở hữu cần đăng ký lại.", reason="auth")
    return CallIdentity(
        kind="owner", sub=bound.owner_sub, token=principal_token or "",
        credential_id=bound.credential_id, skill_id=bound.skill_id,
        headers=build_credential_headers(spec, secret))


def secret_values(identity: CallIdentity | None) -> tuple[str, ...]:
    """Every live value an identity carries — what must never reach a message."""
    if identity is None:
        return ()
    return tuple(v for v in (identity.token, *identity.headers.values()) if v)


def scrub_secrets(exc: McpCallError, identity: CallIdentity | None) -> McpCallError:
    """``exc`` itself when it carries no credential value, else the same failure with
    every value masked (R-12: a PAT never reaches an exception, log line or step error,
    even when an upstream echoes a header back)."""
    text = str(exc)
    for value in secret_values(identity):
        text = text.replace(value, SECRET_MASK)
    if text == str(exc):
        return exc
    said = exc.gateway_reason
    for value in secret_values(identity):
        said = said.replace(value, SECRET_MASK)
    return McpCallError(text, reason=exc.reason, retryable=exc.retryable, code=exc.code,
                        gateway_reason=said, upstream_code=exc.upstream_code)


__all__ = ["SECRET_MASK", "resolve_owner_identity", "scrub_secrets", "secret_values"]
