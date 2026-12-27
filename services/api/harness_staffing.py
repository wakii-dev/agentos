"""HARNESS-STAFFING — staffing-on-create (tk_b3c418e35f): captain seat + BRIEF
việc đầu seed CÙNG transaction khi mở room epic; watchdog INV captain-trực
(room worktree không seat quá N phút → tự staffing hoặc escalate). Tách khỏi
harness_watch cho đúng 500-LOC guardrail. SQLite ở đây = db runtime của orca
(Wakii team-chat) — portal vẫn PG-only cho registry của mình."""

from __future__ import annotations

import json
import logging
import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
import time
from pathlib import Path
from typing import Any

from services.api.bot_detail import _WAKII_DIRS, _ro_rows
from services.api.config import get_anti_stall_hours, get_captain_staffing_minutes
from services.api.orgs import _rows

logger = logging.getLogger("agentos.api.harness_staffing")

_MESSAGES_DDL = (
    "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "room TEXT NOT NULL, sender TEXT NOT NULL, role TEXT NOT NULL, "
    "kind TEXT DEFAULT 'text', payload TEXT NOT NULL, ts INTEGER NOT NULL)")


def _team_chat_db() -> Path | None:
    for d in _WAKII_DIRS:
        p = d / "team-chat" / "team-chat.db"
        if p.exists():
            return p
    return None


def _seed_room_brief(con: sqlite3.Connection, room: str, brief: str) -> None:  # guardrail-ignore: db runtime của orca/Wakii
    """Brief việc đầu vào room — idempotent (tối đa 1 BRIEF/room). Gọi trong
    CÙNG transaction với seed room (staffing-on-create: seat + brief cùng tick)."""
    con.execute(_MESSAGES_DDL)  # db cũ có thể thiếu bảng messages (kit create sau)
    if not brief or con.execute(
        "SELECT 1 FROM messages WHERE room=? AND kind='BRIEF' LIMIT 1", (room,)
    ).fetchone():
        return
    con.execute(
        "INSERT INTO messages (room, sender, role, kind, payload, ts) "
        "VALUES (?, 'harness', 'system', 'BRIEF', ?, ?)",
        (room, json.dumps({"text": brief}), int(time.time() * 1000)))


def open_room_for_worktree(name: str, path: str, repo: str, feature: str,
                           captain_session_id: str = "", brief: str = "") -> str | None:
    """Room team-chat cho worktree mới (B chốt: tạo worktree = mở room), idempotent
    (DB-only CEO 10/11) — room gắn worktree + captain; db cũ thiếu cột → tự ALTER.
    Staffing-on-create (tk_b3c418e35f): captain seat + BRIEF việc đầu seed CÙNG
    transaction — không có chế độ room trống chờ. Ghi thẳng db team-chat vì
    harness bootstrap room của mình trước khi có định danh nào đăng ký (bin
    fence cần identity đăng ký trước) — cùng pattern guardrail-ignore với rooms."""
    if (db := _team_chat_db()) is None:
        return None
    con = sqlite3.connect(db, timeout=5.0)  # guardrail-ignore: db runtime của orca/Wakii
    try:
        con.execute("PRAGMA busy_timeout=5000")
        try:
            con.execute("ALTER TABLE rooms ADD COLUMN captain_session_id TEXT")
        except sqlite3.OperationalError:  # guardrail-ignore: db runtime của orca/Wakii
            pass  # cột đã có (migration app chạy trước)
        con.execute(
            "INSERT OR IGNORE INTO rooms (id, worktree, status, feature, repo, meta, "
            "created_at, captain_session_id) VALUES (?,?,'open',?,?,?,?,?)",
            (name[:32], path, feature[:200], repo, json.dumps({"harness": True}),
             int(time.time() * 1000), captain_session_id or None))
        con.execute(  # argonaut INSERT OR IGNORE room bare (captain NULL) → backfill
            "UPDATE rooms SET captain_session_id=?, feature=COALESCE(feature,?), "
            "repo=COALESCE(repo,?) WHERE id=? "
            "AND (captain_session_id IS NULL OR captain_session_id='')",
            (captain_session_id or None, feature[:200], repo, name[:32]))
        _seed_room_brief(con, name[:32], brief)
        con.commit()
    except sqlite3.Error:  # guardrail-ignore: db runtime của orca/Wakii
        return None
    finally:
        con.close()
    return name[:32]


def _staff_room_captain(room: str, bot_id: str, feature: str, ticket_id: str,
                        minutes: int) -> bool:
    """(tk_b3c418e35f) INV captain-trực: backfill captain seat + BRIEF muộn.
    True = đã staffing (watchdog không escalate); False = không ghi được db."""
    db = _team_chat_db()
    if not db:
        return False
    con = sqlite3.connect(db, timeout=5.0)  # guardrail-ignore: db runtime của orca/Wakii
    try:
        con.execute("PRAGMA busy_timeout=5000")
        con.execute(
            "UPDATE rooms SET captain_session_id=? WHERE id=? "
            "AND (captain_session_id IS NULL OR captain_session_id='')",
            (bot_id, room))
        changed = con.total_changes
        _seed_room_brief(con, room, (
            f"[TICKET:{ticket_id}] [BRIEF] {feature or room} — captain seed muộn "
            f"(room trống quá {minutes} phút, harness staffing tự động); "
            "làm theo protocol [PLAN]/[DONE] trong room này."))
        con.commit()
    except sqlite3.Error:  # guardrail-ignore: db runtime của orca/Wakii
        return False
    finally:
        con.close()
    return changed > 0


def staff_orphan_rooms(minutes: int | None = None) -> list[dict[str, Any]]:
    """INV 7 (tk_b3c418e35f staffing-on-create): room có worktree mà không
    captain seat quá STAFFING_MINUTES (mặc định 10') = mồ côi — harness TỰ
    staffing theo bot của ticket gắn room; không resolve được bot → escalate.
    Chạy độc lập vòng ticket (mồ côi thật = tickets đã xong mà room còn)."""
    findings: list[dict[str, Any]] = []
    tc = _team_chat_db()
    if tc is None:
        return findings
    if minutes is None:
        minutes = get_captain_staffing_minutes()
    cutoff = int(time.time() * 1000) - minutes * 60_000
    orphans = _ro_rows(
        tc,
        "SELECT id, feature, created_at FROM rooms WHERE status='open' "
        "AND worktree IS NOT NULL AND worktree<>'' "
        "AND (captain_session_id IS NULL OR captain_session_id='') "
        "AND created_at < ?",
        (cutoff,),
    )
    for r in orphans:
        room = r["id"]
        # (P3-fix 27/12) room id "epic-<ticket_id>" — ticket id ĐÃ có prefix tk_
        # (f"tk_{...}" tạo tk_tk_xxx sai → không resolve được bot)
        ticket_id = room.removeprefix('epic-')
        trow = _rows("SELECT bot_id FROM tickets WHERE id=%s", (ticket_id,))
        bot = (trow[0].get("bot_id") or "") if trow else ""
        if bot and _staff_room_captain(room, bot, r.get("feature") or "",
                                       ticket_id, minutes):
            logger.info("staffing-on-create: backfill captain %s cho room #%s", bot, room)
            continue  # tự staffing xong — room không còn mồ côi
        findings.append(
            {
                "kind": "captain_missing",
                "severity": "error",
                "message": (
                    f"Room #{room} có worktree nhưng không captain seat quá "
                    f"{minutes} phút và không resolve được bot của {ticket_id}"
                    " — cần staffing tay"
                ),
                "ticketId": ticket_id if trow else None,
                "room": room,
            }
        )
    return findings


def anti_stall_findings(tickets, tc, _ticket_room=None):
    """(tk_e0e4e56e09/anti-stall Tầng 2) INV9 — room epic open gắn ticket
    running mà KHÔNG có tin mới quá stall_hours = chết ngâm → escalate.
    _ticket_room inject cho test (mặc định closure harness_watch._ticket_room)."""
    from services.api.harness_watch import _ticket_room as _room_of  # noqa: PLC0415

    out = []
    if tc is None:
        return out
    hours = get_anti_stall_hours()
    cutoff = int(time.time() * 1000) - hours * 3_600_000
    last_activity = {
        r["room"]: r["ts"]
        for r in _ro_rows(tc, "SELECT room, MAX(ts) AS ts FROM messages GROUP BY room")
    }
    seen = set()
    for t in tickets:
        if t.get("route") != "fullflow" or not t.get("worktree_id"):
            continue
        room = (_ticket_room or _room_of)(t)
        if room in seen:
            continue
        seen.add(room)
        last = last_activity.get(room)
        if last is None or last >= cutoff:
            continue  # room còn hoạt động (hoặc chưa có tin nào — INV5 lo)
        out.append(
            {
                "kind": "anti_stall_room",
                "severity": "error",
                "message": (
                    f"Room #{room} của ticket {t['id']} không có tin mới quá "
                    f"{hours} giờ (tin cuối "
                    f"{time.strftime('%H:%M %d/%m', time.localtime(last / 1000))}) "
                    "— chết ngâm, cần captain/staffing can thiệp"
                ),
                "ticketId": t["id"],
                "room": room,
            }
        )
    return out
