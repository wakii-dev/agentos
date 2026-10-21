"""Identifiers for a linked machine and its work, plus the key fingerprint.

The shapes are not a local convention: `dev_[0-9a-f]{8,32}` and
`ej_[0-9a-f]{8,32}` are `pattern`s in `contracts/schemas/edge-job.schema.json`
and `edge-frame.schema.json`, and the generated Rust newtypes *validate* them
while deserialising. An id minted in a different shape would therefore be
rejected at the gateway boundary rather than travelling inward — so the mint and
the check live here, once, instead of being re-spelled at each call site.

Sixteen hex characters (64 bits of `os.urandom`) is the width the DDL comments
specify ("'dev_' + 16 hex").
"""
from __future__ import annotations

import hashlib
import re
import secrets

#: Accepted identifier shapes — copied from the JSON Schema `pattern`s so a
#: mismatch between the two sides is a test failure, not a runtime surprise.
DEVICE_ID_RE = re.compile(r"^dev_[0-9a-f]{8,32}$")
JOB_ID_RE = re.compile(r"^ej_[0-9a-f]{8,32}$")
#: Pairing id and credential `kid`. These two are NOT in a published schema —
#: the pairing id only ever appears in this service's own responses and the
#: credential kid travels as a JWT claim and in an `EdgeFrameRevoke.kid`, which
#: the contract types as a bounded string. Same shape as the others anyway, so
#: one reader can recognise all four.
PAIRING_ID_RE = re.compile(r"^pair_[0-9a-f]{8,32}$")
CREDENTIAL_KID_RE = re.compile(r"^dck_[0-9a-f]{8,32}$")
#: A form-submit confirmation (`edge_write_confirmations`) and a standing approval
#: (`edge_standing_approvals`) — spec mcp-enablement R-13. Both are `pattern`s in
#: `contracts/schemas/edge-frame.schema.json` (EdgeWriteApprovalRef) and the OpenAPI.
CONFIRMATION_ID_RE = re.compile(r"^dwc_[0-9a-f]{8,32}$")
STANDING_ID_RE = re.compile(r"^dsa_[0-9a-f]{8,32}$")

#: Width used when minting. Inside the schema's 8..32 range, matching the DDL.
_MINT_HEX = 16

#: Bytes of entropy in a pairing token. 32 bytes, base64url — this is a
#: bearer secret that redeems into a device credential, so it is sized like one
#: rather than like a human-typed code (the person clicks a deep link; nobody
#: transcribes it).
_PAIRING_TOKEN_BYTES = 32


def mint_device_id() -> str:
    """A fresh `dev_…` id. Server-minted: a machine never proposes its own id."""
    return f"dev_{secrets.token_hex(_MINT_HEX // 2)}"


def mint_job_id() -> str:
    """A fresh `ej_…` id."""
    return f"ej_{secrets.token_hex(_MINT_HEX // 2)}"


def mint_pairing_id() -> str:
    """A fresh `pair_…` id for one bootstrap token."""
    return f"pair_{secrets.token_hex(_MINT_HEX // 2)}"


def mint_credential_kid() -> str:
    """A fresh `dck_…` id naming ONE issued device credential.

    Per-credential, not per-signing-key: `edge_devices.credential_kid` is what a
    revocation denies (`edge_device_denylist`) and what an `EdgeFrameRevoke`
    tells the machine to wipe, so re-issuing a credential must produce a new
    value — otherwise revoking one machine's credential would deny every
    credential the same key ever signed.
    """
    return f"dck_{secrets.token_hex(_MINT_HEX // 2)}"


def mint_confirmation_id() -> str:
    """A fresh `dwc_…` id for one "may this machine submit this form?" ask."""
    return f"dwc_{secrets.token_hex(_MINT_HEX // 2)}"


def mint_standing_id() -> str:
    """A fresh `dsa_…` id for one standing approval."""
    return f"dsa_{secrets.token_hex(_MINT_HEX // 2)}"


def mint_pairing_token() -> str:
    """A fresh bootstrap token: the plaintext that only ever lives in the deep
    link the person clicks. Only its `sha256` is stored (`edge_pairings.
    token_hash`), so a database read cannot replay a pairing."""
    return secrets.token_urlsafe(_PAIRING_TOKEN_BYTES)


def token_fingerprint(token: str) -> str:
    """`sha256(token)` hex — the stored form of a pairing token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_device_id(value: object) -> bool:
    return isinstance(value, str) and bool(DEVICE_ID_RE.match(value))


def is_job_id(value: object) -> bool:
    return isinstance(value, str) and bool(JOB_ID_RE.match(value))


def is_credential_kid(value: object) -> bool:
    return isinstance(value, str) and bool(CREDENTIAL_KID_RE.match(value))


def pubkey_fingerprint(pubkey_b64url: str) -> str:
    """`sha256(pubkey)` in lower-case hex — the column that binds the credential.

    Computed over the **raw base64url text as presented**, deliberately: the
    fingerprint is a UNIQUE key used to recognise "this same machine enrolling
    again", so it has to be derived the same way every time without a decode
    step that could normalise two spellings of one key into one row (or, worse,
    fail on padding and let a duplicate through). Callers validate the key's
    length/alphabet first — see `registry._decode_ed25519_pubkey`.
    """
    return hashlib.sha256(pubkey_b64url.encode("utf-8")).hexdigest()


__all__ = [
    "CONFIRMATION_ID_RE",
    "CREDENTIAL_KID_RE",
    "DEVICE_ID_RE",
    "JOB_ID_RE",
    "PAIRING_ID_RE",
    "STANDING_ID_RE",
    "is_credential_kid",
    "is_device_id",
    "is_job_id",
    "mint_confirmation_id",
    "mint_credential_kid",
    "mint_device_id",
    "mint_job_id",
    "mint_pairing_id",
    "mint_pairing_token",
    "mint_standing_id",
    "pubkey_fingerprint",
    "token_fingerprint",
]
