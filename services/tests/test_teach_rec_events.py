"""Teach-session event log — write side (spec teach-recorded-workflow-e2e R-1 / D-13, T-6).

Red when reverted:

* drop the ``last_event_seq`` row-lock bump in ``teach_events.append_in_tx`` for a
  ``max(seq)+1`` read → concurrent appends collide on the PK / skip numbers
  (``test_seq_is_gapless_and_unique_under_concurrent_appends``);
* drop the ``draft_patch`` append / ``draft_version`` bump in
  ``TeamsSessionStore.update`` or ``LockedSession.merge`` → the other door never
  hears about a draft change (``test_update_*``, ``test_locked_transition_*``);
* drop ``expect_version`` from the update predicate → a stale PATCH overwrites
  (``test_stale_version_writes_nothing``);
* drop ``_chat_turn_event`` from ``TeamsChatStore.append_message`` → chat turns
  never reach the other door (``test_chat_rows_append_chat_turn_events``);
* drop ``_redact`` → an identity number lands in the event log (``test_free_text_is_redacted``);
* drop ``_recording_saved_event`` from ``step_recordings.bind``
  (``test_binding_a_recording_appends_recording_saved``).
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest

from services.api.teams_chat_store import TeamsChatStore
from services.api.teams_session_store import DraftVersionStale
from services.runtime import teach_events
from services.tests._teams_store_seam_helpers import OWNER, TENANT, pg_dsn
from services.tests._teams_store_seam_helpers import store as _store


def _events(sid: str, after: int = 0) -> list[dict]:
    return teach_events.list_since(pg_dsn(), session_id=sid, tenant_id=TENANT, after_seq=after)


@pytest.fixture()
def sid() -> str:
    teach_events.set_door(None)
    return _store().create_session(TENANT, owner=OWNER, name="phiên dạy")


def test_seq_is_gapless_and_unique_under_concurrent_appends(sid):
    dsn, errors = pg_dsn(), []

    def worker(n: int) -> None:
        try:
            for i in range(10):
                teach_events.append(dsn, session_id=sid, kind="draft_patch",
                                    payload={"draft_version": 0, "changed": [f"k{n}_{i}"]})
        except Exception as exc:  # noqa: BLE001 — surfaced by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    seqs = [e["seq"] for e in _events(sid)]
    assert seqs == list(range(1, 81))
    assert _store().sync_state(sid)[1] == 80


def test_update_bumps_draft_version_and_appends_draft_patch(sid):
    store = _store()
    teach_events.set_door("cowork")
    v1 = store.update(sid, name="tên mới", phase="propose")
    v2 = store.update(sid, form_draft={"schedule": "daily"})
    assert (v1, v2) == (1, 2)
    events = _events(sid)
    assert [e["kind"] for e in events] == ["draft_patch", "draft_patch"]
    assert events[0]["payload"] == {"draft_version": 1, "changed": ["name", "phase"]}
    assert events[0]["door"] == "cowork"
    assert events[1]["payload"]["draft_version"] == 2
    assert store.sync_state(sid) == (2, 2)


def test_stale_version_writes_nothing(sid):
    store = _store()
    store.update(sid, name="a")
    with pytest.raises(DraftVersionStale):
        store.update(sid, expect_version=0, name="b")
    assert store.get(sid)["name"] == "a"
    assert store.sync_state(sid) == (1, 1)
    assert store.update(sid, expect_version=1, name="c") == 2
    with pytest.raises(KeyError):
        store.update("ts_missing_session", expect_version=0, name="x")


def test_locked_transition_appends_draft_patch(sid):
    store = _store()
    store.begin_trial(sid, TENANT)
    [event] = _events(sid)
    assert event["kind"] == "draft_patch"
    assert event["payload"]["draft_version"] == 1
    assert "active_trial_run_id" in event["payload"]["changed"]


def test_chat_rows_append_chat_turn_events(sid):
    chat = TeamsChatStore(pg_dsn())
    teach_events.set_door("portal")
    chat.append_message(sid, TENANT, "user", "đối chiếu hai file", "recruit", "trn_1")
    chat.append_message(sid, TENANT, "assistant", "Tím đã hiểu", "recruit", "trn_1")
    chat.append_message(sid, TENANT, "tool", "{}", "recruit", "trn_1")
    events = _events(sid)
    assert [(e["kind"], e["door"], e["payload"]["role"]) for e in events] == [
        ("chat_turn", "portal", "user"), ("chat_turn", "server", "assistant")]
    assert events[0]["payload"] == {"turn_id": "trn_1", "role": "user",
                                    "content": "đối chiếu hai file", "phase": "recruit"}
    # A transcript row with no live session has no stream to feed — and no error.
    chat.append_message("ts_no_such_session", TENANT, "user", "x", "recruit", "trn_2")
    # Another tenant's write never lands in this session's log.
    chat.append_message(sid, "long_chau", "user", "y", "recruit", "trn_3")
    assert len(_events(sid)) == 2


def test_free_text_is_redacted(sid):
    teach_events.append(pg_dsn(), session_id=sid, kind="chat_turn",
                        payload={"turn_id": "t", "role": "user",
                                 "content": "CCCD của tôi 001203004567"})
    [event] = _events(sid)
    assert "001203004567" not in event["payload"]["content"]
    assert event["payload"]["turn_id"] == "t"


def test_unknown_kind_or_door_fails_loud(sid):
    with pytest.raises(teach_events.TeachEventError):
        teach_events.append(pg_dsn(), session_id=sid, kind="draft_updated", payload={})
    with pytest.raises(teach_events.TeachEventError):
        teach_events.append(pg_dsn(), session_id=sid, kind="chat_turn", payload={},
                            door="mobile")
    with pytest.raises(KeyError):
        teach_events.append(pg_dsn(), session_id="ts_missing", kind="chat_turn", payload={})


def test_purge_keeps_the_counter(sid):
    from services.runtime.db_pool import pooled_connection

    for _ in range(3):
        teach_events.append(pg_dsn(), session_id=sid, kind="draft_patch",
                            payload={"draft_version": 0, "changed": []})
    with pooled_connection(pg_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE teach_session_events SET created_at = NOW() - INTERVAL '31 days' "
                        "WHERE teach_session_id = %s AND seq < 3", (sid,))
        conn.commit()
    with pooled_connection(pg_dsn()) as conn:
        assert teach_events.purge_expired(conn) == 2
    later = datetime.now(timezone.utc) + timedelta(days=40)
    assert [e["seq"] for e in _events(sid)] == [3]
    event = teach_events.append(pg_dsn(), session_id=sid, kind="draft_patch",
                                payload={"draft_version": 0, "changed": []})
    assert event["seq"] == 4  # a purged seq is never handed out again
    with pooled_connection(pg_dsn()) as conn:
        assert teach_events.purge_expired(conn, now=later) == 2


def test_binding_a_recording_appends_recording_saved(sid):
    from services.runtime.db_pool import pooled_connection
    from services.runtime.devices import step_recordings
    from services.runtime.store import Store

    rt = Store(pg_dsn())
    with pooled_connection(pg_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO skill_recordings (id, tenant_id, name, version, current_version, "
                "recorded_steps, recorded_at, recorded_by, created_by, status, "
                "team_session_id, source_key) VALUES ('rec_evt_1', %s, 'r', 3, 3, "
                "'[]'::jsonb, NOW(), %s, %s, 'draft', %s, 'tai_file')",
                (TENANT, OWNER, OWNER, sid))
        step_recordings.bind(rt, conn, tenant_id=TENANT, teach_session_id=sid,
                             step_key="tai_file", recording_id="rec_evt_1", actor=OWNER,
                             recorded_here=False)
        conn.commit()
    [event] = _events(sid)
    assert event["kind"] == "recording.saved"
    assert event["payload"] == {"recording_id": "rec_evt_1", "version": 3,
                                "step_key": "tai_file"}


def test_a_chat_card_rides_on_its_chat_turn_event(sid):
    """S1-I (S1-E request 2): the ``run_result`` card pushed into the owner's chat
    (``run_summary._push_chat_card`` → ``tool_calls=[{"card": …}]``) reaches the other
    door LIVE in ``TeachChatTurnPayload.card`` — red when ``_chat_turn_event`` drops it."""
    card = {"card": "run_result", "run_id": "run_x", "numbers": {"counts": {"matched": 3}},
            "narrative": None, "narrative_status": "none", "artifacts": []}
    chat = TeamsChatStore()
    chat.append_message(sid, TENANT, "assistant", "Xong việc.", "run_result",
                        "run_result:run_x:succeeded", tool_calls=[{"card": card}])
    chat.append_message(sid, TENANT, "assistant", "không có thẻ", "recruit", "trn_9")
    first, second = [e["payload"] for e in _events(sid) if e["kind"] == "chat_turn"]
    assert first["card"] == card and first["phase"] == "run_result"
    assert "card" not in second
