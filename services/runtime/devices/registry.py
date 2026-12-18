"""The machine roster: enrol, list, revoke, presence.

Every function takes an open connection so the caller decides the transaction
boundary — revoking a machine and stopping its undelivered work have to be one
atomic step, and that is only expressible if this module does not open its own
connection (the pattern `activities/mcp_call.py` follows).

SQL is parameterised throughout (`?` is rewritten to `%s` by `Store._exec`);
nothing here interpolates a value into a statement.
"""
from __future__ import annotations

import base64
import logging
from typing import Any

from . import denylist as denylist_module
from . import jobs as jobs_module
from . import policy_pack as policy_module
from .capabilities import DeviceCapabilityError, normalise_capabilities
from .ids import is_credential_kid, mint_device_id, pubkey_fingerprint
from .registry_read import (  # read side split out (TD-0528); re-exported below
    PRESENCE_TTL_SECONDS,
    STATUS_VALUES,
    DeviceRegistryError,
    _row,
    active_devices_for,
    device_auth_material,
    get_device,
    list_devices,
)

logger = logging.getLogger("agentos.runtime.devices.registry")

#: Length of a raw Ed25519 public key.
_ED25519_KEY_BYTES = 32


def _decode_ed25519_pubkey(value: object) -> str:
    """Return the key text after proving it is a 32-byte base64url Ed25519 key.

    The stored column is the *text*, because that is what the gateway hands to
    its verifier and what the fingerprint is computed over. Decoding here is a
    validation step, not a conversion: a key of the wrong length would otherwise
    be caught much later, inside a signature check, as a confusing failure.
    """
    if not isinstance(value, str) or not value.strip():
        raise DeviceRegistryError("Thiếu khoá công khai của máy.")
    text = value.strip()
    # base64url without padding is what the schema's sibling fields use; accept
    # it by re-adding the padding rather than demanding the client guess.
    padded = text + "=" * (-len(text) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded)
    except (ValueError, TypeError) as exc:
        raise DeviceRegistryError(
            "Khoá công khai của máy không phải base64url.") from exc
    if len(raw) != _ED25519_KEY_BYTES:
        raise DeviceRegistryError(
            f"Khoá công khai phải là Ed25519 {_ED25519_KEY_BYTES} byte, "
            f"nhận được {len(raw)} byte.")
    return text


def _clean_os_info(value: object) -> dict:
    """`{os, ver, arch, app_version, ext_version}` — a flat, bounded dict.

    Rejecting a nested structure is on purpose: this field is shown to a person
    picking their laptop out of a list, and it is written by a client, so it is
    the obvious place to smuggle in an unbounded blob.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise DeviceRegistryError("`os_info` phải là một đối tượng.")
    cleaned: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or len(key) > 64:
            raise DeviceRegistryError("`os_info` có khoá không hợp lệ.")
        if item is None:
            continue
        if not isinstance(item, (str, int, float, bool)):
            raise DeviceRegistryError(
                f"`os_info.{key}` phải là chuỗi hoặc số.")
        text = str(item)
        if len(text) > 256:
            raise DeviceRegistryError(f"`os_info.{key}` quá dài.")
        cleaned[key] = text
    if len(cleaned) > 24:
        raise DeviceRegistryError("`os_info` có quá nhiều trường.")
    return cleaned


def enroll(
    store: Any,
    connection: Any,
    *,
    tenant_id: str,
    user_sub: str,
    pubkey_ed25519: str,
    display_name: str = "",
    os_info: object = None,
    capabilities: object = None,
) -> dict:
    """Link a machine to the signed-in person. Idempotent per public key.

    The caller has already been authenticated as `user_sub` by the HTTP layer —
    that verified identity *is* the authorisation to link a machine, which is why
    this path mints an `active` row directly instead of the `pending` the column
    defaults to. (The `pending` state belongs to the bootstrap-token pairing flow
    of ADR-0066 §3, for a machine that cannot present a user token; that flow is
    not this function.)

    Re-enrolling the **same** key as the **same** person refreshes the
    description and returns the existing row, so a Cowork restart does not
    accumulate duplicate laptops. The same key under a **different** person, or a
    key that has been revoked, is a conflict: a device credential binds to one
    identity, and silently re-pointing or resurrecting it would undo a
    revocation.
    """
    if not tenant_id:
        raise DeviceRegistryError("Không xác định được đơn vị (tenant).")
    if not user_sub:
        raise DeviceRegistryError("Không xác định được người dùng.")
    key_text = _decode_ed25519_pubkey(pubkey_ed25519)
    info = _clean_os_info(os_info)
    try:
        caps = normalise_capabilities(capabilities)
    except DeviceCapabilityError as exc:
        raise DeviceRegistryError(str(exc)) from exc
    name = (display_name or "").strip()[:128] or info.get("os", "Máy chưa đặt tên")
    fingerprint = pubkey_fingerprint(key_text)

    existing = _row(store._fetchone(
        connection,
        "SELECT device_id, tenant_id, user_sub, status FROM edge_devices "
        "WHERE pubkey_fp = ? FOR UPDATE",
        (fingerprint,),
    ))
    if existing:
        if existing["user_sub"] != user_sub or existing["tenant_id"] != tenant_id:
            # Do not say whose it is: that would turn this endpoint into a way to
            # probe who owns a key.
            raise DeviceRegistryError(
                "Khoá máy này đã được liên kết với một tài khoản khác.",
                reason="conflict")
        if existing["status"] == "revoked":
            raise DeviceRegistryError(
                "Máy này đã bị thu hồi. Hãy tạo khoá mới để liên kết lại.",
                reason="conflict")
        store._exec(
            connection,
            "UPDATE edge_devices SET display_name = ?, os_info = ?, "
            "capabilities = ?, status = 'active', features = '[]'::jsonb, updated_at = NOW() "
            "WHERE device_id = ?",
            (name, store._json(info), store._json(list(caps)),
             existing["device_id"]),
        )
        return get_device(store, connection, device_id=existing["device_id"],
                          tenant_id=tenant_id)

    device_id = mint_device_id()
    store._exec(
        connection,
        "INSERT INTO edge_devices "
        "(device_id, tenant_id, user_sub, display_name, pubkey_ed25519, "
        " pubkey_fp, os_info, capabilities, status) "
        "VALUES (?,?,?,?,?,?,?,?, 'active')",
        (device_id, tenant_id, user_sub, name, key_text, fingerprint,
         store._json(info), store._json(list(caps))),
    )
    logger.info("device enrolled id=%s tenant=%s caps=%s", device_id, tenant_id,
                list(caps))
    return get_device(store, connection, device_id=device_id, tenant_id=tenant_id)


def set_credential_kid(
    store: Any, connection: Any, *, device_id: str, credential_kid: str,
) -> None:
    """Record which issued credential is in force for this machine.

    Called in the SAME transaction as the enrolment that minted it: a device row
    whose `credential_kid` does not match the credential the machine holds is
    refused at the gateway, so writing the two apart would lock out a machine
    that enrolled perfectly well.
    """
    if not is_credential_kid(credential_kid):
        raise DeviceRegistryError(
            f"Mã chứng thư không hợp lệ: {credential_kid!r}.")
    store._exec(
        connection,
        "UPDATE edge_devices SET credential_kid = ?, updated_at = NOW() "
        "WHERE device_id = ?",
        (credential_kid, device_id),
    )


def update_device(
    store: Any,
    connection: Any,
    *,
    tenant_id: str,
    device_id: str,
    actor_sub: str,
    display_name: str | None = None,
    capabilities: object | None = None,
    allow_other_owner: bool = False,
) -> dict:
    """Rename a machine and/or change its approved capabilities.

    The capability set is the machine's authorisation surface, so this is the
    only way it moves after enrolment and every change is audited by the caller.
    Widening is deliberately an explicit act by a person (ADR-0066 §3: a wider
    surface is a new, visible request — never a silent escalation), and the
    gateway re-reads the stored set on every lease, so a withdrawal takes effect
    on the next job rather than at the credential's expiry.

    A revoked machine cannot be edited: resurrection happens by enrolling a new
    key, not by patching a retired row.
    """
    owner = None if allow_other_owner else actor_sub
    record = get_device(store, connection, device_id=device_id,
                        tenant_id=tenant_id, user_sub=owner)
    if record["status"] == "revoked":
        raise DeviceRegistryError(
            "Máy này đã bị thu hồi — hãy liên kết lại bằng khoá mới.",
            reason="conflict")

    name = record["display_name"]
    if display_name is not None:
        name = (display_name or "").strip()[:128]
        if not name:
            raise DeviceRegistryError("Tên máy không được rỗng.")
    caps = record["capabilities"]
    if capabilities is not None:
        try:
            caps = list(normalise_capabilities(capabilities))
        except DeviceCapabilityError as exc:
            raise DeviceRegistryError(str(exc)) from exc

    store._exec(
        connection,
        "UPDATE edge_devices SET display_name = ?, capabilities = ?, "
        "updated_at = NOW() WHERE device_id = ? AND tenant_id = ?",
        (name, store._json(list(caps)), device_id, tenant_id),
    )
    logger.info("device updated id=%s by=%s caps=%s", device_id, actor_sub, caps)
    return get_device(store, connection, device_id=device_id, tenant_id=tenant_id)


def touch_presence(store: Any, connection: Any, *, device_id: str) -> bool:
    """Record a heartbeat. Returns False when the machine is not `active`.

    A revoked machine's heartbeat must not keep it looking alive, so the status
    is part of the `WHERE` rather than something the caller is trusted to check
    first.
    """
    cursor = store._exec(
        connection,
        "UPDATE edge_devices SET last_seen_at = NOW(), updated_at = NOW() "
        "WHERE device_id = ? AND status = 'active'",
        (device_id,),
    )
    return bool(getattr(cursor, "rowcount", 0))


def active_by_key(store: Any, connection: Any, *, pubkey_ed25519: str) -> dict | None:
    """The link a machine key holds, in whatever tenant; ``None`` when it holds none.
    Locked: the caller is about to end it."""
    return _row(store._fetchone(
        connection,
        "SELECT device_id, tenant_id FROM edge_devices "
        "WHERE pubkey_fp = ? AND status <> 'revoked' FOR UPDATE",
        (pubkey_fingerprint(_decode_ed25519_pubkey(pubkey_ed25519)),),
    )) or None


def revoke(
    store: Any, connection: Any, *, tenant_id: str, device_id: str,
    actor_sub: str, reason: str = "", allow_other_owner: bool = False,
) -> dict:
    """Revoke a machine and stop its undelivered work, in one transaction.

    `allow_other_owner=False` (the default) means the caller may only revoke
    their own machine; the HTTP layer passes `True` only for an identity holding
    `devices.manage`. Both are audited by the caller.

    Idempotent: revoking an already-revoked machine returns the row unchanged
    rather than erroring, so a retried click is not a failure. The returned dict
    carries `cancelled_jobs` — how many pieces of work stopped being deliverable
    — because "revoke succeeded" and "nothing was still queued for it" are
    different facts and an operator needs both.
    """
    owner = None if allow_other_owner else actor_sub
    record = get_device(store, connection, device_id=device_id,
                        tenant_id=tenant_id, user_sub=owner)
    if record["status"] == "revoked":
        return {**record, "cancelled_jobs": 0}

    store._exec(
        connection,
        "UPDATE edge_devices SET status = 'revoked', revoked_at = NOW(), "
        "revoked_by = ?, revoke_reason = ?, updated_at = NOW() "
        "WHERE device_id = ? AND tenant_id = ?",
        (actor_sub, (reason or "")[:512], device_id, tenant_id),
    )
    # Same transaction: a machine that is revoked but still has queued work is
    # the window an attacker with a stolen laptop would use.
    cancelled = jobs_module.cancel_for_device(
        store, connection, device_id=device_id, tenant_id=tenant_id,
        reason=jobs_module.DEGRADE_DEVICE_REVOKED)
    # Also in the same transaction (ADR-0066 §5): deny the credential and retire
    # the machine's policy. Defence in depth — the gateway already refuses a
    # non-active device — but it is what makes "revoked" mean the same thing to
    # every reader, including one that only has the credential in front of it.
    denied = denylist_module.deny(
        store, connection, device_id=device_id,
        credential_kid=record.get("credential_kid"), reason=reason)
    retired = policy_module.retire_for_device(
        store, connection, tenant_id=tenant_id, device_id=device_id)
    logger.info("device revoked id=%s by=%s jobs_stopped=%s denylisted=%s "
                "packs_retired=%s", device_id, actor_sub, cancelled, denied,
                retired)
    refreshed = get_device(store, connection, device_id=device_id,
                           tenant_id=tenant_id)
    return {**refreshed, "cancelled_jobs": cancelled}


__all__ = [
    "PRESENCE_TTL_SECONDS",
    "STATUS_VALUES",
    "DeviceRegistryError",
    "active_by_key",
    "active_devices_for",
    "device_auth_material",
    "enroll",
    "get_device",
    "list_devices",
    "revoke",
    "set_credential_kid",
    "touch_presence",
    "update_device",
]
