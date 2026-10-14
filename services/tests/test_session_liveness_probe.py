"""Portal liveness: the success pattern as the ONLY positive alive signal (TD-0052).

A live SPA can paint an app shell at a non-auth URL and THEN bounce to ``/login`` when its
token check fails, so a bare non-auth URL is not evidence of life. Under the typed
contract (MR394 package 2B) that is absolute rather than a heuristic:

* ``alive`` (fast-path) requires a VALIDATED, non-empty success pattern matching a
  non-auth URL inside the decision window;
* a missing/blank/uncompilable pattern is NO LONGER an ``INVALID_POLICY`` short-circuit
  (D-1/D-2): the pattern is a fast-path, not a hard pre-requisite, so the probe DOES open a
  browser. With no pattern it settles unmatched (``success_matcher=None``) → a login bounce
  is still ``dead``, otherwise it caps out → ``unknown/SETTLE_CAP_EXHAUSTED`` (the
  differential fallback, armed only by the producer, then decides by the portal's
  auth-gate). Fail-closed is unchanged: a bare non-auth URL is never "alive" by itself;
* a pattern that never matches and never bounces is ``unknown/SETTLE_CAP_EXHAUSTED``, not
  the old fail-open ``True``.

Pure unit — no Playwright, no PostgreSQL: a virtual clock plus a scripted page.
"""
from __future__ import annotations

import pytest

from services.runtime.session_probe import probe_session_outcome
from services.runtime.session_probe_policy import matches_success_pattern
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeReason,
    ProbeStatus,
    TargetSource,
)
from services.tests._probe_fakes import (
    FakeProbeClock,
    Phase,
    ScriptedBrowser,
    ScriptedPage,
)

_STATE = {"cookies": [{"name": "SSO", "value": "x"}]}


async def _outcome(phases, *, target, pattern):
    clock = FakeProbeClock()
    page = ScriptedPage(clock, phases)
    return await probe_session_outcome(
        _STATE, target, browser=ScriptedBrowser(page, clock=clock),
        session_key="sess_pattern", success_pattern=pattern,
        target_source=TargetSource.CATALOG, clock=clock,
    )


# ── matches_success_pattern (pure) ──────────────────────────────────────────

def test_matches_success_pattern_basic():
    assert matches_success_pattern("https://p/dashboard", "dashboard|home") is True
    assert matches_success_pattern("https://p/home?x=1", "dashboard|home") is True
    assert matches_success_pattern("https://p/DASHBOARD", "dashboard") is True  # case-insensitive
    assert matches_success_pattern("https://p/reports", "dashboard|home") is False
    assert matches_success_pattern("https://p/dashboard", None) is False
    assert matches_success_pattern(None, "dashboard") is False
    assert matches_success_pattern("https://p/x", "   ") is False
    # invalid regex → False (never raises); the caller types the outcome as unknown
    assert matches_success_pattern("https://p/x", "(bad[regex") is False


# ── the typed probe ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_alive_on_success_pattern_match():
    url = "https://portal.example.com/dashboard"
    outcome = await _outcome([Phase(0, url)], target=url, pattern="dashboard|home")
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.ALIVE, ProbeReason.VERIFIED, EvidenceKind.SUCCESS_PATTERN,
    )


@pytest.mark.asyncio
async def test_no_pattern_probes_and_caps_instead_of_invalid_policy():
    """D-1/D-2: no curated pattern is no longer an ``INVALID_POLICY`` short-circuit. The
    probe opens a browser and settles; a bare non-auth URL with no pattern still proves
    nothing (fail-closed), so with the differential NOT armed here it resolves to the
    honest ``unknown/SETTLE_CAP_EXHAUSTED`` — never a weak "alive"."""
    outcome = await _outcome(
        [Phase(0, "https://portal.example.com/reports")],
        target="https://portal.example.com/reports", pattern=None,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED, EvidenceKind.NONE,
    )


@pytest.mark.asyncio
async def test_no_pattern_still_dead_on_a_login_bounce():
    """Fail-closed is unchanged with no pattern: a token-check bounce to a login form is
    still ``dead/AUTH_REQUIRED`` (shape D), reached WITHOUT any pattern."""
    outcome = await _outcome(
        [
            Phase(0, "https://portal.example.com/reports"),
            Phase(3100, "https://portal.example.com/login", has_password=True),
        ],
        target="https://portal.example.com/reports", pattern=None,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_app_shell_then_login_bounce_is_dead():
    """The exact case pattern-gating exists for: an app shell at a non-matching URL, then
    a token-check bounce to ``/login`` with a password form. The old code returned alive at
    the first non-auth sample."""
    outcome = await _outcome(
        [
            Phase(0, "https://portal.example.com/reports"),
            Phase(3100, "https://portal.example.com/login", has_password=True),
        ],
        target="https://portal.example.com/reports",
        pattern="dashboard",
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_pattern_never_matches_and_no_bounce_is_cap_exhausted_unknown():
    """A slow/atypical portal is never false-killed — but it is not silently trusted
    either: the cap resolves to unknown, which blocks with a retry."""
    outcome = await _outcome(
        [Phase(0, "https://portal.example.com/reports")],
        target="https://portal.example.com/reports",
        pattern="dashboard",
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED, EvidenceKind.NONE,
    )


@pytest.mark.asyncio
async def test_uncompilable_pattern_probes_and_caps_not_a_weak_fallback():
    """An uncompilable pattern compiles to ``None`` → treated exactly like no pattern
    (D-2): the probe runs and, unmatched, caps out. It is never a weak "alive", and no
    longer an early ``INVALID_POLICY`` either."""
    outcome = await _outcome(
        [Phase(0, "https://portal.example.com/reports")],
        target="https://portal.example.com/dashboard", pattern="(bad[regex",
    )
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )
