"""Session liveness probe — ``POST /sessions/{session_id}/probe``.

Split out of ``routes_sessions.py`` (code-health 400-LOC route guardrail, MR394
package 2A.1). Behaviour-preserving move: identical path, identical
``sessions.manage`` dependency, identical rate-limit constants and ordering
(metadata 404 → revoked short-circuit → per-session cooldown → per-tenant burst →
probe), identical response envelope. Shared accessors (``_get_vault`` /
``_vault_tenant``) are imported from ``routes_sessions`` so the vault singleton
(and its test reset via ``routes_sessions._vault_instance = None``) stays shared.

MR394 package 2B (operation 3) migrated the verdict itself to the ONE keyed typed
producer (``session_outcome.probe_session_outcome_for_key``). The envelope stays
``{ok: true, data: ProbeOutcome}`` — the historical ``{ok,data}`` wrapper is preserved
for this route and the typed client keeps unwrapping exactly ``data`` — but ``data`` is
now the six required, non-null fields (``session_key`` · ``status`` · ``reason`` ·
``checked_at`` · ``target_source`` · ``evidence_kind``). There is **no** ``alive`` field
on either side: a boolean cannot express ``unknown``, which is exactly the state that
used to be misread as "alive".
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from ._teams_rate_limit import check_tenant_limit, consume_probe_bypass
from .auth import Principal, require_permission
from .errors import workflow_problem
from .routes_sessions import _get_vault, _vault_tenant

# Pure pydantic contract (no browser/playwright import chain) — safe at module import.
from services.runtime.session_probe_types import ProbeOutcome

logger = logging.getLogger("agentops.api.routes_sessions")

router = APIRouter(tags=["sessions"])

# TD-0056: on-demand ground-truth portal liveness probe for ONE session, so the
# /sessions badge can reflect portal truth (not just DB metadata). Each probe spins
# a real browser (browser-pool-aware via the keyed producer) → rate-limited per session.
_PROBE_COOLDOWN_S = 20
# Per-tenant probe burst cap (probes/minute) — safety valve across sessions.
_PROBE_TENANT_BURST = 20


@router.post("/sessions/{session_id}/probe")
async def probe_session(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Probe whether a captured session is still logged in AT THE PORTAL right now
    (TD-0056). Resolves the ONE keyed producer — opens the portal with the stored
    ``storage_state`` under the single monotonic probe policy and returns the typed
    ``ProbeOutcome``; a dead verdict marks the session expired so the metadata badge
    converges too, while an ``unknown`` verdict never writes status. Rate-limited per
    session (1 / _PROBE_COOLDOWN_S) because each probe launches Chromium. A revoked
    session answers from metadata without spinning a browser."""
    vault = _get_vault()
    tid = _vault_tenant(p)
    meta = vault.read_meta(session_id, tenant_id=tid)
    if not meta:
        raise workflow_problem(
            "SESSION_NOT_FOUND",
            detail="Không tìm thấy phiên đăng nhập.",
            detail_en="Login session not found.",
            resolution="Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
            resolution_en="Check again or reload the login session list.",
            scope="session", resource_id=session_id,
        )
    # Cheap verdict first — a revoked session is dead by definition, no browser needed.
    # The keyed producer's metadata gate decides that BEFORE it touches the pool, so the
    # short-circuit reuses the one producer instead of re-deriving the classification
    # here (and stays outside the rate limits, exactly as before).
    if meta.get("revoked"):
        return _envelope(await _probe(vault, session_id, tid))
    # Rate-limit: 1 probe / cooldown / session — each probe launches Chromium, so a
    # hammering user or auto-refreshing FE must not be able to spin browsers unbounded.
    # TD-0077: a mandatory post-apply re-probe carries a ONE-TIME bypass grant (the
    # remediation apply JUST proved this destination alive/VERIFIED through the ONE session
    # gate), so skip the per-session cooldown for that single probe instead of rejecting it
    # with a false 429. The per-tenant burst cap below still applies (defense-in-depth).
    if not consume_probe_bypass(tid, session_id) and not check_tenant_limit(
        tid, f"session_probe:{session_id}", 1, _PROBE_COOLDOWN_S
    ):
        raise HTTPException(
            429,
            "Vừa kiểm tra phiên này xong — vui lòng đợi ít giây rồi thử lại.",
        )
    # Per-tenant burst cap (defense-in-depth): even across DIFFERENT sessions, bound
    # concurrent browser spins from one tenant. High enough for legit multi-session
    # verification, low enough to prevent a runaway; a pool/navigation failure is typed
    # ``unknown`` by the producer (never "alive"), so this degrades safely.
    if not check_tenant_limit(tid, "session_probe:_tenant_burst", _PROBE_TENANT_BURST, 60):
        raise HTTPException(
            429,
            "Đang kiểm tra quá nhiều phiên cùng lúc — vui lòng đợi một chút rồi thử lại.",
        )
    return _envelope(await _probe(vault, session_id, tid))


async def _probe(vault, session_id: str, tenant_id: str) -> ProbeOutcome:
    """Resolve the ONE keyed producer for this session and log the typed verdict."""
    from services.runtime.session_outcome import probe_session_outcome_for_key

    outcome = await probe_session_outcome_for_key(vault, session_id, tenant_id=tenant_id)
    logger.info(
        "probed session %s → %s/%s (%s)",
        session_id, outcome.status.value, outcome.reason.value, outcome.evidence_kind.value,
    )
    return outcome


def _envelope(outcome: ProbeOutcome) -> dict:
    """The frozen probe envelope: ``{ok: true, data: ProbeOutcome}`` (no ``alive``)."""
    return {"ok": True, "data": outcome.model_dump(mode="json")}
