"""Operations API — live analytics, host/runtime telemetry, self-heal watchdog, and webhooks.

Persists webhook endpoints in PostgreSQL (`portal_webhooks`) and reads live
Orca fleet/task/gate state via `orca_rpc` + read-only `orchestration.db`.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import ipaddress
import json
import logging
import os
import socket
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import (
    OrcaRpcError,
    _mutate,
    _orchestration_db,
    _portal_identity,
    _ro_rows,
)
from services.api.company_gates import _fetch_gates
from services.api.company_live import _fetch_agents_cached, _group_bots
from services.api.harness import _ensure_worktree  # noqa: F401
from services.api.harness_watch import _org_run_id, _ticket, watchdog_findings
from services.api.orgs import _exec, _rows

logger = logging.getLogger("agentos.api.operations")
router = APIRouter()

_START_TIME = time.monotonic()
_ALLOWED_EVENTS = frozenset({
    "task.completed",
    "task.failed",
    "gate.pending",
    "gate.resolved",
    "watchdog.healed",
    "pipeline.all",
})
_BLOCKED_HOSTS = frozenset({
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
})
_DISMISSED_FINDINGS: set[str] = set()
_WEBHOOK_TABLE_READY = False


def _ensure_webhook_table() -> None:
    global _WEBHOOK_TABLE_READY
    if _WEBHOOK_TABLE_READY:
        return
    _exec(
        """
        CREATE TABLE IF NOT EXISTS portal_webhooks (
            id TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            events TEXT NOT NULL DEFAULT '["task.completed"]',
            active BOOLEAN NOT NULL DEFAULT TRUE,
            last_ping TIMESTAMPTZ,
            last_status INTEGER,
            last_error TEXT,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    _WEBHOOK_TABLE_READY = True


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


async def _validate_webhook_url(raw_url: str) -> tuple[bool, str]:
    raw = str(raw_url or "").strip()
    if not raw:
        return False, "Thiếu URL webhook"
    try:
        parsed = urlparse(raw)
    except ValueError:
        return False, "URL webhook không hợp lệ"
    if parsed.scheme not in ("http", "https"):
        return False, "Chỉ cho phép webhook dùng giao thức http:// hoặc https://"
    if not parsed.hostname:
        return False, "URL webhook thiếu tên miền"
    if parsed.username or parsed.password:
        return False, "URL webhook không được chứa thông tin đăng nhập"

    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return False, "Không cho phép webhook trỏ tới địa chỉ nội bộ hoặc metadata"

    try:
        ipaddress.ip_address(host)
        if _is_forbidden_ip(host):
            return False, "Không cho phép địa chỉ IP nội bộ hoặc dải riêng tư"
        return True, parsed.geturl()
    except ValueError:
        pass

    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False, "Không phân giải được tên miền webhook"

    if not infos:
        return False, "Tên miền webhook không trả về địa chỉ IP hợp lệ"
    for info in infos:
        resolved = info[4][0]
        if _is_forbidden_ip(resolved):
            return False, "Tên miền webhook phân giải vào dải mạng nội bộ không được phép"
    return True, parsed.geturl()


def _serialize_webhook(row: dict[str, Any]) -> dict[str, Any]:
    raw_events = row.get("events") or "[]"
    try:
        events = json.loads(raw_events) if isinstance(raw_events, str) else list(raw_events)
    except (TypeError, ValueError):
        events = ["task.completed"]
    last_ping = row.get("last_ping")
    created_at = row.get("created_at")
    return {
        "id": row["id"],
        "url": row["url"],
        "events": events,
        "active": bool(row.get("active", True)),
        "lastPing": last_ping.isoformat() if isinstance(last_ping, dt.datetime) else last_ping,
        "lastStatus": row.get("last_status"),
        "lastError": row.get("last_error"),
        "createdAt": created_at.isoformat() if isinstance(created_at, dt.datetime) else created_at,
    }


async def _deliver_webhook(wh: dict[str, Any], event_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    ok_url, reason_or_url = await _validate_webhook_url(wh["url"])
    now = dt.datetime.now(dt.timezone.utc)
    if not ok_url:
        _exec(
            "UPDATE portal_webhooks SET last_ping=%s, last_status=0, last_error=%s WHERE id=%s",
            (now, reason_or_url, wh["id"]),
        )
        return {"ok": False, "status": 0, "error": reason_or_url}

    body = {
        "event": event_name,
        "timestamp": now.isoformat(),
        "source": "agentos",
        "data": payload,
    }
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=5.0) as client:
            resp = await client.post(
                reason_or_url,
                json=body,
                headers={"X-AgentOS-Event": event_name},
            )
        if 300 <= resp.status_code < 400:
            err_msg = "Từ chối chuyển hướng (redirect) để bảo vệ outbound webhook"
            _exec(
                "UPDATE portal_webhooks SET last_ping=%s, last_status=%s, last_error=%s WHERE id=%s",
                (now, resp.status_code, err_msg, wh["id"]),
            )
            return {"ok": False, "status": resp.status_code, "error": err_msg}
        err_text = None if resp.status_code < 400 else f"HTTP {resp.status_code}"
        _exec(
            "UPDATE portal_webhooks SET last_ping=%s, last_status=%s, last_error=%s WHERE id=%s",
            (now, resp.status_code, err_text, wh["id"]),
        )
        return {"ok": resp.status_code < 400, "status": resp.status_code, "error": err_text}
    except Exception as exc:  # noqa: BLE001
        err_msg = str(exc)[:240]
        _exec(
            "UPDATE portal_webhooks SET last_ping=%s, last_status=0, last_error=%s WHERE id=%s",
            (now, err_msg, wh["id"]),
        )
        return {"ok": False, "status": 0, "error": err_msg}


async def emit_webhook_event(event_name: str, payload: dict[str, Any]) -> None:
    try:
        _ensure_webhook_table()
        rows = _rows("SELECT * FROM portal_webhooks WHERE active = TRUE")
    except Exception:  # noqa: BLE001
        return
    for row in rows:
        wh = _serialize_webhook(row)
        events = set(wh.get("events") or [])
        if "pipeline.all" not in events and event_name not in events:
            continue
        asyncio.create_task(_deliver_webhook(wh, event_name, payload))


def _read_memory_info() -> tuple[int, int]:
    rss_mb = 0
    total_mb = 4096
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    rss_kb = int(line.split()[1])
                    rss_mb = max(1, round(rss_kb / 1024))
                    break
    except OSError:
        pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                    total_mb = max(1, round(total_kb / 1024))
                    break
    except OSError:
        pass
    return rss_mb, total_mb


def _read_orca_tasks() -> list[dict[str, Any]]:
    db = _orchestration_db()
    if db is None:
        return []
    return _ro_rows(
        db,
        "SELECT t.id AS task_id, t.run_id, t.task_title, t.display_name, t.spec, t.status, "
        "(SELECT d.assignee_orca_session_id FROM dispatch_contexts d "
        " WHERE d.task_id = t.id AND d.assignee_orca_session_id IS NOT NULL "
        " ORDER BY d.rowid DESC LIMIT 1) AS bot_id "
        "FROM tasks t ORDER BY t.rowid DESC LIMIT 500",
    )


def _finding_key(f: dict[str, Any]) -> str:
    return f"{f.get('kind', '')}:{f.get('ticketId', '')}:{f.get('taskId', '')}:{f.get('message', '')}"


@router.get("/analytics/summary")
async def analytics_summary(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    source = "db"
    bots: list[dict[str, Any]] = []
    try:
        agents = await _fetch_agents_cached()
        bots = _group_bots(agents)
        source = "orca"
    except (OrcaRpcError, asyncio.TimeoutError, Exception):
        bots = []

    tasks = _read_orca_tasks()
    try:
        gates = await _fetch_gates()
    except Exception:
        gates = []

    gate_by_bot: dict[str, int] = {}
    unassigned_gates = 0
    for g in gates:
        bid = g.get("botId")
        if bid:
            gate_by_bot[bid] = gate_by_bot.get(bid, 0) + 1
        else:
            unassigned_gates += 1

    active_tasks = sum(1 for t in tasks if t.get("status") in ("dispatched", "working"))
    completed_tasks = sum(1 for t in tasks if t.get("status") == "completed")
    failed_tasks = sum(1 for t in tasks if t.get("status") in ("failed", "blocked"))
    cancelled_tasks = sum(1 for t in tasks if t.get("status") == "cancelled")
    queued_tasks = len(tasks) - active_tasks - completed_tasks - failed_tasks - cancelled_tasks
    terminal = completed_tasks + failed_tasks
    success_rate = round((completed_tasks / terminal) * 100) if terminal > 0 else None

    ticket_rows = _rows("SELECT status FROM tickets")
    gate_decision_rows = _rows("SELECT COUNT(*) AS cnt FROM gate_decisions")
    repo_rows = _rows("SELECT COUNT(*) AS cnt FROM repos")
    _ensure_webhook_table()
    webhook_rows = _rows("SELECT COUNT(*) AS cnt FROM portal_webhooks WHERE active = TRUE")
    findings = [f for f in watchdog_findings() if _finding_key(f) not in _DISMISSED_FINDINGS]

    bot_breakdown: list[dict[str, Any]] = []
    for b in bots:
        sids = {b["id"], *(s.get("sessionId") for s in (b.get("sessions") or []) if s.get("sessionId"))}
        bot_tasks = [t for t in tasks if t.get("bot_id") in sids]
        bot_gates = sum(gate_by_bot.get(sid, 0) for sid in sids)
        bot_breakdown.append({
            "id": b["id"],
            "name": b["name"],
            "kind": b.get("kind") or "chat",
            "status": b.get("status") or "idle",
            "repo": b.get("repo") or "",
            "sessionsCount": len(b.get("sessions") or []),
            "activeTasks": sum(1 for t in bot_tasks if t.get("status") in ("dispatched", "working")),
            "queuedTasks": sum(1 for t in bot_tasks if t.get("status") in ("ready", "pending", "waiting")),
            "completedTasks": sum(1 for t in bot_tasks if t.get("status") == "completed"),
            "failedTasks": sum(1 for t in bot_tasks if t.get("status") in ("failed", "blocked")),
            "pendingGates": bot_gates,
        })

    return {
        "ts": int(time.time() * 1000),
        "source": source,
        "fleet": {
            "totalBots": len(bots),
            "working": sum(1 for b in bots if b.get("status") == "working"),
            "waiting": sum(1 for b in bots if b.get("status") == "waiting"),
            "blocked": sum(1 for b in bots if b.get("status") == "blocked"),
            "done": sum(1 for b in bots if b.get("status") == "done"),
            "idle": sum(1 for b in bots if b.get("status") == "idle"),
        },
        "tasks": {
            "total": len(tasks),
            "active": active_tasks,
            "queued": queued_tasks,
            "completed": completed_tasks,
            "failed": failed_tasks,
            "cancelled": cancelled_tasks,
            "successRate": success_rate,
        },
        "gates": {
            "pending": len(gates),
            "resolvedTotal": int(gate_decision_rows[0]["cnt"]) if gate_decision_rows else 0,
            "unassigned": unassigned_gates,
        },
        "tickets": {
            "total": len(ticket_rows),
            "running": sum(1 for r in ticket_rows if r.get("status") == "running"),
            "escalated": sum(1 for r in ticket_rows if r.get("status") == "failed"),
            "done": sum(1 for r in ticket_rows if r.get("status") in ("done", "closed")),
        },
        "findingsCount": len(findings),
        "reposCount": int(repo_rows[0]["cnt"]) if repo_rows else 0,
        "webhooksActive": int(webhook_rows[0]["cnt"]) if webhook_rows else 0,
        "botBreakdown": bot_breakdown,
    }


@router.get("/telemetry")
async def telemetry_snapshot(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    cpus = max(1, os.cpu_count() or 1)
    try:
        load1 = os.getloadavg()[0]
    except OSError:
        load1 = 0.0
    cpu_pct = round(min(100.0, max(0.0, (load1 / cpus) * 100.0)), 1)
    rss_mb, total_mem_mb = _read_memory_info()

    orca_connected = False
    bots: list[dict[str, Any]] = []
    try:
        agents = await _fetch_agents_cached()
        bots = _group_bots(agents)
        orca_connected = True
    except Exception:
        bots = []

    tasks = _read_orca_tasks()
    try:
        gates = await _fetch_gates()
    except Exception:
        gates = []

    return {
        "ts": int(time.time() * 1000),
        "orcaConnected": orca_connected,
        "cpuLoadPct": cpu_pct,
        "memRssMb": rss_mb,
        "totalMemMb": total_mem_mb,
        "uptimeSec": int(time.monotonic() - _START_TIME),
        "workingBots": sum(1 for b in bots if b.get("status") == "working"),
        "waitingBots": sum(1 for b in bots if b.get("status") == "waiting"),
        "blockedBots": sum(1 for b in bots if b.get("status") == "blocked"),
        "totalBots": len(bots),
        "activeTasks": sum(1 for t in tasks if t.get("status") in ("dispatched", "working")),
        "queuedTasks": sum(1 for t in tasks if t.get("status") in ("ready", "pending", "waiting")),
        "completedTasks": sum(1 for t in tasks if t.get("status") == "completed"),
        "pendingGates": len(gates),
    }


@router.post("/watchdog/heal")
async def watchdog_heal(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "teams.manage")
    body = await request.json()
    bot_id = str(body.get("botId") or "").strip()
    requested_task_id = str(body.get("taskId") or "").strip() or None
    if not bot_id:
        raise HTTPException(400, "Thiếu botId cần phục hồi")

    try:
        agents = await _fetch_agents_cached()
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"Orca không phản hồi: {exc}") from exc

    bots = _group_bots(agents)
    matched = next(
        (
            b
            for b in bots
            if b["id"] == bot_id or any(s.get("sessionId") == bot_id for s in (b.get("sessions") or []))
        ),
        None,
    )
    session_ids = [s["sessionId"] for s in ((matched or {}).get("sessions") or []) if s.get("sessionId")]
    sid_set = {bot_id, *session_ids}
    target_sid = session_ids[0] if session_ids else bot_id

    tasks = _read_orca_tasks()
    failed_task = next(
        (t for t in tasks if requested_task_id and t.get("task_id") == requested_task_id),
        None,
    ) or next(
        (
            t
            for t in tasks
            if t.get("bot_id") in sid_set and t.get("status") in ("failed", "blocked")
        ),
        None,
    )

    identity = await _portal_identity()
    if failed_task:
        run_id = failed_task.get("run_id") or ""
        spec = failed_task.get("spec") or failed_task.get("task_title") or "Recover task"
        title = f"[Auto-Heal] {failed_task.get('task_title') or failed_task.get('display_name') or spec}"[:80]
        try:
            if run_id:
                await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
            created = await _mutate(
                "orchestration.taskCreate",
                {
                    "spec": f"Khôi phục và chạy lại task ({failed_task['task_id']}): {spec}",
                    "taskTitle": title,
                    "callerTerminalHandle": identity,
                },
            )
            new_task = created.get("task") or created
            new_id = new_task.get("id")
            if new_id and run_id:
                await _mutate(
                    "orchestration.dispatch",
                    {
                        "task": new_id,
                        "run": run_id,
                        "to": f"orca_session_id:{target_sid}",
                        "from": identity,
                        "inject": True,
                    },
                )
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            raise HTTPException(502, f"Self-heal qua Orca thất bại: {exc}") from exc

        await emit_webhook_event(
            "watchdog.healed",
            {"botId": bot_id, "taskId": new_id, "recoveredFrom": failed_task["task_id"], "actor": claims["sub"]},
        )
        return {
            "ok": True,
            "action": "task_redispatched",
            "botId": bot_id,
            "taskId": new_id,
            "message": f"Đã khởi chạy lại task \"{title}\" qua Orca ({new_id}).",
        }

    gates = await _fetch_gates()
    bot_gates = [g for g in gates if g.get("botId") in sid_set]
    if bot_gates:
        return {
            "ok": True,
            "action": "needs_gate_chat",
            "botId": bot_id,
            "pendingGates": len(bot_gates),
            "message": f"Bot đang chờ con người duyệt {len(bot_gates)} gate — hãy mở phòng chat để duyệt thẻ Cần bạn.",
        }

    try:
        from services.api.chat_orca import _rpc

        receipt = await _rpc(
            "agent.send",
            {
                "id": target_sid,
                "text": "Kiểm tra trạng thái workspace hiện tại và tiếp tục hoàn thành công việc còn dang dở.",
            },
        )
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"Không gửi được tín hiệu phục hồi qua Orca: {exc}") from exc

    await emit_webhook_event("watchdog.healed", {"botId": bot_id, "action": "agent_nudged", "actor": claims["sub"]})
    return {
        "ok": True,
        "action": "agent_nudged",
        "botId": bot_id,
        "receipt": receipt,
        "message": f"Đã gửi tín hiệu phục hồi tới phiên làm việc {target_sid} trên Orca.",
    }


@router.post("/watchdog/findings/resolve")
async def resolve_watchdog_finding(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "teams.manage")
    body = await request.json()
    ticket_id = str(body.get("ticketId") or "").strip() or None
    action = "dismiss" if body.get("action") == "dismiss" else "retry"

    if ticket_id and action == "retry":
        ticket = _ticket(ticket_id)
        if ticket and ticket.get("status") == "failed":
            run_id = _org_run_id(ticket["org_id"])
            identity = await _portal_identity()
            tasks = _read_orca_tasks()
            root = ticket.get("root_task_id") or ""
            failed_phases = [
                t for t in tasks if t.get("status") == "failed" and (not root or t.get("run_id") == run_id)
            ]
            if failed_phases:
                await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
                bot_id = ticket.get("bot_id") or ""
                for t in failed_phases[:5]:
                    await _mutate(
                        "orchestration.taskUpdate",
                        {"id": t["task_id"], "status": "ready", "callerTerminalHandle": identity},
                    )
                    if bot_id:
                        await _mutate(
                            "orchestration.dispatch",
                            {
                                "task": t["task_id"],
                                "run": run_id,
                                "to": f"orca_session_id:{bot_id}",
                                "from": identity,
                                "inject": True,
                            },
                        )
                _exec("UPDATE tickets SET status='running' WHERE id=%s", (ticket_id,))

    _DISMISSED_FINDINGS.add(
        _finding_key({
            "kind": body.get("kind") or "",
            "ticketId": ticket_id or "",
            "taskId": body.get("taskId") or "",
            "message": body.get("message") or "",
        })
    )
    remaining = [f for f in watchdog_findings() if _finding_key(f) not in _DISMISSED_FINDINGS]
    await emit_webhook_event("watchdog.healed", {"ticketId": ticket_id, "action": action, "actor": claims["sub"]})
    return {
        "ok": True,
        "action": action,
        "message": f"Đã xử lý cảnh báo cho ticket {ticket_id}." if ticket_id else "Đã xác nhận xử lý cảnh báo watchdog.",
        "findings": remaining,
    }


@router.get("/webhooks")
async def list_webhooks(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    _ensure_webhook_table()
    rows = _rows("SELECT * FROM portal_webhooks ORDER BY created_at DESC")
    return {"webhooks": [_serialize_webhook(r) for r in rows]}


@router.post("/webhooks", status_code=201)
async def create_webhook(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "teams.manage")
    _ensure_webhook_table()
    body = await request.json()
    ok_url, reason_or_url = await _validate_webhook_url(str(body.get("url") or ""))
    if not ok_url:
        raise HTTPException(400, reason_or_url)

    raw_events = body.get("events")
    if isinstance(raw_events, list):
        events = [str(ev) for ev in raw_events if str(ev) in _ALLOWED_EVENTS]
    elif isinstance(body.get("event"), str) and body["event"] in _ALLOWED_EVENTS:
        events = [body["event"]]
    else:
        events = ["task.completed"]
    if not events:
        events = ["task.completed"]

    wh_id = f"wh_{uuid.uuid4().hex[:8]}"
    active = body.get("active", True) is not False
    _exec(
        "INSERT INTO portal_webhooks (id, url, events, active, created_by) VALUES (%s, %s, %s, %s, %s)",
        (wh_id, reason_or_url, json.dumps(events), active, claims["sub"]),
    )
    rows = _rows("SELECT * FROM portal_webhooks WHERE id=%s", (wh_id,))
    return {"webhook": _serialize_webhook(rows[0])}


@router.patch("/webhooks/{webhook_id}")
async def update_webhook(webhook_id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "teams.manage")
    _ensure_webhook_table()
    rows = _rows("SELECT * FROM portal_webhooks WHERE id=%s", (webhook_id,))
    if not rows:
        raise HTTPException(404, "Không tìm thấy webhook")
    current = _serialize_webhook(rows[0])
    body = await request.json()

    next_url = current["url"]
    if isinstance(body.get("url"), str):
        ok_url, reason_or_url = await _validate_webhook_url(body["url"])
        if not ok_url:
            raise HTTPException(400, reason_or_url)
        next_url = reason_or_url

    next_active = body["active"] if isinstance(body.get("active"), bool) else current["active"]
    next_events = current["events"]
    if isinstance(body.get("events"), list):
        cleaned = [str(ev) for ev in body["events"] if str(ev) in _ALLOWED_EVENTS]
        if cleaned:
            next_events = cleaned

    _exec(
        "UPDATE portal_webhooks SET url=%s, active=%s, events=%s WHERE id=%s",
        (next_url, next_active, json.dumps(next_events), webhook_id),
    )
    updated = _rows("SELECT * FROM portal_webhooks WHERE id=%s", (webhook_id,))
    return {"webhook": _serialize_webhook(updated[0])}


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "teams.manage")
    _ensure_webhook_table()
    rows = _rows("SELECT id FROM portal_webhooks WHERE id=%s", (webhook_id,))
    if not rows:
        raise HTTPException(404, "Không tìm thấy webhook")
    _exec("DELETE FROM portal_webhooks WHERE id=%s", (webhook_id,))
    return {"ok": True}


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "teams.manage")
    _ensure_webhook_table()
    rows = _rows("SELECT * FROM portal_webhooks WHERE id=%s", (webhook_id,))
    if not rows:
        raise HTTPException(404, "Không tìm thấy webhook")
    wh = _serialize_webhook(rows[0])
    result = await _deliver_webhook(wh, "webhook.test", {"test": True})
    refreshed = _serialize_webhook(_rows("SELECT * FROM portal_webhooks WHERE id=%s", (webhook_id,))[0])
    if not result["ok"]:
        raise HTTPException(
            502,
            detail=result.get("error") or f"Webhook trả về HTTP {result.get('status')}",
        )
    return {"ok": True, "status": result["status"], "webhook": refreshed}
