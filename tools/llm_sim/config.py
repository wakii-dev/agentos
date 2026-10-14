"""``SimConfig`` — the simulator's behaviour, entirely from ``SIM_*`` env (pure).

All tunables live here so a perf run shapes the sim by env (the ``values-perf.yaml``
overlay, or ``kubectl set env`` for failure injection F1) with no code change — the
same "config, not code" rule the real LLM tiers follow (rules.md §4.1). Nothing here
does I/O; :func:`SimConfig.from_env` is a pure parse so it is unit-testable.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

#: Env var names (documented in the Dockerfile + runbook). Prefix ``SIM_``.
ENV_MODEL = "SIM_MODEL"
ENV_TTFT_MS = "SIM_TTFT_MS"
ENV_TTFT_JITTER_MS = "SIM_TTFT_JITTER_MS"
ENV_TTFT_DIST = "SIM_TTFT_DIST"
ENV_TOKENS_PER_SEC = "SIM_TOKENS_PER_SEC"
ENV_MAX_CONCURRENCY = "SIM_MAX_CONCURRENCY"
ENV_MAX_QUEUE = "SIM_MAX_QUEUE"
ENV_ERROR_RATE = "SIM_ERROR_RATE"
ENV_GUARD_TTFT_MS = "SIM_GUARD_TTFT_MS"
ENV_SLOW_MODE = "SIM_SLOW_MODE"
ENV_SLOW_FACTOR = "SIM_SLOW_FACTOR"
ENV_SEED = "SIM_SEED"

_DISTRIBUTIONS = ("fixed", "uniform", "lognormal")


def _f(env: Mapping[str, str], key: str, default: float) -> float:
    try:
        return float(env.get(key, "") or default)
    except (TypeError, ValueError):
        return default


def _i(env: Mapping[str, str], key: str, default: int) -> int:
    try:
        return int(float(env.get(key, "") or default))
    except (TypeError, ValueError):
        return default


def _b(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = str(env.get(key, "")).strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class SimConfig:
    """Resolved simulator behaviour (all fields have safe, documented defaults).

    * ``ttft_ms`` / ``ttft_jitter_ms`` / ``ttft_dist`` — time-to-first-token: the
      centre, the spread, and the shape (``fixed`` | ``uniform`` | ``lognormal``).
    * ``tokens_per_sec`` — decode rate per sequence (inter-token delay = 1/rate).
    * ``max_concurrency`` — concurrent sequences served at once; beyond it requests
      QUEUE (an in-flight slot models a vLLM ``max_num_seqs`` slot).
    * ``max_queue`` — waiters allowed beyond ``max_concurrency`` before a 503
      (0 = unbounded wait; the platform's own admission is the real backpressure).
    * ``error_rate`` — fraction of calls answered with HTTP 500 (model fault, F1).
    * ``guard_ttft_ms`` — tiny fixed latency for guard calls (a ~9-token verdict).
    * ``slow_mode`` / ``slow_factor`` — multiply TTFT and divide the token rate by
      ``slow_factor`` (F1 "model slow" without redeploying image logic).
    * ``seed`` — optional RNG seed for reproducible latency sampling.
    """

    model: str = "gemma4-26b-a4b-sim"
    ttft_ms: float = 300.0
    ttft_jitter_ms: float = 120.0
    ttft_dist: str = "lognormal"
    tokens_per_sec: float = 60.0
    max_concurrency: int = 32
    max_queue: int = 0
    error_rate: float = 0.0
    guard_ttft_ms: float = 15.0
    slow_mode: bool = False
    slow_factor: float = 20.0
    seed: int | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "SimConfig":
        env = env if env is not None else os.environ
        dist = str(env.get(ENV_TTFT_DIST, "") or cls.ttft_dist).strip().lower()
        if dist not in _DISTRIBUTIONS:
            dist = cls.ttft_dist
        seed_raw = str(env.get(ENV_SEED, "")).strip()
        seed = int(seed_raw) if seed_raw.lstrip("-").isdigit() else None
        return cls(
            model=str(env.get(ENV_MODEL, "") or cls.model),
            ttft_ms=max(0.0, _f(env, ENV_TTFT_MS, cls.ttft_ms)),
            ttft_jitter_ms=max(0.0, _f(env, ENV_TTFT_JITTER_MS, cls.ttft_jitter_ms)),
            ttft_dist=dist,
            tokens_per_sec=max(1.0, _f(env, ENV_TOKENS_PER_SEC, cls.tokens_per_sec)),
            max_concurrency=max(1, _i(env, ENV_MAX_CONCURRENCY, cls.max_concurrency)),
            max_queue=max(0, _i(env, ENV_MAX_QUEUE, cls.max_queue)),
            error_rate=min(1.0, max(0.0, _f(env, ENV_ERROR_RATE, cls.error_rate))),
            guard_ttft_ms=max(0.0, _f(env, ENV_GUARD_TTFT_MS, cls.guard_ttft_ms)),
            slow_mode=_b(env, ENV_SLOW_MODE, cls.slow_mode),
            slow_factor=max(1.0, _f(env, ENV_SLOW_FACTOR, cls.slow_factor)),
            seed=seed,
        )


__all__ = ["SimConfig"]
