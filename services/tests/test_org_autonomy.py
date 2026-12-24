"""Autonomy mode tests (tk_36db086ca2) — fixtures dùng lại từ test_harness."""

from __future__ import annotations

import asyncio
import sqlite3
import time as _time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.api import harness_autonomy, orgs
from services.tests.test_harness import _login, client, org_setup  # noqa: F401 (pytest fixtures)


def test_autonomy_flag_on_tự_resolve_pending_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """(tk_36db086ca2) org bật autonomy → plan-gate pending có nhãn ticket được auto-approve."""
    import sqlite3
    import time as _time

    orgs._exec(
        "UPDATE organizations SET autonomy_bypass_gate=TRUE WHERE id=%s", (org_setup,))
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, created_by) "
        "VALUES (%s,%s,'quickfix','Autonomy','open','owner@x.local')",
        ("tk_b0ea12", org_setup))
    old = _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(_time.time() - 600))
    orch = tmp_path / "team-chat.db"
    con = sqlite3.connect(orch)
    con.execute("""CREATE TABLE gates (id TEXT PRIMARY KEY, kind TEXT DEFAULT 'plan',
        worktree TEXT, status TEXT DEFAULT 'pending', plan TEXT,
        created_at INTEGER, resolved_at INTEGER)""")
    con.execute("INSERT INTO gates (id, worktree, status, plan, created_at) "
                "VALUES ('pg_aut','/wt/a','pending','[TICKET:tk_b0ea12] lam gi do', 1)")
    con.commit()
    con.close()
    monkeypatch.setenv("ORCA_SESSION_DOMAIN_DB", "")
    monkeypatch.setattr(harness_autonomy, "_team_chat_db", lambda: orch)
    def fake_ro(db, sql, args=()):
        con = sqlite3.connect(orch)
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql, args).fetchall()]

    monkeypatch.setattr(harness_autonomy, "_ro_rows", fake_ro)
    calls: list = []

    async def fake_bin(worktree: str) -> None:
        calls.append(worktree)

    import services.api.company_gates as cg
    monkeypatch.setattr(cg, "_resolve_via_team_orch", fake_bin)

    import asyncio
    asyncio.run(harness_autonomy._autonomy_resolve_pending_gates())

    assert calls == ["/wt/a"]
    rows = orgs._rows("SELECT action, note FROM gate_decisions WHERE gate_id='pg_aut'")
    assert rows and rows[0]["action"] == "approved"
    assert "autonomy mode" in rows[0]["note"]
    orgs._exec("DELETE FROM gate_decisions WHERE ticket_id='tk_b0ea12'")
    orgs._exec("DELETE FROM tickets WHERE id='tk_b0ea12'")
    orgs._exec(
        "UPDATE organizations SET autonomy_bypass_gate=FALSE WHERE id=%s", (org_setup,))


def test_autonomy_gate_không_nhãn_bỏ_qua(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """(tk_36db086ca2) gate không nhãn [TICKET:tk_*] → không tự duyệt (conservative)."""
    import sqlite3

    orgs._exec(
        "UPDATE organizations SET autonomy_bypass_gate=TRUE WHERE id=%s", (org_setup,))
    orch = tmp_path / "team-chat.db"
    con = sqlite3.connect(orch)
    con.execute("""CREATE TABLE gates (id TEXT PRIMARY KEY, kind TEXT DEFAULT 'plan',
        worktree TEXT, status TEXT DEFAULT 'pending', plan TEXT,
        created_at INTEGER, resolved_at INTEGER)""")
    con.execute("INSERT INTO gates (id, worktree, status, plan, created_at) "
                "VALUES ('pg_nl','/wt/b','pending','plan không nhãn ticket', 1)")
    con.commit()
    con.close()
    monkeypatch.setattr(harness_autonomy, "_team_chat_db", lambda: orch)
    def fake_ro(db, sql, args=()):
        con = sqlite3.connect(orch)
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql, args).fetchall()]

    monkeypatch.setattr(harness_autonomy, "_ro_rows", fake_ro)
    calls: list = []

    async def fake_bin(worktree: str) -> None:
        calls.append(worktree)

    import services.api.company_gates as cg
    monkeypatch.setattr(cg, "_resolve_via_team_orch", fake_bin)

    import asyncio
    asyncio.run(harness_autonomy._autonomy_resolve_pending_gates())
    assert calls == []


def test_set_org_autonomy_owner_ok_member_403(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """(tk_36db086ca2) toggle autonomy: owner org 200, member 403 (RBAC owner-only)."""
    _login(client, monkeypatch, "owner2@x.local", "member")
    # org owner là e2e@agentos.local? org_setup tạo org với member — kiểm tra 403 trước
    r = client.post(f"/orgs/{org_setup}/autonomy", json={"enabled": True})
    assert r.status_code == 403, r.text

    # owner: dùng admin (bypass owner) — 200
    _login(client, monkeypatch, "root@x.local", "admin")
    r = client.post(f"/orgs/{org_setup}/autonomy", json={"enabled": True})
    assert r.status_code == 200, r.text
    rows = orgs._rows(
        "SELECT autonomy_bypass_gate FROM organizations WHERE id=%s", (org_setup,))
    assert rows[0]["autonomy_bypass_gate"] is True
    orgs._exec(
        "UPDATE organizations SET autonomy_bypass_gate=FALSE WHERE id=%s", (org_setup,))
