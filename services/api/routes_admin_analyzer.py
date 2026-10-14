"""Admin per-tenant job-analyzer mode API (teams-unified-flow R-04 / R-14, Lane B).

Lets a ``platform.admin`` read and set the per-tenant ANALYZER MODE — whether the
teams/new requirement analyzer (``job_analyzer``) runs the LLM, the deterministic
rule heuristic, or auto (LLM with rule fallback). The mode is a 3-way string enum, so
it has its OWN endpoint rather than riding the boolean admin-flags registry.

  - ``GET  /admin/analyzer-mode?tenant_id=<slug>`` — effective mode + source        [R-14]
  - ``PUT  /admin/analyzer-mode``                  — set the mode for a tenant       [R-14]

SECURITY MODEL (mirrors routes_admin_flags §4.2): deny-by-default — both endpoints
are gated to the admin-class permission ``admin_flags.manage``. The admin is
cross-tenant, so the TARGET tenant comes from the request (``?tenant_id=`` / body
``tenant_id``), NOT ``tenant_of(admin)``. Writes are whitelisted to the valid modes
(an unknown mode → 400, never an arbitrary ``tenant_config`` write) and the PUT emits
an ``admin.analyzer_mode.set`` audit event carrying actor + target tenant + mode. All
SQL is parameterised by the shared ``tenant_config_store`` helper.

Resolution of the EFFECTIVE value (read path + the analyzer itself) lives in
``config.analyzer_mode`` (tenant_config override → env → Settings default) — this route
only stores the per-tenant override; it never re-implements the precedence.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem
from ._admin_helpers import normalize_tenant_slug_or_problem
from .config import ANALYZER_MODES, analyzer_mode, analyzer_mode_source
from ..runtime.tenant_config_store import get_value, set_value

router = APIRouter(tags=["admin-analyzer"])

#: The ``tenant_config`` key the per-tenant analyzer-mode override is stored under —
#: the SAME key ``config_flags.analyzer_mode`` resolves (single source, no drift).
_ANALYZER_MODE_KEY = "analyzer.mode"


def _get_store():
    from .app import get_store
    return get_store()


class SetAnalyzerModeBody(BaseModel):
    tenant_id: str
    mode: str


def _normalize_tenant(tenant_id: str) -> str:
    """Validate + normalise the target tenant slug (canonical 422 on a bad slug)."""
    return normalize_tenant_slug_or_problem(tenant_id)


def _resolve_mode(store, tenant_id: str) -> dict:
    """Resolve the effective analyzer mode + source for ``tenant_id``.

    source ∈ {tenant|env|default}: a per-tenant ``tenant_config`` override wins; else
    the env global; else the Settings default — the SAME precedence
    ``config.analyzer_mode`` enforces (this route never re-implements it). A stored value
    that is no longer a valid mode is treated as "no override" by the resolver, so the
    effective value falls through to env/default (never a stale/invalid mode)."""
    raw = get_value(store, tenant_id, _ANALYZER_MODE_KEY)
    normalized = (raw or "").strip().lower()
    if normalized in ANALYZER_MODES:
        return {
            "tenant_id": tenant_id,
            "mode": normalized,
            "source": "tenant",
            "modes": list(ANALYZER_MODES),
        }
    # No (valid) per-tenant override → the env/Settings effective value + which layer.
    return {
        "tenant_id": tenant_id,
        "mode": analyzer_mode(tenant_id=tenant_id),
        "source": analyzer_mode_source(),
        "modes": list(ANALYZER_MODES),
    }


@router.get("/admin/analyzer-mode")
async def get_analyzer_mode(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(require_permission("admin_flags.manage")),
) -> dict:
    """The effective analyzer mode + source for the given tenant (platform admin only).
    ``tenant_id`` is required — admin is cross-tenant so the target is explicit, never
    inferred from the admin's own chain."""
    norm = _normalize_tenant(tenant_id)
    return _resolve_mode(_get_store(), norm)


@router.put("/admin/analyzer-mode")
@canonical_errors("UNKNOWN_ANALYZER_MODE", "VALIDATION_ERROR")
async def set_analyzer_mode(
    body: SetAnalyzerModeBody,
    p: Principal = Depends(require_permission("admin_flags.manage")),
) -> dict:
    """Set the analyzer mode for one tenant (platform admin only)."""
    mode = (body.mode or "").strip().lower()
    if mode not in ANALYZER_MODES:
        raise workflow_problem(
            "UNKNOWN_ANALYZER_MODE",
            detail=f"Chế độ analyzer '{body.mode}' không hợp lệ. Các chế độ hợp lệ: {sorted(ANALYZER_MODES)}.",
            detail_en=f"Analyzer mode '{body.mode}' is not valid. Valid modes: {sorted(ANALYZER_MODES)}.",
            resolution=f"Chọn một trong các chế độ: {sorted(ANALYZER_MODES)}.",
            resolution_en=f"Choose one of: {sorted(ANALYZER_MODES)}.",
            scope="admin_flags", phase="admin",
            phase_label="Cấu hình analyzer", phase_label_en="Analyzer configuration",
            step_name="Đặt chế độ analyzer", step_name_en="Set analyzer mode",
            step_task="Chọn chế độ analyzer hợp lệ.",
            step_task_en="Select a valid analyzer mode.",
            field="mode",
        )
    norm = _normalize_tenant(body.tenant_id)
    store = _get_store()
    set_value(store, norm, _ANALYZER_MODE_KEY, mode)
    store.audit(
        event_type="admin.analyzer_mode.set", actor=p.username,
        payload={"tenant_id": norm, "mode": mode},
    )
    return _resolve_mode(store, norm)
