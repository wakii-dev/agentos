"""HARNESS-DATA — template phase, hội tụ trạng thái + auto-advance, watchdog,
audit (tách khỏi harness.py cho đúng 500-LOC guardrail).

Module này là PHẦN DỮ LIỆU/QUY TẮC: không có route; harness.py import các
helper ở đây. SQLite ở đây = đọc/ghi db runtime CỦA ORCA (Wakii team-chat/
orchestration) — portal vẫn PG-only cho registry của mình."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from services.api.bot_detail import (
    OrcaRpcError,
    _fetch_run_tasks,
    _mutate,
    _orchestration_db,
    _portal_identity,
    _ro_rows,
)
from services.api import harness_staffing as hs
from services.api.harness_staffing import (  # noqa: F401 — re-export cho harness.py
    _team_chat_db,
    open_room_for_worktree,
    staff_orphan_rooms,
)
from services.api.orgs import _exec, _rows
from services.api.portal_events import post_event

logger = logging.getLogger("agentos.api.harness_watch")

# Playbook = policy-as-data (harness_playbooks.json) — sửa prompt không đụng code.
with (Path(__file__).parent / "harness_playbooks.json").open(encoding="utf-8") as _pf:
    _PLAYBOOKS: dict[str, dict[str, str]] = json.load(_pf)

# Phase template canonical — DAG do CODE sinh, captain/bot chỉ điền văn bản.
PHASE_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "fullflow": [
        {"key": "shape", "title": "Shape — requirements + design", "kind": "bot", "checkpoint": True},
        {"key": "build", "title": "Build — code theo design", "kind": "bot"},
        {"key": "quality_gate", "title": "Quality gate — typecheck/test", "kind": "bot"},
        {"key": "mr", "title": "MR — commit + MR vào target branch", "kind": "bot", "checkpoint": True},
        {"key": "review", "title": "Review — duyệt MR vào ci", "kind": "checkpoint"},
    ],
    "quickfix": [
        {"key": "fix", "title": "Fix nhanh trên worktree main", "kind": "bot"},
        {"key": "mr", "title": "Branch + commit + MR vào target branch", "kind": "bot", "checkpoint": True},
    ],
    "discovery": [
        {"key": "analysis", "title": "Phân tích yêu cầu + impact", "kind": "bot"},
        {"key": "proposal", "title": "Đề xuất requirement — chờ duyệt", "kind": "checkpoint"},
    ],
}
for _route, _phases in PHASE_TEMPLATES.items():
    for _ph in _phases:
        _ph["playbook"] = _PLAYBOOKS.get(_route, {}).get(_ph["key"], "")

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


def _ticket_room(ticket: dict[str, Any]) -> str:
    """Room team-chat của ticket: epic worktree có room riêng, còn lại → #design."""
    if ticket.get("worktree_id") or ticket.get("route") == "fullflow":
        return f"epic-{(ticket.get('id') or '').split('-')[-1]}"
    return "design"


def _plan_seen(ticket_id: str, room: str, since_ms: int) -> bool:
    """Room đã có tin [PLAN] nhãn ticket này sau mốc thời gian? Không đọc được
    room → trả True (không báo giả khi team-chat db thiếu)."""
    tc = _team_chat_db()
    if not tc:
        return True
    rows = _ro_rows(
        tc,
        "SELECT ts FROM messages WHERE room=? AND payload LIKE '%[PLAN]%' "
        "AND payload LIKE ? AND ts>=? LIMIT 1",
        (room, f"%[TICKET:{ticket_id}]%", since_ms),
    )
    return bool(rows)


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


async def _sync_ticket_statuses() -> None:
    """Hội tụ trạng thái ticket theo DAG + TỰ ADVANCE phase kế (vòng lặp làm
    task: fix xong → mr tự dispatch cho bot, không ai phải bấm).

    Chạy kèm poll watchdog. Advance chỉ khi: ticket running + có bot gắn +
    phase kế đang 'ready' (completed trước nó xong)."""
    tickets = _rows(
        "SELECT id, org_id, route, title, root_task_id, bot_id FROM tickets WHERE status='running'"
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
            # root là container (không ai complete) — hoàn nó luôn cho khỏi
            # 'ready' vĩnh viễn trong DAG orca
            if not identity:
                identity = await _portal_identity()
            try:
                await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
                await _mutate(
                    "orchestration.taskUpdate",
                    {"id": root, "status": "completed", "callerTerminalHandle": identity},
                )
            except (OrcaRpcError, asyncio.TimeoutError):
                pass  # ticket đã done — root sót lại chỉ cosmetic, không chặn hội tụ
            _exec("UPDATE tickets SET status='done' WHERE id=%s", (t["id"],))
            # (item #68) pilot ticket converge → webhook pilot_done (fail im lặng)
            if "Pilot" in (t.get("title") or ""):
                post_event("pilot_done", {
                    "ticketId": t["id"],
                    "metricsPath": "v5-pilot-dashboard.html",
                })
            continue
        if "failed" in statuses:
            _exec("UPDATE tickets SET status='failed' WHERE id=%s", (t["id"],))
            continue
        # AUTO-ADVANCE — phase kế 'ready' sau khi phase trước completed
        bot_id = t.get("bot_id") or ""
        if not bot_id:
            continue
        keys = [ph["key"] for ph in PHASE_TEMPLATES.get(t.get("route") or "", [])]
        kind_by_key = {
            ph["key"]: ph.get("kind") for ph in PHASE_TEMPLATES.get(t.get("route") or "", [])
        }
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
            if kind_by_key.get(k) == "checkpoint":
                continue  # gate người thật (B chốt: fullflow theo execute flow) — không giao bot
            # (tk_b895c72e0a/CK1) checkpoint-per-step: phase trước có flag
            # checkpoint phải ĐÃ approved (gate_decisions) trước khi kế dispatch
            template_by_key = {ph["key"]: ph for ph in PHASE_TEMPLATES.get(t.get("route") or "", [])}
            prev_ok = all(
                (by_key.get(p) or {}).get("status") == "completed" for p in keys[:i]
            )
            if prev_ok:
                for p in keys[:i]:
                    if template_by_key.get(p, {}).get("checkpoint"):
                        approved = _rows(
                            "SELECT 1 FROM gate_decisions WHERE ticket_id=%s "
                            "AND action='approved' AND gate_id LIKE %s LIMIT 1",
                            (t["id"], f"%/{p}"),
                        )
                        if not approved:
                            prev_ok = False
                            break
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


_gate_wait_notified: set[str] = set()
_GATE_HALF_SLA_MIN = {"plan": 120, "ask": 720}


def _emit_gate_waiting(findings: list[dict[str, Any]]) -> None:
    """(item #68) gates pending quá nửa SLA → post_event gate_waiting 1 lần."""
    tc = _team_chat_db()
    if tc is None:
        return
    now = int(time.time() * 1000)
    for g in _ro_rows(tc, "SELECT id, kind, created_at FROM gates WHERE status='pending'"):
        kind = g.get("kind") or "plan"
        half = _GATE_HALF_SLA_MIN.get(kind, 120)
        minutes = (now - (g.get("created_at") or 0)) // 60_000
        if minutes >= half and g.get("id") not in _gate_wait_notified:
            _gate_wait_notified.add(g["id"])
            post_event("gate_waiting", {
                "ticketId": "",
                "gateKind": kind,
                "waitingMinutes": minutes,
            })


def _checkpoint_waiting_findings(
    tickets: list[dict[str, Any]], live: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """(tk_b895c72e0a/CK1) Flagged phase completed mà chưa có gate_decisions
    approved → finding checkpoint_waiting cho hàng "Chờ bạn"; SLA 4h escalate."""
    out: list[dict[str, Any]] = []
    for t in tickets:
        template = PHASE_TEMPLATES.get(t.get("route") or "", [])
        for ph in template:
            if not ph.get("checkpoint") or ph.get("kind") == "checkpoint":
                continue  # kind checkpoint có luồng approve riêng (review/proposal)
            key = ph["key"]
            done = any(
                (r.get("status") or "") == "completed"
                and str(r.get("task_title") or "").startswith(f"{t['id']}/{key}")
                for r in live
            )
            if not done:
                continue
            approved = _rows(
                "SELECT 1 FROM gate_decisions WHERE ticket_id=%s "
                "AND action='approved' AND gate_id LIKE %s LIMIT 1",
                (t["id"], f"%/{key}"),
            )
            if approved:
                continue
            out.append(
                {
                    "kind": "checkpoint_waiting",
                    "severity": "warning",
                    "message": (
                        f"Checkpoint '{key}' của ticket {t['id']} chờ duyệt "
                        "(decided_by người thật — SLA 4h quá hạn escalate)"
                    ),
                    "ticketId": t["id"],
                    "phase": key,
                }
            )
    return out


def watchdog_findings() -> list[dict[str, Any]]:
    """Lưới an toàn cuối: assert invariant trên dữ liệu orca sống.

    Vi phạm → findings cho "Cần bạn" (harness KHÔNG tự sửa — chỉ khoá + hỏi B)."""
    findings: list[dict[str, Any]] = []
    tickets = _rows(
        "SELECT id, org_id, route, title, worktree_id, root_task_id FROM tickets "
        "WHERE status IN ('running', 'open')"
    )
    # INV 7 (tk_b3c418e35f staffing-on-create — harness_staffing; delegate qua
    # binding module này để test monkeypatch được)
    if _team_chat_db() is not None:
        findings.extend(staff_orphan_rooms())
    # (item #68) gate chờ quá nửa SLA → webhook gate_waiting (fire 1 lần/gate,
    # fail im lặng). SLA gate 4h → 2h; ASK 24h → 12h.
    _emit_gate_waiting(findings)
    if not tickets:
        return findings
    # INV1 đếm cả task ready (chờ dispatch): ticket open + ticket running cùng
    # repo vẫn là song song tiềm năng (bug phát hiện khi smoke 2026-12-22)
    live = _ro_rows(
        _orchestration_db(),
        "SELECT t.id, t.status, t.task_title, d.dispatched_at FROM tasks t "
        "LEFT JOIN dispatch_contexts d ON d.task_id = t.id "
        "WHERE t.status IN ('ready', 'dispatched')",
    )
    dispatched_ids = {r["id"] for r in live}
    inflight: dict[tuple[str, str], int] = {}
    # (tk_b895c72e0a/CK1) checkpoint-per-step — finding "Chờ bạn" (GatesBar
    # render sẵn) cho flagged phase completed chưa approved; SLA 4h trong message.
    findings.extend(_checkpoint_waiting_findings(tickets, live))
    # (tk_e0e4e56e09/anti-stall Tầng 2) INV9 — room stale quá stall_hours → escalate
    findings.extend(hs.anti_stall_findings(tickets, hs._team_chat_db()))
    tc = _team_chat_db()  # INV 5: worktree epic mà room chat mở khớp thiếu
    open_rooms = ({r["id"] for r in _ro_rows(tc, "SELECT id FROM rooms WHERE status='open'")}
                  if tc else None)
    for t in tickets:
        root = t.get("root_task_id") or ""
        if not root:
            continue
        repos = _ticket_repos(t["id"])
        template = PHASE_TEMPLATES.get(t.get("route") or "", [])
        room = _ticket_room(t)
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
        # INV 5: room thiếu → bot không có nơi báo cáo (không đọc được db → bỏ qua)
        if (t["route"] == "fullflow" and t["worktree_id"] and open_rooms is not None
                and room not in open_rooms):
            findings.append({
                "kind": "worktree_stale", "severity": "error", "ticketId": t["id"],
                "room": room,
                "message": f"Worktree {t['worktree_id']} chưa có room chat mở (#{room})",
            })
        # INV 4: phase bot dispatched mà room chưa có [PLAN] nhãn ticket sau
        # thời điểm dispatch → bot bỏ qua plan-gate (execute flow bắt buộc plan)
        for row in live:
            if row.get("status") != "dispatched" or not str(row.get("task_title") or "").startswith(
                f"{t['id']}/"
            ):
                continue
            key = str(row.get("task_title") or "").split(" ")[0].split("/", 1)[-1]
            if next((ph for ph in template if ph["key"] == key), {}).get("kind") != "bot":
                continue
            dispatched_at = row.get("dispatched_at") or ""
            try:
                since_ms = int(time.mktime(time.strptime(dispatched_at[:19], "%Y-%m-%d %H:%M:%S")) * 1000)
            except (ValueError, TypeError):
                continue  # không có mốc thời gian → không đối chiếu được
            if not _plan_seen(t["id"], room, since_ms):
                findings.append(
                    {
                        "kind": "plan_missing",
                        "severity": "error",
                        "message": (
                            f"Ticket {t['id']} phase {key} đã dispatch nhưng room "
                            f"#{room} chưa có [PLAN] nhãn ticket — bot bỏ qua plan-gate"
                        ),
                        "ticketId": t["id"],
                        "room": room,
                    }
                )
    # INV 6 (tk_922d6a407d): ticket trùng title trong DAG active — double-book
    seen_titles: dict[tuple[str, str], str] = {}
    for t in tickets:
        key = (t["org_id"], (t.get("title") or "").strip().lower())
        if key in seen_titles:
            findings.append(
                {
                    "kind": "duplicate_ticket",
                    "severity": "error",
                    "message": (
                        f"Ticket {t['id']} trùng title với {seen_titles[key]} "
                        f"(org {t['org_id']}) — cả hai đang open/running"
                    ),
                    "ticketId": t["id"],
                }
            )
        else:
            seen_titles[key] = t["id"]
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


def chat_help_findings() -> list[dict[str, Any]]:
    """INV3 — [ASK]/[BLOCKED] bot post room mà chưa ai trả lời → "Cần bạn".

    Portal là nơi điều hành duy nhất: bot hỏi trong room Wakii thì B phải thấy
    tại portal, không phải mở Wakii. Heuristic chưa trả lời = trong room không
    có tin SAU tin hỏi từ role khác worker/bot."""
    tc = _team_chat_db()
    if not tc:
        return []
    msgs = _ro_rows(
        tc,
        "SELECT room, sender, payload, ts FROM messages "
        "WHERE role IN ('worker', 'bot') "
        "AND (payload LIKE '%[ASK]%' OR payload LIKE '%[BLOCKED]%') "
        "ORDER BY ts DESC LIMIT 50",
    )
    if not msgs:
        return []
    replies = _ro_rows(
        tc,
        "SELECT room, MAX(ts) AS last_reply_ts FROM messages "
        "WHERE role NOT IN ('worker', 'bot') GROUP BY room",
    )
    last_reply = {r["room"]: r["last_reply_ts"] or 0 for r in replies}
    findings: list[dict[str, Any]] = []
    seen_rooms: set[str] = set()
    for m in msgs:
        room = m["room"]
        if room in seen_rooms:
            continue  # 1 room = 1 finding (tin mới nhất chưa xử)
        seen_rooms.add(room)
        if m["ts"] <= last_reply.get(room, 0):
            continue  # đã có người (captain/owner/wakii) trả lời sau tin hỏi
        try:
            text = json.loads(m["payload"]).get("text") or ""
        except (json.JSONDecodeError, TypeError):
            text = ""
        findings.append(
            {
                "kind": "bot_ask",
                "severity": "warn",
                "message": f"#{room}: {text[:160]}",
                "room": room,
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
