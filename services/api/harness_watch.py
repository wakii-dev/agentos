"""HARNESS-DATA — template phase, hội tụ trạng thái + auto-advance, watchdog,
audit (single-spine: Harness DAG + Neon, no team-chat)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from services.api.bot_detail import (
    OrcaRpcError,
    _mutate,
    _orchestration_db,
    _portal_identity,
    _ro_rows,
)
from services.api.harness_invariants import (
    _checkpoint_waiting_findings,  # noqa: F401
    work_done_ticket_open,
)
import services.api.harness_invariants as _inv_mod  # noqa: PLC0415
from services.api.harness_cleanup import maybe_daily as cleanup_daily
from services.api.config_tunables import tick_interval_s
from services.api.tick_cache import fetch_run_tasks_cached
from services.api import night_mode as nm, retention
from services.api.orgs import _exec, _rows
from services.api.portal_events import post_event
from services.api.rai_mcp import PHASE_TO_TOUCHPOINT, fetch_rai_guidance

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

_inv_mod._repos_of = _ticket_repos  # seam repos cho INV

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

async def _reconcile_one(t: dict[str, Any]) -> list[dict]:
    """(L1.3) reconcile 1 shell ticket — delegate harness_expand (RPC async)."""
    from services.api.harness_expand import reconcile_shell_tickets  # noqa: PLC0415
    return await reconcile_shell_tickets([t])

async def _sync_ticket_statuses() -> None:
    """Hội tụ + TỰ ADVANCE + retention/cleanup daily — lỗi chỉ log."""
    await retention.flag_old_rows()  # lỗi → advance_tick_once broad catch
    tickets = _rows("SELECT id, org_id, route, title, root_task_id, bot_id FROM tickets "
                    "WHERE status='running' ORDER BY priority ASC, created_at ASC")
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
                tasks_cache[run_id] = await fetch_run_tasks_cached(run_id)
            except (OrcaRpcError, asyncio.TimeoutError):
                tasks_cache[run_id] = []
        family = [
            x for x in tasks_cache[run_id]
            if x.get("parent_id") == root and x.get("id") != root
        ]
        if not family:
            # (tk_e2ce960988/L1.3) shell ticket — reconcile phases thiếu
            try:
                repaired = await _reconcile_one(t)
                if repaired:
                    continue  # tick sau đối chiếu lại DAG mới
            except Exception:  # noqa: BLE001 — orca giật, tick sau thử lại
                pass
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
            if kind_by_key.get(k) == "checkpoint":  # (D2 review) phase thường chạy 24/7
                await nm.checkpoint_queued_night(t)  # đêm: mark night_queued + event
                continue  # gate người thật — checkpoint không giao bot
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
            if k in PHASE_TO_TOUCHPOINT:
                # Fail-safe RAI guidance enrichment before dispatching build/verify phase
                await fetch_rai_guidance(
                    t["org_id"], t["id"], k, t.get("title") or "", actor="harness-watch"
                )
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
    """1 nhịp tick: hội tụ + advance + cleanup daily — lỗi chỉ log."""
    try:
        await _sync_ticket_statuses()
        await cleanup_daily()
    except Exception as exc:  # noqa: BLE001 — lỗi chỉ log
        logger.warning("advance tick lỗi (tick sau thử lại): %s", exc)

async def advance_tick_loop(interval_s: float | None = None) -> None:
    """Server-side tick — phase kế tự dispatch không cần portal mở (loop sống trong api process)."""
    while True:
        await asyncio.sleep(interval_s if interval_s is not None else tick_interval_s())
        await advance_tick_once()

def watchdog_findings() -> list[dict[str, Any]]:
    """Lưới an toàn cuối: assert invariant trên DAG + Neon (single-spine)."""
    findings: list[dict[str, Any]] = []
    tickets = _rows(
        "SELECT id, org_id, route, title, status, worktree_id, root_task_id FROM tickets "
        "WHERE status IN ('running', 'open')"
    )
    if not tickets:
        return findings
    live = _ro_rows(
        _orchestration_db(),
        "SELECT t.id, t.status, t.task_title, d.dispatched_at FROM tasks t "
        "LEFT JOIN dispatch_contexts d ON d.task_id = t.id "
        "WHERE t.status IN ('ready', 'dispatched')",
    )
    dispatched_ids = {r["id"] for r in live}
    inflight: dict[tuple[str, str], int] = {}
    findings.extend(_checkpoint_waiting_findings(tickets, live, PHASE_TEMPLATES))
    findings.extend(work_done_ticket_open(tickets))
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
    # INV 6: ticket trùng title trong DAG active — double-book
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

def record_gate_decision(gate_id: str, ticket_id: str, email: str, action: str, note: str) -> None:
    """AUDIT — mọi quyết định HITL ghi vết (kèm `confirmed_by` = người thật)."""
    _exec(
        "INSERT INTO gate_decisions (gate_id, ticket_id, decided_by, action, note) "
        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (gate_id) DO UPDATE "
        "SET decided_by=EXCLUDED.decided_by, action=EXCLUDED.action, note=EXCLUDED.note",
        (gate_id, ticket_id, email, action, note),
    )
