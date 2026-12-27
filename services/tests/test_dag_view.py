"""P0-DUALDB (tk_f6c40aaa35) — dag_view mapper + reject qua bin tests."""

from __future__ import annotations

import json
import sqlite3
import time

import pytest

from services.api import dag_view as dv
def _orch_fixture(tmp_path, with_dispatch=True):
    db = tmp_path / "orch.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE dispatch_contexts (id TEXT, task_id TEXT, status TEXT, "
                "assignee_orca_session_id TEXT, dispatched_at TEXT, progress_updated_at TEXT)")
    con.execute("CREATE TABLE tasks (id TEXT, parent_id TEXT, task_title TEXT, status TEXT, "
                "completed_at TEXT, created_at TEXT, run_id TEXT)")
    con.commit(); con.close()
    if with_dispatch:
        con = sqlite3.connect(db)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        stale = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 130 * 60))
        con.execute("INSERT INTO dispatch_contexts VALUES ('d1','t1','dispatched','sess-a',?, NULL)",
                    (now,))
        con.execute("INSERT INTO dispatch_contexts VALUES ('d2','t2','dispatched','sess-b',?, NULL)",
                    (stale,))
        con.commit(); con.close()
    return db


def test_seats_from_dag_working_stall_unknown(tmp_path, monkeypatch) -> None:
    db = _orch_fixture(tmp_path)
    monkeypatch.setattr(dv, "_orchestration_db", lambda: db)
    seats = dv._seats_from_dag("org_x", {"sess-a": "AgentOS"}, int(time.time() * 1000))
    by_session = {s["session"]: s for s in seats}
    assert by_session["sess-a"]["status"] == "working"
    assert by_session["sess-a"]["bot"] == "AgentOS"
    assert by_session["sess-b"]["status"] == "stall"  # dispatched 130' > SLA 120'
    # session không trong org_bots → bot rỗng (unknown, không đoán)
    assert by_session["sess-b"]["bot"] == ""


def test_ticket_phases_group_per_root(tmp_path, monkeypatch) -> None:
    db = _orch_fixture(tmp_path, with_dispatch=False)
    con = sqlite3.connect(db)
    con.execute("INSERT INTO tasks VALUES ('root1', NULL, 'TICKET tk_a: X', 'ready', NULL, 't', 'run_r')")
    con.execute("INSERT INTO tasks VALUES ('p1', 'root1', 'tk_a/shape — Shape', 'completed', NULL, 't', 'run_r')")
    con.execute("INSERT INTO tasks VALUES ('p2', 'root1', 'tk_a/build — Build', 'dispatched', NULL, 't', 'run_r')")
    con.commit(); con.close()
    monkeypatch.setattr(dv, "_orchestration_db", lambda: db)
    phases = dv._ticket_phases_from_dag("run_r")
    assert [p["phase"] for p in phases["tk_a"]] == ["shape", "build"]
    assert phases["tk_a"][1]["status"] == "dispatched"


def test_org_dag_view_shape(tmp_path, monkeypatch) -> None:
    db = _orch_fixture(tmp_path)
    monkeypatch.setattr(dv, "_orchestration_db", lambda: db)
    monkeypatch.setattr(dv, "_rows", lambda *a, **k: [{"orca_session_id": "sess-a", "title": "AgentOS"}])
    view = dv.org_dag_view("org_x", "run_r")
    assert view["orgId"] == "org_x" and "seats" in view and "ticketPhases" in view
    assert view["generatedAt"] > 0
