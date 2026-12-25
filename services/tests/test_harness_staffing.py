"""tk_b3c418e35f staffing-on-create: captain seat + BRIEF cùng tick + INV
captain-trực 10ph (tách khỏi test_harness.py cho đúng LOC ceiling)."""

from __future__ import annotations

import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from services.api import harness_staffing, harness_watch, orgs
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung


def test_open_room_seed_captain_brief_cùng_tick(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """tk_b3c418e35f staffing-on-create: seed room xong = captain seat + BRIEF
    việc đầu TỒN TẠI ngay sau 1 lần gọi (cùng transaction, không room trống chờ)."""
    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, "
        "status TEXT NOT NULL DEFAULT 'open', feature TEXT, repo TEXT, "
        "meta TEXT DEFAULT '{}', created_at INTEGER)"
    )
    con.commit()
    con.close()
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)

    harness_staffing.open_room_for_worktree(
        "epic-staff1", "/tmp/wt/staff1", "agentos", "Staffing feature",
        captain_session_id="bot_c1",
        brief="[TICKET:tk_staff1] [BRIEF] Staffing feature — làm theo protocol.")
    # gọi lại (idempotent) — không nhân đôi brief
    harness_staffing.open_room_for_worktree(
        "epic-staff1", "/tmp/wt/staff1", "agentos", "Staffing feature",
        captain_session_id="bot_c1",
        brief="[TICKET:tk_staff1] [BRIEF] Staffing feature — làm theo protocol.")

    con = sqlite3.connect(db)
    cap = con.execute(
        "SELECT captain_session_id FROM rooms WHERE id='epic-staff1'").fetchone()
    briefs = con.execute(
        "SELECT sender, role, kind, payload FROM messages "
        "WHERE room='epic-staff1' AND kind='BRIEF'").fetchall()
    con.close()
    assert cap == ("bot_c1",)
    assert len(briefs) == 1  # cùng tick + idempotent
    sender, role, kind, payload = briefs[0]
    assert (sender, role, kind) == ("harness", "system", "BRIEF")
    assert "[TICKET:tk_staff1]" in json.loads(payload)["text"]


def test_watchdog_captain_trực_tự_staffing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """tk_b3c418e35f INV captain-trực: room worktree thiếu captain seat quá
    10ph + ticket có bot → watchdog TỰ staffing (không escalate)."""
    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, "
        "status TEXT NOT NULL DEFAULT 'open', feature TEXT, repo TEXT, "
        "meta TEXT DEFAULT '{}', created_at INTEGER, captain_session_id TEXT)"
    )
    old = int(time.time() * 1000) - 11 * 60_000
    con.execute(
        "INSERT INTO rooms (id, worktree, status, feature, repo, created_at) "
        "VALUES ('epic-staff2', '/tmp/wt/staff2', 'open', 'F', 'agentos', ?)", (old,))
    con.commit()
    con.close()
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
        "root_task_id, created_by, bot_id) VALUES (%s,%s,'fullflow','F','running',"
        "'wt_s2','task_s2','owner@x.local','bot_s2')",
        ("tk_staff2", org_setup),
    )

    findings = harness_watch.watchdog_findings()

    assert not [f for f in findings if f["kind"] == "captain_missing"], findings
    con = sqlite3.connect(db)
    cap = con.execute(
        "SELECT captain_session_id FROM rooms WHERE id='epic-staff2'").fetchone()
    brief = con.execute(
        "SELECT payload FROM messages WHERE room='epic-staff2' AND kind='BRIEF'"
    ).fetchone()
    con.close()
    assert cap == ("bot_s2",)  # staffing tự động
    assert brief and "[TICKET:tk_staff2]" in brief[0]


def test_watchdog_captain_trực_escalate_khi_không_resolve_bot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """tk_b3c418e35f INV captain-trực: không resolve được bot (ticket không có /
    room không khớp ticket) → finding captain_missing cho B."""
    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, "
        "status TEXT NOT NULL DEFAULT 'open', feature TEXT, repo TEXT, "
        "meta TEXT DEFAULT '{}', created_at INTEGER, captain_session_id TEXT)"
    )
    old = int(time.time() * 1000) - 11 * 60_000
    con.execute(
        "INSERT INTO rooms (id, worktree, status, feature, repo, created_at) "
        "VALUES ('epic-orphan9', '/tmp/wt/orphan9', 'open', 'F', 'agentos', ?)", (old,))
    con.commit()
    con.close()
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)

    findings = harness_watch.watchdog_findings()

    hits = [f for f in findings if f["kind"] == "captain_missing"]
    assert hits, findings
    assert hits[0]["room"] == "epic-orphan9"
    assert "không resolve được bot" in hits[0]["message"]
