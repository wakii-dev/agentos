"""session_probe — URL/DOM signals + the historical regression scenarios, typed.

Two halves:

* the PURE URL classifiers (``is_idp_login`` / ``is_login_redirect``), unchanged since the
  2026-07-21 fix: an IdP login prompt is not the same thing as a transient OIDC/SAML
  callback, and neither one is by itself a verdict;
* the settle scenarios that produced real production incidents, now asserted against the
  typed :class:`ProbeOutcome` instead of a boolean.

What changed with the typed contract (MR394 package 2B) and why:

  ``probe_session_alive`` returned ``True`` for "verified alive", "probe unavailable" and
  "cap exhausted" alike, so a flaky probe silently authorised a run into a logged-out
  portal. The producer now returns a status: those three cases are ``alive/VERIFIED``,
  ``unknown/PROBE_UNAVAILABLE`` and ``unknown/SETTLE_CAP_EXHAUSTED``. ``unknown`` blocks
  exactly like ``dead`` (with a retry/configure remediation instead of relogin), so the
  scenarios below that used to assert "fail-open alive" now assert the typed unknown.

Timing boundaries live in ``test_session_probe_timing.py``; this file asserts SIGNAL
semantics.
"""
from __future__ import annotations

import logging

import pytest

from services.runtime.session_probe import _close_context, has_password_prompt, probe_session_outcome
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

_STATE = {"cookies": [{"name": "x", "value": "y"}]}
_PATTERN = "dashboard|home|merchant|report"


# ── is_idp_login (pure) ──────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "https://identity.frt.vn/Account/Login?ReturnUrl=%2F",
    "https://id.example.com/auth/login",
    "https://x.example.com/login",
    "https://x.example.com/login?next=/",
    "https://x.example.com/login#anchor",
])
def test_idp_login_detected(url):
    """URL-SHAPE matcher only. ``is_idp_login`` returning True means "this URL LOOKS
    like an IdP login page" — it does NOT mean "the session is definitively dead". The
    dead verdict belongs to the settle machine, which requires either a password form or
    a SECOND consecutive in-window sample. Portals whose seed ``target_url`` IS a
    ``/login`` page redirect away via client-side JS AFTER ``domcontentloaded`` when the
    SSO cookie is valid, so a single True hit at t=0 must never be trusted as final."""
    from services.runtime.session_probe import is_idp_login
    assert is_idp_login(url) is True


@pytest.mark.parametrize("url", [
    # OIDC callback — transient, NOT proof of "please log in".
    "https://report.frt.vn/signin-oidc/signin?code=abc&state=x",
    # OIDC token exchange — transient.
    "https://id.example.com/connect/token",
    # OIDC authorize — transient (early auth flow).
    "https://id.example.com/connect/authorize?client_id=x",
    # Generic OAuth callback — transient.
    "https://app.example.com/oauth/callback?code=x",
    # SAML endpoints — transient POST-back callbacks, same shape as OIDC callbacks.
    "https://x.example.com/saml/acs",
    "https://x.example.com/SAML2/sso",
    # Real app pages.
    "https://report.frt.vn/",
    "https://report.frt.vn/dashboard",
    "https://report.frt.vn/report/ict/ictFund",
    # Empty / None.
    "",
    None,
])
def test_non_idp_login_not_flagged(url):
    from services.runtime.session_probe import is_idp_login
    assert is_idp_login(url) is False


def test_auth_context_covers_login_prompts_and_callbacks():
    from services.runtime.session_probe import is_auth_context

    assert is_auth_context("https://id.example.com/auth/login") is True
    assert is_auth_context("https://app.example.com/signin-oidc?code=1") is True
    assert is_auth_context("https://app.example.com/dashboard") is False


# ── DOM signal ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_password_prompt_signal_reads_the_locator_count():
    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, "https://id.example.com/login", has_password=True)])
    assert await has_password_prompt(page) is True
    page_no = ScriptedPage(clock, [Phase(0, "https://id.example.com/login")])
    assert await has_password_prompt(page_no) is False


@pytest.mark.asyncio
async def test_password_prompt_signal_survives_a_locator_error(caplog):
    """Best-effort DOM reads expose only exception type, never exception URL content."""
    caplog.set_level(logging.DEBUG, logger="agentops.runtime.session_probe")
    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, "https://id.example.com/login")])
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )

    def fail_dom_read():
        raise RuntimeError(f"dom broken at {sensitive_url}")

    page._password_count = fail_dom_read
    assert await has_password_prompt(page) is False
    for secret in ("userinfo-secret", "query-secret", "fragment-secret"):
        assert secret not in caplog.text
    assert "exception_type=RuntimeError" in caplog.text


@pytest.mark.asyncio
async def test_context_cleanup_error_does_not_log_exception_url(caplog):
    caplog.set_level(logging.DEBUG, logger="agentops.runtime.session_probe")
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )

    class FailingContext:
        async def close(self):
            raise RuntimeError(f"close failed at {sensitive_url}")

    await _close_context(FailingContext(), clock=FakeProbeClock())
    for secret in ("userinfo-secret", "query-secret", "fragment-secret"):
        assert secret not in caplog.text
    assert "exception_type=RuntimeError" in caplog.text


# ── settle scenarios (typed) ─────────────────────────────────────────────────

async def _run(phases, *, target="https://report.frt.vn/", pattern=_PATTERN, **page_kwargs):
    clock = FakeProbeClock()
    page = ScriptedPage(clock, phases, **page_kwargs)
    outcome = await probe_session_outcome(
        _STATE, target, browser=ScriptedBrowser(page, clock=clock),
        session_key="sess_probe", success_pattern=pattern,
        target_source=TargetSource.CATALOG, clock=clock,
    )
    return outcome, page


@pytest.mark.asyncio
async def test_cap_exhausted_log_redacts_settled_url_components(caplog):
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )
    sensitive_pattern = (
        r"https://pattern-userinfo-secret@pattern.example.test/path\?"
        r"pattern-query-secret=1#pattern-fragment-secret"
    )
    outcome, _ = await _run([Phase(0, sensitive_url)], pattern=sensitive_pattern)
    assert outcome.reason is ProbeReason.SETTLE_CAP_EXHAUSTED
    for secret in (
        "userinfo-secret",
        "query-secret",
        "fragment-secret",
        "pattern-userinfo-secret",
        "pattern-query-secret",
        "pattern-fragment-secret",
    ):
        assert secret not in caplog.text
    assert "pattern_configured=true" in caplog.text
    assert "https://portal.example.test/report" in caplog.text


@pytest.mark.asyncio
async def test_alive_when_oidc_settles_off_callback():
    """The exact 2026-07-21 false positive: the URL walks callback → app page. The probe
    must report alive (a transient callback is not a login bounce)."""
    outcome, _ = await _run([
        Phase(0, "https://report.frt.vn/signin-oidc/signin?code=abc"),
        Phase(3000, "https://report.frt.vn/report/ict/ictFund"),
    ])
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.ALIVE, ProbeReason.VERIFIED, EvidenceKind.SUCCESS_PATTERN,
    )


@pytest.mark.asyncio
async def test_dead_when_bounced_to_idp_login():
    """Session actually dead: the SSO cookie is invalid and the IdP shows its prompt."""
    outcome, _ = await _run([
        Phase(0, "https://identity.frt.vn/Account/Login?ReturnUrl=%2F", has_password=True),
    ])
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM,
    )


@pytest.mark.asyncio
async def test_stuck_at_callback_is_unknown_not_alive():
    """Cap elapsed with the URL never leaving the OIDC callback. The old contract
    fail-opened to ``True``; the typed contract reports ``unknown`` so the caller blocks
    with a retry instead of dispatching on an unverified session."""
    outcome, _ = await _run([Phase(0, "https://report.frt.vn/signin-oidc/signin?code=stuck")])
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED, EvidenceKind.NONE,
    )


@pytest.mark.asyncio
async def test_landing_directly_on_a_matching_app_url_is_alive():
    outcome, _ = await _run([Phase(0, "https://report.frt.vn/home")])
    assert outcome.status is ProbeStatus.ALIVE


@pytest.mark.asyncio
async def test_empty_target_url_is_unprobeable_and_never_touches_the_browser():
    """No target → nothing to probe. Previously fail-open alive; now a typed unknown, so
    a session with no persisted target can never authorise a run."""
    clock = FakeProbeClock()
    for target in ("", None):
        outcome = await probe_session_outcome(
            {}, target, browser=ForbiddenBrowser(), session_key="sess_nt",
            success_pattern=_PATTERN, clock=clock,
        )
        assert (outcome.status, outcome.reason) == (
            ProbeStatus.UNKNOWN, ProbeReason.UNPROBEABLE,
        )
        assert outcome.target_source is TargetSource.NONE


@pytest.mark.asyncio
async def test_browser_error_is_unknown_not_alive():
    """Any browser/context failure is infrastructure, not evidence: unknown, blocking."""
    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, "https://report.frt.vn/home")])
    browser = ScriptedBrowser(page, clock=clock, new_context_error=RuntimeError("crashed"))
    outcome = await probe_session_outcome(
        _STATE, "https://report.frt.vn/", browser=browser, session_key="sess_boom",
        success_pattern=_PATTERN, clock=clock,
    )
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA,
    )


@pytest.mark.asyncio
async def test_dead_when_idp_renders_prompt_at_connect_authorize():
    """Generic case: the IdP renders its password prompt inline at
    ``/connect/authorize`` (Azure AD, some Keycloak flows) without redirecting to a
    distinct ``/login`` path, so the URL regex misses it and the DOM signal convicts."""
    outcome, _ = await _run([
        Phase(0, "https://id.example.com/connect/authorize?client_id=x", has_password=True),
    ], target="https://app.example.com/")
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_DOM)


@pytest.mark.asyncio
async def test_dead_when_exotic_login_url_carries_password_prompt():
    """A portal whose login URL fits no pattern (i18n ``/dang-nhap``, custom SSO) is still
    convicted by the password input on an auth-flow URL."""
    outcome, _ = await _run([
        Phase(0, "https://portal.example.com/oauth/callback?error=invalid_grant",
              has_password=True),
    ], target="https://portal.example.com/")
    assert outcome.status is ProbeStatus.DEAD


@pytest.mark.asyncio
async def test_password_form_appearing_late_is_still_caught_at_the_cap():
    """Adversarial: the login form only renders as the settle cap elapses. The final
    ordered sample sees it and reports dead — the cap does not blindly exhaust."""
    outcome, _ = await _run([
        Phase(0, "https://portal.example.com/signin-oidc?code=abc"),
        Phase(10000, "https://portal.example.com/signin-oidc?code=abc", has_password=True),
    ], target="https://portal.example.com/")
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_DOM)


@pytest.mark.asyncio
async def test_settled_app_page_with_a_password_field_is_still_alive():
    """Some app pages carry a password-change form. Once the URL is off the auth flow the
    DOM signal is NOT death evidence — otherwise every settings page would kill its
    session."""
    outcome, _ = await _run([
        Phase(0, "https://app.example.com/home", has_password=True),
    ], target="https://app.example.com/")
    assert (outcome.status, outcome.reason) == (ProbeStatus.ALIVE, ProbeReason.VERIFIED)


# ── B1 regressions (2026-07-22): the settle floor and the target-shape guard ──

@pytest.mark.parametrize("redirect_after_ms", [250, 500, 1000, 3000])
@pytest.mark.asyncio
async def test_login_target_that_redirects_after_settle_is_alive(redirect_after_ms):
    """Case A: the seed ``target_url`` IS the login page (``portal.alepay.vn/login``), the
    SSO cookie is valid and the SPA fires an authenticated redirect AFTER
    ``domcontentloaded``. Any verdict taken from the first sample would flip a LIVE
    session to expired; all four delays must be alive."""
    outcome, page = await _run([
        Phase(0, "https://portal.alepay.vn/login"),
        Phase(redirect_after_ms, "https://portal.alepay.vn/merchant"),
    ], target="https://portal.alepay.vn/login")
    assert outcome.status is ProbeStatus.ALIVE, (
        f"live session flipped to dead when the SPA redirected after {redirect_after_ms} ms"
    )
    assert len(page.url_reads) >= 2, "the settle loop must actually iterate"


@pytest.mark.parametrize("redirect_after_ms", [300, 800, 2000])
@pytest.mark.asyncio
async def test_login_target_that_paints_a_form_before_redirect_is_alive(redirect_after_ms):
    """Case B (the harder one): same as A, but the login shell paints its password input
    briefly BEFORE the redirect. The 3000 ms floor is what saves it — by the time any
    verdict may be taken, the URL has moved off ``/login``."""
    outcome, _ = await _run([
        Phase(0, "https://portal.alepay.vn/login", has_password=True),
        Phase(redirect_after_ms, "https://portal.alepay.vn/merchant"),
    ], target="https://portal.alepay.vn/login")
    assert outcome.status is ProbeStatus.ALIVE


@pytest.mark.asyncio
async def test_dead_when_idp_login_persists_across_in_window_samples():
    """Truly dead on an IdP-login URL that lingers with no form (slow render / hydration):
    two consecutive in-window samples convict on URL alone, because the target itself was
    NOT auth-shaped."""
    outcome, _ = await _run([
        Phase(0, "https://identity.example.com/Account/Login?ReturnUrl=%2F"),
    ], target="https://app.example.com/")
    assert (outcome.status, outcome.evidence_kind) == (ProbeStatus.DEAD, EvidenceKind.AUTH_URL)


@pytest.mark.asyncio
async def test_bouncing_through_the_auth_flow_resets_the_streak():
    """A token-refresh dance (login → authorize → login → app) must not accumulate two
    "consecutive" login samples across the reset, so the session stays alive."""
    outcome, page = await _run([
        Phase(0, "https://portal.example.com/login"),
        Phase(3100, "https://id.example.com/connect/authorize?client_id=x"),
        Phase(3400, "https://portal.example.com/login"),
        Phase(3600, "https://portal.example.com/home"),
    ], target="https://portal.example.com/")
    assert outcome.status is ProbeStatus.ALIVE
    assert page.url_reads[-1] == 3750


@pytest.mark.asyncio
async def test_no_success_pattern_is_never_alive_on_a_bare_non_auth_url():
    """TD-0052 stays closed AND D-2 applies: without a validated pattern a non-auth URL
    still proves nothing (an app shell can paint before the token check bounces). But it
    is no longer short-circuited to ``INVALID_POLICY`` before a browser — it probes,
    settles unmatched (``success_matcher`` is ``None``) and caps out. With the differential
    NOT armed on this bare probe, the outcome is the honest ``unknown/SETTLE_CAP_EXHAUSTED``
    — never a weak "alive"."""
    outcome, _ = await _run([Phase(0, "https://portal.example.com/reports")],
                            target="https://portal.example.com/", pattern=None)
    assert (outcome.status, outcome.reason) == (
        ProbeStatus.UNKNOWN, ProbeReason.SETTLE_CAP_EXHAUSTED,
    )
