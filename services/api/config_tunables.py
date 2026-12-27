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
stay in ``config.py`` because they own the env reads (single env home); the
per-tenant tunables above read no env, only ``tenant_config`` → ``Settings`` default.

Env reads: the KB ingest/serve knobs at the BOTTOM of this module (ported from v2
``frt-aix-bo`` @ ``a51e47ba``, spec ``kb-v2-port`` T-3 / R-23) are worker-process or
platform bounds that resolve env → code default today. Env only SEEDS them: the typed
admin registry + DB override (spec T-16) takes over resolution later. Env reads are
permitted here by ``lint-guardrails.sh::is_config_file`` (``*config_tunables.py``).
"""
from __future__ import annotations

import os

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


def env_source(name: str) -> str:
    """``"env"`` when the env var ``name`` is set (non-blank), else ``"default"``.

    One generic "which layer seeded this" probe for the typed admin settings registry
    (``runtime.kb_settings_store``, spec kb-v2-port T-16): it lets the admin page say
    whether a KB knob's seed came from the deploy or from the code default without a
    per-key ``*_source`` function, and keeps the env read inside a config module."""
    raw = os.environ.get(name)
    return "env" if raw is not None and raw.strip() else "default"


def _at_least_one(name: str, default: int) -> int:
    """An env integer clamped to ``>= 1``; unset or junk → ``default``.

    Every caller turns the value into a semaphore or a slice bound, where ``0``
    would stall or silently empty the pipeline — junk degrades to ``1``, never 0."""
    raw = os.environ.get(name)
    if raw is not None:
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    return max(1, int(default))


# ── KB embedding endpoint (kb-v2-port T-8 / R-6) ─────────────────────────────
# Only read when ``AGENTOS_EMBEDDING_BACKEND=openai_compat`` (vLLM ``/v1/embeddings``
# on GPU card #2). Backend / model / dim stay in ``config_flags`` (unchanged homes).
# No localhost default (the ``config_llm._LLM_NO_DEFAULT_BASE_URL_TIERS`` posture): an
# HTTP backend with no endpoint fails loud in ``knowledge.embedding``.


def get_embedding_base_url() -> str:
    """Embedding endpoint base url (``AGENTOS_EMBEDDING_BASE_URL``); ``''`` = unset.
    Carries the server prefix — ``http://<vllm-service>:8000/v1`` (→ ``/v1/embeddings``)."""
    return os.environ.get("AGENTOS_EMBEDDING_BASE_URL", "").strip()


def get_embedding_api_key() -> str:
    """Bearer key for the embedding endpoint (``AGENTOS_EMBEDDING_API_KEY``, a SECRET —
    env/vault only, never logged); ``''`` = send no ``Authorization`` header."""
    return os.environ.get("AGENTOS_EMBEDDING_API_KEY", "").strip()


def get_embedding_local_files_only() -> bool:
    """``HF_HUB_OFFLINE`` read at CALL time (huggingface_hub parses it once at import, so a
    later setenv was ignored, #1614): truthy ⇒ the local model loads from the baked cache
    only and a missing/mismatched bake fails loud — never a hub download."""
    return os.environ.get("HF_HUB_OFFLINE", "").strip().upper() in {"1", "ON", "YES", "TRUE"}

KB_EVAL_PASSWORD_ENV = "KB_CHECK_PASSWORD"


def get_kb_eval_auth_env() -> dict[str, str]:
    """The env slice ``resolve_password(..., env)`` consults; ``''`` = unset."""
    return {KB_EVAL_PASSWORD_ENV: os.environ.get(KB_EVAL_PASSWORD_ENV) or ""}


# Run bounds (map fan-out ceiling + breaker), artifact retention, teach lesson seeds and the
# work-intake duplicate τ live in ``config_run_limits`` (size budget); re-exported so the
# import path is unchanged.
from .config_run_limits import (  # noqa: E402,F401  (re-export)
    ARTIFACT_RETENTION_DAYS_DEFAULT,
    MAP_BREAKER_CONSECUTIVE_DEFAULT,
    MAP_MAX_ROWS_DEFAULT,
    TEACH_LESSON_IDLE_TIMEOUT_MIN_DEFAULT,
    TEACH_LESSON_TOKEN_BUDGET_DEFAULT,
    WORK_INTAKE_DUP_TAU_STRONG_DEFAULT,
    WORK_INTAKE_DUP_TAU_WARN_DEFAULT,
    get_artifact_retention_days,
    get_map_breaker_consecutive,
    get_map_max_rows,
    get_teach_lesson_idle_timeout_min,
    get_teach_lesson_token_budget,
    get_ticket_poll_summary_prefixes,
    get_work_intake_dup_tau_strong,
    get_work_intake_dup_tau_warn,
    is_test_ticket_env,
    use_test_cadence,
)


def tick_interval_s() -> float:
    """(tk_508ff2bdc8) Harness tick loop interval — ``AGENTOS_TICK_INTERVAL_S`` (giây)."""
    return float(os.environ.get("AGENTOS_TICK_INTERVAL_S", "30"))


def cleanup_decided_by() -> str:
    """(D1-P2 tk_37e0947a30) decided_by cho auto-clean thật — AGENTOS_CLEANUP_DECIDED_BY."""
    return os.environ.get("AGENTOS_CLEANUP_DECIDED_BY", "").strip()


def get_env_value(key: str) -> str:
    """Đọc env key bất kỳ qua config allowlist (D1-P2 seam cho seams ngoài core)."""
    import os

    return os.environ.get(key, "")
