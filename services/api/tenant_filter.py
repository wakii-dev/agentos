"""D1-P2 (tk_37e0947a30) thành phần 1 — org_id filter app-level cho mọi seam
đọc orchestration.db (db shared giữ nguyên — side orca không đổi).

scoped_task_ids(org_id) trả tập ticket_id + task_id thuộc org — mọi consumer
lọc theo tập này trước khi trả dữ liệu. Cross-tenant = DENY (không có trong
tập → không trả)."""
from __future__ import annotations

from typing import Any

from services.api.harness_watch import _rows


def scoped_ticket_ids(org_id: str) -> set[str]:
    """Ticket ids thuộc org — nguồn portal PG (nguồn sự thật mapping)."""
    return {r["id"] for r in _rows(
        "SELECT id FROM tickets WHERE org_id=%s", (org_id,))}


def filter_tasks_for_org(tasks: list[dict[str, Any]], org_id: str) -> list[dict[str, Any]]:
    """Lọc task orchestration theo ticket root thuộc org. Task không map được
    ticket nào của org → LOẠI (DENY-by-default, cross-tenant không lộ)."""
    ids = scoped_ticket_ids(org_id)
    out = []
    for t in tasks:
        title = t.get("task_title") or ""
        tid = ""
        if title.startswith("TICKET tk_"):
            tid = title.split(":", 1)[0].replace("TICKET", "").strip()
        else:
            tid = title.split("/", 1)[0] if "/" in title else ""
        if tid and tid in ids:
            out.append(t)
    return out
