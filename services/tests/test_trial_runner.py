"""Tests for G7 — Trial Runner."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _mock_env(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")


def _linear_graph():
    """A → B → C linear graph."""
    return {
        "nodes": [
            {"id": "a", "type": "fetch", "data": {"label": "A"}},
            {"id": "b", "type": "transform", "data": {"label": "B"}},
            {"id": "c", "type": "report", "data": {"label": "C"}},
        ],
        "edges": [
            {"source": "a", "target": "b"},
            {"source": "b", "target": "c"},
        ],
    }


def _branching_graph():
    """A → B, A → C (branch)."""
    return {
        "nodes": [
            {"id": "a", "type": "fetch", "data": {"label": "A"}},
            {"id": "b", "type": "transform", "data": {"label": "B"}},
            {"id": "c", "type": "validate", "data": {"label": "C"}},
        ],
        "edges": [
            {"source": "a", "target": "b"},
            {"source": "a", "target": "c"},
        ],
    }


def _team_all_pass():
    return {
        "skills": [
            {"id": "a", "name": "An Fetch", "skill_type": "fetch", "config_draft": {"url": "https://api.example.com"}},
            {"id": "b", "name": "An Transform", "skill_type": "transform", "config_draft": {}},
            {"id": "c", "name": "An Report", "skill_type": "report", "config_draft": {}},
        ]
    }


def _team_missing_config():
    return {
        "skills": [
            {"id": "a", "name": "An Fetch", "skill_type": "fetch", "config_draft": {}},  # missing url
            {"id": "b", "name": "An Transform", "skill_type": "transform", "config_draft": {}},
        ]
    }


def _fixtures_all():
    return {
        "a": {"input": {"url": "https://api.example.com"}, "expected_output": {"rows": 100}},
        "b": {"input": {"records": []}, "expected_output": {"transformed": []}},
        "c": {"input": {"data": []}, "expected_output": {"file_path": "/tmp/r.xlsx"}},
    }


class TestTrialRunner:
    def test_all_pass(self):
        from services.runtime.ai.trial_runner import run_trial
        result = run_trial(_team_all_pass(), _linear_graph(), _fixtures_all())
        assert result["ok"] is True
        data = result["data"]
        assert data["overall_status"] == "pass"
        assert len(data["results"]) == 3
        for r in data["results"]:
            assert r["status"] == "pass"
            assert r["duration_ms"] > 0

    def test_missing_config_partial(self):
        from services.runtime.ai.trial_runner import run_trial
        team = _team_missing_config()
        graph = {"nodes": [{"id": "a", "type": "fetch", "data": {}}, {"id": "b", "type": "transform", "data": {}}], "edges": [{"source": "a", "target": "b"}]}
        fixtures = {"a": {"input": {}, "expected_output": {}}, "b": {"input": {}, "expected_output": {}}}
        result = run_trial(team, graph, fixtures)
        assert result["ok"] is True
        data = result["data"]
        assert data["overall_status"] == "partial"
        # Worker 'a' (fetch without url) should be warning
        a_result = next(r for r in data["results"] if r["skill_id"] == "a")
        assert a_result["status"] == "warning"

    def test_topological_order_linear(self):
        from services.runtime.ai.trial_runner import run_trial
        result = run_trial(_team_all_pass(), _linear_graph(), _fixtures_all())
        ids = [r["skill_id"] for r in result["data"]["results"]]
        assert ids == ["a", "b", "c"]

    def test_branching_executes_both(self):
        from services.runtime.ai.trial_runner import run_trial
        team = {
            "skills": [
                {"id": "a", "name": "An Fetch", "skill_type": "fetch", "config_draft": {"url": "x"}},
                {"id": "b", "name": "An Transform", "skill_type": "transform", "config_draft": {}},
                {"id": "c", "name": "An Validate", "skill_type": "validate", "config_draft": {}},
            ]
        }
        fixtures = {"a": {"input": {}, "expected_output": {"rows": 10}}, "b": {"input": {}, "expected_output": {}}, "c": {"input": {}, "expected_output": {}}}
        result = run_trial(team, _branching_graph(), fixtures)
        assert result["ok"] is True
        ids = [r["skill_id"] for r in result["data"]["results"]]
        assert "a" in ids and "b" in ids and "c" in ids
        assert len(ids) == 3

    def test_duration_ms_positive(self):
        from services.runtime.ai.trial_runner import run_trial
        result = run_trial(_team_all_pass(), _linear_graph(), _fixtures_all())
        assert result["data"]["duration_ms"] > 0
        for r in result["data"]["results"]:
            assert r["duration_ms"] > 0

    def test_empty_team_error(self):
        from services.runtime.ai.trial_runner import run_trial
        result = run_trial({"skills": []}, {}, {})
        assert result["ok"] is False

    def test_progress_callback_called(self):
        from services.runtime.ai.trial_runner import run_trial
        calls = []
        result = run_trial(_team_all_pass(), _linear_graph(), _fixtures_all(), progress_callback=lambda aid, r: calls.append(aid))
        assert len(calls) == 3


def test_execute_skill_propagates_error_meta(monkeypatch):
    """A failed op's structured ``error_meta`` envelope (from contract_trial_runner) must
    reach the per-worker trial result, so the wizard "Thử nghiệm" result column can render a
    friendly Vietnamese message + a CTA (presentTrialError) instead of the raw English
    OperationError line. Regression for the dropped-envelope bug."""
    from services.runtime.ai import trial_runner

    meta = {
        "error_code": "transform",
        "op_id": "op_filter_0",
        "available_columns": ["Mã shop", "Giá bán trước VAT"],
        "did_you_mean": None,
        "detail": "[?:transform] conditions failed: column 'Giá bán trước VAT' not found",
    }
    # Force the contract-trial path and have it return a failed op WITH error_meta.
    monkeypatch.setattr(trial_runner, "_fixture_inputs_for", lambda a, f: {})
    monkeypatch.setattr(
        trial_runner, "_run_contract_trial",
        lambda spec, fx, fetch_data=None, template_files=None: {
            "status": "error", "mode": "executed",
            "output_summary": meta["detail"], "error": "EXEC_ERROR", "error_meta": meta,
        },
    )
    worker = {"id": "transform_0_filter", "name": "An Hải",
             "skill_spec": {"skill_id": "transform_0_filter"}}
    result, _mode, _outputs = trial_runner._execute_skill(worker, "transform_0_filter", None)

    assert result["status"] == "error"
    assert result["error"] == "EXEC_ERROR"
    assert result["error_meta"] == meta  # ← the envelope must survive the wrapper


# ── Item #1 (Trial UX): a Mode-B recording-replay failure must be CLASSIFIED into an
# actionable reason (session → bind a login session; recording_replay → re-teach) so the
# wizard shows the right CTA instead of swallowing every fetch failure into the generic
# "fetch not ready". Root fix: trial_recording._replay_recording_fetch returns the reason;
# trial_runner._apply_replay_failure overlays it on the simulated result's error_meta. ──

def _recording_fetch_worker(recording_id: str = "rec_real_abc123") -> dict:
    """A fetch worker whose spec carries a REAL (taught) browser-recording op — the shape
    ``_replay_recording_fetch`` treats as replayable (rec_ops non-empty)."""
    return {
        "id": "worker_fetch", "name": "An Tải",
        "skill_spec": {
            "skill_id": "worker_fetch",
            "operations": [{
                "id": "op_fetch_0", "kind": "fetch",
                "params": {"source": "recording", "access_method": "browser_recording",
                           "recording_id": recording_id},
            }],
        },
    }


def test_replay_failure_classifies_session(monkeypatch):
    """A replay that raises SessionNotBoundError (deterministic, no bound session) is
    classified ``session`` — carrying the worker/recording so the bind CTA targets the
    right step — NOT the generic ``fetch`` not-ready."""
    from services.runtime.ai import trial_recording
    from services.runtime.operations.base import SessionNotBoundError

    async def _raise_session(skill_spec, fetch, *, run_id, task_id, inputs, store):
        raise SessionNotBoundError(
            "browser-recording fetch 'op_fetch_0' has no bound login session for worker "
            "'worker_fetch'", op_id="op_fetch_0", worker_id="worker_fetch",
            recording_id="rec_real_abc123")

    monkeypatch.setattr(
        "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
        _raise_session)
    # No green test-run to fall back to → the session failure surfaces (not cleared).
    monkeypatch.setattr(trial_recording, "_test_run_fetch_data", lambda *a, **k: None)

    fetch_data, failure = trial_recording._replay_recording_fetch(
        _recording_fetch_worker(), run_id="r1", tenant_id="fptshop",
        session_worker_map={"k1": "worker_fetch"}, store=object())

    assert fetch_data is None
    assert failure is not None
    assert failure["error_code"] == "session"
    assert failure["skill_id"] == "worker_fetch"
    assert failure["recording_id"] == "rec_real_abc123"
    assert failure["op_id"] == "op_fetch_0"


def test_replay_failure_classifies_recording_replay(monkeypatch):
    """A replay that RAN but downloaded nothing / a selector failed (generic RuntimeError)
    is classified ``recording_replay`` → the FE shows a re-teach CTA, distinct from a
    not-yet-taught recording."""
    from services.runtime.ai import trial_recording

    async def _raise_replay(skill_spec, fetch, *, run_id, task_id, inputs, store):
        raise RuntimeError("browser-recording fetch 'op_fetch_0' replayed recording "
                           "rec_real_abc123 but downloaded no file")

    monkeypatch.setattr(
        "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
        _raise_replay)
    monkeypatch.setattr(trial_recording, "_test_run_fetch_data", lambda *a, **k: None)

    fetch_data, failure = trial_recording._replay_recording_fetch(
        _recording_fetch_worker(), run_id="r1", tenant_id="fptshop",
        session_worker_map={"k1": "worker_fetch"}, store=object())

    assert fetch_data is None
    assert failure is not None
    assert failure["error_code"] == "recording_replay"
    assert failure["skill_id"] == "worker_fetch"
    assert failure["op_id"] == "op_fetch_0"


def test_replay_no_bound_session_is_session_failure(monkeypatch):
    """A TAUGHT recording with NO bound session at all (empty session_worker_map) AND no
    green test-run → classified ``session`` (bind a login session), never a dead-end."""
    from services.runtime.ai import trial_recording
    monkeypatch.setattr(trial_recording, "_test_run_fetch_data", lambda *a, **k: None)

    fetch_data, failure = trial_recording._replay_recording_fetch(
        _recording_fetch_worker(), run_id="r1", tenant_id="fptshop",
        session_worker_map={}, store=object())

    assert fetch_data is None
    assert failure is not None
    assert failure["error_code"] == "session"
    assert failure["skill_id"] == "worker_fetch"


def test_replay_testrun_fallback_clears_failure(monkeypatch):
    """When the in-process replay fails BUT a green test-run download exists, the worker
    runs for REAL on that data → ``failure`` is cleared (no false "needs fixing")."""
    import pandas as pd
    from services.runtime.ai import trial_recording

    async def _raise_replay(skill_spec, fetch, *, run_id, task_id, inputs, store):
        raise RuntimeError("downloaded no file")

    monkeypatch.setattr(
        "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
        _raise_replay)
    monkeypatch.setattr(
        trial_recording, "_test_run_fetch_data",
        lambda *a, **k: {"op_fetch_0": pd.DataFrame({"x": [1, 2, 3]})})

    fetch_data, failure = trial_recording._replay_recording_fetch(
        _recording_fetch_worker(), run_id="r1", tenant_id="fptshop",
        session_worker_map={"k1": "worker_fetch"}, store=object())

    assert fetch_data is not None and "op_fetch_0" in fetch_data
    assert failure is None  # real data obtained → not a fixable failure


def test_replay_no_recording_op_returns_no_failure():
    """A non-recording worker (no taught recording op) is Mode-B sample-only → (None, None),
    never a spurious failure."""
    from services.runtime.ai import trial_recording
    worker = {"id": "t", "skill_spec": {"skill_id": "t",
             "operations": [{"id": "op", "kind": "transform", "params": {}}]}}
    fetch_data, failure = trial_recording._replay_recording_fetch(
        worker, run_id="r1", tenant_id="fptshop", session_worker_map={"k": "t"}, store=object())
    assert fetch_data is None
    assert failure is None


def test_apply_replay_failure_enriches_error_meta():
    """``_apply_replay_failure`` overlays the specific reason on a simulated result's
    display-only error_meta (error_code/detail/skill_id/recording_id), leaving status
    untouched."""
    from services.runtime.ai.trial_runner import _apply_replay_failure
    result = {
        "status": "simulated", "mode": "simulated",
        "output_summary": "Mô phỏng (dữ liệu mẫu) — fetch chưa chạy được",
        "error_meta": {"error_code": "fetch", "op_id": "op_fetch_0", "detail": "none supplied"},
    }
    _apply_replay_failure(result, {
        "error_code": "session", "detail": "bind a login session for this step",
        "skill_id": "worker_fetch", "recording_id": "rec_real_abc123", "op_id": "op_fetch_0"})

    assert result["status"] == "simulated"  # honest status preserved
    meta = result["error_meta"]
    assert meta["error_code"] == "session"
    assert meta["skill_id"] == "worker_fetch"
    assert meta["recording_id"] == "rec_real_abc123"
    assert "bind a login session" in meta["detail"]
    assert "bind a login session" in result["output_summary"]


def test_apply_replay_failure_none_safe():
    """Enrichment is safe when the simulated result carries no prior error_meta."""
    from services.runtime.ai.trial_runner import _apply_replay_failure
    result = {"status": "simulated"}
    _apply_replay_failure(result, {"error_code": "recording_replay", "detail": "no file",
                                   "skill_id": "a", "op_id": "op"})
    assert result["error_meta"]["error_code"] == "recording_replay"
    assert result["error_meta"]["skill_id"] == "a"
