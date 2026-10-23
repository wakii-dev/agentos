"""Test-replay reads — S2-L B-1 (spec teach-recorded-workflow-e2e; contract
``list_device_test_replays`` / ``get_device_test_replay_screenshot``).

Each test is red when the rule it names is removed:

* the list answers the NEWEST replay of every step of one session (drop the
  latest-per-step query ⇒ older rows leak in), ``stale`` as the single read;
* both reads are the teach-session owner's only — a co-worker gets 404 (drop the
  owner check ⇒ red);
* the screenshot streams through the API as ``image/jpeg`` with
  ``Cache-Control: private, no-store`` (drop the header ⇒ red), from the key the
  server minted for that row only — a step without one, an object that is gone or a
  tampered key is 404.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.devices import replay_test_ingest
from services.tests._de_support import OTHER, OWNER, seed_device
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    DOWNLOAD_STEPS, client, internal_post, rows, seed_recording, signer, teach_session,
    typed_schema,
)

JPEG = b"\xff\xd8\xff\xe0fake-jpeg-bytes\xff\xd9"


@pytest.fixture()
def ready(client, pg_store):
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_dl", steps=DOWNLOAD_STEPS, config=typed_schema())
    return api, headers, teach_session()


@pytest.fixture()
def store(monkeypatch):
    """The object store as the host left it: a report and (maybe) a screenshot."""
    state = {"report": {}, "shot": JPEG}

    def read(key):
        if key.endswith("/replay-report.json"):
            return json.dumps(state["report"]).encode()
        if key.endswith("/failed-step.jpg"):
            return state["shot"]
        return None

    monkeypatch.setattr(replay_test_ingest, "_read_object", read)
    return state


def _create(api, headers, session: str, step_key: str = "s_fetch", who: str = OWNER):
    body = {"teach_session_id": session, "step_key": step_key, "recording_id": "rec_dl",
            "sample": {"date_from": "2026-10-01", "branch": "DN"}}
    response = api.post("/devices/test-replays", headers=headers[who], json=body)
    assert response.status_code == 202, response.text
    return response.json()["test_replay_id"]


def _at(pg_store, test_replay_id: str, minutes_ago: int) -> None:
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_test_replays SET created_at = NOW() - "
                       "make_interval(mins => ?) WHERE test_replay_id = ?",
                       (minutes_ago, test_replay_id))


def _fail_with_screenshot(api, pg_store, store, etr: str) -> str:
    """Report ``etr`` failed at step 4 with the minted screenshot; returns that key."""
    job = rows(pg_store, "SELECT job_id, payload FROM edge_jobs WHERE test_replay_id = ?",
               (etr,))[0]
    payload = job["payload"] if isinstance(job["payload"], dict) else json.loads(job["payload"])
    shot = payload["screenshot_upload"]["object_key"]
    store["report"] = {"failed_step_seq": 4, "fail_reason": "step_failed", "steps": [
        {"seq": 1, "action": "navigate", "status": "ok"},
        {"seq": 4, "action": "click", "status": "failed", "error": "selector",
         "screenshot_object_key": shot}]}
    device_id = rows(pg_store, "SELECT device_id FROM edge_devices LIMIT 1")[0]["device_id"]
    internal_post(api, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l1"})
    internal_post(api, f"/internal/edge/jobs/{job['job_id']}/report",
                  {"device_id": device_id, "status": "failed", "error": "không thấy nút"})
    return shot


# ── list: newest per step, owner only ────────────────────────────────────────

def test_the_list_answers_the_newest_replay_of_every_step(ready, pg_store):
    api, headers, session = ready
    old = _create(api, headers, session)
    new = _create(api, headers, session)
    other_step = _create(api, headers, session, step_key="s_other")
    _at(pg_store, old, 10)
    _at(pg_store, new, 1)
    _at(pg_store, other_step, 5)
    _create(api, headers, teach_session())  # another session of mine — not listed

    response = api.get("/devices/test-replays", params={"teach_session_id": session},
                       headers=headers[OWNER])

    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [(i["step_key"], i["test_replay_id"]) for i in items] == [
        ("s_fetch", new), ("s_other", other_step)]
    single = api.get(f"/devices/test-replays/{new}", headers=headers[OWNER]).json()
    assert items[0] == single  # the ONE row view (stale, verdict…) — not a second shape


def test_the_list_marks_stale_evidence_like_the_single_read(ready, pg_store):
    api, headers, session = ready
    _create(api, headers, session)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET version = 2, current_version = 2 "
                       "WHERE id = 'rec_dl'")
    items = api.get("/devices/test-replays", params={"teach_session_id": session},
                    headers=headers[OWNER]).json()["items"]
    assert [i["stale"] for i in items] == [True]


def test_an_empty_session_lists_nothing(ready):
    api, headers, session = ready
    response = api.get("/devices/test-replays", params={"teach_session_id": session},
                       headers=headers[OWNER])
    assert response.status_code == 200 and response.json() == {"items": []}


def test_a_coworkers_session_list_is_404_and_the_session_id_is_required(ready):
    api, headers, session = ready
    _create(api, headers, session)
    theirs = api.get("/devices/test-replays", params={"teach_session_id": session},
                     headers=headers[OTHER])
    assert theirs.status_code == 404
    assert api.get("/devices/test-replays", headers=headers[OWNER]).status_code == 422


# ── screenshot: streamed, no-store, minted key only ──────────────────────────

def test_the_failing_step_screenshot_streams_as_private_no_store_jpeg(ready, pg_store, store):
    api, headers, session = ready
    etr = _create(api, headers, session)
    _fail_with_screenshot(api, pg_store, store, etr)

    shot = api.get(f"/devices/test-replays/{etr}/screenshot", headers=headers[OWNER])

    assert shot.status_code == 200, shot.text
    assert shot.content == JPEG
    assert shot.headers["content-type"] == "image/jpeg"
    assert shot.headers["cache-control"] == "private, no-store"
    by_seq = api.get(f"/devices/test-replays/{etr}/screenshot", params={"seq": 4},
                     headers=headers[OWNER])
    assert by_seq.status_code == 200 and by_seq.content == JPEG


def test_a_coworker_never_gets_the_screenshot(ready, pg_store, store):
    api, headers, session = ready
    etr = _create(api, headers, session)
    _fail_with_screenshot(api, pg_store, store, etr)
    theirs = api.get(f"/devices/test-replays/{etr}/screenshot", headers=headers[OTHER])
    assert theirs.status_code == 404
    assert theirs.content != JPEG


def test_a_step_without_screenshot_or_a_gone_object_is_404(ready, pg_store, store):
    api, headers, session = ready
    etr = _create(api, headers, session)
    url = f"/devices/test-replays/{etr}/screenshot"
    assert api.get(url, headers=headers[OWNER]).status_code == 404  # pending: no failed step
    _fail_with_screenshot(api, pg_store, store, etr)

    assert api.get(url, params={"seq": 1}, headers=headers[OWNER]).status_code == 404
    store["shot"] = None
    assert api.get(url, headers=headers[OWNER]).status_code == 404
    assert api.get(url, params={"seq": -1}, headers=headers[OWNER]).status_code == 422


def test_only_the_key_minted_for_the_row_is_ever_read(ready, pg_store, store, monkeypatch):
    """Defence in depth: even a stored step result naming another object (written
    behind ingest's back) is not served — the key is the row's minted one or nothing."""
    api, headers, session = ready
    etr = _create(api, headers, session)
    _fail_with_screenshot(api, pg_store, store, etr)
    tampered = [{"seq": 4, "action": "click", "status": "failed",
                 "screenshot_object_key": "edge/other-tenant/etr_x/s/failed-step.jpg"}]
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_test_replays SET step_results = ? "
                       "WHERE test_replay_id = ?", (json.dumps(tampered), etr))
    read = []
    monkeypatch.setattr(replay_test_ingest, "_read_object",
                        lambda key: read.append(key) or JPEG)

    shot = api.get(f"/devices/test-replays/{etr}/screenshot", headers=headers[OWNER])

    assert shot.status_code == 404 and read == []
