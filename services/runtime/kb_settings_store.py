"""KB settings registry + store — the "Kho văn bản" panel on ``/admin/settings``
(spec kb-v2-port T-16 / R-23).

Every non-secret KB tunable that T-3 declared in ``config_*`` (env only SEEDS them) is
listed here as a typed :class:`~services.runtime.admin_settings.SettingDef`. An admin
override is stored in the shared ``tenant_config`` SoT under the platform sentinel
tenant (``governance_policy_store.PLATFORM_TENANT``) — one TEXT row per key, exactly
the ``sso_provider_store`` / ``governance_policy_store`` canonical path: parameterised
SQL, the unified ``sot_cache`` and invalidate-on-write, so a save is live on every
replica without a redeploy.

Scope is PLATFORM, not per tenant: every reader (ingest semaphore, OCR render, rerank
budget, FAQ derivation, condition audit) is a worker-process or platform bound with no
tenant in hand.

RESOLUTION (``effective``): DB override → env seed → code default. The seed half is the
existing ``config_*`` accessor, so its "junk → default" parse stays the one parse.

NOT here, on purpose (spec R-23 / T-3 handoff):
  * secrets ``AGENTOS_RERANK_API_KEY`` and ``AGENTOS_KB_CHECK_PASSWORD`` — env/vault only;
  * ``AGENTOS_KB_CLAIM_PRUNE`` — code-OFF until an L3 sign-off;
  * endpoints and backends that need a deploy (rerank base URL, embedding backend) are
    listed ``read_only``: shown with their effective value, refused on write.

FAIL-LOUD / DEGRADE-TO-RESOLVABLE: a write is validated before it lands (route → 422).
A stored row that no longer parses (hand-edited DB) is never served: readers fall back
to the seed and log, and the admin listing reports ``source="invalid"`` with the raw
text so a human can fix it with one save.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

from .admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from .governance_policy_store import PLATFORM_TENANT
from .tenant_config_store import get_value, set_value

logger = logging.getLogger("agentos.runtime.kb_settings_store")

#: Rerank backends an admin may pick = ``knowledge.rerank.RERANK_BACKENDS`` minus
#: ``mock`` (deterministic bench proxy: a CI/bench value, never a production choice, so
#: it stays env-only). Kept literal to avoid importing the retrieval package here; the
#: equality is pinned by ``test_kb_rerank.py`` so the two cannot drift.
RERANK_ADMIN_BACKENDS = ("off", "vllm", "tei")
#: A model id as vLLM/HF spell it (``BAAI/bge-reranker-v2-m3``); empty = server default.
_MODEL_ID_PATTERN = r"[A-Za-z0-9._:/@-]*"


def _tun(name: str):
    def _seed() -> object:
        from services.api import config_tunables
        return getattr(config_tunables, name)()
    return _seed


def _extra(name: str):
    def _seed() -> object:
        from services.api import config_flags_extra
        return getattr(config_flags_extra, name)()
    return _seed


def _const(value: object):
    """Seed for an admin/DB-only knob that has no env var: the code default itself."""
    def _seed() -> object:
        return value
    return _seed


#: FAQ generation variants (spec kb-faq-admin-restore R-5, OQ-4). ``A`` = the current
#: prompt (v2 ``a51e47ba``), ``B`` = the Sonnet-era prompt (v2 ``6cf1bc79``) — texts live in
#: ``knowledge/faq_gen_prompts.py``; the pair is pinned equal by ``test_kb_faq_gen_context``.
FAQ_PROMPT_VARIANTS = ("A", "B")
FAQ_PROMPT_VARIANT_DEFAULT = "A"
#: ``reasoning_effort`` sent per call for feature ``kb_derive`` only (vLLM: ``none`` turns
#: thinking off, ``low``/``medium`` turn it on). Never changes ``LLM_EXTRA_BODY_<TIER>``.
FAQ_REASONING_EFFORTS = ("none", "low", "medium")
FAQ_REASONING_EFFORT_DEFAULT = "none"
#: Output budget of one derive call; thinking tokens share it (spec §Design-6).
FAQ_MAX_TOKENS_DEFAULT = 4096
#: An answer with fewer words than this is "heading only" (R-3). 2 = only a single bare
#: token is refused — the conservative end, so v2-Sonnet answers are never false-blocked.
FAQ_ANSWER_MIN_WORDS_DEFAULT = 2
#: Tenants whose FAQ generation (feature ``kb_derive``) runs on the dedicated ``faq`` LLM
#: tier (ADR-0084; mapping in ``ai.llm_feature_tier.FEATURE_OPT_IN_TIER``). Comma-separated
#: tenant ids; empty (default) = every tenant stays on the self-hosted tiers.
FAQ_TIER_TENANTS_PATTERN = r"([A-Za-z0-9_.-]+(\s*,\s*[A-Za-z0-9_.-]+)*)?"
#: Two-pass, aspect-driven FAQ generation (spec kb-faq-admin-restore R-16, T-17; module
#: ``knowledge/faq_aspect_gen.py``). ``single`` (default) = the one-call-per-section path,
#: unchanged. ``aspect`` = pass 1 lists ≤ K verified aspects, pass 2 asks ≤ N FAQ per aspect.
FAQ_GENERATION_MODES = ("single", "aspect")
FAQ_GENERATION_MODE_DEFAULT = "single"
FAQ_ASPECT_K_DEFAULT = 8
FAQ_PER_ASPECT_DEFAULT = 2
#: Per-section FAQ cap in aspect mode. The single-pass cap (``kb.faq.max_per_section``,
#: 5 = v2 ``MAX_FAQ_PER_SECTION`` at 6cf1bc79/a51e47ba) bounds ONE model list; in aspect
#: mode every FAQ is anchored on its own verified span, so the natural bound is K×N
#: (8×2 = 16). Kept as its own knob so raising it never touches single mode.
FAQ_MAX_PER_SECTION_ASPECT_DEFAULT = FAQ_ASPECT_K_DEFAULT * FAQ_PER_ASPECT_DEFAULT
#: kb-learning-loop R-3 / B OQ-3: regression cases replayed per tenant per night through
#: the real chat door (GPU cost). 300 is both the default and the ceiling B approved;
#: 0 pauses the nightly replay. Equal to ``knowledge.kb_regression_replay.CAP_DEFAULT``
#: (pinned by ``test_kb_regression_cases``).
REGRESSION_MAX_CASES_DEFAULT = 300
#: Vision budget per image (spec ocr-core-quality R-2; rule in ``ai/image_budget.py``).
#: The soft-token values Gemma 4 on vLLM accepts. Every default is 280 = the server
#: default every image call got before R-2, so shipping changes nothing; the measured
#: choice (runner, T-6) is one audited admin save. 1120 = the closer second read.
OCR_IMAGE_TOKEN_CHOICES = ("70", "140", "280", "560", "1120")
OCR_IMAGE_TOKENS_DEFAULT = "280"
OCR_IMAGE_TOKENS_RETRY_DEFAULT = "1120"
#: Images of at least this many megapixels use ``kb.ocr.image_tokens_dense``. With both
#: budgets at 280 the split is a no-op today; 1.5 MP is the spec's starting hypothesis.
OCR_DENSE_MIN_MEGAPIXELS_DEFAULT = 1.5
#: How a dense LANDSCAPE page image is read (R-10; rule in ``knowledge/ocr_page.py``,
#: geometry in ``ai/image_tiles.py`` — the non-``off`` choices are pinned equal to
#: ``image_tiles.TILE_LAYOUTS`` by ``test_ocr_tiling``). ``grid_3x2`` = 6 overlapping
#: tiles, each one model call (measured: RSA .726 → .912, ~×1.5 p50 latency, up to ×6
#: calls per dense image). Default ``off`` = one call per image, exactly as before:
#: turning tiling on multiplies vision calls, so it is one audited admin save, never a
#: silent change of every tenant's cost on deploy.
OCR_TILE_LAYOUTS = ("off", "grid_3x2")
OCR_TILE_LAYOUT_DEFAULT = "off"
#: Output ceiling of ONE tile call of an image attachment (R-14, #2986; rule in
#: ``knowledge/ocr_page.py``). Measured on 4,550 pool tiles: a legitimate tile never
#: wrote more than ~1,500 tokens, so a tile that reaches the cap is a loop or a cut read
#: and takes the one retry (500 would cut real text). A whole-image read and every PDF
#: page read (tiles included) keep ``ocr_page.OCR_MAX_TOKENS_PER_PAGE`` = the ceiling
#: here (kept literal to avoid importing the knowledge package; pinned equal by
#: ``test_ocr_2986_loop_stop``).
OCR_TILE_MAX_TOKENS_DEFAULT = 1500
OCR_TILE_MAX_TOKENS_MIN = 200
OCR_TILE_MAX_TOKENS_CEILING = 3000
#: Server-side loop stop of an image-attachment OCR call (R-14; vLLM
#: ``repetition_detection.min_count``): the endpoint ends a generation that repeated one
#: pattern this many times. 0 = off (nothing is sent). A value of
#: 1..``OCR_REPETITION_STOP_MIN - 1`` is refused on save: vLLM itself rejects
#: ``min_count`` < 2 (every read would fail), and a low count ends reads that repeat
#: legitimately (measured: legitimate repeats <= ~38, real loops >= 115).
OCR_REPETITION_STOP_DEFAULT = 60
OCR_REPETITION_STOP_MIN = 20
OCR_REPETITION_STOP_MAX = 500
#: How many tiles of ONE tiled image are read at the same time (R-15, #2995; rule in
#: ``knowledge/ocr_page.py``). 1 = one after another (the behaviour before R-15). The
#: ceiling is the tile count of the largest layout (``grid_3x2`` = 6): more workers than
#: tiles do nothing. Measured on dev EKS: a tiled image reads faster, every single call
#: on the shared endpoint gets slower — hence a bounded default below the ceiling.
OCR_TILE_PARALLEL_DEFAULT = 3
OCR_TILE_PARALLEL_MAX = 6


def _embedding_backend() -> object:
    from services.api.config_flags import get_embedding_backend
    return get_embedding_backend()


def _def(key: str, env: str, kind: str, group: str, seed, **kw: Any) -> SettingDef:
    return SettingDef(key=key, env_key=env, kind=kind, group=group, seed_resolver=seed, **kw)


# Order = the order the admin panel lists them (grouped by ``group``).
KB_SETTINGS: tuple[SettingDef, ...] = (
    # ── Ingest (worker bounds) ──────────────────────────────────────────────
    _def("kb.ingest.max_concurrency", "AGENTOS_KB_INGEST_MAX_CONCURRENCY", "int", "ingest",
         _tun("get_kb_ingest_max_concurrency"), minimum=1, maximum=32),
    _def("kb.faq.max_per_section", "AGENTOS_KB_FAQ_MAX_PER_SECTION", "int", "ingest",
         _tun("get_kb_faq_max_per_section"), minimum=1, maximum=50),
    _def("kb.faq.near_dup_tau", "AGENTOS_KB_FAQ_NEAR_DUP_TAU", "float", "ingest",
         _extra("kb_faq_near_dup_threshold"), minimum=0.0, maximum=1.0, min_exclusive=True),
    # ── FAQ generation variant + quality gate (spec kb-faq-admin-restore R-2/R-3/R-5) ──
    # Admin/DB-only knobs: no env seed (``env_key=""``) — the code default IS the seed, so
    # the variant chosen by measurement (T-11) is set here, audited, without a redeploy.
    _def("kb.faq.prompt_variant", "", "enum", "ingest", _const(FAQ_PROMPT_VARIANT_DEFAULT),
         choices=FAQ_PROMPT_VARIANTS),
    _def("kb.faq.reasoning_effort", "", "enum", "ingest", _const(FAQ_REASONING_EFFORT_DEFAULT),
         choices=FAQ_REASONING_EFFORTS),
    _def("kb.faq.max_tokens", "", "int", "ingest", _const(FAQ_MAX_TOKENS_DEFAULT),
         minimum=256, maximum=16384, unit="tokens"),
    _def("kb.faq.context", "", "bool", "ingest", _const(True)),
    _def("kb.faq.answer_min_words", "", "int", "ingest", _const(FAQ_ANSWER_MIN_WORDS_DEFAULT),
         minimum=1, maximum=20, unit="words"),
    # ADR-0084: per-tenant opt-in of FAQ generation to the ``faq`` tier (external model,
    # after PII redaction). Save refused while that tier is not configured on the deploy.
    _def("kb.faq.faq_tier_tenants", "", "str", "ingest", _const(""),
         pattern=FAQ_TIER_TENANTS_PATTERN, max_len=500),
    # R-16: two-pass aspect generation (default off = single, the measured path).
    _def("kb.faq.generation_mode", "", "enum", "ingest", _const(FAQ_GENERATION_MODE_DEFAULT),
         choices=FAQ_GENERATION_MODES),
    _def("kb.faq.aspect_k", "", "int", "ingest", _const(FAQ_ASPECT_K_DEFAULT),
         minimum=1, maximum=20),
    _def("kb.faq.faqs_per_aspect", "", "int", "ingest", _const(FAQ_PER_ASPECT_DEFAULT),
         minimum=1, maximum=5),
    _def("kb.faq.max_per_section_aspect", "", "int", "ingest",
         _const(FAQ_MAX_PER_SECTION_ASPECT_DEFAULT), minimum=1, maximum=100),
    # ── OCR for scanned PDFs (bounds = config_tunables KB_OCR_* ceilings) ──
    _def("kb.ocr.enabled", "AGENTOS_KB_OCR_ENABLED", "bool", "ocr", _tun("kb_ocr_enabled")),
    _def("kb.ocr.dpi", "AGENTOS_KB_OCR_DPI", "int", "ocr", _tun("kb_ocr_dpi"),
         minimum=36, maximum=400, unit="dpi"),
    _def("kb.ocr.max_pages", "AGENTOS_KB_OCR_MAX_PAGES", "int", "ocr",
         _tun("kb_ocr_max_pages"), minimum=1, maximum=500, unit="pages"),
    _def("kb.ocr.jpeg_quality", "AGENTOS_KB_OCR_JPEG_QUALITY", "int", "ocr",
         _tun("kb_ocr_jpeg_quality"), minimum=1, maximum=100),
    # ocr-core-quality R-2: vision budget per image (admin/DB-only, no env seed).
    _def("kb.ocr.image_tokens", "", "enum", "ocr", _const(OCR_IMAGE_TOKENS_DEFAULT),
         choices=OCR_IMAGE_TOKEN_CHOICES, unit="tokens"),
    _def("kb.ocr.image_tokens_dense", "", "enum", "ocr", _const(OCR_IMAGE_TOKENS_DEFAULT),
         choices=OCR_IMAGE_TOKEN_CHOICES, unit="tokens"),
    _def("kb.ocr.dense_min_megapixels", "", "float", "ocr",
         _const(OCR_DENSE_MIN_MEGAPIXELS_DEFAULT), minimum=0.0, maximum=100.0,
         min_exclusive=True, unit="MP"),
    _def("kb.ocr.image_tokens_retry", "", "enum", "ocr", _const(OCR_IMAGE_TOKENS_RETRY_DEFAULT),
         choices=OCR_IMAGE_TOKEN_CHOICES, unit="tokens"),
    # ocr-core-quality R-10: tiled read of dense landscape images (admin/DB-only).
    _def("kb.ocr.tile_layout", "", "enum", "ocr", _const(OCR_TILE_LAYOUT_DEFAULT),
         choices=OCR_TILE_LAYOUTS),
    # ocr-core-quality R-14: loop stop — tile output cap + server-side repetition stop.
    _def("kb.ocr.tile_max_tokens", "", "int", "ocr", _const(OCR_TILE_MAX_TOKENS_DEFAULT),
         minimum=OCR_TILE_MAX_TOKENS_MIN, maximum=OCR_TILE_MAX_TOKENS_CEILING,
         unit="tokens"),
    _def("kb.ocr.repetition_stop_count", "", "int", "ocr",
         _const(OCR_REPETITION_STOP_DEFAULT), minimum=0, maximum=OCR_REPETITION_STOP_MAX),
    # ocr-core-quality R-15: bounded parallel read of the tiles of one image.
    _def("kb.ocr.tile_parallel", "", "int", "ocr", _const(OCR_TILE_PARALLEL_DEFAULT),
         minimum=1, maximum=OCR_TILE_PARALLEL_MAX),
    # ── Rerank (endpoint itself is deploy-time) ────────────────────────────
    _def("kb.rerank.backend", "AGENTOS_RERANK_BACKEND", "enum", "rerank",
         _tun("get_rerank_backend"), choices=RERANK_ADMIN_BACKENDS),
    _def("kb.rerank.model", "AGENTOS_RERANK_MODEL", "str", "rerank",
         _tun("get_rerank_model"), pattern=_MODEL_ID_PATTERN, max_len=200),
    _def("kb.rerank.top_k", "AGENTOS_RERANK_TOP_K", "int", "rerank",
         _tun("get_rerank_top_k"), minimum=1, maximum=200),
    _def("kb.rerank.timeout_s", "AGENTOS_RERANK_TIMEOUT_S", "float", "rerank",
         _tun("get_rerank_timeout_s"), minimum=0.0, maximum=30.0, min_exclusive=True,
         unit="s"),
    _def("kb.rerank.max_doc_chars", "AGENTOS_RERANK_MAX_DOC_CHARS", "int", "rerank",
         _tun("get_rerank_max_doc_chars"), minimum=100, maximum=8000, unit="chars"),
    _def("kb.rerank.base_url", "AGENTOS_RERANK_BASE_URL", "str", "rerank",
         _tun("get_rerank_base_url"), read_only=True),
    # ── Answer path ────────────────────────────────────────────────────────
    _def("kb.answer.condition_audit", "AGENTOS_KB_CONDITION_AUDIT", "bool", "answer",
         _extra("kb_condition_audit_enabled")),
    _def("kb.answer.evidence_gate_decision", "AGENTOS_KB_EVIDENCE_GATE_DECISION", "bool",
         "answer", _extra("kb_evidence_gate_decision_enabled")),
    _def("kb.regression.max_cases_per_night", "", "int", "answer",
         _const(REGRESSION_MAX_CASES_DEFAULT), minimum=0,
         maximum=REGRESSION_MAX_CASES_DEFAULT, unit="cases"),
    # ── Retrieval (deploy-time, shown only) ────────────────────────────────
    _def("kb.embedding.backend", "AGENTOS_EMBEDDING_BACKEND", "str", "retrieval",
         _embedding_backend, read_only=True),
)

_BY_KEY: dict[str, SettingDef] = {d.key: d for d in KB_SETTINGS}


class SettingNotWritable(ValueError):
    """Write to a ``read_only`` (deploy-time) setting."""


def get_setting_def(key: str) -> SettingDef | None:
    """The registered definition, or ``None`` — callers MUST refuse an unknown key."""
    return _BY_KEY.get(key)


# ── store binding (runtime readers) ─────────────────────────────────────────
_bound_store: Any = None


def bind_store(store: Any) -> None:
    """Give non-API processes (the Temporal worker) the store readers resolve against.
    The API process needs no bind: ``services.api.app`` is already loaded there."""
    global _bound_store
    _bound_store = store


def _resolve_store() -> Any:
    if _bound_store is not None:
        return _bound_store
    app = sys.modules.get("services.api.app")  # never import the FastAPI app from here
    return app.get_store() if app is not None else None


# ── resolution ──────────────────────────────────────────────────────────────

def _seed(defn: SettingDef) -> tuple[object, str]:
    from services.api.config_tunables import env_source
    return defn.seed_resolver(), env_source(defn.env_key)


def describe(store: Any, defn: SettingDef) -> dict[str, Any]:
    """One row for the admin API: effective value + where it came from."""
    seed_value, seed_source = _seed(defn)
    raw = None if defn.read_only else get_value(store, PLATFORM_TENANT, defn.key)
    value, source, stored_raw, error = seed_value, seed_source, None, None
    if raw is not None:
        try:
            value, source = parse_setting(defn, raw), "db"
        except SettingValueError as exc:
            source, stored_raw, error = "invalid", raw, str(exc)
    return {
        "key": defn.key, "env_key": defn.env_key, "group": defn.group, "kind": defn.kind,
        "value": value, "source": source, "seed_value": seed_value,
        "seed_source": seed_source, "read_only": defn.read_only,
        "minimum": defn.minimum, "maximum": defn.maximum,
        "min_exclusive": defn.min_exclusive, "choices": list(defn.choices),
        "max_len": defn.max_len if defn.kind == "str" else None, "unit": defn.unit,
        "stored_raw": stored_raw, "error": error,
    }


def list_settings(store: Any) -> list[dict[str, Any]]:
    return [describe(store, d) for d in KB_SETTINGS]


def set_setting(store: Any, key: str, value: object) -> tuple[dict, dict]:
    """Validate + store one override. Returns ``(before, after)`` rows for the audit.

    Raises ``KeyError`` (unknown key), :class:`SettingNotWritable` (deploy-time key) or
    :class:`~services.runtime.admin_settings.SettingValueError` (type/range/choice)."""
    defn = _BY_KEY.get(key)
    if defn is None:
        raise KeyError(key)
    if defn.read_only:
        raise SettingNotWritable(key)
    canonical = coerce_setting(defn, value)
    _check_cross_field(store, defn, canonical)
    before = describe(store, defn)
    set_value(store, PLATFORM_TENANT, defn.key, serialize_setting(defn, canonical))
    return before, describe(store, defn)


def _check_cross_field(store: Any, defn: SettingDef, value: object) -> None:
    """Refuse a value that cannot work with the deploy-time config it depends on.

    Turning rerank ON without an endpoint would make every retrieval turn hit a
    loud adapter error, so the save is refused while the base URL is unset. The OCR
    repetition stop is 0 (off) or a count the endpoint accepts and that is at or above
    the measured floor — a gap the plain ``minimum`` / ``maximum`` bounds cannot say."""
    if defn.key == "kb.faq.faq_tier_tenants" and tenant_list(value):
        from services.api.config_llm import LLMTierNotConfiguredError, get_llm_tier_config
        try:
            get_llm_tier_config("faq")
        except LLMTierNotConfiguredError as exc:
            raise SettingValueError(f"the faq LLM tier is not configured on this deploy: {exc}")
    if defn.key == "kb.ocr.repetition_stop_count" and 0 < int(value) < OCR_REPETITION_STOP_MIN:
        raise SettingValueError(
            f"must be 0 (off) or >= {OCR_REPETITION_STOP_MIN}: a lower count stops "
            "legitimate repeated rows")
    if defn.key == "kb.rerank.backend" and value != "off":
        base_url = effective("kb.rerank.base_url", store)
        if not str(base_url or "").strip():
            raise SettingValueError(
                "rerank base URL (AGENTOS_RERANK_BASE_URL) is not configured on this deploy")


def tenant_list(value: object) -> frozenset[str]:
    """Parse a comma-separated tenant-id setting (``kb.faq.faq_tier_tenants``)."""
    return frozenset(t.strip() for t in str(value or "").split(",") if t.strip())


def effective(key: str, store: Any = None) -> object:
    """The value a runtime reader must use: DB override → env seed → code default.

    ``store=None`` resolves the bound/API store. With no store, or when the config
    table cannot be read, the seed is used (a tunable read must never fail an ingest
    or a turn). A corrupt stored row is never served: it is logged and the seed wins.
    Raises ``KeyError`` for an unregistered key (a typo is a code bug)."""
    defn = _BY_KEY[key]
    seed_value = defn.seed_resolver()
    if defn.read_only:
        return seed_value
    target = store if store is not None else _resolve_store()
    if target is None:
        return seed_value
    raw = get_value(target, PLATFORM_TENANT, defn.key)
    if raw is None:
        return seed_value
    try:
        return parse_setting(defn, raw)
    except SettingValueError as exc:
        logger.error("kb setting %s: stored value %r is invalid (%s); using the seed",
                     key, raw, exc)
        return seed_value
