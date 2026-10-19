"""The credential denylist — ``edge_device_denylist``, one owner.

Harness component (rules §0): **Security**.

Why a table and not only a status check
---------------------------------------
A revoked machine is already refused by its ``edge_devices.status``, and the
gateway re-reads that on every presence beat. The denylist answers a different
question: *is this credential, the one in my hand right now, still allowed?* —
which is what you need when the only thing in front of you is a signed token
(ADR-0066 §5: "device credential vào denylist Redis + PG"). Keeping it separate
means a reader that has the credential but not the row still reaches the same
verdict, instead of two code paths disagreeing about what "revoked" means.

Keyed on the **credential** kid (``dck_…``), never on the signing key or the
machine's public key: one machine can be issued several credentials over its
life, and denying the key that signed them would deny every credential for every
machine.

The window
----------
``expires_at`` bounds each row: past the credential's own expiry there is nothing
to deny, so the entry is inert and a cleanup can drop it. :func:`deny` sets it
from the configured credential TTL — an **over**-estimate, since the device row
does not keep the credential's exact expiry. That is the safe direction: a row
that lingers a little denies something already dead, while one that disappears
early would let a live credential back in.
"""
from __future__ import annotations

import logging
from typing import Any

from . import config as device_config
from .ids import is_credential_kid

logger = logging.getLogger("agentos.runtime.devices.denylist")


def deny(
    store: Any, connection: Any, *, device_id: str,
    credential_kid: object, reason: str = "",
) -> bool:
    """Deny a machine's credential. Returns whether a row landed.

    Idempotent (``ON CONFLICT DO NOTHING``): revoking twice is an ordinary thing
    for a person to do, and the first denial is the one that counts.

    A machine that never received a credential has nothing to deny, and that is
    **not** an error — revoking a freshly-paired-but-never-connected laptop is a
    perfectly reasonable thing to do, and raising here would make the whole
    revocation fail for a machine that was never a risk.
    """
    if not is_credential_kid(credential_kid):
        return False
    store._exec(
        connection,
        "INSERT INTO edge_device_denylist "
        "(credential_kid, device_id, reason, expires_at) "
        "VALUES (?,?,?, NOW() + make_interval(hours => ?)) "
        "ON CONFLICT (credential_kid) DO NOTHING",
        (credential_kid, device_id, (reason or "revoked")[:512],
         device_config.credential_ttl_hours()),
    )
    logger.info("credential denylisted kid=%s device=%s", credential_kid,
                device_id)
    return True


def is_denied(store: Any, connection: Any, *, credential_kid: str) -> bool:
    """Is this credential denied and still inside its window?

    A malformed kid is "not denied" rather than an error: the caller's next check
    (does it match the device row?) refuses it anyway, and raising here would
    turn a garbage token into a 500 instead of a 401.
    """
    if not is_credential_kid(credential_kid):
        return False
    record = store._fetchone(
        connection,
        "SELECT 1 AS hit FROM edge_device_denylist "
        "WHERE credential_kid = ? AND expires_at > NOW()",
        (credential_kid,),
    )
    return record is not None


def purge_expired(store: Any, connection: Any) -> int:
    """Drop inert rows. Returns how many.

    Not tenant-scoped: a credential kid is globally unique and an expired entry
    denies nothing, so there is no isolation question to answer here. Kept beside
    the two live operations so "what happens at ``expires_at``" has one home.
    """
    cursor = store._exec(
        connection,
        "DELETE FROM edge_device_denylist WHERE expires_at <= NOW()",
    )
    return int(getattr(cursor, "rowcount", 0) or 0)


__all__ = ["deny", "is_denied", "purge_expired"]
