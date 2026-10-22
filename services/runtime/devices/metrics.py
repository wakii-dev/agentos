"""Prometheus series for the run-less machine jobs (spec teach-recorded-workflow-e2e
D-17 / R-18). Default registry, so both the API (`/metrics`) and the worker expose
whichever process recorded the event. Label values are bounded vocabularies only —
never an id, an origin or a person."""
from __future__ import annotations

from prometheus_client import Counter, Histogram

DEVICE_TEST_REPLAY_TOTAL = Counter(
    "agentos_device_test_replay_total",
    "Teach-time test replays of a recorded machine step, by outcome",
    ["verdict", "fail_reason"],  # verdict: pass|fail|error; fail_reason: bounded code|none
)
DEVICE_TEST_REPLAY_SECONDS = Histogram(
    "agentos_device_test_replay_seconds",
    "Queue-to-verdict duration of a teach-time test replay",
    ["verdict"],
    buckets=(5, 15, 30, 60, 120, 300, 600, 1800, 3600),
)
DEVICE_SESSION_PROBE_TOTAL = Counter(
    "agentos_device_session_probe_total",
    "Machine login checks (pre-firing or manual), by result",
    ["result", "profile_mode"],  # result: ok|login_required|offline|error
)

#: Bounded `fail_reason` label values; anything else is counted as `other`.
_FAIL_REASONS = frozenset({
    "none", "step_failed", "login_required", "expectation_failed", "timeout",
    "device_offline", "account_mismatch", "profile_missing", "profile_unavailable",
    "param_invalid", "param_missing", "recording_invalid", "bad_result", "no_file",
})


def record_test_replay(verdict: str, fail_reason: str | None, seconds: float | None) -> None:
    reason = fail_reason or "none"
    DEVICE_TEST_REPLAY_TOTAL.labels(
        verdict=verdict, fail_reason=reason if reason in _FAIL_REASONS else "other").inc()
    if seconds is not None and seconds >= 0:
        DEVICE_TEST_REPLAY_SECONDS.labels(verdict=verdict).observe(seconds)


def record_probe(result: str, profile_mode: str) -> None:
    DEVICE_SESSION_PROBE_TOTAL.labels(result=result, profile_mode=profile_mode).inc()


__all__ = ["record_probe", "record_test_replay"]
