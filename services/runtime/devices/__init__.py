"""Linked user machines and the work handed to them — the generic tier (ch.5).

This package is the ONE place the server reasons about a paired workstation. It
owns the `edge_devices` / `edge_jobs` tables created by
`migrations/_core_ddl_edge.py` and nothing else owns them: the HTTP surface
(`services/api/routes_devices.py`), the placement seam
(`services/runtime/activities/edge_dispatch.py`) and the Rust Edge Gateway (over
the internal HTTP surface) all go through the functions here, so there is exactly
one definition of "which machine may run this".

Module map
----------

| Module | Owns |
|---|---|
| [`ids`] | minting and validating `dev_…` / `ej_…` / `pair_…` / `dck_…` identifiers |
| [`config`] | every read of the environment, once (signing key, TTLs, gateway URL) |
| [`capabilities`] | the closed capability vocabulary a machine may be granted |
| [`pairings`] | the ten-minute, single-use bootstrap token |
| [`credentials`] | the EdDSA device credential and the one signing key |
| [`denylist`] | revoked credentials — `edge_device_denylist` |
| [`enrolment`] | redeem a pairing → device + credential + first policy pack |
| [`policy_pack`] | the signed rule set a machine enforces locally |
| [`registry`] | enroll / list / patch / revoke / presence of a machine |
| [`registry_read`] | the roster's read side (get / list / BYOT lookup / auth read), re-exported by `registry` |
| [`jobs`] | the per-device outbox: create, lease, report, requeue |
| [`channel_seq`] | per-machine frame seqs: numbered lease, resume, ack (D-6) |
| [`artifacts`] | the server-minted object key + presigned PUT for a result |

The invariants, because they are the reason this package exists
---------------------------------------------------------------

1. **BYOT routing.** A job is only ever offered to a machine belonging to the
   person who started the shift (`runs.initiator` = `user:<sub>`). The scope is
   carried as `edge_jobs.user_scope` and the outbox query filters on the
   *connected machine's own* `user_sub`, so there is no code path — not even a
   mistaken `device_id` — that hands one person's work to another person's
   laptop. `jobs.lease_next` is the only reader of the outbox.

2. **No device is a WAIT, never a skip.** A person with no machine online leaves
   the job `queued` so it runs when they open the laptop (O-5). The activity
   never returns "ok, nothing happened" — that would be the silent-wrong this
   platform forbids (rules §0 inv. 4).

3. **Revocation stops delivery immediately.** `registry.revoke` flips the row to
   `revoked` *and* moves that machine's undelivered work to `degraded`
   (`device_revoked`), in one transaction. The outbox only ever reads `queued`,
   so a revoked machine cannot be handed work even if it is still holding a
   socket; the gateway closes that socket within 5 s (ADR-0066 §5).

4. **A job that needs a person is `degraded`, not `failed`.** A missing login, a
   missing grant or a revoked machine are resolvable states (ADR-0066 §5;
   `edge-job.schema.json`). `jobs.requeue` is the one transition back to
   `queued`, bounded by `timeout_at` — the deadline the job was created with,
   and deliberately the ONLY bound: a second "retry count" knob could drift from
   the deadline the contract already carries.

5. **Secrets and bytes do not travel the control channel.** A payload carries a
   presigned URL, never a credential; a result carries an object key, never file
   bytes (`artifacts`).

6. **A machine's authority is server-minted and server-revocable.** The
   credential a machine presents is an EdDSA JWT this layer signs
   (`credentials`), pinned to `edge_devices.credential_kid`; what the machine
   may then do is a **signed policy pack** this layer publishes (`policy_pack`),
   and the host fails closed without one. So "the machine can do X" is never a
   property of the machine — it is a statement from here that can be withdrawn.
"""
from __future__ import annotations

from .capabilities import (
    CAPABILITY_VALUES,
    DeviceCapabilityError,
    normalise_capabilities,
)
from .credentials import DeviceCredentialError, mint_device_credential
from .denylist import is_denied as credential_denied
from .enrolment import DeviceEnrolmentError, enrol_with_pairing
from .ids import (
    DEVICE_ID_RE, JOB_ID_RE, mint_device_id, mint_job_id, pubkey_fingerprint,
)
from .jobs import (
    JOB_KIND_VALUES,
    DeviceJobError,
    cancel_for_device,
    create_or_reuse,
    get_job,
    lease_next,
    report,
    requeue,
)
from .pairings import DevicePairingError
from .policy_pack import DevicePolicyError
from .registry import (
    DeviceRegistryError,
    active_devices_for,
    enroll,
    get_device,
    list_devices,
    revoke,
    touch_presence,
    update_device,
)

__all__ = [
    "CAPABILITY_VALUES",
    "DEVICE_ID_RE",
    "DeviceCapabilityError",
    "DeviceCredentialError",
    "DeviceEnrolmentError",
    "DeviceJobError",
    "DevicePairingError",
    "DevicePolicyError",
    "DeviceRegistryError",
    "JOB_ID_RE",
    "JOB_KIND_VALUES",
    "active_devices_for",
    "cancel_for_device",
    "create_or_reuse",
    "credential_denied",
    "enroll",
    "enrol_with_pairing",
    "get_device",
    "get_job",
    "lease_next",
    "list_devices",
    "mint_device_credential",
    "mint_device_id",
    "mint_job_id",
    "normalise_capabilities",
    "pubkey_fingerprint",
    "report",
    "requeue",
    "revoke",
    "touch_presence",
    "update_device",
]
