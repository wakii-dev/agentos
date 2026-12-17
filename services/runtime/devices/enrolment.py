"""Enrolment: redeem a pairing, link the machine, hand back its credential.

Harness component (rules §0): **Governance** (who gets to run work on which
machine) + **Security** (proof of key possession, server-minted credential).

This is the whole of ``POST /devices/enroll`` in one transaction, so the HTTP
layer stays a mapping and the invariant below is expressible at all:

    consume the pairing → prove the key → create/refresh the device
    → mint the credential → pin it on the row → publish the policy pack

Either all of that lands or none of it does. A pairing consumed by a rolled-back
enrolment would be a token the person can never use again for a machine that was
never linked; a credential minted without being pinned on the row
(``edge_devices.credential_kid``) would be refused by the gateway for a machine
that enrolled perfectly well.

The three checks, and what each one is for
------------------------------------------
1. **The person.** The caller arrives with a Keycloak token, so ``user_sub`` is a
   verified identity, not an input (ADR-0066 §2: the pubkey is sent "cùng token
   Keycloak"). The pairing must belong to that same person.
2. **The pairing.** Single-use, ten minutes, bound to the person who asked for
   it (:mod:`services.runtime.devices.pairings`). A leaked deep link is not
   enough to attach a machine to somebody else's identity.
3. **The key.** ``proof`` is an Ed25519 signature over ``pairing_token || sub``
   made with the private half of the key being enrolled, so a stolen pairing
   token cannot register an attacker's key: they would also need the private key
   whose public half they are submitting — and the signature binds it to the
   person's own subject, so it cannot be replayed from another enrolment.

Why the policy pack is published here
-------------------------------------
The Cowork host fails closed: with no valid pack it denies every job. So a
machine that is linked but has no pack is linked and useless, and the person
would see "denied" with nothing to act on. Publishing the first device-scoped
pack inside the enrolment transaction makes "linked" and "able to work" the same
event. Allowed origins come from the tenant's own ``portal_catalog`` — the
server-owned registry of systems the platform logs into — not from anything the
machine said.
"""
from __future__ import annotations

import base64
import logging
from typing import Any
from urllib.parse import urlsplit

from . import credentials as credentials_module
from . import pairings as pairings_module
from . import policy_pack as policy_module
from . import registry as registry_module
from . import config as device_config

logger = logging.getLogger("agentos.runtime.devices.enrolment")


class DeviceEnrolmentError(RuntimeError):
    """A refused enrolment. ``reason`` ∈ {invalid, not_found, conflict, forbidden}."""

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        self.reason = reason
        super().__init__(message)


def _decode_b64(value: str) -> bytes | None:
    """base64url, padded or not. ``None`` when it is not base64 at all.

    Tolerant on the way in because the machine is a separate codebase and
    refusing a signature over its padding would be a confusing failure in a
    security path (the same posture as the gateway's ``decode_b64``). The length
    checks that follow are not tolerant.
    """
    text = (value or "").strip()
    if not text:
        return None
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        return None


def enrol_proof_payload(pairing_token: str, user_sub: str) -> bytes:
    """The bytes ``proof`` is made over: ``pairing_token || sub``, concatenated raw.

    Byte-for-byte the Cowork host's ``device.rs::enroll_proof_payload``. Stated
    in one function on each side so "what is signed" has exactly two
    implementations and a test can pin them together.
    """
    return pairing_token.encode("utf-8") + user_sub.encode("utf-8")


def replace_proof_payload(pairing_token: str, user_sub: str, new_pubkey: str) -> bytes:
    """What a machine's OLD key signs to leave the person it was linked to (#3346).
    Byte-for-byte the Cowork host's ``device.rs::replace_proof_payload``: bound to this
    enrolment's token, person and new key, and never mistaken for an enrolment proof."""
    return "\n".join(("replace", pairing_token, user_sub, new_pubkey)).encode("utf-8")


def verify_enrol_proof(
    *, pubkey_ed25519: str, proof: str, pairing_token: str, user_sub: str,
) -> bool:
    """Does ``proof`` prove possession of the key being enrolled?"""
    return _signed_with(pubkey_ed25519, proof, enrol_proof_payload(pairing_token, user_sub))


def _signed_with(pubkey_ed25519: str, proof: str, payload: bytes) -> bool:
    """Is ``proof`` a signature over ``payload`` by ``pubkey_ed25519``'s private half?

    ``verify`` on a strictly-decoded key: a key of the wrong length or a
    signature of the wrong length is a refusal, never an exception that reads as
    a server fault.
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key_bytes = _decode_b64(pubkey_ed25519)
    signature = _decode_b64(proof)
    if key_bytes is None or len(key_bytes) != 32:
        return False
    if signature is None or len(signature) != 64:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(key_bytes).verify(
            signature, payload)
    except (InvalidSignature, ValueError):
        return False
    return True


def tenant_origins(store: Any, connection: Any, *, tenant_id: str) -> list[str]:
    """Web origins the tenant's machines may act on, from ``portal_catalog``.

    The catalog is the platform's own registry of systems it logs into, so it is
    the generic answer to "where may a machine act" — no per-portal code, and
    nothing taken from the machine. A tenant with an empty catalog gets an empty
    allowlist, which denies browser jobs (``allowlist_miss``) instead of
    allowing them everywhere.

    Best-effort: a catalog read that fails must not stop a person linking their
    laptop. The consequence of an empty list is a denial the person can see and
    an operator can fix, which is the resolvable direction.
    """
    try:
        rows = store._fetchall(
            connection,
            "SELECT login_url FROM portal_catalog "
            "WHERE COALESCE(tenant_id, ?) = ? AND COALESCE(login_url, '') <> ''",
            (tenant_id, tenant_id),
        )
    except Exception as exc:  # noqa: BLE001 - see docstring
        logger.warning("portal catalog read failed for tenant=%s: %s",
                       tenant_id, exc)
        return []
    origins: set[str] = set()
    for row in rows:
        url = str(dict(row).get("login_url") or "")
        parts = urlsplit(url)
        # `^https?://[^/\s]+$` is the contract's pattern: scheme + authority,
        # nothing else. Anything that does not split into both is skipped rather
        # than guessed at.
        if parts.scheme in ("http", "https") and parts.netloc:
            origins.add(f"{parts.scheme}://{parts.netloc}")
    return sorted(origins)


def read_grant_origins(store: Any, connection: Any, *, tenant_id: str,
                       user_sub: str) -> list[str]:
    """Origins the owner's machines may READ only because the owner granted them (H9).

    The owner's live ``device_site_grants`` (:mod:`.site_grants`), minus what the
    tenant catalog already allows for every job: an origin in both lists needs no
    read-only marking. Sorted, so the signed pack is stable for the same grants.

    These are valid for **read-effect jobs only** — they travel in the pack as
    ``allowlist.read_origins``, apart from ``allowlist.origins``, never merged into it.
    """
    from . import site_grants as site_grants_module

    catalog = set(tenant_origins(store, connection, tenant_id=tenant_id))
    return [o for o in site_grants_module.read_origins_for(
        store, connection, tenant_id=tenant_id, user_sub=user_sub) if o not in catalog]


def republish_owner_packs(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
                          device_id: str | None = None) -> dict[str, int]:
    """Re-sign the device pack of every active machine of ``user_sub`` (or just
    ``device_id`` of them).

    The same publisher, scope and inputs as the folder-grant route
    (``routes_device_grants.replace_device_grants``): device scope, the machine's own
    capabilities, the tenant catalog origins, and ``grants=None`` so the folders a
    person picked are carried forward, never dropped. Returns ``{device_id:
    policy_version}``; the packs reach the machines on their next ``hello``.
    """
    from . import active_devices_for

    versions: dict[str, int] = {}
    origins = tenant_origins(store, connection, tenant_id=tenant_id)
    # An explicit list, never ``None``: a revoke must CLEAR the pack's read origins,
    # and ``None`` would carry the revoked one forward (policy_pack.publish).
    read = read_grant_origins(store, connection, tenant_id=tenant_id, user_sub=user_sub)
    for device in active_devices_for(store, connection, tenant_id=tenant_id,
                                     user_sub=user_sub, online_only=False):
        if device_id is not None and device["device_id"] != device_id:
            continue
        target = device["device_id"]
        pack = policy_module.publish(
            store, connection, tenant_id=tenant_id,
            scope_kind=policy_module.SCOPE_DEVICE, scope_ref=target,
            capabilities=device.get("capabilities"), user_sub=device["user_sub"],
            device_id=target, origins=origins, read_origins=read)
        versions[target] = int(pack["policy_version"])
    return versions


def _retire_replaced(store: Any, connection: Any, *, replaces: dict, pairing_token: str,
                     user_sub: str, new_pubkey: str) -> dict | None:
    """Retire the link this machine had with somebody else; the retired row, or ``None``
    when the server has no such active link (already removed: nothing in the way).

    The caller does not own that link and needs no right over it: the OLD key is the
    machine itself, which is all a person sitting at it can offer (#3346). The old row may
    be of another tenant, so it is revoked under its own."""
    old_key = replaces["pubkey_ed25519"]
    if not _signed_with(old_key, replaces["proof"],
                        replace_proof_payload(pairing_token, user_sub, new_pubkey)):
        raise DeviceEnrolmentError(
            "Không chứng minh được máy này đang giữ liên kết cũ. Anh chị thử liên kết lại.",
            reason="forbidden")
    row = registry_module.active_by_key(store, connection, pubkey_ed25519=old_key)
    if row is None:
        return None
    reason = "machine_linked_to_another_person"
    revoked = registry_module.revoke(
        store, connection, tenant_id=row["tenant_id"], device_id=row["device_id"],
        actor_sub=user_sub, reason=reason, allow_other_owner=True)
    return {**revoked, "tenant_id": row["tenant_id"], "revoke_reason": reason}


def enrol_with_pairing(
    store: Any,
    connection: Any,
    *,
    tenant_id: str,
    user_sub: str,
    pairing_token: str,
    pubkey_ed25519: str,
    proof: str,
    os_info: object = None,
    replaces: dict | None = None,
) -> dict:
    """Do the whole enrolment. Returns the ``DeviceEnrollResponse`` payload.

    The returned dict is exactly the published contract shape
    (``contracts/openapi/agentos-core.yaml#/components/schemas/DeviceEnrollResponse``,
    ``additionalProperties: false``) plus the device row under ``_device`` and the
    link it took the place of under ``_replaced`` (``None`` = none), for the caller's
    audit lines — the HTTP layer strips both before replying.
    """
    # 1. The pairing. Raises for unknown / used / expired / somebody else's.
    pairing = pairings_module.consume(
        store, connection, token=pairing_token, tenant_id=tenant_id,
        user_sub=user_sub)

    # 2. The key. Checked BEFORE the device row is written: a failed proof must
    # not leave a machine linked, and the pairing is already consumed in this
    # transaction, so a refusal here rolls the consumption back too.
    if not verify_enrol_proof(pubkey_ed25519=pubkey_ed25519, proof=proof,
                              pairing_token=pairing_token, user_sub=user_sub):
        raise DeviceEnrolmentError(
            "Chứng minh quyền sở hữu khoá của máy không hợp lệ — hãy thử liên "
            "kết lại từ Bàn làm việc.",
            reason="forbidden")

    replaced = _retire_replaced(
        store, connection, replaces=replaces, pairing_token=pairing_token,
        user_sub=user_sub, new_pubkey=pubkey_ed25519) if replaces else None

    # 3. The machine. `capabilities` comes from the pairing the PERSON asked for,
    # never from the enrolment body: the machine does not get to widen its own
    # surface at the moment it registers (ADR-0066 §3).
    device = registry_module.enroll(
        store, connection, tenant_id=tenant_id, user_sub=user_sub,
        pubkey_ed25519=pubkey_ed25519,
        display_name=pairing.get("display_name") or "",
        os_info=os_info, capabilities=pairing.get("requested_caps"))
    device_id = device["device_id"]

    # 4. The credential, pinned on the row in the same transaction.
    minted = credentials_module.mint_device_credential(
        device_id=device_id, tenant_id=tenant_id, user_sub=user_sub,
        pubkey_fp=device["pubkey_fp"], capabilities=device.get("capabilities"))
    registry_module.set_credential_kid(
        store, connection, device_id=device_id,
        credential_kid=minted["credential_kid"])
    pairings_module.attach_device(
        store, connection, pairing_id=pairing["pairing_id"], device_id=device_id)

    # 5. The policy. Without it the machine is linked and denies every job.
    policy_module.publish(
        store, connection, tenant_id=tenant_id,
        scope_kind=policy_module.SCOPE_DEVICE, scope_ref=device_id,
        capabilities=device.get("capabilities"), user_sub=user_sub,
        device_id=device_id,
        origins=tenant_origins(store, connection, tenant_id=tenant_id),
        read_origins=read_grant_origins(store, connection, tenant_id=tenant_id,
                                        user_sub=user_sub))

    logger.info("device enrolled via pairing device=%s pairing=%s", device_id,
                pairing["pairing_id"])
    return {
        "device_id": device_id,
        "status": device["status"],
        "approved_caps": list(device.get("capabilities") or []),
        "device_credential": minted["credential"],
        "credential_kid": minted["credential_kid"],
        "expires_at": minted["expires_at"],
        "gateway_url": device_config.gateway_url(),
        "server_signing_pubkey": credentials_module.signing_public_key_b64(),
        "_device": {**device, "credential_kid": minted["credential_kid"]},
        "_replaced": replaced,
    }


__all__ = [
    "DeviceEnrolmentError",
    "enrol_proof_payload",
    "enrol_with_pairing",
    "read_grant_origins",
    "replace_proof_payload",
    "republish_owner_packs",
    "tenant_origins",
    "verify_enrol_proof",
]
