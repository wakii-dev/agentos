"""The keyed session-liveness producer — ``session_key → ProbeOutcome``.

Harness component: **Validation** (+ **AgentOS** for the metrics/status write-back).
This is the ONE place a caller asks "can this login session be used right now?"; the
probe route, the run gate, the interactive/scheduled/trial gates and the workers all
resolve through it, so no consumer can invent its own liveness rule.

Composition, in order, per key:

1. **Metadata gate** (no browser, cheapest): a revoked row is ``dead/REVOKED``, an
   elapsed ``expires_at`` is ``dead/EXPIRED``, a missing row or a never-captured row is
   ``unknown/UNPROBEABLE``. Metadata can only *convict*, never acquit — a row whose TTL
   still looks fine is inconclusive, because the portal can invalidate server-side long
   before the token claims to expire.
2. **Persisted policy check**: without a navigable server-resolved target the outcome is
   deterministically ``unknown/UNPROBEABLE``. A missing/uncompilable success pattern is
   NO LONGER a policy-tier block — the pattern is a fast-path optimisation, not a hard
   pre-requisite: a navigable target with no pattern flows on to the browser probe, where
   the differential (tier 4) decides by the portal's own auth-gate. Only a non-navigable
   target still convicts here.
3. **Browser probe** (``session_probe.probe_session_outcome``) under the ONE monotonic
   policy. The outer 25 s budget is created HERE, before pool acquisition, so
   acquisition, navigation, settle and cleanup all draw from the same deadline.
4. **Status write-back**: a ``dead`` verdict marks the row ``expired`` so the metadata
   badge converges with portal truth, and an ``alive`` verdict stamps its proof. Both
   writes are conditional on the credential generation read at probe start, so an old
   verdict cannot mutate a replacement credential. An ``unknown`` NEVER writes status —
   the harness does not degrade state on its own uncertainty.

Nothing here maps absence to alive: every non-``alive`` outcome blocks its caller.
"""
from __future__ import annotations

from services.runtime._engine_stub import _EngineRemoved
from services.runtime._engine_stub import EngineRemovedClass

import logging
import time
from typing import Any

from .log_redaction import redacted_cause
from playwright.async_api import async_playwright

observe_latency = _EngineRemoved('observe_latency')
record_error = _EngineRemoved('record_error')
record_outcome = _EngineRemoved('record_outcome')
POOL_ACQUIRE_TIMEOUT_MS = EngineRemovedClass
MonotonicProbeClock = EngineRemovedClass
ProbeBudget = EngineRemovedClass
ProbeClock = EngineRemovedClass
is_navigable_target = _EngineRemoved('is_navigable_target')
EvidenceKind = EngineRemovedClass
ProbeOutcome = EngineRemovedClass
ProbeReason = EngineRemovedClass
ProbeStatus = EngineRemovedClass
TargetSource = EngineRemovedClass
iso_now = _EngineRemoved('iso_now')
make_outcome = _EngineRemoved('make_outcome')

logger = logging.getLogger("agentos.runtime.session_outcome")

_CAPTURED_STATUS = "captured"


def _target_source_of(raw: str | None) -> TargetSource:
    """Persisted ``sessions.target_source`` → closed enum. A legacy ``NULL``/unknown
    value becomes the closed ``none`` sentinel — deterministic, never a guess."""
    if not raw:
        return TargetSource.NONE
    try:
        return TargetSource(raw)
    except ValueError:
        logger.warning("session row carries unknown target_source %r → none", raw)
        return TargetSource.NONE


def metadata_outcome(
    ctx: Any,
    *,
    session_key: str,
    checked_at: str | None = None,
    now: float | None = None,
) -> ProbeOutcome | None:
    """Verdict derivable from metadata alone, or ``None`` when metadata is inconclusive.

    ``ctx`` is a :class:`~services.runtime.session_vault_probe.ProbeContext` (or ``None``
    for a missing row).
    """
    target_source = _target_source_of(getattr(ctx, "target_source", None))
    if ctx is None:
        # Absent list row — the required session does not exist in this tenant scope.
        return make_outcome(
            session_key,
            reason=ProbeReason.UNPROBEABLE,
            target_source=TargetSource.NONE,
            evidence_kind=EvidenceKind.NONE,
            checked_at=checked_at,
        )
    if ctx.revoked:
        return make_outcome(
            session_key,
            reason=ProbeReason.REVOKED,
            target_source=target_source,
            evidence_kind=EvidenceKind.METADATA,
            checked_at=checked_at,
        )
    moment = time.time() if now is None else now
    if ctx.expires_at is not None and moment > ctx.expires_at:
        return make_outcome(
            session_key,
            reason=ProbeReason.EXPIRED,
            target_source=target_source,
            evidence_kind=EvidenceKind.METADATA,
            checked_at=checked_at,
        )
    if (ctx.status or "") != _CAPTURED_STATUS or not ctx.blob_decoded:
        # Never captured (or the stored blob cannot be decoded) → there is nothing to
        # probe. Not "dead": the owner has to capture/re-capture, not re-login a
        # session that never existed.
        return make_outcome(
            session_key,
            reason=ProbeReason.UNPROBEABLE,
            target_source=target_source,
            evidence_kind=EvidenceKind.METADATA,
            checked_at=checked_at,
        )
    return None  # inconclusive → the browser probe is authoritative


def policy_outcome(
    ctx: Any, *, session_key: str, checked_at: str | None = None
) -> ProbeOutcome | None:
    """Verdict forced by a non-navigable probe target, else ``None``.

    A missing/uncompilable ``success_pattern`` is deliberately NOT a block here
    (D-1): the pattern is a fast-path, not a hard pre-requisite. A navigable target
    with no pattern returns ``None`` so it flows on to the browser probe, where the
    differential fallback (tier 4) decides by the portal's own auth-gate. Only a
    non-navigable target still convicts (``UNPROBEABLE``).

    NOTE: this function also drives ``policy_ready``/``policy_state`` in
    ``list_sessions`` — so after D-1 a pattern-null navigable row is ``None`` here,
    which the badge (D-4) renders as the neutral ``verifiable`` state, NOT green
    ``active``.
    """
    target_source = _target_source_of(getattr(ctx, "target_source", None))
    if not is_navigable_target(ctx.target_url):
        return make_outcome(
            session_key,
            reason=ProbeReason.UNPROBEABLE,
            target_source=target_source,
            evidence_kind=EvidenceKind.NONE,
            checked_at=checked_at,
        )
    return None


def _read_context(vault: Any, key: str, tenant_id: str | None):
    """Read the probe context, typing a vault/decrypt failure as unknown rather than
    letting it escape (a storage failure is not evidence about the session)."""
    try:
        return vault.probe_context(key, tenant_id=tenant_id), None
    except Exception as exc:  # noqa: BLE001 - classified below, never swallowed
        # TD-0149: DB/decrypt read — log the exception TYPE only (a psycopg error message
        # can embed the connection DSN); the typed PROBE_UNAVAILABLE outcome carries the verdict.
        logger.warning("probe_context failed for %s (exception_type=%s)", key, redacted_cause(exc))
        record_error("metadata", "context_read")
        return None, make_outcome(
            key,
            reason=ProbeReason.PROBE_UNAVAILABLE,
            target_source=TargetSource.NONE,
            evidence_kind=EvidenceKind.INFRA,
        )


async def probe_session_outcome_for_key(
    vault: Any,
    session_key: str,
    *,
    tenant_id: str | None = None,
    browser: Any = None,
    clock: ProbeClock | None = None,
    context: Any = None,
) -> ProbeOutcome:
    """Resolve ONE session key to a typed outcome (metadata → policy → browser).

    When ``browser`` is ``None`` a pooled browser is acquired INSIDE this key's outer
    budget (``min(POOL_ACQUIRE_TIMEOUT_MS, remaining_outer)``) and released afterwards,
    so acquisition, navigation, settle and cleanup all share the one 25 s deadline.
    """
    clock = clock or MonotonicProbeClock()
    budget = ProbeBudget(clock)  # outer budget starts BEFORE any pool/context work
    checked_at = iso_now()
    # TD-0076: reuse the context the batch pre-pass already read; default None reads here.
    if context is None:
        ctx, failure = _read_context(vault, session_key, tenant_id)
        if failure is not None:
            return _finish(vault, failure, tenant_id=tenant_id)
    else:
        ctx = context
    # Every durable verdict derived from this context must be conditional on the exact
    # credential generation read at probe start. Missing rows/tests carry ``None`` and
    # cannot produce a durable write; production rows are NOT NULL by migration.
    credential_generation = getattr(ctx, "credential_generation", None)
    decided = metadata_outcome(ctx, session_key=session_key, checked_at=checked_at)
    if decided is not None:
        return _finish(
            vault,
            decided,
            tenant_id=tenant_id,
            credential_generation=credential_generation,
        )
    decided = policy_outcome(ctx, session_key=session_key, checked_at=checked_at)
    if decided is not None:
        return _finish(
            vault,
            decided,
            tenant_id=tenant_id,
            credential_generation=credential_generation,
        )
    if credential_generation is None:
        # A browser verdict without a credential version cannot prove that the blob it
        # inspected is still the blob a run will consume. Treat the missing version as an
        # infrastructure refusal instead of allowing an old ALIVE result to authorize a
        # replacement credential. Production rows are NOT NULL by migration; reaching
        # this branch therefore signals an incomplete/corrupt context or a stale double.
        logger.warning(
            "session probe: %s has no credential_generation → refusing unversioned probe",
            session_key,
        )
        record_error("metadata", "credential_generation_missing")
        return _finish(
            vault,
            make_outcome(
                session_key,
                reason=ProbeReason.PROBE_UNAVAILABLE,
                target_source=_target_source_of(ctx.target_source),
                evidence_kind=EvidenceKind.INFRA,
                checked_at=checked_at,
            ),
            tenant_id=tenant_id,
        )
    own_browser = browser is None
    pw = None
    if own_browser:
        browser, pw, acquire_failure = await _acquire_browser(clock, budget=budget)
        if acquire_failure is not None:
            return _finish(
                vault,
                make_outcome(
                    session_key,
                    reason=acquire_failure,
                    target_source=_target_source_of(ctx.target_source),
                    evidence_kind=EvidenceKind.INFRA,
                    checked_at=checked_at,
                ),
                tenant_id=tenant_id,
                credential_generation=credential_generation,
            )
    probe_session_outcome = _EngineRemoved('probe_session_outcome')
    AuthGateCache = EngineRemovedClass

    # R-10 / D-5: ground tier 4 in this session's cached auth-gate. Built from the
    # persisted ``observed_*`` columns + a vault handle for write-back. On a fresh hit the
    # differential skips the anonymous browser; on a miss/stale entry it measures live and
    # remembers the result. The cache only supplies an input to ``differential_verdict`` —
    # it is never a decision branch, and it never touches user/catalog policy.
    auth_gate_cache = AuthGateCache(
        vault,
        session_key,
        tenant_id=tenant_id,
        observed_auth_gate=getattr(ctx, "observed_auth_gate", None),
        observed_auth_gate_at=getattr(ctx, "observed_auth_gate_at", None),
        observed_auth_gate_target=getattr(ctx, "observed_auth_gate_target", None),
    )
    try:
        outcome = await probe_session_outcome(
            ctx.storage_state,
            ctx.target_url,
            browser=browser,
            session_key=session_key,
            success_pattern=ctx.success_pattern,
            target_source=_target_source_of(ctx.target_source),
            clock=clock,
            budget=budget,
            checked_at=checked_at,
            # Tier 4: the producer is the ONE place the differential fallback is armed
            # (R-9). On SETTLE_CAP_EXHAUSTED the probe opens one anonymous context and
            # decides by the auth-delta instead of returning an unactionable unknown.
            enable_differential=True,
            auth_gate_cache=auth_gate_cache,
        )
    finally:
        if own_browser:
            await _release_browser(browser, pw)
    # Pass the credential generation observed at probe START. A re-capture during the
    # probe bumps it, so stale ALIVE and DEAD outcomes both become no-op write-backs.
    return _finish(
        vault, outcome, tenant_id=tenant_id,
        credential_generation=credential_generation,
    )


async def probe_session_outcomes(
    vault: Any,
    keys: Any,
    *,
    tenant_id: str | None = None,
    browser: Any = None,
    clock: ProbeClock | None = None,
) -> dict[str, ProbeOutcome]:
    """Resolve MANY keys to typed outcomes, reusing one browser for the batch.

    ``browser`` — reuse a caller-owned Playwright Browser when given; otherwise acquire
    one from the pool for the batch (and close it). A pool failure is typed
    ``unknown/PROBE_UNAVAILABLE`` per key: the run is blocked with an actionable retry
    rather than dispatched on an unverified session.

    Budget note: keys that metadata/policy already decide never touch a browser. For the
    rest, the batch acquires ONE browser bounded by ``POOL_ACQUIRE_TIMEOUT_MS`` and each
    key then runs under its OWN 25 s outer budget covering context creation, navigation,
    settle and cleanup. The single-key entry point (:func:`probe_session_outcome_for_key`
    with ``browser=None``) charges acquisition to that same per-key budget.
    """
    unique_keys = sorted({k for k in (keys or []) if k})
    if not unique_keys:
        return {}
    clock = clock or MonotonicProbeClock()
    outcomes: dict[str, ProbeOutcome] = {}
    # Keys that metadata/policy already decided need no browser at all — resolve them
    # first so a pool outage cannot mask a definite verdict.
    pending: list[tuple[str, Any]] = []
    for key in unique_keys:
        ctx, failure = _read_context(vault, key, tenant_id)
        if failure is not None:
            outcomes[key] = _finish(vault, failure, tenant_id=tenant_id)
            continue
        credential_generation = getattr(ctx, "credential_generation", None)
        decided = metadata_outcome(ctx, session_key=key) or policy_outcome(ctx, session_key=key)
        if decided is not None:
            outcomes[key] = _finish(
                vault, decided, tenant_id=tenant_id,
                credential_generation=credential_generation,
            )
        else:
            # TD-0076: reuse this read for the per-key probe (no 2nd probe_context).
            pending.append((key, ctx))
    if not pending:
        return outcomes
    own_browser = browser is None
    pw = None
    if own_browser:
        browser, pw, acquire_failure = await _acquire_browser(clock)
        if acquire_failure is not None:
            for key, _ctx in pending:
                outcomes[key] = _finish(
                    vault,
                    make_outcome(
                        key,
                        reason=ProbeReason.PROBE_UNAVAILABLE,
                        target_source=_target_source_of(_ctx.target_source),
                        evidence_kind=EvidenceKind.INFRA,
                    ),
                    tenant_id=tenant_id,
                )
            return outcomes
    try:
        for key, ctx in pending:
            outcomes[key] = await probe_session_outcome_for_key(
                vault, key, tenant_id=tenant_id, browser=browser, clock=clock, context=ctx
            )
    finally:
        if own_browser:
            await _release_browser(browser, pw)
    return outcomes


async def _acquire_browser(clock: ProbeClock, *, budget: ProbeBudget | None = None):
    """Acquire a pooled browser under ``min(POOL_ACQUIRE_TIMEOUT_MS, remaining_outer)``.

    Returns ``(browser, playwright, failure_reason)`` — ``failure_reason`` is set when the
    pool or playwright is unavailable, and the caller types that as
    ``unknown/PROBE_UNAVAILABLE``.
    """
    started_ms = clock.now_ms()
    timeout_ms = (
        budget.phase_ms(POOL_ACQUIRE_TIMEOUT_MS) if budget is not None else POOL_ACQUIRE_TIMEOUT_MS
    )
    try:

        acquire_browser = _EngineRemoved('acquire_browser')

        pw = await async_playwright().start()
        browser, _pooled = await clock.wait_for(
            acquire_browser(
                pw,
                launch_args=["--no-sandbox", "--disable-dev-shm-usage"],
                proxy=None,
            ),
            timeout_ms=timeout_ms,
        )
        observe_latency("acquire", (clock.now_ms() - started_ms) / 1000.0)
        return browser, pw, None
    except Exception as exc:  # noqa: BLE001 - typed as unknown/PROBE_UNAVAILABLE
        # TD-0149: an acquisition error can name a proxy URL — log the exception TYPE only.
        logger.warning(
            "session probe: browser acquisition failed (exception_type=%s)", redacted_cause(exc)
        )
        record_error("acquire", "pool_unavailable")
        return None, None, ProbeReason.PROBE_UNAVAILABLE


async def _release_browser(browser: Any, pw: Any) -> None:
    if browser is not None:
        try:
            await browser.close()
        except Exception as exc:  # noqa: BLE001 - cleanup only
            logger.debug("probe browser close failed (exception_type=%s)", redacted_cause(exc))
            record_error("cleanup", "browser_close")
    if pw is not None:
        try:
            await pw.stop()
        except Exception as exc:  # noqa: BLE001 - cleanup only
            logger.debug("probe playwright stop failed (exception_type=%s)", redacted_cause(exc))
            record_error("cleanup", "playwright_stop")


def _finish(
    vault: Any, outcome: ProbeOutcome, *, tenant_id: str | None,
    credential_generation: int | None = None,
) -> ProbeOutcome:
    """Record the outcome metric and converge durable truth for conclusive verdicts.

    ALIVE stamps ``last_probe_alive_at`` so the badge can show "ready" (R-11 / D-6).
    DEAD (except already-terminal REVOKED) converges status to ``expired``. UNKNOWN never
    writes. ``credential_generation`` is the value read at probe START and guards BOTH
    writes against re-capture: a verdict about an old credential becomes a no-op rather
    than mutating its replacement."""
    record_outcome(outcome.status.value, outcome.reason.value)
    needs_generation = (
        outcome.status is ProbeStatus.ALIVE
        or (
            outcome.status is ProbeStatus.DEAD
            and outcome.reason is not ProbeReason.REVOKED
        )
    )
    if needs_generation and credential_generation is None:
        # ``mark_probe_alive``/``mark_expired`` retain an optional generation for
        # non-probe lifecycle callers, where None means unconditional. A context-derived
        # verdict must never inherit that compatibility behavior: without the exact
        # generation observed at probe start there is no authoritative row to mutate.
        logger.warning(
            "session probe: skipped %s write-back for %s without credential_generation",
            outcome.status.value,
            outcome.session_key,
        )
        record_error("write_back", "credential_generation_missing")
        return outcome
    if outcome.status is ProbeStatus.ALIVE:
        # Probe proved alive — stamp the evidence so the badge can show "ready" even
        # without a compiled success_pattern (DRY with pattern-session badge logic).
        # Generation-guarded so a probe of an already-replaced credential cannot stamp
        # the fresh one (R-11 race).
        try:
            vault.mark_probe_alive(
                outcome.session_key, tenant_id=tenant_id,
                expected_generation=credential_generation,
            )
        except Exception as exc:  # noqa: BLE001 - best-effort, never block the outcome
            logger.warning(
                "mark_probe_alive failed for %s (exception_type=%s)",
                outcome.session_key,
                redacted_cause(exc),
            )
            record_error("write_back", "mark_probe_alive")
    elif outcome.status is ProbeStatus.DEAD and outcome.reason is not ProbeReason.REVOKED:
        # Only a positive death signal writes status; ``unknown`` never does. The
        # generation CAS prevents an old browser/metadata verdict from expiring a newly
        # captured credential. A mismatch is the expected no-op race outcome.
        try:
            vault.mark_expired(
                outcome.session_key,
                tenant_id=tenant_id,
                expected_generation=credential_generation,
            )
        except Exception as exc:  # noqa: BLE001 - status convergence is best-effort
            logger.warning(
                "mark_expired failed for %s (exception_type=%s)",
                outcome.session_key,
                redacted_cause(exc),
            )
            record_error("write_back", "mark_expired")
    return outcome


__all__ = [
    "metadata_outcome",
    "policy_outcome",
    "probe_session_outcome_for_key",
    "probe_session_outcomes",
]
