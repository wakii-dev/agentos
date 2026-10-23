"""TD-1135 (B 2026-10-23): a downloading replay carries ``payload.download_dir`` = the
root of the machine's ``read_write`` grant, from THE one producer
(``devices/replay_payload.replay_web_material`` → ``download_target``).

The Cowork host refuses a download job without it (``browser_job.rs::upload_download``
→ ``payload:download_dir_missing``) and moves the file into it through the WRITE grant
check, so the value must be a folder the machine's signed pack grants ``read_write``.
Before this fix no server code set it: every recorded download failed on a laptop.

Red when reverted:

* drop the ``download_target`` call from ``replay_web_material`` → no ``download_dir``
  (``test_a_download_step_with_a_write_grant_*``, the dispatch/API/fixture tests);
* drop the ``read_write`` filter → a ``read`` grant is sent and the host says
  ``grant_miss`` (``test_a_read_only_grant_is_not_a_download_folder``);
* drop the pin in ``edge_dispatch`` / ``replay_test`` → another laptop may lease a job
  naming a folder only this one granted (``*_pins_the_job_*``);
* drop the 409 mapping in ``replay_test.create`` → the code is masked as
  ``recording_invalid`` (``test_the_test_replay_api_answers_409_*``).

The cross-language half: ``fixtures/edge_job_replay_download.json`` is regenerated
here from the real dispatch path and pinned (``TD1135_UPDATE_FIXTURE=1`` to rewrite);
``apps/cowork/src-tauri/src/runtime.rs`` replays the same file through the host.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import jsonschema
import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import artifacts, jobs as jobs_module, policy_pack
from services.runtime.devices import replay_payload
from services.tests._de_support import OWNER, PUBKEY_B, TENANT, seed_device, seed_run
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    client, rows, seed_recording, signer, teach_session,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "edge_job_replay_download.json"
SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "schemas" / "edge-job.schema.json"
#: A folder as the person picked it on their machine (absolute, non-ASCII, a space).
ROOT = "/Users/an/RAI Cowork/Tải về"
RECORDING = "rec_dl_dir"
#: What the extension records for `Page.downloadWillBegin` (``record.ts``).
DOWNLOAD_STEPS = [
    {"seq": 0, "action": "navigate", "url": "https://portal.example.test/report"},
    {"seq": 1, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]},
    {"seq": 2, "action": "download", "filename_pattern": "*.xlsx"},
]
NO_DOWNLOAD_STEPS = DOWNLOAD_STEPS[:2]


def _grant(api, headers, device_id: str, *grants: tuple[str, str]) -> None:
    body = {"grants": [{"root": root, "mode": mode} for root, mode in grants]}
    response = api.put(f"/devices/{device_id}/grants", json=body, headers=headers[OWNER])
    assert response.status_code == 200, response.text


def _material(pg_store, *, recording_id: str = RECORDING, device_id: str | None = None,
              job_kind: str = "replay_web") -> dict:
    with pg_store._conn() as c:
        return replay_payload.replay_web_material(
            pg_store, c, tenant_id=TENANT, recording_id=recording_id, user_sub=OWNER,
            device_id=device_id, job_kind=job_kind)


@pytest.fixture()
def ready(client, pg_store):
    api, headers = client
    seed_recording(pg_store, recording_id=RECORDING, steps=DOWNLOAD_STEPS, config=[])
    return api, headers


# ── the producer ─────────────────────────────────────────────────────────────

def test_a_download_step_with_a_write_grant_sends_the_granted_folder(ready, pg_store):
    api, headers = ready
    device = seed_device(pg_store, user_sub=OWNER)
    _grant(api, headers, device, ("/Users/an/Bao cao", "read"), (ROOT, "read_write"))

    material = _material(pg_store)

    assert material["download_dir"] == ROOT  # verbatim: the device path the host enforces
    assert material["device_id"] == device   # whose grant it is — the caller pins to it


def test_a_download_step_without_a_write_grant_fails_loud_by_name(ready, pg_store):
    seed_device(pg_store, user_sub=OWNER)  # linked, nothing granted
    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        _material(pg_store)
    assert excinfo.value.reason == "download_grant_missing"


def test_a_download_step_with_no_machine_at_all_fails_loud_by_name(ready, pg_store):
    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        _material(pg_store)
    assert excinfo.value.reason == "download_grant_missing"


def test_a_read_only_grant_is_not_a_download_folder(ready, pg_store):
    api, headers = ready
    device = seed_device(pg_store, user_sub=OWNER)
    _grant(api, headers, device, (ROOT, "read"))
    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        _material(pg_store)
    assert excinfo.value.reason == "download_grant_missing"


def test_no_download_step_sends_no_download_dir(ready, pg_store):
    api, headers = ready
    device = seed_device(pg_store, user_sub=OWNER)
    _grant(api, headers, device, (ROOT, "read_write"))
    seed_recording(pg_store, recording_id="rec_no_dl", steps=NO_DOWNLOAD_STEPS, config=[])

    material = _material(pg_store, recording_id="rec_no_dl")

    assert "download_dir" not in material and "device_id" not in material


def test_a_named_machine_uses_its_own_grant_only(ready, pg_store):
    """The person picked a laptop: another laptop's folder is not this one's."""
    api, headers = ready
    granted = seed_device(pg_store, user_sub=OWNER)
    bare = seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_B)
    _grant(api, headers, granted, (ROOT, "read_write"))

    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        _material(pg_store, device_id=bare)
    assert excinfo.value.reason == "download_grant_missing"
    assert _material(pg_store, device_id=granted)["device_id"] == granted


def test_a_machine_that_may_not_replay_is_not_a_candidate(ready, pg_store):
    api, headers = ready
    device = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read", "file.write"])
    _grant(api, headers, device, (ROOT, "read_write"))
    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        _material(pg_store)
    assert excinfo.value.reason == "download_grant_missing"


# ── every caller: workflow dispatch ─────────────────────────────────────────

@pytest.fixture()
def presign(monkeypatch):
    """A presigned target the host accepts (https + `X-Amz-Signature`), deterministic."""
    def fake(object_key, *, content_type=None):
        return {"url": f"https://s3.agentos.test/b/{object_key}?X-Amz-Signature=fixture",
                "method": "PUT", "object_key": object_key, "bucket": "b",
                "expires_in": 900, "headers": {}}

    monkeypatch.setattr(artifacts, "presign_put", fake)
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


def _dispatch(pg_store, run_id: str, step_id: str) -> None:
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    with pytest.raises((dispatch.EdgeStepWaiting, ApplicationError)) as excinfo:
        asyncio.run(dispatch.edge_dispatch(
            ctx, kind="replay_web", recording_id=RECORDING, step_id=step_id,
            filename="bang-ke.xlsx", _run_id=run_id))
    if isinstance(excinfo.value, ApplicationError):
        raise excinfo.value


def _job(pg_store, run_id: str, step_id: str) -> dict | None:
    with pg_store._conn() as c:
        return jobs_module.job_for_step(pg_store, c, run_id=run_id, step_id=step_id)


def test_dispatch_sends_the_granted_folder_and_pins_the_job_to_that_machine(
        ready, pg_store, presign):
    api, headers = ready
    seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_B)  # fresher, but no grant
    device = seed_device(pg_store, user_sub=OWNER)
    _grant(api, headers, device, (ROOT, "read_write"))
    seed_run(pg_store, run_id="run_dl_dir", initiator=f"user:{OWNER}")

    _dispatch(pg_store, "run_dl_dir", "tai_bang_ke__device")

    job = _job(pg_store, "run_dl_dir", "tai_bang_ke__device")
    payload = job["payload"] if isinstance(job["payload"], dict) else json.loads(job["payload"])
    assert payload["download_dir"] == ROOT
    assert "device_id" not in payload  # the pin is a column, not a payload member
    assert job["device_id"] == device


def test_dispatch_without_a_write_grant_refuses_and_queues_nothing(ready, pg_store, presign):
    seed_device(pg_store, user_sub=OWNER)
    seed_run(pg_store, run_id="run_dl_nogrant", initiator=f"user:{OWNER}")
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_dl_nogrant", "tai__device")
    assert excinfo.value.non_retryable is True
    assert excinfo.value.details == ("download_grant_missing",)
    assert _job(pg_store, "run_dl_nogrant", "tai__device") is None


# ── every caller: "Chạy thử bước này" ───────────────────────────────────────

def _test_replay(api, headers, **extra):
    body = {"teach_session_id": teach_session(), "step_key": "s_tai",
            "recording_id": RECORDING, **extra}
    return api.post("/devices/test-replays", headers=headers[OWNER], json=body)


def test_the_test_replay_api_answers_409_download_grant_missing(ready, pg_store):
    api, headers = ready
    seed_device(pg_store, user_sub=OWNER)
    response = _test_replay(api, headers)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "download_grant_missing"
    assert rows(pg_store, "SELECT job_id FROM edge_jobs WHERE kind = 'replay_test'") == []


def test_a_test_replay_sends_the_granted_folder_and_pins_the_job(ready, pg_store):
    api, headers = ready
    device = seed_device(pg_store, user_sub=OWNER)
    _grant(api, headers, device, (ROOT, "read_write"))

    response = _test_replay(api, headers)

    assert response.status_code == 202, response.text
    job = rows(pg_store, "SELECT device_id, payload FROM edge_jobs WHERE test_replay_id = ?",
               (response.json()["test_replay_id"],))[0]
    payload = job["payload"] if isinstance(job["payload"], dict) else json.loads(job["payload"])
    assert payload["download_dir"] == ROOT and "device_id" not in payload
    assert job["device_id"] == device


# ── the language boundary ───────────────────────────────────────────────────

FIXED = {"job_id": "ej_0123456789abcdef", "device_id": "dev_0123456789abcdef",
         "timeout_at": "2026-12-31T00:00:00Z"}


def _built(api, headers, pg_store) -> dict:
    device = seed_device(pg_store, user_sub=OWNER)
    _grant(api, headers, device, (ROOT, "read_write"))
    seed_run(pg_store, run_id="run_fixture", initiator=f"user:{OWNER}")
    _dispatch(pg_store, "run_fixture", "tai_bang_ke__device")
    wire = jobs_module.to_wire(_job(pg_store, "run_fixture", "tai_bang_ke__device"))
    with pg_store._conn() as c:
        pack = policy_pack.active_pack(pg_store, c, tenant_id=TENANT, device_id=device,
                                       user_sub=OWNER)
    job = {key: wire[key] for key in ("run_id", "step_id", "user_scope", "kind", "profile",
                                      "payload", "status")}
    return {
        "_comment": "Generated by services/tests/test_replay_payload_download_dir.py "
                    "(TD1135_UPDATE_FIXTURE=1) from the real edge_dispatch path. Read by "
                    "apps/cowork/src-tauri/src/runtime.rs. Volatile ids/times are fixed.",
        "grant": next(g for g in pack["grants"] if g["mode"] == "read_write"),
        "job": {**job, **FIXED},
    }


def test_the_committed_fixture_is_what_the_server_dispatches(ready, pg_store, presign):
    api, headers = ready
    built = _built(api, headers, pg_store)
    if os.environ.get("TD1135_UPDATE_FIXTURE") == "1":  # guardrail-ignore: test-only regeneration switch, not app config
        FIXTURE.write_text(json.dumps(built, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == built
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.validate(committed["job"], schema)
    jsonschema.validate(committed["job"]["payload"]["download_dir"],
                        {**schema["$defs"]["EdgeJobDownloadDir"], "$defs": schema["$defs"]})
    assert committed["job"]["payload"]["download_dir"] == committed["grant"]["root"]
