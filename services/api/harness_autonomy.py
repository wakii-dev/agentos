"""Autonomy mode — kept as a lightweight server-side hook after team-chat removal.

Gate decisions now flow exclusively through Harness DAG + Neon `gate_decisions`
with human `decided_by` attribution. No SQLite team-chat plan-gates remain.
"""
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


async def _autonomy_resolve_pending_gates() -> None:
    # Single-spine policy: Harness DAG gates require explicit human approval
    # via the Ticket Timeline & Gate Approval flow.
    return None


async def autonomy_tick_loop(interval_s: float = 60.0) -> None:
    while True:
        await asyncio.sleep(interval_s)
        try:
            await _autonomy_resolve_pending_gates()
        except Exception as exc:  # noqa: BLE001
            logger.warning("autonomy tick lỗi (tick sau thử lại): %s", exc)
