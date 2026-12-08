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
from .config_flags_extra import _positive_int  # one "junk → default" int parse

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


# ── KB ingest concurrency (v2 spec kb-harness-hardening R-4, TD-0452) ────────
# NOT per-tenant: bounds how many KB-ingest activity bodies may hold a document in
# memory AT ONCE INSIDE ONE WORKER PROCESS. ``max_concurrent_activities`` cannot
# express it (worker-wide across every activity type), so lowering it to protect
# ingest would also throttle the short control-plane activities.

#: Default simultaneous KB-ingest activity bodies per worker process. 4 × (parse +
#: chunk + embed of one document) fits the chart's 2Gi worker limit; a 20-per-pod
#: burst did not (v2 TD-0452: 3 pods OOMKilled, 49 workflows FAILED).
KB_INGEST_MAX_CONCURRENCY_DEFAULT = 4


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


def get_kb_ingest_max_concurrency() -> int:
    """Simultaneous KB-ingest activity bodies per worker process
    (``AGENTOS_KB_INGEST_MAX_CONCURRENCY``, default
    :data:`KB_INGEST_MAX_CONCURRENCY_DEFAULT`, clamped ``>= 1``)."""
    return _at_least_one("AGENTOS_KB_INGEST_MAX_CONCURRENCY",
                         KB_INGEST_MAX_CONCURRENCY_DEFAULT)


# ── Derived-FAQ cap per section (v2 spec kb-harness-hardening R-12) ──────────
# Bounds how many FAQ proposals ONE document section may push into the publish gate
# (``faq_gen`` keeps the first N), so a runaway model cannot inflate one article into
# hundreds of rows. The per-DOCUMENT section cap is
# ``config_flags_extra.kb_faq_max_sections``.

#: Default FAQ proposals accepted per section (the historical ``faq_gen`` literal).
KB_FAQ_MAX_PER_SECTION_DEFAULT = 5


def get_kb_faq_max_per_section() -> int:
    """FAQ proposals accepted from one document section
    (``AGENTOS_KB_FAQ_MAX_PER_SECTION``, default
    :data:`KB_FAQ_MAX_PER_SECTION_DEFAULT`, clamped ``>= 1``: ``0`` would silently
    derive nothing from every document)."""
    return _at_least_one("AGENTOS_KB_FAQ_MAX_PER_SECTION", KB_FAQ_MAX_PER_SECTION_DEFAULT)


# ── KB claim-graph prune (v2 spec kb-harness-wave-3 R-7, TD-0549) ───────────
# Owner: ``services.runtime.ai.kb_verify_salvage``. Code-OFF and NOT exposed in the
# admin UI until an L3 sign-off (spec kb-v2-port R-23).


def get_kb_claim_prune_enabled() -> bool:
    """Whether a failed verification may be PRUNED to its provable remainder
    (``AGENTOS_KB_CLAIM_PRUNE``, **default OFF**).

    OFF is an acceptance criterion, not caution: the conditional-conjunction rule's
    precision/recall must be measured on real ``claim_not_in_cited_chunk`` turns
    before it decides anything. While OFF the prune still runs in SHADOW
    (``agentos_kb_salvage_outcome_total{mode="shadow"}``), so the shipped answer is
    byte-for-byte unchanged."""
    raw = os.environ.get("AGENTOS_KB_CLAIM_PRUNE")
    if raw is not None:
        return raw.strip().lower() in ("1", "true")
    return False


def get_kb_calc_display_enabled() -> bool:
    """Whether a ``kb_calc`` total may be SHOWN (``AGENTOS_KB_CALC_DISPLAY``, **default
    OFF** — owner 2026-12-09, #2871/#2882). OFF ⇒ the gap line; the checks run in shadow."""
    return (os.environ.get("AGENTOS_KB_CALC_DISPLAY") or "").strip().lower() in ("1", "true")


# ── KB OCR for scanned PDFs (v2 spec kb-ocr-scanned-pdf T-2, R-1/R-5) ───────
# A scanned policy PDF carries no text layer, so ingest refuses it (``scanned_pdf``).
# The OCR path renders each page (PyMuPDF) and reads it with the ``vision`` tier;
# every result goes to human review before it can serve as evidence.

#: Cap on pages OCR'd for ONE document (R-5). Past the cap ingest fails loud with
#: ``scanned_pdf_too_long`` rather than OCR-ing a slice and calling it done.
KB_OCR_MAX_PAGES_DEFAULT = 30
#: Render resolution. v2 measured 150 dpi at JPEG q85 → 0.9–2.2 MB per A4 page, under
#: the 12 MiB image cap, and the model read Vietnamese scan text correctly.
KB_OCR_DPI_DEFAULT = 150
#: JPEG quality for the rendered page (same measurement as the DPI above).
KB_OCR_JPEG_QUALITY_DEFAULT = 85
#: Bounds for the render knobs. An over-large page image is NOT loud downstream (the
#: SSRF-guarded fetcher skips an image above the byte cap, which reads as "OCR produced
#: nothing"), so a typo'd value is clamped here.
KB_OCR_DPI_MIN = 36
KB_OCR_DPI_MAX = 400
KB_OCR_JPEG_QUALITY_MAX = 100


def kb_ocr_enabled() -> bool:
    """Whether a scanned PDF is OCR'd at ingest (``AGENTOS_KB_OCR_ENABLED``).

    DEFAULT ON: without OCR a scanned policy is refused. The flag is the KILL-SWITCH
    (R-1): ``false`` ⇒ scan detection fails loud with ``scanned_pdf``, not a single
    vision call."""
    env = os.environ.get("AGENTOS_KB_OCR_ENABLED")
    if env is not None:
        return env.strip().lower() in ("1", "true")
    return True


def kb_ocr_enabled_source() -> str:
    """``"env"`` when ``AGENTOS_KB_OCR_ENABLED`` is set, else ``"default"``."""
    return "env" if os.environ.get("AGENTOS_KB_OCR_ENABLED") is not None else "default"


def kb_ocr_max_pages() -> int:
    """Max pages OCR'd per document (``AGENTOS_KB_OCR_MAX_PAGES``, default 30;
    ``< 1`` or junk → default)."""
    return _positive_int("AGENTOS_KB_OCR_MAX_PAGES", KB_OCR_MAX_PAGES_DEFAULT)


def kb_ocr_dpi() -> int:
    """Page render dpi (``AGENTOS_KB_OCR_DPI``, 150; ``< 36`` → default, ``> 400`` → 400)."""
    return min(_positive_int("AGENTOS_KB_OCR_DPI", KB_OCR_DPI_DEFAULT,
                             minimum=KB_OCR_DPI_MIN), KB_OCR_DPI_MAX)


def kb_ocr_jpeg_quality() -> int:
    """Page JPEG quality (``AGENTOS_KB_OCR_JPEG_QUALITY``, 85; ``< 1`` → default,
    ``> 100`` → 100)."""
    return min(_positive_int("AGENTOS_KB_OCR_JPEG_QUALITY", KB_OCR_JPEG_QUALITY_DEFAULT),
               KB_OCR_JPEG_QUALITY_MAX)


# ── KB semantic rerank endpoint (v2 spec kb-quality-wave-2 R-1 / T-5) ────────
# A self-hosted cross-encoder reorders the FUSED KB candidate pool before the ``top_n``
# cut (``knowledge.rerank``). Backend, endpoint, model and budget are PURE CONFIG
# (ADR-0057 — never an outside provider). Read at CALL time.
#
# Two deliberate defaults:
#   * backend ``off`` — retrieval stays byte-identical until a deploy opts in, so no
#     environment silently acquires a dependency on an endpoint.
#   * base_url has NO default (the ``config_llm._LLM_NO_DEFAULT_BASE_URL_TIERS``
#     posture): a backend switched on without its endpoint is a loud mis-deploy in the
#     adapter, not a tier that quietly never ranks anything.


def get_rerank_backend() -> str:
    """Rerank backend (``AGENTOS_RERANK_BACKEND``): ``off`` (default) | ``mock`` |
    ``vllm`` | ``tei``. ``mock`` is the deterministic bench/CI proxy — never
    representative of model quality. The adapter rejects any other value."""
    return os.environ.get("AGENTOS_RERANK_BACKEND", "off").strip().lower()


def get_rerank_base_url() -> str:
    """Rerank endpoint base url (``AGENTOS_RERANK_BASE_URL``); ``''`` = unset.

    The adapter appends ``/rerank``, so the value carries the server prefix:
    ``http://<vllm-service>:8000/v1`` for vLLM (→ ``/v1/rerank``); TEI serves at the
    root (``http://host-reranker.agentos.svc.cluster.local:8081`` → ``/rerank``).
    Unset + an HTTP backend ⇒ the tier fails loud."""
    return os.environ.get("AGENTOS_RERANK_BASE_URL", "").strip()


def get_rerank_model() -> str:
    """Rerank model id (``AGENTOS_RERANK_MODEL``); ``''`` = the server's own model.
    vLLM validates it; a single-model server only records it on the metric/log."""
    return os.environ.get("AGENTOS_RERANK_MODEL", "").strip()


def get_rerank_api_key() -> str:
    """Bearer key for the rerank endpoint (``AGENTOS_RERANK_API_KEY``, a SECRET —
    env/vault only, never in the admin registry, never logged). ``''`` = no
    ``Authorization`` header (in-cluster vLLM)."""
    return os.environ.get("AGENTOS_RERANK_API_KEY", "").strip()


def _rerank_number(key: str, default: float) -> float:
    """A positive numeric rerank knob; malformed or ``<= 0`` → ``default``. A typo
    must never make a retrieval turn raise or hang."""
    raw = os.environ.get(key)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def get_rerank_top_k() -> int:
    """Fused candidates scored per turn (``AGENTOS_RERANK_TOP_K``, default 20) — the
    cost bound. Candidates beyond it keep their fused order behind the reranked head."""
    return int(_rerank_number("AGENTOS_RERANK_TOP_K", 20))


def get_rerank_timeout_s() -> float:
    """Per-call rerank timeout in seconds (``AGENTOS_RERANK_TIMEOUT_S``, default 2.0).
    A wedged reranker degrades the turn to the fused order instead of hanging it."""
    return _rerank_number("AGENTOS_RERANK_TIMEOUT_S", 2.0)


def get_rerank_max_doc_chars() -> int:
    """Per-passage character cap sent to the reranker
    (``AGENTOS_RERANK_MAX_DOC_CHARS``, default 1200) — a token/cost bound."""
    return int(_rerank_number("AGENTOS_RERANK_MAX_DOC_CHARS", 1200))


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

# ── KB eval runner credential (v2 ``ai/eval/kb_eval_auth``, R-11) ───────────
#: Env var carrying the login password for the KB eval CLIs (golden run, release
#: check, load test). A SECRET: env/vault only — never a default here. The "demo"
#: default for the LOCAL self-signed host only stays in the eval auth rule.
KB_CHECK_PASSWORD_ENV = "AGENTOS_KB_CHECK_PASSWORD"


def get_kb_check_password() -> str:
    """The KB eval login password (``AGENTOS_KB_CHECK_PASSWORD``); ``''`` = unset.
    A non-local host with no password must then fail loud in the eval auth rule."""
    return (os.environ.get(KB_CHECK_PASSWORD_ENV) or "").strip()


#: The env var the eval CLIs' login rule (``ai/eval/kb_eval_auth.resolve_password``,
#: R-11) reads — kept as-is (``KB_CHECK_PASSWORD``) for the runbooks. Read HERE, the
#: config home, so a runner injects :func:`get_kb_eval_auth_env` instead of passing
#: ``os.environ`` (single-config-home guard). A SECRET: never defaulted, never logged.
KB_EVAL_PASSWORD_ENV = "KB_CHECK_PASSWORD"


def get_kb_eval_auth_env() -> dict[str, str]:
    """The env slice ``resolve_password(..., env)`` consults; ``''`` = unset."""
    return {KB_EVAL_PASSWORD_ENV: os.environ.get(KB_EVAL_PASSWORD_ENV) or ""}


# ── Teach lesson budget seeds (spec teach-compose-v2 OQ-RF1-1, B 2026-10-23) ─
# A v3 lesson is NOT under the chat quota (R-28: no turn ceiling). Its abuse/cost guard
# is a token budget per SITTING; a sitting ends after ``idle timeout`` minutes without a
# lesson turn (then the budget starts again — pause and resume stays possible). Both are
# per-tenant admin DATA (``runtime.teach_lesson_settings``, ``/admin/settings``); these
# env vars only SEED them. Sized for a 150-turn lesson (~2 bounded calls of a few
# thousand tokens per turn, D-33) with headroom.
TEACH_LESSON_TOKEN_BUDGET_DEFAULT = 3_000_000
TEACH_LESSON_IDLE_TIMEOUT_MIN_DEFAULT = 60


def get_teach_lesson_token_budget() -> int:
    """Seed of the lesson token budget per sitting (``AGENTOS_TEACH_LESSON_TOKEN_BUDGET``)."""
    return _at_least_one("AGENTOS_TEACH_LESSON_TOKEN_BUDGET", TEACH_LESSON_TOKEN_BUDGET_DEFAULT)


def get_teach_lesson_idle_timeout_min() -> int:
    """Seed of the lesson idle timeout in minutes (``AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN``)."""
    return _at_least_one("AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN",
                         TEACH_LESSON_IDLE_TIMEOUT_MIN_DEFAULT)


# Run bounds (map fan-out ceiling + breaker) and artifact retention seeds live in
# ``config_run_limits`` (size budget); re-exported so the import path is unchanged.
from .config_run_limits import (  # noqa: E402,F401  (re-export)
    ARTIFACT_RETENTION_DAYS_DEFAULT,
    MAP_BREAKER_CONSECUTIVE_DEFAULT,
    MAP_MAX_ROWS_DEFAULT,
    get_artifact_retention_days,
    get_map_breaker_consecutive,
    get_map_max_rows,
    get_ticket_poll_summary_prefixes,
    is_test_ticket_env,
    use_test_cadence,
)
