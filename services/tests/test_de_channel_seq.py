"""The device channel's seq/resume/ack contract on the core side (handoff
`device-real-machine-mac` §4 — F-SRV; D-6, A2/M7, B-2, B-4, M5, M6).

Each test names the guard it pins and goes RED when that guard is removed:

* seq per machine, allocated in the core — the gateway used to restart at 0 per
  connection, so the host dropped every job after a reconnect (D-6);
* `resume` re-sends exactly the leased, unacknowledged jobs under their original
  seq, with a FRESH upload grant (A2/M7, B-2);
* `ack` is idempotent and machine-scoped;
* a report at or below `seq_last` is dropped, not re-applied (M5);
* a host policy denial fails the step instead of parking it (B-4);
* a reported result must exist in the store at the reported size (M6).

Real Postgres (`pg_store`) and the real internal HTTP surface.
"""
from __future__ import annotations

import asyncio
import itertools

import pytest

from contracts.generated.python.schemas import EdgeJob
from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import artifacts, channel_seq
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import (
    OWNER, TENANT, device_client, job_row, seed_device, seed_run,
)

INTERNAL_TOKEN = "test-internal-token"  # noqa: S105 - test fixture, not a secret
KEY = "edge/fptshop/run_seq/s1/out.csv"


@pytest.fixture
def client(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", INTERNAL_TOKEN)
    yield from device_client(pg_store)


@pytest.fixture
def signer(monkeypatch):
    """Every presign returns a NEW url, so "fresh" is observable."""
    counter = itertools.count(1)

    def fake(object_key, *, content_type=None):
        return {"url": f"https://s3.test/{object_key}?sig={next(counter)}",
                "method": "PUT", "object_key": object_key, "bucket": "b",
                "expires_in": 900,
                "headers": {"Content-Type": content_type} if content_type else {}}

    monkeypatch.setattr(artifacts, "presign_put", fake)
    return fake


def _post(c, path: str, body: dict | None = None):
    response = c.post(path, json=body,
                      headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"})
    assert response.status_code == 200, response.text
    return response.json()


def _queue(pg_store, run_id: str, step_id: str, payload: dict | None = None) -> dict:
    with pg_store._conn() as c:
        return jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=run_id, step_id=step_id,
            kind="file_read", payload=payload or {"path": "a.csv"},
            user_scope=OWNER, timeout_s=600)


# ── seq: per machine, atomic, monotonic across leases and connections ───────

def test_seq_is_per_machine_and_monotonic_across_leases(client, pg_store):
    """RED when `lease` stops allocating from `edge_devices.seq_out` (e.g. a
    per-call counter, or no `dispatch_seq` written)."""
    c, _ = client
    seed_run(pg_store, run_id="run_seq_1")
    device_id = seed_device(pg_store, user_sub=OWNER,
                            capabilities=["file.read", "replay_web"])
    jobs = [_queue(pg_store, "run_seq_1", f"s{i}") for i in range(3)]

    first = _post(c, f"/internal/edge/devices/{device_id}/lease",
                  {"lease_id": "conn_1", "lease_pod": "gw-0"})
    mid = _post(c, f"/internal/edge/devices/{device_id}/seq")  # a policy_pack frame
    # A NEW connection must continue the numbering, not restart it.
    second = _post(c, f"/internal/edge/devices/{device_id}/lease",
                   {"lease_id": "conn_2", "lease_pod": "gw-1"})
    third = _post(c, f"/internal/edge/devices/{device_id}/lease",
                  {"lease_id": "conn_2"})
    empty = _post(c, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "conn_2"})

    assert [first["seq"], mid["seq"], second["seq"], third["seq"]] == [1, 2, 3, 4]
    assert empty == {"job": None, "seq": None}
    EdgeJob.model_validate(first["job"])  # still the contract shape
    by_id = {j["job_id"]: job_row(pg_store, j["job_id"]) for j in jobs}
    assert sorted(r["dispatch_seq"] for r in by_id.values()) == [1, 3, 4]
    assert by_id[first["job"]["job_id"]]["dispatch_seq"] == 1

    auth = c.get(f"/internal/edge/devices/{device_id}",
                 headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}).json()
    assert auth["seq_out"] == 4 and auth["seq_in"] == 0

    other = seed_device(pg_store, user_sub=OWNER, pubkey="5" * 43)
    assert _post(c, f"/internal/edge/devices/{other}/seq")["seq"] == 1


def test_no_seq_is_issued_for_a_machine_that_is_not_active(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store, user_sub=OWNER, status="revoked")
    assert _post(c, f"/internal/edge/devices/{device_id}/seq") == {"seq": None}


# ── resume: unacked leased jobs, original seq, fresh upload grant ───────────

def test_resume_resends_only_unacked_leased_jobs_in_seq_order_with_a_fresh_upload(
        client, pg_store, signer):
    """RED when `resume` drops the `acked_at IS NULL` / `status='leased'` filter,
    reorders, renumbers, or hands back the stored (expired) URL."""
    c, _ = client
    seed_run(pg_store, run_id="run_seq_2")
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    stored = artifacts.presign_put(KEY)  # what dispatch stored: sig=1
    a = _queue(pg_store, "run_seq_2", "a", {"path": "a.csv", "upload": stored})
    b = _queue(pg_store, "run_seq_2", "b")
    d = _queue(pg_store, "run_seq_2", "d")
    leases = [_post(c, f"/internal/edge/devices/{device_id}/lease",
                    {"lease_id": "dead_socket"}) for _ in range(3)]
    assert [x["seq"] for x in leases] == [1, 2, 3]
    # Lease itself re-signs (B-2): not the URL stored at dispatch.
    assert leases[0]["job"]["payload"]["upload"]["url"] != stored["url"]
    assert leases[0]["job"]["payload"]["upload"]["object_key"] == KEY

    _post(c, f"/internal/edge/devices/{device_id}/ack", {"seq": 2})  # b durably taken
    with pg_store._conn() as conn:  # d already running on the host
        jobs_module.report(pg_store, conn, job_id=d["job_id"], device_id=device_id,
                           status="running", seq=1)

    body = _post(c, f"/internal/edge/devices/{device_id}/resume",
                 {"lease_id": "new_socket", "lease_pod": "gw-2",
                  "last_seq_in": 1, "last_seq_out": 1})

    assert [(j["job"]["job_id"], j["seq"]) for j in body["jobs"]] == [(a["job_id"], 1)]
    assert body["resume_from"] == 1  # seq_in raised by the `running` report
    upload = body["jobs"][0]["job"]["payload"]["upload"]
    assert upload["object_key"] == KEY
    assert upload["url"] not in {stored["url"],
                                 leases[0]["job"]["payload"]["upload"]["url"]}
    EdgeJob.model_validate(body["jobs"][0]["job"])
    row = job_row(pg_store, a["job_id"])
    assert row["lease_id"] == "new_socket" and row["dispatch_seq"] == 1
    assert job_row(pg_store, b["job_id"])["acked_at"] is not None


def test_resume_gives_a_revoked_machine_nothing(client, pg_store):
    c, headers = client
    seed_run(pg_store, run_id="run_seq_3")
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    _queue(pg_store, "run_seq_3", "a")
    _post(c, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l"})
    assert c.patch(f"/devices/{device_id}", json={"status": "revoked"},
                   headers=headers[OWNER]).status_code == 200
    body = _post(c, f"/internal/edge/devices/{device_id}/resume", {"lease_id": "l2"})
    assert body["jobs"] == []


def test_resume_numbers_new_jobs_above_what_the_host_already_accepted(client, pg_store):
    # After a reset of seq_out (migration, restore) the host's high-water mark is
    # higher; a new job numbered below it would be dropped as a duplicate forever.
    c, _ = client
    seed_run(pg_store, run_id="run_seq_hwm")
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    _post(c, f"/internal/edge/devices/{device_id}/resume",
          {"lease_id": "l", "last_seq_in": 7, "last_seq_out": 0})
    _queue(pg_store, "run_seq_hwm", "a")
    leased = _post(c, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l"})
    assert leased["seq"] == 8


# ── ack: idempotent, machine-scoped ─────────────────────────────────────────

def test_ack_is_idempotent_and_scoped_to_the_machine(client, pg_store):
    c, _ = client
    seed_run(pg_store, run_id="run_seq_4")
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    other = seed_device(pg_store, user_sub=OWNER, pubkey="6" * 43)
    job = _queue(pg_store, "run_seq_4", "a")
    leased = _post(c, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l"})

    assert _post(c, f"/internal/edge/devices/{other}/ack",
                 {"seq": leased["seq"]})["acked"] is False
    assert job_row(pg_store, job["job_id"])["acked_at"] is None

    first = _post(c, f"/internal/edge/devices/{device_id}/ack", {"seq": leased["seq"]})
    stamp = job_row(pg_store, job["job_id"])["acked_at"]
    again = _post(c, f"/internal/edge/devices/{device_id}/ack", {"seq": leased["seq"]})
    assert first == again == {"device_id": device_id, "acked": True,
                              "seq": leased["seq"]}
    assert stamp is not None and job_row(pg_store, job["job_id"])["acked_at"] == stamp


# ── M5: a duplicate report is dropped ───────────────────────────────────────

def test_a_report_at_or_below_seq_last_is_dropped_not_reapplied(client, pg_store):
    """RED when `jobs.report` stops comparing `seq` with `seq_last`: the stale
    resend below would move the finished job back to `running` (or re-audit)."""
    c, _ = client
    seed_run(pg_store, run_id="run_seq_5")
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    job = _queue(pg_store, "run_seq_5", "a")
    _post(c, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l"})
    path = f"/internal/edge/jobs/{job['job_id']}/report"

    assert _post(c, path, {"device_id": device_id, "status": "running",
                           "seq": 7})["accepted"] is True
    dup = _post(c, path, {"device_id": device_id, "status": "degraded",
                          "degrade_reason": "login_required", "seq": 7})
    assert dup == {"accepted": False, "duplicate": True}
    older = _post(c, path, {"device_id": device_id, "status": "failed",
                            "error": "x", "seq": 3})
    assert older == {"accepted": False, "duplicate": True}

    row = job_row(pg_store, job["job_id"])
    assert row["status"] == "running" and row["seq_last"] == 7
    with pg_store._conn() as conn:
        marks = channel_seq.seq_marks(pg_store, conn, device_id=device_id)
        audits = pg_store._fetchall(
            conn, "SELECT event_type FROM audit_events WHERE run_id = ?",
            ("run_seq_5",))
    assert marks["seq_in"] == 7
    assert [dict(r)["event_type"] for r in audits] == ["edge.job.running"]


def test_presence_reports_the_policy_version_in_force(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store, user_sub=OWNER)
    body = _post(c, f"/internal/edge/devices/{device_id}/presence")
    assert set(body) == {"device_id", "active", "policy_version"}
    auth = c.get(f"/internal/edge/devices/{device_id}",
                 headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}).json()
    expected = (auth.get("policy_pack") or {}).get("policy_version")
    assert body["policy_version"] == expected


# ── B-4: a host policy denial fails fast ────────────────────────────────────

def _dispatch_after_report(pg_store, monkeypatch, run_id: str, reason: str):
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)
    seed_run(pg_store, run_id=run_id)
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["replay_web"])
    with pg_store._conn() as conn:
        job = jobs_module.create_or_reuse(
            pg_store, conn, tenant_id=TENANT, run_id=run_id, step_id="tai-bang-ke",
            kind="replay_web", payload={}, user_scope=OWNER, timeout_s=600)
        jobs_module.lease_next(pg_store, conn, device_id=device_id, lease_id="l")
        jobs_module.report(pg_store, conn, job_id=job["job_id"], device_id=device_id,
                           status="degraded", degrade_reason=reason)
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    return asyncio.run(dispatch.edge_dispatch(
        ctx, kind="replay_web", recording_id="rec_demo", step_id="tai-bang-ke",
        _run_id=run_id))


@pytest.mark.parametrize("reason", sorted(dispatch.HOST_HARD_DENIALS))
def test_a_host_policy_denial_fails_the_step_naming_the_reason(
        pg_store, monkeypatch, reason):
    """RED when the hard-deny branch is removed: the step parks as
    `awaiting_device` (retryable) for a laptop that is online."""
    from temporalio.exceptions import ApplicationError

    with pytest.raises(ApplicationError) as excinfo:
        _dispatch_after_report(pg_store, monkeypatch, f"run_deny_{reason}", reason)
    assert excinfo.value.non_retryable is True
    assert excinfo.value.type == "EdgeJobDenied"
    assert reason in str(excinfo.value)


def test_grant_miss_still_waits_for_a_grant(pg_store, monkeypatch):
    with pytest.raises(dispatch.EdgeStepWaiting) as excinfo:
        _dispatch_after_report(pg_store, monkeypatch, "run_deny_grant", "grant_miss")
    assert excinfo.value.state == dispatch.WAIT_AWAITING_GRANT


def test_the_hard_denials_are_the_hosts_spelling():
    """The set mirrors the host's constants; a renamed reason there must fail here."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "apps" / "cowork" / "src-tauri" / "src"
    # write_confirm.rs spells the R-13 write-confirmation refusals (spec mcp-enablement);
    # profiles.rs / test_replay.rs the R-20 profile and R-8 account refusals (spec
    # teach-recorded-workflow-e2e, T-7 host side).
    source = "".join((root / name).read_text()
                     for name in ("enforcer.rs", "policy.rs", "write_confirm.rs",
                                  "profiles.rs", "test_replay.rs", "folder_scope.rs"))
    for reason in dispatch.HOST_HARD_DENIALS:
        assert f'"{reason}"' in source, reason


# ── M6: the stored object is checked ────────────────────────────────────────

class _FakeS3:
    def __init__(self, size: int | None):
        self.size = size

    def head_object(self, *, Bucket, Key):  # noqa: N803 - boto3's spelling
        from botocore.exceptions import ClientError

        if self.size is None:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": self.size}


@pytest.mark.parametrize(("stored", "ok"), [(10, True), (9, False), (None, False)])
def test_verify_result_ref_checks_the_stored_object(monkeypatch, stored, ok):
    """RED when `verify_result_ref` trusts the machine's `bytes` again."""
    from services.infra import s3_client

    monkeypatch.setattr(s3_client, "get_s3_client", lambda: _FakeS3(stored))
    ref = {"object_key": KEY, "sha256": "a" * 64, "bytes": 10}
    if ok:
        assert artifacts.verify_result_ref(ref, expected_key=KEY)["bytes"] == 10
    else:
        with pytest.raises(ValueError):
            artifacts.verify_result_ref(ref, expected_key=KEY)


def test_refresh_upload_refuses_a_key_the_server_did_not_mint(signer):
    with pytest.raises(ValueError):
        artifacts.refresh_upload({"upload": {"object_key": "elsewhere/x"}})
    assert artifacts.refresh_upload({"path": "a"}) == {"path": "a"}


def test_resume_accepts_a_host_that_reported_no_seq_yet(client, pg_store):
    # RED when `ResumeBody` refuses `null`: the auth frame's `last_seq_*` are optional
    # (edge-frame.schema.json) and the gateway forwards them as `Option<u64>` → `null`,
    # so a first-time host was cut off with `core_unavailable` (resume → 422).
    c, _ = client
    seed_run(pg_store, run_id="run_seq_null")
    device_id = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    body = _post(c, f"/internal/edge/devices/{device_id}/resume",
                 {"lease_id": "l", "lease_pod": "p", "last_seq_in": None,
                  "last_seq_out": None})
    assert body["jobs"] == [] and body["resume_from"] == 0
