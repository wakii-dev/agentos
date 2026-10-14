"""Fake-clock matrix for the ONE numeric session-probe timing policy (MR394 package 2B).

Every case runs on a virtual clock — no sleeping, no browser, no wall-clock flake — so
the boundaries of the policy are asserted as exact numbers rather than "roughly":

* the six constants themselves;
* sampling at t=0 with an exact 250 ms cadence up to the 10000 ms cap;
* no browser-derived verdict before the 3000 ms floor (t=2999 proves it is TIME, not
  sample index) and no pre-floor auth observation counting toward confirmation;
* the auth streak cleared/started at the floor transition, so the earliest URL-only dead
  verdict is the SECOND eligible sample (2750/2999 observed → 3000 not yet dead → 3250
  dead);
* dead-before-alive precedence inside a window;
* the final ordered sample at the cap, then ``SETTLE_CAP_EXHAUSTED``;
* each phase budget (pool/context, navigation, settle cap) and the all-inclusive
  25000 ms outer deadline, every failure typed ``unknown``;
* and the negative invariants: a first app shell, a bare non-auth URL, a missing/invalid
  policy, an unreachable target and a degraded DOM read are NEVER ``alive``.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.session_probe import probe_session_outcome
from services.runtime.session_probe_policy import (
    NAVIGATION_TIMEOUT_MS,
    POOL_ACQUIRE_TIMEOUT_MS,
    PROBE_OUTER_TIMEOUT_MS,
    SETTLE_CAP_MS,
    SETTLE_MIN_MS,
    SETTLE_POLL_MS,
    ProbeBudget,
)
from services.runtime.session_probe_settle import SettleMachine, SettleSample
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeReason,
    ProbeStatus,
    TargetSource,
)
from services.tests._probe_fakes import (
    FakeProbeClock,
    ForbiddenBrowser,
    Phase,
    ScriptedBrowser,
    ScriptedPage,
)

_APP = "https://portal.example.test/dashboard"
_SHELL = "https://portal.example.test/loading"
_LOGIN = "https://identity.example.test/Account/Login?ReturnUrl=%2F"
_CALLBACK = "https://portal.example.test/signin-oidc?code=abc"
_PATTERN = "dashboard|home"
_STATE = {"cookies": [{"name": "SSO", "value": "x"}]}


async def _probe(
    phases: list[Phase],
    *,
    target: str = "https://portal.example.test/",
    pattern: str | None = _PATTERN,
    clock: FakeProbeClock | None = None,
    budget: ProbeBudget | None = None,
    browser=None,
    page_kwargs: dict | None = None,
    browser_kwargs: dict | None = None,
):
    """Run one probe on the virtual clock; returns ``(outcome, page, clock)``."""
    clock = clock or FakeProbeClock()
    page = ScriptedPage(clock, phases, **(page_kwargs or {}))
    browser = browser or ScriptedBrowser(page, clock=clock, **(browser_kwargs or {}))
    outcome = await probe_session_outcome(
        _STATE,
        target,
        browser=browser,
        session_key="sess_timing",
        success_pattern=pattern,
        target_source=TargetSource.CATALOG,
        clock=clock,
        budget=budget,
    )
    return outcome, page, clock


# ── the constants ────────────────────────────────────────────────────────────

def test_policy_constants_are_the_frozen_numbers():
    """The policy is ONE numeric contract; drifting any value silently changes verdicts."""
    assert POOL_ACQUIRE_TIMEOUT_MS == 3000
    assert NAVIGATION_TIMEOUT_MS == 10000
    assert SETTLE_MIN_MS == 3000
    assert SETTLE_POLL_MS == 250
    assert SETTLE_CAP_MS == 10000
    assert PROBE_OUTER_TIMEOUT_MS == 25000


# ── cadence + cap ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_samples_at_t0_then_exact_250ms_cadence_to_the_cap():
    """Sample at t=0 and every 250 ms; the last sample is the cap sample at t=10000."""
    outcome, page, _ = await _probe([Phase(0, _SHELL)])
    assert page.url_reads == list(range(0, SETTLE_CAP_MS + 1, SETTLE_POLL_MS))
    assert page.url_reads[0] == 0 and page.url_reads[-1] == SETTLE_CAP_MS
    assert len(page.url_reads) == 41
    # A bare non-auth URL that never matches the pattern is NOT alive.
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )
    assert outcome.evidence_kind is EvidenceKind.NONE


@pytest.mark.asyncio
async def test_final_sample_at_cap_is_evaluated_before_cap_exhaustion():
    """The 10000 ms sample is a real ordered evaluation: a login form that appears
    exactly at the cap still yields dead, not cap-exhausted."""
    outcome, page, _ = await _probe([
        Phase(0, _CALLBACK),
        Phase(SETTLE_CAP_MS, _LOGIN, has_password=True),
    ])
    assert page.url_reads[-1] == SETTLE_CAP_MS
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_success_match_exactly_at_the_cap_is_alive():
    outcome, _, _ = await _probe([Phase(0, _SHELL), Phase(SETTLE_CAP_MS, _APP)])
    assert (outcome.status, outcome.reason) == (ProbeStatus.ALIVE, ProbeReason.VERIFIED)


# ── the 3000 ms floor ────────────────────────────────────────────────────────

def test_machine_gives_no_verdict_at_2999_even_with_password_on_login_url():
    """t=2999 is BELOW the floor → no verdict, whatever the evidence. The next sample,
    at 3000, converts the same evidence into dead."""
    machine = SettleMachine(target_is_auth_shape=False, success_matcher=lambda u: False)
    assert machine.observe(SettleSample(2999, _LOGIN, True)) is None
    verdict = machine.observe(SettleSample(3000, _LOGIN, True))
    assert verdict is not None
    assert (verdict.reason, verdict.evidence_kind) == (
        ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_probe_takes_no_verdict_from_a_2999ms_sample():
    """End-to-end: an off-cadence sample lands exactly at t=2999 on a login URL WITH a
    password form, and the probe still does not conclude there — the floor is measured in
    milliseconds, not in samples."""
    # Jitter on sample #10 (t=2500) shifts the next sample to 2500+249+250 = 2999.
    outcome, page, _ = await _probe(
        [Phase(0, _LOGIN, has_password=True)],
        page_kwargs={"jitter_ms": {10: 249}},
    )
    assert 2999 in page.url_reads, page.url_reads
    # The verdict came from the first sample at or after the floor, i.e. AFTER 2999.
    assert page.url_reads[-1] > SETTLE_MIN_MS
    assert min(t for t in page.url_reads if t >= SETTLE_MIN_MS) == page.url_reads[-1]
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_DOM)


@pytest.mark.asyncio
async def test_success_pattern_matched_before_the_floor_waits_for_the_floor():
    """A pattern match at t=0 is settling, not proof: alive is only declared at the floor
    sample (3000 ms), never earlier."""
    outcome, page, _ = await _probe([Phase(0, _APP)])
    assert outcome.status is ProbeStatus.ALIVE
    assert page.url_reads[-1] == SETTLE_MIN_MS
    assert page.url_reads == [0, 250, 500, 750, 1000, 1250, 1500, 1750, 2000, 2250,
                              2500, 2750, 3000]


# ── auth streak / decision window ────────────────────────────────────────────

def test_machine_streak_starts_at_the_floor_transition():
    """Exit-gate case: auth observed at 2750 and 2999 (pre-floor, must not count), then
    3000 is only the FIRST eligible sample, and 3250 is the earliest URL-only dead."""
    machine = SettleMachine(target_is_auth_shape=False, success_matcher=lambda u: False)
    assert machine.observe(SettleSample(2750, _LOGIN, False)) is None
    assert machine.observe(SettleSample(2999, _LOGIN, False)) is None
    assert machine.auth_streak == 0, "pre-floor observations must not accumulate"
    assert machine.observe(SettleSample(3000, _LOGIN, False)) is None
    assert machine.auth_streak == 1
    verdict = machine.observe(SettleSample(3250, _LOGIN, False))
    assert verdict is not None
    assert (verdict.reason, verdict.evidence_kind) == (
        ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_URL,
    )


@pytest.mark.asyncio
async def test_probe_needs_two_in_window_auth_samples_for_a_url_only_dead():
    """End-to-end: login URL, no password form ever. The verdict lands on the SECOND
    in-window sample (3250 ms), not the first (3000 ms)."""
    outcome, page, _ = await _probe([Phase(0, _LOGIN)])
    assert page.url_reads[-1] == 3250
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_URL,
    )


def test_machine_resets_the_streak_on_a_non_auth_sample():
    """One eligible auth sample, then an app URL, then auth again → the streak restarts,
    so a flicker during a token dance cannot accumulate to a kill."""
    machine = SettleMachine(target_is_auth_shape=False, success_matcher=lambda u: False)
    assert machine.observe(SettleSample(3000, _LOGIN, False)) is None
    assert machine.observe(SettleSample(3250, _SHELL, False)) is None
    assert machine.auth_streak == 0
    assert machine.observe(SettleSample(3500, _LOGIN, False)) is None
    assert machine.auth_streak == 1


def test_machine_resets_the_streak_on_a_transient_callback():
    """A transient OIDC callback is NOT a login prompt: it breaks the consecutive run,
    which is what preserves slow code exchanges (report.frt.vn ~3 s)."""
    machine = SettleMachine(target_is_auth_shape=False, success_matcher=lambda u: False)
    assert machine.observe(SettleSample(3000, _LOGIN, False)) is None
    assert machine.observe(SettleSample(3250, _CALLBACK, False)) is None
    assert machine.auth_streak == 0
    assert machine.observe(SettleSample(3500, _LOGIN, False)) is None


@pytest.mark.asyncio
async def test_slow_oidc_callback_that_settles_after_the_floor_is_alive():
    """Delayed-success race: the code exchange is still running at the floor and only
    settles on an app URL at 4000 ms. Must be alive, never killed by the callback."""
    outcome, page, _ = await _probe([Phase(0, _CALLBACK), Phase(4000, _APP)])
    assert (outcome.status, outcome.reason) == (ProbeStatus.ALIVE, ProbeReason.VERIFIED)
    assert page.url_reads[-1] == 4000


# ── auth-shaped target guard ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_auth_shaped_target_is_never_killed_by_url_alone():
    """Target IS the login page and it stays there with no form: "still at login" is
    tautological, so the probe exhausts the cap as unknown instead of killing it."""
    outcome, page, _ = await _probe([Phase(0, _LOGIN)], target=_LOGIN)
    assert page.url_reads[-1] == SETTLE_CAP_MS
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )


@pytest.mark.asyncio
async def test_auth_shaped_target_with_a_password_form_is_dead():
    """The DOM signal still convicts an auth-shaped target — after the floor."""
    outcome, page, _ = await _probe([Phase(0, _LOGIN, has_password=True)], target=_LOGIN)
    assert page.url_reads[-1] == SETTLE_MIN_MS
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_DOM)


@pytest.mark.asyncio
async def test_auth_shaped_target_that_sso_redirects_after_the_floor_is_alive():
    """The alepay/bi.fptshop regression: seed target IS /login with a form painted, and
    the SPA redirects at 2000 ms because the SSO cookie is valid → alive."""
    outcome, _, _ = await _probe(
        [Phase(0, _LOGIN, has_password=True), Phase(2000, _APP)], target=_LOGIN
    )
    assert (outcome.status, outcome.reason) == (ProbeStatus.ALIVE, ProbeReason.VERIFIED)


# ── dead-before-alive precedence ─────────────────────────────────────────────

def test_machine_prefers_dead_when_both_could_apply():
    """A login URL that ALSO matches the success pattern is dead, not alive: inside a
    window the dead check is evaluated first."""
    machine = SettleMachine(target_is_auth_shape=False, success_matcher=lambda u: True)
    verdict = machine.observe(SettleSample(3000, _LOGIN, True))
    assert verdict is not None and verdict.reason is ProbeReason.AUTH_REQUIRED


@pytest.mark.asyncio
async def test_probe_prefers_dead_at_the_floor_when_the_pattern_also_matches():
    outcome, page, _ = await _probe(
        [Phase(0, _LOGIN, has_password=True)], pattern="login|dashboard"
    )
    assert page.url_reads[-1] == SETTLE_MIN_MS
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_initial_app_shell_then_delayed_login_with_password_is_dead():
    """The TD-0052 case: a live-looking app shell paints first and the token check only
    bounces to the IdP later. The shell must never be accepted as alive."""
    outcome, _, _ = await _probe([
        Phase(0, _SHELL),
        Phase(3500, _LOGIN, has_password=True),
    ])
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_delayed_login_wins_over_a_later_success_match():
    """Race: the URL bounces to the IdP at 3000/3250 and only later reaches an app URL.
    The dead verdict is already final at 3250 — no "second chance" alive."""
    outcome, page, _ = await _probe([
        Phase(0, _SHELL), Phase(2900, _LOGIN), Phase(3500, _APP),
    ])
    assert page.url_reads[-1] == 3250
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_URL)


# ── policy / target guards ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_missing_pattern_now_probes_and_caps_instead_of_invalid_policy():
    """D-2: a missing ``success_pattern`` no longer short-circuits to ``INVALID_POLICY``
    before a browser. The probe runs, settles on a non-auth app page it cannot match
    (``success_matcher`` is ``None``) and caps out → ``SETTLE_CAP_EXHAUSTED``. The
    differential is armed only by the producer, so a bare probe keeps the honest
    cap-exhausted unknown here."""
    outcome, page, _ = await _probe([Phase(0, _APP)], pattern=None)
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED, EvidenceKind.NONE,
    )
    # It really opened a browser and settled to the cap (not an early policy return).
    assert page.url_reads[-1] == SETTLE_CAP_MS
    assert outcome.target_source is TargetSource.CATALOG


@pytest.mark.asyncio
@pytest.mark.parametrize("pattern", ["", "   ", "(bad[regex"])
async def test_blank_or_uncompilable_pattern_probes_and_caps(pattern):
    """A blank/uncompilable pattern compiles to ``None`` too → same fast-path-absent
    behaviour as a missing pattern: it probes and caps, never ``INVALID_POLICY``."""
    outcome, page, _ = await _probe([Phase(0, _APP)], pattern=pattern)
    assert outcome.reason is ProbeReason.SETTLE_CAP_EXHAUSTED
    assert page.url_reads[-1] == SETTLE_CAP_MS


@pytest.mark.asyncio
@pytest.mark.parametrize("target", [None, "", "   ", "cqt_portal", "ftp://x/y"])
async def test_non_navigable_target_is_unprobeable_without_opening_a_browser(target):
    clock = FakeProbeClock()
    outcome = await probe_session_outcome(
        _STATE, target, browser=ForbiddenBrowser(), session_key="sess_nt",
        success_pattern=_PATTERN, target_source=TargetSource.NONE, clock=clock,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.UNPROBEABLE, EvidenceKind.NONE,
    )


# ── phase budgets ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pool_context_phase_budget_is_typed_probe_unavailable():
    """Context creation slower than POOL_ACQUIRE_TIMEOUT_MS → unknown, not "alive"."""
    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, _APP)])
    browser = ScriptedBrowser(page, clock=clock, new_context_ms=POOL_ACQUIRE_TIMEOUT_MS + 1)
    outcome = await probe_session_outcome(
        _STATE, "https://portal.example.test/", browser=browser, session_key="sess_pool",
        success_pattern=_PATTERN, target_source=TargetSource.CATALOG, clock=clock,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA,
    )
    assert page.goto_calls == [], "navigation must not start after an acquire failure"


@pytest.mark.asyncio
async def test_pool_context_error_is_typed_probe_unavailable():
    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, _APP)])
    browser = ScriptedBrowser(
        page, clock=clock, new_context_error=RuntimeError("pool unavailable")
    )
    outcome = await probe_session_outcome(
        _STATE, "https://portal.example.test/", browser=browser, session_key="sess_pool2",
        success_pattern=_PATTERN, target_source=TargetSource.CATALOG, clock=clock,
    )
    assert outcome.reason is ProbeReason.PROBE_UNAVAILABLE


@pytest.mark.asyncio
async def test_navigation_phase_budget_is_typed_timeout():
    """goto slower than NAVIGATION_TIMEOUT_MS → unknown/TIMEOUT; the settle loop never
    runs, so no verdict can be invented from a page that never loaded."""
    outcome, page, clock = await _probe(
        [Phase(0, _APP)], page_kwargs={"goto_ms": NAVIGATION_TIMEOUT_MS + 1}
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.TIMEOUT, EvidenceKind.INFRA,
    )
    assert page.url_reads == []
    # The bound handed to Playwright is min(phase, remaining_outer), never 0.
    assert page.goto_calls[0]["timeout"] == NAVIGATION_TIMEOUT_MS
    assert page.goto_calls[0]["wait_until"] == "domcontentloaded"


@pytest.mark.asyncio
async def test_navigation_error_is_typed_navigation_error(caplog):
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )
    outcome, _, _ = await _probe(
        [Phase(0, _APP)],
        page_kwargs={"goto_error": RuntimeError(f"net::ERR_FAILED {sensitive_url}")},
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.NAVIGATION_ERROR, EvidenceKind.INFRA,
    )
    for secret in ("userinfo-secret", "query-secret", "fragment-secret"):
        assert secret not in caplog.text
    assert "exception_type=RuntimeError" in caplog.text


@pytest.mark.asyncio
async def test_playwright_timeout_type_is_recognised_as_a_timeout():
    """Playwright's TimeoutError does not derive from the builtin one; it must still be
    classified as TIMEOUT rather than NAVIGATION_ERROR."""
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    outcome, _, _ = await _probe(
        [Phase(0, _APP)], page_kwargs={"goto_error": PlaywrightTimeoutError("timeout")}
    )
    assert outcome.reason is ProbeReason.TIMEOUT


# ── the all-inclusive outer deadline ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_outer_deadline_already_spent_before_the_browser_is_touched():
    """The outer budget starts BEFORE pool/context creation: a probe handed an exhausted
    budget reports unknown/TIMEOUT without opening anything."""
    clock = FakeProbeClock()
    budget = ProbeBudget(clock)
    clock.advance(PROBE_OUTER_TIMEOUT_MS)
    outcome = await probe_session_outcome(
        _STATE, "https://portal.example.test/", browser=ForbiddenBrowser(),
        session_key="sess_outer", success_pattern=_PATTERN,
        target_source=TargetSource.CATALOG, clock=clock, budget=budget,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.TIMEOUT, EvidenceKind.INFRA,
    )


@pytest.mark.asyncio
async def test_each_await_is_bounded_by_min_phase_and_remaining_outer():
    """With only 1000 ms of the 25000 ms budget left, navigation gets 1000 ms — not the
    10000 ms phase limit — so a 1500 ms goto times out and is typed unknown."""
    clock = FakeProbeClock()
    budget = ProbeBudget(clock)
    clock.advance(PROBE_OUTER_TIMEOUT_MS - 1000)
    outcome, page, _ = await _probe(
        [Phase(0, _APP)], clock=clock, budget=budget, page_kwargs={"goto_ms": 1500}
    )
    assert page.goto_calls[0]["timeout"] == 1000
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.TIMEOUT)


@pytest.mark.asyncio
async def test_outer_deadline_stops_the_settle_loop_before_the_cap():
    """A page whose samples are expensive burns the outer budget mid-settle: the loop
    stops and the outcome is unknown/TIMEOUT rather than a cap verdict."""
    clock = FakeProbeClock()
    budget = ProbeBudget(clock)
    clock.advance(PROBE_OUTER_TIMEOUT_MS - 4000)
    outcome, page, _ = await _probe(
        # Auth-shaped target so the DOM read (and its cost) happens on every sample.
        [Phase(0, _LOGIN)], target=_LOGIN, clock=clock, budget=budget,
        page_kwargs={"sample_cost_ms": 900},
    )
    assert page.url_reads[-1] < SETTLE_CAP_MS
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.TIMEOUT, EvidenceKind.INFRA,
    )


# ── degraded evidence is never alive ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_dom_read_failure_never_invents_evidence():
    """A broken locator yields "no DOM evidence", so a login URL with an unreadable DOM
    still dies on the URL streak instead of passing as alive."""
    outcome, _, _ = await _probe([Phase(0, _LOGIN)], page_kwargs={"dom_error": True})
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_URL)


@pytest.mark.asyncio
async def test_context_is_always_closed():
    _, page, _ = await _probe([Phase(0, _APP)])
    assert page.closed is True


@pytest.mark.asyncio
async def test_cancellation_is_not_swallowed():
    """``asyncio.CancelledError`` must propagate — a cancelled probe is not an outcome."""
    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, _APP)], goto_error=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await probe_session_outcome(
            _STATE, "https://portal.example.test/",
            browser=ScriptedBrowser(page, clock=clock), session_key="sess_cancel",
            success_pattern=_PATTERN, target_source=TargetSource.CATALOG, clock=clock,
        )
