"""The Edge signing key: device credentials and the policy-pack signature.

Harness component (rules §0): **Security**. One signer, one place.

Why EdDSA and not an HMAC
-------------------------
ADR-0066 §3 and alternative A7 are explicit: the device credential is an
**EdDSA-signed JWT**, never HMAC/HS256. With a symmetric key every party that
can *verify* can also *mint*, so a compromised gateway pod could issue itself a
credential for any machine. Here the core holds the private seed and the gateway
only ever receives the public half — a verifier that cannot forge.

``services/api/_ws_ticket.py`` (HMAC-SHA256 WS ticket) is the symmetric
precedent this must NOT spread to (board review §8 line 21).

What a credential says, and what it does not
--------------------------------------------
``mint_device_credential`` returns a compact JWT:

* header ``{"alg":"EdDSA","kid":"<signing kid>"}`` — selects the **signing** key,
  so a rotation is identifiable on the wire;
* claims ``{iss, aud, sub, exp, iat, jti, device_id, tenant_id, pubkey_fp, caps}``.

``jti`` is the **credential** kid (``dck_…``): it names this one issued
credential and is stored on ``edge_devices.credential_kid``. The gateway checks
``jti`` against that column, so re-enrolling a machine instantly invalidates the
previous credential, and ``EdgeFrameRevoke.kid`` can tell the machine exactly
which sealed secrets to wipe (ADR-0066 §5).

``caps`` is carried for the machine's own UI only. It is **not** an
authorisation: the server re-reads ``edge_devices.capabilities`` on every lease
(``jobs.lease_next``), so a credential cannot outlive a capability that was
withdrawn.

Verification lives on the other side
------------------------------------
Nothing here verifies a credential for the channel — the Rust gateway does that
(``services/edge-gateway/src/auth.rs::CredentialVerifier``) with the public key
from ``AGENTOS_EDGE_SIGNING_KEY``'s pair. :func:`verify_device_credential` exists
so a test can prove the two sides agree on claim names and on the signature, and
it is the function the handoff points at for the byte-exact contract.
"""
from __future__ import annotations

import base64
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from . import config as device_config
from .ids import mint_credential_kid

logger = logging.getLogger("agentos.runtime.devices.credentials")

#: Who issued the credential. A constant, and part of the verified claim set:
#: the gateway pins `iss`, so a JWT signed by some other EdDSA key for some
#: other purpose cannot be presented as a device credential.
ISSUER = "agentos-edge"
#: Who it is for. The channel is the only audience there is.
AUDIENCE = "agentos-edge-gateway"
#: The only accepted algorithm. Pinned on both sides: `alg` is attacker-supplied
#: and must never select the verification path.
ALGORITHM = "EdDSA"


class DeviceCredentialError(RuntimeError):
    """A credential that could not be minted or did not verify."""


def _signing_key() -> Any:
    """The Ed25519 private key from configuration. Raises when unusable."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.from_private_bytes(device_config.signing_seed())


def signing_public_key_b64() -> str:
    """The **public** half, base64url unpadded — the ``server_signing_pubkey``
    handed to a machine at enrolment so it can verify a policy pack.

    Unpadded base64url because that is the one spelling the Cowork host decodes
    (``apps/cowork/src-tauri/src/device.rs::B64`` is ``URL_SAFE_NO_PAD``) and the
    one ``jsonwebtoken``'s ``DecodingKey::from_ed_components`` expects.
    """
    from cryptography.hazmat.primitives.serialization import (
        Encoding, PublicFormat,
    )

    raw = _signing_key().public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw)
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def sign_bytes(payload: bytes) -> str:
    """Ed25519 over ``payload``, base64url unpadded.

    The primitive behind the policy-pack signature. Separate from the JWT path
    because a pack is signed as canonical JSON, not as a JWT — but with the SAME
    key, so one rotation covers both.
    """
    signature = _signing_key().sign(payload)
    return base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")


def mint_device_credential(
    *,
    device_id: str,
    tenant_id: str,
    user_sub: str,
    pubkey_fp: str,
    capabilities: Any = None,
    ttl_hours: int | None = None,
) -> dict:
    """``{credential, credential_kid, expires_at}`` for one machine.

    The caller stores ``credential_kid`` on the device row **in the same
    transaction** as the enrolment; a credential whose kid is not the row's
    current one is refused by the gateway, which is what makes re-enrolment and
    revocation immediate.
    """
    import jwt

    if not device_id or not tenant_id or not user_sub or not pubkey_fp:
        raise DeviceCredentialError(
            "Thiếu thông tin để cấp chứng thư cho máy "
            "(device_id/tenant_id/user_sub/pubkey_fp).")
    hours = int(ttl_hours or device_config.credential_ttl_hours())
    issued = datetime.now(timezone.utc).replace(microsecond=0)
    expires = issued + timedelta(hours=hours)
    credential_kid = mint_credential_kid()
    caps = [c for c in (capabilities or []) if isinstance(c, str)]

    try:
        token = jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "sub": user_sub,
                "iat": int(issued.timestamp()),
                "exp": int(expires.timestamp()),
                "jti": credential_kid,
                "device_id": device_id,
                "tenant_id": tenant_id,
                "pubkey_fp": pubkey_fp,
                "caps": caps,
            },
            _signing_key(),
            algorithm=ALGORITHM,
            headers={"kid": device_config.signing_kid()},
        )
    except device_config.EdgeConfigError:
        raise
    except Exception as exc:  # noqa: BLE001 - surfaced as a typed failure below
        raise DeviceCredentialError(
            f"Không cấp được chứng thư cho máy: {exc}") from exc

    logger.info("device credential minted device=%s kid=%s ttl_h=%s",
                device_id, credential_kid, hours)
    return {
        "credential": token,
        "credential_kid": credential_kid,
        # ISO 8601 UTC, the shape `DeviceEnrollResponse.expires_at` declares.
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
    }


def verify_device_credential(token: str, *, public_key_b64: str | None = None) -> dict:
    """Verify + decode a credential the way the gateway does. Returns the claims.

    Present so the Python side can prove, in a test, that what it mints is what
    the Rust gateway accepts: same algorithm, same pinned ``iss``/``aud``, same
    claim names. Production verification happens in the gateway.
    """
    import jwt

    key_b64 = public_key_b64 or signing_public_key_b64()
    padded = key_b64 + "=" * (-len(key_b64) % 4)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    public_key = Ed25519PublicKey.from_public_bytes(
        base64.urlsafe_b64decode(padded))
    try:
        return jwt.decode(
            token, public_key, algorithms=[ALGORITHM], audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "jti"],
                     "verify_aud": True, "verify_iss": True},
        )
    except Exception as exc:  # noqa: BLE001 - one typed failure for every cause
        raise DeviceCredentialError(
            f"Chứng thư của máy không hợp lệ: {exc}") from exc


__all__ = [
    "ALGORITHM",
    "AUDIENCE",
    "ISSUER",
    "DeviceCredentialError",
    "mint_device_credential",
    "sign_bytes",
    "signing_public_key_b64",
    "verify_device_credential",
]
