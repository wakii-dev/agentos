"""Latency model + concurrency admission for the simulator.

Two concerns, both driven by :class:`~tools.llm_sim.config.SimConfig`:

* **Sampling** — ``ttft_seconds`` (centre + jitter, shaped ``fixed`` | ``uniform`` |
  ``lognormal``) and ``inter_token_seconds`` (= 1 / tokens-per-sec). Slow mode scales
  both (F1). Guard calls get the tiny fixed ``guard_ttft_ms`` and no token pacing.
* **Admission** — an ``asyncio.Semaphore`` of ``max_concurrency`` models vLLM
  sequence slots: a call holds a slot while it "generates", and extra calls WAIT
  (queue). ``max_queue`` caps the wait (503 beyond it); ``inflight`` / ``waiting``
  back the ``/metrics`` gauges. This is the sim's own saturation knee — the platform's
  admission/backpressure (R-13) is a SEPARATE layer the perf test exercises in front.

The RNG is seedable for reproducible runs; sampling is otherwise ``random``.
"""
from __future__ import annotations

import asyncio
import contextlib
import math
import random
from typing import AsyncIterator

from .config import SimConfig
from .responder import KIND_GUARD


class LatencyModel:
    """Samples per-call delays from a :class:`SimConfig` (seedable RNG)."""

    def __init__(self, cfg: SimConfig) -> None:
        self._cfg = cfg
        self._rng = random.Random(cfg.seed)

    @property
    def config(self) -> SimConfig:
        return self._cfg

    def _slow(self, value: float) -> float:
        """Apply slow mode (F1): a slower model = larger delays, so multiply both
        the TTFT and the inter-token delay by ``slow_factor`` (equivalently, divide
        the token rate by it)."""
        return value * self._cfg.slow_factor if self._cfg.slow_mode else value

    def ttft_seconds(self, kind: str) -> float:
        """Time to first token (seconds). Guard is a tiny fixed value."""
        if kind == KIND_GUARD:
            return self._slow(self._cfg.guard_ttft_ms / 1000.0)
        centre = self._cfg.ttft_ms
        jitter = self._cfg.ttft_jitter_ms
        dist = self._cfg.ttft_dist
        if dist == "fixed" or jitter <= 0:
            ms = centre
        elif dist == "uniform":
            ms = self._rng.uniform(max(0.0, centre - jitter), centre + jitter)
        else:  # lognormal, centred on ``centre`` with spread from the jitter ratio
            sigma = min(1.5, max(0.05, jitter / max(centre, 1.0)))
            ms = self._rng.lognormvariate(math.log(max(centre, 1.0)), sigma)
        return self._slow(max(0.0, ms) / 1000.0)

    def inter_token_seconds(self) -> float:
        """Delay between streamed tokens (seconds) = 1 / tokens-per-sec, slowed."""
        return self._slow(1.0 / self._cfg.tokens_per_sec)

    def should_error(self) -> bool:
        """True when this call should be answered with an injected HTTP 500 (F1)."""
        rate = self._cfg.error_rate
        return rate > 0 and self._rng.random() < rate


class Admission:
    """Bounded-concurrency gate: hold a slot while generating, queue beyond it.

    ``waiting`` counts callers blocked on a slot (the sim's queue depth);
    ``inflight`` counts callers currently holding one. :meth:`can_admit` lets the
    endpoint reject (503) BEFORE opening a stream when the queue is already full.
    """

    def __init__(self, cfg: SimConfig) -> None:
        self._sem = asyncio.Semaphore(cfg.max_concurrency)
        self.limit = cfg.max_concurrency
        self.max_queue = cfg.max_queue
        self.inflight = 0
        self.waiting = 0

    def can_admit(self) -> bool:
        """False when a bounded queue is already full (→ caller returns 503)."""
        if self.max_queue <= 0:
            return True
        return self.waiting < self.max_queue

    @contextlib.asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        """Acquire a sequence slot (awaiting in the queue if all are busy)."""
        self.waiting += 1
        try:
            await self._sem.acquire()
        finally:
            self.waiting -= 1
        self.inflight += 1
        try:
            yield
        finally:
            self.inflight -= 1
            self._sem.release()


__all__ = ["Admission", "LatencyModel"]
