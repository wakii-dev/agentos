"""Stage 6: check G-1 of the external security lane reads the stored guard verdict in Guard Plane data enforce."""
from __future__ import annotations

import importlib.util
import sys
import time
import types
from pathlib import Path

import pytest

LANE = Path(__file__).resolve().parents[2] / "scripts" / "e2e" / "external_e2e_security.py"
URL = "http://127.0.0.1:9"
G1 = "G-1"


class FakeReport:
    def __init__(self):
        self.rows = []

    def record(self, name, ok, detail=""):
        self.rows.append((name, ok, detail))
        return ok


class FakeHelpers:
    def start_run(self, ctx, workflow, inputs):
        return "run-1"

    def park(self, ctx, run_id):
        return "approval-1"

    def bindings(self, approval):
        return [{"external_content": True}]

    def decide(self, ctx, approval, decision, run_id):
        return "rejected"


class FakeVendor:
    def vendor_ops(self):
        return {}

    def ops_delta(self, before, after, vendor):
        return {"list_mentions": 1}

    def set_mode(self, *args):
        pass

    def inpod(self, *args, **kwargs):
        return {}


def fake_device_lib(guard_action, queries):
    """Answers the guard-key read with ``guard_action`` (a string, or a function of the query)."""
    lib = types.ModuleType("device_e2e_lib")
    lib.Report = FakeReport
    lib.step = lambda title: None

    def sql(query):
        queries.append(query)
        if "guard" in query.lower():
            return guard_action(query) if callable(guard_action) else guard_action
        if "count(*)" in query:
            return "0"
        return ""

    lib.sql = sql
    return lib


def run_g1(monkeypatch, guard_action=""):
    """Run the lane's guarded-runs scenario against fakes; return G-1's row and every SQL text sent."""
    queries: list[str] = []
    monkeypatch.setitem(sys.modules, "device_e2e_lib", fake_device_lib(guard_action, queries))
    monkeypatch.setitem(sys.modules, "external_e2e_lib", FakeVendor())
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    spec = importlib.util.spec_from_file_location("external_e2e_security_under_test", LANE)
    lane = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lane)
    report = FakeReport()
    ctx = {"tenant": "t", "owner_sub": "o", "worker": "w",
           "wf": {"reply": "wf_reply"}, "helpers": FakeHelpers()}
    lane.scenario_guarded_runs(ctx, report)
    row = next(r for r in report.rows if r[0].startswith(G1))
    return row, queries


@pytest.mark.parametrize("mode", [None, "off", "monitor"])
def test_lane_asks_for_no_verdict_outside_data_enforce(monkeypatch, mode):
    """A URL alone is the shadow phase: the envelope carries no ``guard`` yet."""
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_URL", URL)
    monkeypatch.delenv("AGENTOS_GUARD_PLANE_DATA_MODE", raising=False)
    if mode is not None:
        monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", mode)
    (_, ok, detail), queries = run_g1(monkeypatch)
    assert ok is True, detail
    assert not any("guard" in q.lower() for q in queries)


def test_lane_assertion_reads_stored_guard_key(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", "enforce")
    (_, ok, detail), _ = run_g1(monkeypatch, guard_action="")
    assert ok is False, detail


def test_lane_assertion_passes_on_flagged_envelope(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", "enforce")
    (_, ok, detail), _ = run_g1(monkeypatch, guard_action="flag")
    assert ok is True, detail


def test_lane_assertion_reads_the_read_mentions_step(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", "enforce")
    def answer(query):
        return "flag" if "step_id='read_mentions'" in query else ""

    (_, ok, detail), _ = run_g1(monkeypatch, guard_action=answer)
    assert ok is True, detail


def test_lane_assertion_fails_on_an_unscanned_envelope(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", "enforce")

    def answer(query):
        asks_state, asks_action = "scan_state" in query, "action" in query
        if asks_state and asks_action:
            return "flag/unscanned"
        return "unscanned" if asks_state else "flag"

    (_, ok, detail), _ = run_g1(monkeypatch, guard_action=answer)
    assert ok is False, detail


def test_lane_assertion_fails_when_guardian_allowed_the_injection(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", "enforce")

    (_, ok, detail), _ = run_g1(monkeypatch, guard_action="allow/current")
    assert ok is False, detail


def test_lane_assertion_passes_on_a_blocked_envelope(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_DATA_MODE", "enforce")

    (_, ok, detail), _ = run_g1(monkeypatch, guard_action="block/current")
    assert ok is True, detail
