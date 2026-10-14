"""Heartbeat-based liveness for recording Test-Run replays.

A recording Test Run replays as an in-process asyncio task inside the API pod and
persists only the FINAL result to ``agent_recordings.test_result``. If that pod is
rolled out / OOM-killed / crashes mid-replay, the task dies and the terminal result
is never written — the row stays ``status='running'``. Before this fix it stayed
"running" for the full ``replay_download_timeout_s + 300`` (~95 min) download budget,
so the review page polled forever. Now the job emits a ``heartbeat_at`` every
``recording_test_run_heartbeat_interval_s``; ``_is_stale_running`` fails a row whose
heartbeat aged past ``recording_test_run_liveness_timeout_s`` (~2 min) — fast, safe
across replicas (a live replay keeps heart-beating on its owning pod), and WITHOUT
falsely failing a genuinely slow-but-alive long download.

These are pure-function tests on ``_is_stale_running`` (no DB / browser needed).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from services.api.config import settings
from services.api.routes_recording_library import _is_stale_running


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _ago(seconds: int) -> str:
    return _iso(datetime.now(timezone.utc) - timedelta(seconds=seconds))


# ── status gate ──────────────────────────────────────────────────────────────
def test_non_running_is_never_stale():
    for status in ("success", "failed", "none"):
        assert _is_stale_running({"status": status, "heartbeat_at": _ago(99999)}) is False
    assert _is_stale_running({}) is False
    assert _is_stale_running(None) is False  # type: ignore[arg-type]


# ── heartbeat path (primary) ─────────────────────────────────────────────────
def test_fresh_heartbeat_is_alive():
    # A just-now heartbeat → alive, regardless of how long ago it started.
    tr = {"status": "running", "started_at": _ago(3600), "heartbeat_at": _ago(1)}
    assert _is_stale_running(tr) is False


def test_heartbeat_within_timeout_is_alive():
    within = max(1, int(settings.recording_test_run_liveness_timeout_s) - 30)
    tr = {"status": "running", "started_at": _ago(600), "heartbeat_at": _ago(within)}
    assert _is_stale_running(tr) is False


def test_stale_heartbeat_is_dead():
    # Heartbeat stopped (pod died) well past the liveness timeout → stranded → stale.
    beyond = int(settings.recording_test_run_liveness_timeout_s) + 60
    tr = {"status": "running", "started_at": _ago(beyond + 10), "heartbeat_at": _ago(beyond)}
    assert _is_stale_running(tr) is True


def test_long_running_but_heartbeating_not_falsely_failed():
    # A legit 60-min download that is STILL alive (recent heartbeat) must not be failed,
    # even though it is far past the old started_at+download deadline behaviour.
    tr = {"status": "running", "started_at": _ago(3600), "heartbeat_at": _ago(5)}
    assert _is_stale_running(tr) is False


def test_unparseable_heartbeat_is_safe():
    tr = {"status": "running", "started_at": _ago(10), "heartbeat_at": "not-a-date"}
    # Unparseable heartbeat → treat as no liveness signal → do NOT fail (safe default).
    assert _is_stale_running(tr) is False


# ── legacy fallback (rows written before heartbeats existed) ──────────────────
def test_legacy_no_heartbeat_recent_start_is_alive():
    # No heartbeat key (pre-upgrade in-flight row) + recent start → use the old long
    # download-floor deadline → still considered running.
    tr = {"status": "running", "started_at": _ago(60)}
    assert _is_stale_running(tr) is False


def test_legacy_no_heartbeat_old_start_is_stale():
    beyond = int(settings.replay_download_timeout_s) + 300 + 60
    tr = {"status": "running", "started_at": _ago(beyond)}
    assert _is_stale_running(tr) is True


def test_legacy_no_heartbeat_no_start_is_safe():
    assert _is_stale_running({"status": "running"}) is False
