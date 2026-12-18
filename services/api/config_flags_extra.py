"""Live integration flags, analyzer mode resolution, and DB session timeouts."""
from __future__ import annotations

import os
from .config_flag_overrides import _tenant_flag_override, _tenant_str_override
from .config_flag_overrides import settings  # lazy handle — no import-time edge to config

def price_crawler_live(*, tenant_id: str | None = None) -> bool:
    """W5 T-5.1: whether the ``fetch_competitor_prices`` activity uses the REAL
    HTTP crawler (``AGENTOS_PRICE_CRAWLER_LIVE``) instead of the deterministic
    MOCK adapter. DEFAULT OFF — fail-closed.

    While OFF the activity returns deterministic sample prices (no network, no
    legal exposure), which is the only path used in trial / tests. Flipping this
    ON (plus a non-empty ToS allowlist via ``get_price_crawler_allowlist``) switches
    to the live crawler that honours robots.txt + per-host rate-limit + retry with
    backoff & jitter, and crawls ONLY allowlisted hosts.

    Resolution order (admin-tenant-feature-flags R-3 / §4.4): per-tenant
    ``tenant_config`` override (``price.crawler_live``) → env
    ``AGENTOS_PRICE_CRAWLER_LIVE`` → default ``False``. config.py stays DB-free:
    the ``tenant_config`` store is lazy-imported INSIDE the function only when a
    ``tenant_id`` is given, and any DB/import error falls through to the env/default
    chain (never raises into the caller)."""
    if tenant_id:
        override = _tenant_flag_override("price.crawler_live", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_PRICE_CRAWLER_LIVE")
    if env is not None:
        return env.lower() == "true"
    return False


def price_crawler_live_source() -> str:
    """Which non-tenant layer supplies ``price_crawler_live``'s value when no
    per-tenant override is set: ``"env"`` if ``AGENTOS_PRICE_CRAWLER_LIVE`` is set,
    else ``"default"`` (the FE source badge)."""
    return "env" if os.environ.get("AGENTOS_PRICE_CRAWLER_LIVE") is not None else "default"


def social_publish_live(*, tenant_id: str | None = None) -> bool:
    """W6 T-6.1: whether ``An Đăng Bài`` (publish.post) uses the REAL FB/Zalo
    adapter (``AGENTOS_SOCIAL_PUBLISH_LIVE``) instead of the MOCK sandbox adapter.
    DEFAULT OFF — fail-closed.

    While OFF, every publish goes to a fake SANDBOX page and returns a deterministic
    fake ``post_id`` (no real reach, the only path used in trial / tests). Flipping
    this ON selects the live adapter, which loads the FRT-owned page token from the
    SessionVault (Fernet at rest) and publishes for real — and raises a clear
    not-configured error when no token is stored yet (OQ-2: the FB/Zalo app + token
    is owned by FRT, not built here).

    Resolution order (admin-tenant-feature-flags R-3 / §4.4): per-tenant
    ``tenant_config`` override (``social.publish_live``) → env
    ``AGENTOS_SOCIAL_PUBLISH_LIVE`` → default ``False``. config.py stays DB-free:
    the ``tenant_config`` store is lazy-imported INSIDE ``_tenant_flag_override``
    only when a ``tenant_id`` is given, and any DB/import error falls through to the
    env/default chain (never raises into the caller — a risky live-publish flag must
    never flip ON because the config table is briefly unreachable)."""
    if tenant_id:
        override = _tenant_flag_override("social.publish_live", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_SOCIAL_PUBLISH_LIVE")
    if env is not None:
        return env.lower() == "true"
    return False


def social_publish_live_source() -> str:
    """Which non-tenant layer supplies ``social_publish_live``'s value when no
    per-tenant override is set: ``"env"`` if ``AGENTOS_SOCIAL_PUBLISH_LIVE`` is set,
    else ``"default"`` (the FE source badge)."""
    return "env" if os.environ.get("AGENTOS_SOCIAL_PUBLISH_LIVE") is not None else "default"


# ── teams/new job analyzer mode (teams-unified-flow R-04 / R-14, Lane B) ─────
# The analyzer mode is a 3-way string enum, NOT a boolean — so it has its own
# resolver (the boolean ``_tenant_flag_override`` / admin flag registry cannot carry
# it). Resolution mirrors every other tenant-scoped flag: per-tenant ``tenant_config``
# override (``analyzer.mode``) → env (``AGENTOS_ANALYZER_MODE``) → Settings default
# ("auto"). An unknown / malformed value anywhere falls back to the safe default.

#: The valid analyzer modes — the single SoT both the resolver and the admin endpoint
#: validate against (an unknown mode is rejected at the write, sanitized on read).
ANALYZER_MODES: tuple[str, ...] = ("auto", "llm", "rule")
_ANALYZER_MODE_DEFAULT = "auto"


def _coerce_analyzer_mode(raw: str | None) -> str | None:
    """Normalise a raw analyzer-mode string to a valid enum member, or ``None`` when it
    is absent / not one of :data:`ANALYZER_MODES` (caller falls through to the next
    layer). Case-insensitive + whitespace-tolerant so a stored ``" LLM "`` resolves."""
    if raw is None:
        return None
    v = raw.strip().lower()
    return v if v in ANALYZER_MODES else None


def analyzer_mode(*, tenant_id: str | None = None) -> str:
    """The active job-analyzer mode for ``tenant_id`` (teams-unified-flow R-04 / R-14).

    One of ``ANALYZER_MODES`` ("auto" | "llm" | "rule"):
      * ``auto`` (default) — LLM with deterministic-rule fallback on no-key / unavailable
        / low-confidence (the prior, now-named behaviour);
      * ``llm`` — force the LLM path;
      * ``rule`` — force the deterministic mock heuristic (never call the LLM).

    Resolution order (admin-tenant-feature-flags R-3 / §4.4): per-tenant
    ``tenant_config`` override (``analyzer.mode``) → env (``AGENTOS_ANALYZER_MODE``)
    → Settings default. A malformed value at any layer is ignored (falls through), so
    the function ALWAYS returns a valid mode — never raises into the analyzer. config.py
    stays DB-free: the ``tenant_config`` store is lazy-imported INSIDE the helper only
    when a ``tenant_id`` is given, and any DB/import error falls through to env/default."""
    if tenant_id:
        override = _coerce_analyzer_mode(_tenant_str_override("analyzer.mode", tenant_id))
        if override is not None:
            return override
    env = _coerce_analyzer_mode(os.environ.get("AGENTOS_ANALYZER_MODE"))
    if env is not None:
        return env
    return _coerce_analyzer_mode(getattr(settings, "analyzer_mode", _ANALYZER_MODE_DEFAULT)) \
        or _ANALYZER_MODE_DEFAULT


def analyzer_mode_source() -> str:
    """Which non-tenant layer supplies ``analyzer_mode``'s value when no per-tenant
    override is set: ``"env"`` if a VALID ``AGENTOS_ANALYZER_MODE`` is set, else
    ``"default"`` (the FE source badge). A malformed env value reads as ``"default"``
    because the resolver ignores it."""
    return "env" if _coerce_analyzer_mode(os.environ.get("AGENTOS_ANALYZER_MODE")) is not None else "default"


# ── Postgres session safety timeouts ─────────────────────────────────────────
# Server-side guards so a wedged application connection cannot hold a transaction
# (and therefore row locks + a dead xmin horizon that blocks autovacuum) forever.
# Applied to EVERY app connection in ONE place — ``services/runtime/db_pool.py``
# builds a libpq ``options`` string from these for BOTH the pooled path and the
# direct-connect fallback. ``0`` disables a timeout (Postgres' own convention).
#
# These live in THIS config home rather than the more obvious ``config_infra`` (the
# infra owner) because ``config_infra`` is deliberately capped at 400 LOC to reserve
# headroom for Package 4A (``test_config_owner_split_4p.TestSizeGate``), and
# ``config.py`` sits exactly on its own legacy ceiling — so neither can take a new
# accessor pair. Declared as env accessors (not ``Settings`` fields) for the same
# reason: a new ``Settings`` field would have to be added to ``config.py``.

DB_IDLE_IN_TXN_TIMEOUT_MS_DEFAULT = 60_000
DB_STATEMENT_TIMEOUT_MS_DEFAULT = 0


def _timeout_ms(name: str, default: int) -> int:
    """Read a non-negative millisecond timeout from env; fall back on junk.

    Unset / blank / unparseable / negative → ``default`` (fail-safe: a typo must
    never silently make a safety timeout stricter than intended, nor crash boot).
    ``0`` is a MEANINGFUL value (disabled) and is honoured."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
    except ValueError:
        return default
    return val if val >= 0 else default


def get_db_idle_in_txn_timeout_ms() -> int:
    """``idle_in_transaction_session_timeout`` in ms for app connections
    (``AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS``, default 60000 = 60s).

    A connection that BEGINs and then goes idle (caller crashed mid-block, a
    request hung on an outbound call, a pooled connection returned without a
    commit) keeps its locks and pins the oldest xmin, which blocks autovacuum
    cluster-wide. Postgres terminates such a session after this timeout. 60s is far
    above any legitimate app transaction here (the longest — migration DDL, report
    writes — are actively executing, never idle), so it only ever fires on a
    genuinely stuck session. ``0`` disables it."""
    return _timeout_ms(
        "AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", DB_IDLE_IN_TXN_TIMEOUT_MS_DEFAULT
    )


def get_db_statement_timeout_ms() -> int:
    """``statement_timeout`` in ms for app connections
    (``AGENTOS_DB_STATEMENT_TIMEOUT_MS``, default 0 = DISABLED).

    Deliberately OFF by default: this platform runs legitimately long statements —
    period-dataset exports, reconciliation projections, analytics aggregates, the
    retrieval-eval sweeps — whose runtime scales with the tenant's data, so a
    blanket cap would abort correct work and surface as a flaky export rather than
    as a bug. The knob exists so an operator CAN cap statements per environment
    (e.g. 30000 on a replica serving only interactive queries) without a code
    change. Unlike an idle transaction, a long RUNNING statement is visible in
    ``pg_stat_activity`` and attributable via ``application_name``, so capping it is
    an operational decision, not a safety default."""
    return _timeout_ms(
        "AGENTOS_DB_STATEMENT_TIMEOUT_MS", DB_STATEMENT_TIMEOUT_MS_DEFAULT
    )


# ── KB missing-condition audit (v2 spec kb-harness-hardening R-10 / T-10) ───


def kb_condition_audit_enabled() -> bool:
    """Whether a VERIFIED answer is re-read for conditions it left out
    (``AGENTOS_KB_CONDITION_AUDIT``; owner ``services.runtime.ai.kb_condition_audit``).

    DEFAULT ON: the pass cannot make an answer worse — a quote that is not verbatim
    is dropped by code, and any failure keeps the certified answer as it was. This is
    the KILL-SWITCH: ``false`` ⇒ not one extra model call, not one appended word."""
    env = os.environ.get("AGENTOS_KB_CONDITION_AUDIT")
    if env is not None:
        return env.strip().lower() in ("1", "true")
    return True


# ── KB derived knowledge (spec kb-policy-chatbot T-17/T-21, ADR-0055) ────────
# Every knob of the automatic FAQ pipeline lives HERE, never as a scattered
# os.environ read in runtime code (code-health §4.1 "No scattered config").

#: Gate identity written to ``kb_faq.published_by`` / ``kb_fact.published_by`` as
#: ``gate:<version>`` (R-24 audit requirement). Bump when the gate's RULES change so
#: the journal says which rule set admitted a row.
KB_GATE_VERSION_DEFAULT = "v1"

#: ADR-0055 §6c (B duyệt 2026-10-08): ≥ 3 👎 inside 30 days ⇒ auto-retract from T1.
KB_FAQ_RETRACT_THRESHOLD_DEFAULT = 3
KB_FAQ_RETRACT_WINDOW_DAYS_DEFAULT = 30

#: Cost ceiling: how many sections of ONE document may be sent to the LLM proposer.
#: A 300-article regulation would otherwise mean 300 calls per ingest. Sections past
#: the cap simply produce no derived knowledge (T2/RAG still answers from them).
KB_FAQ_MAX_SECTIONS_DEFAULT = 40


def _positive_int(name: str, default: int, *, minimum: int = 1) -> int:
    """Read a positive int from env; unset/blank/junk/out-of-range → ``default``.

    Fail-safe on purpose: a typo in a retract threshold must not silently make
    auto-retraction fire on the first 👎, nor crash boot."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value >= minimum else default


def kb_faq_autogen_enabled(*, tenant_id: str | None = None) -> bool:
    """Whether ingest derives + auto-publishes FAQ/facts (``AGENTOS_KB_FAQ_AUTOGEN``).

    DEFAULT ON (ADR-0055). The flag lets an operator stop the LLM spend on a tenant
    that only wants plain RAG / hybrid-curated FAQs, or pause derivation during an
    incident WITHOUT un-publishing anything already gated.

    Resolution: tenant ``kb.faq_autogen`` (admin flag, #3194) → env → ``True``."""
    if tenant_id:
        override = _tenant_flag_override("kb.faq_autogen", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_KB_FAQ_AUTOGEN")
    return True if env is None else env.lower() in ("1", "true")


def kb_faq_autogen_source() -> str:
    """Source badge for ``kb_faq_autogen_enabled`` with no per-tenant override."""
    return "env" if os.environ.get("AGENTOS_KB_FAQ_AUTOGEN") is not None else "default"


def kb_gate_version() -> str:
    """Publish-gate version stamp (``AGENTOS_KB_GATE_VERSION``, default ``v1``)."""
    raw = (os.environ.get("AGENTOS_KB_GATE_VERSION") or "").strip()
    return raw[:32] if raw else KB_GATE_VERSION_DEFAULT


def kb_faq_retract_threshold() -> int:
    """👎 count that auto-retracts an FAQ (``AGENTOS_KB_FAQ_RETRACT_THRESHOLD``, 3)."""
    return _positive_int("AGENTOS_KB_FAQ_RETRACT_THRESHOLD",
                         KB_FAQ_RETRACT_THRESHOLD_DEFAULT)


def kb_faq_retract_window_days() -> int:
    """Rolling window for the 👎 count (``AGENTOS_KB_FAQ_RETRACT_WINDOW_DAYS``, 30)."""
    return _positive_int("AGENTOS_KB_FAQ_RETRACT_WINDOW_DAYS",
                         KB_FAQ_RETRACT_WINDOW_DAYS_DEFAULT)


def kb_faq_max_sections() -> int:
    """Max sections per document sent to the proposer
    (``AGENTOS_KB_FAQ_MAX_SECTIONS``, 40)."""
    return _positive_int("AGENTOS_KB_FAQ_MAX_SECTIONS", KB_FAQ_MAX_SECTIONS_DEFAULT)


# ── Evidence gate τ (spec R-15, ADR-0049 §2; TD-0264) ───────────────────────
# Refuse before the composer when the decision model says P(passages are
# sufficient) < τ. Only consulted when the decision tier is ENABLED
# (``LLM_DECISION_ENABLED``); with the tier off the gate keeps the deterministic
# RRF-rank heuristic and this value is never read.

#: PROVISIONAL default. ADR-0049 §4 fixes τ from the bake-off (spec T-12) — this
#: is the neutral "more likely than not" point, chosen so a wrong calibration
#: cannot silently refuse answerable questions (the verifier is still the last
#: line of defence). Do NOT treat it as a tuned number.
KB_EVIDENCE_GATE_TAU_DEFAULT = 0.5

#: v2 kb-harness-hardening R-11: cosine sim at which a new FAQ is flagged
#: ``needs_dup_review`` vs its nearest same-tenant neighbour (B approved 0.90) — a FLAG
#: for HR, not a block. Re-measured on the v2 CI corpus (median 0.9372) and KEPT at
#: 0.90 (v2 OQ-25 / TD-0580); τ must not enter ``thresholds.yaml``.
KB_FAQ_NEAR_DUP_TAU_DEFAULT = 0.90


def _unit_float(name: str, default: float) -> float:
    """Read a similarity/probability threshold (``0 < value <= 1``) from env.

    Unset / blank / junk / out-of-range → ``default``. A 0 would silently disable
    the gate it configures and a value > 1 would make it fire on everything, so
    neither is accepted (fail-safe config, §6.5). ONE parse for every τ here."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        return default
    return value if 0.0 < value <= 1.0 else default


def kb_evidence_gate_threshold() -> float:
    """τ for the decision-model evidence gate (``AGENTOS_KB_EVIDENCE_GATE_TAU``, default 0.5)."""
    return _unit_float("AGENTOS_KB_EVIDENCE_GATE_TAU", KB_EVIDENCE_GATE_TAU_DEFAULT)


def kb_evidence_gate_decision_enabled() -> bool:
    """Whether the KB evidence gate may use the decision tier
    (``AGENTOS_KB_EVIDENCE_GATE_DECISION``; owner ``services.runtime.ai.kb_evidence_gate``).

    DEFAULT OFF = v2 behaviour (kb-v2-port TD-0716): v2's KB never ran the decision
    tier, so the gate stayed on the deterministic RRF-rank heuristic. This is a KB
    switch ON TOP of the global ``LLM_DECISION_ENABLED`` (which the Intent Gateway
    also uses) — both must be on for the decision path. Only ``1``/``true`` enable."""
    env = os.environ.get("AGENTOS_KB_EVIDENCE_GATE_DECISION")
    return env is not None and env.strip().lower() in ("1", "true")


def kb_faq_near_dup_threshold() -> float:
    """τ for the near-dup FAQ flag (``AGENTOS_KB_FAQ_NEAR_DUP_TAU``, default 0.90)."""
    return _unit_float("AGENTOS_KB_FAQ_NEAR_DUP_TAU", KB_FAQ_NEAR_DUP_TAU_DEFAULT)


# ── Temporal worker shutdown + activity heartbeat (TD-0278) ─────────────────
# An HPA scale-down or a rollout sends SIGTERM, then SIGKILLs the pod after
# terminationGracePeriodSeconds. Two knobs make a long activity (KB ingest:
# parse + chunk + embed a 900-row workbook; FAQ derivation: one LLM call per
# section) survive that window instead of being killed and retried from scratch.
# Declared HERE (not in config.py / config_infra) for the same reason as the DB
# timeouts above: both of those files sit on their own size ceilings.

#: Seconds the Temporal worker gives in-flight activities after SIGTERM before it
#: cancels them. MUST stay BELOW the pod's terminationGracePeriodSeconds (chart
#: default 330) so the drain completes before the kubelet's SIGKILL.
WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT = 300

#: How often a long activity pings ``activity.heartbeat`` while its blocking work
#: runs in a thread. Must be well below the activity's ``heartbeat_timeout``
#: (KB ingest: 120s) — the SDK additionally throttles the wire traffic, so a small
#: interval here costs nothing.
ACTIVITY_HEARTBEAT_INTERVAL_S_DEFAULT = 20


def get_worker_graceful_shutdown_timeout_s() -> int:
    """Worker ``graceful_shutdown_timeout`` in seconds
    (``AGENTOS_WORKER_GRACEFUL_SHUTDOWN_S``, default 300).

    ``0`` means "cancel outstanding activities immediately on shutdown" (the
    temporalio default, ``timedelta()``), which is exactly the behaviour that made
    an HPA scale-down kill a running ingest."""
    return _timeout_ms(  # same fail-safe parse (unset/junk/negative → default)
        "AGENTOS_WORKER_GRACEFUL_SHUTDOWN_S", WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT
    )


def get_activity_heartbeat_interval_s() -> int:
    """Heartbeat interval for long activities in seconds
    (``AGENTOS_ACTIVITY_HEARTBEAT_INTERVAL_S``, default 20, minimum 1)."""
    return _positive_int("AGENTOS_ACTIVITY_HEARTBEAT_INTERVAL_S",
                         ACTIVITY_HEARTBEAT_INTERVAL_S_DEFAULT)


# ── KB multisource ingest connectors (spec kb-policy-chatbot T-15/T-16, R-19) ─
# Declarative REST connectors call OUTSIDE systems (QMS and similar). Every knob
# lives HERE, never as a scattered os.environ read in runtime code
# (code-health §4.1 "No scattered config").

#: Per-request timeout for a connector call (list page or document download).
KB_CONNECTOR_TIMEOUT_S_DEFAULT = 30
#: Retry attempts per request (exponential backoff + jitter between them).
KB_CONNECTOR_RETRY_ATTEMPTS_DEFAULT = 3
#: Hard ceiling on pages walked in ONE sync run — a source whose pagination never
#: terminates (constant ``next`` cursor, size never shrinking) must stop, not loop
#: forever holding a Temporal activity.
KB_CONNECTOR_MAX_PAGES_DEFAULT = 50
#: Byte cap for a LIST response page (JSON metadata, not documents).
KB_CONNECTOR_LIST_MAX_BYTES_DEFAULT = 8 * 1024 * 1024
#: Byte cap for ONE downloaded document (matches ``_kb_upload.FALLBACK_MAX_BYTES``
#: so a connector cannot smuggle in a file an admin could not have uploaded).
KB_CONNECTOR_DOC_MAX_BYTES_DEFAULT = 25 * 1024 * 1024


def kb_connector_timeout_s() -> int:
    """Connector request timeout in seconds
    (``AGENTOS_KB_CONNECTOR_TIMEOUT_S``, default 30, minimum 1)."""
    return _positive_int("AGENTOS_KB_CONNECTOR_TIMEOUT_S",
                         KB_CONNECTOR_TIMEOUT_S_DEFAULT)


def kb_connector_retry_attempts() -> int:
    """Attempts per connector request
    (``AGENTOS_KB_CONNECTOR_RETRY_ATTEMPTS``, default 3, minimum 1)."""
    return _positive_int("AGENTOS_KB_CONNECTOR_RETRY_ATTEMPTS",
                         KB_CONNECTOR_RETRY_ATTEMPTS_DEFAULT)


def kb_connector_max_pages() -> int:
    """Max list pages per sync run (``AGENTOS_KB_CONNECTOR_MAX_PAGES``, default 50)."""
    return _positive_int("AGENTOS_KB_CONNECTOR_MAX_PAGES",
                         KB_CONNECTOR_MAX_PAGES_DEFAULT)


def kb_connector_list_max_bytes() -> int:
    """Byte cap for one list page (``AGENTOS_KB_CONNECTOR_LIST_MAX_BYTES``)."""
    return _positive_int("AGENTOS_KB_CONNECTOR_LIST_MAX_BYTES",
                         KB_CONNECTOR_LIST_MAX_BYTES_DEFAULT, minimum=1024)


def kb_connector_doc_max_bytes() -> int:
    """Byte cap for one downloaded document (``AGENTOS_KB_CONNECTOR_DOC_MAX_BYTES``)."""
    return _positive_int("AGENTOS_KB_CONNECTOR_DOC_MAX_BYTES",
                         KB_CONNECTOR_DOC_MAX_BYTES_DEFAULT, minimum=1024)


def kb_connector_trusted_hosts() -> frozenset[str]:
    """Hosts allowlisted as INTERNAL for KB connectors
    (``AGENTOS_KB_CONNECTOR_TRUSTED_HOSTS``, comma-separated, **empty by default**).

    A listed host may be reached over plain ``http`` and may resolve to a private / ULA
    address — the minimum needed for an in-cluster service, a Kong route (ADR-0056) or an
    on-prem QMS, none of which resolve publicly. Loopback, link-local (incl. the cloud
    metadata address), reserved and multicast stay blocked for every host, allowlisted or
    not (``api_fetch.ssrf_check_internal_url``).

    Fail-closed: unset ⇒ empty set ⇒ every connector endpoint must be public HTTPS. Entries
    are lower-cased + stripped; an empty entry is dropped, so a trailing comma cannot
    allowlist ``""`` (which would match a host-less URL)."""
    raw = os.environ.get("AGENTOS_KB_CONNECTOR_TRUSTED_HOSTS") or ""
    return frozenset(h.strip().lower() for h in raw.split(",") if h.strip())


def kb_connector_trusted_hosts_source() -> str:
    """``"env"`` when the trusted-host allowlist comes from the environment, else ``"default"``
    (empty) — the admin screen shows a connector reaches an internal address by explicit config."""
    return "env" if (os.environ.get("AGENTOS_KB_CONNECTOR_TRUSTED_HOSTS") or "").strip() else "default"


#: Pack sync after deploy (spec pack-sync-after-deploy R-2): the modes, ``off`` first.
PACK_SYNC_MODES = ("off", "auto", "approve")


def pack_sync_mode() -> str:
    """``AGENTOS_PACK_SYNC_MODE``: ``off`` (default — nothing), ``auto`` (CI/UAT: install →
    trial → publish) or ``approve`` (prod: install + trial, a person publishes). No chart
    default; the environment's ``env.*`` sets it. Any other value raises ``ValueError``
    (the boot logs it at ERROR and does not start the sync)."""
    raw = (os.environ.get("AGENTOS_PACK_SYNC_MODE") or "off").strip().lower()
    if raw not in PACK_SYNC_MODES:
        raise ValueError(f"AGENTOS_PACK_SYNC_MODE={raw!r} — expected one of {PACK_SYNC_MODES}")
    return raw


def pack_sync_maintainer() -> str:
    """``AGENTOS_PACK_SYNC_MAINTAINER``: the subject that owns + trials + (``auto``)
    publishes the library rows (OQ-1: the service account ``svc.pack-sync``); ``""``
    when unset — the sync then refuses loud (R-2), never installs ownerless rows."""
    return (os.environ.get("AGENTOS_PACK_SYNC_MAINTAINER") or "").strip()


def feedback_enabled() -> bool:
    """Kill switch of "Báo lỗi & góp ý" (spec platform-feedback R-14, AD-6):
    ``AGENTOS_FEEDBACK_ENABLED``, DEFAULT ON. ``false`` ⇒ every ``/feedback*`` route 404s."""
    return (os.environ.get("AGENTOS_FEEDBACK_ENABLED") or "true").strip().lower() in ("1", "true")


def work_intake_enabled() -> bool:
    """Kill switch of "Đăng ký Oshin số" (spec work-intake): ``AGENTOS_WORK_INTAKE_ENABLED``,
    DEFAULT ON. ``false`` ⇒ every ``/work-intake*`` route 404s ``WORK_INTAKE_DISABLED``."""
    return (os.environ.get("AGENTOS_WORK_INTAKE_ENABLED") or "1").strip().lower() in ("1", "true")
