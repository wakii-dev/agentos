"""Differential liveness fallback (tier 4) — spec docs/specs/differential-liveness-probe.html.

Covers the pure decision truth-table (R-3/R-5/R-10), the typed-contract coherence for the
new AUTH_DELTA evidence and NOT_AUTH_GATED reason (R-4), and an end-to-end fake-clock run
of the fallback (R-1/R-2/R-6/R-7): a session that caps out on a non-auth root is proven
ALIVE when the anonymous open is bounced to login, kept UNKNOWN when the target is public,
and never fails open.

Runs on the virtual clock + scripted pages from ``_probe_fakes`` — no sleeping, no browser.
"""
from __future__ import annotations

import logging
import time

import pytest

from services.runtime.session_probe import differential_verdict, probe_session_outcome
from services.runtime.session_probe_differential import (
    OBSERVED_AUTH_GATE_TTL_S,
    AuthGateCache,
)
from services.runtime.session_probe_logging import safe_log_url
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeOutcome,
    ProbeReason,
    ProbeStatus,
    TargetSource,
    make_outcome,
)
from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedContext, ScriptedPage

_ROOT = "https://report.frt.vn/"          # authenticated landing, NO distinctive path
_LOGIN = "https://identity.frt.vn/Account/Login?ReturnUrl=%2Fconnect%2Fauthorize"
_STATE = {"cookies": [{"name": "SSO", "value": "x"}]}
_NEVER = "dashboard|home"                  # never matches the bare root → tier 3 caps


class TwoPageBrowser:
    """Browser whose successive ``new_context`` calls hand out DIFFERENT pages, so the
    session open (context #1) and the anonymous differential open (context #2) can have
    distinct timelines. Records each context's kwargs (to prove the anonymous one is
    clean)."""

    def __init__(self, pages: list[ScriptedPage], clock: FakeProbeClock) -> None:
        self._pages = list(pages)
        self._clock = clock
        self.new_context_calls: list[dict] = []

    async def new_context(self, **kw) -> ScriptedContext:
        self.new_context_calls.append(kw)
        page = self._pages.pop(0)
        return ScriptedContext(page, clock=self._clock)


async def _run(session_phases, anon_phases, *, anon_page_kwargs=None, target=_ROOT,
               budget=None, pattern=_NEVER, auth_gate_cache=None):
    clock = FakeProbeClock()
    session_page = ScriptedPage(clock, session_phases)
    anon_page = ScriptedPage(clock, anon_phases, **(anon_page_kwargs or {}))
    browser = TwoPageBrowser([session_page, anon_page], clock)
    outcome = await probe_session_outcome(
        _STATE, target,
        browser=browser,
        session_key="sess_diff",
        success_pattern=pattern,
        target_source=TargetSource.EXPLICIT,
        clock=clock,
        budget=budget,
        enable_differential=True,
        auth_gate_cache=auth_gate_cache,
    )
    return outcome, browser


# ── R-3/R-5/R-10: pure decision truth table ──────────────────────────────────

@pytest.mark.parametrize(
    "session_side,anon_side,reason,evidence",
    [
        ("non_auth", "auth", ProbeReason.VERIFIED, EvidenceKind.AUTH_DELTA),        # ALIVE
        ("auth", "auth", ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_URL),         # DEAD
        ("non_auth", "non_auth", ProbeReason.NOT_AUTH_GATED, EvidenceKind.NONE),    # public
        ("auth", "non_auth", ProbeReason.NOT_AUTH_GATED, EvidenceKind.NONE),        # ungated
        ("non_auth", "indeterminate", ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA),
        ("indeterminate", "auth", ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA),
    ],
)
def test_differential_verdict_truth_table(session_side, anon_side, reason, evidence):
    assert differential_verdict(session_side, anon_side) == (reason, evidence)


def test_only_real_contrast_is_alive():
    """The ONLY path to alive is anon gated + session not — every same-side or
    indeterminate combination is non-alive (never fail-open)."""
    for s in ("auth", "non_auth", "indeterminate"):
        for a in ("auth", "non_auth", "indeterminate"):
            reason, _ = differential_verdict(s, a)
            alive = reason is ProbeReason.VERIFIED
            assert alive == (s == "non_auth" and a == "auth")


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "https://user:password@portal.example.test/report/42?code=oauth-secret#token",
            "https://portal.example.test/report/42",
        ),
        (
            "https://[2001:db8::1]:8443/dashboard?signature=secret",
            "https://[2001:db8::1]:8443/dashboard",
        ),
        ("not an absolute URL?token=secret", "<invalid-url>"),
        (None, None),
    ],
)
def test_safe_log_url_removes_sensitive_components(raw, expected):
    assert safe_log_url(raw) == expected


# ── R-4: typed-contract coherence for the new evidence/reason ─────────────────

def test_verified_accepts_auth_delta_and_is_alive():
    o = make_outcome("s", reason=ProbeReason.VERIFIED,
                     target_source=TargetSource.EXPLICIT, evidence_kind=EvidenceKind.AUTH_DELTA)
    assert o.status is ProbeStatus.ALIVE and o.is_alive and not o.blocks_run


def test_not_auth_gated_is_unknown_and_blocks():
    o = make_outcome("s", reason=ProbeReason.NOT_AUTH_GATED,
                     target_source=TargetSource.EXPLICIT, evidence_kind=EvidenceKind.NONE)
    assert o.status is ProbeStatus.UNKNOWN and o.blocks_run and not o.is_alive


def test_incoherent_differential_triples_raise_at_construction():
    # auth_delta may only evidence an ALIVE/VERIFIED verdict.
    with pytest.raises(ValueError):
        ProbeOutcome(session_key="s", status=ProbeStatus.DEAD, reason=ProbeReason.AUTH_REQUIRED,
                     checked_at="2026-07-29T00:00:00+00:00",
                     target_source=TargetSource.EXPLICIT, evidence_kind=EvidenceKind.AUTH_DELTA)
    # NOT_AUTH_GATED is UNKNOWN, never alive.
    with pytest.raises(ValueError):
        ProbeOutcome(session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.NOT_AUTH_GATED,
                     checked_at="2026-07-29T00:00:00+00:00",
                     target_source=TargetSource.EXPLICIT, evidence_kind=EvidenceKind.NONE)


# ── R-1/R-2/R-6/R-7: end-to-end fallback on the virtual clock ─────────────────

@pytest.mark.asyncio
async def test_cap_then_anonymous_bounced_to_login_is_alive():
    """The report.frt.vn case: session caps on the non-auth root; the anonymous open is
    bounced to login → ALIVE by auth-delta, with no curated pattern."""
    outcome, browser = await _run(
        session_phases=[Phase(0, _ROOT)],           # non-auth, never matches _NEVER → cap
        anon_phases=[Phase(0, _LOGIN)],             # no cookies → stuck at login → auth
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.ALIVE, ProbeReason.VERIFIED, EvidenceKind.AUTH_DELTA,
    )
    # R-2/R-6: exactly one extra open, and it was CLEAN (no storage_state) — R-7.
    assert len(browser.new_context_calls) == 2
    assert "storage_state" in browser.new_context_calls[0]
    assert "storage_state" not in browser.new_context_calls[1]


@pytest.mark.asyncio
async def test_differential_log_redacts_both_settled_urls(caplog):
    caplog.set_level(logging.INFO, logger="agentops.runtime.session_probe")
    session_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )
    anonymous_url = (
        "https://anon-userinfo-secret@identity.example.test/login"
        "?anon-query-secret=1#anon-fragment-secret"
    )
    outcome, _ = await _run(
        session_phases=[Phase(0, session_url)],
        anon_phases=[Phase(0, anonymous_url, has_password=True)],
    )
    assert outcome.reason is ProbeReason.VERIFIED
    for secret in (
        "userinfo-secret",
        "query-secret",
        "fragment-secret",
        "anon-userinfo-secret",
        "anon-query-secret",
        "anon-fragment-secret",
    ):
        assert secret not in caplog.text
    assert "https://portal.example.test/report" in caplog.text
    assert "https://identity.example.test/login" in caplog.text


@pytest.mark.asyncio
async def test_cap_then_anonymous_also_public_is_unknown_not_alive():
    """Truly public root: anonymous is NOT bounced → no delta → unknown/NOT_AUTH_GATED
    (R-10), never a rubber-stamp alive."""
    outcome, _ = await _run(
        session_phases=[Phase(0, _ROOT)],
        anon_phases=[Phase(0, _ROOT)],              # anon also lands on the public root
    )
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.NOT_AUTH_GATED)
    assert outcome.blocks_run


@pytest.mark.asyncio
async def test_anonymous_open_infra_failure_is_unknown_infra(caplog):
    """Anonymous navigation fails safely without echoing exception-embedded URL secrets."""
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )
    outcome, _ = await _run(
        session_phases=[Phase(0, _ROOT)],
        anon_phases=[Phase(0, _ROOT)],
        anon_page_kwargs={"goto_error": RuntimeError(f"net::ERR_FAILED {sensitive_url}")},
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA,
    )
    assert outcome.blocks_run
    for secret in ("userinfo-secret", "query-secret", "fragment-secret"):
        assert secret not in caplog.text
    assert "exception_type=RuntimeError" in caplog.text


# ── review follow-ups: the two cases the fallback must DECLINE to answer ──────

@pytest.mark.asyncio
async def test_login_shaped_target_never_yields_a_dead_verdict():
    """A session whose probe TARGET is itself the login page must not be typed DEAD.

    This is the common shape, not an exotic one: a session with no target of its own
    resolves to ``portal_catalog.login_url`` (alepay's is literally ``…/login``). Both
    sides then sit on an auth URL, and reading that as ``session_side="auth"`` would
    return AUTH_REQUIRED — routing around ``SettleMachine._dead_verdict``'s deliberate
    ``not self._target_is_auth_shape`` guard and telling a healthy owner to re-login.
    The fallback must decline, leaving the honest cap-exhausted unknown.
    """
    outcome, browser = await _run(
        session_phases=[Phase(0, _LOGIN)],
        anon_phases=[Phase(0, _LOGIN)],
        target=_LOGIN,
    )
    assert outcome.reason is not ProbeReason.AUTH_REQUIRED
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )
    # Declined BEFORE paying for a navigation: the session context is the only one opened.
    assert len(browser.new_context_calls) == 1


@pytest.mark.asyncio
async def test_differential_shares_the_outer_budget_and_declines_when_it_is_spent():
    """Tier 4 runs inside the caller's ONE deadline, not a second fresh one.

    ``probe_session_outcomes`` walks keys sequentially and the FKE load balancer cuts at
    ~50 s (a measured incident), so a second independent 25 s budget would let a
    two-session gate blow past the cliff and return an opaque 499 instead of the clean
    409 this tier exists to avoid. With the outer budget already spent there is no room
    for a usable anonymous side, so the fallback declines rather than opening a doomed
    context — and the honest cap-exhausted verdict survives.
    """
    from services.runtime.session_probe_policy import ProbeBudget

    clock = FakeProbeClock()
    spent = ProbeBudget(clock)
    clock.advance(24_500)  # inside the 25 s outer deadline, below the tier-4 floor

    outcome, browser = await _run(
        session_phases=[Phase(0, _ROOT)],
        anon_phases=[Phase(0, _LOGIN)],   # would have proven ALIVE if it had been opened
        budget=spent,
    )
    assert outcome.reason is not ProbeReason.VERIFIED
    assert len(browser.new_context_calls) == 1


# ══════════════════════════════════════════════════════════════════════════════
# Pattern-null shape taxonomy A–D (spec session-liveness-pattern-optional-differential
# §Context) — the pattern is fast-path only; a navigable pattern-null session flows to
# the browser probe and the differential decides. A reserved synthetic portal is the fixture.
# ══════════════════════════════════════════════════════════════════════════════

_APP_ROOT = "https://portal.example.test/"   # app root, NOT login-shaped (shape A/B target)


@pytest.mark.asyncio
async def test_shape_A_pattern_null_authgated_root_is_alive_by_differential():
    """Shape A: pattern-null, target is an app root, portal gates anonymous visitors. The
    session caps out on the non-auth root; the anonymous open is bounced to login → the
    contrast proves ALIVE via auth-delta, with NO curated pattern."""
    outcome, browser = await _run(
        session_phases=[Phase(0, _APP_ROOT)],   # non-auth, no pattern → caps
        anon_phases=[Phase(0, _LOGIN)],          # clean context bounced to login → auth
        target=_APP_ROOT,
        pattern=None,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.ALIVE, ProbeReason.VERIFIED, EvidenceKind.AUTH_DELTA,
    )
    # One extra open, and it was CLEAN (no storage_state) — R-7.
    assert len(browser.new_context_calls) == 2
    assert "storage_state" not in browser.new_context_calls[1]


@pytest.mark.asyncio
async def test_shape_B_pattern_null_public_target_is_not_auth_gated_unknown():
    """Shape B: pattern-null, target is an app page open to anonymous visitors. No delta
    (anon also lands on the public page) → NOT_AUTH_GATED unknown, never a silent alive."""
    outcome, _ = await _run(
        session_phases=[Phase(0, _APP_ROOT)],
        anon_phases=[Phase(0, _APP_ROOT)],       # anon reaches the same public page
        target=_APP_ROOT,
        pattern=None,
    )
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.NOT_AUTH_GATED)
    assert outcome.blocks_run


@pytest.mark.asyncio
async def test_shape_C_pattern_null_login_shaped_target_skips_differential():
    """Shape C: pattern-null, target IS the login URL (session has no own target →
    catalog login_url fallback). "Still at login" proves nothing, so the differential
    declines and the honest cap-exhausted unknown survives — no false verdict."""
    outcome, browser = await _run(
        session_phases=[Phase(0, _LOGIN)],
        anon_phases=[Phase(0, _LOGIN)],
        target=_LOGIN,
        pattern=None,
    )
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )
    # Differential declined before opening a second context.
    assert len(browser.new_context_calls) == 1


@pytest.mark.asyncio
async def test_shape_D_pattern_null_login_bounce_is_dead():
    """Shape D: pattern-null, the session itself bounces to a login form (really dead).
    Caught at tier 3 by the DOM signal → DEAD/AUTH_REQUIRED, before tier 4 runs at all."""
    outcome, browser = await _run(
        session_phases=[
            Phase(0, _APP_ROOT),
            Phase(3100, _LOGIN, has_password=True),
        ],
        anon_phases=[Phase(0, _LOGIN)],
        target=_APP_ROOT,
        pattern=None,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )
    # DEAD is decided on the session side — the differential never opens a second context.
    assert len(browser.new_context_calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "anon_phases,expect_alive",
    [
        ([Phase(0, _LOGIN)], True),      # anon gated → contrast → ALIVE
        ([Phase(0, _APP_ROOT)], False),  # anon public → no contrast → unknown
    ],
)
async def test_pattern_null_is_never_alive_without_a_real_auth_delta(anon_phases, expect_alive):
    """Fail-closed property (R-2): a pattern-null session on a non-auth root reaches ALIVE
    if and ONLY if the anonymous open proves an auth-delta (anon gated, session not)."""
    outcome, _ = await _run(
        session_phases=[Phase(0, _APP_ROOT)],
        anon_phases=anon_phases,
        target=_APP_ROOT,
        pattern=None,
    )
    assert outcome.is_alive is expect_alive
    if expect_alive:
        assert outcome.reason is ProbeReason.VERIFIED
    else:
        assert outcome.blocks_run


# ══════════════════════════════════════════════════════════════════════════════
# R-10 / D-5 — fast-path graduation via the per-session auth-gate cache.
# ══════════════════════════════════════════════════════════════════════════════


class _RecordingVault:
    """Vault double that records every ``record_auth_gate`` write-back (R-10)."""

    def __init__(self):
        self.writes: list[tuple[str, str, str | None, str | None]] = []

    def record_auth_gate(self, key, side, target, *, tenant_id=None):
        self.writes.append((key, side, target, tenant_id))


def _cache(vault, *, side, age_s=0.0, key="sess_diff", tenant_id="t1", target=_APP_ROOT):
    """An AuthGateCache seeded with a cached side observed ``age_s`` seconds ago, on
    ``target`` (defaults to the app root the R-10 tests probe, so a hit matches)."""
    observed_at = None if side is None else time.time() - age_s
    return AuthGateCache(
        vault, key, tenant_id=tenant_id,
        observed_auth_gate=side, observed_auth_gate_at=observed_at,
        observed_auth_gate_target=target,
    )


@pytest.mark.asyncio
async def test_cache_hit_skips_the_anonymous_context_and_matches_full_differential():
    """R-10 (a): with a FRESH cached auth-gate the second (anonymous) browser is NOT
    opened, and the verdict is identical to the full live differential (VERIFIED/
    auth_delta) — the cached side feeds the same ``differential_verdict``."""
    vault = _RecordingVault()
    outcome, browser = await _run(
        session_phases=[Phase(0, _APP_ROOT)],       # session non_auth
        anon_phases=[Phase(0, _APP_ROOT)],          # WOULD say non_auth if opened…
        target=_APP_ROOT,
        pattern=None,
        auth_gate_cache=_cache(vault, side="auth"),  # …but the cache says the target gates
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.ALIVE, ProbeReason.VERIFIED, EvidenceKind.AUTH_DELTA,
    )
    # Only the session context was opened — the anonymous one was skipped.
    assert len(browser.new_context_calls) == 1
    # A cache HIT does not re-write the cache.
    assert vault.writes == []


@pytest.mark.asyncio
async def test_live_differential_writes_back_the_observed_side():
    """R-10 (b): on a cache MISS the anonymous side is measured live and, when definite,
    persisted via the vault so the next probe can skip the anonymous context."""
    vault = _RecordingVault()
    outcome, browser = await _run(
        session_phases=[Phase(0, _APP_ROOT)],
        anon_phases=[Phase(0, _LOGIN)],             # measured live → auth
        target=_APP_ROOT,
        pattern=None,
        auth_gate_cache=_cache(vault, side=None),   # cold cache
    )
    assert outcome.reason is ProbeReason.VERIFIED
    assert len(browser.new_context_calls) == 2       # the anon context WAS opened
    assert vault.writes == [("sess_diff", "auth", _APP_ROOT, "t1")]


@pytest.mark.asyncio
async def test_stale_cache_is_ignored_and_reprobes_live():
    """R-10 (d): a cached side older than the TTL is ignored — the live differential runs
    again (anonymous context opened) and refreshes the cache (self-healing)."""
    vault = _RecordingVault()
    outcome, browser = await _run(
        session_phases=[Phase(0, _APP_ROOT)],
        anon_phases=[Phase(0, _LOGIN)],             # live re-measure → auth
        target=_APP_ROOT,
        pattern=None,
        auth_gate_cache=_cache(vault, side="auth", age_s=OBSERVED_AUTH_GATE_TTL_S + 1),
    )
    assert outcome.reason is ProbeReason.VERIFIED
    assert len(browser.new_context_calls) == 2       # stale → re-opened the anon context
    assert vault.writes == [("sess_diff", "auth", _APP_ROOT, "t1")]   # refreshed


@pytest.mark.asyncio
async def test_cache_never_causes_a_false_alive_on_a_login_shaped_target():
    """R-10 (e): even with a fresh cached ``auth``, a login-shaped target still declines
    the differential (the login-shape guard runs BEFORE the cache) → cap-exhausted
    unknown, never a false alive. The anonymous context is never opened either."""
    vault = _RecordingVault()
    outcome, browser = await _run(
        session_phases=[Phase(0, _LOGIN)],
        anon_phases=[Phase(0, _LOGIN)],
        target=_LOGIN,
        pattern=None,
        auth_gate_cache=_cache(vault, side="auth"),
    )
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )
    assert outcome.blocks_run
    assert len(browser.new_context_calls) == 1
    assert vault.writes == []


@pytest.mark.asyncio
async def test_dead_session_stays_dead_even_with_a_cached_gate():
    """R-10 (b, safety): a session that bounces to a login form is DEAD at tier 3, before
    the cache or the differential is consulted — a cached gate can never resurrect it."""
    vault = _RecordingVault()
    outcome, browser = await _run(
        session_phases=[
            Phase(0, _APP_ROOT),
            Phase(3100, _LOGIN, has_password=True),
        ],
        anon_phases=[Phase(0, _LOGIN)],
        target=_APP_ROOT,
        pattern=None,
        auth_gate_cache=_cache(vault, side="auth"),
    )
    assert (outcome.status, outcome.reason) == (ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED)
    assert len(browser.new_context_calls) == 1
    assert vault.writes == []


@pytest.mark.asyncio
async def test_cache_from_a_different_target_is_ignored_and_never_false_alive():
    """R-10 hardening (CHANGES-REQUESTED fix): a cached ``auth`` observed on target A must
    NOT be reused once the session's effective target is now B (e.g. a catalog login_url
    edit). Reusing it would type a possibly-public B ALIVE without opening an anonymous
    context. The stale-target cache is a MISS → the live differential runs on B; B being
    public yields NOT_AUTH_GATED (never ALIVE), and the fresh observation is re-written
    keyed to the CURRENT target.

    Regression guard: revert the target binding in ``fresh_side`` and this flips to a
    false VERIFIED/ALIVE — exactly the bug the reviewer reproduced on PostgreSQL.
    """
    vault = _RecordingVault()
    outcome, browser = await _run(
        session_phases=[Phase(0, _APP_ROOT)],       # session settles on B (public)
        anon_phases=[Phase(0, _APP_ROOT)],          # anon also reaches B → non_auth
        target=_APP_ROOT,
        pattern=None,
        # Cache was observed on a DIFFERENT target (A), still "auth" and inside the TTL.
        auth_gate_cache=_cache(vault, side="auth", target="https://old-target.example/"),
    )
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.NOT_AUTH_GATED)
    assert outcome.blocks_run
    # Stale-target cache ignored → the anonymous context WAS opened (2 total), and the
    # fresh non_auth is written back keyed to the CURRENT target.
    assert len(browser.new_context_calls) == 2
    assert vault.writes == [("sess_diff", "non_auth", _APP_ROOT, "t1")]


# ── the cache object in isolation (freshness math + non-cacheable guard) ──────
# (``time``, ``OBSERVED_AUTH_GATE_TTL_S`` and ``AuthGateCache`` imported at module top.)

def test_auth_gate_cache_fresh_side_respects_the_ttl_and_target():
    vault = _RecordingVault()
    now = time.time()
    _T = "https://app.example/"

    def cache(side, at, target=_T):
        return AuthGateCache(vault, "k", tenant_id=None, observed_auth_gate=side,
                             observed_auth_gate_at=at, observed_auth_gate_target=target)

    # Fresh + cacheable + SAME target → returned.
    assert cache("auth", now).fresh_side(now, _T) == "auth"
    assert cache("non_auth", now).fresh_side(now, _T) == "non_auth"
    # Same side but a DIFFERENT target → miss (R-10 hardening: the cache is target-keyed;
    # a gate observed on A must not be trusted for B).
    assert cache("auth", now).fresh_side(now, "https://other.example/") is None
    # Legacy NULL target → miss (never trust an untargeted observation).
    assert cache("auth", now, target=None).fresh_side(now, _T) is None
    # Exactly at the TTL boundary → stale (>=), so a miss.
    assert cache("auth", now - OBSERVED_AUTH_GATE_TTL_S).fresh_side(now, _T) is None
    # Never observed → miss.
    assert cache(None, None).fresh_side(now, _T) is None
    # A non-cacheable side (indeterminate) is never a hit.
    assert cache("indeterminate", now).fresh_side(now, _T) is None


def test_auth_gate_cache_remember_only_persists_cacheable_sides():
    vault = _RecordingVault()
    _T = "https://app.example/"
    cache = AuthGateCache(vault, "k", tenant_id="t1",
                          observed_auth_gate=None, observed_auth_gate_at=None)
    cache.remember("indeterminate", _T)   # never persisted
    assert vault.writes == []
    cache.remember("auth", _T)
    assert vault.writes == [("k", "auth", _T, "t1")]
