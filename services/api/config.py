"""Service configuration — env-driven via pydantic-settings.

Keeps legacy module-level constants for back-compat with existing tests.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from .guard_plane_settings import GuardPlaneSettings

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    from pydantic import AliasChoices, Field, field_validator
except ImportError:  # pragma: no cover - allow import without dep
    BaseSettings = object  # type: ignore
    AliasChoices = lambda *names: names[0]  # type: ignore  # noqa: E731 - pydantic-absent shim
    SettingsConfigDict = dict  # type: ignore
    def Field(**kw):  # type: ignore
        return kw.get("default")

    # TD-0112 [P2]: no-op ``field_validator`` shim so the ``Settings`` class body (which
    # decorates ``_normalize_environment``) still imports when pydantic is absent.
    def field_validator(*_a, **_kw):  # type: ignore
        def _decorator(fn):
            return fn
        return _decorator


class Settings(GuardPlaneSettings):  # type: ignore[misc]
    dev_auth: bool = True
    # TEMPORARY dev-only: master kill-switch for services/api/_dev_full_access.py
    # (cross-tenant recording access for the dev `dev.full_access` role). Default OFF
    # → production is safe even if the module ships. Enable on dev/UAT only via
    # env AGENTOS_DEV_FULL_ACCESS_ENABLED=1. REMOVE this field when the module is.
    dev_full_access_enabled: bool = False
    db_url: str = "postgresql://agentos:agentos@localhost:5432/agentos"
    temporal_host: str = "localhost:7233"
    keycloak_issuer: str = "http://localhost:8080/realms/ho-agentos"
    keycloak_jwks_url: str = "http://localhost:8080/realms/ho-agentos/protocol/openid-connect/certs"
    keycloak_audience: str = "agentos-api"
    s3_endpoint: str = "http://localhost:9000"
    s3_external_url: str = ""  # AD-2: empty on purpose — why in config_fallback.py
    s3_bucket: str = "agentos-artifacts"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin12345"
    dev_jwt_secret: str = ""

    # LLM / AI
    anthropic_api_key: str = Field(default="", validation_alias="ANTHROPIC_API_KEY")

    # --- teams/new job analyzer mode (teams-unified-flow R-04 / R-14, Lane B) ---
    # Selects HOW the requirement analyzer (job_analyzer) runs:
    #   "auto" (default) — use the LLM; fall back to the deterministic rule/heuristic
    #                      when no key is configured / the LLM is unavailable / the
    #                      result is low-confidence (the A9 guided_form fallback). This
    #                      is the prior behaviour, now NAMED.
    #   "llm"            — force the LLM path (no rule fallback on low confidence; a
    #                      missing key still degrades FRIENDLY via LLM_UNAVAILABLE).
    #   "rule"          — force the deterministic mock heuristic (never call the LLM).
    # An admin can flip this per tenant via the analyzer-config endpoint
    # (tenant_config key ``analyzer.mode``); resolution is tenant → env
    # (``AGENTOS_ANALYZER_MODE``) → this Settings default, in config_flags.analyzer_mode.
    analyzer_mode: str = Field(default="auto", validation_alias="AGENTOS_ANALYZER_MODE")

    # --- Temporal intra-run parallel frontier kill-switch (teams-unified-flow R-14) ---
    # Master switch for the Temporal frontier scheduler (workflow._run_frontier) that
    # runs independent DAG branches concurrently (default-on parallel execution). When
    # FALSE, the operator forces the parallelizable steps to run one-at-a-time WITHOUT
    # changing determinism or the graph — a safety throttle, not a behaviour fork. The
    # barrier-ancestor coherence assertion (R-09) runs UNCONDITIONALLY regardless of
    # this flag (it only rejects a graph that is already malformed). BE group B consumes
    # this in ``_run_frontier``; defined here as the single env owner.
    parallel_frontier_enabled: bool = Field(
        default=True, validation_alias="AGENTOS_PARALLEL_FRONTIER_ENABLED"
    )

    # Per-call cost ceiling (USD) for the ``llm_generate`` runtime op (W4 T-4.1).
    # The op estimates a call's cost from its model tier + token budget BEFORE
    # invoking the gateway and fails closed (CostBudgetExceeded) when the estimate
    # exceeds this ceiling — a pure-LLM step can never silently run away on spend.
    # A spec MAY tighten it per-op via ``params.cost_budget_usd`` (never loosen
    # past this global cap). 0 disables the global cap (per-op still enforced).
    llm_op_cost_budget_usd: float = Field(
        default=0.50, validation_alias="LLM_OP_COST_BUDGET_USD"
    )

    # ── perf/ library (performance-architecture-review.html) ──────────────────
    # Above this serialized-size estimate a step's tabular output is SPILLED to a
    # columnar artifact (perf.table_transport) and a compact TableRef crosses the
    # Temporal boundary instead of exploding ~10-25x as JSON records (the 516MB
    # report OOM). Below it, small frames stay inline (parity, no S3 round-trip).
    # Tier-1 spill threshold, measured as the ESTIMATED SERIALIZED (JSON records)
    # size — the true wire cost — NOT deep=False in-memory (which under-counted
    # strings → [TMPRL1103]). At/above it a frame spills to a streamable Parquet
    # TableRef; below it stays inline. Default 512 KB = spill EARLY (bounded payload
    # + RAM at enterprise scale), well under Temporal's 2 MiB with wide margin.
    table_spill_threshold_bytes: int = Field(default=512_000, validation_alias="AGENTOS_TABLE_SPILL_THRESHOLD_BYTES")
    # Document ingestion budgets: the sole env-overridable transport/parser limits.
    doc_fetch_timeout_seconds: int = 30
    doc_sniff_prefix_bytes: int = 512
    doc_inline_max_bytes: int = 512 * 1024
    doc_limit_html_bytes: int = 5 * 1024 * 1024
    doc_limit_md_bytes: int = 8 * 1024 * 1024
    doc_limit_pdf_bytes: int = 10 * 1024 * 1024
    doc_limit_docx_bytes: int = 10 * 1024 * 1024
    doc_pdf_max_pages: int = 200
    doc_docx_max_pages: int = 200
    # Tier-2 boundary net (perf.payload_codec.SafeSizePayloadCodec): ANY Temporal
    # payload whose serialized size >= this is offloaded (gzip) to object storage as
    # a content-addressed claim-ref — the generic guarantee no payload (any type /
    # path) silently exceeds Temporal's 2,097,152 B limit. Margin under 2 MiB;
    # fail-loud if object storage is unavailable.
    temporal_payload_offload_bytes: int = Field(default=1_835_008, validation_alias="AGENTOS_TEMPORAL_PAYLOAD_OFFLOAD_BYTES")
    # Explicit CORS origin allowlist for the Temporal Codec Server (decodes payloads
    # for the Web UI) — comma-separated; NEVER "*". Empty => no cross-origin (safe
    # default; set to the Temporal UI origin(s) when the codec server is deployed).
    codec_server_origins: str = Field(default="", validation_alias="AGENTOS_CODEC_SERVER_ORIGINS")
    # Hard ceiling on rows a PRODUCTION fetch/read may materialize (perf.table_io).
    # 0 = unlimited (legacy). Fail-loud on exceed, never silent-truncate.
    table_read_max_rows: int = Field(default=0, validation_alias="AGENTOS_TABLE_READ_MAX_ROWS")
    # ── Chunked (row-group) read + op processing (perf.table_io / large-file-read) ──
    # A CSV/TSV whose source bytes are at/above this is read via the large-file
    # gateway (``perf.table_io.read_large_table``): polars streams it to columnar
    # Parquet (a ``TableRef``) WITHOUT ever materializing the full pandas frame.
    # Below it, the exact pandas ``read_csv_robust`` path is kept (parity). Reuses the
    # spill threshold's "this is big" semantics by sharing its default.
    table_read_large_threshold_bytes: int = Field(default=8_000_000, validation_alias="AGENTOS_TABLE_READ_LARGE_THRESHOLD_BYTES")
    # A spilled Parquet ``TableRef`` at/above this serialized size is processed by the
    # CHUNKED op path (filter/derive/aggregate stream it in row-group batches) instead
    # of materializing the whole frame. Below it, a small ref resolves inline (parity).
    table_chunk_threshold_bytes: int = Field(default=4_000_000, validation_alias="AGENTOS_TABLE_CHUNK_THRESHOLD_BYTES")
    # Row-group batch size for the chunked read/op path — peak memory is bounded to
    # roughly ONE batch (+ small aggregate state). Must stay below MAX_PREDICATE_ROWS
    # (200k) so a per-row predicate filter never trips the cap WITHIN a batch.
    table_chunk_rows: int = Field(
        default=50_000, validation_alias="AGENTOS_TABLE_CHUNK_ROWS"
    )
    # Byte budget for a single runs/run_steps.outputs_json write (perf.persist);
    # overflow is summarized + offloaded to a TableRef. 0 = unbounded (legacy).
    jsonb_write_budget_bytes: int = Field(
        default=0, validation_alias="AGENTOS_JSONB_WRITE_BUDGET_BYTES"
    )
    # Maximum live-formula cells emitted into one xlsx artifact. The decision is
    # all-or-nothing for the file; 0 disables the operational cap. This is separate
    # from MAX_PREDICATE_ROWS because workbook serialization has a different cost shape.
    xlsx_formula_max_cells: int = Field(
        default=500_000, validation_alias="AGENTOS_XLSX_FORMULA_MAX_CELLS"
    )

    # Environment
    environment: str = "development"

    # TD-0112 [P2]: normalise ``environment`` to ONE canonical form (strip + lowercase)
    # for ALL consumers, matching config_infra.get_deploy_environment (which trims +
    # lower-cases so " CI " and "ci" agree). The dev-auth guard re-normalises locally;
    # this closes the gap for every OTHER reader of ``settings.environment``. A
    # ``mode="before"`` validator runs ONLY on a PROVIDED value — pydantic does not
    # validate field defaults — so the unset default 'development' is untouched
    # (default + unset behaviour identical). Non-str input is passed through unchanged
    # so normal pydantic coercion/validation is preserved.
    @field_validator("environment", mode="before")
    @classmethod
    def _normalize_environment(cls, v: object) -> object:
        return v.strip().lower() if isinstance(v, str) else v

    # Domain-pack SDK CLI target (honest-gaps closeout R-D2). The
    # ``agentos-pack submit-for-review`` CLI POSTs a validated manifest to this
    # API base URL; the bearer token comes from ``--token`` / ``AGENTOS_TOKEN``.
    api_url: str = Field(default="http://localhost:8000", validation_alias="AGENTOS_API_URL")

    # ROI / value-metrics default assumptions (D1). These are LAST-RESORT,
    # tenant-agnostic fallbacks only used to shape an estimate when a tenant has
    # NOT configured its own assumptions in tenant_config. A tenant value always
    # wins; the service flags `configured=False` when none are set so the UI can
    # label the number "not configured" rather than presenting a fabricated KPI.
    roi_manual_minutes_per_step: float = 15.0
    roi_loaded_labor_rate_usd: float = 25.0
    roi_token_price_per_1k_usd: float = 0.003

    # Flow bottleneck diagnosis (spec: flow-bottleneck-diagnosis-goals §4.2).
    # Composite weights (must sum to ~1.0) for the four normalized signals and
    # the confidence/SLA thresholds. Centralized here so no scattered os.environ.
    bottleneck_weight_wait: float = 0.40
    bottleneck_weight_escalation: float = 0.25
    bottleneck_weight_retry: float = 0.20
    bottleneck_weight_blocked: float = 0.15
    # Rows whose sample size is below this are flagged low_confidence (kept, not
    # hidden) so a leader can judge a thin-evidence bottleneck.
    bottleneck_min_sample: int = 5
    # Pending approval gates older than this surface as at-risk (R-02).
    bottleneck_pending_sla_hours: float = 24.0
    # Goal status tolerance band (fraction of |target - baseline|): within ±tol
    # of the expected trajectory is on_track; beyond 2·tol is off_track (R-08).
    goal_status_tolerance: float = 0.10

    # Knowledge / RAG embedding (Wave B1, R-01/R-02/R-04). Backend selects the
    # embedding provider: 'local' = in-process sentence-transformers (prod,
    # no data egress); 'mock' = deterministic hash vectors (tests/CI, where
    # sentence-transformers is not installed). Dim MUST match the model.
    embedding_backend: str = "local"
    embedding_model: str = "intfloat/multilingual-e5-base"
    embedding_dim: int = 768
    embedding_model_revision: str = ""  # HF revision baked into the image ("" = default branch)
    # Retrieval eval gate (R-04): min recall@k the golden set must hit in CI.
    retrieval_min_recall: float = 0.8
    retrieval_eval_k: int = 5

    # Worker memory policy (Wave B2, R-06). Per-type retention (TTL seconds) +
    # per-worker row cap (LRU eviction beyond the cap). "Don't store everything":
    # short_term is ephemeral; episodic/semantic/procedural have real retention,
    # NOT kept forever. ttl<=0 means no time expiry (still capped by max rows).
    memory_ttl_short_term: int = 3600          # 1 hour
    memory_ttl_episodic: int = 2592000         # 30 days
    memory_ttl_semantic: int = 15552000        # 180 days
    memory_ttl_procedural: int = 0             # curated; no time expiry (capped)
    memory_ttl_long_term: int = 31536000       # 365 days (legacy alias; not forever)
    memory_cap_short_term: int = 200
    memory_cap_episodic: int = 1000
    memory_cap_semantic: int = 5000
    memory_cap_procedural: int = 500
    memory_cap_long_term: int = 1000
    # Semantic recall: how many top-k neighbours to return by default.
    memory_semantic_top_k: int = 5
    # Kill-switch for the live worker memory hooks (recall-before / record-after).
    # Default on so Wave B memory is active end-to-end; flip off to disable
    # worker recall/record without a redeploy of the runtime contract.
    memory_runtime_enabled: bool = True

    # Runtime store tiering (ADR-0031). Separates the system-of-record (Postgres)
    # from the low-latency serving tier. `vector_backend` selects the
    # VectorBackend implementation: 'pgvector' (default — pgvector, dedicated
    # instance at scale) | 'memory' (in-process, tests / fail-safe) | 'qdrant'
    # (nhịp 2, metric-gated; not built yet). `store_tiering_enabled` is the
    # kill-switch: off → callers fall back to the in-DB path (fail-safe degrade),
    # so a serving-tier outage never takes the runtime down.
    vector_backend: str = "pgvector"
    store_tiering_enabled: bool = True

    # FPT Chat integration
    fptchat_enabled: bool = False
    fptchat_base_url: str = ""
    fptchat_bot_token: str = ""
    fptchat_escalation_group: str = ""
    fptchat_escalation_email: str = ""
    fptchat_rate_limit_rpm: int = 60
    fptchat_timeout_s: float = 10.0
    fptchat_max_retries: int = 3

    # Browser record/replay timeouts (seconds). Legacy aspx portals (e.g. the BI
    # report export) can take 20-40 min to generate a file, so these floors are
    # generous and env-tunable. A per-step `timeout_seconds` still overrides UP
    # (never below the floor). Default ceiling 90 min per the slow-portal SLA.
    replay_step_timeout_s: int = 60        # general click/fill/select actions
    replay_nav_timeout_s: int = 180        # page navigation (slow postback loads)
    replay_download_timeout_s: int = 5400  # download/export wait (report generation)
    # Recording Test Run is interactive: cap the download wait far below the 90-min
    # production floor so an OTP-gated (non-replayable) export fails fast + loud.
    recording_test_run_download_timeout_s: int = 120
    # Recording test-run LIVENESS (crash-recovery). The replay runs as an in-process
    # asyncio task inside the API pod; if that pod is rolled out / OOM-killed / crashes
    # mid-replay the task dies and the terminal result is never written, leaving the row
    # stuck at status='running'. The job emits a HEARTBEAT every
    # ``recording_test_run_heartbeat_interval_s``; a 'running' row whose heartbeat is
    # older than ``recording_test_run_liveness_timeout_s`` is treated as dead (failed) so
    # the UI stops polling in ~seconds instead of waiting out the long download budget.
    # A genuinely slow-but-alive replay keeps heart-beating, so a 60-min download is NOT
    # falsely failed — liveness is decoupled from total duration. Safe across replicas:
    # the owning pod heartbeats its own row regardless of which pod restarted.
    # 5s (was 20s): each tick also snapshots live per-step progress into test_result
    # so the UI (polling every 5s) shows which step is running. Still far below the
    # 120s liveness timeout; DB load is trivial at max 2 concurrent replays.
    recording_test_run_heartbeat_interval_s: int = 5
    recording_test_run_liveness_timeout_s: int = 120

    # --- PII redaction global control (pii-redaction-coverage-backlog G7) -----
    # `redaction_enabled` is the master kill-switch for the redact-before-send
    # layer; default ON so identity is always masked to the LLM. `redaction_strict`
    # is the fail-closed mode: when True, any path that would otherwise send raw
    # text on an unredactable / unknown-policy surface MUST redact or refuse
    # instead of sending unmasked PII. Default False keeps documented opt-outs
    # (e.g. job_analyzer's user-uploaded requirement) behaving as before, while
    # strict mode forces identity redaction even there.
    redaction_enabled: bool = True
    redaction_strict: bool = False

    # --- Worker-fidelity code-gen sandbox (worker-fidelity spec R-08) ----------
    # Code-gen (LLM-authored Python) is EXECUTION-GATED. It runs ONLY when
    # `codegen_sandbox_enabled` is True AND a gVisor runtime is available AND the
    # sandbox has passed security review + pen-test. Default OFF → fail-closed
    # (the interpreter rejects any spec requesting code-gen execution).
    codegen_sandbox_enabled: bool = False
    codegen_sandbox_runtime_class: str = "gvisor"   # k8s RuntimeClass (handler: runsc)
    codegen_sandbox_namespace: str = "ho-agentos"
    codegen_sandbox_image: str = "agentos-codegen-runner:dev"
    codegen_sandbox_timeout_s: int = 120            # hard wall-clock per run
    codegen_sandbox_cpu_limit: str = "1"
    codegen_sandbox_mem_limit: str = "512Mi"

    # --- DB connection pool (data-remediation Phase 2b) ----------------------
    # `db_pool_enabled` is the master kill-switch for the psycopg connection pool
    # that fronts the runtime/registry Postgres I/O. Default ON. When the pool is
    # unavailable (import fails, init raises) OR disabled here, the code AUTO-FALLS
    # BACK to a direct ``psycopg.connect()`` — byte-for-byte the legacy behavior —
    # so DB access can NEVER be broken by the pool. `db_pool_max_size` caps the
    # per-DSN pool; `db_pool_timeout_s` is the acquire wait before a fallback.
    db_pool_enabled: bool = True
    # Default 20/process ≥ llm_max_concurrency(8) + headroom (TD-0315): with a KB turn
    # no longer holding a pooled conn across the LLM wait, this is a CEILING rarely
    # reached (min_size=1 idle); well under Postgres max_connections=100 at few procs.
    db_pool_max_size: int = 20
    db_pool_timeout_s: float = 10.0

    # Optional external domain-pack dir (ops-mounted ConfigMap of <slug>.json).
    # Built-in packs always ship in the image (services/runtime/domain_packs/
    # builtin/); packs found here are applied in addition (built-in wins on slug
    # collision; all idempotent/seed-only). Empty = built-ins only.
    domain_packs_dir: str = ""

    # Phase-3a cache hardening: hard upper bound on the in-process L1 dict of the
    # unified ``sot_cache`` (per replica). The L1 was unbounded; this caps it so a
    # high-cardinality keyspace (e.g. per-(tenant,key) flag reads) cannot grow the
    # process RSS without limit. LRU eviction (OrderedDict) drops the oldest entry
    # past this size. Read DB-less at module load.
    sot_cache_l1_max_size: int = 2048

    # Content-safety guard verdict cache (spec llm-guardrails R-12). TTL (seconds)
    # for a cached guard decision in Redis, keyed by the normalised text + policy
    # version + direction + surface + tenant (a policy edit bumps the version →
    # the key changes → stale verdicts are never served). Keeps repeat questions
    # off the guard model. 0/negative disables the verdict cache entirely.
    guard_verdict_cache_ttl: int = 900

    # Item B / R-B2: when True, the spec-DAG validator treats an UNTYPED cross-worker
    # contract (a consumer fed by spec-bearing producers that declare no per-column
    # output schema) as a hard ERR_UNTYPED_OUTPUT error at activate time. Default
    # OFF → existing teams with untyped mock outputs are NOT rejected (fail-open
    # preserved); flip per-tenant once producers reliably declare schemas.
    strict_output_schema: bool = False

    # --- Temporal worker concurrency / task-queue isolation (MR-G / Hazard-4) --
    # The worker previously declared NO concurrency bound, so it inherited the SDK
    # default of 100 concurrent activities — a burst could spawn 100 threads/worker
    # invocations at once (memory/DB-connection pressure, the Docker-OOM class).
    # `worker_max_concurrent_activities` is a sane, env-tunable bound on simultaneous
    # activity executions per worker. `worker_max_concurrent_workflow_tasks` bounds
    # workflow-task slots similarly (kept generous — workflow tasks are cheap,
    # CPU-bound state transitions, not the long I/O the activity cap protects).
    worker_max_concurrent_activities: int = 20
    worker_max_concurrent_workflow_tasks: int = 50
    # Task-queue split (Hazard-4): when True the worker ALSO registers a SECOND
    # worker on `worker_fetch_task_queue` dedicated to the long (up-to-2h) external
    # fetch activities, so a slow portal fetch cannot starve the 30s control-plane
    # activities (load_workflow_def / set_run_status / record_approval_step) on the
    # default queue. Default OFF (single-queue). The split also requires the
    # activate/workflow side to ROUTE fetch steps to the fetch queue (a
    # determinism-sensitive workflow-body change), recorded as a follow-up; until
    # that lands, flipping this on ONLY stands up an idle second worker — the
    # default worker still registers AND serves the fetch activities, so fetch runs
    # are unaffected (NOT a half-wired state that breaks them).
    worker_fetch_queue_enabled: bool = False
    worker_fetch_task_queue: str = "agentos-fetch"
    worker_fetch_max_concurrent_activities: int = 10

    # --- Price-intelligence crawler (W5 T-5.1, teams-new-ai-native-redesign) ---
    # ``fetch_competitor_prices`` runs on its OWN dedicated task-queue so a slow /
    # rate-limited competitor crawl never blocks the main (finance) fetch queue.
    # Off-by-default `price_crawler_live` (read via config_flags) selects the
    # deterministic MOCK adapter; flip the flag + populate the allowlist to switch
    # to the real HTTP crawler. The allowlist is a ToS/legal gate: ONLY approved
    # source hosts are ever crawled (un-approved hosts are rejected, never fetched).
    price_crawler_queue_enabled: bool = False
    price_crawler_task_queue: str = "agentos-price-crawler"
    price_crawler_max_concurrent_activities: int = 5
    # Comma-separated host allowlist (e.g. "tiki.vn,shopee.vn"). EMPTY ⇒ no host
    # is approved, so the live crawler rejects everything (fail-closed — a deploy
    # must explicitly approve hosts after legal/ToS review before any real crawl).
    price_crawler_allowlist: str = ""
    # Optional outbound proxy for the live crawler (e.g. "http://proxy:8080").
    price_crawler_proxy: str = ""
    # Per-host politeness: minimum seconds between two requests to the SAME host
    # (token-bucket-ish rate-limit), and the HTTP request timeout.
    price_crawler_rate_limit_per_host_s: float = 2.0
    price_crawler_request_timeout_s: float = 20.0
    # Retry on transient HTTP errors: exponential backoff base × 2**attempt with
    # full jitter, capped at the max. ``robots`` honoured by default.
    price_crawler_max_retries: int = 3
    price_crawler_backoff_base_s: float = 0.5
    price_crawler_backoff_max_s: float = 30.0
    price_crawler_respect_robots: bool = True
    # User-Agent the live crawler presents (robots.txt is evaluated against it).
    price_crawler_user_agent: str = "AgentOSPriceBot/1.0 (+https://agentos.frt.vn/bot)"

    # --- Marketing social connector (W6 T-6.1, teams-new-ai-native-redesign) ---
    # ``An Đăng Bài`` (publish.post) publishes via the social connector. The off-by-
    # default ``social_publish_live`` flag (read via config_flags) selects the
    # deterministic MOCK sandbox adapter; flip the flag (+ store an FRT-owned page
    # token in the vault) to switch to the real FB/Zalo publisher (OQ-2). These tune
    # the LIVE adapter's HTTP behaviour; the mock path uses none of them.
    social_publish_request_timeout_s: float = 20.0
    # User-Agent the live FB/Zalo publisher presents on its API calls.
    social_publish_user_agent: str = "AgentOSSocialBot/1.0 (+https://agentos.frt.vn/bot)"

    # --- teams/new AI chat (teams-new-ai-native-redesign AC-8.3) -------------
    # Message budgets for POST /teach/{sid}/chat. The agentic tool-use loop
    # multiplies LLM cost per message (up to 6 tool rounds/turn), so the chat
    # door gets its own rate limit — the older /refine endpoint historically had
    # none. Enforced per SESSION and per USER over a rolling hour through the
    # shared tenant rate-limiter (Redis-backed when REDIS_URL is set; in-memory
    # per-process fallback otherwise — W7/AC-8.4: wire Redis before replicas>1).
    teams_chat_session_limit_per_hour: int = 30
    teams_chat_user_limit_per_hour: int = 120
    #: teams/new SESSION-CREATION budget per tenant per rolling hour (distinct from the
    #: chat limits above; a re-analyze of an existing session does NOT consume it). Was a
    #: hardcoded 20 in routes_teams — too low for active authoring/testing and scattered
    #: outside config. Tune via AGENTOS_TEAMS_SESSION_CREATE_LIMIT_PER_HOUR.
    teams_session_create_limit_per_hour: int = 100

    # --- Worker reuse at the Đề xuất step (spec teams-new-worker-reuse) ---------
    # ``skill_reuse_enabled`` is the master kill-switch for the "Dùng worker có sẵn"
    # picker: when False the list endpoint returns empty and the FE hides the
    # dropdown. ``skill_reuse_scope`` bounds WHICH previously-built workers (from
    # activated workflows) a caller may reuse:
    #   'platform' — every tenant's activated workflows (admin-like breadth).
    #   'tenant'   — only the caller's own tenant (DEFAULT; matches the hard
    #                multi-tenant isolation the /workflows list already enforces).
    #   'user'     — only workflows the caller created (created_by = username).
    # An invalid/unset value falls back to 'tenant' (the safest scope).
    skill_reuse_enabled: bool = Field(
        default=True, validation_alias="AGENTOS_WORKER_REUSE_ENABLED"
    )
    skill_reuse_scope: str = Field(default="tenant", validation_alias=AliasChoices(  # TD-0393
        "AGENTOS_SKILL_REUSE_SCOPE", "AGENTOS_WORKER_REUSE_SCOPE"))  # new name wins; old = alias

    # --- Portal-catalog self-service add permission (spec portal-catalog-self-service
    # R-9) --- Role required to POST a NEW portal to the catalog. EMPTY (default) =
    # any authenticated user may add (auth-default-allow, intentional: the catalog is
    # non-secret config, every write is audited). Set to a role name (must be in
    # auth.VALID_ROLES) to restrict, WITHOUT a code change. Read via a request-time
    # dependency in routes_portal_catalog — never os.getenv scattered.
    portal_add_role: str = Field(default="", validation_alias="AGENTOS_PORTAL_ADD_ROLE")

    # Browser-capture concurrency (env-tunable AGENTOS_*). Recording runs IN-PROCESS
    # on the single API event loop (live CDP screencast + input injection), so two
    # concurrent recordings contend on that one loop and freeze each other — cap them
    # until per-session pod isolation (Phase 1) lands. Test-run (replay) keeps its own
    # cap (browser memory); declared here too so it stops being a scattered
    # getattr-default in routes_recording_library.
    max_concurrent_recordings: int = 1
    max_concurrent_test_runs: int = 2

    # ── Multi-user record/replay isolation (spec browser-record-multiuser-isolation,
    # Design A = browser-server pool). Default OFF → the legacy in-process PHASE-0
    # path above is used unchanged (zero regression). When ON, record/test-run/replay
    # connect to the Playwright browser-server pool instead of launching Chromium on
    # the API event loop, and the GLOBAL caps above are replaced by the PER-TENANT
    # caps below. Per-tenant enable is layered on top via the tenant_config flag
    # ``recording.isolation`` (resolved in routes — mirrors teams.publish_gate). ──
    recording_isolation_enabled: bool = False
    # Per-tenant concurrency once isolation is ON (OQ-2 locked starting point).
    max_recordings_per_tenant: int = 3
    max_test_runs_per_tenant: int = 5
    # Playwright browser-server pool: the in-cluster ws endpoint of the pool Service
    # (e.g. ``ws://agentos-worker-browser:9333``). Empty → isolation cannot engage
    # (falls back to the in-process path even if the flag is ON — fail-safe).
    browser_pool_ws_endpoint: str = ""
    # Soft capacity hint per pool process (informational + admission control).
    browser_pool_max_contexts: int = 8
    # Listen params for the `playwright run-server` pool process itself (the
    # browser-worker container entrypoint reads these to build its run-server argv).
    # SoT mirrors infra/helm/agentos-worker values.yaml (browserWorker.serverPort /
    # maxClients); declared here so the launcher needs no scattered os.environ. The
    # launcher fail-safes to the same literals if this import ever fails at boot.
    browser_pool_server_port: int = 9333
    browser_pool_max_clients: int = 16
    # Pool connect() timeout (ms). ``chromium.connect()`` launches a FRESH browser
    # server-side per connection, so keep it generous (cold launch) but BOUNDED and
    # CONFIGURABLE: a wedged pool accepts the TCP/WS upgrade in ~60ms yet hangs the
    # browser-launch handshake, so a hard-coded 30s made the caller stall 30s before
    # the (OOM-risk) in-process fallback. Tune DOWN (e.g. 10000) once the pool is
    # healthy (tini reaping + sized /dev/shm) so a genuine wedge surfaces fast.
    browser_pool_connect_timeout_ms: int = 30_000
    # Health-probe timeout (ms) — a SHORTER bound for the active readiness probe
    # (browser_pool_client.health_check), which connect()s + close()s to prove the
    # pool can actually hand back a browser. The k8s tcpSocket probe only proves the
    # port is open (TCP accepts even when the launch handshake is hung) — this is the
    # gap that let a wedged pool pass readiness; the app-side probe closes it.
    browser_pool_health_timeout_ms: int = 10_000
    # Idle live-recording session GC: tear the browser context down after this many
    # seconds with no client WS activity (R-8 leak guard).
    recording_idle_timeout_seconds: int = 600
    # Orphan-'closing' sweep (R-2): a row the reaper marked 'closing' but never got
    # to close() (crashed reaper / dead pod) is stuck — gc_idle only looks at
    # 'active' rows. Delete rows stuck 'closing' longer than this so the registry
    # self-heals. Generous default so a slow-but-alive teardown is never reaped.
    recording_closing_stale_seconds: int = 300
    # Owner-pod WS routing (recording-owner-pod-ws-routing): this api pod's own
    # in-cluster IP, injected via the downward API (env AGENTOS_POD_IP ←
    # fieldRef status.podIP). A live recording's pooled browser context is bound to
    # the connection of the api pod that handled /start and is NOT re-attachable from
    # another pod; with api replicas>1 the /stream WS (and /stop, /discard) can land
    # on a DIFFERENT pod, so each pod stamps its own addr on the live-session row and
    # a non-owning pod reverse-proxies to the owner (self_pod_addr()). When the env is
    # NOT injected (e.g. company-CI generic chart has no fieldRef block), self_pod_addr
    # falls back to runtime self-discovery (_discover_pod_ip); only if THAT also fails
    # does routing degrade to the legacy local-only behaviour (fail-safe: never proxy
    # when we don't know our own address).
    pod_ip: str = ""

    if BaseSettings is not object:
        model_config = SettingsConfigDict(env_prefix="AGENTOS_", extra="ignore")


if BaseSettings is object:  # pragma: no cover - only when pydantic-settings is missing
    # TD-0114 [P3]: the pydantic-missing ``_Fallback`` (mirrors every Settings field via
    # os.environ) lives in config_fallback.py to keep this module under the 500-LOC
    # ceiling. TD-0112 [P2] normalises ``_Fallback.environment`` there.
    from .config_fallback import _Fallback  # noqa: E402  (re-import — single config surface)
    settings = _Fallback()  # type: ignore
else:
    # TD-0609 [P1]: no catch-all here. A malformed env value (e.g. "4096'") is a
    # deploy error: it must stop boot with pydantic's ValidationError naming the
    # field, not degrade to ``_Fallback`` and crash later on an unrelated attribute.
    settings = Settings()


# ── Dynamic env accessors ────────────────────────────────────────────────────
# `settings` is frozen at import; these read os.environ at CALL time so they pick
# up deploy config AND per-test monkeypatching. Centralizing the reads here keeps
# os.environ out of scattered call sites (code-health guardrail) while preserving
# the dynamic behavior the test suite + feature flags rely on.

def get_db_url(default: str = "") -> str:
    """The Postgres DSN (``AGENTOS_DB_URL``). Read dynamically — tests reload the
    app with a patched DSN, so this must not be frozen at import."""
    return os.environ.get("AGENTOS_DB_URL", default)


def get_migrate_version(default: str = "unknown") -> str:
    """Version stamp recorded in the ``schema_migrations`` deploy ledger — the image
    tag / git sha the gated migrate (``services.runtime.migrate``) ran from. Prefers
    an explicit ``MIGRATE_VERSION``, then the pipeline's ``IMAGE_TAG`` / ``GIT_SHA``.
    Read dynamically (set per deploy). Never the DSN — no secrets in the ledger."""
    return (
        os.environ.get("MIGRATE_VERSION")
        or os.environ.get("IMAGE_TAG")
        or os.environ.get("GIT_SHA")
        or default
    )


def get_pod_hostname(default: str = "migrate-job") -> str:
    """The pod/host name (Kubernetes sets ``HOSTNAME`` to the pod name) — recorded as
    the ledger's ``applied_by`` so a deploy can be traced to the Job that ran it."""
    return os.environ.get("HOSTNAME", default)


_DISCOVERED_POD_IP: str | None = None  # process-cached self IP ("" = tried, none found)


def _discover_pod_ip() -> str:
    """Best-effort discovery of THIS pod's primary in-cluster IPv4 when the downward
    API env (``AGENTOS_POD_IP``) is NOT injected — e.g. on company-CI where a generic
    shared Helm chart deploys the api without a ``fieldRef: status.podIP`` env block.

    Uses the standard UDP-connect trick: ``connect()`` on a datagram socket makes the
    kernel pick the source IP it would route an outbound packet from (no packet is
    actually sent); on a k8s flat pod network that source IP is this pod's own
    peer-reachable IP — the same value the downward API would inject. Cached for the
    process lifetime so every call returns the SAME address (the ``owner == self_addr``
    comparison in routes_recording depends on stability). Returns ``""`` (fail-safe →
    no proxy, local-only) on any error or if only a loopback address is available."""
    global _DISCOVERED_POD_IP
    if _DISCOVERED_POD_IP is not None:
        return _DISCOVERED_POD_IP
    ip = ""
    try:
        import socket

        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))  # arbitrary non-loopback; sets route only
            cand = s.getsockname()[0]
        finally:
            s.close()
        if cand and not cand.startswith("127.") and cand != "0.0.0.0":
            ip = cand
    except Exception:  # noqa: BLE001 - discovery is best-effort; "" keeps it fail-safe
        logging.getLogger(__name__).debug(
            "pod-ip self-discovery failed; owner-proxy stays local-only"
        )
    _DISCOVERED_POD_IP = ip
    return ip


def self_pod_addr(*, port: int = 8000) -> str:
    """This api pod's own in-cluster address ``"<podIP>:<port>"`` for owner-pod WS
    routing (recording-owner-pod-ws-routing), or ``""`` when unknown.

    Resolution order: (1) downward-API env ``AGENTOS_POD_IP`` ← fieldRef
    ``status.podIP`` (read dynamically from os.environ at CALL time, since ``settings``
    is frozen at import), (2) the parsed ``pod_ip`` setting, (3) runtime self-discovery
    (:func:`_discover_pod_ip`) for deploys whose chart does not inject the env (e.g.
    company-CI generic chart). Empty (not in k8s / discovery failed) → the caller MUST
    skip owner-proxy and use local-only routing (fail-safe: never proxy when we don't
    know our own address — owner_pod is then stamped empty so the proxy branch is
    never taken)."""
    ip = (os.environ.get("AGENTOS_POD_IP", "") or getattr(settings, "pod_ip", "") or "").strip()
    if not ip:
        ip = _discover_pod_ip()
    return f"{ip}:{port}" if ip else ""


def is_test_mode() -> bool:
    """True when running under the test harness — read dynamically.

    Detected via ``PYTEST_CURRENT_TEST`` (pytest sets it for the duration of every
    test) OR a ``sqlite://`` DSN (the conftest test/dev signal — production never
    uses sqlite). This is the gate the registry stores use to FAIL CLOSED in
    non-test mode (a non-Postgres DSN must raise, never silently serve ephemeral
    in-memory seed). Centralized here so callers don't scatter ``os.environ`` reads
    (code-health guardrail)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    return get_db_url().startswith("sqlite://")


def get_domain_packs_dir() -> str:
    """Optional external domain-pack dir (``AGENTOS_DOMAIN_PACKS_DIR``). Read
    dynamically. Empty ⇒ built-in packs only (which always ship in the image)."""
    raw = os.environ.get("AGENTOS_DOMAIN_PACKS_DIR")
    if raw is not None:
        return raw.strip()
    return str(getattr(settings, "domain_packs_dir", "") or "")


def get_db_pool_enabled() -> bool:
    """Whether the psycopg connection pool is engaged (``AGENTOS_DB_POOL_ENABLED``).

    Read dynamically (tests toggle it per-case). Default ON. When False — or when
    the pool is otherwise unavailable — the runtime/registry stores fall back to a
    direct ``psycopg.connect()``, identical to the pre-pool behavior. The pool can
    NEVER break DB access; this flag only chooses whether to *try* the pool."""
    raw = os.environ.get("AGENTOS_DB_POOL_ENABLED")
    if raw is not None:
        return raw.lower() == "true"
    return bool(getattr(settings, "db_pool_enabled", True))


def get_db_pool_max_size() -> int:
    """Max connections per DSN pool (``AGENTOS_DB_POOL_MAX_SIZE``, default 20)."""
    raw = os.environ.get("AGENTOS_DB_POOL_MAX_SIZE")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return int(getattr(settings, "db_pool_max_size", 20))


def get_db_pool_timeout_s() -> float:
    """Seconds to wait for a pooled connection before falling back to a direct
    connect (``AGENTOS_DB_POOL_TIMEOUT_S``, default 10.0)."""
    raw = os.environ.get("AGENTOS_DB_POOL_TIMEOUT_S")
    if raw is not None:
        try:
            return float(raw)
        except ValueError:
            pass
    return float(getattr(settings, "db_pool_timeout_s", 10.0))


# ── Temporal worker concurrency / task-queue (MR-G / Hazard-4) ───────────────
# Read dynamically so a deploy env overlay (or a test monkeypatch) tunes the
# worker without a code change, mirroring the other infra accessors. Defaults
# fall back to the frozen ``settings`` value (then the literal) so behavior is
# identical whether pydantic-settings is present or the ``_Fallback`` is used.


def get_worker_max_concurrent_activities() -> int:
    """Max simultaneous activity executions per worker
    (``AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES``, default 20).

    Caps the SDK default of 100 so an activity burst cannot spawn ~100 concurrent
    worker invocations (memory / DB-connection pressure)."""
    raw = os.environ.get("AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return int(getattr(settings, "worker_max_concurrent_activities", 20))


def get_worker_max_concurrent_workflow_tasks() -> int:
    """Max simultaneous workflow-task slots per worker
    (``AGENTOS_WORKER_MAX_CONCURRENT_WORKFLOW_TASKS``, default 50)."""
    raw = os.environ.get("AGENTOS_WORKER_MAX_CONCURRENT_WORKFLOW_TASKS")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return int(getattr(settings, "worker_max_concurrent_workflow_tasks", 50))


def get_parallel_frontier_enabled() -> bool:
    """Kill-switch for the Temporal intra-run parallel frontier scheduler
    (``AGENTOS_PARALLEL_FRONTIER_ENABLED``, default true) — teams-unified-flow R-14.

    When True (default) ``workflow._run_frontier`` runs independent DAG branches
    concurrently. When False, the operator forces the parallelizable steps to run
    one-at-a-time WITHOUT changing determinism or the graph (a safety throttle, not a
    behaviour fork). Read dynamically so a deploy overlay / test monkeypatch can flip it
    without reconstructing Settings. NOTE: the R-09 barrier-ancestor coherence assertion
    runs UNCONDITIONALLY and is NOT gated by this flag."""
    raw = os.environ.get("AGENTOS_PARALLEL_FRONTIER_ENABLED")
    if raw is not None:
        return raw.lower() == "true"
    return bool(getattr(settings, "parallel_frontier_enabled", True))


def get_policies_dir() -> str:
    """Filesystem dir the governance ``PolicyEngine`` reads ``*.json`` policy files
    from (``AGENTOS_POLICIES_DIR``, default = the repo-root ``policies/`` dir).

    Single source of truth for BOTH governance engines: the in-process dev
    ``executor_governance.handle_governance_gate`` and the Temporal
    ``governance_decide`` / ``policy_evaluate`` activities all resolve their policy
    dir HERE, so they evaluate the IDENTICAL policy set (parity — MR-H). Previously
    each hardcoded its own path (the dev engine's pointed at the non-existent
    ``services/policies``), a config smell + a parity bug. Env-overridable so a
    deploy overlay or a hermetic test can point both engines at an isolated dir."""
    raw = os.environ.get("AGENTOS_POLICIES_DIR")
    if raw:
        return raw
    return str(Path(__file__).resolve().parent.parent.parent / "policies")


def get_worker_fetch_queue_enabled() -> bool:
    """Whether the worker ALSO stands up a second worker on the dedicated fetch
    task-queue (``AGENTOS_WORKER_FETCH_QUEUE_ENABLED``, default false).

    Hazard-4 task-queue isolation: when on, long external fetch activities run on a
    separate queue so they cannot starve the 30s control-plane activities. NOTE:
    routing fetch STEPS to that queue is a recorded follow-up — enabling this alone
    only registers the second worker."""
    raw = os.environ.get("AGENTOS_WORKER_FETCH_QUEUE_ENABLED")
    if raw is not None:
        return raw.lower() == "true"
    return bool(getattr(settings, "worker_fetch_queue_enabled", False))


def get_worker_fetch_task_queue() -> str:
    """Name of the dedicated long-fetch task queue
    (``AGENTOS_WORKER_FETCH_TASK_QUEUE``, default ``agentos-fetch``)."""
    raw = os.environ.get("AGENTOS_WORKER_FETCH_TASK_QUEUE")
    if raw is not None and raw.strip():
        return raw.strip()
    return str(getattr(settings, "worker_fetch_task_queue", "agentos-fetch"))


def get_effective_fetch_task_queue() -> str:
    """The fetch task queue to ROUTE fetch steps to, or '' when routing is OFF
    (MR-N / P1-9).

    Returns the dedicated fetch queue name ONLY when fetch-split is enabled
    (``get_worker_fetch_queue_enabled()``); otherwise returns '' so the workflow
    body routes fetch steps to the DEFAULT queue (today's behaviour). This is the
    single resolver the ``load_workflow_def`` activity reads so the queue name
    reaches the deterministic workflow body via the loaded definition (NOT via
    ``os.environ`` in the workflow body). Distinct from ``get_worker_fetch_task_queue``
    (which names the second worker's queue and is read only inside the worker's
    fetch-split branch)."""
    if not get_worker_fetch_queue_enabled():
        return ""
    return get_worker_fetch_task_queue()


def get_worker_fetch_max_concurrent_activities() -> int:
    """Activity concurrency bound for the dedicated fetch worker
    (``AGENTOS_WORKER_FETCH_MAX_CONCURRENT_ACTIVITIES``, default 10)."""
    raw = os.environ.get("AGENTOS_WORKER_FETCH_MAX_CONCURRENT_ACTIVITIES")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return int(getattr(settings, "worker_fetch_max_concurrent_activities", 10))


# ── Price-intelligence crawler (W5 T-5.1) ────────────────────────────────────
# All read os.environ at CALL time (deploy + test monkeypatch) and fall back to
# the Settings singleton. The crawler service imports ONLY these — no scattered
# os.environ in the crawler module (code-health guardrail §4.1).

def get_price_crawler_queue_enabled() -> bool:
    """Whether the worker stands up a SECOND worker on the dedicated price-crawler
    task-queue (``AGENTOS_PRICE_CRAWLER_QUEUE_ENABLED``, default false).

    Mirrors the finance fetch split: ``fetch_competitor_prices`` is a long /
    rate-limited external crawl, so it runs on its own queue and never starves the
    main fetch or control-plane queues."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_QUEUE_ENABLED")
    if raw is not None:
        return raw.lower() == "true"
    return bool(getattr(settings, "price_crawler_queue_enabled", False))


def get_price_crawler_task_queue() -> str:
    """Name of the dedicated price-crawler task queue
    (``AGENTOS_PRICE_CRAWLER_TASK_QUEUE``, default ``agentos-price-crawler``)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_TASK_QUEUE")
    if raw is not None and raw.strip():
        return raw.strip()
    return str(getattr(settings, "price_crawler_task_queue", "agentos-price-crawler"))


def get_price_crawler_max_concurrent_activities() -> int:
    """Activity concurrency bound for the dedicated price-crawler worker
    (``AGENTOS_PRICE_CRAWLER_MAX_CONCURRENT_ACTIVITIES``, default 5)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_MAX_CONCURRENT_ACTIVITIES")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return int(getattr(settings, "price_crawler_max_concurrent_activities", 5))


def get_price_crawler_allowlist() -> list[str]:
    """ToS/legal allowlist of approved source hosts the LIVE crawler may crawl
    (``AGENTOS_PRICE_CRAWLER_ALLOWLIST``, comma-separated; default EMPTY).

    Empty ⇒ no host approved ⇒ the live crawler rejects every target (fail-closed:
    a deploy must explicitly approve hosts after legal review). Hosts are lowercased
    and stripped of any scheme/path so ``https://tiki.vn/x`` and ``tiki.vn`` match."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_ALLOWLIST")
    if raw is None:
        raw = str(getattr(settings, "price_crawler_allowlist", "") or "")
    hosts: list[str] = []
    for part in raw.split(","):
        host = part.strip().lower()
        if not host:
            continue
        # Normalise an accidental scheme/path/port to the bare host.
        if "://" in host:
            host = host.split("://", 1)[1]
        host = host.split("/", 1)[0].split(":", 1)[0]
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def get_price_crawler_proxy() -> str | None:
    """Optional outbound proxy for the LIVE crawler (``AGENTOS_PRICE_CRAWLER_PROXY``);
    ``None`` when unset so the HTTP client is built without a proxy."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_PROXY")
    if raw is None:
        raw = str(getattr(settings, "price_crawler_proxy", "") or "")
    raw = raw.strip()
    return raw or None


def get_price_crawler_rate_limit_per_host_s() -> float:
    """Minimum seconds between two requests to the SAME host (per-host rate-limit;
    ``AGENTOS_PRICE_CRAWLER_RATE_LIMIT_PER_HOST_S``, default 2.0)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_RATE_LIMIT_PER_HOST_S")
    if raw is not None:
        try:
            return float(raw)
        except ValueError:
            pass
    return float(getattr(settings, "price_crawler_rate_limit_per_host_s", 2.0))


def get_price_crawler_request_timeout_s() -> float:
    """HTTP request timeout for the live crawler
    (``AGENTOS_PRICE_CRAWLER_REQUEST_TIMEOUT_S``, default 20.0)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_REQUEST_TIMEOUT_S")
    if raw is not None:
        try:
            return float(raw)
        except ValueError:
            pass
    return float(getattr(settings, "price_crawler_request_timeout_s", 20.0))


def get_price_crawler_max_retries() -> int:
    """Max retry attempts on transient HTTP errors
    (``AGENTOS_PRICE_CRAWLER_MAX_RETRIES``, default 3)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_MAX_RETRIES")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return int(getattr(settings, "price_crawler_max_retries", 3))


def get_price_crawler_backoff_base_s() -> float:
    """Exponential-backoff base seconds (``AGENTOS_PRICE_CRAWLER_BACKOFF_BASE_S``,
    default 0.5). Sleep = min(base × 2**attempt, max) × full-jitter."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_BACKOFF_BASE_S")
    if raw is not None:
        try:
            return float(raw)
        except ValueError:
            pass
    return float(getattr(settings, "price_crawler_backoff_base_s", 0.5))


def get_price_crawler_backoff_max_s() -> float:
    """Backoff cap seconds (``AGENTOS_PRICE_CRAWLER_BACKOFF_MAX_S``, default 30.0)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_BACKOFF_MAX_S")
    if raw is not None:
        try:
            return float(raw)
        except ValueError:
            pass
    return float(getattr(settings, "price_crawler_backoff_max_s", 30.0))


def get_price_crawler_respect_robots() -> bool:
    """Whether the live crawler honours robots.txt
    (``AGENTOS_PRICE_CRAWLER_RESPECT_ROBOTS``, default true). Default-ON: a
    disallowed path is skipped (never fetched)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_RESPECT_ROBOTS")
    if raw is not None:
        return raw.lower() == "true"
    return bool(getattr(settings, "price_crawler_respect_robots", True))


def get_price_crawler_user_agent() -> str:
    """User-Agent the live crawler presents; robots.txt is evaluated against it
    (``AGENTOS_PRICE_CRAWLER_USER_AGENT``)."""
    raw = os.environ.get("AGENTOS_PRICE_CRAWLER_USER_AGENT")
    if raw is not None and raw.strip():
        return raw.strip()
    return str(getattr(
        settings, "price_crawler_user_agent",
        "AgentOSPriceBot/1.0 (+https://agentos.frt.vn/bot)"))


def get_social_publish_request_timeout_s() -> float:
    """HTTP request timeout for the LIVE FB/Zalo publisher
    (``AGENTOS_SOCIAL_PUBLISH_REQUEST_TIMEOUT_S``, default 20.0). The mock adapter
    does no HTTP and ignores this."""
    raw = os.environ.get("AGENTOS_SOCIAL_PUBLISH_REQUEST_TIMEOUT_S")
    if raw is not None:
        try:
            return float(raw)
        except ValueError:
            pass
    return float(getattr(settings, "social_publish_request_timeout_s", 20.0))


def get_social_publish_user_agent() -> str:
    """User-Agent the live FB/Zalo publisher presents on its API calls
    (``AGENTOS_SOCIAL_PUBLISH_USER_AGENT``)."""
    raw = os.environ.get("AGENTOS_SOCIAL_PUBLISH_USER_AGENT")
    if raw is not None and raw.strip():
        return raw.strip()
    return str(getattr(
        settings, "social_publish_user_agent",
        "AgentOSSocialBot/1.0 (+https://agentos.frt.vn/bot)"))


def get_redis_url() -> str | None:
    """Redis URL for the rate limiter / caches (``REDIS_URL``); None → in-memory."""
    return os.environ.get("REDIS_URL")


def get_teams_upload_dir() -> str:
    """Local fallback dir for team requirement uploads (``TEAMS_UPLOAD_DIR``)."""
    return os.environ.get("TEAMS_UPLOAD_DIR", "/tmp/agentos")


# ── Feature-flag + policy env accessors ──────────────────────────────────────
# Moved to ``config_flags`` (config-sot P5) to keep this module under the 500-LOC
# guardrail; re-exported below (after ``settings`` exists) so callers keep
# importing them from ``services.api.config`` — the single config surface.


# ── Per-tenant business tunables (config-sot P3 → tenant_config) ─────────────
# The non-boolean tunables (bottleneck weights / goal tolerance) + the per-tenant
# reporting timezone live in ``config_tunables`` to keep this file bounded; they
# are re-exported below (after ``settings`` is constructed) so ``config`` stays
# the single import surface. See the re-export block near the end of this module.


def llm_mock_enabled(override: bool | None = None) -> bool:
    """Whether AI features run in deterministic mock mode (``LLM_MOCK``). An
    explicit ``override`` (the per-call ``mock=`` arg) wins; else read the env."""
    if override is not None:
        return override
    return os.environ.get("LLM_MOCK", "0") in ("1", "true")


def llm_op_cost_budget_usd() -> float:
    """Global per-call USD ceiling for the ``llm_generate`` runtime op (W4 T-4.1).

    Read through the ``settings`` singleton (no scattered ``os.environ``). 0 (or
    negative) disables the GLOBAL cap; a per-op ``params.cost_budget_usd`` still
    applies. Any read error → the code default (fail-safe, never unbounded)."""
    try:
        return float(settings.llm_op_cost_budget_usd)
    except Exception:  # noqa: BLE001 - fail-safe: bad/missing value → code default
        return 0.50


# ── Local data paths (used by API for uploads & template lookup) ─────────────
DATA_DIR = Path(os.environ.get("AGENTOS_DATA_DIR", str(Path.home() / ".agentos")))
UPLOAD_DIR = DATA_DIR / "uploads"
WORKSPACE_DIR = DATA_DIR / "workspaces"
TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "templates"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)


# ── Legacy module-level constants (back-compat) ──────────────────────────────
DB_URL = settings.db_url

KEYCLOAK_ISSUER = settings.keycloak_issuer
KEYCLOAK_AUDIENCE = settings.keycloak_audience
DEV_AUTH = settings.dev_auth
JWT_DEV_SECRET = settings.dev_jwt_secret

# ── Fail-safe: dev auth is ALLOWED only in a development tier ────────────────
# Imported HERE rather than relying on the re-export block at the end of this module: that
# block runs after this guard, and the guard must not be reordered below the constants that
# consumers read.
from .config_infra import classify_environment, resolve_dev_auth  # noqa: E402
# Inverted from a blocklist on 2026-07-27 (TD-0126/TD-0110). The old test was
# ``environment in ("production", "staging")``, which left dev auth ENABLED for every name
# it did not recognise — measured: AGENTOS_ENVIRONMENT=prod kept DEV_AUTH=True while the
# browser TLS policy (which used a different tuple for the same variable) correctly treated
# ``prod`` as production. One vocabulary now owns both decisions, and an unrecognised or
# mistyped environment refuses instead of qualifying.
_environment = (settings.environment or "").strip().lower()
if not resolve_dev_auth(DEV_AUTH, _environment) and DEV_AUTH:
    logging.getLogger(__name__).critical(
        "DEV_AUTH=True in %r environment (classified %s) — forcing dev_auth OFF",
        _environment or "<unset>",
        classify_environment(_environment),
    )
    DEV_AUTH = False

# If dev_auth is active but no secret configured, use a local-only fallback.
# The allowlist guard above ensures this only ever runs in a development tier.
if DEV_AUTH and not JWT_DEV_SECRET:
    JWT_DEV_SECRET = "dev-secret-local-only-for-testing-only"


# ── Re-export per-tenant tunables (config-sot P3) ────────────────────────────
# Imported at the END so ``settings`` already exists when ``config_tunables``
# does ``from .config import settings`` (avoids an import cycle). Callers keep
# importing these from ``services.api.config`` — the single config surface.
from .config_tunables import (  # noqa: E402,F401  (late import to avoid cycle; re-export)
    bottleneck_min_sample,
    bottleneck_pending_sla_hours,
    bottleneck_weight_blocked,
    bottleneck_weight_escalation,
    bottleneck_weight_retry,
    bottleneck_weight_wait,
    goal_status_tolerance,
    integration_url,
    llm_feature_tier,
    tenant_timezone,
)

# ── Re-export feature-flag + policy accessors (config-sot P5 split) ───────────
# Late import (after ``settings`` exists) — ``config_flags`` does
# ``from .config import settings``. Callers keep importing these from
# ``services.api.config``.
from .config_flags import (  # noqa: E402,F401  (late import to avoid cycle; re-export)
    ANALYZER_MODES,
    ai_synthetic_only,
    ai_synthetic_only_source,
    analyzer_mode,
    analyzer_mode_source,
    ff_rerun_skill_enabled,
    ff_rerun_skill_source,
    fptchat_configured,
    fptchat_enabled,
    fptchat_enabled_source,
    frtai_cancel_live,
    frtai_cancel_live_source,
    frtai_resubmit_live,
    frtai_resubmit_live_source,
    get_embedding_backend,
    get_embedding_dim,
    get_embedding_model,
    get_memory_policy,
    get_memory_runtime_enabled,
    get_memory_semantic_top_k,
    get_retrieval_eval_k,
    get_retrieval_min_recall,
    get_store_tiering_enabled,
    rbac_parameterized_enabled,
    rbac_parameterized_source,
    get_vector_backend,
    intake_mask_open,
    intake_mask_open_source,
    memory_runtime_enabled_source,
    price_crawler_live,
    price_crawler_live_source,
    social_publish_live,
    social_publish_live_source,
    redaction_enabled,
    redaction_enabled_source,
    cross_domain_enabled,
    cross_domain_enabled_source,
    redaction_strict,
    redaction_strict_source,
    strict_output_schema,
    strict_output_schema_source,
)

# ── Re-export infra env accessors (config-sot P5 / B7) ───────────────────────
# ``config_infra`` reads no module-level state from config.py, so this can import
# at any point; kept here next to the other re-exports for a single surface.
from .config_infra import (  # noqa: E402,F401  (re-export — single config surface)
    get_api_base,
    get_api_internal_url,
    get_bi_base_url,
    get_bi_export_timeout_ms,
    get_bi_report_path,
    get_bi_url_for_tenant,
    get_browser_ignore_https_errors,
    get_browser_mode,
    get_browser_proxy,
    get_browser_worker_token,
    get_cors_allowed_origins,
    get_cqt_base_url,
    get_cqt_base_url_for_tenant,
    get_deploy_environment,
    get_worker_metrics_port,
    resolve_dev_auth,
    classify_environment,
    dev_auth_allowed,
    is_ci_environment,
    is_production_environment,
    PRODUCTION_ENVIRONMENTS,
    STAGING_ENVIRONMENTS,
    CI_ENVIRONMENTS, TLS_BYPASS_ENVIRONMENTS,
    DEVELOPMENT_ENVIRONMENTS,
    get_df_backend,
    get_df_dual_write,
    get_einvoice_portal_origin,
    get_einvoice_portal_origin_for_tenant,
    get_fptshop_bi_url,
    get_fptshop_bi_url_for_tenant,
    get_keycloak_admin_client_secret,
    get_keycloak_client_secret,
    get_keycloak_internal_url,
    get_llm_model,
    get_llm_tier_config,
    get_image_fetch_timeout_s,
    get_image_host_allowlist,
    get_image_max_bytes,
    get_scoring_max_images,
    get_scoring_vision_enabled,
    get_longchau_bi_url,
    get_longchau_bi_url_for_tenant,
    get_otel_endpoint,
    get_otel_service_name,
    get_require_temporal,
    get_s3_bucket,
    get_signal_reconciler_interval_seconds,
    get_s3_bucket_if_set,
    get_s3_endpoint,
    get_temporal_host,
    get_temporal_namespace,
    get_vault_key,
)
