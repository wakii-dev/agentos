"""Page read per sheet row — the machine-job edges the plan relies on (spec
cowork-sheet-row-enrich H1, H6, H9; Stage-2 carry-over #8 + host lane F2 findings).

Red when removed:
* ``replay_test.create`` puts the recording's ``effect`` on the job payload — the host
  honours the owner's read-only origins only for a ``read`` job;
* ``replay_test`` reports ``origin_mismatch`` under its own code (not ``recording_invalid``);
* ``session_probe.targets_for_workflow`` skips a capture-only recording (no login probe);
* the activation extras skip a map fed by a run input (no ``rows_required``), and the
  copy names the configured row ceiling.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import page_read_plan_recording as reader
from services.runtime.devices.capabilities import CAPABILITY_FILE_WRITE, DEFAULT_CAPABILITIES
from services.tests._de_support import OWNER, TENANT, seed_device
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    client, rows, seed_recording, signer, teach_session,
)

RECORDING = "rec_reader"
ORIGIN = "https://www.facebook.com"
ROOT = "/Users/an/RAI Cowork/Tải về"
WRITER = [*DEFAULT_CAPABILITIES, CAPABILITY_FILE_WRITE]


@pytest.fixture()
def ready(client, pg_store):
    """A capture-only reader recording + a machine that may download into a folder."""
    api, headers = client
    seed_recording(pg_store, recording_id=RECORDING, steps=[dict(s) for s in reader.READER_STEPS],
                   config=reader.param_schema(), target_url=ORIGIN, effect="read")
    device = seed_device(pg_store, user_sub=OWNER, capabilities=WRITER)
    body = {"grants": [{"root": ROOT, "mode": "read_write"}]}
    response = api.put(f"/devices/{device}/grants", json=body, headers=headers[OWNER])
    assert response.status_code == 200, response.text
    return api, headers


def _test_replay(api, headers, url: str):
    body = {"teach_session_id": teach_session(), "step_key": "trang_cua_tung_link",
            "recording_id": RECORDING, "sample": {"url": url}}
    return api.post("/devices/test-replays", headers=headers[OWNER], json=body)


def test_a_read_recordings_test_replay_job_carries_effect_read(ready, pg_store):
    api, headers = ready
    response = _test_replay(api, headers, f"{ORIGIN}/reel/111")
    assert response.status_code == 202, response.text
    (job,) = rows(pg_store, "SELECT payload FROM edge_jobs WHERE test_replay_id = ?",
                  (response.json()["test_replay_id"],))
    payload = job["payload"] if isinstance(job["payload"], dict) else json.loads(job["payload"])
    assert payload["effect"] == "read"
    assert payload["steps"][0]["url"] == f"{ORIGIN}/reel/111"
    assert payload["steps"][1]["action"] == "capture_page"


def test_a_row_link_on_another_site_is_origin_mismatch_not_recording_invalid(ready, pg_store):
    api, headers = ready
    response = _test_replay(api, headers, "https://elsewhere.example.test/p/1")
    assert response.status_code == 422, response.text
    (item,) = response.json()["detail"]
    assert item["type"] == "origin_mismatch"
    assert rows(pg_store, "SELECT job_id FROM edge_jobs WHERE kind = 'replay_test'") == []


def test_a_capture_only_recording_gets_no_login_probe(pg_store):
    from services.tests.test_teach_rec_probe import DEVICE_STEP, _targets, _workflow

    seed_recording(pg_store, recording_id=RECORDING, steps=[dict(s) for s in reader.READER_STEPS],
                   config=reader.param_schema(), target_url=ORIGIN, effect="read")
    reader_step = {**DEVICE_STEP, "id": "pages__device",
                   "inputs": {**DEVICE_STEP["inputs"], "recording_id": RECORDING,
                              "step_id": "pages__device"}}
    _workflow(pg_store, steps=[DEVICE_STEP, reader_step])
    assert [t.origin for t in _targets(pg_store)] == ["https://bi.example.test"]


def test_activation_extras_skip_a_map_fed_by_a_run_input():
    from services.api._teach_activation_extras import _validated_param_sets

    definition = {"steps": [{"id": "pages_map", "kind": "map", "type": "noop", "map": {
        "over": {"input": "sheet_upload", "column": "Link", "key": "sheet_row"}}}]}
    assert _validated_param_sets(None, tenant_id=TENANT, definition=definition,
                                 drafts={}) == {}


def test_a_param_set_list_too_long_names_the_configured_ceiling():
    from services.api._teach_activation_extras import (
        ActivationExtrasInvalid, _validated_param_sets,
    )
    from services.api.config_tunables import get_map_max_rows

    ceiling = get_map_max_rows()
    definition = {"steps": [{"id": "m", "kind": "map", "type": "noop", "map": {}}]}
    draft = {"rows": [{"label": f"r{i}", "values": {}} for i in range(ceiling + 1)]}
    with pytest.raises(ActivationExtrasInvalid) as caught:
        _validated_param_sets(None, tenant_id=TENANT, definition=definition,
                              drafts={"m": draft})
    assert f"tối đa {ceiling} dòng" in caught.value.errors[0]["msg"]
