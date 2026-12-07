"""ams-w1 T-5 (R-8): while a ticket's run is open, a newer VERSION mints no new run.

PG-only (run via ``scripts/test-eks.sh``); reuses the ticket-poll suite's seed helpers.
"""
from __future__ import annotations

from services.tests.test_dwf_trigger_ticket_poll import (  # noqa: F401 - fixture reuse
    WF, _fake_search, _issue, _mark, _poll, _register, _runs, _seed, store)

V1 = {"issues": [_issue("AMS-101", "2026-10-24T09:00:00.000+0700")], "total": 1}
V2 = {"issues": [_issue("AMS-101", "2026-10-24T10:00:00.000+0700")], "total": 1}
V3 = {"issues": [_issue("AMS-101", "2026-10-24T11:00:00.000+0700")], "total": 1}


def _set_status(store, status: str) -> None:
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status = %s WHERE workflow_id = %s", (status, WF))


def test_newer_version_waits_while_run_open_then_spawns(store, monkeypatch, tmp_path):
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [V1, V2, V3])
    _mark(store, _poll(store, key, tmp_path))
    assert len(_runs(store)) == 1
    _set_status(store, "awaiting_approval")      # first run still open (parked on HITL)
    held = _poll(store, key, tmp_path)
    assert held["items"] == [] and len(_runs(store)) == 1
    _set_status(store, "succeeded")              # terminal ⇒ the next version spawns
    again = _poll(store, key, tmp_path)
    assert [i["inputs"]["ticket"]["updated"] for i in again["items"]] == [
        "2026-10-24T11:00:00.000+0700"]
    assert len(_runs(store)) == 2


def test_same_version_redispatch_is_not_held(store, monkeypatch, tmp_path):
    """The open run of the SAME version is the crash-recovery path, not a duplicate."""
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [V1])
    first = _poll(store, key, tmp_path)          # no _mark: crash before dispatch
    second = _poll(store, key, tmp_path)
    assert [i["run_id"] for i in second["items"]] == [i["run_id"] for i in first["items"]]
