"""Folder transfer, the server's device half (spec ``cowork-folder-transfer`` T-1; ADR-0113).

What each test is red for:

| Test | Red when… |
|---|---|
| `test_a_machine_that_never_announced_keeps_its_old_pack` | a new pack member reaches a host that would refuse the whole pack |
| `test_upload_hosts_need_the_feature_the_capability_and_a_declaration` | any one of the three stops being required |
| `test_a_host_with_a_path_reaches_only_a_machine_that_can_read_it` | an old host gets an entry it cannot read |
| `test_only_it_declares_upload_hosts_and_every_ready_machine_is_resigned` | the permission, the audit or the re-sign goes |
| `test_a_host_that_needs_interpreting_is_refused` | a scheme / path / wildcard / IP becomes a destination |
| `test_folder_jobs_are_leased_only_to_a_machine_that_can_run_them` | an old Cowork is handed a kind it cannot parse |
| `test_the_list_job_is_parked_until_its_owner_picks_a_folder` | it travels with no folder, or a step retry forks it |
| `test_picking_a_folder_grants_it_and_starts_the_job_on_that_machine` | folders already held are lost, the pin or the pack version goes |
| `test_a_plain_retry_cannot_start_a_folder_job` | retry clears the pin again |
| `test_nobody_else_can_pick_the_folder` | the ownership scope goes |
| `test_the_migration_runs_twice_and_old_rows_keep_working` | the DDL stops being idempotent |
"""
from __future__ import annotations

import pytest

from services.runtime.devices import (
    features, folder_jobs, jobs as jobs_module, policy_pack as policy,
)

from ._de_support import (
    ADMIN, ADMIN_TENANT, OTHER, OWNER, PUBKEY_B, TENANT, device_client, device_env,
    ensure_pairing_schema, link_machine, register_device_permissions, seed_device, seed_run,
)

register_device_permissions()

HOST = "files.example.test"
ROOT = "/Users/an/Ho so"
ALL_CAPS = ["file.read", "file.upload", "file.write", "record_web", "replay_web"]


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _pack(store, device_id: str, tenant: str = TENANT) -> dict:
    with store._conn() as c:
        return policy.active_pack(store, c, tenant_id=tenant, device_id=device_id) or {}


def _link(api, headers, caps=None) -> str:
    return link_machine(api, headers[OWNER], username=OWNER,
                        requested_caps=caps)["device_id"]


def _announce(api, headers, device_id, names=(features.FEATURE_FOLDER_TRANSFER,), who=OWNER):
    return api.post(f"/devices/{device_id}/client", headers=headers[who],
                    json={"features": list(names)})


def _list_job(store, run_id="run_device_1") -> dict:
    with store._conn() as c:
        return folder_jobs.create_list_request(
            store, c, tenant_id=TENANT, run_id=run_id, step_id="liet-ke",
            payload={"level": 1, "done_dir": "Đã xong"}, user_scope=OWNER, timeout_s=3600)


def _lease(store, device_id):
    with store._conn() as c:
        return jobs_module.lease_next(store, c, device_id=device_id, lease_id="l1")


# ── who gets the new pack member ────────────────────────────────────────────

def test_a_machine_that_never_announced_keeps_its_old_pack(client, pg_store):
    api, headers = client
    features.set_upload_hosts(pg_store, TENANT, [HOST])

    device_id = _link(api, headers, ALL_CAPS)

    pack = _pack(pg_store, device_id)
    assert set(pack["allowlist"]) == {"origins", "apps"}
    assert policy.verify_pack(pack)


def test_upload_hosts_need_the_feature_the_capability_and_a_declaration(client, pg_store):
    api, headers = client
    device_id = _link(api, headers)

    assert _announce(api, headers, device_id).json()["changed"] is True
    assert "upload_hosts" not in _pack(pg_store, device_id)["allowlist"]  # nothing declared

    features.set_upload_hosts(pg_store, TENANT, [HOST])
    _announce(api, headers, device_id, [])
    _announce(api, headers, device_id)
    assert "upload_hosts" not in _pack(pg_store, device_id)["allowlist"]  # not approved

    api.patch(f"/devices/{device_id}", headers=headers[OWNER], json={"capabilities": ALL_CAPS})
    pack = _pack(pg_store, device_id)
    assert pack["allowlist"]["upload_hosts"] == [HOST]
    assert policy.verify_pack(pack)

    api.patch(f"/devices/{device_id}", headers=headers[OWNER],
              json={"capabilities": ["replay_web"]})
    assert "upload_hosts" not in _pack(pg_store, device_id)["allowlist"]


def test_a_host_with_a_path_reaches_only_a_machine_that_can_read_it(client, pg_store):
    """Red when the entry goes into an older host's pack: it would refuse the whole pack."""
    api, headers = client
    device_id = _link(api, headers, ALL_CAPS)
    features.set_upload_hosts(pg_store, TENANT, [HOST, "s3.example.test/kho"])

    _announce(api, headers, device_id)
    assert _pack(pg_store, device_id)["allowlist"]["upload_hosts"] == [HOST]

    _announce(api, headers, device_id, ["folder_transfer", "folder_transfer_form"])
    assert _pack(pg_store, device_id)["allowlist"]["upload_hosts"] == [
        HOST, "s3.example.test/kho"]


def test_announcing_again_changes_nothing_and_unknown_names_are_dropped(client, pg_store):
    api, headers = client
    device_id = _link(api, headers)
    first = _announce(api, headers, device_id, ["folder_transfer", "from_the_future"])
    version = _pack(pg_store, device_id)["policy_version"]

    again = _announce(api, headers, device_id)

    assert first.json()["features"] == ["folder_transfer"]
    assert again.json()["changed"] is False
    assert _pack(pg_store, device_id)["policy_version"] == version
    assert _announce(api, headers, device_id, who=OTHER).status_code == 404


def test_only_it_declares_upload_hosts_and_every_ready_machine_is_resigned(client, pg_store):
    api, headers = client
    ready = seed_device(pg_store, user_sub=ADMIN, tenant_id=ADMIN_TENANT, capabilities=ALL_CAPS)
    old = seed_device(pg_store, user_sub=ADMIN, tenant_id=ADMIN_TENANT, pubkey=PUBKEY_B,
                      capabilities=ALL_CAPS)
    assert _announce(api, headers, ready, who=ADMIN).status_code == 200

    assert api.put("/devices/upload-hosts", headers=headers[OWNER],
                   json={"hosts": [HOST]}).status_code == 403
    answer = api.put("/devices/upload-hosts", headers=headers[ADMIN],
                     json={"hosts": [f"{HOST.upper()}:443", HOST]})

    assert answer.json() == {"hosts": [HOST], "machines": 1}, answer.text
    assert api.get("/devices/upload-hosts", headers=headers[ADMIN]).json() == {"hosts": [HOST]}
    assert _pack(pg_store, ready, ADMIN_TENANT)["allowlist"]["upload_hosts"] == [HOST]
    assert _pack(pg_store, old, ADMIN_TENANT) == {}
    with pg_store._conn() as c:
        assert pg_store._fetchone(c, "SELECT 1 FROM audit_events WHERE event_type = ?",
                                  ("device.upload_hosts.updated",))

    api.put("/devices/upload-hosts", headers=headers[ADMIN], json={"hosts": []})
    assert "upload_hosts" not in _pack(pg_store, ready, ADMIN_TENANT)["allowlist"]


@pytest.mark.parametrize("raw", [
    "https://files.example.test", "files.example.test/up?x", "*.example.test", "example",
    "10.0.0.5", "127.0.0.1:9000", "[::1]", "files.example.test:0", "files.example.test:99999",
    "user@files.example.test", "files..example.test", "", " ", None, 7, "a" * 260 + ".test",
])
def test_a_host_that_needs_interpreting_is_refused(raw):
    with pytest.raises(features.DeviceFeatureError):
        features.clean_upload_hosts([raw])


# ── who gets the new jobs ───────────────────────────────────────────────────

def test_folder_jobs_are_leased_only_to_a_machine_that_can_run_them(client, pg_store):
    api, headers = client
    run_id = seed_run(pg_store)
    device_id = _link(api, headers, ALL_CAPS)
    with pg_store._conn() as c:
        jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=run_id, step_id="gui#1", kind="file_upload",
            payload={"level": 2}, user_scope=OWNER, timeout_s=600, device_id=device_id)

    assert _lease(pg_store, device_id) is None
    _announce(api, headers, device_id)
    assert _lease(pg_store, device_id)["kind"] == "file_upload"


def test_the_list_job_is_parked_until_its_owner_picks_a_folder(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    device_id = _link(api, headers, ALL_CAPS)
    _announce(api, headers, device_id)

    job = _list_job(pg_store)

    assert (job["status"], job["degrade_reason"]) == ("degraded", "folder_needed")
    assert _lease(pg_store, device_id) is None
    assert _list_job(pg_store)["job_id"] == job["job_id"]
    waiting = api.get("/devices/jobs/waiting", headers=headers[OWNER]).json()["items"]
    assert [w["degrade_reason"] for w in waiting] == ["folder_needed"]
    assert waiting[0]["workflow_name"] == "Bước chạy trên máy"  # Cowork names it in its dialog


def test_picking_a_folder_grants_it_and_starts_the_job_on_that_machine(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    device_id = _link(api, headers)  # browser capabilities only
    _announce(api, headers, device_id)
    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/Users/an/Khac", "mode": "read"}]})
    job = _list_job(pg_store)

    answer = api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                      json={"device_id": device_id, "root": ROOT + "/"})

    assert answer.status_code == 200, answer.text
    pack = _pack(pg_store, device_id)
    assert {(g["root"], g["mode"]) for g in pack["grants"]} == {
        ("/Users/an/Khac", "read"), (ROOT, "read_write")}
    leased = _lease(pg_store, device_id)
    picked = next(g for g in pack["grants"] if g["root"] == ROOT)
    assert leased["job_id"] == job["job_id"] and leased["device_id"] == device_id
    assert leased["payload"] == {"level": 1, "done_dir": "Đã xong", "grant_id": picked["id"],
                                 "policy_version": pack["policy_version"]}
    caps = api.get(f"/devices/{device_id}", headers=headers[OWNER]).json()["capabilities"]
    assert set(caps) == set(ALL_CAPS)
    # The step retried meanwhile: the picked folder stays, the job is not parked again.
    assert _list_job(pg_store)["status"] == "leased"


def test_a_machine_with_an_old_cowork_is_told_to_update(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    device_id = _link(api, headers)
    job = _list_job(pg_store)

    answer = api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                      json={"device_id": device_id, "root": ROOT})

    assert answer.status_code == 409 and "Cập nhật Cowork" in answer.text
    assert _pack(pg_store, device_id)["grants"] == []


def test_a_plain_retry_cannot_start_a_folder_job(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    job = _list_job(pg_store)

    answer = api.post(f"/devices/jobs/{job['job_id']}/retry", headers=headers[OWNER])

    assert answer.status_code == 409 and "thư mục" in answer.text


def test_nobody_else_can_pick_the_folder(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    device_id = _link(api, headers)
    _announce(api, headers, device_id)
    job = _list_job(pg_store)
    theirs = seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)

    url = f"/devices/jobs/{job['job_id']}/folder"
    assert api.post(url, headers=headers[OTHER],
                    json={"device_id": theirs, "root": ROOT}).status_code == 404
    assert api.post(url, headers=headers[OWNER],
                    json={"device_id": theirs, "root": ROOT}).status_code == 404
    for bad in ("relative/path", "/a/../b"):
        assert api.post(url, headers=headers[OWNER],
                        json={"device_id": device_id, "root": bad}).status_code == 400


# ── schema ──────────────────────────────────────────────────────────────────

def test_the_migration_runs_twice_and_old_rows_keep_working(pg_store):
    from services.runtime.migrations import edge_jobs_teach_kinds, file_transfers

    device_id = seed_device(pg_store)
    for _ in range(2):
        with pg_store._conn() as c:
            file_transfers.apply_postgres(c)
            edge_jobs_teach_kinds.apply_postgres(c)
    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT features FROM edge_devices WHERE device_id = ?", (device_id,)))
    assert row["features"] == []


def test_the_folder_payloads_match_the_contract():
    """The shapes the server writes parse as the generated contract types."""
    from contracts.generated.python import schemas

    schemas.EdgeJobFileList.model_validate(
        {"grant_id": "grn_1", "done_dir": "Đã xong", "policy_version": 3, "level": 1})
    for bad in ("a/b", "a\\b", "", "x" * 81):
        with pytest.raises(ValueError):
            schemas.EdgeJobFileList.model_validate({"grant_id": "grn_1", "done_dir": bad})


@pytest.mark.parametrize("raw,kept", [
    ("E:\\", "E:\\"), ("E:/", "E:/"), ("E:\\Ho so\\", "E:\\Ho so"), ("/", "/"),
    ("/Users/an/Ho so ", "/Users/an/Ho so ")])
def test_the_folder_granted_is_the_folder_picked(raw, kept):
    from services.api.routes_device_grants import _clean_root

    assert _clean_root(raw, typed=False) == kept


def test_the_route_keeps_the_dialogs_path_as_it_is(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    device_id = _link(api, headers)
    _announce(api, headers, device_id)
    job = _list_job(pg_store)
    answer = api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                      json={"device_id": device_id, "root": ROOT + " "})
    assert answer.status_code == 200, answer.text
    assert [g["root"] for g in _pack(pg_store, device_id)["grants"]] == [ROOT + " "]


@pytest.mark.parametrize("reason", ["file_name_unreadable", "too_many_files", "folder_unreadable"])
def test_a_folder_that_cannot_be_listed_can_be_replaced(client, pg_store, reason):
    api, headers = client
    seed_run(pg_store)
    device_id = _link(api, headers)
    _announce(api, headers, device_id)
    job = _list_job(pg_store)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET degrade_reason = ? WHERE job_id = ?",
                       (reason, job["job_id"]))
    answer = api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                      json={"device_id": device_id, "root": ROOT})
    assert answer.status_code == 200, answer.text
