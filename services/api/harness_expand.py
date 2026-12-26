"""Canonical expander — DAG phase tasks cho ticket (tách khỏi harness_watch
đúng 500-LOC guardrail; tk_922d6a407d thêm cleanup DAG mồ côi khi expand lỗi)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
import time
from typing import Any

from fastapi import HTTPException

from services.api.bot_detail import OrcaRpcError, _fetch_run_tasks, _mutate, _portal_identity
from services.api.harness_watch import _org_run_id, _team_chat_db
from services.api.harness_watch import PHASE_TEMPLATES, _ticket, _ticket_room
from services.api.orgs import _exec, mr_spec_line  # _org_run_id import riêng ở trên

logger = logging.getLogger(__name__)


_BACKOFF_S = (2, 5)


# (tk_b80c956d4c / G3) Contract template validator — spec ticket thiếu mục
# bắt buộc → 422 kèm danh sách mục thiếu, KHÔNG tạo ticket. Nguồn sự thật
# DUY NHẤT của format intake (Unification #263); tham chiếu spec tổ chức chỉ
# ép khi ticket thuộc epic D1-D3/Epic UI (keyword gate, tránh false positive).
_G3_REQUIRED_SECTIONS = (
    ("Consistency check", "mục 'Consistency check' (không tạo nguồn sự thật thứ hai — Unification #263)"),
    ("Verify", "mục '## Verify' (điều kiện hoàn thành đo được)"),
)
_G3_EPIC_KEYWORD_RE = r"\b(D[1-3]|Epic[ _-]?UI)\b"
_G3_SPEC_REF_RE = r"(PLAN\s*v?2\.1|MASTER-ORG-SPEC)"


def intake_precheck(org_id: str, title: str, spec: str) -> dict[str, Any] | None:
    """(tk_b80c956d4c / G3) precheck intake trước INSERT/expand.

    1. Contract template validator — spec thiếu mục bắt buộc → 422 kèm danh
       sách mục thiếu (không tốn attempts retry, không tạo ticket).
    2. Idempotent title — ticket cùng org cùng title đang open/running → trả
       response 200 existed:true (client retry/double-submit an toàn).
    Trả None = đạt, tiếp tục tạo."""
    missing = required_spec_sections(spec, title)
    if missing:
        raise HTTPException(422, "spec thiếu mục bắt buộc: " + "; ".join(missing))
    from services.api.harness import _rows  # import muộn — tránh cycle

    dup = _rows(
        "SELECT id FROM tickets WHERE org_id=%s AND title=%s "
        "AND status IN ('open','running') LIMIT 1",
        (org_id, title),
    )
    if dup:
        return {"ticketId": dup[0]["id"], "existed": True}
    return None


def required_spec_sections(spec: str, title: str = "") -> list[str]:
    """Danh sách mục bắt buộc còn thiếu trong spec ticket (rỗng = đạt)."""
    text = f"{title}\n{spec}"
    missing = [
        label for label, _hint in _G3_REQUIRED_SECTIONS
        if not re.search(label.replace(" ", r"\s+"), text, re.IGNORECASE)
    ]
    if re.search(_G3_EPIC_KEYWORD_RE, text, re.IGNORECASE) and not re.search(
        _G3_SPEC_REF_RE, text, re.IGNORECASE
    ):
        missing.append("tham chiếu PLAN v2.1 hoặc MASTER-ORG-SPEC (bắt buộc với D1-D3/Epic UI)")
    return missing


async def expand_with_retry(
    org_id: str, run_id: str, ticket_id: str, spec: str, repo_hint: str,
    bot_id: str | None = None, attempts: int = 3,
) -> tuple[dict[str, Any], int]:
    """(tk_b6e112b9cc) Intake retry/backoff — bọc _create_phase_tasks.

    Mỗi attempt bắt đầu SẠCH: lần fail trước đã block các task vừa tạo
    (T2 cleanup trong expand) — không retry phi-idempotent. Backoff 2s/5s.
    Trả (expanded, attempts_used); hết attempts → re-raise lỗi cuối."""
    created_ids: list[str] = []
    last_exc: Exception | None = None
    for attempt in range(1, max(1, attempts) + 1):
        created_ids.clear()
        try:
            expanded = await _create_phase_tasks(
                org_id, run_id, ticket_id, spec, repo_hint, bot_id,
                created_out=created_ids,
            )
            return expanded, attempt
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            last_exc = exc
            logger.warning(
                "expand attempt %d/%d thất bại (%s) — đã block %d task vừa tạo",
                attempt, attempts, exc, len(created_ids),
            )
            if attempt < attempts:
                await asyncio.sleep(_BACKOFF_S[min(attempt - 1, len(_BACKOFF_S) - 1)])
    assert last_exc is not None
    raise last_exc


async def _create_phase_tasks(
    org_id: str, run_id: str, ticket_id: str, spec: str, repo_hint: str,
    bot_id: str | None = None,
    created_out: list[str] | None = None,
) -> dict[str, Any]:
    """Canonical expander — DAG do code sinh theo template route.

    bot_id (orcaSessionId) optional — không có bot → task để ready trong DAG,
    coordinator/bot nhận sau (org_bots slice)."""
    ticket = _ticket(ticket_id)
    assert ticket is not None
    route = ticket["route"]
    phases = PHASE_TEMPLATES[route]

    identity = await _portal_identity()
    await _mutate("orchestration.runUse", {"id": run_id, "from": identity})

    # (root-cause trùng DAG lần 2) taskCreate timeout ≠ không tạo — attempt kế
    # tạo lại = NHÂN BẢN (case thật tk_48f614db2d: 3 analysis + 2 proposal).
    # Adopt theo title toàn run: title là định danh duy nhất per ticket/phase.
    root_title = f"TICKET {ticket_id}: {ticket['title']}"
    adopted: dict[str, str] = {}
    try:
        for x in await _fetch_run_tasks(run_id):
            title = x.get("task_title") or ""
            if (x.get("status") or "").lower() in ("ready", "pending") and (
                title == root_title or title.startswith(f"{ticket_id}/")
            ):
                adopted[title] = x["id"]
    except (OrcaRpcError, asyncio.TimeoutError):
        adopted = {}  # không đọc được run tasks → hành xử như cũ (tạo mới)

    # task cha = ticket (định danh flow, kiểu RAI session)
    if root_title in adopted:
        root_res = {"task": {"id": adopted[root_title]}}
        logger.info("expand adopt existing root %s cho %s", adopted[root_title], ticket_id)
    else:
        root_res = await _mutate(
            "orchestration.taskCreate",
            {
                "spec": f"[TICKET:{ticket_id}] {ticket['title']}\nroute: {route}\n\n{spec}",
                "taskTitle": root_title,
                "callerTerminalHandle": identity,
            },
        )
    root = root_res.get("task") or root_res
    root_id = root.get("id") or ""
    _exec("UPDATE tickets SET root_task_id=%s WHERE id=%s", (root_id, ticket_id))

    # (tk_922d6a407d) task đã tạo trong lần expand lỗi lần nữa phải bị khóa lại —
    # không để DAG mồ côi 'sẵn sàng' sống sót khi tạo ticket thành công 502 (ca P0.1 trùng)
    created_ids = created_out if created_out is not None else []
    if root_title not in adopted:
        created_ids.append(root_id)  # adopt root predates attempt — không block khi fail
    prev_phase_id: str | None = None
    phase_ids: list[dict[str, Any]] = []
    room_directive = (
        f"TEAM-CHAT: mọi tin [PLAN]/[DONE]/[BLOCKED]/[ASK] post vào room #{_ticket_room(ticket)} "
        "(room dự án gắn task này — KHÔNG dùng room mặc định khác). "
        f"Tin [PLAN] PHẢI có nhãn [TICKET:{ticket_id}] để portal đối chiếu plan-gate."
    )
    for ph in phases:
        playbook = ph.get("playbook") or ""
        mr_line = mr_spec_line(repo_hint) if ph["key"] == "mr" else ""
        params: dict[str, Any] = {
            "spec": f"[PHASE:{ph['key']}] [TICKET:{ticket_id}] "
            f"{ph['title']}\nrepo: {repo_hint}\n{room_directive}\n\n"
            f"PLAYBOOK: {playbook}\n\n{mr_line}Xem task cha {root_id} cho bối cảnh.",
            "taskTitle": f"{ticket_id}/{ph['key']} — {ph['title']}",
            "parent": root_id,
            "callerTerminalHandle": identity,
        }
        if prev_phase_id:
            # deps string = JSON array task ids (server yêu cầu string). Root
            # KHÔNG vào deps — nó là container (không ai complete nó), phase 1
            # phải ready ngay để dispatch được (bug smoke 2026-12-22).
            params["deps"] = json.dumps([prev_phase_id])
        existing_id = adopted.get(params["taskTitle"])
        if existing_id:
            # (root-cause trùng DAG) phase task cùng title còn sống từ attempt
            # trước — adopt, KHÔNG tạo bản thứ hai
            res = {"task": {"id": existing_id}}
            logger.info("expand adopt existing task %s cho %s", existing_id, params["taskTitle"])
            prev_phase_id = existing_id
            phase_ids.append({"phase": ph["key"], "taskId": existing_id, "kind": ph["kind"]})
            continue
        try:
            res = await _mutate("orchestration.taskCreate", params)
        except (OrcaRpcError, asyncio.TimeoutError):
            # (tk_922d6a407d) dọn DAG vừa tạo — blocked tất cả, rồi re-raise
            for cid in created_ids:
                try:
                    await _mutate("orchestration.taskUpdate", {
                        "id": cid, "status": "blocked",
                        "callerTerminalHandle": identity,
                    })
                except (OrcaRpcError, asyncio.TimeoutError):
                    logger.warning("cleanup expand lỗi: không block được task %s", cid)
            raise
        t = res.get("task") or res
        if t.get("id"):
            created_ids.append(t["id"])
        phase_ids.append({"phase": ph["key"], "taskId": t.get("id"), "kind": ph["kind"]})
        prev_phase_id = t.get("id")
    # dispatch phase đầu ngay (inject) — chỉ khi có bot gắn; không bot → sẵn sàng
    dispatched = False
    first = phase_ids[0]
    if bot_id and first["kind"] == "bot" and first.get("taskId"):
        await _mutate(
            "orchestration.dispatch",
            {
                "task": first["taskId"],
                "run": run_id,
                "to": f"orca_session_id:{bot_id}",
                "from": identity,
                "inject": True,
            },
        )
        dispatched = True
    _exec(
        "UPDATE tickets SET status=%s WHERE id=%s",
        ("running" if dispatched else "open", ticket_id),
    )
    return {"rootTaskId": root_id, "phases": phase_ids, "dispatched": dispatched}



async def reconcile_shell_tickets(tickets: list[dict]) -> list[dict]:
    """(tk_e2ce960988/L1.3) Reconciliation — ticket running mà DAG rỗng (shell
    do expand fail giữa chừng) → adopt root nếu có, tạo các phase thiếu
    (idempotent theo title prefix). Trả danh sách ticket đã repair."""
    repaired = []
    for t in tickets:
        if t.get("route") not in PHASE_TEMPLATES or t.get("root_task_id"):
            continue
        run_id = _org_run_id(t["org_id"])
        try:
            tasks = await _fetch_run_tasks(run_id)
        except Exception:  # noqa: BLE001 — orca giật → tick sau thử lại
            continue
        prefix = f"TICKET {t['id']}:"
        root = next((x for x in tasks if str(x.get("task_title") or "").startswith(prefix)), None)
        if root is None:
            return repaired  # chưa có root → cần expand đầy đủ, không tự chế nửa
        family = [x for x in tasks if x.get("parent_id") == root.get("id")]
        have = set()
        for x in family:
            title = str(x.get("task_title") or "")
            for k in PHASE_TEMPLATES[t["route"]]:
                if title.startswith(f"{t['id']}/{k}"):
                    have.add(k)
        missing = [ph for ph in PHASE_TEMPLATES[t["route"]] if ph["key"] not in have]
        if not missing and root is not None:
            _exec("UPDATE tickets SET root_task_id=%s WHERE id=%s", (root["id"], t["id"]))
            repaired.append({"ticket": t["id"], "action": "adopted_root"})
            continue
        # tạo các phase thiếu (root đã có — KHÔNG tạo root nữa)
        identity = await _portal_identity()
        await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
        for ph in missing:
            await _mutate(
                "orchestration.taskCreate",
                {
                    "spec": f"[TICKET:{t['id']}] {ph['title']}\nroute: {t['route']}",
                    "taskTitle": f"{t['id']}/{ph['key']} — {ph['title']}",
                    "parentId": root["id"],
                    "runId": run_id,
                    "callerTerminalHandle": identity,
                },
            )
        _exec("UPDATE tickets SET root_task_id=%s WHERE id=%s", (root["id"], t["id"]))
        repaired.append({"ticket": t["id"], "action": f"recreated_{len(missing)}_phases"})
    return repaired

def cancel_room_fresh_guard(ticket_id: str, ticket: dict,
                            role: str, privileged: bool, force: bool,
                            decided_by: str) -> None:
    """(tk_e2ce960988/L1.2) room running còn tin mới <10ph → 409 chống
    cancel nhầm trừ force=true (owner/creator/admin)."""
    if ticket.get("status") != "running" or force or not privileged:
        return
    tc_path = _team_chat_db()
    if not tc_path:
        return
    room = f"epic-{ticket_id.split('-')[-1]}"
    con = sqlite3.connect(  # guardrail-ignore: db runtime của orca/Wakii
        f"file:{tc_path}?mode=ro", uri=True, timeout=2.0)
    try:
        row = con.execute(
            "SELECT MAX(ts) FROM messages WHERE room=?", (room,)
        ).fetchone()
    finally:
        con.close()
    last = (row[0] if row else 0) or 0
    if last and (int(time.time() * 1000) - last) < 600_000:
        raise HTTPException(
            409,
            f"room #{room} có tin mới <10 phút — nếu chắc chắn hủy "
            'thì gửi lại kèm "force": true',
        )

