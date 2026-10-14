"""The settle decision machine — pure, clock-free, fully unit-testable.

Harness component: **Validation**. The browser supplies observations; THIS decides. It
is deliberately free of Playwright, of I/O and of the clock: it consumes
``(t_ms, url, has_password)`` samples and returns a verdict or ``None`` ("keep
sampling"), so every timing boundary is asserted with a virtual clock and no test sleeps.

The policy it implements (see ``session_probe_policy`` for the numbers):

* **Sample at t=0 and every 250 ms.** ``t`` is milliseconds since
  ``domcontentloaded`` returned.
* **Before the 3000 ms floor there is NO browser-derived verdict**, and a pre-floor
  auth observation never counts toward confirmation. Live SPAs whose seed target IS a
  login page paint a login shell (sometimes with a password field) for a few hundred
  milliseconds before their SSO redirect fires.
* **The auth streak is cleared/started at the floor transition**, so the "second
  consecutive auth sample" that can kill a session is always *wholly inside* the
  decision window.
* **Inside the window each sample is evaluated dead-first, then alive**:
  1. password prompt while in an auth context → ``dead / AUTH_REQUIRED / auth_dom``;
  2. a second consecutive IdP-login sample → ``dead / AUTH_REQUIRED / auth_url``, but
     only when the resolved target was NOT itself auth-shaped (otherwise "still at
     login" is tautological — the DOM signal remains the only proof there);
  3. validated success pattern matched on a non-auth URL → ``alive / VERIFIED /
     success_pattern``;
  4. otherwise keep sampling.
* **The streak resets on any non-IdP-login sample** (including a transient OIDC
  callback), so one flicker back to ``/login`` during a token dance cannot accumulate.
* **At the 10000 ms cap the same ordered evaluation runs one final time**; if it still
  resolves nothing the outcome is ``unknown / SETTLE_CAP_EXHAUSTED``.

What this machine never does: return ``alive`` for a first app shell, for a bare
non-auth URL with no validated pattern, or for a missing/invalid policy.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .session_probe_policy import SETTLE_MIN_MS
from .session_probe_types import EvidenceKind, ProbeReason
from .session_probe_urls import is_auth_context, is_idp_login


@dataclass(frozen=True, slots=True)
class SettleSample:
    """One observation of the page. ``t_ms`` is monotonic ms since ``domcontentloaded``."""

    t_ms: int
    url: str | None
    has_password: bool


@dataclass(frozen=True, slots=True)
class SettleVerdict:
    """A resolved settle decision, ready to be typed into a ``ProbeOutcome``."""

    reason: ProbeReason
    evidence_kind: EvidenceKind


_DEAD_BY_DOM = SettleVerdict(ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_DOM)
_DEAD_BY_URL = SettleVerdict(ProbeReason.AUTH_REQUIRED, EvidenceKind.AUTH_URL)
_ALIVE = SettleVerdict(ProbeReason.VERIFIED, EvidenceKind.SUCCESS_PATTERN)
CAP_EXHAUSTED = SettleVerdict(ProbeReason.SETTLE_CAP_EXHAUSTED, EvidenceKind.NONE)

# Number of consecutive in-window IdP-login samples required for a URL-only dead
# verdict. Two, so a single sample can never kill a session from URL shape alone.
_AUTH_STREAK_FOR_DEAD = 2


class SettleMachine:
    """Stateful evaluator for one probe's sample stream. Not thread-safe by design —
    one instance per probe."""

    __slots__ = ("_auth_streak", "_success_matcher", "_target_is_auth_shape", "_window_open")

    def __init__(
        self,
        *,
        target_is_auth_shape: bool,
        success_matcher: Callable[[str | None], bool] | None,
    ) -> None:
        # When the resolved target is itself login-shaped, "still at login" proves
        # nothing (we started there) — mirrors the replay-engine guard. Only the DOM
        # password signal may kill such a target.
        self._target_is_auth_shape = target_is_auth_shape
        # ``None`` ⇒ no validated success pattern ⇒ this machine can never conclude
        # "alive by pattern". Since D-1/D-2 this is a MAIN path, not a rare one: a
        # pattern-null session is now admitted to the browser probe on purpose, settles
        # without a pattern verdict (→ DEAD on a login bounce, else cap-exhausted), and
        # the differential fallback (tier 4) decides liveness by the portal's auth-gate.
        self._success_matcher = success_matcher
        self._auth_streak = 0
        self._window_open = False

    @property
    def auth_streak(self) -> int:
        """In-window consecutive IdP-login samples (observable for tests/logs)."""
        return self._auth_streak

    def observe(self, sample: SettleSample) -> SettleVerdict | None:
        """Evaluate one sample. ``None`` means "no verdict yet — keep sampling"."""
        if sample.t_ms < SETTLE_MIN_MS:
            # Pre-floor: settling only. No verdict, and no streak accumulation — a
            # pre-floor auth observation must not count toward confirmation.
            return None
        if not self._window_open:
            # Decision-window transition: clear and start the streak here so the two
            # samples that can kill a session are both inside the window.
            self._window_open = True
            self._auth_streak = 0
        self._update_streak(sample)
        # Ordered evaluation: dead first, then alive. Computing both candidates makes
        # the precedence explicit rather than a side effect of branch order.
        dead = self._dead_verdict(sample)
        if dead is not None:
            return dead
        return self._alive_verdict(sample)

    def final(self, sample: SettleSample) -> SettleVerdict:
        """The cap sample: same ordered evaluation, then ``SETTLE_CAP_EXHAUSTED``."""
        return self.observe(sample) or CAP_EXHAUSTED

    # ── internals ────────────────────────────────────────────────────────────
    def _update_streak(self, sample: SettleSample) -> None:
        if is_idp_login(sample.url):
            self._auth_streak += 1
        else:
            # Any non-IdP-login sample (app URL or transient callback) breaks the
            # consecutive run.
            self._auth_streak = 0

    def _dead_verdict(self, sample: SettleSample) -> SettleVerdict | None:
        in_auth_context = is_auth_context(sample.url)
        if in_auth_context and sample.has_password:
            # Strongest portal-agnostic proof: a real login form is rendered inside the
            # auth flow. Applies even when the target was auth-shaped (DOM, not URL).
            return _DEAD_BY_DOM
        if (
            self._auth_streak >= _AUTH_STREAK_FOR_DEAD
            and not self._target_is_auth_shape
        ):
            return _DEAD_BY_URL
        return None

    def _alive_verdict(self, sample: SettleSample) -> SettleVerdict | None:
        if is_auth_context(sample.url):
            # Inside the auth flow nothing proves life, whatever the URL matches.
            return None
        if self._success_matcher is None:
            # No validated policy → a bare non-auth URL is NOT alive (app shells lie).
            return None
        return _ALIVE if self._success_matcher(sample.url) else None


__all__ = [
    "CAP_EXHAUSTED",
    "SettleMachine",
    "SettleSample",
    "SettleVerdict",
]
