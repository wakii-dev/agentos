"""Pydantic-missing fallback for :mod:`services.api.config` (TD-0114 [P3]).

Extracted VERBATIM from ``config.py`` to keep that app-wide module under the
500-LOC code-health ceiling. This ``_Fallback`` class mirrors every ``Settings``
field by reading ``os.environ`` directly; ``config.py`` imports it and does
``settings = _Fallback()`` on the ``except`` path so the fallback is byte-identical
to the inline definition it replaced. The ONLY intentional change vs. the original
inline block is the TD-0112 [P2] normalisation of ``environment`` (strip + lower),
mirroring the pydantic ``@field_validator`` on ``Settings`` — see the field below.
"""
from __future__ import annotations

import os

#: Dev-only S3 fallbacks (local MinIO). ONE definition: ``_Fallback`` reads them and
#: ``config_infra.assert_no_dev_s3_fallback`` refuses them in production (R-2).
#: ``Settings`` in ``config.py`` repeats the literals — pinned equal by a test.
DEV_S3_ENDPOINT = "http://localhost:9000"
DEV_S3_ACCESS_KEY = "minioadmin"
DEV_S3_SECRET_KEY = "minioadmin12345"


class _Fallback:
    dev_auth = os.environ.get("AGENTOS_DEV_AUTH", "1") == "1"
    dev_full_access_enabled = os.environ.get("AGENTOS_DEV_FULL_ACCESS_ENABLED", "0") == "1"
    db_url = os.environ.get("AGENTOS_DB_URL", "postgresql://agentos:agentos@localhost:5432/agentos")
    temporal_host = os.environ.get("AGENTOS_TEMPORAL_HOST", "localhost:7233")
    keycloak_issuer = os.environ.get(
        "AGENTOS_KEYCLOAK_ISSUER", "http://localhost:8080/realms/ho-agentos"
    )
    keycloak_jwks_url = os.environ.get(
        "AGENTOS_KEYCLOAK_JWKS_URL",
        "http://localhost:8080/realms/ho-agentos/protocol/openid-connect/certs",
    )
    keycloak_audience = os.environ.get("AGENTOS_KEYCLOAK_AUDIENCE", "agentos-api")
    s3_endpoint = os.environ.get("AGENTOS_S3_ENDPOINT", DEV_S3_ENDPOINT)
    # Host a PRESIGNED url is minted for — what a browser or an enrolled machine
    # dials, which is NOT reachable at ``s3_endpoint`` (that one is in-cluster).
    #
    # AD-2: the default is EMPTY on purpose, here and in ``Settings``.
    # ``s3_client.get_s3_presign_client`` reads ``s3_external_url or
    # s3_endpoint``, so empty degrades to the in-cluster endpoint — a URL that
    # fails loudly from outside — instead of naming a host this deployment does
    # not own. It used to default to the PREVIOUS platform's object-store host,
    # which on a developer machine owns port 80 and therefore *answered*: every
    # pod that missed the env handed each machine an upload URL pointing at the
    # other system's store, which 404'd (handoff v3-e2e-device §4). ADR-0069
    # forbids a v3 default carrying the previous platform's name at all.
    # The real external host is deployment data: ``AGENTOS_S3_EXTERNAL_URL`` in
    # ``infra/helm/agentos-{api,worker}/values*.yaml``.
    s3_external_url = os.environ.get("AGENTOS_S3_EXTERNAL_URL", "")
    s3_bucket = os.environ.get("AGENTOS_S3_BUCKET", "agentos-artifacts")
    s3_access_key = os.environ.get("AGENTOS_S3_ACCESS_KEY", DEV_S3_ACCESS_KEY)
    s3_secret_key = os.environ.get("AGENTOS_S3_SECRET_KEY", DEV_S3_SECRET_KEY)
    dev_jwt_secret = os.environ.get("AGENTOS_DEV_JWT_SECRET", "")
    # LLM / AI
    anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    xlsx_formula_max_cells = int(
        os.environ.get("AGENTOS_XLSX_FORMULA_MAX_CELLS", "500000")
    )
    # teams/new job analyzer mode (teams-unified-flow R-04 / R-14)
    analyzer_mode = os.environ.get("AGENTOS_ANALYZER_MODE", "auto")
    # Worker reuse (spec teams-new-worker-reuse)
    skill_reuse_enabled = os.environ.get("AGENTOS_WORKER_REUSE_ENABLED", "true").lower() == "true"
    # TD-0393: canonical AGENTOS_SKILL_REUSE_SCOPE first; the v2 name is a deprecated alias.
    skill_reuse_scope = (os.environ.get("AGENTOS_SKILL_REUSE_SCOPE")
                         or os.environ.get("AGENTOS_WORKER_REUSE_SCOPE", "tenant"))
    # Temporal intra-run parallel frontier kill-switch (R-14)
    parallel_frontier_enabled = os.environ.get(
        "AGENTOS_PARALLEL_FRONTIER_ENABLED", "true").lower() == "true"
    # Environment — TD-0112 [P2]: strip + lowercase so ``settings.environment`` is ONE
    # canonical value for ALL consumers (matches the Settings @field_validator and
    # config_infra.get_deploy_environment). Unset ⇒ default "development" (identical).
    environment = os.environ.get("AGENTOS_ENVIRONMENT", "development").strip().lower()
    # Domain-pack SDK CLI target (R-D2)
    api_url = os.environ.get("AGENTOS_API_URL", "http://localhost:8000")
    # ROI / value-metrics default assumptions (D1)
    roi_manual_minutes_per_step = float(
        os.environ.get("AGENTOS_ROI_MANUAL_MINUTES_PER_STEP", "15.0"))
    roi_loaded_labor_rate_usd = float(
        os.environ.get("AGENTOS_ROI_LOADED_LABOR_RATE_USD", "25.0"))
    roi_token_price_per_1k_usd = float(
        os.environ.get("AGENTOS_ROI_TOKEN_PRICE_PER_1K_USD", "0.003"))
    # Flow bottleneck diagnosis (spec: flow-bottleneck-diagnosis-goals)
    bottleneck_weight_wait = float(
        os.environ.get("AGENTOS_BOTTLENECK_WEIGHT_WAIT", "0.40"))
    bottleneck_weight_escalation = float(
        os.environ.get("AGENTOS_BOTTLENECK_WEIGHT_ESCALATION", "0.25"))
    bottleneck_weight_retry = float(
        os.environ.get("AGENTOS_BOTTLENECK_WEIGHT_RETRY", "0.20"))
    bottleneck_weight_blocked = float(
        os.environ.get("AGENTOS_BOTTLENECK_WEIGHT_BLOCKED", "0.15"))
    bottleneck_min_sample = int(
        os.environ.get("AGENTOS_BOTTLENECK_MIN_SAMPLE", "5"))
    bottleneck_pending_sla_hours = float(
        os.environ.get("AGENTOS_BOTTLENECK_PENDING_SLA_HOURS", "24.0"))
    goal_status_tolerance = float(
        os.environ.get("AGENTOS_GOAL_STATUS_TOLERANCE", "0.10"))
    # Knowledge / RAG embedding (Wave B1)
    embedding_backend = os.environ.get("AGENTOS_EMBEDDING_BACKEND", "local")
    embedding_model = os.environ.get(
        "AGENTOS_EMBEDDING_MODEL", "intfloat/multilingual-e5-base")
    embedding_dim = int(os.environ.get("AGENTOS_EMBEDDING_DIM", "768"))
    embedding_model_revision = os.environ.get("AGENTOS_EMBEDDING_MODEL_REVISION", "")
    retrieval_min_recall = float(
        os.environ.get("AGENTOS_RETRIEVAL_MIN_RECALL", "0.8"))
    retrieval_eval_k = int(os.environ.get("AGENTOS_RETRIEVAL_EVAL_K", "5"))
    # Worker memory policy (Wave B2)
    memory_ttl_short_term = int(os.environ.get("AGENTOS_MEMORY_TTL_SHORT_TERM", "3600"))
    memory_ttl_episodic = int(os.environ.get("AGENTOS_MEMORY_TTL_EPISODIC", "2592000"))
    memory_ttl_semantic = int(os.environ.get("AGENTOS_MEMORY_TTL_SEMANTIC", "15552000"))
    memory_ttl_procedural = int(os.environ.get("AGENTOS_MEMORY_TTL_PROCEDURAL", "0"))
    memory_ttl_long_term = int(os.environ.get("AGENTOS_MEMORY_TTL_LONG_TERM", "31536000"))
    memory_cap_short_term = int(os.environ.get("AGENTOS_MEMORY_CAP_SHORT_TERM", "200"))
    memory_cap_episodic = int(os.environ.get("AGENTOS_MEMORY_CAP_EPISODIC", "1000"))
    memory_cap_semantic = int(os.environ.get("AGENTOS_MEMORY_CAP_SEMANTIC", "5000"))
    memory_cap_procedural = int(os.environ.get("AGENTOS_MEMORY_CAP_PROCEDURAL", "500"))
    memory_cap_long_term = int(os.environ.get("AGENTOS_MEMORY_CAP_LONG_TERM", "1000"))
    memory_semantic_top_k = int(os.environ.get("AGENTOS_MEMORY_SEMANTIC_TOP_K", "5"))
    memory_runtime_enabled = os.environ.get("AGENTOS_MEMORY_RUNTIME_ENABLED", "true").lower() == "true"
    # Runtime store tiering (ADR-0031)
    vector_backend = os.environ.get("AGENTOS_VECTOR_BACKEND", "pgvector")
    store_tiering_enabled = os.environ.get("AGENTOS_STORE_TIERING_ENABLED", "true").lower() == "true"
    # FPT Chat integration
    fptchat_enabled = os.environ.get("AGENTOS_FPTCHAT_ENABLED", "false").lower() == "true"
    fptchat_base_url = os.environ.get("AGENTOS_FPTCHAT_BASE_URL", "")
    fptchat_bot_token = os.environ.get("AGENTOS_FPTCHAT_BOT_TOKEN", "")
    fptchat_escalation_group = os.environ.get("AGENTOS_FPTCHAT_ESCALATION_GROUP", "")
    fptchat_escalation_email = os.environ.get("AGENTOS_FPTCHAT_ESCALATION_EMAIL", "")
    fptchat_rate_limit_rpm = int(os.environ.get("AGENTOS_FPTCHAT_RATE_LIMIT_RPM", "60"))
    fptchat_timeout_s = float(os.environ.get("AGENTOS_FPTCHAT_TIMEOUT_S", "10.0"))
    fptchat_max_retries = int(os.environ.get("AGENTOS_FPTCHAT_MAX_RETRIES", "3"))
    # DB connection pool (data-remediation Phase 2b)
    db_pool_enabled = os.environ.get("AGENTOS_DB_POOL_ENABLED", "true").lower() == "true"
    db_pool_max_size = int(os.environ.get("AGENTOS_DB_POOL_MAX_SIZE", "5"))
    db_pool_timeout_s = float(os.environ.get("AGENTOS_DB_POOL_TIMEOUT_S", "10.0"))
    # Phase-3a: L1 sot_cache bound (data-remediation Phase 3a)
    sot_cache_l1_max_size = int(os.environ.get("AGENTOS_SOT_CACHE_L1_MAX_SIZE", "2048"))
    # Optional external domain-pack dir (built-ins always ship in-image)
    domain_packs_dir = os.environ.get("AGENTOS_DOMAIN_PACKS_DIR", "")
    # Temporal worker concurrency / task-queue (MR-G / Hazard-4)
    worker_max_concurrent_activities = int(
        os.environ.get("AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES", "20"))
    worker_max_concurrent_workflow_tasks = int(
        os.environ.get("AGENTOS_WORKER_MAX_CONCURRENT_WORKFLOW_TASKS", "50"))
    worker_fetch_queue_enabled = os.environ.get(
        "AGENTOS_WORKER_FETCH_QUEUE_ENABLED", "false").lower() == "true"
    worker_fetch_task_queue = os.environ.get(
        "AGENTOS_WORKER_FETCH_TASK_QUEUE", "agentos-fetch")
    worker_fetch_max_concurrent_activities = int(
        os.environ.get("AGENTOS_WORKER_FETCH_MAX_CONCURRENT_ACTIVITIES", "10"))
    # Price-intelligence crawler (W5 T-5.1)
    price_crawler_queue_enabled = os.environ.get(
        "AGENTOS_PRICE_CRAWLER_QUEUE_ENABLED", "false").lower() == "true"
    price_crawler_task_queue = os.environ.get(
        "AGENTOS_PRICE_CRAWLER_TASK_QUEUE", "agentos-price-crawler")
    price_crawler_max_concurrent_activities = int(
        os.environ.get("AGENTOS_PRICE_CRAWLER_MAX_CONCURRENT_ACTIVITIES", "5"))
    price_crawler_allowlist = os.environ.get("AGENTOS_PRICE_CRAWLER_ALLOWLIST", "")
    price_crawler_proxy = os.environ.get("AGENTOS_PRICE_CRAWLER_PROXY", "")
    price_crawler_rate_limit_per_host_s = float(
        os.environ.get("AGENTOS_PRICE_CRAWLER_RATE_LIMIT_PER_HOST_S", "2.0"))
    price_crawler_request_timeout_s = float(
        os.environ.get("AGENTOS_PRICE_CRAWLER_REQUEST_TIMEOUT_S", "20.0"))
    price_crawler_max_retries = int(
        os.environ.get("AGENTOS_PRICE_CRAWLER_MAX_RETRIES", "3"))
    price_crawler_backoff_base_s = float(
        os.environ.get("AGENTOS_PRICE_CRAWLER_BACKOFF_BASE_S", "0.5"))
    price_crawler_backoff_max_s = float(
        os.environ.get("AGENTOS_PRICE_CRAWLER_BACKOFF_MAX_S", "30.0"))
    price_crawler_respect_robots = os.environ.get(
        "AGENTOS_PRICE_CRAWLER_RESPECT_ROBOTS", "true").lower() == "true"
    price_crawler_user_agent = os.environ.get(
        "AGENTOS_PRICE_CRAWLER_USER_AGENT",
        "AgentOSPriceBot/1.0 (+https://agentos.frt.vn/bot)")
    # Marketing social connector (W6 T-6.1)
    social_publish_request_timeout_s = float(
        os.environ.get("AGENTOS_SOCIAL_PUBLISH_REQUEST_TIMEOUT_S", "20.0"))
    social_publish_user_agent = os.environ.get(
        "AGENTOS_SOCIAL_PUBLISH_USER_AGENT",
        "AgentOSSocialBot/1.0 (+https://agentos.frt.vn/bot)")
