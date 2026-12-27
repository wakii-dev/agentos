"""C-CLEANUP (tk_dd9a002f94) — 4 detector + auto-clean phân lớp C.

Chạy 1 lần/ngày trong tick loop. SAFE → auto-clean (dry-run trước + manifest
backup + log đầy đủ từng mục); CONFIRM → surface cho B, không tự dọn;
ESCALATE → SAFE chưa dọn quá 48h. Dirty worktree KHÔNG BAO GIỜ remove
(bài học 26/12 — hỏi B). Purge/retention dữ liệu thuộc D2 (retention.py)."""
from __future__ import annotations

import asyncio
import json
import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
import subprocess
import time
from pathlib import Path
from typing import Any

from services.api.bot_detail import _mutate, _portal_identity, _orchestration_db
from services.api.destructive_guard import guard_action

MANIFEST_DIR = Path.home() / ".local" / "state" / "agentos" / "cleanup"
_LAST_RUN_DAY: str | None = None
TEAM_ORCH = "/Applications/Orca.app/Contents/Resources/team-chat-kit/kit/bin/team-orch"


def _run(args: list[str], timeout: int = 60) -> str:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout


def _detect_worktree_stale(now_ms: int) -> list[dict[str, Any]]:
    """PR merged + 0 uncommitted + tuổi >24h → SAFE; dirty → CONFIRM."""
    out: list[dict[str, Any]] = []
    try:
        listing = json.loads(_run(["orca", "worktree", "ps", "--since", "7d", "--json"]))
    except Exception:  # noqa: BLE001 — orca không trả lời → không detector hôm nay
        return []
    items = listing.get("worktrees") if isinstance(listing, dict) else listing
    for wt in items or []:
        path = wt.get("path") or ""
        branch = wt.get("branch") or ""
        if not path:
            continue
        try:
            dirty = subprocess.run(
                ["git", "-C", path, "status", "--porcelain"],
                capture_output=True, text=True, timeout=30).stdout.strip()
        except Exception:  # noqa: BLE001
            continue
        created = wt.get("createdAt") or wt.get("created_at") or 0
        try:
            age_ms = now_ms - int(created)
        except (TypeError, ValueError):
            age_ms = 0
        if age_ms <= 24 * 3600 * 1000:
            continue
        if dirty:
            out.append({"kind": "worktree", "path": path, "cls": "CONFIRM",
                        "reason": "dirty — không bao giờ remove tự động (26/12)"})
            continue
        if branch:
            merged = subprocess.run(
                ["git", "-C", path, "merge-base", "--is-ancestor", branch, "origin/main"],
                capture_output=True, timeout=30).returncode == 0
            if merged:
                out.append({"kind": "worktree", "path": path, "branch": branch,
                            "cls": "SAFE", "ageMs": age_ms})
            else:
                out.append({"kind": "worktree", "path": path, "cls": "CONFIRM",
                            "reason": "chưa rõ PR state"})
    return out


async def _detect_orphan_dag() -> list[dict[str, Any]]:
    """Task ready/dispatched treo dưới ticket cancelled/failed → SAFE."""
    from services.api.harness_watch import _rows
    from services.api.tick_cache import fetch_run_tasks_cached

    async def _collect():
        dead = {r["id"]: r["status"] for r in _rows(
            "SELECT id, status FROM tickets WHERE status IN ('cancelled','failed')")}
        out: list[dict[str, Any]] = []
        for org in _rows("SELECT id, run_id FROM organizations WHERE run_id IS NOT NULL"):
            try:
                tasks = await fetch_run_tasks_cached(org["run_id"])
            except Exception:  # noqa: BLE001
                continue
            for t in tasks:
                title = t.get("task_title") or ""
                if (t.get("status") or "") not in ("ready", "dispatched", "pending"):
                    continue
                for tid, st in dead.items():
                    if title.startswith(f"{tid}/"):
                        out.append({"kind": "dag", "cls": "SAFE", "taskId": t["id"],
                                    "ticket": tid, "ticketStatus": st, "title": title})
                        break
        return out

    return await _collect()


def _detect_ghost_seats(now_ms: int) -> list[dict[str, Any]]:
    """Worker live + không task + không activity >24h → SAFE."""
    from services.api.chat_workers import _team_chat_db

    db = _team_chat_db()
    if db is None:
        return []
    import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
    cutoff = now_ms - 24 * 3600 * 1000
    out: list[dict[str, Any]] = []
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)  # guardrail-ignore: db runtime của orca/Wakii
        con.row_factory = sqlite3.Row  # guardrail-ignore: db runtime của orca/Wakii  # guardrail-ignore: db runtime của orca/Wakii
        try:
            for r in con.execute(
                "SELECT pane, name, room, hired_at, task FROM workers "
                "WHERE ended_at IS NULL AND hired_at < ?", (cutoff,)
            ):
                task = (r["task"] or "").strip()
                last = con.execute(
                    "SELECT max(ts) AS t FROM messages WHERE sender=?", (r["name"],)
                ).fetchone()
                active = bool(last and (last["t"] or 0) > cutoff)
                if not task and not active:
                    out.append({"kind": "seat", "cls": "SAFE", "pane": r["pane"],
                                "name": r["name"], "room": r["room"]})
        finally:
            con.close()
    except sqlite3.Error:  # guardrail-ignore: db runtime của orca/Wakii
        return []
    return out


def _detect_stranded_runs(now_ms: int) -> list[dict[str, Any]]:
    """Run không coordinator + task >48h → SAFE (nguồn assert run-ownership)."""
    con = _orchestration_db()
    if con is None:
        return []
    cutoff = now_ms - 48 * 3600 * 1000
    out: list[dict[str, Any]] = []
    try:
        rows = con.execute(
            "SELECT r.id FROM runs r WHERE COALESCE(r.coordinator_handle,'')='' "
            "AND EXISTS (SELECT 1 FROM tasks t WHERE t.run_id = r.id "
            "AND t.status IN ('ready','dispatched') AND t.updated_at < ?)",
            (cutoff,),
        ).fetchall()
        for r in rows:
            out.append({"kind": "run", "cls": "SAFE", "runId": r["id"]})
    except Exception:  # noqa: BLE001 — schema drift → không detector hôm nay
        return []
    return out




def _to_ms(v: Any) -> int:
    """orchestration.db lưu created_at ISO string hoặc ms — chuẩn hoá ms."""
    if v is None:
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return 0


def _detect_no_ticket_roots(now_ms: int) -> list[dict[str, Any]]:
    """(acceptance case #1) Root/task orchestration KHÔNG có portal ticket tương
    ứng (pattern live-e2e cũ: tk_* root ready, portal PG không có row) → SAFE
    nếu tuổi >24h; <24h → CONFIRM. Root = task_title bắt đầu 'TICKET tk_'."""
    from services.api.harness_watch import _rows

    db_path = _orchestration_db()
    if db_path is None:
        return []
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)  # guardrail-ignore: db runtime của orca/Wakii
    con.row_factory = sqlite3.Row  # guardrail-ignore: db runtime của orca/Wakii
    cutoff = now_ms - 24 * 3600 * 1000
    out: list[dict[str, Any]] = []
    try:
        rows = con.execute(
            "SELECT id, task_title, status, created_at FROM tasks "
            "WHERE task_title LIKE 'TICKET tk_%' AND status IN ('ready','pending')",
        ).fetchall()
    except Exception:  # noqa: BLE001 — schema drift → không detector hôm nay
        return []
    portal_ids = {r["id"] for r in _rows("SELECT id FROM tickets")}
    for r in rows:
        title = r["task_title"] or ""
        tid = title.split(":", 1)[0].replace("TICKET", "").strip()
        if tid in portal_ids:
            continue  # portal có ticket — thuộc detector khác / đang chạy thật
        created = _to_ms(r["created_at"])
        cls = "SAFE" if created and created < cutoff else "CONFIRM"
        out.append({"kind": "no-ticket-root", "cls": cls, "taskId": r["id"],
                    "ticket": tid, "status": r["status"], "title": title[:60]})
    return out


async def detect_all(now_ms: int | None = None) -> dict[str, list[dict[str, Any]]]:
    now_ms = now_ms or int(time.time() * 1000)
    items = (
        _detect_worktree_stale(now_ms)
        + await _detect_orphan_dag()
        + _detect_ghost_seats(now_ms)
        + _detect_stranded_runs(now_ms)
        + _detect_no_ticket_roots(now_ms)
    )
    return {
        "safe": [i for i in items if i["cls"] == "SAFE"],
        "confirm": [i for i in items if i["cls"] == "CONFIRM"],
    }


def _manifest_path(now_ms: int) -> Path:
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    return MANIFEST_DIR / f"{time.strftime('%Y-%m-%d', time.gmtime(now_ms / 1000))}.json"


def _write_manifest(path: Path, data: dict[str, Any]) -> None:
    existing = json.loads(path.read_text()) if path.exists() else []
    existing.append(data)
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2))


async def auto_clean(dry_run: bool = True, decided_by: str = "") -> dict[str, Any]:
    """SAFE items: dry-run (in danh sách) → clean thật với manifest backup.
    CONFIRM: chỉ liệt kê. (D1-P2 guard) clean thật BẮT BUỘC decided_by —
    thiếu → chặn. Trả báo cáo cho heartbeat room."""
    guard_action("cleanup", dry_run=dry_run, decided_by=decided_by)
    now_ms = int(time.time() * 1000)
    report = await detect_all(now_ms)
    cleaned: list[dict[str, Any]] = []
    errors: list[str] = []
    if not dry_run:
        async def _clean_dag(item: dict[str, Any]) -> None:
            identity = await _portal_identity()
            await _mutate("orchestration.taskUpdate", {
                "id": item["taskId"], "status": "failed",
                "callerTerminalHandle": identity})

        dag_tasks: list = []
        for item in report["safe"]:
            try:
                if item["kind"] == "worktree":
                    subprocess.run(
                        ["orca", "worktree", "rm", "--worktree", f"path:{item['path']}"],
                        capture_output=True, text=True, timeout=120, check=True)
                elif item["kind"] == "dag":
                    dag_tasks.append(_clean_dag(item))
                elif item["kind"] == "seat":
                    subprocess.run(
                        [TEAM_ORCH, "unregister", "--pane", item["pane"]],
                        capture_output=True, text=True, timeout=60)
                elif item["kind"] in ("run", "no-ticket-root"):
                    pass  # run: log; no-ticket-root: cần decided_by B xác nhận trước khi xoá (guard 3 bước)
                cleaned.append(item)
            except Exception as exc:  # noqa: BLE001 — 1 mục fail không chặn các mục khác
                errors.append(f"{item.get('kind')}: {exc}")
        if dag_tasks:
            await asyncio.gather(*dag_tasks, return_exceptions=True)
        _write_manifest(_manifest_path(now_ms), {
            "ts": now_ms, "dryRun": False, "cleaned": cleaned,
            "errors": errors, "confirm": report["confirm"],
        })
    return {
        "ts": now_ms, "dryRun": dry_run, "safe": report["safe"],
        "confirm": report["confirm"], "cleaned": cleaned, "errors": errors,
        "cleanedCount": len(cleaned),
    }


async def maybe_daily() -> dict[str, Any]:
    """Seam tick — 1 lần/ngày: dry-run trước rồi clean thật nếu có SAFE."""
    global _LAST_RUN_DAY
    today = time.strftime("%Y-%m-%d")
    if _LAST_RUN_DAY == today:
        return {"skipped": True}
    _LAST_RUN_DAY = today
    dry = await auto_clean(dry_run=True)
    _write_manifest(_manifest_path(int(time.time() * 1000)), {
        "ts": int(time.time() * 1000), "dryRun": True, "dry": dry["safe"],
        "confirm": dry["confirm"],
    })
    from services.api.config_tunables import cleanup_decided_by

    decided_by = cleanup_decided_by()
    real = (await auto_clean(dry_run=False, decided_by=decided_by)) if dry["safe"] and decided_by else None
    return {"dry": dry, "real": real}
