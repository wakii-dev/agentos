"""Mode-B trial session gate — the same keyed producer, the same 409 envelope.

MR !394 package 2B (operation 3). Before this, a real (Mode B) trial replayed the taught
recording with whatever login session was bound at capture time: a dead session degraded
the agent to ``simulated`` (a misleading "we could not run it for real" instead of the
true root "your portal login is gone"), and an unverifiable session was replayed anyway
and failed mid-chain on a login page.

The trial now runs the SAME gate the interactive and scheduled lanes run
(``session_run_gate.evaluate_session_gate``) and refuses with the SAME canonical 409
``application/problem+json`` (``SESSION_EXPIRED`` / ``SESSION_NOT_READY`` + the required
top-level ``session_outcomes[]``) BEFORE ``run_real_trial`` executes — so no replay, no
browser-pool work and no trial dispatch happens on a session the harness cannot vouch for.

Bounded module (not inlined in ``routes_teams_trial``) so that route file stays inside the
400-LOC route budget.
"""
from __future__ import annotations

import logging

from ._run_session_gate import evaluate_run_session_gate, session_gate_problem

logger = logging.getLogger("agentops.api.routes_teams")


async def assert_trial_sessions_live(vault, session_keys, *, tenant_id: str, session_id: str) -> None:
    """Refuse a Mode-B trial whose bound login sessions are dead/unverifiable.

    ``session_keys`` is the capture-bound ``{session_key: agent_id}`` map (or any
    iterable of keys). An empty map is a PASS: those agents have no session to replay and
    the runner already reports them honestly as ``simulated``.
    """
    from ..runtime.session_run_gate import GateLane

    keys = sorted({k for k in (session_keys or ()) if k})
    if not keys:
        return
    verdict = await evaluate_run_session_gate(
        vault, keys, tenant_id=tenant_id, lane=GateLane.TRIAL
    )
    if not verdict.blocked:
        return
    logger.info(
        "trial %s refused before dispatch (%s): %s",
        session_id, verdict.code, ",".join(r.session_key for r in verdict.blocking),
    )
    raise session_gate_problem(verdict, resource_id=session_id, scope="team_creation")


__all__ = ["assert_trial_sessions_live"]
