"""Shared setup for the `test_de_*` suite (spec `v3-device-execution`).

Two jobs:

1. **Mirror IR-D1.** `services/api/permissions.py` is a shared file this slice may
   not edit, so the `devices.*` rows it will register are spliced in here before
   `routes_devices` is imported. Without them `require_permission("devices.link")`
   raises at import time — which is the *correct* production behaviour (a route
   whose permission is unregistered must not boot silently un-gated), so the
   splice is test scaffolding, never a second code path. `test_de_devices_api`
   asserts the keys resolve through the real evaluator, so the gate is exercised
   for real.
2. Seed the minimum rows a machine step needs: a workflow, a version and a run
   with a known initiator — `runs.initiator` is where BYOT routing reads the
   owner from, so a test that seeds it wrongly would not be testing anything.
"""
from __future__ import annotations

import base64
from typing import Any
from urllib.parse import unquote

#: Seed identities. Two different people in ONE tenant is the case that matters:
#: cross-*user* leakage inside a tenant is what the routing rule prevents, and a
#: cross-tenant test would pass even with the user filter removed.
OWNER = "finance.lead"
OTHER = "finance.approver"
TENANT = "fptshop"
#: `platform.admin`, in its own tenant (the seed admin is `long_chau`).
ADMIN = "admin.platform"
ADMIN_TENANT = "long_chau"

WORKFLOW_ID = "finance.device-step"
VERSION_ID = "wfv_device_1"
DEFINITION: dict[str, Any] = {
    "id": WORKFLOW_ID,
    "steps": [{"id": "tai-bang-ke", "type": "activity", "activity": "edge_dispatch",
               "inputs": {"kind": "replay_web", "recording_id": "rec_demo"}}],
}

#: A valid 32-byte Ed25519 public key, base64url. Deterministic test material —
#: a *public* key, so there is nothing to leak. Used where only the *shape* of a
#: key matters (a direct `registry.enroll`, which does not verify a signature);
#: the pairing/enrolment path needs a real pair, so it uses `device_keypair`.
PUBKEY_A = "0" * 43
PUBKEY_B = "1" * 43

#: Deterministic Ed25519 seeds for the test keys. NOT credentials: they are
#: fixed bytes in a test file, they protect nothing, and the real keys are
#: generated on a workstation's keychain (device) and delivered as a Secret
#: (edge signing key). Built from a constant rather than an RNG so a signature
#: failure is reproducible.
_DEVICE_SEED = bytes([7]) * 32
_EDGE_SEED = bytes([3]) * 32


def device_keypair(seed: bytes = _DEVICE_SEED):
    """`(private_key, pubkey_b64url)` for a machine.

    The private half is what proves possession at enrolment (`proof`) and on the
    channel (`auth.sig`); a real machine keeps it in the OS keychain and never
    sends it.
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    key = Ed25519PrivateKey.from_private_bytes(seed)
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return key, base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def edge_signing_key_b64() -> str:
    """The Edge signing **private** seed as the env var carries it.

    Test material. `AGENTOS_EDGE_SIGNING_KEY` holds a real secret in a
    deployment; here it is a constant so the credentials the tests mint are
    reproducible.
    """
    return base64.urlsafe_b64encode(_EDGE_SEED).decode("ascii").rstrip("=")


def device_env(monkeypatch) -> None:
    """Configure the device layer the way a deployment does (handoff IR-D3).

    The three values with no default — signing key, its `kid`, the gateway URL —
    are set here because the enrolment surface is *supposed* to refuse to work
    without them: a test that silently enrolled with no credential would be
    testing a code path that must not exist.
    """
    from services.runtime.devices import config as device_config

    monkeypatch.setenv(device_config.ENV_SIGNING_KEY, edge_signing_key_b64())
    monkeypatch.setenv(device_config.ENV_SIGNING_KID, "edge-1")
    monkeypatch.setenv(device_config.ENV_GATEWAY_URL,
                       "wss://agentos.test:8443/edge/connect")


def ensure_pairing_schema(pg_store: Any) -> None:
    """Apply the additive `edge_pairings.display_name` column (handoff IR-D5).

    Calls the **same** migration function the registry will call once the
    orchestrator wires it in, so this is a bootstrap of the real migration and
    never a second definition of the column.
    """
    from services.runtime.migrations import edge_pairing_display

    with pg_store._conn() as conn:
        edge_pairing_display.apply_postgres(conn)
        conn.commit()


def link_machine(
    client, headers: dict, *, username: str, display_name: str = "Máy thử",
    requested_caps: list[str] | None = None, seed: bytes = _DEVICE_SEED,
) -> dict:
    """Walk the real two-step link: `POST /devices/pairings` → `/devices/enroll`.

    `username` is the subject the `proof` is signed over — it must be the person
    the request authenticates as, because that binding is what stops a leaked
    pairing token registering somebody else's key.

    Returns the enrolment response plus `_pairing_token` and `_pubkey`, so a test
    can then try to reuse the token (it must fail) or re-present the key.

    Deliberately the full exchange rather than a direct `registry.enroll`: the
    pairing, the proof and the credential are one invariant, and a helper that
    skipped a leg would let a test pass against a path production does not have.
    """
    key, pubkey = device_keypair(seed)
    created = client.post("/devices/pairings", headers=headers,
                          json={"display_name": display_name,
                                **({"requested_caps": requested_caps}
                                   if requested_caps is not None else {})})
    assert created.status_code == 201, created.text
    token = unquote(created.json()["deep_link"].split("code=", 1)[1])

    from services.runtime.devices.enrolment import enrol_proof_payload

    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(token, username))
    ).decode("ascii").rstrip("=")
    enrolled = client.post("/devices/enroll", headers=headers, json={
        "pairing_token": token, "pubkey_ed25519": pubkey,
        "os_info": {"os": "macos", "arch": "arm64", "app_version": "0.1.0"},
        "proof": proof})
    assert enrolled.status_code == 201, enrolled.text
    return {**enrolled.json(), "_pairing_token": token, "_pubkey": pubkey,
            "_pairing_id": created.json()["pairing_id"]}


def register_device_permissions() -> None:
    """Splice the `devices.*` rows into the live registry. Idempotent.

    Uses the very same factory `permissions.py` will call (IR-D1), so the roles
    and labels under test are the roles and labels that will ship — not a
    hand-written copy that could drift from the real registration.
    """
    from services.api import permissions as perms
    from services.api._device_permissions import (
        DEVICE_PERMISSION_KEYS, device_permissions,
    )

    if all(key in perms.PERMISSIONS for key in DEVICE_PERMISSION_KEYS):
        return
    for entry in device_permissions(perms.Permission, perms._ALL_ROLES):
        perms.PERMISSIONS[entry.key] = entry


def device_client(pg_store: Any):
    """`(TestClient, headers_by_username)` with `/devices` mounted.

    The router is attached to the real app only if it is absent, so this keeps
    working unchanged once the orchestrator applies IR-D2 and the bootstrap
    mounts it itself.
    """
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    register_device_permissions()
    from services.api.auth import make_dev_token

    with patch("services.api.app._store", pg_store):
        from services.api import routes_devices
        from services.api.app import app

        if not any(getattr(r, "path", "") == "/devices/enroll" for r in app.routes):
            app.include_router(routes_devices.router)
        client = TestClient(app, raise_server_exceptions=False)
        headers = {
            name: {"Authorization": f"Bearer {make_dev_token(name)}"}
            for name in (OWNER, OTHER, ADMIN)
        }
        yield client, headers


def seed_run(
    pg_store: Any, *, run_id: str = "run_device_1", initiator: str | None = None,
    tenant_id: str = TENANT, status: str = "running",
) -> str:
    """Insert workflow + version + run. `initiator` defaults to `user:<OWNER>`.

    `initiator=None` with an explicit empty string is how the "a worker started
    this shift, so there is no machine owner" case is seeded.
    """
    who = f"user:{OWNER}" if initiator is None else initiator
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c,
            "INSERT INTO workflows (id, name, domain, status, tenant_id, "
            "owner_sub, created_by, definition_json, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
            (WORKFLOW_ID, "Bước chạy trên máy", "finance", "published", tenant_id,
             OWNER, OWNER, pg_store._json(DEFINITION), now, now))
        pg_store._exec(
            c,
            "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "definition_json, published_by) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT (id) DO NOTHING",
            (VERSION_ID, WORKFLOW_ID, tenant_id, "1.0.0",
             pg_store._json(DEFINITION), OWNER))
        # The recording the definition's `replay_web` step references: since R-5
        # (tax-reconciliation-onboarding) the server loads a replay's steps from
        # `skill_recordings` at dispatch, so a step naming a recording that does
        # not exist fails `recording_missing` — the fixture must hold one.
        seed_recording(pg_store, c, recording_id=DEMO_RECORDING_ID, tenant_id=tenant_id)
        pg_store._exec(
            c,
            "INSERT INTO runs (run_id, tenant_id, workflow_id, "
            "workflow_version_id, status, initiator, inputs_json, started_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (run_id, tenant_id, WORKFLOW_ID, VERSION_ID, status, who,
             pg_store._json({}), now))
    return run_id


#: The recording `DEFINITION` replays, and the steps it holds.
DEMO_RECORDING_ID = "rec_demo"
DEMO_STEPS: list[dict[str, Any]] = [
    {"seq": 0, "action": "navigate", "url": "https://portal.example.test/report"},
    {"seq": 1, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]},
]


def seed_recording(
    pg_store: Any, connection: Any, *, recording_id: str = DEMO_RECORDING_ID,
    tenant_id: str = TENANT, steps: list[dict] | None = None,
    param_config: list[dict] | None = None, target_url: str | None = None,
    status: str = "draft", session: str = "ts_device_demo", effect: str | None = "read",
) -> str:
    """A provisional `skill_recordings` row (owner: session + source). Idempotent.

    ``effect`` defaults to ``read``: the seeded demo is a download recording, which a
    teacher classifies read (TD-0674). A form recording passes ``write`` or ``None``
    (unclassified ⇒ write) to get the pre-submit confirmation."""
    pg_store._exec(
        connection,
        "INSERT INTO skill_recordings (id, tenant_id, version, current_version, "
        "recorded_steps, recorded_by, status, team_session_id, source_key, target_url, "
        "dynamic_param_config, effect) VALUES (?,?,1,1,?,?,?,?,?,?,?,?) "
        "ON CONFLICT (id) DO NOTHING",
        (recording_id, tenant_id, pg_store._json(steps or DEMO_STEPS), OWNER, status,
         session, recording_id, target_url, pg_store._json(param_config or []), effect))
    return recording_id


def seed_device(
    pg_store: Any, *, user_sub: str = OWNER, tenant_id: str = TENANT,
    pubkey: str = PUBKEY_A, online: bool = True, capabilities: list[str] | None = None,
    status: str = "active",
) -> str:
    """Enrol a machine directly and optionally mark it as heartbeating.

    Goes through `devices.enroll` rather than a raw INSERT so a test can never
    pass against a row shape the real enrol path would not produce. `online`
    writes `last_seen_at` through the same presence path the gateway uses.
    """
    from services.runtime import devices

    with pg_store._conn() as c:
        device = devices.enroll(
            pg_store, c, tenant_id=tenant_id, user_sub=user_sub,
            pubkey_ed25519=pubkey, display_name=f"Máy của {user_sub}",
            os_info={"os": "macOS", "ver": "15.0"}, capabilities=capabilities)
        device_id = device["device_id"]
        if status != "active":
            pg_store._exec(
                c, "UPDATE edge_devices SET status = ? WHERE device_id = ?",
                (status, device_id))
        if online:
            devices.touch_presence(pg_store, c, device_id=device_id)
    return device_id


def job_row(pg_store: Any, job_id: str) -> dict:
    from services.runtime.devices import jobs as jobs_module

    with pg_store._conn() as c:
        return jobs_module.get_job(pg_store, c, job_id=job_id)


__all__ = [
    "ADMIN",
    "ADMIN_TENANT",
    "DEFINITION",
    "DEMO_RECORDING_ID",
    "DEMO_STEPS",
    "OTHER",
    "OWNER",
    "PUBKEY_A",
    "PUBKEY_B",
    "TENANT",
    "VERSION_ID",
    "WORKFLOW_ID",
    "device_client",
    "device_env",
    "device_keypair",
    "edge_signing_key_b64",
    "ensure_pairing_schema",
    "job_row",
    "link_machine",
    "register_device_permissions",
    "seed_device",
    "seed_recording",
    "seed_run",
]
