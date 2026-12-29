"""Bản đồ công ty LIVE qua RPC orca server (Phase 4 — B: KHÔNG đọc DB file).

Nguồn duy nhất = runtime RPC ``agent.list`` qua facade ``orca_rpc`` (Unix socket,  # naming-ignore: tên method/key RPC của orca
app orca đang mở). Mỗi agent = 1 bot thật với ``state`` VERBATIM của orca  # naming-ignore: tên method/key RPC của orca
(working/done/…); group theo ``repo`` (mỗi repo = 1 đảo, nhiều bot).
KHÔNG lưu gì xuống DB platform — đọc live mỗi request. RPC hỏng → 503
(FE fallback repos PG (idle) → mock, không sập trang).
"""
from __future__ import annotations

import time
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import wakii_dirs
from services.api.orca_rpc import OrcaRpcError, get_client

router = APIRouter()

# state orca VERBATIM hợp lệ trên map; còn lại (mở rộng tương lai) → idle
_KNOWN_STATES = {"working", "blocked", "waiting", "done"}


# ── Worklog ngày (B 2026-12-22): khối lượng việc mỗi bot trong NGÀY để đánh
# giá size bubble. Portal TỰ QUAN SÁT (không đụng DB orca — luật B): đếm
# chuyển trạng thái giữa các lần poll + tin gửi/nhận qua portal. In-memory,
# reset theo ngày. ──
_worklog: dict[str, dict[str, Any]] = {}


def _today() -> str:
    return date.today().isoformat()


def _entry(bot_id: str) -> dict[str, Any]:
    e = _worklog.get(bot_id)
    if e is None or e["date"] != _today():
        e = {"date": _today(), "changes": 0, "chats": 0, "replies": 0,
             "last_status": None, "last_reply": None}
        _worklog[bot_id] = e
    return e


def track_chat(bot_id: str, field: str) -> None:
    """chat_orca gọi: field 'chats' (gửi) | 'replies' (phản hồi mới)."""
    if field in ("chats", "replies"):
        _entry(bot_id)[field] += 1


def reset_worklog() -> None:
    _worklog.clear()


# (tk churn 26/12) TTL cache 30s — FE poll 3s /api/company/live trước đây spawn
# 1 helper orca RPC mỗi request → 40+ helper sống, load 180. Cache giữ poll rẻ,
# đêm data stale ≤30s chấp nhận cho bản đồ bubble.
_LIVE_TTL_S = 30.0
_live_cache: tuple[float, list[dict[str, Any]]] | None = None


async def _fetch_agents_cached() -> list[dict[str, Any]]:  # naming-ignore: tên method/key RPC của orca
    global _live_cache
    import time

    now = time.monotonic()
    if _live_cache and now - _live_cache[0] < _LIVE_TTL_S:
        return _live_cache[1]
    agents = await _fetch_agents()  # naming-ignore: tên method/key RPC của orca
    _live_cache = (now, agents)  # naming-ignore: tên method/key RPC của orca
    return agents  # naming-ignore: tên method/key RPC của orca


async def _fetch_agents() -> list[dict[str, Any]]:  # naming-ignore: tên method/key RPC của orca
    """1 cửa RPC — fake trong test bằng monkeypatch hàm này."""
    result = await get_client().call("agent.list", {})  # naming-ignore: tên method/key RPC của orca
    agents = result.get("agents") if isinstance(result, dict) else None  # naming-ignore: tên method/key RPC của orca
    if not isinstance(agents, list):  # naming-ignore: tên method/key RPC của orca
        raise OrcaRpcError("agent.list trả shape lạ")  # naming-ignore: tên method/key RPC của orca
    return agents  # naming-ignore: tên method/key RPC của orca


def _known_sessions() -> set[str] | None:
    """Session ids còn record trong agent-session-domain.db; None = không đọc được.  # naming-ignore: tên method/key RPC của orca

    Session bị xoá ("Phiên làm việc") vẫn còn trong RAM của runtime một lúc —
    cross-check để portal không vẽ zombie bubble."""
    import sqlite3  # guardrail-ignore: đọc db runtime của orca/Wakii

    for d in wakii_dirs():
        p = d / "agent-session-domain.db"  # naming-ignore: tên method/key RPC của orca
        if p.exists():
            try:
                con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=2.0)  # guardrail-ignore: đọc db runtime của orca/Wakii
                try:
                    return {r[0] for r in con.execute("SELECT session_id FROM agent_session_records")}  # naming-ignore: tên method/key RPC của orca
                finally:
                    con.close()
            except sqlite3.Error:  # guardrail-ignore: đọc db runtime của orca/Wakii
                return None
    return None


def _group_bots(agents: list[dict[str, Any]], known: set[str] | None = None) -> list[dict[str, Any]]:  # naming-ignore: tên method/key RPC của orca
    """(tk_a28434b2eb) 1 BOT = 1 QUẢ CẦU — group session theo định danh bot
    (runtime), bên trong là bóng session (sessions[] với
    sessionId/status/updatedAt/repo). Bot
    status tổng: working nếu ≥1 session working, else ưu tiên
    blocked > waiting > done > idle. CHỈ SHOW BOT NHẮN ĐƯỢC (B 2026-12-22):
    terminal không nhận agent.send  # naming-ignore: tên method/key RPC của orca
    theo ID → không vẽ."""
    chat_agents = [a for a in agents if a.get("kind") in (None, "chat")]  # naming-ignore: tên method/key RPC của orca
    if known is not None:
        # session đã xoá record (B xoá "Phiên làm việc") nhưng runtime còn giữ
        # trong RAM → zombie, không vẽ
        chat_agents = [a for a in chat_agents if a.get("orcaSessionId") in known]  # naming-ignore: tên method/key RPC của orca
    groups: dict[str, dict[str, Any]] = {}
    for a in sorted(chat_agents, key=lambda x: x.get("updatedAt") or 0, reverse=True):  # naming-ignore: tên method/key RPC của orca
        state = str(a.get("state") or "")
        status = state if state in _KNOWN_STATES else "idle"
        bot_name = str(a.get("title") or a.get("agent") or "bot")  # naming-ignore: tên method/key RPC của orca
        g = groups.setdefault(bot_name, {
            "id": bot_name,
            "name": bot_name,
            "kind": "chat",
            "since": a.get("updatedAt"),
            "sessions": [],
        })
        g["sessions"].append({
            "sessionId": a.get("orcaSessionId"),  # naming-ignore: tên method/key RPC của orca
            "status": status,
            "updatedAt": a.get("updatedAt"),
            "repo": a.get("repo") or a.get("workspace") or "",  # naming-ignore: tên method/key RPC của orca
        })
    priority = ("blocked", "waiting", "done", "idle")
    for g in groups.values():
        st = [x["status"] for x in g["sessions"]]
        g["status"] = "working" if "working" in st else next(
            (p for p in priority if p in st), "idle")
        g["repo"] = g["sessions"][0]["repo"]  # nhãn phụ bubble (session mới nhất)
    return list(groups.values())


def _task_counts_by_session() -> dict[str, dict[str, Any]]:
    """Đếm task active/queued/completed và activeTask per orcaSessionId từ orchestration.db (read-only)."""
    from services.api.bot_detail import _orchestration_db, _ro_rows

    orch = _orchestration_db()
    if orch is None:
        return {}
    rows = _ro_rows(
        orch,
        "SELECT d.assignee_orca_session_id AS sid, t.id AS task_id, "
        "t.task_title AS title, t.status AS status "
        "FROM dispatch_contexts d "
        "JOIN tasks t ON t.id = d.task_id "
        "WHERE d.assignee_orca_session_id IS NOT NULL "
        "AND d.rowid IN (SELECT MAX(rowid) FROM dispatch_contexts WHERE task_id IS NOT NULL GROUP BY task_id) "
        "ORDER BY t.rowid DESC",
    )
    counts: dict[str, dict[str, Any]] = {}
    for r in rows:
        sid = str(r.get("sid") or "")
        if not sid:
            continue
        c = counts.setdefault(sid, {"active": 0, "queued": 0, "completed": 0, "activeTask": None})
        st = str(r.get("status") or "")
        if st in ("dispatched", "working"):
            c["active"] += 1
            if c["activeTask"] is None:
                c["activeTask"] = {
                    "taskId": str(r.get("task_id") or ""),
                    "title": str(r.get("title") or ""),
                    "status": st,
                }
        elif st == "completed":
            c["completed"] += 1
        elif st in ("ready", "pending", "blocked", "waiting"):
            c["queued"] += 1
    return counts


@router.get("/company/live")
async def company_live(request: Request):
    _require_role(request, "map.read")
    try:
        agents = await _fetch_agents_cached()  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, RuntimeError) as exc:
        raise HTTPException(503, f"orca server không với tới: {exc}") from exc
    bots = _group_bots(agents, _known_sessions())  # naming-ignore: tên method/key RPC của orca
    # (P0-DUALDB) trạng thái bubble derive từ DAG (dag_view) — không từ chat activity
    try:
        from services.api.dag_view import org_dag_view
        from services.api.harness_watch import _rows

        org_row = _rows("SELECT id, run_id FROM organizations LIMIT 1")
        org_id = org_row[0]["id"] if org_row else ""
        if org_id:
            view = org_dag_view(org_id, org_row[0]["run_id"] or "")
            seat_by_bot = {s["bot"]: s["status"] for s in view["seats"] if s.get("bot")}
            for b in bots:
                st = seat_by_bot.get(b.get("id") or "")
                if st:
                    b["status"] = st
    except Exception:  # noqa: BLE001 — dag_view fail → giữ snapshot hiện có, không phá map
        pass
    # (tk_bbeaaeb3c6) số nhân viên gắn mỗi bot (registry PG — fail-soft 0)
    try:
        from services.api.employee_sessions_store import count_by_bot  # noqa: PLC0415

        emp_by_bot = count_by_bot()
    except Exception:  # noqa: BLE001 — registry chưa migrate → bỏ qua
        emp_by_bot = {}
    try:
        tc_by_sid = _task_counts_by_session()
    except Exception:  # noqa: BLE001 — db orca thiếu/khác version → bỏ qua
        tc_by_sid = {}
    for b2 in bots:
        b2["employees"] = emp_by_bot.get(b2["id"], 0)
    for b in bots:
        # worklog per-SESSION giữ nguyên (track_chat theo session id); bot work
        # = TỔNG các session bên trong
        changes = chats = replies = 0
        active_c = queued_c = completed_c = 0
        active_task = None
        for sess in b["sessions"]:
            sid = str(sess["sessionId"])
            e = _entry(sid)
            if e["last_status"] is not None and sess["status"] != e["last_status"]:
                e["changes"] += 1
            e["last_status"] = sess["status"]
            changes += e["changes"]
            chats += e["chats"]
            replies += e["replies"]
            sc = tc_by_sid.get(sid)
            if sc:
                active_c += sc["active"]
                queued_c += sc["queued"]
                completed_c += sc["completed"]
                if active_task is None and sc.get("activeTask"):
                    active_task = sc["activeTask"]
        b["work"] = {"changes": changes, "chats": chats, "replies": replies}
        if active_c or queued_c or completed_c:
            b["taskCounts"] = {"active": active_c, "queued": queued_c, "completed": completed_c}
        if active_task:
            b["activeTask"] = active_task
    return {"ts": int(time.time() * 1000), "source": "orca", "bots": bots}
