"""Portal v2 §(f) — recording BFF reshape helpers keep the v2 UI on /v2 paths.

Locks the R-4 invariant "the v2 UI must never see /v1" against regression for every
self-referential engine URL the recording facade forwards: start ``ws_url``, test-run
``poll_url``, test-run/status ``downloads[].download_url``, and the SAME download_url
embedded in a saved recording's last ``test_result`` (the [P0] leak the senior review
caught — v2_get_recording detail carries the last test-run result).

Pure-function tests over ``services.api._v2_shapes`` (no DB / network).
"""
from __future__ import annotations

from services.api import _v2_shapes as shapes

_ENGINE_DL = "/skills/a1/recordings/r1/test-run/file?key=abc%2Fd"
_V2_DL = "/v2/setup/skills/a1/recordings/r1/test-run/file?key=abc%2Fd"
_ENGINE_POLL = "/skills/a1/recordings/r1/test-run/status?invocation_id=inv_x"
_V2_POLL = "/v2/setup/skills/a1/recordings/r1/test-run/status?invocation_id=inv_x"
_ENGINE_WS = "/skills/a1/recordings/r1/stream"
_V2_WS = "/v2/setup/skills/a1/recordings/r1/stream"


def test_stream_ticket_adds_v2_ws_url_and_keeps_ticket():
    out = shapes.recording_stream_ticket({"ticket": "T", "expires_in": 60}, "a1", "r1")
    assert out["ticket"] == "T" and out["expires_in"] == 60
    assert out["ws_url"] == _V2_WS


def test_recording_start_rewrites_ws_url_to_v2():
    out = shapes.recording_start({"recording_id": "r1", "ws_url": _ENGINE_WS})
    assert out["ws_url"] == _V2_WS
    assert out["recording_id"] == "r1"


def test_test_run_start_rewrites_poll_url_to_v2():
    out = shapes.recording_test_run_start(
        {"status": "running", "invocation_id": "inv_x", "poll_url": _ENGINE_POLL})
    assert out["poll_url"] == _V2_POLL


def test_test_run_status_rewrites_each_download_url_preserving_key():
    out = shapes.recording_test_run_status({
        "status": "success",
        "downloads": [{"minio_key": "k", "download_url": _ENGINE_DL}, {"minio_key": "k2"}],
    })
    assert out["downloads"][0]["download_url"] == _V2_DL  # ?key=abc%2Fd preserved
    assert out["downloads"][1] == {"minio_key": "k2"}  # no download_url → untouched


def test_recording_detail_rewrites_embedded_test_result_download_url():
    # [P0] regression guard: a saved recording's last test_result embeds the /v1 URL.
    out = shapes.recording_detail({
        "recorded_steps": [{"seq": 1}],
        "status": "saved",
        "test_result": {"status": "success",
                        "downloads": [{"minio_key": "k", "download_url": _ENGINE_DL}]},
    })
    assert out["test_result"]["downloads"][0]["download_url"] == _V2_DL
    assert out["recorded_steps"] == [{"seq": 1}]  # non-url fields pass through
    assert out["status"] == "saved"


def test_reshapers_no_engine_path_leak_and_null_safe():
    # No emitted field retains the ENGINE path prefix; None/empty inputs don't crash.
    # (v2 asserted no "/v1" leaked; ADR-0069 §3 stripped that prefix, so the thing that
    # must not leak is now the engine's own "/skills/..." path — the v2 UI contract R-4
    # is unchanged: the portal only ever sees "/v2/...".)
    import json
    for emitted in (
        json.dumps(shapes.recording_start({"ws_url": _ENGINE_WS})),
        json.dumps(shapes.recording_test_run_start({"poll_url": _ENGINE_POLL})),
        json.dumps(shapes.recording_detail(
            {"test_result": {"downloads": [{"download_url": _ENGINE_DL}]}})),
    ):
        assert '"/skills/' not in emitted, emitted
        assert "/v2/setup/skills/" in emitted, emitted
    assert shapes.recording_detail({"test_result": None}) == {"test_result": None}
    assert shapes.recording_test_run_status({}) == {}
    assert shapes.recording_start({}) == {}


def test_session_start_returns_relative_v2_ws_url_without_localhost():
    out = shapes.session_start({
        "session_id": "s1",
        "browser_ws_url": "ws://localhost:8000/api/sessions/s1/browser?token=abc",
    })
    assert out["browser_ws_url"] == "/v2/sessions/s1/browser?token=abc"
    assert "localhost" not in out["browser_ws_url"]
