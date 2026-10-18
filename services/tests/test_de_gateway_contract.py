"""The device channel's boundary: frames, the job body, and the internal surface.

This file is the reason the `cowork` slice can build against the handoff without
guessing. Every frame documented in `docs/_handoff/v3-device-be-done.md` §3 is
validated here through the **generated** contract types
(`contracts/generated/python/schemas.py`, produced from
`contracts/schemas/edge-frame.schema.json`), and the job body the gateway
actually puts on the wire is validated through the same mechanism after a real
HTTP round trip. If the handoff and the contract ever disagree, this file is red.

It also pins the thing most likely to be "helpfully" broken later: the frame type
set is **closed**. `progress`, `result`, `awaiting_login` and `ping` are not
frames — they are a `job` frame with a status, or a `heartbeat` — and the test
asserts the schema rejects them.
"""
from __future__ import annotations

import pytest

from contracts.generated.python.schemas import EdgeFrame, EdgeJob
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import (
    OTHER, OWNER, TENANT, device_client, seed_device, seed_run,
)

INTERNAL_TOKEN = "test-internal-token"  # noqa: S105 - test fixture, not a secret

JOB_BODY = {
    "job_id": "ej_0123456789abcdef",
    "run_id": "run_device_1",
    "step_id": "tai-bang-ke",
    "device_id": "dev_0123456789abcdef",
    "user_scope": OWNER,
    "kind": "replay_web",
    "payload": {"recording_id": "rec_demo"},
    "status": "queued",
    "seq_last": 0,
    "timeout_at": "2026-10-18T06:00:00Z",
}


def _frame(payload: dict):
    """Validate through the generated union; raises on a non-conforming frame."""
    return EdgeFrame.model_validate(payload).root


# ── The ten frames, exactly as the handoff documents them ───────────────────

@pytest.mark.parametrize("frame", [
    # 1. server → device, after the credential checks out
    {"v": 1, "t": "challenge", "nonce": "c2VydmVyLW5vbmNlLTAwMQ",
     "lease_hint": "lease_7f3a"},
    # 2. device → server: the Ed25519 proof plus the resume points
    {"v": 1, "t": "auth", "sig": "ZmFrZS1zaWduYXR1cmU", "last_seq_in": 0,
     "last_seq_out": 0},
    # 3. server → device: accepted, here is your lease
    {"v": 1, "t": "hello", "lease_id": "lease_7f3a", "policy_pack": None,
     "resume_from": 0, "server_time": "2026-10-17T18:00:00Z"},
    # 4. server → device: do this
    {"v": 1, "t": "job", "seq": 1, "job": JOB_BODY},
    # 5. device → server, "progress": the SAME body with a running status
    {"v": 1, "t": "job", "seq": 1,
     "job": {**JOB_BODY, "status": "running", "started_at": "2026-10-17T18:00:05Z"}},
    # 6. device → server, "result": terminal + where the bytes landed
    {"v": 1, "t": "job", "seq": 2,
     "job": {**JOB_BODY, "status": "succeeded",
             "result_ref": {"object_key": "edge/fptshop/run_device_1/tai-bang-ke/bang-ke.xlsx",
                            "sha256": "a" * 64, "bytes": 20480},
             "finished_at": "2026-10-17T18:01:00Z"}},
    # 7. device → server, "awaiting_login": degraded with a reason a person fixes
    {"v": 1, "t": "job", "seq": 3,
     "job": {**JOB_BODY, "status": "degraded", "degrade_reason": "login_required"}},
    # 8. either direction: I durably took this sequence
    {"v": 1, "t": "ack", "seq": 2, "job_id": "ej_0123456789abcdef"},
    # 9. device → server, "ping"
    {"v": 1, "t": "heartbeat", "sent_at": "2026-10-17T18:00:30Z",
     "jobs_in_flight": 1},
    # 10. server → device: this credential is dead
    {"v": 1, "t": "revoke", "device_id": "dev_0123456789abcdef", "kid": "kid_1",
     "reason": "revoked by owner"},
])
def test_every_documented_frame_validates_against_the_published_contract(frame):
    assert _frame(frame) is not None


@pytest.mark.parametrize("invented", ["progress", "result", "awaiting_login",
                                       "ping", "job_result", "status"])
def test_the_frame_type_set_is_closed(invented):
    """A new kind of work does not get a new frame type — the schema says so.

    `progress`/`result` ride on `job`; `ping` is `heartbeat`; `awaiting_login` is
    a `job` whose status is `degraded`. Adding one of these as a frame would give
    the channel two ways to say one thing, and the Rust side would reject it
    anyway.
    """
    with pytest.raises(Exception):
        _frame({"v": 1, "t": invented, "seq": 1})


def test_a_frame_with_an_unknown_member_is_rejected(ance=None):
    """`additionalProperties: false` is load-bearing: a half-understood frame
    must fail loudly rather than be applied in part."""
    with pytest.raises(Exception):
        _frame({"v": 1, "t": "heartbeat", "cpu_temperature": 61})


def test_a_degraded_report_without_a_reason_is_refused_by_the_server(pg_store):
    """The schema allows a null reason; the server does not.

    "Waiting, cause unknown" is not resolvable by anyone, so it would be a
    failure wearing a friendlier label.
    """
    seed_run(pg_store, run_id="run_frame_1")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as c:
        job = jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id="run_frame_1",
            step_id="s1", kind="replay_web", payload={}, user_scope=OWNER,
            timeout_s=600)
        jobs_module.lease_next(pg_store, c, device_id=device_id, lease_id="l1")
        with pytest.raises(jobs_module.DeviceJobError):
            jobs_module.report(pg_store, c, job_id=job["job_id"],
                                device_id=device_id, status="degraded")


# ── The job body on the wire ────────────────────────────────────────────────

def test_the_wire_projection_drops_every_field_the_contract_forbids():
    """RED if a server-only column starts travelling to user machines."""
    row = {**JOB_BODY, "tenant_id": TENANT, "lease_id": "lease_1",
           "lease_pod": "agentos-edge-gateway-0", "signaled_at": None}
    wire = jobs_module.to_wire(row)
    assert "tenant_id" not in wire
    assert "lease_id" not in wire
    assert "lease_pod" not in wire
    assert "signaled_at" not in wire
    assert EdgeJob.model_validate(wire).job_id.root == JOB_BODY["job_id"]


def test_the_leased_job_served_over_http_validates_as_an_edge_job(pg_store, client):
    """The real boundary: PG row → FastAPI JSON → the contract the Rust side parses.

    Serialisation is part of the contract (a `datetime` has to come out as an
    ISO-8601 string), so this goes through an actual HTTP response rather than
    validating a Python dict.
    """
    c, _ = client
    seed_run(pg_store, run_id="run_wire_1")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as conn:
        jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id="run_wire_1",
            step_id="tai-bang-ke", kind="replay_web",
            payload={"recording_id": "rec_demo"}, user_scope=OWNER,
            timeout_s=600)

    response = c.post(
        f"/internal/edge/devices/{device_id}/lease",
        json={"lease_id": "lease_1", "lease_pod": "gw-0"},
        headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"})
    assert response.status_code == 200, response.text
    body = response.json()["job"]
    assert body is not None

    job = EdgeJob.model_validate(body)
    assert job.status.value == "leased"
    assert job.kind.value == "replay_web"
    # And it goes on the wire inside a frame without further reshaping.
    _frame({"v": 1, "t": "job", "seq": 1, "job": body})


# ── The internal surface ────────────────────────────────────────────────────

@pytest.fixture
def client(pg_store, monkeypatch):
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", INTERNAL_TOKEN)
    yield from device_client(pg_store)


def _internal(c, path: str, **json):
    return c.post(path, json=json or None,
                  headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"})


def test_the_internal_surface_rejects_a_caller_without_the_token(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store, user_sub=OWNER)
    for response in (
        c.get(f"/internal/edge/devices/{device_id}"),
        c.post(f"/internal/edge/devices/{device_id}/presence"),
        c.post(f"/internal/edge/devices/{device_id}/lease",
               json={"lease_id": "l"}),
        c.post("/internal/edge/jobs/ej_0123456789abcdef/report",
               json={"device_id": device_id, "status": "running"}),
    ):
        assert response.status_code == 401, response.text


def test_the_internal_surface_rejects_a_user_token(client, pg_store):
    """A signed-in person must not be able to drive the gateway's endpoints."""
    c, headers = client
    device_id = seed_device(pg_store, user_sub=OWNER)
    assert c.get(f"/internal/edge/devices/{device_id}",
                 headers=headers[OWNER]).status_code == 401


def test_the_auth_read_returns_what_the_gateway_needs_and_no_more(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store, user_sub=OWNER)
    body = c.get(f"/internal/edge/devices/{device_id}",
                 headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}).json()
    assert body["device_id"] == device_id
    assert body["user_sub"] == OWNER
    assert body["tenant_id"] == TENANT
    assert body["status"] == "active"
    assert body["pubkey_ed25519"]


def test_an_unknown_device_reads_as_unknown_not_as_an_error(client):
    """The gateway only needs "usable or not"; a probe learns nothing else."""
    c, _ = client
    body = c.get("/internal/edge/devices/dev_ffffffffffffffff",
                 headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}).json()
    assert body == {"device_id": "dev_ffffffffffffffff", "status": "unknown"}


def test_presence_tells_the_gateway_to_close_a_revoked_socket(client, pg_store):
    """This reply is the ≤ 5 s revocation mechanism (O-1)."""
    c, headers = client
    device_id = seed_device(pg_store, user_sub=OWNER)
    assert _internal(c, f"/internal/edge/devices/{device_id}/presence"
                      ).json()["active"] is True

    assert c.patch(f"/devices/{device_id}", json={"status": "revoked"},
                   headers=headers[OWNER]).status_code == 200
    assert _internal(c, f"/internal/edge/devices/{device_id}/presence"
                      ).json()["active"] is False


def test_the_outbox_endpoint_cannot_be_asked_for_another_persons_work(
        client, pg_store):
    """Scope comes from the stored row, so there is no parameter to abuse."""
    c, _ = client
    seed_run(pg_store, run_id="run_internal_1")
    seed_device(pg_store, user_sub=OWNER)
    other_device = seed_device(pg_store, user_sub=OTHER, pubkey="7" * 43)
    with pg_store._conn() as conn:
        jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id="run_internal_1",
            step_id="s1", kind="replay_web", payload={}, user_scope=OWNER,
            timeout_s=600)

    body = _internal(c, f"/internal/edge/devices/{other_device}/lease",
                     lease_id="l_other").json()
    assert body["job"] is None


def test_a_report_updates_the_job_and_is_audited(client, pg_store):
    c, _ = client
    seed_run(pg_store, run_id="run_internal_2")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as conn:
        job = jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id="run_internal_2",
            step_id="s1", kind="replay_web", payload={}, user_scope=OWNER,
            timeout_s=600)
    _internal(c, f"/internal/edge/devices/{device_id}/lease", lease_id="l1")

    response = _internal(
        c, f"/internal/edge/jobs/{job['job_id']}/report",
        device_id=device_id, status="succeeded", seq=2,
        result_ref={"object_key": "edge/x", "sha256": "b" * 64, "bytes": 10})
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] is True
    assert response.json()["job"]["status"] == "succeeded"

    with pg_store._conn() as conn:
        rows = pg_store._fetchall(
            conn, "SELECT actor, event_type FROM audit_events "
                  "WHERE event_type = 'edge.job.succeeded'", ())
    assert [dict(r)["actor"] for r in rows] == [f"device:{device_id}"]


def test_a_machine_cannot_report_on_a_job_it_does_not_hold(client, pg_store):
    c, _ = client
    seed_run(pg_store, run_id="run_internal_3")
    holder = seed_device(pg_store, user_sub=OWNER)
    impostor = seed_device(pg_store, user_sub=OWNER, pubkey="8" * 43)
    with pg_store._conn() as conn:
        job = jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id="run_internal_3",
            step_id="s1", kind="replay_web", payload={}, user_scope=OWNER,
            timeout_s=600)
    _internal(c, f"/internal/edge/devices/{holder}/lease", lease_id="l1")

    body = _internal(c, f"/internal/edge/jobs/{job['job_id']}/report",
                     device_id=impostor, status="succeeded").json()
    assert body["accepted"] is False
    assert body["error"] == "conflict"


def test_a_late_duplicate_report_cannot_overwrite_a_terminal_outcome(
        client, pg_store):
    c, _ = client
    seed_run(pg_store, run_id="run_internal_4")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as conn:
        job = jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id="run_internal_4",
            step_id="s1", kind="replay_web", payload={}, user_scope=OWNER,
            timeout_s=600)
    _internal(c, f"/internal/edge/devices/{device_id}/lease", lease_id="l1")
    _internal(c, f"/internal/edge/jobs/{job['job_id']}/report",
              device_id=device_id, status="succeeded")

    late = _internal(c, f"/internal/edge/jobs/{job['job_id']}/report",
                     device_id=device_id, status="failed", error="muộn")
    assert late.json()["job"]["status"] == "succeeded"
    assert late.json()["job"]["error"] is None


def test_a_revoked_machine_cannot_report_a_result(client, pg_store):
    """Review finding **P1-2**: revocation has to stop work being *completed*,
    not only stop it being delivered.

    `registry.revoke` moves the machine's work to `degraded(device_revoked)` and
    the gateway closes the socket on its next presence beat (≤ 5 s) — but a
    frame already in flight lands in between, and `degraded` is deliberately NOT
    terminal (a person resolves it). Before the fix that frame moved the job to
    `succeeded` with a `result_ref`, so a laptop reported stolen finished the
    step and a later step read the artefact it had uploaded.

    Red when the device-status check leaves `jobs.report`.
    """
    from services.runtime import devices

    c, _ = client
    seed_run(pg_store, run_id="run_internal_5")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as conn:
        job = jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id="run_internal_5",
            step_id="s1", kind="replay_web", payload={}, user_scope=OWNER,
            timeout_s=600)
    _internal(c, f"/internal/edge/devices/{device_id}/lease", lease_id="l1")

    with pg_store._conn() as conn:
        devices.revoke(pg_store, conn, tenant_id=TENANT, device_id=device_id,
                       actor_sub=OWNER, reason="máy bị mất")
        conn.commit()

    body = _internal(
        c, f"/internal/edge/jobs/{job['job_id']}/report",
        device_id=device_id, status="succeeded",
        result_ref={"object_key": "edge/x", "sha256": "c" * 64,
                    "bytes": 10}).json()

    assert body["accepted"] is False
    assert body["error"] == "conflict"
    # The job stays parked on a person, with the reason the revocation gave it.
    with pg_store._conn() as conn:
        after = jobs_module.get_job(pg_store, conn, job_id=job["job_id"])
    assert after["status"] == "degraded"
    assert after["degrade_reason"] == jobs_module.DEGRADE_DEVICE_REVOKED
    assert after["result_ref"] is None, "không nhận kết quả từ máy đã thu hồi"
