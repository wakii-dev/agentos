"""Browser session probe — "is this portal session still logged in?" as a typed verdict.

Harness component: **Validation** (layer 3 of the liveness stack). ``expires_at`` only
says when a token *claims* to expire; a portal can invalidate a session server-side
earlier and a cookie-only session may carry no expiry at all. The only ground truth is
to OPEN the portal with the captured state and classify what comes back.

What this module owns
---------------------
* :func:`probe_session_outcome` — the ONE browser-derived producer. It returns a typed
  :class:`~services.runtime.session_probe_types.ProbeOutcome`, never a boolean: the old
  ``probe_session_alive`` collapsed "verified alive", "probe unavailable" and "cap
  exhausted" into ``True``, so a run dispatched into a logged-out portal whenever the
  probe merely failed. Absence of evidence is now its own status (``unknown``) and
  blocks like ``dead``. A validated ``success_pattern`` is a FAST-PATH, not a
  pre-requisite (D-1/D-2): a pattern-null session is admitted to the browser probe and,
  when it settles without a pattern verdict, the differential fallback (tier 4) decides
  liveness by the portal's own auth-gate — so nothing is blocked before the browser just
  for lacking a curated pattern.
* the DOM signal :func:`has_password_prompt` (portal-agnostic login-form evidence).

What it deliberately does NOT own
---------------------------------
* the numbers → ``session_probe_policy`` (one monotonic policy, no env reads);
* the decision → ``session_probe_settle`` (pure, ordered, fake-clock tested);
* URL shapes → ``session_probe_urls`` (re-exported here for the replay engine);
* pool acquisition, metadata gating and the status write-back → ``session_outcome``.

Timing contract enforced here
-----------------------------
The outer budget is created BEFORE context creation and every await is bounded by
``min(phase_limit, remaining_outer)``. Settle time starts when ``goto(wait_until=
"domcontentloaded")`` returns; samples run at t=0 and every 250 ms; the sample at the
10000 ms cap is the final ordered evaluation. Any phase or outer failure is typed
``unknown`` — the probe fails *loud and blocking* instead of fail-open alive, because a
false "alive" is the expensive error (a run dies deep inside recording replay on a login
page) while a false "unknown" merely asks the owner to retry.

History: 2026-07-21 a fixed 1.5 s wait mistook an OIDC callback for a login bounce;
2026-07-22 the IdP-login branch still concluded at t=0/t=250 ms, so live SPAs seeded at
``/login`` were flipped to ``expired``. Both defects were about *time*, which is why the
floor/cadence/cap now live in one numeric policy instead of per-branch constants.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .session_probe_logging import safe_log_url
from .session_probe_metrics import observe_latency, record_error
from .session_probe_policy import (
    NAVIGATION_TIMEOUT_MS,
    POOL_ACQUIRE_TIMEOUT_MS,
    SETTLE_CAP_MS,
    SETTLE_POLL_MS,
    MonotonicProbeClock,
    ProbeBudget,
    ProbeClock,
    compile_success_pattern,
    is_navigable_target,
    matches_success_pattern,
)
from .session_probe_settle import SettleMachine, SettleSample, SettleVerdict
from .session_probe_types import (
    EvidenceKind,
    ProbeOutcome,
    ProbeReason,
    TargetSource,
    make_outcome,
)
from .session_probe_urls import is_auth_context, is_idp_login, is_login_redirect

# Tier-4 fallback lives in its own module (keeps this one within the size budget);
# ``differential_verdict`` is re-exported so existing importers/tests are unaffected.
from .session_probe_differential import differential_from_cap, differential_verdict

logger = logging.getLogger("agentops.runtime.session_probe")

# Cleanup must never hang the probe; it is inside the outer budget, so it gets a small
# fixed bound of its own even when the budget is already exhausted.
_CLEANUP_TIMEOUT_MS = 2_000


async def has_password_prompt(page: Any) -> bool:
    """DOM signal: does the current page carry an ``<input type="password">``?

    The strongest portal-agnostic "this is a login prompt" evidence available without
    knowing the portal (covers Azure AD B2C, custom SSO, i18n paths, an IdP prompt
    rendered inline at ``/connect/authorize``). ``count() > 0`` rather than
    ``is_visible`` so a form the SPA briefly hides still counts. A locator error yields
    ``False``: the sample then carries no DOM evidence and the URL rules decide — it
    never invents evidence in either direction.
    """
    try:
        return await page.locator('input[type="password"]').count() > 0
    except Exception as exc:  # noqa: BLE001 - one DOM read; typed as "no evidence"
        logger.debug(
            "password-prompt DOM read failed (exception_type=%s)", type(exc).__name__
        )
        record_error("settle", "dom_read")
        return False


def _is_timeout(exc: BaseException) -> bool:
    """True for a timeout from any layer. Playwright's ``TimeoutError`` does NOT derive
    from the builtin one, so it is matched by type name + module (keeps this module
    importable in browser-free environments)."""
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    return type(exc).__name__ == "TimeoutError" and "playwright" in (type(exc).__module__ or "")


def _classify_exception(exc: BaseException, *, phase: str) -> ProbeReason:
    """Map a phase failure to its closed ``unknown`` reason. Never returns a
    dead/alive reason: an infrastructure failure is not evidence about the session."""
    if phase == "acquire":
        # Pool/context unavailable — or slower than the acquisition budget. Either way
        # the probe never ran, so the honest reason is "probe unavailable".
        return ProbeReason.PROBE_UNAVAILABLE
    if _is_timeout(exc):
        return ProbeReason.TIMEOUT
    if phase == "navigate":
        return ProbeReason.NAVIGATION_ERROR
    return ProbeReason.PROBE_UNAVAILABLE


def _infra_outcome(
    session_key: str,
    reason: ProbeReason,
    target_source: TargetSource,
    checked_at: str | None,
) -> ProbeOutcome:
    return make_outcome(
        session_key,
        reason=reason,
        target_source=target_source,
        evidence_kind=EvidenceKind.INFRA,
        checked_at=checked_at,
    )


async def _sample(page: Any, t_ms: int) -> SettleSample:
    url = page.url
    in_auth = is_auth_context(url)
    # The DOM read only matters inside the auth flow (a settled app page may carry a
    # hidden password-change form; reading it there would be wasted work and could only
    # produce a false kill).
    has_password = await has_password_prompt(page) if in_auth else False
    return SettleSample(t_ms=t_ms, url=url, has_password=has_password)


async def _settle(
    page: Any,
    *,
    machine: SettleMachine,
    clock: ProbeClock,
    budget: ProbeBudget,
) -> tuple[SettleVerdict | None, int, str | None]:
    """Run the sample loop. Returns ``(verdict, elapsed_ms, last_url)``; ``verdict is
    None`` means the OUTER budget ran out before the settle cap (the caller types that as
    ``unknown``/``TIMEOUT``).

    ``last_url`` is the URL of the FINAL sample evaluated. It is diagnostic only — no
    verdict is derived from it here — and exists because a cap-exhausted probe is
    otherwise unactionable: the operator sees "unknown after 10 000 ms" with no way to
    learn WHICH page the browser was sitting on, which is the one fact that says whether
    the portal is slow (retry) or the success pattern simply never matches the page a
    logged-in user lands on (curate the catalog). Measured 2026-07-28 on CI: every live
    ``report_frt`` session capped out because the catalog pattern
    ``signin-oidc|/home|dashboard`` matches only the transient OIDC callback, which an
    already-authenticated navigation skips entirely."""
    settle_start = clock.now_ms()
    last_url: str | None = None
    while True:
        t_ms = clock.now_ms() - settle_start
        sample = await _sample(page, t_ms)
        last_url = sample.url
        if t_ms >= SETTLE_CAP_MS:
            return machine.final(sample), t_ms, last_url
        verdict = machine.observe(sample)
        if verdict is not None:
            return verdict, t_ms, last_url
        if budget.exhausted:
            return None, t_ms, last_url
        # Sleep the poll cadence, clipped so we neither overshoot the cap sample nor
        # the outer deadline: min(poll, cap_remaining, outer_remaining).
        cap_remaining = SETTLE_CAP_MS - t_ms
        await clock.sleep_ms(min(SETTLE_POLL_MS, cap_remaining, budget.remaining_ms))


async def probe_session_outcome(
    storage_state: dict | None,
    target_url: str | None,
    *,
    browser: Any,
    session_key: str,
    success_pattern: str | None = None,
    target_source: TargetSource = TargetSource.NONE,
    clock: ProbeClock | None = None,
    budget: ProbeBudget | None = None,
    checked_at: str | None = None,
    enable_differential: bool = False,
    auth_gate_cache: Any = None,
) -> ProbeOutcome:
    """Open ``target_url`` with ``storage_state`` and classify the session.

    ``browser`` is an already-acquired Playwright Browser (pool or in-process); the
    caller owns its lifecycle and we only create/close a throwaway context. Pass the
    ``budget`` the caller started BEFORE acquiring the browser so acquisition time is
    charged to the same 25 s deadline; when omitted the budget starts here — still
    before context creation.

    Returns a fully-typed outcome. It is ``alive`` in exactly two ways: a validated
    success pattern matched a non-auth URL inside the decision window (fast-path), OR —
    when there is no pattern — the differential fallback (tier 4) observed a real
    auth-delta (anonymous gated, this session not). A first app shell, a bare non-auth
    URL with no pattern and no auth-delta, an unreachable target, a phase failure and an
    exhausted cap are all ``dead``/``unknown``, never ``alive``.
    """
    clock = clock or MonotonicProbeClock()
    budget = budget or ProbeBudget(clock)
    probe_started_ms = clock.now_ms()

    if not is_navigable_target(target_url):
        # Nothing to probe: no target identity persisted (legacy row) or not navigable.
        logger.info("session probe: %s has no navigable target → unprobeable", session_key)
        return make_outcome(
            session_key,
            reason=ProbeReason.UNPROBEABLE,
            target_source=target_source,
            evidence_kind=EvidenceKind.NONE,
            checked_at=checked_at,
        )
    if budget.exhausted:
        record_error("outer", "budget_exhausted")
        return _infra_outcome(session_key, ProbeReason.TIMEOUT, target_source, checked_at)

    # D-2: a missing/uncompilable pattern is NO LONGER an early INVALID_POLICY block. The
    # pattern is a fast-path, not a hard pre-requisite — so pass ``success_matcher=None``
    # (the machine can then never conclude "alive by pattern", but still detects a login
    # bounce → DEAD, and otherwise caps out → the differential fallback decides by the
    # portal's own auth-gate). A compilable pattern keeps the fast-path matcher.
    has_pattern = compile_success_pattern(success_pattern) is not None
    machine = SettleMachine(
        # "Still at login" is tautological when the resolved target IS login-shaped, so
        # only the DOM signal may kill such a target (mirrors the replay-engine guard).
        target_is_auth_shape=is_idp_login(target_url) or is_login_redirect(target_url),
        success_matcher=(
            (lambda url: matches_success_pattern(url, success_pattern))
            if has_pattern
            else None
        ),
    )
    ctx = None
    try:
        ctx, page = await _open_page(browser, storage_state, budget=budget)
        nav_started_ms = clock.now_ms()
        await budget.wait_for(
            page.goto(
                target_url,
                wait_until="domcontentloaded",
                # Playwright treats timeout=0 as "no timeout", so never pass <= 0; the
                # hard bound is the surrounding budget.wait_for anyway.
                timeout=max(1, budget.phase_ms(NAVIGATION_TIMEOUT_MS)),
            ),
            phase_limit_ms=NAVIGATION_TIMEOUT_MS,
        )
        observe_latency("navigate", (clock.now_ms() - nav_started_ms) / 1000.0)
        # ``domcontentloaded`` has returned → settle time starts NOW.
        verdict, settle_ms, last_url = await _settle(
            page, machine=machine, clock=clock, budget=budget
        )
        observe_latency("settle", settle_ms / 1000.0)
        if verdict is None:
            logger.warning(
                "session probe: %s outer budget exhausted after %d ms of settle",
                session_key, settle_ms,
            )
            record_error("outer", "budget_exhausted")
            return _infra_outcome(session_key, ProbeReason.TIMEOUT, target_source, checked_at)
        logger.info(
            "session probe: %s → %s/%s (%s) after %d ms",
            session_key, *_verdict_log_fields(verdict), settle_ms,
        )
        if verdict.reason is ProbeReason.SETTLE_CAP_EXHAUSTED:
            # The ONE actionable fact for a cap-exhausted probe. With a configured
            # pattern, the final URL helps an operator curate a mismatch. With no pattern,
            # reaching the cap is the expected route into the differential oracle and is
            # not a configuration error — do not flood logs with a false warning.
            if has_pattern:
                logger.warning(
                    "session probe: %s could not classify the settled page — "
                    "the configured success pattern did not match "
                    "(pattern_configured=true). Final URL was %r. If that URL is "
                    "the page a logged-in user should see, curate portal_catalog so the "
                    "pattern matches it. This is NOT a browser-pool fault; the page loaded.",
                    session_key, safe_log_url(last_url),
                )
            else:
                logger.info(
                    "session probe: %s has no success_pattern; settled at %r and will use "
                    "the differential auth-gate oracle",
                    session_key, safe_log_url(last_url),
                )
            if enable_differential:
                # Differential fallback (tier 4): the pattern could not describe the
                # logged-in page (e.g. an authenticated root with no distinctive URL).
                # Reuse this session-side settle result and open ONE anonymous context to
                # compare — the portal's own auth-gate becomes the oracle, so no curated
                # pattern is needed. Never fail-open: a non-gated target stays unknown.
                diff = await differential_from_cap(
                    browser, target_url,
                    session_key=session_key,
                    session_last_url=last_url,
                    target_source=target_source,
                    checked_at=checked_at,
                    clock=clock,
                    # The SAME outer budget the session side was charged to: one probe
                    # keeps ONE deadline, so tier 4 cannot double a gate's worst-case
                    # latency past the ~50 s load-balancer cut.
                    budget=budget,
                    # R-10 / D-5: reuse a fresh cached auth-gate to skip the anon context.
                    auth_gate_cache=auth_gate_cache,
                )
                if diff is not None:
                    return diff
        return make_outcome(
            session_key,
            reason=verdict.reason,
            target_source=target_source,
            evidence_kind=verdict.evidence_kind,
            checked_at=checked_at,
        )
    except Exception as exc:  # noqa: BLE001 - fail-SAFE: classified, logged, blocking
        # Every phase failure is TYPED (never swallowed into "alive"): the outcome is a
        # blocking ``unknown`` carrying the closed reason for the phase that failed.
        phase = getattr(exc, "_agentops_probe_phase", "navigate")
        reason = _classify_exception(exc, phase=phase)
        logger.warning(
            "session probe: %s failed in %s phase → %s (exception_type=%s)",
            session_key,
            phase,
            reason,
            type(exc).__name__,
        )
        record_error(phase, reason.value.lower())
        return _infra_outcome(session_key, reason, target_source, checked_at)
    finally:
        await _close_context(ctx, clock=clock)
        observe_latency("probe", (clock.now_ms() - probe_started_ms) / 1000.0)


async def _open_page(browser: Any, storage_state: dict | None, *, budget: ProbeBudget):
    """Create the throwaway context + page under the pool/context phase bound."""
    kw: dict[str, Any] = {"viewport": {"width": 1280, "height": 720}}
    if storage_state and (storage_state.get("cookies") or storage_state.get("origins")):
        kw["storage_state"] = storage_state
    from services.runtime.browser_context_opts import apply_tls_opts

    try:
        ctx = await budget.wait_for(
            browser.new_context(**apply_tls_opts(kw)), phase_limit_ms=POOL_ACQUIRE_TIMEOUT_MS
        )
        page = await budget.wait_for(ctx.new_page(), phase_limit_ms=POOL_ACQUIRE_TIMEOUT_MS)
    except BaseException as exc:
        # Tag the phase so the caller's classifier reports ``PROBE_UNAVAILABLE``
        # (context/pool) rather than ``NAVIGATION_ERROR``.
        try:
            exc._agentops_probe_phase = "acquire"  # type: ignore[attr-defined]
        except AttributeError:  # pragma: no cover - exotic exception types
            pass
        raise
    return ctx, page


async def _close_context(ctx: Any, *, clock: ProbeClock) -> None:
    """Best-effort bounded cleanup. A close failure is observable but never changes the
    verdict (the verdict was already decided from evidence)."""
    if ctx is None:
        return
    try:
        await clock.wait_for(ctx.close(), timeout_ms=_CLEANUP_TIMEOUT_MS)
    except Exception as exc:  # noqa: BLE001 - cleanup only; verdict already resolved
        logger.debug(
            "probe context close failed (exception_type=%s)", type(exc).__name__
        )
        record_error("cleanup", "close_failed")


def _verdict_log_fields(verdict: SettleVerdict) -> tuple[str, str, str]:
    status = "alive" if verdict.reason is ProbeReason.VERIFIED else (
        "dead" if verdict.reason is ProbeReason.AUTH_REQUIRED else "unknown"
    )
    return status, verdict.reason.value, verdict.evidence_kind.value


def replay_bounce_outcome(
    session_key: str,
    *,
    target_url: str | None,
    landed_url: str | None,
    target_source: TargetSource = TargetSource.NONE,
) -> ProbeOutcome | None:
    """Typed, KEYED verdict for a mid-replay login bounce — or ``None`` when the landing
    is not one.

    The worker (recording replay) reaches the same question the probe answers — "is this
    login still valid?" — from a different vantage point: it navigated to an APP url and
    the portal answered with a login page. Before package 2B it classified that inline and
    reported an untyped string, so the worker's vocabulary could drift from the probe's.
    This is the ONE classifier for that signal: same auth-url definition
    (``session_probe_urls``), same closed enums (``dead`` / ``AUTH_REQUIRED`` /
    ``auth_url``) as :func:`probe_session_outcome`.

    Precise by construction: it fires only when the navigation TARGET was not itself an
    auth url, so replaying a recorded login-phase navigation is never a false hit.
    """
    if not target_url or not landed_url:
        return None
    if is_login_redirect(target_url) or not is_login_redirect(landed_url):
        return None
    return make_outcome(
        session_key or "unknown",
        reason=ProbeReason.AUTH_REQUIRED,
        target_source=target_source,
        evidence_kind=EvidenceKind.AUTH_URL,
    )


__all__ = [
    "differential_verdict",
    "has_password_prompt",
    "is_auth_context",
    "is_idp_login",
    "is_login_redirect",
    "probe_session_outcome",
    "replay_bounce_outcome",
]
