"""HARNESS-DATA — template phase, hội tụ trạng thái + auto-advance, watchdog,
audit (tách khỏi harness.py cho đúng 500-LOC guardrail).

Module này là PHẦN DỮ LIỆU/QUY TẮC: không có route; harness.py import các
helper ở đây. SQLite ở đây = đọc/ghi db runtime CỦA ORCA (Wakii team-chat/
orchestration) — portal vẫn PG-only cho registry của mình."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
import time
from pathlib import Path
from typing import Any

from services.api.bot_detail import (
    OrcaRpcError,
    _WAKII_DIRS,
    _fetch_run_tasks,
    _mutate,
    _orchestration_db,
    _portal_identity,
    _ro_rows,
)
from services.api.orgs import _exec, _rows

logger = logging.getLogger("agentos.api.harness_watch")

# Phase template canonical — DAG do CODE sinh, captain/bot chỉ điền văn bản.
# playbook = hướng dẫn cụ thể nhét vào spec phase (bot không tự do cảm tính).
PHASE_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "fullflow": [
        {"key": "shape", "title": "Shape — requirements + design", "kind": "bot",
         "playbook": "Chỉ PHÂN TÍCH + thiết kế: đọc code liên quan, liệt kê file sẽ đụng, "
                     "rò rỉ risk. ĐẦ RA = thiết kế ngắn trong result. KHÔNG sửa code."},
        {"key": "build", "title": "Build — code theo design", "kind": "bot",
         "playbook": "Code theo design ở phase shape (xem task cha + result shape). "
                     "Chạy test/check cục bộ đạt trước khi xong phase. KHÔNG commit."},
        {"key": "quality_gate", "title": "Quality gate — typecheck/test", "kind": "bot",
         "playbook": "Chạy TRỌN VẸN kiểm tra: ruff + make test (BE) / npm run check:fe + "
                     "npm run test (FE). Sai → sửa rồi chạy lại. Ghi kết quả vào result."},
        {"key": "review", "title": "Review — duyệt MR vào ci", "kind": "checkpoint",
         "playbook": ""},
    ],
    "quickfix": [
        {"key": "fix", "title": "Fix nhanh trên worktree main", "kind": "bot",
         "playbook": "Sửa đúng phạm vi spec, chạy kiểm tra cục bộ liên quan đạt. "
                     "KHÔNG commit — commit thuộc phase mr."},
        {"key": "mr", "title": "Branch + commit + MR → ci", "kind": "bot",
         "playbook": "Tạo nhánh mới từ `ci` (không commit trên ci/main), commit scoped "
                     "theo conventional commits KHÔNG AI attribution, push nhánh, mở MR "
                     "vào `ci` (mô tả = ticket + spec). Ghi link MR vào result. "
                     "KHÔNG merge."},
    ],
    "discovery": [
        {"key": "analysis", "title": "Phân tích yêu cầu + impact", "kind": "bot",
         "playbook": "Chỉ đọc + phân tích: yêu cầu là gì, đụng repo/phần nào, impact, "
                     "điểm chưa rõ. ĐẦ RA = danh sách câu hỏi + đề xuất hướng. KHÔNG sửa code."},
        {"key": "proposal", "title": "Đề xuất requirement — chờ duyệt", "kind": "checkpoint",
         "playbook": ""},
    ],
}


def _ticket(ticket_id: str) -> dict[str, Any] | None:
    rows = _rows(
        "SELECT id, org_id, route, title, status, worktree_id, root_task_id, created_by "
        "FROM tickets WHERE id=%s",
        (ticket_id,),
    )
    return rows[0] if rows else None


def _ticket_repos(ticket_id: str) -> list[str]:
    return [
        r["repo"]
        for r in _rows(
            "SELECT repo FROM ticket_repos WHERE ticket_id=%s ORDER BY repo", (ticket_id,)
        )
    ]


def _org_run_id(org_id: str) -> str:
    rows = _rows("SELECT run_id FROM organizations WHERE id=%s", (org_id,))
    return rows[0]["run_id"] if rows else ""


def _inflight_quickfix_task(org_id: str, exclude_ticket: str) -> str | None:
    """Task quickfix cùng org đang dispatched — để nối deps tuần tự (rule B)."""
    tickets = _rows(
        "SELECT id, root_task_id FROM tickets "
        "WHERE org_id=%s AND route='quickfix' AND status='running' AND id<>%s",
        (org_id, exclude_ticket),
    )
    if not tickets:
        return None
    live = _ro_rows(
        _orchestration_db(),
        "SELECT id FROM tasks WHERE status IN ('ready', 'dispatched')",
    )
    live_ids = {r["id"] for r in live}
    for t in tickets:
        root = t.get("root_task_id") or ""
        if root and root in live_ids:
            return root
    return None


def _team_chat_db() -> Path | None:
    for d in _WAKII_DIRS:
        p = d / "team-chat" / "team-chat.db"
        if p.exists():
            return p
    return None


def open_room_for_worktree(name: str, path: str, repo: str, feature: str) -> str | None:
    """Room team-chat cho worktree mới (B chốt: tạo worktree = mở room).

    Ghi thẳng rooms sqlite đúng schema Wakii (DB-only CEO 10/11), idempotent
    (INSERT OR IGNORE) — room gắn worktree path + feature + repo."""
    db = _team_chat_db()
    if db is None:
        return None
    con = sqlite3.connect(db, timeout=5.0)  # guardrail-ignore: db runtime của orca/Wakii
    try:
        con.execute("PRAGMA busy_timeout=5000")
        con.execute(
            "INSERT OR IGNORE INTO rooms (id, worktree, status, feature, repo, meta, created_at) "
            "VALUES (?,?,'open',?,?,?,?)",
            (
                name[:32],
                path,
                feature[:200],
                repo,
                json.dumps({"harness": True}, ensure_ascii=False),
                int(time.time() * 1000),
            ),
        )
        con.commit()
    except sqlite3.Error:  # guardrail-ignore: db runtime của orca/Wakii
        return None
    finally:
        con.close()
    return name[:32]


async def _sync_ticket_statuses() -> None:
    """Hội tụ trạng thái ticket theo DAG + TỰ ADVANCE phase kế (vòng lặp làm
    task: fix xong → mr tự dispatch cho bot, không ai phải bấm).

    Chạy kèm poll watchdog. Advance chỉ khi: ticket running + có bot gắn +
    phase kế đang 'ready' (completed trước nó xong)."""
    tickets = _rows(
        "SELECT id, org_id, route, root_task_id, bot_id FROM tickets WHERE status='running'"
    )
    if not tickets:
        return
    tasks_cache: dict[str, list[dict[str, Any]]] = {}
    identity = ""
    for t in tickets:
        root = t.get("root_task_id") or ""
        if not root:
            continue
        run_id = _org_run_id(t["org_id"])
        if run_id not in tasks_cache:
            try:
                tasks_cache[run_id] = await _fetch_run_tasks(run_id)
            except (OrcaRpcError, asyncio.TimeoutError):
                tasks_cache[run_id] = []
        family = [
            x for x in tasks_cache[run_id]
            if x.get("parent_id") == root and x.get("id") != root
        ]
        if not family:
            continue
        statuses = {(x.get("status") or "") for x in family}
        if statuses == {"completed"}:
            _exec("UPDATE tickets SET status='done' WHERE id=%s", (t["id"],))
            continue
        if "failed" in statuses:
            _exec("UPDATE tickets SET status='failed' WHERE id=%s", (t["id"],))
            continue
        # AUTO-ADVANCE — phase kế 'ready' sau khi phase trước completed
        bot_id = t.get("bot_id") or ""
        if not bot_id:
            continue
        keys = [ph["key"] for ph in PHASE_TEMPLATES.get(t.get("route") or "", [])]
        by_key: dict[str, dict[str, Any]] = {}
        for x in family:
            title = x.get("task_title") or ""
            for k in keys:
                if title.startswith(f"{t['id']}/{k}"):
                    by_key[k] = x
                    break
        for i, k in enumerate(keys):
            cur = by_key.get(k)
            if cur is None or (cur.get("status") or "") != "ready":
                continue
            prev_ok = all(
                (by_key.get(p) or {}).get("status") == "completed" for p in keys[:i]
            )
            if not prev_ok or i == 0:
                continue  # phase đầu dispatch lúc tạo ticket, không ở 'ready'
            if not identity:
                identity = await _portal_identity()
            try:
                await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
                await _mutate(
                    "orchestration.dispatch",
                    {
                        "task": cur["id"],
                        "run": run_id,
                        "to": f"orca_session_id:{bot_id}",
                        "from": identity,
                        "inject": True,
                    },
                )
            except (OrcaRpcError, asyncio.TimeoutError):
                continue  # poll sau thử lại — watchdog không chết vì orca giật
            break


async def advance_tick_once() -> None:
    """1 nhịp tick: hội tụ + advance. Lỗi orca/PG chỉ log — tick sau thử lại."""
    try:
        await _sync_ticket_statuses()
    except (OrcaRpcError, asyncio.TimeoutError, RuntimeError) as exc:
        logger.warning("advance tick lỗi (tick sau thử lại): %s", exc)


async def advance_tick_loop(interval_s: float = 15.0) -> None:
    """Server-side tick — phase kế tự dispatch KHÔNG cần portal mở (poll FE
    chỉ là UI refresh; vòng lặp làm việc sống trong api process)."""
    while True:
        await asyncio.sleep(interval_s)
        await advance_tick_once()


def watchdog_findings() -> list[dict[str, Any]]:
    """Lưới an toàn cuối: assert invariant trên dữ liệu orca sống.

    Vi phạm → findings cho "Cần bạn" (harness KHÔNG tự sửa — chỉ khoá + hỏi B)."""
    findings: list[dict[str, Any]] = []
    tickets = _rows(
        "SELECT id, org_id, route, title, worktree_id, root_task_id FROM tickets "
        "WHERE status IN ('running', 'open')"
    )
    if not tickets:
        return findings
    # INV1 đếm cả task ready (chờ dispatch): ticket open + ticket running cùng
    # repo vẫn là song song tiềm năng (bug phát hiện khi smoke 2026-12-22)
    live = _ro_rows(
        _orchestration_db(),
        "SELECT id, status FROM tasks WHERE status IN ('ready', 'dispatched')",
    )
    dispatched_ids = {r["id"] for r in live}
    inflight: dict[tuple[str, str], int] = {}
    for t in tickets:
        root = t.get("root_task_id") or ""
        if not root:
            continue
        repos = _ticket_repos(t["id"])
        # INV 1: quickfix dispatched → đúng 1 per (org, repo)
        if t["route"] == "quickfix" and root in dispatched_ids:
            for repo in repos:
                key = (t["org_id"], repo)
                inflight[key] = inflight.get(key, 0) + 1
        # INV 2: fullflow running mà thiếu worktree
        if t["route"] == "fullflow" and not t["worktree_id"]:
            findings.append(
                {
                    "kind": "missing_worktree",
                    "severity": "error",
                    "message": f"Ticket {t['id']} ({t['title']}) fullflow thiếu worktree",
                    "ticketId": t["id"],
                }
            )
    for (org_id, repo), n in inflight.items():
        if n > 1:
            findings.append(
                {
                    "kind": "quickfix_parallel",
                    "severity": "error",
                    "message": f"Repo {repo} đang có {n} quickfix chạy song song (quy tắc: tuần tự)",
                    "orgId": org_id,
                    "repo": repo,
                }
            )
    return findings


def record_gate_decision(gate_id: str, ticket_id: str, email: str, action: str, note: str) -> None:
    """AUDIT — mọi quyết định HITL ghi vết (kèm `confirmed_by` = người thật)."""
    _exec(
        "INSERT INTO gate_decisions (gate_id, ticket_id, decided_by, action, note) "
        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (gate_id) DO UPDATE "
        "SET decided_by=EXCLUDED.decided_by, action=EXCLUDED.action, note=EXCLUDED.note",
        (gate_id, ticket_id, email, action, note),
    )
