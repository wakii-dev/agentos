"""Differential liveness fallback (tier 4) — auth-delta as the oracle.

Harness component: **Validation**. When the pattern probe (tier 3) caps out, the session
settled on a non-auth page that simply did not match ``success_pattern`` (a page that
bounced to login would already be ``dead``). We reuse that session-side result and open
the SAME target ONCE more with a CLEAN context. The verdict comes from the CONTRAST:

    anonymous bounced to auth  +  session did NOT  →  the cookies opened a gated door
    → ALIVE

This makes an authenticated root (no distinctive URL, e.g. an app root that stays on
``/``) provable without any curated pattern, and it NEVER fails open: a public/ungated
target or any indeterminate side is a blocking ``unknown``.

Split out of ``session_probe`` so that module stays inside the maintainability budget and
the tier-4 concern owns its own file (mirrors ``session_probe_settle`` / ``_urls`` /
``_policy`` / ``_metrics``). The three page/context helpers it reuses
(``_open_page`` / ``_settle`` / ``_close_context``) live in ``session_probe`` and are
imported lazily at call time to avoid an import cycle (``session_probe`` imports this
module at load to re-export :func:`differential_verdict`).
"""
from __future__ import annotations

import logging
import time
from typing import Any

from .session_probe_logging import safe_log_url
from .session_probe_metrics import observe_latency, record_error
from .session_probe_policy import (
    NAVIGATION_TIMEOUT_MS,
    POOL_ACQUIRE_TIMEOUT_MS,
    SETTLE_MIN_MS,
    ProbeBudget,
    ProbeClock,
)
from .session_probe_settle import SettleMachine
from .session_probe_types import (
    EvidenceKind,
    ProbeOutcome,
    ProbeReason,
    TargetSource,
    make_outcome,
)
from .session_probe_urls import is_auth_context, is_idp_login, is_login_redirect

logger = logging.getLogger("agentops.runtime.session_probe")

#: Least remaining outer budget that can still produce a usable anonymous side: a pool
#: acquisition plus the settle floor before the machine may emit any verdict at all.
#: Below this the differential can only ever come back ``indeterminate``, so the caller
#: keeps its honest cap-exhausted verdict instead of paying for a doomed navigation.
_MIN_DIFFERENTIAL_MS = POOL_ACQUIRE_TIMEOUT_MS + SETTLE_MIN_MS

#: Freshness window for a cached differential auth-gate (R-10 / D-5). A target's
#: "does it gate anonymous visitors?" answer changes rarely, so caching it for two weeks
#: skips the second (anonymous) browser on most re-probes while still self-healing: past
#: the TTL the cache is ignored and a live differential re-measures + refreshes it. A
#: module constant, NOT an env read — the verdict must not become environment-dependent.
OBSERVED_AUTH_GATE_TTL_S = 14 * 24 * 3600

#: Anonymous sides that are cacheable — ``indeterminate`` is never remembered (a cache
#: miss re-runs the live differential, which beats a cached non-answer).
_CACHEABLE_SIDES = ("auth", "non_auth")


class AuthGateCache:
    """Per-session cache of the differential's anonymous auth-gate side (R-10 / D-5).

    Grounds tier 4 in a fact already measured about THIS session instead of re-opening a
    second anonymous browser every probe. It is a **Context** helper, NOT a decision
    branch: ``differential_verdict`` is unchanged and still the sole arbiter — the cache
    only supplies one of its two inputs when that input is still fresh.

    Built from the session's persisted ``observed_auth_gate`` (+ ``_at``) plus a handle to
    the vault so a freshly-measured side can be written back. All timing here is
    WALL-CLOCK (``observed_auth_gate_at`` is a wall-clock epoch), never the monotonic probe
    clock — the caller passes ``time.time()`` to :meth:`fresh_side`.
    """

    __slots__ = ("_observed_at", "_side", "_target", "_tenant_id", "_key", "_vault")

    def __init__(
        self,
        vault: Any,
        key: str,
        *,
        tenant_id: str | None,
        observed_auth_gate: str | None,
        observed_auth_gate_at: float | None,
        observed_auth_gate_target: str | None = None,
    ) -> None:
        self._vault = vault
        self._key = key
        self._tenant_id = tenant_id
        self._side = observed_auth_gate
        self._observed_at = observed_auth_gate_at
        self._target = observed_auth_gate_target

    def fresh_side(self, now: float, current_target: str | None) -> str | None:
        """The cached anonymous side if it is cacheable, was measured on the SAME target,
        and is still inside the TTL — else ``None`` (miss/stale/target-changed → the caller
        runs the live differential). ``now`` is a wall-clock epoch (``time.time()``),
        matching ``observed_auth_gate_at``.

        ``current_target`` is the effective target being probed NOW. The cached side is a
        property of a SPECIFIC URL, so reusing it for a DIFFERENT target is unsound: a gate
        observed on URL A says nothing about a (possibly public) URL B, and would otherwise
        type B ALIVE without opening an anonymous context. Bind the cache to its target;
        any mismatch — including a legacy ``NULL`` target — is a miss."""
        if self._side not in _CACHEABLE_SIDES or self._observed_at is None:
            return None
        if self._target is None or self._target != current_target:
            return None
        if now - self._observed_at >= OBSERVED_AUTH_GATE_TTL_S:
            return None
        return self._side

    def remember(self, side: str, target: str | None) -> None:
        """Write-back a freshly-measured anonymous side + the target it was measured on, so
        a later probe reuses it ONLY for the same target. Best-effort + idempotent
        (delegated to ``vault.record_auth_gate``, which never raises and only touches the
        ``observed_*`` columns — never user/catalog policy). Non-cacheable sides are
        ignored so ``indeterminate`` is never persisted."""
        if side not in _CACHEABLE_SIDES or self._vault is None:
            return
        self._vault.record_auth_gate(self._key, side, target, tenant_id=self._tenant_id)


def differential_verdict(session_side: str, anon_side: str) -> tuple[ProbeReason, EvidenceKind]:
    """Pure decision: (session_side, anon_side) auth classification → (reason, evidence).

    Each side is one of ``"auth"`` / ``"non_auth"`` / ``"indeterminate"``. The only path
    to ALIVE is a real CONTRAST — anonymous gated, session not — so a public/ungated
    target (anon ``non_auth``) or any indeterminate side is a blocking ``unknown``,
    never a silent ``alive``.
    """
    if anon_side == "indeterminate" or session_side == "indeterminate":
        # Could not establish one side → infrastructure-class unknown (blocking, retryable).
        return ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA
    if anon_side == "auth" and session_side == "non_auth":
        return ProbeReason.VERIFIED, EvidenceKind.AUTH_DELTA          # ALIVE
    if anon_side == "auth" and session_side == "auth":
        # The gate rejects the session too (or the session is stuck in the auth flow).
        return ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_URL       # DEAD
    # anon_side == "non_auth": the target is reachable without login, so URL/redirect
    # signal alone cannot distinguish alive from dead (R-10).
    return ProbeReason.NOT_AUTH_GATED, EvidenceKind.NONE              # UNKNOWN


async def _anonymous_auth_outcome(
    browser: Any, target_url: str, *, session_key: str, clock: ProbeClock, budget: ProbeBudget
) -> tuple[str, str | None]:
    """Open ``target_url`` in a CLEAN (no storage_state) context and classify whether the
    settled page is inside the auth flow. Returns ``(side, last_url)`` where ``side`` is
    ``"auth"`` / ``"non_auth"`` / ``"indeterminate"``.

    Runs under the CALLER'S budget — the same ``PROBE_OUTER_TIMEOUT_MS`` deadline the
    session side was charged to — reuses the ONE settle policy and machine, and does NOT
    retry; an infra failure is typed ``indeterminate`` so the caller degrades to a
    blocking unknown. The context is always closed, and the total time of this extra
    navigation is emitted as a ``differential`` latency sample.

    Sharing the budget (rather than minting a fresh one) is load-bearing, not tidiness:
    the outer deadline is the ONLY ceiling on one probe, ``probe_session_outcomes``
    iterates keys SEQUENTIALLY, and the FKE load balancer in front of the ingress cuts at
    ~50 s (``docs/devops-deployment/ci-analyze-50s-lb-timeout-handoff.md`` — a measured
    incident, not a theoretical one). A second independent 25 s budget would let a
    two-session gate exceed that cliff and return an opaque 499 in place of the clean 409
    this tier exists to avoid.
    """
    # Imported lazily to avoid a cycle: session_probe imports this module at load time.
    from .session_probe import _close_context, _open_page, _settle

    started_ms = clock.now_ms()
    machine = SettleMachine(
        target_is_auth_shape=is_idp_login(target_url) or is_login_redirect(target_url),
        success_matcher=None,  # anonymous can never be "alive by pattern"
    )
    ctx = None
    try:
        # storage_state=None → a genuinely clean context: no cookie, no origin token (R-7).
        ctx, page = await _open_page(browser, None, budget=budget)
        await budget.wait_for(
            page.goto(
                target_url,
                wait_until="domcontentloaded",
                timeout=max(1, budget.phase_ms(NAVIGATION_TIMEOUT_MS)),
            ),
            phase_limit_ms=NAVIGATION_TIMEOUT_MS,
        )
        verdict, _settle_ms, last_url = await _settle(
            page, machine=machine, clock=clock, budget=budget
        )
        if verdict is None:
            return "indeterminate", last_url
        if verdict.reason is ProbeReason.AUTH_REQUIRED:
            return "auth", last_url
        # Cap-exhausted with no pattern matcher → classify by the settled URL shape.
        return ("auth" if is_auth_context(last_url) else "non_auth"), last_url
    except Exception as exc:  # noqa: BLE001 - typed as indeterminate, never fail-open
        logger.warning(
            "session probe: %s anonymous differential open failed (exception_type=%s)",
            session_key,
            type(exc).__name__,
        )
        record_error("differential", "anon_open")
        return "indeterminate", None
    finally:
        await _close_context(ctx, clock=clock)
        observe_latency("differential", (clock.now_ms() - started_ms) / 1000.0)


async def differential_from_cap(
    browser: Any,
    target_url: str,
    *,
    session_key: str,
    session_last_url: str | None,
    target_source: TargetSource,
    checked_at: str | None,
    clock: ProbeClock,
    budget: ProbeBudget,
    auth_gate_cache: AuthGateCache | None = None,
) -> ProbeOutcome | None:
    """Run the differential fallback from a cap-exhausted session-side result.

    Returns a typed :class:`ProbeOutcome`, or ``None`` if the differential itself could
    not run and the caller should keep the original cap-exhausted verdict. ``None`` is
    returned — rather than a guessed verdict — in the two cases below, because both make
    the auth-delta unreadable and an honest ``SETTLE_CAP_EXHAUSTED`` beats a wrong answer.

    ``auth_gate_cache`` (R-10 / D-5) grounds the ANONYMOUS side: when it holds a fresh
    observation, the second (anonymous) browser is skipped entirely and that cached side
    feeds the SAME :func:`differential_verdict`. On a miss/stale entry the anonymous side
    is measured live and, when definite (``auth``/``non_auth``), written back for next
    time. The verdict function is unchanged — the cache only supplies one of its inputs.
    """
    if is_idp_login(target_url) or is_login_redirect(target_url):
        # The probe TARGET is itself login-shaped (the common shape when a session carries
        # no target of its own and ``session_identity`` falls back to
        # ``portal_catalog.login_url`` — e.g. alepay's ``…/login``). "The session is still
        # on a login URL" then proves nothing: it started there. ``SettleMachine`` refuses
        # a URL-shaped kill for exactly this reason (``not self._target_is_auth_shape`` in
        # ``_dead_verdict``); reading the same URL as ``session_side="auth"`` here would
        # route around that guard and type a HEALTHY session as AUTH_REQUIRED — telling
        # the owner to re-login when nothing is wrong.
        logger.info(
            "session probe: %s differential skipped — the target is itself login-shaped, "
            "so 'still at login' is not evidence of death (%r)",
            session_key, safe_log_url(target_url),
        )
        return None
    if budget.remaining_ms < _MIN_DIFFERENTIAL_MS:
        # Not enough of the shared outer deadline left to reach even the settle floor:
        # the anonymous side could only come back ``indeterminate``, which would downgrade
        # an honest cap-exhausted verdict into an infra-flavoured one for no information.
        logger.info(
            "session probe: %s differential skipped — only %d ms of the outer budget left "
            "(need %d)", session_key, budget.remaining_ms, _MIN_DIFFERENTIAL_MS,
        )
        return None
    if session_last_url is None:
        session_side = "indeterminate"
    else:
        session_side = "auth" if is_auth_context(session_last_url) else "non_auth"
    # R-10 / D-5: freshness is a WALL-CLOCK comparison (observed_auth_gate_at is a
    # wall-clock epoch), so use time.time() here — NOT the monotonic probe clock.
    cached_side = (
        auth_gate_cache.fresh_side(time.time(), target_url) if auth_gate_cache else None
    )
    if cached_side is not None:
        # Cache hit: reuse the previously-observed anonymous side; do NOT open a second
        # (anonymous) context. Same decision function, one browser saved.
        anon_side, anon_last_url = cached_side, None
        logger.info(
            "session probe: %s differential reused cached auth-gate (anon_side=%s) — "
            "skipped the anonymous context",
            session_key, cached_side,
        )
    else:
        anon_side, anon_last_url = await _anonymous_auth_outcome(
            browser, target_url, session_key=session_key, clock=clock, budget=budget
        )
        # Write-back the freshly-measured side when it is definite, so the next probe of
        # this session can skip the anonymous context. ``indeterminate`` is never cached.
        if auth_gate_cache is not None and anon_side in _CACHEABLE_SIDES:
            auth_gate_cache.remember(anon_side, target_url)
    reason, evidence = differential_verdict(session_side, anon_side)
    logger.info(
        "session probe: %s differential → %s/%s (session_side=%s last=%r · "
        "anon_side=%s last=%r · cached=%s)",
        session_key, reason.value, evidence.value,
        session_side, safe_log_url(session_last_url), anon_side, safe_log_url(anon_last_url),
        cached_side is not None,
    )
    return make_outcome(
        session_key,
        reason=reason,
        target_source=target_source,
        evidence_kind=evidence,
        checked_at=checked_at,
    )


__all__ = [
    "OBSERVED_AUTH_GATE_TTL_S",
    "AuthGateCache",
    "differential_from_cap",
    "differential_verdict",
]
