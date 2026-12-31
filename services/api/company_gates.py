"""Company gates — feed "Cần bạn" + resolve (orchestration decision gates).
Tách khỏi bot_detail cho đúng 500-LOC guardrail."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import (
    OrcaRpcError,
    _mutate,
    _orchestration_db,
    _ro_rows,
    get_client,
)
_GATES_CACHE: tuple | None = None

router = APIRouter()


async def _fetch_gates() -> list[dict[str, Any]]:  # monkeypatch seam for tests
    db = _orchestration_db()
    run_rows = _ro_rows(
        db,
        "SELECT DISTINCT run_id FROM decision_gates WHERE status='pending' LIMIT 20",
    )
    runs = [r["run_id"] for r in run_rows]
    if not runs:  # sqlite trống/mất → probe vài run mới nhất
        recent = _ro_rows(db, "SELECT id FROM runs ORDER BY rowid DESC LIMIT 8")
        runs = [r["id"] for r in recent]
    client = get_client()
    gates: list[dict[str, Any]] = []
    for run_id in runs:
        try:
            res = await client.call("orchestration.gateList", {"run": run_id}, timeout_s=8)
        except (OrcaRpcError, asyncio.TimeoutError):
            continue
        for g in res.get("gates", []):
            if g.get("status") != "pending":
                continue
            gates.append(
                {
                    "gateId": g.get("id"),
                    "runId": run_id,
                    "taskId": g.get("task_id") or g.get("taskId"),
                    "question": g.get("question") or "",
                    "options": json.loads(g["options"]) if g.get("options") else [],
                    "createdAt": g.get("created_at") or g.get("createdAt"),
                    "priority": g.get("priority"),
                }
            )
    return gates


@router.get("/company/gates")
async def company_gates(request: Request, run: str | None = None) -> dict[str, Any]:
    _require_role(request, "map.read")
    gates = await _fetch_gates()
    if run:
        gates = [g for g in gates if g["runId"] == run]
    gate_by_task = {g["taskId"]: g for g in gates if g["taskId"]}
    for task_id, g in gate_by_task.items():
        rows = _ro_rows(
            _orchestration_db(),
            "SELECT assignee_orca_session_id FROM dispatch_contexts "
            "WHERE task_id=? AND assignee_orca_session_id IS NOT NULL LIMIT 1",
            (task_id,),
        )
        if rows:
            g["botId"] = rows[0]["assignee_orca_session_id"]
        else:
            g["botId"] = None
    # botName từ agent.list (naming-ignore: tên method/key RPC của orca)
    client = get_client()
    agents: dict[str, Any] = {}  # naming-ignore: tên method/key RPC của orca
    try:
        res = await client.call("agent.list", {}, timeout_s=8)  # naming-ignore: tên method/key RPC của orca
        agents = {a["orcaSessionId"]: a for a in res.get("agents", [])}  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, asyncio.TimeoutError, KeyError):
        pass
    for g in gates:
        a = agents.get(g.get("botId") or "")  # naming-ignore: tên method/key RPC của orca
        g["botName"] = (a.get("title") or a.get("agent")) if a else None  # naming-ignore: tên method/key RPC của orca
    gates.sort(
        key=lambda g: g["createdAt"] if isinstance(g.get("createdAt"), (int, float)) else 0,
        reverse=True,
    )
    # (P0 churn 27/12) TTL cache 5s — poll FE không query sqlite mỗi lần
    global _GATES_CACHE
    import time as _t

    now = _t.monotonic()
    if _GATES_CACHE and now - _GATES_CACHE[0] < 5.0:
        return _GATES_CACHE[1]
    result = {"ts": "", "gates": gates, "count": len(gates)}
    _GATES_CACHE = (now, result)
    return result


# ── GET /bots/{id}/tasks — tasks của 1 bot ──────────────────────────────────


def _coordinator_handle(run_id: str) -> str | None:
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT terminal_handle FROM run_coordinator_handles "
        "WHERE run_id=? ORDER BY first_bound_at DESC LIMIT 1",
        (run_id,),
    )
    return rows[0]["terminal_handle"] if rows else None


async def _resolve_direct(handle: str, gate_id: str, resolution: str, run_id: str) -> None:
    await _mutate(
        "orchestration.gateResolve",
        {"id": gate_id, "resolution": resolution, "from": handle, "run": run_id},
    )


async def _relay_via_chat(
    session_id: str, gate_id: str, question: str, resolution: str, note: str = ""
) -> None:
    """Coordinator là chat session — orca cấm nêu tên chat từ bên ngoài; duyệt
    hộ bằng cách nhắn chính bot đó chạy gate-resolve (chat.send đã verify sống)."""
    note_line = f"note: {note}\n" if note else ""
    text = (
        f"[GATE] Duyệt hộ gate từ portal.\n"
        f"gate: {gate_id}\n"
        f"question: {question}\n"
        f"resolution: {resolution}\n"
        f"{note_line}"
        f"Chạy: orchestration gate-resolve --id {gate_id} --resolution {resolution}"
    )
    await _mutate("agent.send", {"id": session_id, "text": text})  # naming-ignore: tên method/key RPC của orca


@router.post("/company/gates/{gate_id}/resolve")
async def resolve_gate(gate_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "gate.approve")
    body = await request.json()
    resolution = str(body.get("resolution") or "").strip()
    note = str(body.get("note") or "").strip()
    if not resolution:
        raise HTTPException(422, "resolution bắt buộc")

    rows = _ro_rows(
        _orchestration_db(),
        "SELECT run_id, task_id, question FROM decision_gates WHERE id=? LIMIT 1",
        (gate_id,),
    )
    if not rows:
        raise HTTPException(404, "gate không tồn tại (orchestration.db)")
    run_id = rows[0]["run_id"]

    # Xác nhận còn pending qua RPC (sqlite có thể stale)
    client = get_client()
    try:
        gl = await client.call("orchestration.gateList", {"run": run_id}, timeout_s=8)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"orca không với tới: {exc}") from exc
    gate = next((g for g in gl.get("gates", []) if g.get("id") == gate_id), None)
    if gate is None:
        raise HTTPException(404, "gate không còn trong run này")
    if gate.get("status") != "pending":
        raise HTTPException(409, f"gate đã xử lý ({gate.get('status')})")

    handle = _coordinator_handle(run_id)
    if handle is None:
        raise HTTPException(409, "run không có coordinator handle — không duyệt được từ portal")
    if handle.startswith("orca_session_id:"):
        session_id = handle.removeprefix("orca_session_id:")
        try:
            await _relay_via_chat(session_id, gate_id, rows[0]["question"], resolution, note)
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            raise HTTPException(502, f"relay qua chat lỗi: {exc}") from exc
        from services.api.harness_watch import record_gate_decision

        record_gate_decision(gate_id, "", claims["sub"], resolution, note)
        return {
            "mode": "relayed",
            "gateId": gate_id,
            "botId": session_id,
            "note": note or "coordinator là chat bot — portal nhắn bot tự resolve (orca cấm nêu tên chat)",
        }
    try:
        await _resolve_direct(handle, gate_id, resolution, run_id)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"gateResolve lỗi: {exc}") from exc
    from services.api.harness_watch import record_gate_decision

    record_gate_decision(gate_id, "", claims["sub"], resolution, note)
    return {"mode": "direct", "gateId": gate_id, "resolution": resolution, "note": note}


def _git_run(cwd: str, args: list[str]) -> tuple[int, str]:
    import subprocess

    proc = subprocess.run(
        ["git", "-C", cwd, *args],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    return proc.returncode, proc.stdout or ""


def _parse_numstat(raw: str) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        ins = 0 if parts[0] == "-" else int(parts[0]) if parts[0].isdigit() else 0
        dele = 0 if parts[1] == "-" else int(parts[1]) if parts[1].isdigit() else 0
        fp = "\t".join(parts[2:]).strip()
        if fp:
            out[fp] = (ins, dele)
    return out


@router.get("/company/gates/{gate_id}/diff-summary")
async def gate_diff_summary(
    gate_id: str,
    request: Request,
    repoPath: str | None = None,
    filePath: str | None = None,
) -> dict[str, Any]:
    from pathlib import Path

    _require_role(request, "map.read")
    empty = {
        "available": False,
        "gateId": gate_id,
        "repoPath": "",
        "repoName": "",
        "branch": "",
        "totalFiles": 0,
        "insertions": 0,
        "deletions": 0,
        "files": [],
        "patchExcerpt": "",
        "truncated": False,
    }
    repo_root = Path(__file__).resolve().parents[2]
    allowed_roots: list[Path] = [repo_root]
    client = get_client()
    try:
        listed = await client.call("repo.list", {}, timeout_s=4)
        for r in listed.get("repos", []) if isinstance(listed, dict) else []:
            rp = r.get("path")
            if rp:
                try:
                    allowed_roots.append(Path(rp).resolve())
                except OSError:
                    pass
    except (OrcaRpcError, asyncio.TimeoutError):
        pass

    def _allowed(cand: str | None) -> Path | None:
        if not cand:
            return None
        try:
            real = Path(cand).resolve()
        except OSError:
            return None
        for root in allowed_roots:
            if real == root or root in real.parents:
                return real
        return None

    target = _allowed(repoPath) or repo_root
    code, top = _git_run(str(target), ["rev-parse", "--show-toplevel"])
    if code != 0:
        return {**empty, "repoPath": str(target), "repoName": target.name, "reason": "Thư mục hiện tại không phải git repository."}
    top_dir = top.strip() or str(target)

    _, branch = _git_run(top_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    _, status_raw = _git_run(top_dir, ["status", "--porcelain=v1"])
    code_ns, numstat_raw = _git_run(top_dir, ["diff", "--numstat", "HEAD"])
    code_df, diff_raw = _git_run(top_dir, ["diff", "--no-color", "-U2", "HEAD"])
    if code_ns != 0 or code_df != 0:
        _, numstat_raw = _git_run(top_dir, ["diff", "--numstat"])
        _, diff_raw = _git_run(top_dir, ["diff", "--no-color", "-U2"])

    stats = _parse_numstat(numstat_raw)
    binary_paths: set[str] = set()
    for line in numstat_raw.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0] == "-" and parts[1] == "-":
            binary_paths.add("\t".join(parts[2:]).strip())

    files: list[dict[str, Any]] = []
    seen: set[str] = set()
    total_ins = 0
    total_del = 0

    for line in status_raw.splitlines():
        if len(line) < 4:
            continue
        xy = line[:2]
        raw_file = line[3:].strip()
        fp = raw_file.split(" -> ")[-1].strip() if " -> " in raw_file else raw_file
        if not fp or fp in seen:
            continue
        seen.add(fp)
        ins, dele = stats.get(fp, (0, 0))
        st = "U" if xy == "??" else "D" if "D" in xy else "A" if "A" in xy else "M"
        total_ins += ins
        total_del += dele
        files.append({"path": fp, "status": st, "insertions": ins, "deletions": dele, "binary": fp in binary_paths})

    for fp, (ins, dele) in stats.items():
        if fp in seen:
            continue
        seen.add(fp)
        total_ins += ins
        total_del += dele
        files.append({"path": fp, "status": "M", "insertions": ins, "deletions": dele, "binary": fp in binary_paths})

    selected_file: str | None = None
    target_diff = diff_raw
    if filePath and not filePath.startswith("-"):
        matched = next((f for f in files if f["path"] == filePath), None)
        if matched is not None:
            selected_file = matched["path"]
            if matched["status"] == "U":
                top_path = Path(top_dir).resolve()
                cand = (top_path / matched["path"]).resolve()
                if top_path in cand.parents:
                    rel = str(cand.relative_to(top_path))
                    _, u_diff = _git_run(top_dir, ["diff", "--no-color", "--no-index", "-U3", "--", "/dev/null", rel])
                    target_diff = u_diff
            else:
                code_f, f_diff = _git_run(top_dir, ["diff", "--no-color", "-U3", "HEAD", "--", matched["path"]])
                if code_f != 0:
                    _, f_diff = _git_run(top_dir, ["diff", "--no-color", "-U3", "--", matched["path"]])
                target_diff = f_diff

    max_lines = 1200 if selected_file else 600
    max_chars = 96000 if selected_file else 60000
    max_files = 100
    lines = target_diff.splitlines() if target_diff else []
    truncated = len(lines) > max_lines or len(target_diff) > max_chars or len(files) > max_files
    excerpt = "\n".join(lines[:max_lines])[:max_chars]
    return {
        "available": True,
        "gateId": gate_id,
        "repoPath": top_dir,
        "repoName": Path(top_dir).name,
        "branch": branch.strip() or "HEAD",
        "totalFiles": len(files),
        "insertions": total_ins,
        "deletions": total_del,
        "files": files[:max_files],
        "patchExcerpt": excerpt,
        "truncated": truncated,
        "selectedFile": selected_file,
    }


@router.get("/company/git/commits")
async def git_commit_feed(
    request: Request,
    repoPath: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    import re
    from pathlib import Path

    _require_role(request, "map.read")
    safe_limit = max(1, min(40, int(limit or 15)))
    repo_root = Path(__file__).resolve().parents[2]
    allowed_roots: list[Path] = [repo_root]
    repo_options: list[dict[str, str]] = [{"name": repo_root.name, "path": str(repo_root)}]
    client = get_client()
    try:
        listed = await client.call("repo.list", {}, timeout_s=4)
        for r in listed.get("repos", []) if isinstance(listed, dict) else []:
            rp = r.get("path")
            if rp:
                try:
                    real = Path(rp).resolve()
                    if real not in allowed_roots:
                        allowed_roots.append(real)
                        repo_options.append({"name": r.get("name") or real.name, "path": str(real)})
                except OSError:
                    pass
    except (OrcaRpcError, asyncio.TimeoutError):
        pass

    def _allowed(cand: str | None) -> Path | None:
        if not cand:
            return None
        try:
            real = Path(cand).resolve()
        except OSError:
            return None
        for root in allowed_roots:
            if real == root or root in real.parents:
                return real
        return None

    target = _allowed(repoPath) or repo_root
    code, top = _git_run(str(target), ["rev-parse", "--show-toplevel"])
    if code != 0:
        return {
            "available": False,
            "repoPath": str(target),
            "repoName": target.name,
            "branch": "",
            "dirtyCount": 0,
            "repos": repo_options,
            "commits": [],
            "reason": "Selected directory is not a git repository.",
        }
    top_dir = top.strip() or str(target)
    _, branch = _git_run(top_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    _, status_raw = _git_run(top_dir, ["status", "--porcelain=v1"])
    _, log_raw = _git_run(
        top_dir,
        [
            "log",
            "-n",
            str(safe_limit),
            "--date=iso-strict",
            "--pretty=format:%H%x1f%h%x1f%an%x1f%ad%x1f%ar%x1f%D%x1f%s",
            "--shortstat",
        ],
    )

    commits: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in log_raw.splitlines():
        if not line.strip():
            continue
        if "\x1f" in line:
            parts = line.split("\x1f")
            if len(parts) < 7:
                continue
            h, sh, author, ts, rel, refs_raw, *subj_parts = parts
            refs = [r.strip() for r in refs_raw.split(",") if r.strip()][:3]
            words = [w for w in author.strip().split() if w]
            initials = "".join(w[0].upper() for w in words[:2]) or "?"
            current = {
                "hash": h.strip(),
                "shortHash": sh.strip(),
                "author": author.strip(),
                "authorInitials": initials,
                "timestamp": ts.strip(),
                "relativeTime": rel.strip(),
                "refs": refs,
                "subject": "\x1f".join(subj_parts).strip(),
                "filesChanged": 0,
                "insertions": 0,
                "deletions": 0,
            }
            commits.append(current)
        elif current is not None:
            fm = re.search(r"(\d+)\s+files?\s+changed", line)
            im = re.search(r"(\d+)\s+insertions?\(\+\)", line)
            dm = re.search(r"(\d+)\s+deletions?\(-\)", line)
            if fm:
                current["filesChanged"] = int(fm.group(1))
            if im:
                current["insertions"] = int(im.group(1))
            if dm:
                current["deletions"] = int(dm.group(1))

    dirty_count = sum(1 for l in status_raw.splitlines() if l.strip())
    return {
        "available": True,
        "repoPath": top_dir,
        "repoName": Path(top_dir).name,
        "branch": branch.strip() or "HEAD",
        "dirtyCount": dirty_count,
        "repos": repo_options,
        "commits": commits,
    }


@router.get("/company/git/commits/{commit_hash}/diff")
async def git_commit_diff(
    commit_hash: str,
    request: Request,
    repoPath: str | None = None,
) -> dict[str, Any]:
    import re
    from pathlib import Path

    _require_role(request, "map.read")
    clean_hash = commit_hash.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", clean_hash):
        return {"available": False, "hash": clean_hash, "patchExcerpt": "", "truncated": False, "reason": "Invalid commit hash."}

    repo_root = Path(__file__).resolve().parents[2]
    allowed_roots: list[Path] = [repo_root]
    client = get_client()
    try:
        listed = await client.call("repo.list", {}, timeout_s=4)
        for r in listed.get("repos", []) if isinstance(listed, dict) else []:
            rp = r.get("path")
            if rp:
                try:
                    allowed_roots.append(Path(rp).resolve())
                except OSError:
                    pass
    except (OrcaRpcError, asyncio.TimeoutError):
        pass

    target = repo_root
    if repoPath:
        try:
            cand = Path(repoPath).resolve()
            if any(cand == root or root in cand.parents for root in allowed_roots):
                target = cand
        except OSError:
            pass

    code, raw = _git_run(str(target), ["show", "--no-color", "--format=", "-U2", clean_hash])
    if code != 0:
        return {"available": False, "hash": clean_hash, "patchExcerpt": "", "truncated": False, "reason": "Could not read commit diff."}
    lines = raw.splitlines() if raw else []
    truncated = len(lines) > 400 or len(raw) > 36000
    return {
        "available": True,
        "hash": clean_hash,
        "patchExcerpt": "\n".join(lines[:400])[:36000],
        "truncated": truncated,
    }


# ── POST /company/tasks — giao việc từ portal, đúng model orchestration ─────
# Portal tự có terminal identity (terminal.create — KHÔNG mượn terminal của B),
# runUse bind run rồi taskCreate trên cùng kết nối (binding per-connection,
# đúng cách CLI orchestration làm).

_PORTAL_HANDLE: str | None = None
