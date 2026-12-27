"""P0-DUALDB (tk_f6c40aaa35) — read-model 1 chiều: mapper DUY NHẤT trạng thái
seat/ticket/stall từ orchestration.db (nguồn sự thật DAG — luật 1).

team-chat.db KHÔNG được dùng để derive trạng thái (chỉ messages). FE render
từ response của mapper này; state không derive từ DAG = vi phạm luật 1
(assert conformance chặn)."""
from __future__ import annotations

import time
from typing import Any

from services.api.bot_detail import _orchestration_db, _ro_rows
from services.api.harness_watch import _rows

STALL_SLA_MIN = 120  # plan gate half-SLA (khớp _GATE_HALF_SLA_MIN plan)


def _seats_from_dag(org_id: str, bot_sessions: dict[str, str], now_ms: int) -> list[dict[str, Any]]:
    """Seat state derive từ dispatch_contexts (DAG) — không từ chat activity.
    Mapping session→bot qua org_bots; thiếu mapping → status 'unknown'."""
    orch = _orchestration_db()
    if orch is None:
        return []
    cutoff_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now_ms / 1000 - STALL_SLA_MIN * 60))
    sql_dc = ("SELECT assignee_orca_session_id AS sid, status, dispatched_at, task_id "
              "FROM dispatch_contexts WHERE status='dispatched' AND "
              "dispatched_at >= ? ORDER BY dispatched_at DESC")
    sql_dc_old = ("SELECT assignee_orca_session_id AS sid, status, dispatched_at, task_id "
                  "FROM dispatch_contexts WHERE status='dispatched' AND "
                  "dispatched_at < ? ORDER BY dispatched_at DESC")
    rows = _ro_rows(orch, sql_dc, (cutoff_iso,)) + _ro_rows(orch, sql_dc_old, (cutoff_iso,))
    seen: set[str] = set()
    seats: list[dict[str, Any]] = []
    for r in rows:
        sid = r["sid"] or ""
        if not sid or sid in seen:
            continue
        seen.add(sid)
        stale = bool(r["dispatched_at"] and r["dispatched_at"] < cutoff_iso)
        seats.append({
            "session": sid,
            "bot": bot_sessions.get(sid, ""),
            "status": "stall" if stale else "working",
            "taskId": r["task_id"],
            "dispatchedAt": r["dispatched_at"],
        })
    return seats


def _ticket_phases_from_dag(run_id: str) -> dict[str, list[dict[str, Any]]]:
    """Phase hiện tại per ticket từ tasks (family của root TICKET tk_*)."""
    orch = _orchestration_db()
    if orch is None:
        return {}
    tasks = _ro_rows(orch, (
        "SELECT id, parent_id, task_title, status, completed_at FROM tasks "
        "WHERE run_id=? AND status IN ('ready','dispatched','pending','completed') "
        "ORDER BY created_at"), (run_id,))
    by_parent: dict[str, list[dict[str, Any]]] = {}
    titles: dict[str, str] = {}
    for t in tasks:
        titles[t["id"]] = t["task_title"] or ""
        by_parent.setdefault(t["parent_id"] or "", []).append(t)
    phases: dict[str, list[dict[str, Any]]] = {}
    for t in tasks:
        tid = t["id"]
        title = titles.get(tid, "")
        if not title.startswith("TICKET tk_"):
            continue  # root ticket
        ticket_id = title.split(":", 1)[0].replace("TICKET", "").strip()
        fam = by_parent.get(tid, [])
        current = []
        for x in fam:
            phase_title = titles.get(x["id"], "")
            phase_key = phase_title.split("/", 1)[1].split(" ")[0] if "/" in phase_title else "?"
            current.append({"phase": phase_key, "status": x["status"], "taskId": x["id"]})
        phases[ticket_id] = current
    return phases


def org_dag_view(org_id: str, run_id: str) -> dict[str, Any]:
    """Mapper duy nhất cho FE render trạng thái — nguồn orchestration.db."""
    now_ms = int(time.time() * 1000)
    bots = _rows("SELECT orca_session_id, title FROM org_bots WHERE org_id=%s", (org_id,))
    bot_sessions = {b["orca_session_id"]: b["title"] for b in bots}
    return {
        "orgId": org_id,
        "generatedAt": now_ms,
        "seats": _seats_from_dag(org_id, bot_sessions, now_ms),
        "ticketPhases": _ticket_phases_from_dag(run_id),
    }
