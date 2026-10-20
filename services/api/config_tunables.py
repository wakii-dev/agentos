"""Per-tenant business tunables → ``tenant_config`` SoT (config-sot P3, §3C).

Non-boolean business tunables (bottleneck signal weights, goal status tolerance)
and the per-tenant reporting timezone resolve from the ``tenant_config`` table
(or the ``tenants`` registry for the TZ) with the central ``Settings`` value as
the default. Per-tenant wins; an unset/malformed value falls through to the
default. These live here (re-exported by ``config.py``) to keep ``config.py`` the
single import surface while bounding its size.

DB-free at import: the stores are lazy-imported INSIDE each accessor, and any
DB/import error falls through to the default — a tunable read never raises into
its caller (mirrors ``config._tenant_flag_override``). The boolean feature flags
stay in ``config.py`` because they own the env reads (single env home); these
tunables read no env, only ``tenant_config`` → ``Settings`` default.
"""
from __future__ import annotations

from .config_flag_overrides import settings  # lazy handle — no import-time edge to config

# Default reporting/schedule timezone (matches the tenants DDL column default and
# tenant_registry._DEFAULT_TIMEZONE).
_DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"


def _tenant_config_value(key: str, tenant_id: str) -> str | None:
    """Return a raw per-tenant ``tenant_config`` string for ``key``, or ``None``
    when unset / on any store error. Lazy-imports the store so config stays
    DB-free; any error → ``None`` (fall through to the default)."""
    try:
        from services.api.app import get_store
        from services.runtime.tenant_config_store import get_value

        return get_value(get_store(), tenant_id, key)
    except Exception:  # noqa: BLE001 - fail-through to default; tunable is best-effort
        return None


def _tenant_float(key: str, tenant_id: str | None, default: float) -> float:
    """Per-tenant float tunable: ``tenant_config[key]`` → ``default``. A malformed
    stored value falls through to ``default`` (never raises into the caller)."""
    if tenant_id:
        raw = _tenant_config_value(key, tenant_id)
        if raw is not None:
            try:
                return float(raw)
            except (TypeError, ValueError):
                return default
    return default


def _tenant_int(key: str, tenant_id: str | None, default: int) -> int:
    """Per-tenant int tunable: ``tenant_config[key]`` → ``default``. Malformed →
    ``default``."""
    if tenant_id:
        raw = _tenant_config_value(key, tenant_id)
        if raw is not None:
            try:
                return int(raw)
            except (TypeError, ValueError):
                return default
    return default


# ── Bottleneck-diagnosis / goal tunables (config-sot P3 → tenant_config) ─────
# Per-tenant ``tenant_config`` override → Settings default. The diagnosis/goals
# routes pass the caller's tenant so a tenant can tune its bottleneck signal
# weighting / SLA / goal tolerance without a redeploy.

def bottleneck_weight_wait(tenant_id: str | None = None) -> float:
    """Composite weight for the *wait* signal (``bottleneck.weight_wait``)."""
    return _tenant_float("bottleneck.weight_wait", tenant_id,
                         float(getattr(settings, "bottleneck_weight_wait", 0.40)))


def bottleneck_weight_escalation(tenant_id: str | None = None) -> float:
    """Composite weight for the *escalation* signal (``bottleneck.weight_escalation``)."""
    return _tenant_float("bottleneck.weight_escalation", tenant_id,
                         float(getattr(settings, "bottleneck_weight_escalation", 0.25)))


def bottleneck_weight_retry(tenant_id: str | None = None) -> float:
    """Composite weight for the *retry* signal (``bottleneck.weight_retry``)."""
    return _tenant_float("bottleneck.weight_retry", tenant_id,
                         float(getattr(settings, "bottleneck_weight_retry", 0.20)))


def bottleneck_weight_blocked(tenant_id: str | None = None) -> float:
    """Composite weight for the *blocked* signal (``bottleneck.weight_blocked``)."""
    return _tenant_float("bottleneck.weight_blocked", tenant_id,
                         float(getattr(settings, "bottleneck_weight_blocked", 0.15)))


def bottleneck_min_sample(tenant_id: str | None = None) -> int:
    """Min sample size below which a bottleneck row is flagged low_confidence
    (``bottleneck.min_sample``)."""
    return _tenant_int("bottleneck.min_sample", tenant_id,
                       int(getattr(settings, "bottleneck_min_sample", 5)))


def bottleneck_pending_sla_hours(tenant_id: str | None = None) -> float:
    """Pending-gate at-risk SLA in hours (``bottleneck.pending_sla_hours``)."""
    return _tenant_float("bottleneck.pending_sla_hours", tenant_id,
                         float(getattr(settings, "bottleneck_pending_sla_hours", 24.0)))


def goal_status_tolerance(tenant_id: str | None = None) -> float:
    """Goal status tolerance band as a fraction of |target - baseline|
    (``goal.status_tolerance``)."""
    return _tenant_float("goal.status_tolerance", tenant_id,
                         float(getattr(settings, "goal_status_tolerance", 0.10)))


# ── LLM feature→tier override (sot-closeout A1, §3 Part A → tenant_config) ────
# The per-feature model tier (light/standard/heavy) that ``llm_service`` routes a
# call to when ``model_tier='auto'``. The code map (``llm_service._FEATURE_TIER``)
# is the default; a tenant may override one feature's tier via the
# ``llm.feature_tier.<feature>`` tenant_config key (admin-tunable, no redeploy).

_VALID_LLM_TIERS = frozenset({"light", "standard", "heavy"})


def llm_feature_tier(feature: str, default_tier: str, tenant_id: str | None = None) -> str:
    """Resolve the model tier for an LLM ``feature``.

    ``tenant_config['llm.feature_tier.<feature>']`` (when set to a valid tier) wins;
    otherwise ``default_tier`` (the code map value). A malformed / unknown-tier
    stored value falls through to ``default_tier`` — never raises into the caller,
    so a config typo can never break model routing (mirrors the other tunables)."""
    if tenant_id:
        raw = _tenant_config_value(f"llm.feature_tier.{feature}", tenant_id)
        if raw is not None:
            norm = raw.strip().lower()
            if norm in _VALID_LLM_TIERS:
                return norm
    return default_tier


# ── Per-chain integration URLs (sot-closeout A1, §3 Part A → tenant_config) ───
# The BI / portal / CQT / e-invoice URLs P5 centralized into ``config_infra`` env
# accessors become tenant_config-overridable: a tenant may point a chain client at
# its own endpoint via the ``integration.<name>_url`` key (admin-tunable, no
# redeploy), with the env/code value as the default. Per-tenant wins; unset → env.

def integration_url(name: str, default: str, tenant_id: str | None = None) -> str:
    """Resolve a per-chain integration URL.

    ``tenant_config['integration.<name>_url']`` (when set, non-empty) wins; otherwise
    ``default`` (the env/code value the caller passes from ``config_infra``). A blank
    tenant or unset value falls back to ``default`` — never raises into the caller
    (a config read error → ``default``), so a chain client always has a URL."""
    if tenant_id:
        raw = _tenant_config_value(f"integration.{name}_url", tenant_id)
        if raw is not None:
            val = raw.strip()
            if val:
                return val
    return default


# ── Tenant timezone (config-sot P3 / fix B5 → tenants.timezone) ───────────────

def tenant_timezone(tenant_id: str | None = None) -> str:
    """Resolve a tenant's reporting/schedule timezone.

    Resolution: ``tenants.timezone`` (via the tenant registry) → the
    ``Asia/Ho_Chi_Minh`` default. Used by the reporting/schedule sites that have
    a tenant in scope (rollup/metrics/diagnosis windows + schedule default);
    purely-infra TZ uses keep the literal default. The registry is lazy-imported
    and any error falls through to the default, so a transient DB issue never
    breaks a report.
    """
    if not tenant_id:
        return _DEFAULT_TIMEZONE
    try:
        from services.runtime import tenant_registry

        row = tenant_registry.get_tenant(tenant_id)
    except Exception:  # noqa: BLE001 - fail-through to default; TZ is best-effort
        return _DEFAULT_TIMEZONE
    if row:
        tz = (row.get("timezone") or "").strip()
        if tz:
            return tz
    return _DEFAULT_TIMEZONE
