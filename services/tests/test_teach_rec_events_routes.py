"""Teach-session sync routes + run-stream frames (spec teach-recorded-workflow-e2e
R-1 / R-16, D-13, T-6).

Red when reverted:

* drop the owner check in ``routes_teach_events._owned_session`` → another user
  (same tenant) streams the session (``test_events_route_is_owner_only``);
* replay from the bus buffer instead of Postgres / ignore ``Last-Event-ID`` →
  ``test_stream_replays_after_last_event_id_then_tails`` sees the wrong seqs;
* drop the 409 mapping / ``expect_version`` in ``patch_draft_meta`` → a stale PATCH
  wins (``test_patch_with_a_stale_draft_version_is_409``);
* drop ``draft_version`` / ``last_event_seq`` from ``get_draft``
  (``test_detail_carries_the_sync_counters``);
* drop the ``mine`` filter (``test_mine_lists_only_my_sessions_even_for_admin``);
* drop ``bind_teach_door`` from the chat router → chat events lose their door
  (``test_chat_route_appends_both_turns``);
* drop ``_check_run_frame`` → malformed run frames reach both doors
  (``test_run_frames_*``).
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime import teach_events
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _auth_headers_admin,
    _env_setup,
    auth_headers,
    auth_headers_operator,
    auth_headers_same_tenant,
    client,
)
from services.tests._teams_store_seam_helpers import OWNER, TENANT, pg_dsn
from services.tests._teams_store_seam_helpers import store as _store


@pytest.fixture()
def sid() -> str:
    teach_events.set_door(None)
    return _store().create_session(TENANT, owner=OWNER, name="phiên hai cửa")


def _append(sid: str, n: int) -> None:
    for i in range(n):
        teach_events.append(pg_dsn(), session_id=sid, kind="draft_patch",
                            payload={"draft_version": i, "changed": ["name"]})


class _FakeRequest:
    def __init__(self) -> None:
        self.closed = False

    async def is_disconnected(self) -> bool:
        return self.closed


# ── GET /teach/{id}/events ───────────────────────────────────────────────────

def test_events_route_is_owner_only(client, sid, auth_headers, auth_headers_same_tenant,
                                    auth_headers_operator, monkeypatch):
    from services.api import routes_teach_events

    async def _one_frame(request, **kw):  # finite stream: a wrong 200 must not hang
        yield routes_teach_events.ServerSentEvent(data="{}", event="probe", id="1")

    monkeypatch.setattr(routes_teach_events, "stream_session_events", _one_frame)
    for headers in (auth_headers_same_tenant, auth_headers_operator):
        assert client.get(f"/teach/{sid}/events", headers=headers).status_code == 404
    assert client.get("/teach/ts_nobody/events",
                      headers=auth_headers_same_tenant).status_code == 404
    owner = client.get(f"/teach/{sid}/events", headers=auth_headers)
    assert owner.status_code == 200
    assert owner.headers["content-type"].startswith("text/event-stream")
    assert "event: probe" in owner.text


def test_stream_replays_after_last_event_id_then_tails(sid):
    _append(sid, 3)

    async def run() -> list:
        req = _FakeRequest()
        gen = teach_events_stream(req, sid, last_seq=1)
        frames = [await anext(gen), await anext(gen)]
        # Live: a write committed while the stream waits arrives via the bus wake-up
        # within the R-1 budget (≤ 2 s) — not on the 5 s safety poll.
        await asyncio.to_thread(_append, sid, 1)
        frames.append(await asyncio.wait_for(anext(gen), timeout=2))
        req.closed = True
        await gen.aclose()
        return frames

    frames = asyncio.run(run())
    assert [f.id for f in frames] == ["2", "3", "4"]
    body = json.loads(frames[0].data)
    assert set(body) == {"seq", "kind", "at", "door", "payload"}
    assert body["seq"] == 2 and frames[0].event == "draft_patch"


def test_a_lost_wake_up_is_recovered_from_postgres(sid, monkeypatch):
    """The bus is only a wake-up: with publishing broken, the safety poll still
    delivers the row (durability lives in Postgres)."""
    from services.api import routes_teach_events

    monkeypatch.setattr(routes_teach_events, "SAFETY_POLL_SECONDS", 0.2)
    monkeypatch.setattr(teach_events, "publish", lambda event: None)

    async def run():
        req = _FakeRequest()
        gen = teach_events_stream(req, sid, last_seq=0)
        task = asyncio.ensure_future(anext(gen))
        await asyncio.sleep(0.1)
        await asyncio.to_thread(_append, sid, 1)
        frame = await asyncio.wait_for(task, timeout=5)
        req.closed = True
        await gen.aclose()
        return frame

    assert asyncio.run(run()).id == "1"


def teach_events_stream(req, sid: str, *, last_seq: int):
    from services.api.routes_teach_events import stream_session_events

    return stream_session_events(req, session_id=sid, tenant_id=TENANT, last_seq=last_seq,
                                 dsn=pg_dsn())


# ── GET / PATCH /teach/{id}, GET /teach?mine=1 ───────────────────────────────

def test_detail_carries_the_sync_counters(client, sid, auth_headers):
    _store().update(sid, name="x")
    data = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
    assert data["draft_version"] == 1 and data["last_event_seq"] == 1


def test_patch_with_a_stale_draft_version_is_409(client, sid, auth_headers):
    ok = client.patch(f"/teach/{sid}", json={"name": "A", "draft_version": 0},
                      headers={**auth_headers, "X-AgentOS-Door": "cowork"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["data"]["draft_version"] == 1
    stale = client.patch(f"/teach/{sid}", json={"name": "B", "draft_version": 0},
                         headers=auth_headers)
    assert stale.status_code == 409, stale.text
    assert "draft_version_stale" in stale.text
    assert _store().get(sid)["name"] == "A"
    # A version-only PATCH (nothing to change) is checked too.
    assert client.patch(f"/teach/{sid}", json={"draft_version": 0},
                        headers=auth_headers).status_code == 409
    # Legacy client (no version) — accepted unchecked.
    assert client.patch(f"/teach/{sid}", json={"name": "C"},
                        headers=auth_headers).json()["data"]["draft_version"] == 2
    events = teach_events.list_since(pg_dsn(), session_id=sid, tenant_id=TENANT, after_seq=0)
    assert [(e["kind"], e["door"]) for e in events] == [("draft_patch", "cowork"),
                                                         ("draft_patch", None)]


def test_mine_lists_only_my_sessions_even_for_admin(client, sid):
    admin = _auth_headers_admin(client)
    everyone = client.get("/teach", headers=admin).json()["data"]
    assert sid in {s["session_id"] for s in everyone}
    mine = client.get("/teach?mine=1", headers=admin).json()["data"]
    assert sid not in {s["session_id"] for s in mine}


def test_chat_route_appends_both_turns(client, sid, auth_headers):
    resp = client.post(f"/teach/{sid}/chat", json={"message": "đối chiếu hai file mẫu"},
                       headers={**auth_headers, "X-AgentOS-Door": "cowork"})
    assert resp.status_code == 200, resp.text
    events = teach_events.list_since(pg_dsn(), session_id=sid, tenant_id=TENANT, after_seq=0)
    turns = [(e["door"], e["payload"]["role"]) for e in events if e["kind"] == "chat_turn"]
    assert turns == [("cowork", "user"), ("server", "assistant")]


# ── run-stream frames (map_item · awaiting_login · run_result) ───────────────

def _published(run_id: str) -> list[tuple[str, dict]]:
    from services.api.sse_bus import sse_bus, topic_run_events

    return [(env["event"], env["data"]) for _eid, env in sse_bus._replay[topic_run_events(run_id)]]


def test_run_frames_valid_shapes_reach_the_run_stream():
    from services.api.routes_streams import publish_run_frame

    run_id = "run_frames_ok"
    publish_run_frame(run_id, "map_item", {"step_id": "n1", "index": 0, "total": 3,
                                           "status": "running", "row_label": "Hà Nội"})
    publish_run_frame(run_id, "awaiting_login", {
        "step_id": "n1", "origin": "https://portal.example.test", "profile_mode": "isolated",
        "profile_key": "a" * 64, "row_label": "Hà Nội", "job_id": None})
    publish_run_frame(run_id, "awaiting_login", {
        "step_id": "n2", "origin": "https://bi.example.test", "profile_mode": "default"})
    publish_run_frame(run_id, "run_result", {"run_id": run_id, "narrative_status": "held"})
    assert [k for k, _ in _published(run_id)] == [
        "map_item", "awaiting_login", "awaiting_login", "run_result"]


@pytest.mark.parametrize("kind, data", [
    ("map_item", {"step_id": "n1", "index": 3, "total": 3, "status": "ok"}),
    ("map_item", {"step_id": "n1", "index": 0, "total": 1, "status": "done"}),
    ("map_item", {"step_id": "n1", "index": 0, "total": 1, "status": "ok", "extra": 1}),
    ("map_item", {"step_id": "n1", "total": 1, "status": "ok"}),
    ("awaiting_login", {"step_id": "n", "origin": "o", "profile_mode": "isolated"}),
    ("awaiting_login", {"step_id": "n", "origin": "o", "profile_mode": "default",
                        "profile_key": "a" * 64}),
    ("awaiting_login", {"step_id": "n", "origin": "o", "profile_mode": "isolated",
                        "profile_key": "account-name"}),
    ("run_result", {"run_id": "another_run", "narrative_status": "verified"}),
    ("map_items", {}),
])
def test_run_frames_malformed_payloads_are_refused(kind, data):
    from services.api.routes_streams import RunFrameInvalid, publish_run_frame

    with pytest.raises(RunFrameInvalid):
        publish_run_frame("run_frames_bad", kind, data)
    assert _published("run_frames_bad") == []
