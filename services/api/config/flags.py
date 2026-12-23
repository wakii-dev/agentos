"""Feature-flag + policy env accessors (config-sot P5 split of config.py).

Extracted from ``config.py`` to keep that module under the 500-LOC guardrail
while preserving the single-env-home invariant: every flag still owns its
``os.environ`` read here (with a matching ``*_source()`` resolver), and config.py
re-exports each name so callers keep importing from ``services.api.config``.

Behavior is identical to the prior in-config definitions:
  * each accessor reads ``os.environ`` at CALL time (deploy + test monkeypatch),
  * the per-tenant resolution chain (tenant_config override → env → Settings/default)
    is unchanged, and ``_tenant_flag_override`` lazy-imports the store so this
    module — like config.py — pulls in no DB layer at import.

``settings`` is the lazy handle from ``config_flag_overrides`` (resolved at call
time), so this module is import-order safe even when a caller imports it before
``config`` (see ``config_flag_overrides._LazySettings``).
"""
from __future__ import annotations

import os

from services.api.config.flag_overrides import settings  # lazy handle — no import-time edge to config


def rbac_parameterized_enabled(*, tenant_id: str | None = None) -> bool:
    """Cutover flag: enforce the PARAMETERIZED authz model (skill_type ×
    domain-assignment) instead of legacy composite roles (role-parameterization
    P0 §D-4). While OFF, the evaluator still computes both decisions and emits
    the shadow-discrepancy metric — flipping this only changes which decision is
    ENFORCED, so rollback is instant.

    Resolution: per-tenant ``tenant_config`` override (``rbac.parameterized``)
    → env ``RBAC_PARAMETERIZED`` → default ``false`` (legacy). Per-tenant wins —
    cutover is per-tenant by design (spec R-04)."""
    if tenant_id:
        override = _tenant_flag_override("rbac.parameterized", tenant_id)
        if override is not None:
            return override
    return os.environ.get("RBAC_PARAMETERIZED", "false").lower() == "true"


def rbac_parameterized_source() -> str:
    """Which non-tenant layer supplies ``rbac_parameterized_enabled`` when no
    per-tenant override is set (drives the FE source badge)."""
    return "env" if os.environ.get("RBAC_PARAMETERIZED") is not None else "default"


def ff_rerun_skill_enabled(*, tenant_id: str | None = None) -> bool:
    """Feature flag ``FF_RERUN_SKILL``: tenant override under the admin-registry key
    ``ff.rerun_worker`` (then legacy ``ff.rerun_skill``, logged; TD-0619) → env → default."""
    if tenant_id:
        override = _tenant_flag_override("ff.rerun_worker", tenant_id)
        if override is None:
            override = _legacy_flag_override("ff.rerun_skill", "ff.rerun_worker", tenant_id)
        if override is not None:
            return override
    return os.environ.get("FF_RERUN_SKILL", "false").lower() == "true"


def ff_rerun_skill_source() -> str:
    """Which non-tenant layer supplies ``ff_rerun_skill_enabled`` when no
    per-tenant override is set: ``"env"`` if ``FF_RERUN_SKILL`` is set else
    ``"default"`` (drives the FE source badge)."""
    return "env" if os.environ.get("FF_RERUN_SKILL") is not None else "default"


def frtai_resubmit_live(*, tenant_id: str | None = None) -> bool:
    """Feature flag: execute the REAL e-invoice resubmit (``FRTAI_RESUBMIT_LIVE=1``)
    vs dry-run. Read dynamically (toggled per deploy/test).

    LIVE-ACTION (config-sot P3): resolves per-tenant ``tenant_config`` override
    (``frtai.resubmit_live``) → env → default. Per-tenant wins so an admin can
    enable the live tax-portal action for one tenant via the audited admin flags
    surface without a redeploy. Enabling it is guarded (audit + FE warning)."""
    if tenant_id:
        override = _tenant_flag_override("frtai.resubmit_live", tenant_id)
        if override is not None:
            return override
    return os.environ.get("FRTAI_RESUBMIT_LIVE") == "1"


def frtai_resubmit_live_source() -> str:
    """Source badge for ``frtai_resubmit_live`` with no per-tenant override:
    ``"env"`` if ``FRTAI_RESUBMIT_LIVE`` is set else ``"default"``."""
    return "env" if os.environ.get("FRTAI_RESUBMIT_LIVE") is not None else "default"


def frtai_cancel_live(*, tenant_id: str | None = None) -> bool:
    """Feature flag: execute the REAL e-invoice cancellation notice
    (``FRTAI_CANCEL_LIVE=1``) — the compensating ("undo") action that reverses a
    live resubmit. Dry-run by default; read dynamically per deploy/test.

    LIVE-ACTION (config-sot P3): per-tenant ``tenant_config`` override
    (``frtai.cancel_live``) → env → default. Per-tenant wins; guarded as above."""
    if tenant_id:
        override = _tenant_flag_override("frtai.cancel_live", tenant_id)
        if override is not None:
            return override
    return os.environ.get("FRTAI_CANCEL_LIVE") == "1"


def frtai_cancel_live_source() -> str:
    """Source badge for ``frtai_cancel_live`` with no per-tenant override:
    ``"env"`` if ``FRTAI_CANCEL_LIVE`` is set else ``"default"``."""
    return "env" if os.environ.get("FRTAI_CANCEL_LIVE") is not None else "default"


def get_embedding_backend() -> str:
    """Embedding backend (``AGENTOS_EMBEDDING_BACKEND``): 'local' (prod,
    sentence-transformers) or 'mock' (tests/CI). Read dynamically so the test
    harness can select the mock without sentence-transformers installed."""
    return os.environ.get("AGENTOS_EMBEDDING_BACKEND",
                          getattr(settings, "embedding_backend", "local"))


def get_embedding_model() -> str:
    """Embedding model id (``AGENTOS_EMBEDDING_MODEL``)."""
    return os.environ.get("AGENTOS_EMBEDDING_MODEL",
                          getattr(settings, "embedding_model", "intfloat/multilingual-e5-base"))


def get_embedding_model_revision() -> str | None:
    """Pinned HF revision of the embedding model (``AGENTOS_EMBEDDING_MODEL_REVISION``).
    The image bakes the model at this revision with ``HF_HUB_OFFLINE=1``, so the
    runtime must request the same revision; ``None`` = the hub's default branch."""
    rev = os.environ.get("AGENTOS_EMBEDDING_MODEL_REVISION",
                         getattr(settings, "embedding_model_revision", ""))
    return rev or None


def get_embedding_dim() -> int:
    """Embedding vector dimension (``AGENTOS_EMBEDDING_DIM``) — must match the model."""
    return int(os.environ.get("AGENTOS_EMBEDDING_DIM",
                              str(getattr(settings, "embedding_dim", 768))))


def get_retrieval_min_recall() -> float:
    """Min recall@k the retrieval eval gate requires (``AGENTOS_RETRIEVAL_MIN_RECALL``)."""
    return float(os.environ.get("AGENTOS_RETRIEVAL_MIN_RECALL",
                                str(getattr(settings, "retrieval_min_recall", 0.8))))


def get_retrieval_eval_k() -> int:
    """The ``k`` used by the retrieval eval gate (``AGENTOS_RETRIEVAL_EVAL_K``)."""
    return int(os.environ.get("AGENTOS_RETRIEVAL_EVAL_K",
                              str(getattr(settings, "retrieval_eval_k", 5))))


# ── Worker memory policy (Wave B2, R-06) ──────────────────────────────────────
# Defaults mirror the Settings fields; read dynamically so tests can override a
# single kind's TTL/cap via env without reconstructing Settings.
_MEMORY_POLICY_DEFAULTS: dict[str, tuple[int, int]] = {
    # kind: (ttl_seconds, cap_rows_per_worker); ttl<=0 means no time expiry.
    "short_term": (3600, 200),
    "episodic": (2592000, 1000),
    "semantic": (15552000, 5000),
    "procedural": (0, 500),
    "long_term": (31536000, 1000),
}


def get_memory_policy(kind: str) -> tuple[int, int]:
    """Return ``(ttl_seconds, cap_rows)`` for a memory ``kind``.

    ttl<=0 means the kind has no time-based expiry (still bounded by ``cap_rows``
    via LRU eviction). Reads env ``AGENTOS_MEMORY_TTL_<KIND>`` /
    ``AGENTOS_MEMORY_CAP_<KIND>`` first, then Settings, then the built-in
    default — so a single kind can be tuned without touching the others.
    """
    default_ttl, default_cap = _MEMORY_POLICY_DEFAULTS.get(kind, (0, 500))
    ku = kind.upper()
    ttl = int(os.environ.get(
        f"AGENTOS_MEMORY_TTL_{ku}",
        str(getattr(settings, f"memory_ttl_{kind}", default_ttl)),
    ))
    cap = int(os.environ.get(
        f"AGENTOS_MEMORY_CAP_{ku}",
        str(getattr(settings, f"memory_cap_{kind}", default_cap)),
    ))
    return ttl, cap


def get_memory_semantic_top_k() -> int:
    """Default top-k for semantic memory recall (``AGENTOS_MEMORY_SEMANTIC_TOP_K``)."""
    return int(os.environ.get("AGENTOS_MEMORY_SEMANTIC_TOP_K",
                              str(getattr(settings, "memory_semantic_top_k", 5))))


def get_memory_runtime_enabled(*, tenant_id: str | None = None) -> bool:
    """Kill-switch for live worker memory hooks (``AGENTOS_MEMORY_RUNTIME_ENABLED``).

    Default on. When off, the worker skips constructing/injecting the memory
    store so worker runs neither recall nor record memory (recall/record are
    opt-in + best-effort anyway; this lets ops disable the path entirely).

    Resolution (config-sot P3): per-tenant ``tenant_config`` override
    (``memory.runtime_enabled``) → env → Settings default. Per-tenant wins."""
    if tenant_id:
        override = _tenant_flag_override("memory.runtime_enabled", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_MEMORY_RUNTIME_ENABLED")
    if env is not None:
        return env.lower() == "true"
    return bool(getattr(settings, "memory_runtime_enabled", True))


def memory_runtime_enabled_source() -> str:
    """Source badge for ``get_memory_runtime_enabled`` with no per-tenant
    override: ``"env"`` if ``AGENTOS_MEMORY_RUNTIME_ENABLED`` is set else
    ``"default"``."""
    return "env" if os.environ.get("AGENTOS_MEMORY_RUNTIME_ENABLED") is not None else "default"


def fptchat_enabled(*, tenant_id: str | None = None) -> bool:
    """FPT Chat integration master switch (``AGENTOS_FPTCHAT_ENABLED``).

    Resolution (config-sot P3): per-tenant ``tenant_config`` override
    (``integrations.fptchat_enabled``) → env → Settings default. Per-tenant wins.
    Note: even when this resolves True, the notifier still requires a configured
    bot token / recipient (those stay env/Settings — secrets are not per-tenant
    flags here)."""
    if tenant_id:
        override = _tenant_flag_override("integrations.fptchat_enabled", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_FPTCHAT_ENABLED")
    if env is not None:
        return env.lower() == "true"
    return bool(getattr(settings, "fptchat_enabled", False))


def fptchat_enabled_source() -> str:
    """Source badge for ``fptchat_enabled`` with no per-tenant override."""
    return "env" if os.environ.get("AGENTOS_FPTCHAT_ENABLED") is not None else "default"


def fptchat_configured() -> bool:
    """True iff the FPT Chat integration has the credentials/endpoint it needs.

    ``fptchat_enabled`` is the *intent* switch; this is the *capability* check —
    a bot token is required to actually deliver. The personal settings page uses
    both so it can tell the TRUTH: a channel can be enabled-but-not-yet-configured
    (the org turned it on but the secret is not deployed). The bot token is a
    secret (env/Settings, never a per-tenant flag), so this takes no tenant arg."""
    return bool(getattr(settings, "fptchat_bot_token", ""))


def ai_synthetic_only(*, tenant_id: str | None = None) -> bool:
    """M1 dataset gate: when True, every AI call must operate on synthetic/demo
    data only (``AGENTOS_AI_SYNTHETIC_ONLY``, default TRUE).

    SECURITY-SENSITIVE: this is a data-egress guard. Disabling it (M2) lets the
    AI layer touch production data, so a per-tenant override is audited (the PUT
    audits). Resolution (config-sot P3): per-tenant ``tenant_config`` override
    (``ai.synthetic_only``) → env → default TRUE. Per-tenant wins.

    Routes the previously-scattered ``os.environ`` read in
    ``runtime/ai/dataset_gate.py`` through config.py (the single env owner)."""
    if tenant_id:
        override = _tenant_flag_override("ai.synthetic_only", tenant_id)
        if override is not None:
            return override
    return os.environ.get("AGENTOS_AI_SYNTHETIC_ONLY", "true").lower() in ("true", "1", "yes")


def ai_synthetic_only_source() -> str:
    """Source badge for ``ai_synthetic_only`` with no per-tenant override."""
    return "env" if os.environ.get("AGENTOS_AI_SYNTHETIC_ONLY") is not None else "default"


# ── Runtime store tiering (ADR-0031) ─────────────────────────────────────────

def get_vector_backend() -> str:
    """Selected VectorBackend implementation (``AGENTOS_VECTOR_BACKEND``).

    'pgvector' (default) | 'memory' (in-process, tests / fail-safe) | 'qdrant'
    (nhịp 2, metric-gated; not built yet). Read dynamically so a deploy/test can
    switch the serving backend without reconstructing Settings.
    """
    return os.environ.get("AGENTOS_VECTOR_BACKEND",
                          getattr(settings, "vector_backend", "pgvector"))


def get_store_tiering_enabled() -> bool:
    """Kill-switch for the serving-tier read paths (``AGENTOS_STORE_TIERING_ENABLED``).

    Default on. When off, vector search and short-term memory bypass the serving
    tier (VectorBackend factory still returns a backend, but the Redis cache layer
    is skipped) and read straight from Postgres — fail-safe degrade so a
    serving-tier outage never takes the runtime down.
    """
    env = os.environ.get("AGENTOS_STORE_TIERING_ENABLED")
    if env is not None:
        return env.lower() == "true"
    return bool(getattr(settings, "store_tiering_enabled", True))


# ── PII redaction global control (pii-redaction-coverage-backlog G7) ─────────

def redaction_enabled(*, tenant_id: str | None = None) -> bool:
    """Master kill-switch for the redact-before-send layer
    (``AGENTOS_REDACTION_ENABLED``). Default on. Read dynamically so a deploy or
    test can toggle the whole redaction layer without reconstructing Settings.

    SECURITY-SENSITIVE (config-sot P3): a per-tenant override can DISABLE PII
    masking, so it is never silent — the only write path (the admin flags PUT)
    audits every change. Resolution: per-tenant ``tenant_config`` override
    (``redaction.enabled``) → env → Settings default (TRUE). The per-tenant value
    wins only when explicitly set; the env/Settings default stays the floor for
    every tenant that has NOT set an override."""
    if tenant_id:
        override = _tenant_flag_override("redaction.enabled", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_REDACTION_ENABLED")
    if env is not None:
        return env.lower() == "true"
    return bool(getattr(settings, "redaction_enabled", True))


def redaction_enabled_source() -> str:
    """Source badge for ``redaction_enabled`` with no per-tenant override."""
    return "env" if os.environ.get("AGENTOS_REDACTION_ENABLED") is not None else "default"


def redaction_strict(*, tenant_id: str | None = None) -> bool:
    """Fail-closed redaction mode (``AGENTOS_REDACTION_STRICT``). When True, a
    path that would otherwise send raw text on an unredactable / unknown-policy
    surface MUST redact or refuse instead of sending unmasked PII. Default off so
    documented opt-outs keep their prior behavior. Read dynamically.

    SECURITY-SENSITIVE (config-sot P3): resolution per-tenant ``tenant_config``
    override (``redaction.strict``) → env → Settings default. A per-tenant
    override that ENABLES strict mode only tightens; the audited PUT records it."""
    if tenant_id:
        override = _tenant_flag_override("redaction.strict", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_REDACTION_STRICT")
    if env is not None:
        return env.lower() == "true"
    return bool(getattr(settings, "redaction_strict", False))


def redaction_strict_source() -> str:
    """Source badge for ``redaction_strict`` with no per-tenant override."""
    return "env" if os.environ.get("AGENTOS_REDACTION_STRICT") is not None else "default"


def intake_mask_open(*, tenant_id: str | None = None) -> bool:
    """R-08: whether the structured-intake EXTRACTION path (the BRD → LLM
    ``extract_intake`` call) leaves functional identifiers (account numbers, sender
    emails, usernames, join keys) INTACT instead of masking them. DEFAULT OFF —
    fail-SAFE: while OFF the existing identity redaction applies unchanged (PII is
    masked to the LLM).

    The user decided these identifiers are FUNCTIONAL PARAMETERS, not protectable
    PII — masking them corrupts the field-to-field mapping the intake produces. But
    relaxing a PII control is a deliberate, audited per-tenant security decision, so
    it is a flag (not a default), opted-in tenant-by-tenant via the admin flags
    surface (every toggle is audited; the FE warns it is security-sensitive).

    Scope: ONLY the intake-EXTRACTION redaction (BRD → LLM) respects this. The DATA
    files → dry-run path is local pandas (no LLM) and is unaffected; passwords / OTP
    are NEVER carried in prose (handled by the secure vault), regardless of this flag.

    Resolution order (admin-tenant-feature-flags R-3 / §4.4): per-tenant
    ``tenant_config`` override (``intake.mask_open``) → env ``AGENTOS_INTAKE_MASK_OPEN``
    → default ``False``. config.py stays DB-free: the ``tenant_config`` store is
    lazy-imported INSIDE ``_tenant_flag_override`` only when a ``tenant_id`` is given,
    and any DB/import error falls through to the env/default chain — a flag that
    WEAKENS a PII control must never flip ON because the config table is briefly
    unreachable."""
    if tenant_id:
        override = _tenant_flag_override("intake.mask_open", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_INTAKE_MASK_OPEN")
    if env is not None:
        return env.lower() == "true"
    return False


def intake_mask_open_source() -> str:
    """Which non-tenant layer supplies ``intake_mask_open``'s value when no
    per-tenant override is set: ``"env"`` if ``AGENTOS_INTAKE_MASK_OPEN`` is set,
    else ``"default"`` (the FE source badge)."""
    return "env" if os.environ.get("AGENTOS_INTAKE_MASK_OPEN") is not None else "default"


def intake_from_example_enabled(*, tenant_id: str | None = None) -> bool:
    """Portal-v2 SETUP-from-data (spec ``portal-v2-setup-from-data``): whether the
    ``infer_intake_from_example`` engine (dựng đội TỪ DỮ LIỆU: cột+mẫu input → IntakeSchema
    + verify-trên-expected) is enabled for this tenant. DEFAULT OFF (opt-in) — while OFF the
    engine is never invoked and the v1 tell-me intake path is UNCHANGED (R-8 zero-impact).

    This is a NEW, additive capability behind an opt-in flag (contrast ``intake.structured``
    which is default-ON/opt-out): a tenant opts INTO the show-me flow tenant-by-tenant, so a
    tenant with no explicit override resolves OFF and behaves exactly as today.

    Resolution order (admin-tenant-feature-flags): per-tenant ``tenant_config`` override
    (``intake.from_example``) → env ``AGENTOS_INTAKE_FROM_EXAMPLE`` → default ``False``.
    config.py stays DB-free: the ``tenant_config`` store is lazy-imported INSIDE
    ``_tenant_flag_override`` only when a ``tenant_id`` is given, and any DB/import error
    falls through to the env/default chain — an OPT-IN capability must never flip ON because
    the config table is briefly unreachable (fail-safe OFF)."""
    if tenant_id:
        try:
            override = _tenant_flag_override("intake.from_example", tenant_id)
        except Exception:  # noqa: BLE001 - opt-in flag: never crash on a flag read (fail-safe OFF)
            override = None
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_INTAKE_FROM_EXAMPLE")
    if env is not None:
        return env.lower() == "true"
    return False


def intake_from_example_source() -> str:
    """Which non-tenant layer supplies ``intake_from_example_enabled``'s value when no
    per-tenant override is set: ``"env"`` if ``AGENTOS_INTAKE_FROM_EXAMPLE`` is set,
    else ``"default"`` (the FE source badge)."""
    return "env" if os.environ.get("AGENTOS_INTAKE_FROM_EXAMPLE") is not None else "default"


def strict_output_schema(*, tenant_id: str | None = None) -> bool:
    """Item B / R-B2: whether the spec-DAG validator enforces TYPED cross-worker
    contracts (``AGENTOS_STRICT_OUTPUT_SCHEMA``). When True, an untyped contract
    (spec-bearing producers with no per-column output schema feeding a consumer)
    is a hard ``ERR_UNTYPED_OUTPUT`` at activate time. Default OFF → fail-open
    preserved (existing untyped teams are not rejected).

    Resolution order (admin-tenant-feature-flags R-3 / §4.4):
      per-tenant ``tenant_config`` override → env ``AGENTOS_STRICT_OUTPUT_SCHEMA``
      → Settings default. A per-tenant override (set via the admin flags surface)
      wins so admins can roll the flag out tenant-by-tenant without a redeploy.

    config.py stays DB-free: the ``tenant_config`` store is lazy-imported INSIDE
    the function only when a ``tenant_id`` is given, and any DB/import error falls
    through to the env/Settings chain (never raises into the caller)."""
    if tenant_id:
        override = _tenant_flag_override("validation.strict_output_schema", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_STRICT_OUTPUT_SCHEMA")
    if env is not None:
        return env.lower() == "true"
    return bool(getattr(settings, "strict_output_schema", False))


def strict_output_schema_source() -> str:
    """Which non-tenant layer supplies ``strict_output_schema``'s value when no
    per-tenant override is set: ``"env"`` if ``AGENTOS_STRICT_OUTPUT_SCHEMA`` is
    set, else ``"default"``. Used by the admin flags API for the FE source badge
    (the env read stays inside config.py — the single env owner)."""
    return "env" if os.environ.get("AGENTOS_STRICT_OUTPUT_SCHEMA") is not None else "default"


def cross_domain_enabled(*, tenant_id: str | None = None) -> bool:
    """D1 (orchestration board P1-5): whether the cross-domain enterprise-orchestration
    route (``POST /runs/cross-domain``, an L5/Cấp-5 capability) is enabled for this
    tenant. DEFAULT OFF — fail-closed. While OFF the route is dark (404), so the
    cross-domain orchestrator can never fabricate ``'succeeded'`` accountability rows
    for work that never ran. An admin opts a tenant in deliberately, tenant-by-tenant.

    Resolution order (admin-tenant-feature-flags R-3 / §4.4): per-tenant
    ``tenant_config`` override → env ``AGENTOS_CROSS_DOMAIN_ENABLED`` → default
    ``False``. config.py stays DB-free: the ``tenant_config`` store is lazy-imported
    INSIDE the function only when a ``tenant_id`` is given, and any DB/import error
    falls through to the env/default chain (never raises into the caller)."""
    if tenant_id:
        override = _tenant_flag_override("orchestration.cross_domain_enabled", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_CROSS_DOMAIN_ENABLED")
    if env is not None:
        return env.lower() == "true"
    return False


def cross_domain_enabled_source() -> str:
    """Which non-tenant layer supplies ``cross_domain_enabled``'s value when no
    per-tenant override is set: ``"env"`` if ``AGENTOS_CROSS_DOMAIN_ENABLED`` is
    set, else ``"default"`` (the FE source badge)."""
    return "env" if os.environ.get("AGENTOS_CROSS_DOMAIN_ENABLED") is not None else "default"


def seed_demo_packs_enabled() -> bool:
    """Seed the tracked demo packs (KB pack + workforce pack) at boot
    (``AGENTOS_SEED_DEMO_PACKS``).

    Default OFF: a production tenant must never grow synthetic policy text or a
    demo worker by accident. The local kind overlay turns it on (Golden 2), and
    the same flag gates BOTH seeders so one switch describes "this environment
    carries demo data".
    """
    return os.environ.get("AGENTOS_SEED_DEMO_PACKS", "0").strip().lower() in (
        "1", "true", "yes")

from services.api.config.flag_overrides import _legacy_flag_override, _tenant_flag_override, _tenant_str_override  # noqa: E402,F401  (re-export, tail import keeps the size split)
from services.api.config.flags_extra import (  # noqa: E402,F401  (re-export — config.py / admin_flags.py import these from here)
    ANALYZER_MODES, analyzer_mode, analyzer_mode_source,
    price_crawler_live, price_crawler_live_source,
    social_publish_live, social_publish_live_source,
)
