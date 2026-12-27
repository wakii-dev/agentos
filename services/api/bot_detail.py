"""Bot detail data — tasks, decision gates, chat history — all read live from orca.

Không có bảng portal: tasks/gates qua Unix-socket RPC (``orchestration.taskList`` /
``orchestration.gateList``, bind bằng ``run``), mapping task→bot qua sqlite
read-only của orca (``dispatch_contexts.assignee_orca_session_id``), chat history
qua provider transcript gốc (``~/.claude/projects/<...>/<native-session>.jsonl``).
Mọi path sqlite/file là READ-ONLY của orca, không state riêng của portal.
"""

from __future__ import annotations

import asyncio
import glob
import json
import sqlite3  # guardrail-ignore: đọc db runtime của orca/Wakii
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .auth_routes import _require_role
from .config import (
    get_claude_projects_dir,
    get_orchestration_db_path,
    get_session_domain_db_path,
)
from .orca_rpc import OrcaRpcError, get_client
from .portal_identity import _PORTAL_HANDLE, _portal_identity  # noqa: F401 — re-export

router = APIRouter()

_WAKII_DIRS = [
    Path.home() / "Library" / "Application Support" / "Wakii",
    Path.home() / "Library" / "Application Support" / "wakii",
    Path.home() / "Library" / "Application Support" / "orca",
]


def _orchestration_db() -> Path | None:
    env = get_orchestration_db_path()
    if env:
        return Path(env)
    for d in _WAKII_DIRS:
        p = d / "orchestration.db"
        if p.exists():
            return p
    return None


def _session_domain_db() -> Path | None:
    env = get_session_domain_db_path()
    if env:
        return Path(env)
    for d in _WAKII_DIRS:
        p = d / "agent-session-domain.db"  # naming-ignore: tên file db của orca
        if p.exists():
            return p
    return None


def _claude_projects_dir() -> Path:
    override = get_claude_projects_dir()
    return Path(override) if override else (Path.home() / ".claude" / "projects")


_MIN_TEAM_DB_USER_VERSION = 12  # (tk_48e3955135/F3) migration kit v12 — schema gates mà portal đọc


def _assert_db_user_version(db: Path | None, min_version: int = _MIN_TEAM_DB_USER_VERSION) -> None:
    """Fail-loud khi schema cũ (F3); v0 = kit chưa đánh version → skip có chủ ý."""
    if db is None:
        return
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)  # guardrail-ignore: đọc db runtime của orca/Wakii
    try:
        version = con.execute("PRAGMA user_version").fetchone()[0]
    finally:
        con.close()
    if version and version < min_version:
        raise RuntimeError(f"db {db} PRAGMA user_version={version} < {min_version} — update Wakii/kit rồi thử lại")

def _ro_rows(db: Path | None, sql: str, args: tuple[Any, ...] = (), *,
             min_version: int | None = _MIN_TEAM_DB_USER_VERSION) -> list[dict[str, Any]]:
    """Read-only sqlite query against orca's own db; [] khi file không có.
    min_version=None → bỏ assert (db domain của orca tự quản user_version)."""
    if db is None:
        return []
    if min_version is not None:
        _assert_db_user_version(db, min_version)
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)  # guardrail-ignore: đọc db runtime của orca/Wakii
        try:
            con.row_factory = sqlite3.Row  # guardrail-ignore: đọc db runtime của orca/Wakii
            return [dict(r) for r in con.execute(sql, args).fetchall()]
        finally:
            con.close()
    except sqlite3.Error:  # guardrail-ignore: đọc db runtime của orca/Wakii
        return []


def _team_chat_db() -> Path | None:
    """team-chat.db của Wakii (db sống — room/gates agentos nằm ở đây)."""
    for d in _WAKII_DIRS:
        p = d / "team-chat" / "team-chat.db"
        if p.exists():
            return p
    return None


def _sql_write(db: Path, sql: str, args: tuple[Any, ...]) -> None:
    _assert_db_user_version(db)
    con = sqlite3.connect(db, timeout=5.0)  # guardrail-ignore: đọc db runtime của orca/Wakii
    try:
        con.execute("PRAGMA busy_timeout=5000")
        con.execute(sql, args)
        con.commit()
    finally:
        con.close()


# ── GET /company/gates — mọi gate chờ duyệt, ghép bot ───────────────────────


async def _fetch_run_tasks(run_id: str) -> list[dict[str, Any]]:  # monkeypatch seam
    client = get_client()
    res = await client.call("orchestration.taskList", {"run": run_id, "brief": True}, timeout_s=8)
    return res.get("tasks", [])


def _task_creator_map() -> dict[str, str]:
    """task_id → session id của bot YÊU CẦU (dispatch_contexts.creator_*)."""
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT task_id, creator_orca_session_id, creator_handle FROM dispatch_contexts "
        "WHERE task_id IS NOT NULL ORDER BY rowid DESC",
    )
    m: dict[str, str] = {}
    for r in rows:
        creator = r.get("creator_orca_session_id") or ""
        if not creator and (r.get("creator_handle") or "").startswith("orca_session_id:"):
            creator = r["creator_handle"].removeprefix("orca_session_id:")
        if creator:
            m.setdefault(r["task_id"], creator)
    return m


def _creator_label(
    t: dict[str, Any], creators: dict[str, str], bots_map: dict[str, Any]
) -> str | None:
    """Tên bot đã yêu cầu task — creator session → title từ danh sách bot; không
    có dispatch (coordinator tự tạo) → created_by_terminal_handle rút gọn."""
    task_id = t.get("id") or ""
    creator = creators.get(task_id) or ""
    if not creator:
        h = t.get("created_by_terminal_handle") or ""
        if h.startswith("orca_session_id:"):
            creator = h.removeprefix("orca_session_id:")
        elif h:
            return h[:24]
    if creator and creator in bots_map:
        a = bots_map[creator]
        return a.get("title") or a.get("agent")  # naming-ignore: key payload của orca
    return creator or None


@router.get("/bots/{id}/tasks")
async def bot_tasks(id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT task_id, run_id, status AS dispatch_status, dispatched_at, "
        "completed_at AS dispatch_completed_at, last_failure FROM dispatch_contexts "
        "WHERE assignee_orca_session_id=? ORDER BY rowid DESC LIMIT 50",
        (id,),
    )
    if not rows:
        return {"ts": "", "botId": id, "tasks": []}
    tasks: dict[str, dict[str, Any]] = {}
    for run_id in {r["run_id"] for r in rows}:
        try:
            for t in await _fetch_run_tasks(run_id):
                tasks[t.get("id")] = t | {"runId": run_id}
        except (OrcaRpcError, asyncio.TimeoutError):
            continue
    creators = _task_creator_map()
    bots_by_sid: dict[str, Any] = {}
    try:
        res = await get_client().call("agent.list", {}, timeout_s=8)  # naming-ignore: method RPC của orca
        bots_by_sid = {a["orcaSessionId"]: a for a in res.get("agents", [])}  # naming-ignore: key payload của orca
    except (OrcaRpcError, asyncio.TimeoutError, KeyError):
        pass
    out = []
    for r in rows:
        t = tasks.get(r["task_id"])
        if t is None:
            continue
        deps = json.loads(t["deps"]) if t.get("deps") else []
        out.append(
            {
                "taskId": t.get("id"),
                "title": t.get("task_title") or t.get("display_name") or (t.get("spec") or "")[:80],
                "spec": t.get("spec") or "",
                "status": t.get("status") or "pending",
                "deps": deps,
                # DAG position: deps resolve về title trong cùng run (deps có thể
                # trỏ task của bot khác — portal vẫn đọc được qua taskList run)
                "depTitles": [
                    (
                        tasks[d].get("task_title")
                        or tasks[d].get("display_name")
                        or (tasks[d].get("spec") or "")[:60]
                    )
                    if d in tasks
                    else d
                    for d in deps
                ],
                # ai YÊU CẦU task này (bot coordinator / handle)
                "requestedBy": _creator_label(t, creators, bots_by_sid),
                "result": t.get("result"),
                "dispatchStatus": r["dispatch_status"],
                # timeline vòng đời — mốc từ dispatch_contexts + created_at của orca
                "createdAt": t.get("created_at"),
                "completedAt": t.get("completed_at"),
                "dispatchedAt": r.get("dispatched_at"),
                "runId": t.get("runId"),
            }
        )
    order = {"dispatched": 0, "ready": 1, "pending": 2, "blocked": 3, "failed": 4, "completed": 5}
    out.sort(key=lambda t: (order.get(t["status"], 9), t["taskId"] or ""))
    return {"ts": "", "botId": id, "tasks": out}


# ── GET /company/tasks — DAG toàn công ty (mirror model orca, không tự quản) ─


def _task_assignee_map() -> dict[str, str]:
    """task_id → orcaSessionId của bot nhận (dispatch_contexts, read-only)."""
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT task_id, assignee_orca_session_id FROM dispatch_contexts "
        "WHERE assignee_orca_session_id IS NOT NULL ORDER BY rowid DESC",
    )
    m: dict[str, str] = {}
    for r in rows:
        m.setdefault(r["task_id"], r["assignee_orca_session_id"])
    return m


async def _fetch_company_tasks() -> list[dict[str, Any]]:  # monkeypatch seam
    db = _orchestration_db()
    recent = _ro_rows(db, "SELECT id FROM runs ORDER BY rowid DESC LIMIT 8")
    out: list[dict[str, Any]] = []
    for r in recent:
        try:
            for t in await _fetch_run_tasks(r["id"]):
                status = t.get("status") or "pending"
                if status == "completed":
                    continue  # DAG sống: chỉ việc đang/xẽ chạy
                out.append(t | {"runId": r["id"]})
        except (OrcaRpcError, asyncio.TimeoutError):
            continue
    return out


@router.get("/company/tasks")
async def company_tasks(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    live = await _fetch_company_tasks()
    assignee = _task_assignee_map()
    creators = _task_creator_map()
    bots_by_sid: dict[str, Any] = {}
    try:
        res = await get_client().call("agent.list", {}, timeout_s=8)  # naming-ignore: method RPC của orca
        bots_by_sid = {a["orcaSessionId"]: a for a in res.get("agents", [])}  # naming-ignore: key payload của orca
    except (OrcaRpcError, asyncio.TimeoutError, KeyError):
        pass
    tasks = []
    for t in live:
        bot_id = assignee.get(t.get("id") or "")
        bot_name = None
        if bot_id and bot_id in bots_by_sid:
            bot_name = bots_by_sid[bot_id].get("title") or bots_by_sid[bot_id].get("agent")  # naming-ignore: key payload của orca
        tasks.append(
            {
                "taskId": t.get("id"),
                "title": t.get("task_title") or t.get("display_name") or (t.get("spec") or "")[:80],
                "status": t.get("status") or "pending",
                "deps": json.loads(t["deps"]) if t.get("deps") else [],
                "botId": bot_id,
                "botName": bot_name,
                # ai YÊU CẦU (bot coordinator) — B biết việc do nhân viên nào đề ra
                "requestedBy": _creator_label(t, creators, bots_by_sid),
                "runId": t.get("runId"),
            }
        )
    order = {"dispatched": 0, "ready": 1, "pending": 2, "blocked": 3, "failed": 4}
    tasks.sort(key=lambda t: (order.get(t["status"], 9), t["taskId"] or ""))
    return {"ts": "", "tasks": tasks, "count": len(tasks)}


# ── GET /bots/{id}/chat/history — provider transcript gốc ───────────────────


def _native_session_ids(orca_session_id: str) -> list[str]:
    """providerHandleChain từ session-domain db của orca — mọi native id đã resume."""
    # (P0 fix) session-domain db: orca tự quản user_version — bỏ assert v12
    rows = _ro_rows(_session_domain_db(),
        "SELECT record_json FROM agent_session_records WHERE session_id=? LIMIT 1",  # naming-ignore: tên bảng db của orca
        (orca_session_id,), min_version=None)
    if not rows:
        return []
    try:
        chain = json.loads(rows[0]["record_json"]).get("providerHandleChain") or []
    except (json.JSONDecodeError, TypeError):
        return []
    ids: list[str] = []
    for link in chain:
        sid = ((link.get("handle") or {}).get("sessionId")) or ""
        if sid and sid not in ids:
            ids.append(sid)
    return ids


def _parse_transcript(path: Path, limit: int) -> list[dict[str, Any]]:
    # 1 turn transcript có thể là cả system prompt/context (vài trăm KB) —
    # cắt mỗi tin để panel render nhẹ; đủ đọc ngữ cảnh.
    MAX_MSG_CHARS = 4000
    out: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("type") not in ("user", "assistant"):
                    continue
                if row.get("isMeta"):
                    continue
                msg = row.get("message") or {}
                content = msg.get("content")
                if isinstance(content, list):
                    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                        continue
                    text = "\n".join(
                        b.get("text", "")
                        for b in content
                        if isinstance(b, dict) and b.get("type") == "text"
                    ).strip()
                else:
                    text = str(content or "").strip()
                if len(text) > MAX_MSG_CHARS:
                    text = text[:MAX_MSG_CHARS] + "…[cắt]"
                if not text:
                    continue
                out.append(
                    {
                        "who": "me" if row.get("type") == "user" else "worker",
                        "text": text,
                        "ts": row.get("timestamp"),
                    }
                )
    except OSError:
        return []
    return out[-limit:]


@router.get("/bots/{id}/chat/history")
async def bot_chat_history(id: str, request: Request, limit: int = 100) -> dict[str, Any]:
    _require_role(request, "chat.read")
    native_ids = _native_session_ids(id)
    messages: list[dict[str, Any]] = []
    root = _claude_projects_dir()
    if native_ids and root.exists():
        # Chain theo thứ tự resume: gộp transcript cũ → mới, dedupe theo ts+who+text.
        seen: set[tuple[Any, str, str]] = set()
        merged: list[dict[str, Any]] = []
        for native in native_ids:
            matches = glob.glob(str(root / "*" / f"{native}.jsonl"))
            if not matches:
                continue
            for m in _parse_transcript(Path(matches[0]), limit=1000):
                key = (m.get("ts"), m["who"], m["text"])
                if key in seen:
                    continue
                seen.add(key)
                merged.append(m)
        merged.sort(key=lambda m: m.get("ts") or "")
        messages = merged[-limit:]
    return {"ts": "", "botId": id, "provider": "claude" if messages else None, "messages": messages}


# ── POST /company/gates/{id}/resolve — duyệt gate từ portal ─────────────────
# Envelope mutation orca: khoá idempotency + contract version (server REFUSE
# mutation orchestration thiếu orchestrationContractVersion=1 — probe 2026-12-22).


async def _mutate(method: str, params: dict[str, Any]) -> Any:  # monkeypatch seam
    envelope = {
        "orchestrationRequestId": str(uuid.uuid4()),
        "orchestrationContractVersion": 1,
    }
    return await get_client().call(method, params, envelope_extra=envelope, timeout_s=10)


# _portal_identity tách sang portal_identity.py (500-LOC guardrail)



async def _dispatch_task(
    spec: str,
    title: str | None,
    deps: list[str],
    run_id: str,
    bot_id: str | None = None,
) -> dict[str, Any]:  # monkeypatch seam
    identity = await _portal_identity()
    await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
    params: dict[str, Any] = {"spec": spec, "callerTerminalHandle": identity}
    if title:
        params["taskTitle"] = title
    if deps:
        # server bắt deps là "JSON array of task IDs" (string) — probe 2026-12-22
        params["deps"] = json.dumps(deps)
    res = await _mutate("orchestration.taskCreate", params)
    task = res.get("task") or res
    if bot_id and task.get("id"):
        # giao thẳng cho bot: orchestration.dispatch (to = orca_session_id:*).
        # inject=True đẩy thẳng task prompt vào session — bot DẬY làm ngay
        # (không inject → mail nằm mailbox, bot done không wake — bug 2026-12-22)
        await _mutate(
            "orchestration.dispatch",
            {
                "task": task["id"],
                "run": run_id,
                "to": f"orca_session_id:{bot_id}",
                "from": identity,
                "inject": True,
            },
        )
    return task


@router.post("/company/tasks")
async def create_task(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "tasks.dispatch")
    body = await request.json()
    spec = str(body.get("spec") or "").strip()
    if not spec:
        raise HTTPException(422, "spec bắt buộc")
    title = str(body.get("title") or "").strip() or None
    deps = [str(d) for d in (body.get("deps") or []) if str(d).strip()]
    bot_id = str(body.get("botId") or "").strip() or None
    org_id = str(body.get("orgId") or "").strip()
    if org_id:
        from services.api.orgs import org_role

        if org_role(org_id, claims["sub"], claims["role"] == "admin") == "":
            raise HTTPException(403, "bạn không thuộc organization này")

    run_id = str(body.get("runId") or "").strip()
    if not run_id:
        recent = _ro_rows(_orchestration_db(), "SELECT id FROM runs ORDER BY rowid DESC LIMIT 1")
        if not recent:
            raise HTTPException(409, "không có run nào — orca chưa có việc nào được điều phối")
        run_id = recent[0]["id"]
    if bot_id:
        # chặn giao cho bot không tồn tại — không đụng tới session người khác
        try:
            al = await get_client().call("agent.list", {}, timeout_s=8)  # naming-ignore: tên method/key RPC của orca
            known = {a.get("orcaSessionId") for a in al.get("agents", [])}  # naming-ignore: tên method/key RPC của orca
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            raise HTTPException(502, f"orca không với tới: {exc}") from exc
        if bot_id not in known:
            raise HTTPException(404, "bot không tồn tại trong orca — không giao được")
    try:
        task = await _dispatch_task(spec, title, deps, run_id, bot_id)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        msg = str(exc)
        if "does not coordinate" in msg or "coordinator" in msg:
            raise HTTPException(
                409, f"run do coordinator khác giữ — portal không tự chiếm: {msg}"
            ) from exc
        raise HTTPException(502, f"taskCreate lỗi: {msg}") from exc
    # nhân viên nào yêu cầu → task của người đó (chỉ họ + admin thấy/đụng)
    if task.get("id"):
        from services.api.orgs import record_task_owner

        record_task_owner(task["id"], org_id, claims["sub"], title or spec[:80])
    return {
        "ts": "",
        "task": {
            "taskId": task.get("id"),
            "title": task.get("task_title") or task.get("display_name") or spec[:80],
            "status": task.get("status") or "pending",
            "runId": task.get("run_id") or run_id,
            "botId": bot_id,
            "dispatched": bool(bot_id),
            "createdBy": claims["sub"],
        },
    }
