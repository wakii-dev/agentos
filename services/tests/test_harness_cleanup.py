"""C-CLEANUP (tk_dd9a002f94) — detector phân lớp + dry-run + manifest tests."""

from __future__ import annotations

import json
import time

import pytest

from services.api import harness_cleanup as hc

NOW = int(time.time() * 1000)


def test_worktree_stale_phan_lop(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """merged + sạch + >24h → SAFE; dirty → CONFIRM; <24h → bỏ qua."""
    monkeypatch.setattr(hc, "_run", lambda *a, **k: json.dumps({"worktrees": [
        {"path": str(tmp_path / "wt-merged"), "branch": "feat/x", "createdAt": NOW - 48 * 3600 * 1000},
        {"path": str(tmp_path / "wt-dirty"), "branch": "feat/y", "createdAt": NOW - 48 * 3600 * 1000},
        {"path": str(tmp_path / "wt-new"), "branch": "feat/z", "createdAt": NOW - 3600 * 1000},
    ]}))
    (tmp_path / "wt-merged").mkdir()
    (tmp_path / "wt-dirty").mkdir()
    (tmp_path / "wt-new").mkdir()

    def fake_git(args, **k):
        joined = " ".join(args)
        out = " M file\n" if "wt-dirty" in joined else ""
        code = 0 if "wt-merged" in joined and "--is-ancestor" in joined else 1
        class R:
            stdout = out
            returncode = code
        return R()

    monkeypatch.setattr(hc.subprocess, "run", fake_git)
    items = hc._detect_worktree_stale(NOW)
    safe = [i for i in items if i["cls"] == "SAFE"]
    confirm = [i for i in items if i["cls"] == "CONFIRM"]
    assert len(safe) == 1 and safe[0]["path"].endswith("wt-merged")
    assert any("dirty" in c.get("reason", "") for c in confirm)
    assert all("wt-new" not in i["path"] for i in items)


def test_ghost_seat_khong_task_va_im_que(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import sqlite3

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE workers (pane TEXT, name TEXT, room TEXT, hired_at INT, task TEXT, ended_at INT)")
    con.execute("CREATE TABLE messages (sender TEXT, ts INT)")
    con.execute("INSERT INTO workers VALUES ('p1','ghost','r1',?, '', NULL)", (NOW - 48 * 3600 * 1000,))
    con.execute("INSERT INTO workers VALUES ('p2','busy','r1',?, 'task-x', NULL)", (NOW - 48 * 3600 * 1000,))
    con.execute("INSERT INTO messages VALUES ('active-bot', ?)", (NOW - 1000,))
    con.execute("INSERT INTO workers VALUES ('p3','active-bot','r1',?, '', NULL)", (NOW - 48 * 3600 * 1000,))
    con.commit(); con.close()
    monkeypatch.setattr("services.api.chat_workers._team_chat_db", lambda: db)
    seats = hc._detect_ghost_seats(NOW)
    assert [s["pane"] for s in seats] == ["p1"]


def test_auto_clean_dry_run_khong_mutate(monkeypatch: pytest.MonkeyPatch) -> None:
    """dry-run: chỉ report, KHÔNG subprocess remove, KHÔNG manifest clean."""
    monkeypatch.setattr(hc, "_detect_worktree_stale", lambda now: [
        {"kind": "worktree", "path": "/tmp/wt", "branch": "b", "cls": "SAFE"}])
    async def fake_orphan(now=None):
        return []
    monkeypatch.setattr(hc, "_detect_orphan_dag", fake_orphan)
    monkeypatch.setattr(hc, "_detect_ghost_seats", lambda now: [])
    monkeypatch.setattr(hc, "_detect_stranded_runs", lambda now: [])
    monkeypatch.setattr(hc, "_detect_no_ticket_roots", lambda now: [])
    monkeypatch.setattr(hc, "guard_action", lambda *a, **k: None)
    ran = {"n": 0}

    def no_rm(args, **k):
        ran["n"] += 1
        raise AssertionError("dry-run không được gọi worktree rm")

    monkeypatch.setattr(hc.subprocess, "run", no_rm)
    import anyio
    report = anyio.run(hc.auto_clean, True)
    assert report["dryRun"] is True and report["cleanedCount"] == 0
    assert report["safe"] and ran["n"] == 0


def test_manifest_ghi_du_dien(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(hc, "MANIFEST_DIR", tmp_path)
    hc._write_manifest(hc._manifest_path(NOW), {"ts": NOW, "cleaned": [{"k": 1}]})
    hc._write_manifest(hc._manifest_path(NOW), {"ts": NOW + 1, "cleaned": []})
    data = json.loads(hc._manifest_path(NOW).read_text())
    assert len(data) == 2 and data[0]["cleaned"][0]["k"] == 1


def test_maybe_daily_day_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hc, "_LAST_RUN_DAY", time.strftime("%Y-%m-%d"))
    import anyio
    assert anyio.run(hc.maybe_daily)["skipped"] is True


def test_no_ticket_roots_acceptance_case(monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance case #1 (live-e2e 5 roots): root orchestration ready không có
    portal ticket → SAFE nếu >24h; portal có ticket → bỏ qua; <24h → CONFIRM."""
    from pathlib import Path
    from tempfile import mkdtemp
    import sqlite3

    db = Path(mkdtemp()) / "orch.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE tasks (id TEXT, task_title TEXT, status TEXT, created_at INT, run_id TEXT)")
    con.execute("CREATE TABLE runs (id TEXT, coordinator_handle TEXT)")
    con.execute("INSERT INTO tasks VALUES ('r1','TICKET tk_fe607f86d9: live test', 'ready', ?, 'run_a')", (NOW - 48 * 3600 * 1000,))
    con.execute("INSERT INTO tasks VALUES ('r2','TICKET tk_moi2: fresh', 'ready', ?, 'run_a')", (NOW - 3600 * 1000,))
    con.execute("INSERT INTO tasks VALUES ('r3','TICKET tk_da co: real', 'ready', ?, 'run_a')", (NOW - 48 * 3600 * 1000,))
    con.execute("INSERT INTO runs VALUES ('run_a', 'term_x')")
    con.commit(); con.close()
    monkeypatch.setattr(hc, "_orchestration_db", lambda: db)
    monkeypatch.setattr("services.api.harness_watch._rows",
                        lambda *a, **k: [{"id": "tk_da co"}])
    monkeypatch.setattr("services.api.chat_workers._team_chat_db", lambda: None)
    items = [i for i in hc._detect_no_ticket_roots(NOW)]
    safe = [i for i in items if i["cls"] == "SAFE"]
    confirm = [i for i in items if i["cls"] == "CONFIRM"]
    assert [i["taskId"] for i in safe] == ["r1"]
    assert [i["taskId"] for i in confirm] == ["r2"]
    assert all(i["ticket"] != "tk_da co" for i in items)
