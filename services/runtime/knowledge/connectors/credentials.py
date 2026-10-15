"""Vault glue for KB source credentials (T-16, ADR-0055 §1 "credential qua vault").

NO new vault, NO new crypto: this module is a ~naming + access-control wrapper over
the EXISTING :mod:`services.runtime.api_credentials`, which itself rides the shared
Fernet-at-rest :class:`~services.runtime.session_vault.SessionVault` (the same table
as browser sessions, social tokens and API-fetch secrets).

Three things live here and nowhere else:

1. **Key convention** — ``api_cred:{tenant}:kb_source.{source_id}:{kind}``, produced
   by ``api_credentials.api_secret_key`` with ``op_ref = kb_source.<id>``. So a KB
   source credential is indistinguishable (in storage and in audit) from any other
   API credential; only the ``op_ref`` namespace differs.
2. **Tenant gate on a pasted ref** — the API accepts ``auth.credential_ref`` as a
   string so an operator can point at a key provisioned out of band. Without a check
   that is a cross-tenant read primitive ("give me tenant B's key"), so
   :func:`assert_ref_for_tenant` refuses any ref outside this tenant's prefix BEFORE
   it is stored. The vault's own tenant gate is the second line of defence.
3. **Service-caller identity** — a sync run has no worker; it reads as the fixed
   service principal :data:`KB_SYNC_WORKER_ID`, which is what
   :func:`put_source_secret` binds the key to. A key provisioned for a different
   worker therefore cannot be read by the sync path (fail-closed), which is the point.
"""
from __future__ import annotations

from typing import Any

from .base import ConnectorError

#: Service principal a KB source sync reads the vault as. The provisioning endpoint
#: binds the key to THIS id (``vault.bind_worker``), so the sync path can read it and
#: an unrelated worker cannot.
KB_SYNC_WORKER_ID = "kb-source-sync"

#: ``auth.kind`` (connector config) → vault secret kind (``api_credentials``).
#: ``api_key_header`` and ``bearer`` both store a single opaque value ⇒ ``token``.
VAULT_KIND_BY_AUTH = {
    "bearer": "token",
    "api_key_header": "token",
    "basic": "basic_password",
}


def source_op_ref(source_id: int) -> str:
    """``op_ref`` for a KB source's credential — the ONE definition the provisioning
    route and the connector both use, so the key convention cannot drift."""
    return f"kb_source.{int(source_id)}"


def vault_kind_for(auth_kind: str) -> str:
    """Vault secret kind for a connector ``auth.kind`` (raises on ``none``/unknown)."""
    kind = VAULT_KIND_BY_AUTH.get((auth_kind or "").strip())
    if not kind:
        raise ConnectorError(
            f"auth.kind={auth_kind!r} không cần (hoặc không hỗ trợ) bí mật trong vault.",
            reason="config")
    return kind


def tenant_ref_prefix(tenant_id: str) -> str:
    """The vault-key prefix every credential of ``tenant_id`` must start with."""
    from services.runtime.api_credentials import api_secret_key

    # Derive from the real key builder (never hand-assemble the prefix) so a change
    # to the naming convention cannot leave this check validating a stale shape.
    return api_secret_key(tenant_id, "", "").rsplit(":", 2)[0] + ":"


def assert_ref_for_tenant(ref: str, tenant_id: str) -> str:
    """Return ``ref`` when it provably belongs to ``tenant_id``, else raise.

    Fail-closed: an empty tenant, an empty ref, or a ref outside this tenant's
    prefix is refused. Mirrors ``knowledge.object_keys.validate_kb_object_key`` —
    the same "caller-supplied identifier must be proven tenant-local" rule, applied
    to vault keys instead of object keys.
    """
    if not (tenant_id or "").strip():
        raise ConnectorError("Thiếu tenant khi kiểm tra credential_ref (fail-closed).",
                             reason="config")
    value = (ref or "").strip()
    if not value:
        raise ConnectorError("credential_ref trống.", reason="config")
    if len(value) > 300:
        raise ConnectorError("credential_ref quá dài.", reason="config")
    prefix = tenant_ref_prefix(tenant_id)
    if not value.startswith(prefix):
        raise ConnectorError(
            f"credential_ref phải thuộc tenant hiện tại (bắt đầu bằng {prefix!r}) — từ chối.",
            reason="config")
    return value


def put_source_secret(
    vault: Any, *, tenant_id: str, source_id: int, auth_kind: str, secret: str,
    actor: str | None = None,
) -> str:
    """Encrypt + store a source credential; return its vault key (the ref).

    Binds the key to :data:`KB_SYNC_WORKER_ID` so the sync service principal — and
    only it — may read the value back. The raw secret never leaves this call.
    """
    from services.runtime.api_credentials import put_api_secret

    return put_api_secret(
        vault, tenant_id=tenant_id, op_ref=source_op_ref(source_id),
        kind=vault_kind_for(auth_kind), secret=secret,
        worker_id=KB_SYNC_WORKER_ID, actor=actor,
    )


def load_source_secret(vault: Any, ref: str, *, tenant_id: str) -> str:
    """Read + decrypt the credential at ``ref`` for ``tenant_id``.

    Raises :class:`ConnectorError` (reason ``auth``) for BOTH "no such key" and "not
    allowed to read it": the connector must fail loud with an operator-actionable
    message rather than silently calling the source unauthenticated, which would
    surface as a confusing 401 from the far side.
    """
    assert_ref_for_tenant(ref, tenant_id)
    try:
        blob = vault.get(ref, tenant_id=tenant_id, caller_kind="service",
                         caller_worker_id=KB_SYNC_WORKER_ID)
    except PermissionError as exc:
        raise ConnectorError(
            f"Không đọc được bí mật của nguồn (vault từ chối: {exc}). Lưu lại thông tin "
            "xác thực cho nguồn này.", reason="auth") from exc
    if not blob:
        raise ConnectorError(
            "Chưa lưu bí mật cho nguồn này trong vault (credential_ref không có dữ liệu).",
            reason="auth")
    return blob.decode("utf-8") if isinstance(blob, (bytes, bytearray)) else str(blob)


__all__ = [
    "KB_SYNC_WORKER_ID", "VAULT_KIND_BY_AUTH", "assert_ref_for_tenant",
    "load_source_secret", "put_source_secret", "source_op_ref", "tenant_ref_prefix",
]
