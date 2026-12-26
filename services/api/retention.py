"""D2-HARNESS (tk_1c1c1de4ab) — retention flag per org (harness side).

Harness chỉ ĐÁNH DẤU rows cũ hơn hot window (tickets.retention_flagged_at)
— purge/move out-of-process side wakii (layering: flag semantics ở đây,
job bên ngoài đọc flag + config qua GET /orgs/{id}/settings)."""
from __future__ import annotations

import time
from typing import Any

_last_run_day: str | None = None


def org_retention_cfg(org_id: str) -> dict[str, Any]:
    from services.api.harness_watch import _rows

    rows = _rows("SELECT retention FROM org_settings WHERE org_id=%s", (org_id,))
    cfg = rows[0]["retention"] if rows else {}
    if isinstance(cfg, str):
        import json
        try:
            cfg = json.loads(cfg)
        except ValueError:
            cfg = {}
    return cfg or {}


async def flag_old_rows() -> int:
    """Flag tickets cũ hơn task_days (per org có config). Trả số row flag
    mới. Day-gate: chỉ chạy 1 lần/ngày (tick gọi mỗi nhịp, hàm tự chặn)."""
    global _last_run_day
    today = time.strftime("%Y-%m-%d")
    if _last_run_day == today:
        return 0
    _last_run_day = today
    from services.api.harness_watch import _rows
    from services.api.orgs import _exec

    orgs = _rows(
        "SELECT org_id, retention FROM org_settings WHERE retention::text != '{}'::text"
    )
    total = 0
    for row in orgs:
        cfg = row["retention"]
        if isinstance(cfg, str):
            import json
            try:
                cfg = json.loads(cfg)
            except ValueError:
                continue
        days = int(cfg.get("task_days") or 0)
        if days <= 0:
            continue
        cutoff = int((time.time() - days * 86400) * 1000)
        before = _rows(
            "SELECT count(*) AS n FROM tickets WHERE org_id=%s "
            "AND created_at < %s AND retention_flagged_at IS NULL",
            (row["org_id"], cutoff),
        )
        n = before[0]["n"] if before else 0
        if n:
            _exec(
                "UPDATE tickets SET retention_flagged_at=%s "
                "WHERE org_id=%s AND created_at < %s AND retention_flagged_at IS NULL",
                (int(time.time() * 1000), row["org_id"], cutoff),
            )
            total += n
    return total
