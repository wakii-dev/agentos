"""Portal v2 full-data validation start and status endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from .auth import Principal, current_principal
from ._intake_routes_helpers import _require_intake_session

router = APIRouter(prefix="/v2/setup", tags=["portal-v2"])


@router.post("/teams/{session_id}/full-validate")
async def v2_full_validate_start(
    session_id: str, p: Principal = Depends(current_principal)
) -> dict:
    """Start full-data validation for a persisted v2 team definition."""
    tenant_id, store, sess = _require_intake_session(session_id, p)
    from ._intake_routes_helpers import _INTAKE_SPEC_KEY
    from ._v2_full_validate import start_full_validate

    spec = sess.get(_INTAKE_SPEC_KEY)
    definition = spec.get("definition") if isinstance(spec, dict) else None
    if not isinstance(definition, dict) or not definition:
        return {"ok": False, "error": "NO_PERSISTED_TEAM",
                "message_vi": "Chưa có đội đã dựng để kiểm chứng toàn bộ."}
    return start_full_validate(store, session_id, tenant_id, p.username, sess)


@router.get("/teams/{session_id}/full-validate")
async def v2_full_validate_status(
    session_id: str, p: Principal = Depends(current_principal)
) -> dict:
    """Read the durable full-data validation result or its idle state."""
    _tenant_id, _store, sess = _require_intake_session(session_id, p)
    full_validation = (sess.get("v2_setup") or {}).get("full_validation")
    if not isinstance(full_validation, dict) or not full_validation:
        return {"ok": True, "data": {"status": "idle"}}
    from ._v2_full_validate_state import validation_signature

    if full_validation.get("input_signature") != validation_signature(sess):
        return {"ok": True, "data": {"status": "idle"}}
    return {"ok": True, "data": full_validation}
