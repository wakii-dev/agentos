"""HARNESS-INVARIANTS — INV đủ ngữ cảnh (tk_e2e960988 L3, tách khỏi
harness_watch cho đúng 500-LOC cap).

post_approval_stall: gate/checkpoint approved mà room không tin mới quá
15 phút → escalate (người duyệt xong nhưng bot im —	case sống khi bot bị
block mà không báo). Mọi finding kèm context_suffix: trạng thái bot cuối
(tin [DONE]/[PLAN] + timestamp) để người đọc không phải suy luận."""

from __future__ import annotations

import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
import time
from typing import Any

from services.api.bot_detail import _ro_rows
from services.api.orgs import _exec, _rows

_repos_of = None  # seam — harness_watch gán _ticket_repos khi wire

_POST_APPROVAL_STALL_MS = 15 * 60_000


def context_suffix(tc, room: str) -> str:
    """(L3.6) Ngữ cảnh cho người đọc: tin [DONE]/[PLAN] cuối cùng của room
    + timestamp. Fail-soft trả chuỗi rỗng khi không đọc được."""
    if tc is None:
        return ""
    try:
        # (P47-F1) [DONE]/[PLAN] là PREFIX trong payload.text — kind thực tế
        # chỉ có text|BRIEF|set-captain; query kind IN ('DONE','PLAN') luôn rỗng.
        rows = _ro_rows(
            tc,
            "SELECT kind, ts, payload FROM messages WHERE room=? "
            "ORDER BY ts DESC LIMIT 50",
            (room,),
        )
        def _has_card(r):
            # (P47-F1) card mark nằm TRONG payload.text — match prefix
            import json as _json

            try:
                text = str(_json.loads(r.get("payload") or "{}").get("text") or "")
            except Exception:  # noqa: BLE001
                text = str(r.get("payload") or "")
            return "[DONE]" in text or "[PLAN]" in text

        rows = [r for r in rows if _has_card(r)][:1]
    except Exception:  # noqa: BLE001 — fail-soft
        return ""
    if not rows:
        return ""
    r = rows[0]
    import json  # noqa: PLC0415

    try:
        text = str(json.loads(r.get("payload") or "{}").get("text") or "")
    except Exception:  # noqa: BLE001
        text = ""
    stamp = time.strftime("%H:%M %d/%m", time.localtime((r.get("ts") or 0) / 1000))
    return f" — tin cuối [{r.get('kind')}] {stamp}: {text[:80]}"


def post_approval_stall_findings(
    tickets: list[dict[str, Any]], tc, ticket_room=None
) -> list[dict[str, Any]]:
    """(L3.5) gate_decisions approved gần đây mà room không tin mới quá 15ph
    → finding post_approval_stall (bot im sau khi được duyệt)."""
    out: list[dict[str, Any]] = []
    if tc is None:
        return out
    now = int(time.time() * 1000)
    for t in tickets:
        if t.get("status") != "running":
            continue
        room = (ticket_room or (lambda x: f"epic-{x['id'].split('-')[-1]}"))(t)
        # (P47-F2) action thực tế lẫn 'approved' (portal EN) và 'Duyệt' (VN)
        approved = _rows(
            "SELECT gate_id, created_at FROM gate_decisions WHERE ticket_id=%s "
            "AND (action='approved' OR action ILIKE 'duyệt%%' OR action ILIKE 'duyet%%') "
            "ORDER BY created_at DESC LIMIT 1",
            (t["id"],),
        )
        if not approved:
            continue
        approved_at = approved[0].get("created_at")
        try:

            approved_ms = int(
                approved_at.timestamp() * 1000
                if hasattr(approved_at, "timestamp")
                else float(approved_at)
            )
        except Exception:  # noqa: BLE001
            continue
        if now - approved_ms < _POST_APPROVAL_STALL_MS:
            continue
        rows = _ro_rows(tc, "SELECT MAX(ts) AS ts FROM messages WHERE room=?", (room,))
        last = (rows[0].get("ts") if rows else 0) or 0
        if last and last > approved_ms:
            continue  # room đã có tin sau khi duyệt — không stall
        out.append(
            {
                "kind": "post_approval_stall",
                "severity": "error",
                "message": (
                    f"Checkpoint đã approved nhưng room #{room} không có tin "
                    f"mới quá 15 phút — bot im sau duyệt{context_suffix(tc, room)}"
                ),
                "ticketId": t["id"],
                "room": room,
            }
        )
    return out


def _checkpoint_waiting_findings(
    tickets: list[dict[str, Any]], live: list[dict[str, Any]],
    templates=None, room_of=None,
) -> list[dict[str, Any]]:
    """(tk_b895c72e0a/CK1) Flagged phase completed mà chưa có gate_decisions
    approved → finding checkpoint_waiting cho hàng "Chờ bạn"; SLA 4h escalate."""
    out: list[dict[str, Any]] = []
    for t in tickets:
        template = (templates or {}).get(t.get("route") or [], [])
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


def work_done_ticket_open(tickets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """(L1.3) PR merged cho ticket mà ticket chưa done → converge registry.
    gh CLI fail-soft (không token / không mạng → bỏ qua)."""
    import subprocess  # noqa: PLC0415

    out: list[dict[str, Any]] = []
    for t in tickets:
        if t.get("route") != "fullflow" or (t.get("status") or "") != "running":
            continue
        repos = _repos_of(t["id"])
        for repo in repos:
            try:
                res = subprocess.run(
                    ["gh", "pr", "list", "-R", f"wakii-dev/{repo}",
                     "--state", "merged", "--search", t["id"],
                     "--json", "number", "--limit", "1"],
                    capture_output=True, text=True, timeout=15,
                )
            except Exception:  # noqa: BLE001
                continue
            if res.returncode == 0 and res.stdout.strip() not in ("[]", ""):
                out.append(
                    {
                        "kind": "work-done-ticket-open",
                        "severity": "error",
                        "message": (
                            f"PR cho ticket {t['id']} đã merged trên {repo} "
                            "mà ticket chưa done — converge registry"
                        ),
                        "ticketId": t["id"],
                        "repo": repo,
                    }
                )
                break
    return out


def backfill_external_gate_approvals(tc) -> list[dict[str, Any]]:
    """(tk_e2ce960988/L1 amendment — OWNER 08:51) Resolve gate NGOÀI portal
    (team-orch CLI/app) phải ghi gate_decisions decided_by người thật —
    portal resolve là đường chuẩn vì tự audit. Backfill: events
    plan.approved trong team-chat.db có gate id pg-* mà chưa có row
    gate_decisions tương ứng → insert với decided_by = actor thật
    (receipt captain) + audit note nguồn event. Idempotent (không nhân
    bản row đã có). Trả danh sách gate id đã backfill."""
    out: list[dict[str, Any]] = []
    if tc is None:
        return out
    events = _ro_rows(
        tc,
        "SELECT payload FROM events WHERE kind='plan.approved' "
        "ORDER BY ts DESC LIMIT 200",
    )
    for ev in events:
        try:
            import json  # noqa: PLC0415

            payload = json.loads(ev.get("payload") or "{}")
        except Exception:  # noqa: BLE001 — payload hỏng bỏ qua
            continue
        gate_id = str(payload.get("gateId") or payload.get("gate") or "")
        if not gate_id.startswith("pg-"):
            continue
        raw_actor = str(payload.get("actor") or payload.get("by") or "").strip()
        # (P47-F3) identity phải người thật — event không carry actor → ghi rõ
        # "identity không xác định" thay vì giả 'captain' (spec L1 amendment)
        actor = raw_actor or "identity không xác định (resolve ngoài portal)"
        dup = _rows(
            "SELECT 1 FROM gate_decisions WHERE gate_id=%s LIMIT 1", (gate_id,)
        )
        if dup:
            continue
        out.append(
            {
                "gate_id": gate_id,
                "decided_by": actor,
                "action": "approved",
                "note": (
                    f"backfill từ event plan.approved — resolve ngoài portal "
                    f"(decided_by: {actor}) theo L1 amendment OWNER 08:51"
                ),
            }
        )
    for r in out:
        _exec(
            "INSERT INTO gate_decisions (gate_id, ticket_id, decided_by, action, note) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (gate_id) DO NOTHING",
            (r["gate_id"], "", r["decided_by"], r["action"], r["note"]),
        )
    return out


def close_ticket_room(ticket_id: str) -> None:
    """Ticket kết thúc (done/cancelled) -> đóng epic room (SỰ CỐ 27/12: 7 room
    mồ côi open không captain sinh INV staffing tay). Fail-soft: db thiếu hoặc
    room không tồn tại -> bỏ qua. Idempotent (closed -> closed)."""
    from services.api.harness_watch import _team_chat_db  # noqa: PLC0415 — tránh cycle

    tc = _team_chat_db()
    if not tc:
        return
    room = f"epic-{(ticket_id or '').split('-')[-1]}"
    try:
        con = sqlite3.connect(  # guardrail-ignore: db runtime của orca/Wakii
            f"file:{tc}?mode=rwc", uri=True, timeout=2.0)
        try:
            con.execute(
                "UPDATE rooms SET status='closed' WHERE id=? AND status!='closed'",
                (room,))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error:  # guardrail-ignore: đọc db runtime của orca/Wakii
        pass
