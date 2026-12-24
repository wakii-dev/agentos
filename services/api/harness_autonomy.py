"""Autonomy mode (tk_36db086ca2) — opt-in per org, B chốt 2026-12-24.

Org bật `autonomy_bypass_gate` → pending plan-gates CỦA ORG ĐÓ được
auto-approve portal-side qua seam team-orch (đóng marker + approve DB +
emit plan.approved). Worker KHÔNG tự duyệt own gate (fence P0-2 giữ nguyên);
gate không nhãn [TICKET:tk_*] bỏ qua (conservative — không biết chủ org);
audit gate_decisions ghi 'autonomy mode'; watchdog KHÔNG tắt.
Tách module riêng cho đúng 500-LOC guardrail của harness_watch.
"""
from __future__ import annotations

import asyncio
import logging
import re

from services.api.bot_detail import OrcaRpcError, _ro_rows, _team_chat_db
from services.api.orgs import _rows

logger = logging.getLogger(__name__)


async def _autonomy_resolve_pending_gates() -> None:
    orgs_on = {
        r["id"] for r in _rows(
            "SELECT id FROM organizations WHERE autonomy_bypass_gate")
    }
    if not orgs_on:
        return
    for g in _ro_rows(
        _team_chat_db(),
        "SELECT id, plan, worktree FROM gates WHERE status='pending' AND kind='plan'",
    ):
        m = re.search(r"\[TICKET:(tk_[0-9a-f]+)\]", g["plan"] or "")
        if not m:
            continue
        trows = _rows("SELECT org_id FROM tickets WHERE id=%s", (m.group(1),))
        if not trows or trows[0]["org_id"] not in orgs_on:
            continue
        from services.api.company_gates import _resolve_via_team_orch
        from services.api.harness_watch import record_gate_decision

        try:
            await _resolve_via_team_orch(g["worktree"])
        except (OrcaRpcError, asyncio.TimeoutError, RuntimeError) as exc:
            logger.warning("autonomy resolve gate %s lỗi (tick sau thử lại): %s",
                           g["id"], exc)
            continue
        record_gate_decision(g["id"], m.group(1), "autonomy", "approved",
                             "autonomy mode (tk_36db086ca2)")


async def autonomy_tick_loop(interval_s: float = 15.0) -> None:
    while True:
        await asyncio.sleep(interval_s)
        try:
            await _autonomy_resolve_pending_gates()
        except (OrcaRpcError, asyncio.TimeoutError, RuntimeError) as exc:
            logger.warning("autonomy tick lỗi (tick sau thử lại): %s", exc)
