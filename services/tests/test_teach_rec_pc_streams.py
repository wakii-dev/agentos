"""Review patch PC (spec teach-recorded-workflow-e2e R-16 / D-13 / D-14): live streams.

Real migrated PostgreSQL (the per-test default DB behind ``AGENTOS_DB_URL``, which the
bus writes to). Each test is red when the fix it names is reverted:

* UI-1 — a run-stream id is the run's durable ``seq``: it keeps counting after the bus
  forgets everything (another API replica / a restart), and a stream opened there
  replays from ``Last-Event-ID`` out of Postgres — no frame is skipped or re-numbered;
  no header replays the whole log (a page opened late still sees ``awaiting_login``);
* UI-1 — a frame whose durable append fails is refused loudly (counted), never
  "published" with an id nobody can resume from;
* NE-3 — the housekeeping reaper purges both stream logs past 30 days;
* NE-6 — a stored card keeps its ids (``run_id``, ``artifact_id``) while its free text is masked.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

RUN = "run_pc_stream"


@pytest.fixture(autouse=True)
def _fresh_bus():
    from services.api.sse_bus import sse_bus

    sse_bus._reset_for_tests()
    yield
    sse_bus._reset_for_tests()


class _Req:
    """The two things a drain asks of a Starlette request."""

    def __init__(self, last_event_id: str | None = None):
        self.headers = {} if last_event_id is None else {"Last-Event-ID": last_event_id}

    async def is_disconnected(self) -> bool:
        return False


def _publish(kind: str, data: dict) -> int:
    from services.api.sse_bus import sse_bus, topic_run_events

    return sse_bus.publish_sync(topic_run_events(RUN), kind, data, run_id=RUN, tenant="fptshop")


async def _frames(last_event_id: str | None, n: int) -> list:
    from services.api.config import get_db_url
    from services.api.routes_streams import _resume_point, stream_run_events

    req = _Req(last_event_id)
    gen = stream_run_events(req, run_id=RUN, last_seq=_resume_point(req), dsn=get_db_url())
    out = []
    try:
        async with asyncio.timeout(5):
            async for frame in gen:
                out.append(frame)
                if len(out) == n:
                    break
    finally:
        await gen.aclose()
    return out


def test_run_stream_ids_are_durable_across_pods_and_restarts():
    assert [_publish("run.running", {"i": 1}), _publish("map_item_like", {"i": 2})] == [1, 2]
    from services.api.sse_bus import sse_bus

    sse_bus._reset_for_tests()  # another replica / a restarted API: its counter is 0
    assert _publish("run.awaiting_login", {"i": 3}) == 3
    frames = asyncio.run(_frames("1", 2))  # the reconnect lands on that pod
    assert [f.id for f in frames] == ["2", "3"]
    bodies = [json.loads(f.data) for f in frames]
    assert [b["data"]["i"] for b in bodies] == [2, 3]
    assert bodies[1]["event"] == "run.awaiting_login" and bodies[1]["run_id"] == RUN
    assert frames[1].event == "run.awaiting_login"


def test_no_last_event_id_replays_the_whole_log():
    _publish("run.running", {"i": 1})
    _publish("awaiting_login_like", {"i": 2})
    assert [f.id for f in asyncio.run(_frames(None, 2))] == ["1", "2"]
    assert [f.id for f in asyncio.run(_frames("garbage", 2))] == ["1", "2"]


def test_a_live_frame_is_read_from_the_log_after_the_wake_up():
    async def go():
        from services.api.config import get_db_url
        from services.api.routes_streams import stream_run_events

        gen = stream_run_events(_Req("0"), run_id=RUN, last_seq=0, dsn=get_db_url())
        task = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0.3)
        await asyncio.to_thread(_publish, "run.succeeded", {"i": 9})
        async with asyncio.timeout(5):
            frame = await task
        await gen.aclose()
        return frame

    frame = asyncio.run(go())
    assert frame.id == "1" and json.loads(frame.data)["data"] == {"i": 9}


def test_a_frame_that_cannot_be_made_durable_is_refused_and_counted(monkeypatch):
    from services.runtime import run_stream_events as rse

    def down(*_a, **_k):
        raise ConnectionError("postgres unreachable")

    monkeypatch.setattr(rse, "append", down)
    before = rse.RUN_STREAM_PERSIST_ERRORS._value.get()
    with pytest.raises(ConnectionError):
        _publish("run.running", {})
    assert rse.RUN_STREAM_PERSIST_ERRORS._value.get() == before + 1


def test_other_topics_stay_in_memory():
    from services.api.sse_bus import TOPIC_RUNS_GLOBAL, sse_bus
    from services.runtime.run_stream_events import run_id_of

    assert run_id_of(TOPIC_RUNS_GLOBAL) is None and run_id_of("teach_events:x") is None
    assert sse_bus.publish_sync(TOPIC_RUNS_GLOBAL, "run.created", {}) == 1


# ── NE-3: retention ──────────────────────────────────────────────────────────

def test_the_reaper_purges_both_stream_logs_past_thirty_days(pg_store):
    from services.api import devices_gc

    old = datetime.now(timezone.utc) - timedelta(days=31)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO run_stream_events (run_id, seq, tenant_id, event, "
                          "envelope, created_at) VALUES ('r_old', 1, 'fptshop', 'e', '{}', %s),"
                          " ('r_new', 1, 'fptshop', 'e', '{}', NOW())", (old,))
        pg_store._exec(c, "INSERT INTO teach_session_events (tenant_id, teach_session_id, seq, "
                          "kind, payload, created_at) VALUES ('fptshop', 'ts_old', 1, "
                          "'chat_turn', '{}', %s), ('fptshop', 'ts_new', 1, 'chat_turn', "
                          "'{}', NOW())", (old,))
    assert devices_gc.reap_once(pg_store, []) == {"ok": True, "failed": []}
    with pg_store._conn() as c:
        runs = [r["run_id"] for r in pg_store._fetchall(c, "SELECT run_id FROM "
                                                           "run_stream_events", ())]
        teach = [r["teach_session_id"] for r in pg_store._fetchall(
            c, "SELECT teach_session_id FROM teach_session_events", ())]
    assert runs == ["r_new"] and teach == ["ts_new"]


# ── NE-6: card ids survive redaction ─────────────────────────────────────────

def test_a_stored_card_keeps_its_ids_and_masks_its_free_text():
    from services.runtime.teach_events import _redact

    card = {"card": "run_result", "run_id": "run_001203004567",
            "narrative_status": "verified",
            "narrative": "CCCD 001203004567 đã đối chiếu",
            "artifacts": [{"artifact_id": 1203004567, "name": "ket-qua.xlsx"}]}
    out = _redact({"content": "CCCD của tôi 001203004567", "card": card}, "fptshop")
    assert "001203004567" not in out["content"]
    assert "001203004567" not in out["card"]["narrative"]
    assert out["card"]["artifacts"][0]["artifact_id"] == card["artifacts"][0]["artifact_id"]
    assert out["card"]["run_id"] == card["run_id"] and out["card"]["card"] == "run_result"
