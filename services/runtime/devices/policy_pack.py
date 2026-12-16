"""The signed policy pack a machine enforces locally (ADR-0066 §3, T-12 seam).

Harness component (rules §0): **Governance** (what a machine may do) +
**Security** (the signature, and the deny-by-default posture).

Why the server owns this
------------------------
The Cowork host fails **closed**: with no valid pack it denies every job
(``apps/cowork/src-tauri/src/policy.rs``, and the pack is ``null`` in a bare
``hello``). So "the machine can run the step" is not a property of the machine —
it is a signed statement from the server, and this module is the only place that
statement is produced. ``edge_policy_packs`` is its record; the document in the
``policy`` column is validated against ``contracts/schemas/policy-pack.schema.json``,
which is the single owner of the shape (B-P1-04).

The signature, byte for byte
----------------------------
``signature`` covers the pack **with its own ``signature`` member removed**,
serialised canonically:

    json.dumps(pack, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

That exact form is what the host re-creates
(``policy.rs::canonical_json`` / ``signing_payload``), so the two sides either
agree or verification fails for the right reason. Ed25519 with the Edge signing
key (:mod:`services.runtime.devices.credentials`), ``alg`` pinned to
``Ed25519``, ``kid`` naming the key — never the shared vault key, so one
compromised pod cannot mint policy for every machine.

What a default pack grants, and what it does not
------------------------------------------------
:func:`build_pack` starts from the machine's **approved capabilities** and
nothing else:

* ``grants`` — empty. No directory is readable until a person picks one in a
  native folder dialog, which is the only way a grant can ever appear
  (``grant_miss`` until then). Web content cannot widen it.
* ``allowlist.origins`` — only the origins the tenant's recordings actually use,
  passed in by the caller; empty means a browser job is denied
  (``allowlist_miss``) rather than allowed everywhere.
* ``allowlist.read_origins`` — the origins the machine's OWNER granted for
  **read** jobs only (``device_site_grants``, spec cowork-sheet-row-enrich H9).
  Kept apart from ``origins`` on purpose: merged, a write job could act on a site
  the person only agreed to read. Omitted when empty, so the pack of a person
  with no site grant is byte-identical to before the field existed.
* ``max_level`` — ``L2``. L3 and above is never auto-approved on a machine, so
  the cap states that in data instead of relying on the host to remember.
* ``approval.write_effects`` — ``grant`` for a machine approved for
  ``file.write``, ``deny`` for one that is not. ``grant`` does not mean "write
  anywhere": the host grant-checks **every** write path first, so it only ever
  authorises a write that lands inside a folder the person picked in a native
  dialog (``read_write``). Writing outside the grants is still ``grant_miss``,
  and a delete or an outbound send still asks a person.

Why ``grant`` and not ``ask`` (B 2026-10-18, spec ``v3-stage3-unblock`` O-2)
---------------------------------------------------------------------------
``ask`` suspends the job for the native approval window, which is the right
answer for an effect nobody authorised in advance — and it stays in the
vocabulary for exactly that. But a download into a granted folder was already
authorised **twice**: somebody approved ``file.write`` for this machine, and
somebody picked that folder. Emitting ``ask`` there made every scheduled
download unrunnable (no person is sitting at the machine at 2am) while adding no
decision a person had not already made — the failure the review pinned as F-1 /
TD-0499. So the pack now says what is true: the grants are the authorisation.

``policy_version`` is monotonic per scope and the host refuses a pack whose
version went backwards, so :func:`publish` derives the next value from the table
rather than taking it from a caller.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from . import config as device_config
from . import credentials as credentials_module
from .capabilities import (
    CAPABILITY_DESKTOP_ACTION, CAPABILITY_FILE_WRITE, CAPABILITY_REPLAY_WEB,
)
from .features import with_upload_hosts

logger = logging.getLogger("agentos.runtime.devices.policy_pack")

#: Delegation ceiling on a user's machine. L3+ is never auto-approved there
#: (`PolicyPackDelegationLevel`), so the pack says L2 and the host enforces it.
DEFAULT_MAX_LEVEL = 2

#: What to do with a write effect, the three values
#: ``policy-pack.schema.json`` admits. ``grant`` = the folders the person handed
#: over are the authorisation (the host still refuses every path outside them);
#: ``ask`` = suspend the job for the native approval window; ``deny`` = refuse.
#: ``ask`` is kept because the host honours it and the approval round-trip
#: (TD-0480) is what will emit it — a default pack never does.
APPROVAL_GRANT = "grant"
APPROVAL_ASK = "ask"
APPROVAL_DENY = "deny"

#: How long the native approval window waits before the job degrades to a
#: resolvable state. Long enough to notice a window, short enough that a job
#: does not sit on a lease all afternoon.
DEFAULT_OVERLAY_TIMEOUT_SECONDS = 120

#: Scope kinds `edge_policy_packs.scope_kind` accepts.
SCOPE_TENANT = "tenant"
SCOPE_USER = "user"
SCOPE_DEVICE = "device"


class DevicePolicyError(RuntimeError):
    """A pack that could not be built, signed or published."""


def canonical_json(document: dict) -> str:
    """The exact serialisation the signature covers.

    Not a detail: ``ensure_ascii=False`` keeps Vietnamese folder names as UTF-8
    bytes, which is what the host hashes. Turning it on would make every pack
    with a non-ASCII grant fail verification — and it would fail as "bad
    signature", which is the least diagnosable failure there is.
    """
    return json.dumps(document, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def signing_payload(document: dict) -> bytes:
    """The bytes to sign: the pack without ``signature``, canonically encoded."""
    body = {k: v for k, v in document.items() if k != "signature"}
    return canonical_json(body).encode("utf-8")


def build_pack(
    *,
    tenant_id: str,
    policy_version: int,
    capabilities: Any = None,
    user_sub: str | None = None,
    device_id: str | None = None,
    grants: list[dict] | None = None,
    origins: list[str] | None = None,
    apps: list[str] | None = None,
    read_origins: list[str] | None = None,
    max_level: int = DEFAULT_MAX_LEVEL,
    ttl_hours: int | None = None,
) -> dict:
    """An **unsigned** pack document for one scope. Pure: no I/O, no clock drift.

    ``capabilities`` narrows the pack to what the machine was actually approved
    for: a machine without ``file.write`` gets ``approval.write_effects="deny"``
    (asking a person to approve a write the machine may not perform would be a
    dead end), and one without ``desktop_action`` gets an empty ``apps`` list.
    A machine that **does** hold ``file.write`` gets ``grant``: writes inside
    the folders a person picked proceed, writes anywhere else are still refused
    by the host's grant check, which runs before it reads this field.

    ``read_origins`` (H9) lands in ``allowlist.read_origins`` minus whatever
    ``origins`` already allows for every job, only for a machine that may browse,
    and only when something is left — absent means "no read-only origin".
    """
    if not tenant_id:
        raise DevicePolicyError("Pack chính sách phải thuộc một đơn vị (tenant).")
    if int(policy_version) < 1:
        raise DevicePolicyError("policy_version phải >= 1.")
    held = {c for c in (capabilities or []) if isinstance(c, str)}
    issued = datetime.now(timezone.utc).replace(microsecond=0)
    expires = issued + timedelta(
        hours=int(ttl_hours or device_config.policy_ttl_hours()))

    may_write = CAPABILITY_FILE_WRITE in held
    may_desktop = CAPABILITY_DESKTOP_ACTION in held
    may_browse = CAPABILITY_REPLAY_WEB in held or "record_web" in held

    allowlist: dict[str, list[str]] = {
        "origins": sorted({o for o in (origins or []) if isinstance(o, str)})
        if may_browse else [],
        "apps": sorted({a for a in (apps or []) if isinstance(a, str)})
        if may_desktop else [],
    }
    read_only = sorted({o for o in (read_origins or []) if isinstance(o, str)}
                       - set(allowlist["origins"]))
    if may_browse and read_only:
        allowlist["read_origins"] = read_only

    return {
        "policy_version": int(policy_version),
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "tenant_id": tenant_id,
        "scope": {"user_sub": user_sub, "device_id": device_id},
        # Deny-by-default: a folder appears here only after a person picked it
        # in a native dialog. An empty list is the correct, safe starting state.
        "grants": list(grants or []),
        "allowlist": allowlist,
        "max_level": int(max_level),
        "approval": {
            "write_effects": APPROVAL_GRANT if may_write else APPROVAL_DENY,
            "allow_vision_fallback": False,
            "overlay_timeout_s": DEFAULT_OVERLAY_TIMEOUT_SECONDS,
        },
        # No DSL rules in this slice: the capability set, the grants and the
        # allowlist are the whole decision surface today. An empty array is the
        # contract's "no extra rules", not a missing field.
        "rules": [],
    }


def sign_pack(document: dict) -> dict:
    """Return ``document`` with a detached Ed25519 ``signature`` attached."""
    signature = credentials_module.sign_bytes(signing_payload(document))
    return {
        **{k: v for k, v in document.items() if k != "signature"},
        "signature": {
            "alg": "Ed25519",
            "kid": device_config.signing_kid(),
            "sig": signature,
        },
    }


def verify_pack(document: dict, *, public_key_b64: str | None = None) -> bool:
    """Does this pack's signature check out? Used by tests and by diagnostics.

    The production verifier is the Cowork host, in Rust. This function exists so
    a test can prove the canonical form and the key agree across the language
    boundary — if it ever disagrees with ``policy.rs``, one of the two is wrong
    and a red test says which.
    """
    import base64

    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    signature = (document or {}).get("signature") or {}
    if signature.get("alg") != "Ed25519" or not signature.get("sig"):
        return False
    key_b64 = public_key_b64 or credentials_module.signing_public_key_b64()
    try:
        key = Ed25519PublicKey.from_public_bytes(
            base64.urlsafe_b64decode(key_b64 + "=" * (-len(key_b64) % 4)))
        raw = base64.urlsafe_b64decode(
            str(signature["sig"]) + "=" * (-len(str(signature["sig"])) % 4))
        key.verify(raw, signing_payload(document))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def _decode_policy(record: Any, *, scope_kind: str, scope_ref: str) -> dict | None:
    """The ``policy`` column of one row as a dict, or ``None``.

    The column is JSONB, so psycopg hands back a dict; the string branch is for
    a store that returns text. Unreadable JSON is ``None`` — the fail-closed
    direction, because the only thing a caller does with a pack it cannot read
    is deny.
    """
    if record is None:
        return None
    policy = dict(record).get("policy")
    if isinstance(policy, str):
        try:
            policy = json.loads(policy)
        except json.JSONDecodeError:  # pragma: no cover - column is JSONB
            logger.warning("policy pack for %s/%s is not valid JSON", scope_kind,
                           scope_ref)
            return None
    return policy if isinstance(policy, dict) else None


def scope_pack(
    store: Any, connection: Any, *, tenant_id: str, scope_kind: str,
    scope_ref: str,
) -> dict | None:
    """The active pack of ONE exact scope, or ``None``.

    Different question from :func:`active_pack`, which walks device → user →
    tenant and answers "what is in force for this machine". This one is "what
    does this scope currently say", which is what a publisher needs in order not
    to drop what the previous publisher put there.
    """
    record = store._fetchone(
        connection,
        "SELECT policy FROM edge_policy_packs "
        "WHERE tenant_id = ? AND scope_kind = ? AND scope_ref = ? "
        "  AND status = 'active' ORDER BY version DESC LIMIT 1",
        (tenant_id, scope_kind, scope_ref),
    )
    return _decode_policy(record, scope_kind=scope_kind, scope_ref=scope_ref)


def _lock_scope(store: Any, connection: Any, *, tenant_id: str, scope_kind: str,
                scope_ref: str) -> None:
    """Serialise every writer of one scope (publish, renewal, retire) until the
    caller's transaction ends, so none acts on a version another has replaced."""
    store._exec(connection, "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))",
                (f"edge_policy_pack:{tenant_id}:{scope_kind}:{scope_ref}",))


def _next_version(
    store: Any, connection: Any, *, tenant_id: str, scope_kind: str, scope_ref: str,
) -> int:
    """``MAX(version) + 1`` for one scope (retired rows count: the host would read a
    reused number as a rollback), taken under :func:`_lock_scope`."""
    _lock_scope(store, connection, tenant_id=tenant_id, scope_kind=scope_kind,
                scope_ref=scope_ref)
    current = store._fetchone(
        connection,
        "SELECT COALESCE(MAX(version), 0) AS version FROM edge_policy_packs "
        "WHERE tenant_id = ? AND scope_kind = ? AND scope_ref = ?",
        (tenant_id, scope_kind, scope_ref),
    )
    return int(dict(current or {}).get("version") or 0) + 1


def _store_signed(
    store: Any, connection: Any, *, tenant_id: str, scope_kind: str,
    scope_ref: str, signed: dict, created_by: str,
) -> None:
    """Retire the scope's active pack and insert ``signed`` as the new one.

    The ONE write path for a new version — :func:`publish` (``'server'``) and
    :mod:`.policy_renewal` (``'renewal'``). Caller's transaction.
    """
    store._exec(
        connection,
        "UPDATE edge_policy_packs SET status = 'retired' "
        "WHERE tenant_id = ? AND scope_kind = ? AND scope_ref = ? "
        "  AND status = 'active'",
        (tenant_id, scope_kind, scope_ref),
    )
    store._exec(
        connection,
        "INSERT INTO edge_policy_packs "
        "(pack_id, tenant_id, scope_kind, scope_ref, version, policy, "
        " signature, signing_kid, status, created_by) "
        "VALUES (?,?,?,?,?,?,?,?, 'active', ?)",
        (f"epp_{uuid4().hex[:12]}", tenant_id, scope_kind, scope_ref,
         int(signed["policy_version"]), store._json(signed),
         signed["signature"]["sig"], signed["signature"]["kid"], created_by),
    )


def publish(
    store: Any,
    connection: Any,
    *,
    tenant_id: str,
    scope_kind: str,
    scope_ref: str,
    capabilities: Any = None,
    user_sub: str | None = None,
    device_id: str | None = None,
    grants: list[dict] | None = None,
    origins: list[str] | None = None,
    apps: list[str] | None = None,
    read_origins: list[str] | None = None,
) -> dict:
    """Build, sign and store the next pack for a scope. Returns the signed pack.

    The previous pack for the same scope is retired in the same transaction, so
    "which pack is active" has exactly one answer; ``policy_version`` is derived
    from the table (``MAX + 1``) because the host refuses a version that moved
    backwards and a caller-supplied number could do exactly that.

    ``grants=None`` means **"I am not the publisher that decides folders"**, and
    the folders already in force for this scope are carried forward; ``grants=[]``
    means "take them all back" and is honoured. The distinction is load-bearing:
    a pack is replaced whole, so without it every publisher that does not restate
    the grants — changing a capability, renaming a machine — would silently
    revoke the folders a person picked, and the next ``file_read`` step would
    degrade with ``grant_miss`` that nobody decided
    (`routes_device_grants.py` is the only caller that passes a list).

    ``read_origins`` follows the same rule for the same reason: ``None`` carries the
    scope's ``allowlist.read_origins`` forward (a capability change or a folder
    grant knows nothing about site grants), a list — even ``[]`` — replaces it
    (the site-grant publishers in :mod:`.enrolment` always pass one).
    """
    if scope_kind not in (SCOPE_TENANT, SCOPE_USER, SCOPE_DEVICE):
        raise DevicePolicyError(f"scope_kind không hợp lệ: {scope_kind!r}.")
    if not scope_ref:
        raise DevicePolicyError("scope_ref không được rỗng.")

    next_version = _next_version(store, connection, tenant_id=tenant_id,
                                 scope_kind=scope_kind, scope_ref=scope_ref)

    if grants is None or read_origins is None:
        previous = scope_pack(store, connection, tenant_id=tenant_id,
                              scope_kind=scope_kind, scope_ref=scope_ref) or {}
        if grants is None:
            inherited = previous.get("grants")
            grants = [g for g in inherited if isinstance(g, dict)] \
                if isinstance(inherited, list) else []
        if read_origins is None:
            allowlist = previous.get("allowlist")
            kept = allowlist.get("read_origins") if isinstance(allowlist, dict) else None
            read_origins = [o for o in kept if isinstance(o, str)] \
                if isinstance(kept, list) else []

    signed = sign_pack(with_upload_hosts(store, connection, build_pack(
        tenant_id=tenant_id, policy_version=next_version, capabilities=capabilities,
        user_sub=user_sub, device_id=device_id, grants=grants, origins=origins, apps=apps,
        read_origins=read_origins)))

    _store_signed(store, connection, tenant_id=tenant_id, scope_kind=scope_kind,
                  scope_ref=scope_ref, signed=signed, created_by="server")
    logger.info("policy pack published scope=%s/%s version=%s", scope_kind,
                scope_ref, next_version)
    return signed


def active_pack(
    store: Any, connection: Any, *, tenant_id: str, device_id: str,
    user_sub: str | None = None,
) -> dict | None:
    """The pack in force for one machine, most specific scope first.

    Device → user → tenant. The first one found wins rather than being merged:
    a merge would have to re-implement "the stricter rule wins" on this side as
    well as in the host, and two implementations of a precedence rule is how a
    machine ends up with a looser policy than anybody intended.
    """
    found = in_force(store, connection, tenant_id=tenant_id, device_id=device_id,
                     user_sub=user_sub)
    return found[2] if found else None


def in_force(
    store: Any, connection: Any, *, tenant_id: str, device_id: str,
    user_sub: str | None = None,
) -> tuple[str, str, dict | None] | None:
    """``(scope_kind, scope_ref, pack)`` in force — THE device → user → tenant walk
    (the renewal needs WHICH scope). An unreadable row gives ``pack=None`` and still
    stops the walk: falling through could hand the machine a LOOSER pack.
    """
    for scope_kind, scope_ref in (
        (SCOPE_DEVICE, device_id),
        (SCOPE_USER, user_sub or ""),
        (SCOPE_TENANT, tenant_id),
    ):
        if not scope_ref:
            continue
        record = store._fetchone(
            connection,
            "SELECT policy FROM edge_policy_packs "
            "WHERE tenant_id = ? AND scope_kind = ? AND scope_ref = ? "
            "  AND status = 'active' ORDER BY version DESC LIMIT 1",
            (tenant_id, scope_kind, scope_ref),
        )
        if record is None:
            continue
        return scope_kind, scope_ref, _decode_policy(
            record, scope_kind=scope_kind, scope_ref=scope_ref)
    return None


def retire_for_device(
    store: Any, connection: Any, *, tenant_id: str, device_id: str,
) -> int:
    """Retire the device-scoped packs of a revoked machine. Returns how many.

    Part of revocation: a retired pack is not handed out again, so a machine
    that somehow reconnects gets ``null`` — which denies every job — instead of
    the policy it held before it was retired. Under the scope lock, so a renewal
    in flight is either retired here too or finds nothing left to renew.
    """
    _lock_scope(store, connection, tenant_id=tenant_id, scope_kind=SCOPE_DEVICE,
                scope_ref=device_id)
    cursor = store._exec(
        connection,
        "UPDATE edge_policy_packs SET status = 'retired' "
        "WHERE tenant_id = ? AND scope_kind = ? AND scope_ref = ? "
        "  AND status = 'active'",
        (tenant_id, SCOPE_DEVICE, device_id),
    )
    return int(getattr(cursor, "rowcount", 0) or 0)


__all__ = [
    "APPROVAL_ASK",
    "APPROVAL_DENY",
    "APPROVAL_GRANT",
    "DEFAULT_MAX_LEVEL",
    "DEFAULT_OVERLAY_TIMEOUT_SECONDS",
    "DevicePolicyError",
    "SCOPE_DEVICE",
    "SCOPE_TENANT",
    "SCOPE_USER",
    "active_pack",
    "build_pack",
    "canonical_json",
    "in_force",
    "publish",
    "retire_for_device",
    "scope_pack",
    "sign_pack",
    "signing_payload",
    "verify_pack",
]
