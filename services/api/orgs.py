"""Organizations — dự án (B chốt 2026-12-22): repos[] + nhân viên (portal
users) + bots orca + run chính.

Registry chỉ là CẤU HÌNH phân quyền/scope ở portal PG; trạng thái sống
(task/gate/bot) vẫn 100% đọc từ orca. Nhân viên thao tác chỉ task của mình
(``task_owners.created_by``); owner org / admin thấy toàn bộ.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import psycopg
from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.config import get_db_url

router = APIRouter(prefix="/orgs")


def _rows(sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        cols = [d[0] for d in cur.description] if cur.description else []
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def _exec(sql: str, args: tuple[Any, ...] = ()) -> None:
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute(sql, args)


def my_orgs(email: str, is_admin: bool) -> list[dict[str, Any]]:
    if is_admin:
        return _rows("SELECT id, name, run_id, created_by, autonomy_bypass_gate "
                     "FROM organizations ORDER BY created_at")
    return _rows(
        "SELECT o.id, o.name, o.run_id, o.created_by, o.autonomy_bypass_gate FROM organizations o "
        "JOIN org_members m ON m.org_id = o.id WHERE m.email = %s ORDER BY o.created_at",
        (email,),
    )


def mr_spec_line(repo_hint: str) -> str:
    """(tk_00ce88a6da) Dòng MR_TARGET cho spec phase mr — rỗng = default branch remote."""
    rows = _rows("SELECT mr_target_branch FROM repos WHERE name=%s", (repo_hint,))
    target = (rows[0]["mr_target_branch"] if rows else "") or "default branch của remote"
    return f"MR_TARGET: {target}\n"


def org_role(org_id: str, email: str, is_admin: bool) -> str:
    """'owner' | 'member' | '' (không thuộc org). Admin toàn cục coi như owner."""
    if is_admin:
        return "owner"
    rows = _rows(
        "SELECT org_role FROM org_members WHERE org_id=%s AND email=%s", (org_id, email)
    )
    return rows[0]["org_role"] if rows else ""


@router.get("")
async def list_orgs(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    orgs = my_orgs(claims["sub"], claims["role"] == "admin")
    for o in orgs:
        o["members"] = _rows(
            "SELECT email, org_role FROM org_members WHERE org_id=%s ORDER BY email",
            (o["id"],),
        )
        o["repos"] = _rows(
            "SELECT r.id, r.name, r.url, r.path, r.orca_repo_id, r.mr_target_branch FROM org_repos g "
            "JOIN repos r ON r.id = g.repo_id "
            "WHERE g.org_id=%s ORDER BY r.name",
            (o["id"],),
        )
    return {"ts": "", "orgs": orgs}


@router.post("")
async def create_org(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "repos.manage")
    body = await request.json()
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "name bắt buộc")
    org_id = f"org_{uuid.uuid4().hex[:12]}"
    # run chính của org — backlog DAG trong orca (portal terminal là coordinator)
    from services.api.bot_detail import OrcaRpcError, _mutate, _portal_identity

    run_id = ""
    try:
        identity = await _portal_identity()
        res = await _mutate(
            "orchestration.runCreate",
            {"objective": f"Org {name}: backlog điều phối từ portal", "from": identity},
        )
        run_id = (res.get("run") or {}).get("id") or ""
    except (OrcaRpcError, asyncio.TimeoutError):
        run_id = ""  # orca không với tới → org tạo được, run gắn sau
    _exec(
        "INSERT INTO organizations (id, name, run_id, created_by) VALUES (%s,%s,%s,%s)",
        (org_id, name, run_id, claims["sub"]),
    )
    _exec(
        "INSERT INTO org_members (org_id, email, org_role) VALUES (%s,%s,'owner')",
        (org_id, claims["sub"]),
    )
    return {"id": org_id, "name": name, "runId": run_id}


@router.get("/my/tasks")
async def my_tasks(request: Request) -> dict[str, Any]:
    """Task nhân viên đã yêu cầu — status live từ orca, chủ từ portal.

    Route này PHẢI đăng ký trước ``/{org_id}/tasks`` — nếu không 'my' bị nuốt
    vào path param."""
    claims = _require_role(request, "map.read")
    email = claims["sub"]
    is_admin = claims["role"] == "admin"
    sql = (
        "SELECT task_id, org_id, created_by, title FROM task_owners "
        + ("" if is_admin else "WHERE created_by = %s ")
        + "ORDER BY created_at DESC LIMIT 100"
    )
    rows = _rows(sql, () if is_admin else (email,))
    if not rows:
        return {"ts": "", "tasks": []}
    # status live từ orchestration.db read-only
    from services.api.bot_detail import _orchestration_db, _ro_rows

    statuses: dict[str, dict[str, Any]] = {}
    for r in rows:
        live = _ro_rows(
            _orchestration_db(),
            "SELECT status, result FROM tasks WHERE id=%s LIMIT 1",
            (r["task_id"],),
        )
        statuses[r["task_id"]] = live[0] if live else {}
    tasks = []
    for r in rows:
        live = statuses.get(r["task_id"], {})
        tasks.append(
            {
                "taskId": r["task_id"],
                "title": r["title"],
                "orgId": r["org_id"],
                "createdBy": r["created_by"],
                "status": live.get("status") or "unknown",
                "result": live.get("result"),
            }
        )
    return {"ts": "", "tasks": tasks}


@router.get("/{org_id}/tasks")
async def org_tasks(org_id: str, request: Request) -> dict[str, Any]:
    """DAG của org (run chính) — member chỉ thấy task của mình, owner thấy all."""
    claims = _require_role(request, "map.read")
    role = org_role(org_id, claims["sub"], claims["role"] == "admin")
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    rows = _rows("SELECT run_id FROM organizations WHERE id=%s", (org_id,))
    run_id = rows[0]["run_id"] if rows else ""
    if not run_id:
        return {"ts": "", "orgId": org_id, "tasks": []}
    from services.api.bot_detail import (
        OrcaRpcError,
        _fetch_run_tasks,
        _task_assignee_map,
        get_client,
    )

    try:
        live = await _fetch_run_tasks(run_id)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"orca không với tới: {exc}") from exc
    owners = {
        r["task_id"]: r
        for r in _rows(
            "SELECT task_id, created_by, title FROM task_owners WHERE org_id=%s", (org_id,)
        )
    }
    assignee = _task_assignee_map()
    bots: dict[str, Any] = {}
    try:
        res = await get_client().call("agent.list", {}, timeout_s=8)  # naming-ignore: tên method/key RPC của orca
        bots = {a["orcaSessionId"]: a for a in res.get("agents", [])}  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, asyncio.TimeoutError, KeyError):
        pass
    email = claims["sub"]
    is_owner = role == "owner"
    out = []
    for t in live:
        tid = t.get("id") or ""
        owner = owners.get(tid)
        if not is_owner and (owner is None or owner["created_by"] != email):
            continue  # member: chỉ task của mình
        bot_id = assignee.get(tid)
        out.append(
            {
                "taskId": tid,
                "title": t.get("task_title") or t.get("display_name") or (t.get("spec") or "")[:80],
                "status": t.get("status") or "pending",
                "deps": json.loads(t["deps"]) if t.get("deps") else [],
                "botId": bot_id,
                "botName": (bots[bot_id].get("title") or bots[bot_id].get("agent"))  # naming-ignore: tên method/key RPC của orca
                if bot_id in bots
                else None,
                "requestedBy": owner["created_by"] if owner else None,
            }
        )
    order = {"dispatched": 0, "ready": 1, "pending": 2, "blocked": 3, "failed": 4, "completed": 5}
    out.sort(key=lambda t: (order.get(t["status"], 9), t["taskId"] or ""))
    return {"ts": "", "orgId": org_id, "runId": run_id, "tasks": out}


@router.post("/{org_id}/members")
async def add_member(org_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "repos.manage")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được thêm nhân viên")
    body = await request.json()
    email = str(body.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(422, "email bắt buộc")
    role = str(body.get("role") or "member")
    if role not in ("owner", "member"):
        raise HTTPException(422, "role chỉ nhận owner|member")
    _exec(
        "INSERT INTO org_members (org_id, email, org_role) VALUES (%s,%s,%s) "
        "ON CONFLICT (org_id, email) DO UPDATE SET org_role = EXCLUDED.org_role",
        (org_id, email, role),
    )
    return {"ok": True}


@router.post("/{org_id}/repos")
async def add_repo(org_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "repos.manage")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được thêm repo")
    body = await request.json()
    repo_id = str(body.get("repoId") or "").strip()
    orca_repo_id = str(body.get("orcaRepoId") or "").strip()
    if not repo_id and not orca_repo_id:
        raise HTTPException(422, "repoId hoặc orcaRepoId bắt buộc")
    if orca_repo_id:
        # gắn từ checkout orca thật (repo.list) — upsert repos registry kèm path
        from services.api.bot_detail import OrcaRpcError, get_client

        try:
            res = await get_client().call("repo.list", {}, timeout_s=8)
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            raise HTTPException(503, f"orca không với tới: {exc}") from exc
        entry = next(
            (r for r in res.get("repos", []) if r.get("id") == orca_repo_id), None
        )
        if entry is None:
            raise HTTPException(404, "orcaRepoId không tồn tại trong repo.list orca")
        gi = entry.get("gitRemoteIdentity") or {}
        row = _rows(
            "SELECT id FROM repos WHERE orca_repo_id=%s", (orca_repo_id,)
        )
        if row:
            repo_id = row[0]["id"]
            _exec(
                "UPDATE repos SET name=%s, url=%s, path=%s WHERE id=%s",
                (entry.get("displayName") or "", gi.get("remoteUrl") or "",
                 entry.get("path") or "", repo_id),
            )
        else:
            repo_id = f"orca_{orca_repo_id[:12]}"
            _exec(
                "INSERT INTO repos (id, name, url, orca_repo_id, path) "
                "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                (repo_id, entry.get("displayName") or "", gi.get("remoteUrl") or "",
                 orca_repo_id, entry.get("path") or ""),
            )
    _exec(
        "INSERT INTO org_repos (org_id, repo_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
        (org_id, repo_id),
    )
    return {"ok": True, "repoId": repo_id}


@router.delete("/{org_id}")
async def delete_org(org_id: str, request: Request) -> dict[str, Any]:
    """Xoá org — chỉ owner; chặn khi còn ticket đang mở/chạy (việc thật đang tới).

    Orca run + task DAG không xoá từ portal (orca là nguồn sự thật, chỉ đọc)."""
    claims = _require_role(request, "repos.manage")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được xoá org")
    rows = _rows(
        "SELECT id FROM tickets WHERE org_id=%s AND status IN ('open', 'running') LIMIT 1",
        (org_id,),
    )
    if rows:
        raise HTTPException(
            409, "org còn ticket đang mở/chạy — cancel hết rồi mới xoá được org"
        )
    _exec("DELETE FROM gate_decisions WHERE ticket_id IN "
          "(SELECT id FROM tickets WHERE org_id=%s)", (org_id,))
    _exec("DELETE FROM task_owners WHERE org_id=%s", (org_id,))
    _exec("DELETE FROM organizations WHERE id=%s", (org_id,))
    return {"ok": True}


def record_task_owner(task_id: str, org_id: str, email: str, title: str) -> None:
    """Gọi sau khi tạo task orca qua portal — ghi chủ nhân viên."""
    _exec(
        "INSERT INTO task_owners (task_id, org_id, created_by, title) "
        "VALUES (%s,%s,%s,%s) ON CONFLICT (task_id) DO NOTHING",
        (task_id, org_id, email, title),
    )


@router.get("/{org_id}/settings")
async def get_org_settings(org_id: str, request: Request) -> dict[str, Any]:
    """(tk_1c1c1de4ab) night_mode + retention per org — nguồn sự thật cho job
    out-of-process side wakii (purge đọc flag/config từ đây). Member org thấy."""
    claims = _require_role(request, "map.read")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    rows = _rows(
        "SELECT night_mode, retention FROM org_settings WHERE org_id=%s", (org_id,)
    )
    return {
        "orgId": org_id,
        "nightMode": rows[0]["night_mode"] if rows else {},
        "retention": rows[0]["retention"] if rows else {},
    }


@router.get("/{org_id}/bots")
async def list_org_bots(org_id: str, request: Request) -> dict[str, Any]:
    """Bot gắn project (B chốt: bot gắn liền project) — chỉ member org thấy."""
    claims = _require_role(request, "map.read")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    return {
        "bots": _rows(
            "SELECT orca_session_id AS id, title, added_at FROM org_bots "
            "WHERE org_id=%s ORDER BY added_at",
            (org_id,),
        )
    }


@router.post("/{org_id}/bots")
async def add_org_bot(org_id: str, request: Request) -> dict[str, Any]:
    """Gắn bot vào org — botId là orcaSessionId phải tồn tại trong agent.list."""  # naming-ignore: tên RPC của orca
    claims = _require_role(request, "tasks.dispatch")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được gắn bot")
    body = await request.json()
    bot_id = str(body.get("botId") or "").strip()
    if not bot_id:
        raise HTTPException(422, "botId bắt buộc")
    title = str(body.get("title") or "").strip()
    _exec(
        "INSERT INTO org_bots (org_id, orca_session_id, title) VALUES (%s,%s,%s) "
        "ON CONFLICT (org_id, orca_session_id) DO UPDATE SET title=EXCLUDED.title",
        (org_id, bot_id, title),
    )
    return {"ok": True}


@router.delete("/{org_id}/bots/{bot_id}")
async def remove_org_bot(org_id: str, bot_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "tasks.dispatch")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được gỡ bot")
    _exec(
        "DELETE FROM org_bots WHERE org_id=%s AND orca_session_id=%s",
        (org_id, bot_id),
    )
    return {"ok": True}


@router.post("/{org_id}/autonomy")
async def set_org_autonomy(org_id: str, request: Request) -> dict[str, Any]:
    """(tk_36db086ca2) Bật/tắt autonomy_bypass_gate — opt-in, default FALSE.
    BẬT = pending plan-gates của org tự approve portal-side (bỏ chờ người duyệt);
    watchdog vẫn chạy. Chỉ owner org/admin."""
    claims = _require_role(request, "tasks.dispatch")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được đổi autonomy mode")
    body = await request.json()
    enabled = bool(body.get("enabled"))
    _exec(
        "UPDATE organizations SET autonomy_bypass_gate=%s WHERE id=%s",
        (enabled, org_id),
    )
    return {"ok": True, "orgId": org_id, "autonomyBypassGate": enabled}

@router.post("/{org_id}/repos/{repo_id}/mr-target")
async def set_repo_mr_target(org_id: str, repo_id: str, request: Request) -> dict[str, Any]:
    """(tk_00ce88a6da) Đặt branch MR target per repo — rỗng = default branch remote.
    Harness phase mr đọc qua dòng MR_TARGET trong spec. Chỉ owner org/admin."""
    claims = _require_role(request, "repos.manage")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") != "owner":
        raise HTTPException(403, "chỉ owner org được đổi MR target")
    body = await request.json()
    branch = str(body.get("branch") or "").strip()
    row = _rows(
        "SELECT r.id FROM org_repos g JOIN repos r ON r.id = g.repo_id "
        "WHERE g.org_id=%s AND r.id=%s",
        (org_id, repo_id),
    )
    if not row:
        raise HTTPException(404, "repo không thuộc organization này")
    _exec("UPDATE repos SET mr_target_branch=%s WHERE id=%s", (branch, repo_id))
    return {"ok": True, "repoId": repo_id, "mrTargetBranch": branch}
