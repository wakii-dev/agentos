"""Run bounds + artifact retention seeds (split from ``config_tunables`` for size).

Env accessors read at CALL time; ``config_tunables`` re-exports every name, so callers
keep ``from services.api.config.tunables import get_map_max_rows``.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_log = logging.getLogger(__name__)


# ── Workflow artifact retention seeds (factory GOV2, DPIA HR pilot C-3) ───────
# Days an upload / run output is kept, per retention category of the workflow's declared
# data classes (``runtime.data_classes``). Per-tenant admin DATA
# (``runtime.artifact_retention``, ``/admin/settings``); these env vars only SEED it.
ARTIFACT_RETENTION_DAYS_DEFAULT = {"sensitive": 30, "personal": 90, "business": 365,
                                   "unclassified": 365}


def get_artifact_retention_days(category: str) -> int:
    """Seed of the retention of ``category`` (``AGENTOS_ARTIFACT_RETENTION_DAYS_<CAT>``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one(f"AGENTOS_ARTIFACT_RETENTION_DAYS_{category.upper()}",
                         ARTIFACT_RETENTION_DAYS_DEFAULT[category])


# ── Feedback attachment retention (spec platform-feedback R-16, AD-30) ────────
# Platform-wide (not per tenant): an ``active`` attachment expires once it is older than
# the first bound, OR once its report has been ``closed`` for longer than the second.
# The daily sweep is ``runtime.feedback.retention``; ``GET /feedback/settings`` publishes
# both so the panel states the real numbers.
FEEDBACK_ATTACHMENT_RETENTION_DAYS_DEFAULT = 90
FEEDBACK_CLOSED_RETENTION_DAYS_DEFAULT = 30


def get_feedback_attachment_retention_days() -> int:
    """Days a feedback attachment is kept (``AGENTOS_FEEDBACK_ATTACHMENT_RETENTION_DAYS``,
    default :data:`FEEDBACK_ATTACHMENT_RETENTION_DAYS_DEFAULT`, clamped ``>= 1``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_FEEDBACK_ATTACHMENT_RETENTION_DAYS",
                         FEEDBACK_ATTACHMENT_RETENTION_DAYS_DEFAULT)


def get_feedback_closed_retention_days() -> int:
    """Days a closed report keeps its attachments (``AGENTOS_FEEDBACK_CLOSED_RETENTION_DAYS``,
    default :data:`FEEDBACK_CLOSED_RETENTION_DAYS_DEFAULT`, clamped ``>= 1``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_FEEDBACK_CLOSED_RETENTION_DAYS",
                         FEEDBACK_CLOSED_RETENTION_DAYS_DEFAULT)


# ── Map (fan-out) row ceiling (spec cowork-sheet-row-enrich H6 / OQ-6, ADR-0090) ─
# Bounds how many items ONE map expands into per run — rows of a param set (the
# ``PUT /workflows/{wf}/param-sets`` ``max_length``) and link rows read from a run's
# input workbook. One browser, one person (concurrency 1): the bound is the run's
# length, not memory. Over it, expansion fails loud ``map_rows_over_limit``.
MAP_MAX_ROWS_DEFAULT = 500


def get_map_max_rows() -> int:
    """Items one map may expand into (``AGENTOS_MAP_MAX_ROWS``, default
    :data:`MAP_MAX_ROWS_DEFAULT`, clamped ``>= 1``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_MAP_MAX_ROWS", MAP_MAX_ROWS_DEFAULT)


# ── Map breaker (spec cowork-sheet-row-enrich R-6) ────────────────────────────
# A collect-mode map stops dispatching once this many CONSECUTIVE rows ended
# ``failed`` (the machine job failed or the page read failed) — a site that blocks
# or wants a sign-in fails every row the same way, so reading on wastes the run and
# keeps knocking on the site. The rest become failed rows ``paused_after_failures``;
# "Thử lại các dòng lỗi" picks them up. ``0`` turns the breaker off.
MAP_BREAKER_CONSECUTIVE_DEFAULT = 3


def get_map_breaker_consecutive() -> int:
    """Consecutive failed rows that pause a collect-mode map
    (``AGENTOS_MAP_BREAKER_CONSECUTIVE``, default :data:`MAP_BREAKER_CONSECUTIVE_DEFAULT`,
    ``0`` = off; junk or a negative value ⇒ the default)."""
    raw = os.environ.get("AGENTOS_MAP_BREAKER_CONSECUTIVE")
    try:
        value = int(raw) if raw is not None else MAP_BREAKER_CONSECUTIVE_DEFAULT
    except ValueError:
        return MAP_BREAKER_CONSECUTIVE_DEFAULT
    return value if value >= 0 else MAP_BREAKER_CONSECUTIVE_DEFAULT


# ── Ticket-poll summary prefixes (GitLab #1752) ───────────────────────────────
# A TEST environment polls the real projects but must only start runs for tickets
# opened for testing. ``AGENTOS_TICKET_POLL_SUMMARY_PREFIXES`` = comma-separated
# prefixes (``AI TEST,TEST AI``); unset/empty ⇒ every ticket (dev/prod, go-live).
# Matching rules live in ``runtime.triggers.ticket_query.summary_prefix_matcher``.


def get_ticket_poll_summary_prefixes() -> tuple[str, ...]:
    """Summary prefixes a polled ticket must start with; ``()`` = no filter."""
    raw = os.environ.get("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "")
    return tuple(p.strip() for p in raw.split(",") if p.strip())


# A deterministic run (the library contract trial, GitLab #1995) must not depend on which
# environment it happens to execute in: it pins the signal for the duration of the run,
# exactly as it freezes the run clock. ``None`` = no pin, read the environment.
_TEST_TICKET_ENV_OVERRIDE: ContextVar[bool | None] = ContextVar(
    "agentos_test_ticket_env_override", default=None)


@contextmanager
def pinned_test_ticket_env(value: bool) -> Iterator[None]:
    """Pin :func:`is_test_ticket_env` to ``value`` inside the block (restored on exit,
    also on error) — so a contract trial gives the same result on every cluster (#1995)."""
    token = _TEST_TICKET_ENV_OVERRIDE.set(bool(value))
    try:
        yield
    finally:
        _TEST_TICKET_ENV_OVERRIDE.reset(token)


def is_test_ticket_env() -> bool:
    """THE one reading of "this is a test environment" for ticket automation: summary
    prefixes are set (spec ams-w1-03-monitor-pat-auto R-9). Gates the test-only
    cadence knobs — a schedule's ``test_cron`` and ``comment_staleness.test_stale_hours``
    — so prod/dev (unset) keep the declared ``cron`` / ``stale_hours``. A
    :func:`pinned_test_ticket_env` block wins over the environment (#1995)."""
    pinned = _TEST_TICKET_ENV_OVERRIDE.get()
    if pinned is not None:
        return pinned
    return bool(get_ticket_poll_summary_prefixes())


# Test cadence (GitLab #2028): a test environment keeps filtering test tickets and runs them
# on the business cadence unless a tester opts in. ``AGENTOS_TICKET_TEST_CADENCE`` = ``prod``
# (default — declared ``cron`` / ``stale_hours``) | ``fast`` (``test_cron`` / ``test_stale_hours``).
TICKET_TEST_CADENCE_DEFAULT = "prod"
_TICKET_TEST_CADENCES = ("fast", "prod")


def get_ticket_test_cadence() -> str:
    """``fast`` | ``prod``; any other value raises (fail loud, no silent cadence)."""
    raw = os.environ.get("AGENTOS_TICKET_TEST_CADENCE", "").strip().lower()
    value = raw or TICKET_TEST_CADENCE_DEFAULT
    if value not in _TICKET_TEST_CADENCES:
        raise ValueError(
            f"AGENTOS_TICKET_TEST_CADENCE={raw!r}: expected one of {_TICKET_TEST_CADENCES}")
    return value


def use_test_cadence() -> bool:
    """THE gate of the test-only cadence knobs (``test_cron``, ``test_stale_hours``): a test
    environment (:func:`is_test_ticket_env`, pin included) whose cadence is ``fast``. A pinned
    contract trial ignores the env cadence so its result never depends on the cluster."""
    if not is_test_ticket_env():
        return False
    if _TEST_TICKET_ENV_OVERRIDE.get() is not None:
        return True
    return get_ticket_test_cadence() == "fast"


# ── Portal notification feed bounds (spec portal-notifications, §Autonomous Decisions) ──
# The bell lists what happened in the last WINDOW days; a page holds DEFAULT (≤ MAX) items;
# per-key "read" marks older than PRUNE days are dropped on write (> window, so a mark
# never vanishes while its item is still listed). A ``since`` cursor re-sends the last
# OVERLAP seconds so an event committed just after a poll is never skipped (FE dedupes
# by key). Code constants, not env: nothing here varies per environment.
NOTIFICATIONS_WINDOW_DAYS = 7
NOTIFICATIONS_LIMIT_DEFAULT = 30
NOTIFICATIONS_LIMIT_MAX = 50
NOTIFICATIONS_READ_PRUNE_DAYS = 14
NOTIFICATIONS_CURSOR_OVERLAP_SECONDS = 60


# ── Approval inbox bounds (spec approvals-pagination-expiry R-1/R-4/R-5/R-8) ──
# A pending approval expires TTL hours after it was created (its run then ends); one
# that is within EXPIRING_SOON hours of that is listed first and highlighted. A page
# of decided approvals holds DEFAULT (<= MAX) rows. Directory lookups (email -> username)
# are cached for CACHE seconds.
APPROVAL_TTL_HOURS_DEFAULT = 168
APPROVAL_EXPIRING_SOON_HOURS = 24
APPROVALS_PAGE_DEFAULT = 10
APPROVALS_PAGE_MAX = 50
DIRECTORY_SUBJECT_CACHE_SECONDS_DEFAULT = 300

def get_approval_ttl_hours() -> int:
    """Hours a pending approval may wait (``AGENTOS_APPROVAL_TTL_HOURS``, default 7 days)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_APPROVAL_TTL_HOURS", APPROVAL_TTL_HOURS_DEFAULT)

#: How long past a pending card's TTL a ticket poll still holds a ticket for a chain a PERSON
#: started (#2947): the cap for a chain with no readable card deadline (``awaiting_login``,
#: a card created before ``expires_at`` existed, a run that never started).
TICKET_HOLD_MARGIN_HOURS = 24

def get_ticket_hold_horizon_hours() -> int:
    """Hours the ticket poll holds a ticket behind a person-started chain (card TTL + margin)."""
    return get_approval_ttl_hours() + TICKET_HOLD_MARGIN_HOURS

def get_directory_subject_cache_seconds() -> int:
    """Seconds an email -> username answer is reused (``AGENTOS_DIRECTORY_SUBJECT_CACHE_SECONDS``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_DIRECTORY_SUBJECT_CACHE_SECONDS",
                         DIRECTORY_SUBJECT_CACHE_SECONDS_DEFAULT)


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
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_TEACH_LESSON_TOKEN_BUDGET", TEACH_LESSON_TOKEN_BUDGET_DEFAULT)


def get_teach_lesson_idle_timeout_min() -> int:
    """Seed of the lesson idle timeout in minutes (``AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN",
                         TEACH_LESSON_IDLE_TIMEOUT_MIN_DEFAULT)


# ── Đăng ký Oshin số: file caps + retention (spec work-intake R-9, R-11, QĐ6) ──
# Uploaded files are temporary samples (QĐ6 "modest size limit"): one file ≤ 10 MiB (the
# teach upload cap, ``routes_teams.py``), one ticket ≤ 50 MiB / 20 files, ≤ 5 files per
# step. ``GET /work-intake/settings`` publishes them so the FE never hardcodes a number.
# Files are kept RETENTION days (6 months, OQ-3: files only — the ticket text stays).
WORK_INTAKE_MAX_FILE_BYTES_DEFAULT = 10 * 1024 * 1024
WORK_INTAKE_MAX_TICKET_BYTES_DEFAULT = 50 * 1024 * 1024
WORK_INTAKE_MAX_FILES_DEFAULT = 20
WORK_INTAKE_MAX_FILES_PER_STEP_DEFAULT = 5
WORK_INTAKE_ATTACHMENT_RETENTION_DAYS_DEFAULT = 180
#: A draft (never submitted) untouched this many days is withdrawn by the sweep (D12).
WORK_INTAKE_DRAFT_IDLE_DAYS_DEFAULT = 180


def get_work_intake_max_file_bytes() -> int:
    """Byte cap of ONE file (``AGENTOS_WORK_INTAKE_MAX_FILE_BYTES``, clamped ``>= 1``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_WORK_INTAKE_MAX_FILE_BYTES",
                         WORK_INTAKE_MAX_FILE_BYTES_DEFAULT)


def get_work_intake_max_ticket_bytes() -> int:
    """Byte cap of all active files of one ticket (``AGENTOS_WORK_INTAKE_MAX_TICKET_BYTES``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_WORK_INTAKE_MAX_TICKET_BYTES",
                         WORK_INTAKE_MAX_TICKET_BYTES_DEFAULT)


def get_work_intake_max_files() -> int:
    """Active files one ticket may hold (``AGENTOS_WORK_INTAKE_MAX_FILES``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_WORK_INTAKE_MAX_FILES", WORK_INTAKE_MAX_FILES_DEFAULT)


def get_work_intake_max_files_per_step() -> int:
    """Active files one step of a ticket may hold (``AGENTOS_WORK_INTAKE_MAX_FILES_PER_STEP``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_WORK_INTAKE_MAX_FILES_PER_STEP",
                         WORK_INTAKE_MAX_FILES_PER_STEP_DEFAULT)


def work_intake_teach_bridge_enabled() -> bool:
    """Kill switch of the "Bắt đầu dạy việc" bridge (spec work-intake D43, T-33):
    ``AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED``, DEFAULT OFF. Off ⇒ ``GET /settings`` says
    ``teach_bridge_enabled: false`` and ``teach-brief`` / ``teach-link`` refuse with 409."""
    return (os.environ.get("AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED") or "0").strip().lower() in ("1", "true")


def get_work_intake_attachment_retention_days() -> int:
    """Days a work-intake file is kept (``AGENTOS_WORK_INTAKE_ATTACHMENT_RETENTION_DAYS``,
    default 180, clamped ``>= 1``)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_WORK_INTAKE_ATTACHMENT_RETENTION_DAYS",
                         WORK_INTAKE_ATTACHMENT_RETENTION_DAYS_DEFAULT)


def get_work_intake_draft_idle_days() -> int:
    """Days a never-submitted draft (``draft`` / ``asking``) may sit untouched before the
    retention sweep withdraws it (``AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS``, default 180,
    clamped ``>= 1``; spec work-intake R-11, decision D12)."""
    from services.api.config.tunables import _at_least_one

    return _at_least_one("AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS",
                         WORK_INTAKE_DRAFT_IDLE_DAYS_DEFAULT)


# ── Đăng ký Oshin số: duplicate-check τ (spec work-intake R-14, §Design "Kiểm trùng") ──
# Cosine similarity on the intent corpus scale (``intent/config.py`` DEFAULT_TAU_ROUTE 0.82).
# ``possible`` at >= WARN, ``strong`` at >= STRONG — a WARNING colour, never a block.
# PROVISIONAL (not measured): spec T-13 fixes both on the labelled set. Each τ must be in
# ``0 < τ <= 1`` (else its default); an inverted pair (WARN > STRONG) would mark a match
# ``strong`` but not ``possible``, so it falls back to BOTH defaults and logs once.
WORK_INTAKE_DUP_TAU_WARN_DEFAULT = 0.80
WORK_INTAKE_DUP_TAU_STRONG_DEFAULT = 0.88
_TAU_INVERTED_LOGGED: set[tuple[float, float]] = set()


def _work_intake_dup_taus() -> tuple[float, float]:
    """``(τ_warn, τ_strong)`` as one checked pair (the two getters below read it)."""
    from services.api.config.flags_extra import _unit_float

    warn = _unit_float("AGENTOS_WORK_INTAKE_DUP_TAU_WARN", WORK_INTAKE_DUP_TAU_WARN_DEFAULT)
    strong = _unit_float("AGENTOS_WORK_INTAKE_DUP_TAU_STRONG", WORK_INTAKE_DUP_TAU_STRONG_DEFAULT)
    if warn <= strong:
        return warn, strong
    if (warn, strong) not in _TAU_INVERTED_LOGGED:
        _TAU_INVERTED_LOGGED.add((warn, strong))
        _log.warning("work-intake duplicate τ inverted (warn=%s > strong=%s); using defaults "
                     "%s / %s", warn, strong, WORK_INTAKE_DUP_TAU_WARN_DEFAULT,
                     WORK_INTAKE_DUP_TAU_STRONG_DEFAULT)
    return WORK_INTAKE_DUP_TAU_WARN_DEFAULT, WORK_INTAKE_DUP_TAU_STRONG_DEFAULT


def get_work_intake_dup_tau_warn() -> float:
    """τ_warn (``AGENTOS_WORK_INTAKE_DUP_TAU_WARN``, default 0.80)."""
    return _work_intake_dup_taus()[0]


def get_work_intake_dup_tau_strong() -> float:
    """τ_strong (``AGENTOS_WORK_INTAKE_DUP_TAU_STRONG``, default 0.88)."""
    return _work_intake_dup_taus()[1]


__all__ = [
    "APPROVAL_EXPIRING_SOON_HOURS", "APPROVAL_TTL_HOURS_DEFAULT", "APPROVALS_PAGE_DEFAULT",
    "APPROVALS_PAGE_MAX", "DIRECTORY_SUBJECT_CACHE_SECONDS_DEFAULT", "get_approval_ttl_hours",
    "get_ticket_hold_horizon_hours",
    "get_directory_subject_cache_seconds",
    "NOTIFICATIONS_CURSOR_OVERLAP_SECONDS", "NOTIFICATIONS_LIMIT_DEFAULT",
    "NOTIFICATIONS_LIMIT_MAX", "NOTIFICATIONS_READ_PRUNE_DAYS", "NOTIFICATIONS_WINDOW_DAYS",
    "ARTIFACT_RETENTION_DAYS_DEFAULT", "FEEDBACK_ATTACHMENT_RETENTION_DAYS_DEFAULT",
    "FEEDBACK_CLOSED_RETENTION_DAYS_DEFAULT", "MAP_BREAKER_CONSECUTIVE_DEFAULT",
    "MAP_MAX_ROWS_DEFAULT", "get_artifact_retention_days",
    "get_feedback_attachment_retention_days", "get_feedback_closed_retention_days",
    "get_map_breaker_consecutive", "get_map_max_rows", "get_ticket_poll_summary_prefixes",
    "TEACH_LESSON_IDLE_TIMEOUT_MIN_DEFAULT", "TEACH_LESSON_TOKEN_BUDGET_DEFAULT",
    "get_teach_lesson_idle_timeout_min", "get_teach_lesson_token_budget",
    "is_test_ticket_env", "pinned_test_ticket_env",
    "TICKET_TEST_CADENCE_DEFAULT", "get_ticket_test_cadence", "use_test_cadence",
    "WORK_INTAKE_ATTACHMENT_RETENTION_DAYS_DEFAULT", "WORK_INTAKE_DRAFT_IDLE_DAYS_DEFAULT",
    "get_work_intake_draft_idle_days", "WORK_INTAKE_MAX_FILE_BYTES_DEFAULT",
    "WORK_INTAKE_MAX_FILES_DEFAULT", "WORK_INTAKE_MAX_FILES_PER_STEP_DEFAULT",
    "WORK_INTAKE_MAX_TICKET_BYTES_DEFAULT", "get_work_intake_attachment_retention_days",
    "get_work_intake_max_file_bytes", "get_work_intake_max_files",
    "get_work_intake_max_files_per_step", "get_work_intake_max_ticket_bytes",
    "WORK_INTAKE_DUP_TAU_STRONG_DEFAULT", "WORK_INTAKE_DUP_TAU_WARN_DEFAULT",
    "get_work_intake_dup_tau_strong", "get_work_intake_dup_tau_warn",
]
