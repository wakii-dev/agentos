"""The persisted dry-run never promotes a completion from a stale sample revision."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager

from services.api import _intake_routes_dry_run as route


class _Locked:
    def __init__(self, data: dict):
        self.data = data

    def merge(self, patch: dict) -> None:
        self.data.update(patch)


class _Store:
    def __init__(self, data: dict):
        self.data = data

    @contextmanager
    def locked_session(self, session_id: str, tenant_id: str):
        yield _Locked(self.data)


def _run(monkeypatch, *, mutate_during_run: bool,
         gate_ok: bool = True, prior_gate: bool = False) -> tuple[dict, dict]:
    definition = {"steps": [{"id": "a", "config": {"agent_spec": {
        "operations": [{"kind": "derive", "params": {"column": "x"}}],
    }}}]}
    data = {"name": "Team", "intake_spec": {
        "intake": {"sources": []}, "source_sample_revision": 1,
    }}
    if prior_gate:
        data["intake_dry_run_gate"] = {"signature": "old"}
        data["trial_status"] = {"mode_b": {"real_pass": True}}
    store = _Store(data)
    monkeypatch.setattr(route, "_require_intake_session", lambda *_: ("tenant", store, data))
    monkeypatch.setattr(route, "resolve_definition", lambda *_args, **_kwargs: {
        "ok": True, "definition": definition,
    })

    async def no_expected(_expected):
        return None

    monkeypatch.setattr(route, "_read_expected_upload", no_expected)
    monkeypatch.setattr(route, "_record_audit", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(route, "_emit_sse", lambda *_args, **_kwargs: None)

    def run_samples(*_args):
        if mutate_during_run:
            store.data["intake_spec"] = {
                **store.data["intake_spec"], "source_sample_revision": 2,
            }
        return {"ok": True, "overall_status": "pass", "per_agent": []}

    monkeypatch.setattr(route, "dry_run_persisted_samples", run_samples)
    monkeypatch.setattr(route, "_dry_run_persist_updates", lambda *_args: (
        {"trial_status": {"mode_b": {"real_pass": True}}} if gate_ok else {}, gate_ok,
    ))
    response = asyncio.run(route.intake_dry_run(
        "session", files=None, expected=None, golden_keys="", golden_tolerance="",
        p=object(),
    ))
    return response["data"], store.data


def test_persisted_dry_run_rejects_stale_completion(monkeypatch):
    result, session = _run(monkeypatch, mutate_during_run=True)
    assert result["trial_stale"] is True
    assert "publish_gate_satisfied_via" not in result
    assert "trial_status" not in session


def test_persisted_dry_run_persists_green_when_revision_unchanged(monkeypatch):
    result, session = _run(monkeypatch, mutate_during_run=False)
    assert result["publish_gate_satisfied_via"] == "intake_dry_run"
    assert session["trial_status"]["mode_b"]["real_pass"] is True


def test_failed_new_dry_run_invalidates_prior_dry_run_verdict(monkeypatch):
    result, session = _run(
        monkeypatch, mutate_during_run=False, gate_ok=False, prior_gate=True,
    )
    assert "publish_gate_satisfied_via" not in result
    assert session["intake_dry_run_gate"] is None
    assert session["trial_status"] == {}
    assert session["trial_generation"] == 1
