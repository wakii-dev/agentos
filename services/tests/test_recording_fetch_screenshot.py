"""``fetch`` browser_recording with a screenshot-only recording (spec
recording-screenshot-evidence R-3, R-4) + the library skill ``web_capture_by_recording``.

The chain under test (same value traced across every hop, no real browser / DB / portal):

    replay() result.screenshots  →  BrowserWorker._fetch_via_recording EvidenceBundle
    →  _handle ``evidence.screenshots``  →  resolve_browser_recording_fetch_data
    →  fetch_data[op_id] = the ``screenshots`` table (one row per stored PNG)

Red when reverted: without the resolver change a screenshot-only replay raises
"downloaded no file"; without the EvidenceBundle field the refs never leave the worker.
A dead / foreign session still parks the shift at ``awaiting_login`` before any replay.
"""
from __future__ import annotations

import asyncio
import contextlib
import json

import pandas as pd
import pytest

from services.runtime.activities import recording_fetch as rf
from services.runtime.replay.screenshot import TABLE_COLUMNS

TENANT, RUN, REC, WORKER, SESSION = "fptshop", "run_shot_1", "rec_shot_1", "an_chup", "sess_1"
_REF = f"minio://agentos/tenants/{TENANT}/runs/{RUN}/browser/abc123abc123-"
SHOTS = [
    {"name": "promotion-voucher", "filename": "promotion-voucher.png",
     "ref": _REF + "promotion-voucher.png", "size_bytes": 1200, "sha256": "a" * 64},
    {"name": "points-history", "filename": "points-history.png",
     "ref": _REF + "points-history.png", "size_bytes": 900, "sha256": "b" * 64},
]


def _spec():
    return {"skill_id": WORKER, "operations": [
        {"id": "capture", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": REC}}]}


def _inputs():
    return {"_session_worker_map": {SESSION: WORKER}, "_run_chain": TENANT,
            "initiator": "nv.mau"}


def _resolve():
    return asyncio.run(rf.resolve_browser_recording_fetch_data(
        _spec(), {}, run_id=RUN, task_id="capture", inputs=_inputs(), store=object()))


def _replay_returns(monkeypatch, evidence: dict):
    async def fake(ctx, *, session_key, recording_id, **kw):
        assert (session_key, recording_id) == (SESSION, REC)
        return {"ok": True, "mode": "recording", "evidence": evidence}

    monkeypatch.setattr(rf, "fetch_via_recording", fake)


# ── the resolver: shots ⇒ table; nothing ⇒ fail loud ────────────────────────

def test_a_screenshot_only_replay_yields_the_screenshots_table(monkeypatch):
    _replay_returns(monkeypatch, {"downloads": [], "screenshots": SHOTS})
    frame = _resolve()["fetch_data"]["capture"]
    assert isinstance(frame, pd.DataFrame) and list(frame.columns) == list(TABLE_COLUMNS)
    assert frame.to_dict("records") == [{c: s[c] for c in TABLE_COLUMNS} for s in SHOTS]


@pytest.mark.parametrize("evidence", [
    {"downloads": [], "screenshots": []},
    {"downloads": []},
    # a failure screenshot is evidence of a failure, never a result
    {"downloads": [], "screenshots": [{"step_seq": 3, "minio_key": "k"}]},
])
def test_no_file_and_no_screenshot_still_fails_loud(monkeypatch, evidence):
    _replay_returns(monkeypatch, evidence)
    with pytest.raises(RuntimeError, match="downloaded no file and took no screenshot"):
        _resolve()


def test_a_downloaded_file_stays_the_result_when_there_is_one(monkeypatch):
    import services.runtime.specs.artifact_data as ad

    df = pd.DataFrame([{"sku": "P001"}])
    monkeypatch.setattr(ad, "load_download_frame", lambda store, **kw: df)
    _replay_returns(monkeypatch, {"downloads": [{"artifact_id": 42, "filename": "a.csv"}],
                                  "screenshots": SHOTS})
    assert _resolve()["fetch_data"]["capture"].equals(df)


def test_the_fetch_op_returns_the_table_to_the_next_step():
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.fetch import execute
    from services.runtime.replay.screenshot import screenshot_table

    table = screenshot_table(SHOTS)
    from services.runtime.specs.expr_engine import ExprEngine

    ctx = OpContext(expr=ExprEngine(),
                    extra={"_current_op_id": "capture", "fetch_data": {"capture": table}})
    out = asyncio.run(execute({"source": "recording"}, None, ctx))
    assert out["ref"].tolist() == [s["ref"] for s in SHOTS]


# ── the worker: replay result → evidence.screenshots (real BrowserWorker code) ─

class _Store:
    """Just enough store for ``_fetch_via_recording`` (the recording row)."""

    def __init__(self, steps):
        self.steps = steps

    @contextlib.contextmanager
    def _conn(self):
        yield None

    def _fetchone(self, conn, sql, params):
        # R-11: the run's tenant + the login identity (= the recording's owner)
        assert params == (REC, TENANT, WORKER)
        return {"recorded_steps": json.dumps(self.steps), "session_phase_end": 0}


class _Page:
    async def screenshot(self, **kw):
        return b"\x89PNG-end"


class _Context:
    async def new_page(self):
        return _Page()


class _Browser:
    async def new_context(self, **kw):
        return _Context()

    async def close(self):
        pass


@contextlib.asynccontextmanager
async def _fake_playwright():
    yield object()


def _wire_worker(monkeypatch, *, replay_result=None, session_error=None, calls=None):
    import playwright.async_api as pw_api

    import services.runtime.browser_pool_client as pool
    import services.runtime.browser_worker as bw
    import services.runtime.replay_engine as engine
    import services.runtime.runtime_session_client as rsc

    def fetch_session(*a, **k):
        if session_error is not None:
            raise session_error
        return {"storage_state": {"cookies": [], "origins": []}}

    async def acquire(p, **kw):
        return _Browser(), False

    async def fake_replay(page, steps, **kw):
        calls.append(steps)
        return replay_result

    monkeypatch.setattr(rsc, "fetch_session", fetch_session)
    monkeypatch.setattr(pw_api, "async_playwright", _fake_playwright)
    monkeypatch.setattr(pool, "acquire_browser", acquire)
    monkeypatch.setattr(engine, "replay", fake_replay)
    monkeypatch.setattr(bw._MinIOArtifactWriter, "_client", lambda self: None)
    # the real activity + the real BrowserWorker, on the recording row of ``_Store``
    real_activity = rf.fetch_via_recording

    async def activity(ctx, **kw):
        return await real_activity(ctx, **kw, _worker=bw.BrowserWorker(
            vault=None, store=_Store(_STEPS)))

    monkeypatch.setattr(rf, "fetch_via_recording", activity)


_STEPS = [{"seq": 0, "action": "navigate", "url": "https://portal.example/x"},
          {"seq": 1, "action": "screenshot", "name": "promotion-voucher"},
          {"seq": 2, "action": "screenshot", "name": "points-history", "scope": "viewport"}]


def test_worker_evidence_carries_the_refs_through_to_the_table(monkeypatch):
    from services.runtime.replay_engine import ReplayResult

    calls: list = []
    result = ReplayResult(status="success", steps_completed=3, total_steps=3,
                          screenshots=[*SHOTS, {"step_seq": 9, "minio_key": "k"}])
    _wire_worker(monkeypatch, replay_result=result, calls=calls)
    out = _resolve()
    assert calls == [_STEPS]
    assert out["fetch_data"]["capture"].to_dict("records") == [
        {c: s[c] for c in TABLE_COLUMNS} for s in SHOTS]


def test_worker_handle_exposes_only_ref_entries_as_evidence_screenshots(monkeypatch):
    from services.runtime.browser_worker import BrowserWorker
    from services.runtime.replay_engine import ReplayResult

    calls: list = []
    result = ReplayResult(status="success", screenshots=[SHOTS[0], {"step_seq": 2,
                                                                     "minio_key": "k"}])
    _wire_worker(monkeypatch, replay_result=result, calls=calls)
    job = rf._build_recording_job({"inputs": _inputs(), "run_id": RUN, "task_id": "t"},
                                  SESSION, REC, None)
    out = asyncio.run(BrowserWorker(vault=None, store=_Store(_STEPS))._handle(job))
    assert out["ok"] is True and out["evidence"]["screenshots"] == [SHOTS[0]]


def test_a_dead_session_parks_at_awaiting_login_and_captures_nothing(monkeypatch):
    """R-4: the existing gate — a session the run may not use stops the step with
    ``awaiting_login`` BEFORE any browser opens; no screenshot is taken."""
    import services.runtime.session_resume as resume
    from services.runtime.operations.base import SessionNotBoundError
    from services.runtime.runtime_session_client import RuntimeSessionError
    from services.runtime.session_runner_gate import (
        AWAITING_LOGIN_CODE, NOT_OWNED_ERROR, is_awaiting_login,
    )

    async def no_inbox(*a, **k):
        return None

    calls: list = []
    monkeypatch.setattr(resume, "park_login_wait", no_inbox)
    _wire_worker(monkeypatch, calls=calls, session_error=RuntimeSessionError(
        403, NOT_OWNED_ERROR, resolution_code=AWAITING_LOGIN_CODE,
        source_system="web_promotion", target_url="https://promotion.example/login"))
    with pytest.raises(SessionNotBoundError) as caught:
        _resolve()
    assert is_awaiting_login(caught.value)
    assert calls == []  # the replay never ran: nothing captured


# ── the library skill ───────────────────────────────────────────────────────

def _entry():
    from services.runtime.workforce_seed import load_pack

    return next(e for e in load_pack("library-report")["skills"]
                if e["skill_id"] == "web_capture_by_recording" and e["version"] == "1.0.0")


def test_web_capture_by_recording_is_a_read_only_recording_fetch():
    e = _entry()
    spec = e["spec"]
    assert (e["credential"], e["delegation_level"], e["status"]) == ("none", "L0", "published")
    assert spec["skill_type"] == "fetch" and not e.get("mcp_server")
    assert spec["outputs"] == [{"name": "screenshots", "type": "table"}]
    [op] = spec["operations"]
    assert op["kind"] == "fetch" and op["params"]["source"] == "recording"
    assert op["params"]["access_method"] == "browser_recording"
    assert {p["name"] for p in e["parameters"]} == {"recording_id", "dynamic_params"}


def test_web_capture_by_recording_passes_its_contract_case():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    e = _entry()
    assert trial(mock, e) == gate_signature(e["spec"])


def test_a_usage_binds_the_recording_and_leaves_absent_defaults_out():
    from services.runtime.skills.contract_trial import bind_usage

    params = bind_usage(_entry(), {"recording_id": "rec_x"})["operations"][0]["params"]
    assert params == {"source": "recording", "access_method": "browser_recording",
                      "recording_id": "rec_x"}
