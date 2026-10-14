"""Focused tests for the portal-v2 Full Validation BFF (spec §(k) / T-B10).

Covers the async start+poll HTTP surface + the job shaping/persist glue in
``services.api._v2_full_validate`` WITHOUT the engine (Agent-E owns
``full_validate``; it is stubbed/absent here so the route is testable independently).
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from types import SimpleNamespace

from services.api import routes_v2_setup_validation as build
from services.api import _v2_full_validate as fv
from services.api._v2_full_validate_state import begin_validation, complete_validation, invalidate_for_upload


class _FakeStore:
    def __init__(self, sessions: dict) -> None:
        self.sessions = sessions

    def get(self, session_id: str):
        return self.sessions.get(session_id)

    def update(self, session_id: str, /, **kwargs) -> None:
        self.sessions[session_id].update(kwargs)

    @contextmanager
    def locked_session(self, session_id: str, tenant_id: str):
        assert self.sessions[session_id]["tenant_id"] == tenant_id
        store = self

        class _Locked:
            data = store.sessions[session_id]

            def merge(self, patch):
                store.update(session_id, **patch)
                return 1

        yield _Locked()


def _run_job(store: _FakeStore) -> None:
    running, _ = begin_validation(store, "s1", "t1")
    asyncio.run(fv.run_full_validate_and_persist(
        store=store, session_id="s1", tenant_id="t1", actor="u",
        job_id=running["job_id"], signature=running["input_signature"],
    ))


def _principal():
    return SimpleNamespace(username="u")


def _session(*, with_definition: bool = True) -> dict:
    return {
        "tenant_id": "t1",
        "owner": "u",
        "intake_spec": {"definition": {"steps": [{"id": "s1"}]} if with_definition else None},
        "v2_setup": {
            "output_config": {"filename": "ket-qua.xlsx", "format": "xlsx"},
            "input_slots": ["upload_1"],
            "expected_slot": "expected",
        },
        "upload_bindings": {},
    }


def _patch_session(monkeypatch, store: _FakeStore) -> None:
    """Auth mirror: resolve (tenant, store, live-session) freshly each call."""
    monkeypatch.setattr(
        build, "_require_intake_session",
        lambda session_id, p: ("t1", store, store.get(session_id)),
    )


def _passing_engine(definition, input_frames, expected_frame, *, output_config, key_columns):
    # Engine returns MORE previews than the caps to prove the BFF bounds them.
    return {
        "summary": {
            "input_rows": 100, "expected_rows": 100, "output_rows": 100,
            "matched_rows": 100, "mismatched_rows": 0, "missing_rows": 0,
            "extra_rows": 0, "match_pct": 1.0,
        },
        "key_columns": ["id"],
        "output_preview": [{"id": i, "amount": i * 10} for i in range(20)],
        "mismatch_preview": [],
        "issues": [],
    }


# ── POST guard: no persisted team ─────────────────────────────────────────────

def test_post_without_persisted_team_returns_no_persisted_team(monkeypatch):
    store = _FakeStore({"s1": _session(with_definition=False)})
    _patch_session(monkeypatch, store)

    result = asyncio.run(build.v2_full_validate_start("s1", _principal()))

    assert result["ok"] is False
    assert result["error"] == "NO_PERSISTED_TEAM"


# ── GET idle before any run ───────────────────────────────────────────────────

def test_get_returns_idle_when_never_run(monkeypatch):
    store = _FakeStore({"s1": _session()})
    _patch_session(monkeypatch, store)

    result = asyncio.run(build.v2_full_validate_status("s1", _principal()))

    assert result == {"ok": True, "data": {"status": "idle"}}


# ── POST → running (idempotent), then job → terminal, GET shape matches §k.1 ──

def test_post_then_get_running_to_terminal_shape(monkeypatch):
    store = _FakeStore({"s1": _session()})
    _patch_session(monkeypatch, store)
    # Do not spawn a real background task from POST; drive the job explicitly below.
    monkeypatch.setattr(fv, "_launch_job", lambda *a, **k: None)

    start = asyncio.run(build.v2_full_validate_start("s1", _principal()))
    assert start == {"ok": True, "data": {"status": "running"}}

    running = asyncio.run(build.v2_full_validate_status("s1", _principal()))
    assert running["data"]["status"] == "running"
    assert running["data"]["progress"]["phase"] == "starting"

    # Idempotent: a second POST while running does not error and stays running.
    again = asyncio.run(build.v2_full_validate_start("s1", _principal()))
    assert again == {"ok": True, "data": {"status": "running"}}

    # Drive the off-thread job with the engine + full-frame reader stubbed.
    monkeypatch.setattr(fv, "_load_engine", lambda: _passing_engine)
    monkeypatch.setattr(
        fv, "read_full_frames_from_slots",
        lambda sess, store, inp, exp: ({"input": object()}, object(), []),
    )
    _run_job(store)

    result = asyncio.run(build.v2_full_validate_status("s1", _principal()))
    data = result["data"]

    assert data["status"] == "passed"
    # summary — exact §k.1 field set
    assert set(data["summary"]) == {
        "input_rows", "expected_rows", "output_rows", "matched_rows",
        "mismatched_rows", "missing_rows", "extra_rows", "match_pct",
    }
    assert data["summary"]["match_pct"] == 1.0
    assert data["key_columns"] == ["id"]
    # previews bounded (engine returned 20; cap is 10)
    assert len(data["output_preview"]) == 10
    assert data["mismatch_preview"] == []
    # output_artifact from output_config §j; no download_url yet → TODO issue
    assert data["output_artifact"]["filename"] == "ket-qua.xlsx"
    assert data["output_artifact"]["format"] == "xlsx"
    assert data["output_artifact"]["download_url"] is None
    assert any("TODO" in i for i in data["issues"])
    # GET data carries exactly the §k.1 FullValidateResult keys (terminal shape)
    assert set(data) == {
        "status", "summary", "key_columns",
        "output_preview", "mismatch_preview", "issues", "output_artifact", "input_signature",
    }


# ── failed status + mismatch_preview cap ──────────────────────────────────────

def test_failed_status_and_mismatch_preview_capped(monkeypatch):
    store = _FakeStore({"s1": _session()})

    def _failing_engine(definition, input_frames, expected_frame, *, output_config, key_columns):
        return {
            "summary": {
                "input_rows": 100, "expected_rows": 100, "output_rows": 98,
                "matched_rows": 90, "mismatched_rows": 5, "missing_rows": 2,
                "extra_rows": 3, "match_pct": 0.9,
            },
            "key_columns": ["id"],
            "output_preview": [],
            "mismatch_preview": [
                {"bucket": "value_differs", "key": str(i), "col": "amount",
                 "expected": i, "actual": i + 1}
                for i in range(80)
            ],
            "issues": [],
        }

    monkeypatch.setattr(fv, "_load_engine", lambda: _failing_engine)
    monkeypatch.setattr(
        fv, "read_full_frames_from_slots",
        lambda sess, store, inp, exp: ({"input": object()}, object(), []),
    )
    _run_job(store)

    data = store.get("s1")["v2_setup"]["full_validation"]
    assert data["status"] == "failed"
    assert len(data["mismatch_preview"]) == 50  # capped from 80


# ── FULL rows never persisted whole ───────────────────────────────────────────

def test_full_rows_not_persisted_whole(monkeypatch):
    store = _FakeStore({"s1": _session()})
    sentinel = "SENTINEL_FULL_ROW_VALUE"

    # A "full" frame carrying a sentinel — it must reach the engine but NEVER the session.
    class _BigFrame:
        def __repr__(self) -> str:
            return sentinel

    def _engine(definition, input_frames, expected_frame, *, output_config, key_columns):
        return {
            "summary": {
                "input_rows": 5000, "expected_rows": 5000, "output_rows": 5000,
                "matched_rows": 5000, "mismatched_rows": 0, "missing_rows": 0,
                "extra_rows": 0, "match_pct": 1.0,
            },
            "key_columns": ["id"],
            "output_preview": [{"id": 1}],
            "mismatch_preview": [],
            "issues": [],
        }

    monkeypatch.setattr(fv, "_load_engine", lambda: _engine)
    monkeypatch.setattr(
        fv, "read_full_frames_from_slots",
        lambda sess, store, inp, exp: ({"input": _BigFrame()}, _BigFrame(), []),
    )
    _run_job(store)

    persisted = store.get("s1")["v2_setup"]["full_validation"]
    assert sentinel not in json.dumps(persisted, default=str)
    assert len(persisted["output_preview"]) <= 10


# ── engine absent → fail-loud error (route testable without Agent-E) ──────────

def test_engine_absent_returns_error(monkeypatch):
    store = _FakeStore({"s1": _session()})
    monkeypatch.setattr(fv, "_load_engine", lambda: None)
    monkeypatch.setattr(
        fv, "read_full_frames_from_slots",
        lambda sess, store, inp, exp: ({"input": object()}, object(), []),
    )
    _run_job(store)

    data = store.get("s1")["v2_setup"]["full_validation"]
    assert data["status"] == "error"
    assert any("engine chưa sẵn sàng" in i for i in data["issues"])


def test_load_engine_resolves_shipped_engine():
    # Agent-E's T-E11 engine has shipped: the BFF binds to the real callable.
    engine = fv._load_engine()
    assert callable(engine)


def test_real_engine_integration_smoke(monkeypatch):
    """Boundary smoke against the REAL engine (no engine stub): the BFF feeds it
    ``dict[name -> DataFrame]`` + a single expected DataFrame and shapes its real return
    into a §k.1 FullValidateResult without crashing. A minimal definition cannot run the
    chain, so the honest verdict is a fail-loud terminal — that still proves the wiring."""
    import pandas as pd

    store = _FakeStore({"s1": _session()})
    input_frames = {"input": pd.DataFrame({"id": [1, 2], "amount": [10, 20]})}
    expected = pd.DataFrame({"id": [1, 2], "total": [10, 20]})
    monkeypatch.setattr(
        fv, "read_full_frames_from_slots",
        lambda sess, store, inp, exp: (input_frames, expected, []),
    )
    _run_job(store)

    data = store.get("s1")["v2_setup"]["full_validation"]
    assert data["status"] in {"passed", "failed", "error"}
    assert isinstance(data["issues"], list)
    assert "key_columns" in data
    if "summary" in data:
        assert set(data["summary"]) == {
            "input_rows", "expected_rows", "output_rows", "matched_rows",
            "mismatched_rows", "missing_rows", "extra_rows", "match_pct",
        }


# ── Publish-gate parity: a GREEN full-validate on a FETCH-LESS team persists the durable
#    dry-run gate marker (portal teams excluded — they still need the real Mode-B replay). ──

def _upload_definition() -> dict:
    """Fetch-less build (upload→transform→report): has a runnable op-chain, no fetch."""
    return {"steps": [{"id": "f", "config": {"agent_spec": {
        "agent_id": "f", "operations": [{"id": "op", "kind": "ingest", "params": {}}]}}}]}


def _fetch_definition() -> dict:
    """A build WITH a recording-fetch agent (a portal source)."""
    return {"steps": [{"id": "p", "config": {"agent_spec": {
        "agent_id": "p", "operations": [{"id": "op", "kind": "fetch", "params": {
            "source": "recording", "access_method": "browser_recording",
            "recording_id": "rec_p"}}]}}}]}


def test_gate_updates_marks_green_fetchless():
    from services.api._intake_definition import dry_run_gate_signature

    definition = _upload_definition()
    updates = fv._gate_updates_for_passed(definition, {"status": "passed"})
    assert updates == {"intake_dry_run_gate": {"signature": dry_run_gate_signature(definition)}}


def test_gate_updates_marks_green_portal_team():
    # Portal-as-sample: full-validate runs on the REAL fetched file (materialized from the
    # green test-run), so a green pass proves fetch AND calc → it earns the marker too.
    from services.api._intake_definition import dry_run_gate_signature

    definition = _fetch_definition()
    updates = fv._gate_updates_for_passed(definition, {"status": "passed"})
    assert updates == {"intake_dry_run_gate": {"signature": dry_run_gate_signature(definition)}}


def test_gate_updates_skips_when_not_passed():
    definition = _upload_definition()
    assert fv._gate_updates_for_passed(definition, {"status": "failed"}) == {}
    assert fv._gate_updates_for_passed(definition, {"status": "error"}) == {}
    assert fv._gate_updates_for_passed(None, {"status": "passed"}) == {}


def test_persist_full_validation_sets_gate_marker_for_green_fetchless():
    store = _FakeStore({"s1": {
        "tenant_id": "t1",
        "intake_spec": {"definition": _upload_definition()},
        "v2_setup": {},
    }})
    running, _ = begin_validation(store, "s1", "t1")
    assert complete_validation(store, "s1", "t1", running["job_id"],
                               running["input_signature"], {"status": "passed", "summary": {}})

    sess = store.get("s1")
    assert sess["v2_setup"]["full_validation"]["status"] == "passed"
    assert "signature" in sess["intake_dry_run_gate"]


def test_stale_completion_cannot_restore_passed_after_definition_edit():
    store = _FakeStore({"s1": _session()})
    running, _ = begin_validation(store, "s1", "t1")
    store.get("s1")["intake_spec"]["definition"] = _upload_definition()
    store.get("s1")["v2_setup"].pop("full_validation")

    assert not complete_validation(store, "s1", "t1", running["job_id"],
                                   running["input_signature"], {"status": "passed"})
    assert "full_validation" not in store.get("s1")["v2_setup"]
    assert "intake_dry_run_gate" not in store.get("s1")


def test_old_job_cannot_overwrite_new_validation_job():
    store = _FakeStore({"s1": _session()})
    old, _ = begin_validation(store, "s1", "t1")
    store.get("s1")["v2_setup"]["output_config"]["filename"] = "new.xlsx"
    new, created = begin_validation(store, "s1", "t1")

    assert created and new["job_id"] != old["job_id"]
    assert not complete_validation(store, "s1", "t1", old["job_id"],
                                   old["input_signature"], {"status": "passed"})
    assert store.get("s1")["v2_setup"]["full_validation"]["job_id"] == new["job_id"]


def test_artifact_url_only_exposes_v2_bff_path():
    config = {"filename": "result.csv", "format": "csv"}
    assert fv._output_artifact(config, {"output_artifact": {"download_url": "/v2/file"}})["download_url"] == "/v2/file"
    for unsafe in ("/v1/file", "https://example.com/file", "//example.com/v2/file",
                   "/v2/../v1/file", "/v2/%2e%2e/v1/file"):
        assert fv._output_artifact(config, {"output_artifact": {"download_url": unsafe}})["download_url"] is None


def test_upload_change_clears_validation_and_publish_marker():
    session = _session()
    session["intake_dry_run_gate"] = {"signature": "old"}
    store = _FakeStore({"s1": session})
    begin_validation(store, "s1", "t1")

    invalidate_for_upload(store, "s1", "t1")

    assert "full_validation" not in store.get("s1")["v2_setup"]
    assert store.get("s1")["intake_dry_run_gate"] is None


def test_status_does_not_show_verdict_for_changed_inputs(monkeypatch):
    store = _FakeStore({"s1": _session()})
    _patch_session(monkeypatch, store)
    running, _ = begin_validation(store, "s1", "t1")
    assert complete_validation(store, "s1", "t1", running["job_id"],
                               running["input_signature"], {"status": "passed"})
    store.get("s1")["v2_setup"]["output_config"]["filename"] = "changed.xlsx"

    assert asyncio.run(build.v2_full_validate_status("s1", _principal())) == {
        "ok": True, "data": {"status": "idle"},
    }


def test_real_postgres_stale_completion_cannot_reopen_gate(pg_store):
    from services.api.teams_session_store import TeamsSessionStore

    store = TeamsSessionStore(pg_store.dsn)
    session_id = store.create_session("t1", owner="u")
    store.update(session_id, intake_spec={"definition": _upload_definition()},
                 v2_setup={"output_config": {"filename": "old.xlsx"}})
    running, _ = begin_validation(store, session_id, "t1")
    store.update(session_id, intake_spec={"definition": {"steps": [{"id": "changed"}]}})

    assert not complete_validation(store, session_id, "t1", running["job_id"],
                                   running["input_signature"], {"status": "passed"})
    current = store.get(session_id)
    assert current["v2_setup"]["full_validation"]["status"] == "running"
    assert current.get("intake_dry_run_gate") is None
