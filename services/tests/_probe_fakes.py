"""Deterministic fakes for the session-probe timing matrix (MR394 package 2B).

No sleeping, no browser, no wall clock: the probe's ``ProbeClock`` seam is replaced by a
virtual clock that only advances when the code under test asks it to, so every boundary
of the numeric policy (250 ms cadence, 2999 vs 3000 ms floor, 3250 ms second eligible
sample, 10000 ms cap, phase budgets, 25000 ms outer deadline) is asserted exactly.

Deliberately a plain module (not ``test_*``) so pytest does not collect it; imported by
``test_session_probe_timing.py``, ``test_session_probe.py`` and
``test_session_liveness_probe.py``.
"""
from __future__ import annotations

from dataclasses import dataclass


class FakeProbeClock:
    """Virtual monotonic clock.

    ``sleep_ms`` advances instantly. ``wait_for`` awaits the coroutine and then enforces
    the bound against the virtual time the coroutine consumed — a coroutine that
    "took too long" leaves the clock at exactly the timeout boundary and raises
    ``TimeoutError``, which is what a real bounded await does.
    """

    def __init__(self, start_ms: int = 0) -> None:
        self._now = start_ms
        self.sleeps: list[int] = []
        self.waits: list[int] = []

    # ── ProbeClock protocol ──────────────────────────────────────────────
    def now_ms(self) -> int:
        return self._now

    async def sleep_ms(self, ms: int) -> None:
        self.sleeps.append(int(ms))
        self.advance(ms)

    async def wait_for(self, awaitable, *, timeout_ms: int):
        self.waits.append(int(timeout_ms))
        if timeout_ms <= 0:
            close = getattr(awaitable, "close", None)
            if callable(close):
                close()
            raise TimeoutError("no remaining probe budget")
        before = self._now
        result = await awaitable
        consumed = self._now - before
        if consumed > timeout_ms:
            self._now = before + timeout_ms
            raise TimeoutError(f"timed out after {timeout_ms} ms (needed {consumed} ms)")
        return result

    # ── test helpers ─────────────────────────────────────────────────────
    def advance(self, ms: int) -> None:
        if ms > 0:
            self._now += int(ms)


@dataclass(frozen=True, slots=True)
class Phase:
    """One leg of a scripted page timeline.

    ``from_ms`` is measured from the moment ``goto`` returns (i.e. from settle t=0), so a
    timeline reads exactly like the policy it exercises.
    """

    from_ms: int
    url: str
    has_password: bool = False


class ScriptedPage:
    """Playwright page stand-in driven by a virtual timeline.

    ``url`` and the password-input count both resolve from the SAME timeline, so
    "login shell with a form, then SSO redirect" is one declaration. Every URL read is
    recorded with its settle-relative timestamp, which is how the cadence is asserted.
    """

    def __init__(
        self,
        clock: FakeProbeClock,
        phases: list[Phase],
        *,
        goto_ms: int = 0,
        goto_error: BaseException | None = None,
        dom_error: bool = False,
        sample_cost_ms: int = 0,
        jitter_ms: dict[int, int] | None = None,
    ) -> None:
        assert phases, "a scripted page needs at least one phase"
        self._clock = clock
        self._phases = sorted(phases, key=lambda p: p.from_ms)
        self._goto_ms = goto_ms
        self._goto_error = goto_error
        self._dom_error = dom_error
        self._sample_cost_ms = sample_cost_ms
        # {sample_index: extra ms consumed while taking that sample} — lets a test land
        # a sample on an off-cadence instant such as t=2999.
        self._jitter_ms = dict(jitter_ms or {})
        self.settle_start_ms: int | None = None
        self.url_reads: list[int] = []
        self.goto_calls: list[dict] = []
        self.closed = False

    # ── Playwright surface ───────────────────────────────────────────────
    async def goto(self, url: str, *, wait_until: str | None = None, timeout: int | None = None):
        self.goto_calls.append({"url": url, "wait_until": wait_until, "timeout": timeout})
        self._clock.advance(self._goto_ms)
        if self._goto_error is not None:
            raise self._goto_error
        # ``domcontentloaded`` has returned → settle time starts now.
        self.settle_start_ms = self._clock.now_ms()
        return None

    @property
    def url(self) -> str:
        t = self._settle_t()
        index = len(self.url_reads)
        self.url_reads.append(t)
        phase = self._phase_at(t)
        # Jitter is charged AFTER the sample instant is fixed, so it shifts the NEXT
        # sample without changing what this one observed.
        self._clock.advance(self._jitter_ms.get(index, 0))
        return phase.url

    def locator(self, selector: str):
        assert selector == 'input[type="password"]', selector
        return _ScriptedLocator(self)

    # ── internals ────────────────────────────────────────────────────────
    def _settle_t(self) -> int:
        if self.settle_start_ms is None:
            return 0
        return self._clock.now_ms() - self.settle_start_ms

    def _phase_at(self, t_ms: int) -> Phase:
        current = self._phases[0]
        for phase in self._phases:
            if phase.from_ms <= t_ms:
                current = phase
            else:
                break
        return current

    def _password_count(self) -> int:
        if self._dom_error:
            raise RuntimeError("dom broken")
        self._clock.advance(self._sample_cost_ms)
        return 1 if self._phase_at(self._settle_t()).has_password else 0


class _ScriptedLocator:
    def __init__(self, page: ScriptedPage) -> None:
        self._page = page

    async def count(self) -> int:
        return self._page._password_count()


class ScriptedContext:
    def __init__(self, page: ScriptedPage, *, new_page_ms: int = 0,
                 clock: FakeProbeClock | None = None) -> None:
        self._page = page
        self._new_page_ms = new_page_ms
        self._clock = clock
        self.closed = False

    async def new_page(self) -> ScriptedPage:
        if self._clock is not None:
            self._clock.advance(self._new_page_ms)
        return self._page

    async def close(self) -> None:
        self.closed = True
        self._page.closed = True


class ScriptedBrowser:
    """Browser stand-in. ``new_context_ms`` charges virtual time to the acquire phase so
    the pool/context budget can be exercised; ``new_context_error`` makes it fail."""

    def __init__(
        self,
        page: ScriptedPage,
        *,
        clock: FakeProbeClock | None = None,
        new_context_ms: int = 0,
        new_context_error: BaseException | None = None,
    ) -> None:
        self._page = page
        self._clock = clock
        self._new_context_ms = new_context_ms
        self._new_context_error = new_context_error
        self.contexts: list[ScriptedContext] = []
        self.new_context_calls: list[dict] = []

    async def new_context(self, **kw) -> ScriptedContext:
        self.new_context_calls.append(kw)
        if self._clock is not None:
            self._clock.advance(self._new_context_ms)
        if self._new_context_error is not None:
            raise self._new_context_error
        ctx = ScriptedContext(self._page, clock=self._clock)
        self.contexts.append(ctx)
        return ctx


class ForbiddenBrowser:
    """Browser that fails the test if it is touched at all (used to prove that an
    invalid policy / non-navigable target never spends a browser)."""

    async def new_context(self, **kw):  # pragma: no cover - must never run
        raise AssertionError("browser must not be opened for this outcome")


__all__ = [
    "FakeProbeClock",
    "ForbiddenBrowser",
    "Phase",
    "ScriptedBrowser",
    "ScriptedContext",
    "ScriptedPage",
]
