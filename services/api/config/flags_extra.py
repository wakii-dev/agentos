"""Live integration flags, analyzer mode resolution, and DB session timeouts."""
from __future__ import annotations

import os
from services.api.config.flag_overrides import _tenant_flag_override, _tenant_str_override
from services.api.config.flag_overrides import settings  # lazy handle — no import-time edge to config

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


# ── KB derived knowledge (spec kb-policy-chatbot T-17/T-21, ADR-0055) ────────
# Every knob of the automatic FAQ pipeline lives HERE, never as a scattered
# os.environ read in runtime code (code-health §4.1 "No scattered config").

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
