"""Prometheus metrics for external infra calls (Keycloak, S3, FPTChat).

Registered on the default prometheus_client registry, which the API's
prometheus_fastapi_instrumentator exposes at /metrics (same pattern as
services/runtime/ai/metrics.py). Each external call records a latency
observation + a status-labelled counter so a slow/erroring dependency is
observable (code-health: "every external API call MUST have latency + error
metric").
"""
try:
    from prometheus_client import Counter, Gauge, Histogram
    _HAS_PROM = True
except ImportError:  # pragma: no cover - prometheus_client is a runtime dep
    _HAS_PROM = False

    class _NoopMetric:
        """No-op stand-in so callers never break in envs without prometheus_client."""
        def labels(self, *_a, **_k):
            return self

        def observe(self, *_a, **_k):
            pass

        def inc(self, *_a, **_k):
            pass

        def set(self, *_a, **_k):
            pass

    def Counter(*_a, **_k):  # type: ignore[misc]
        return _NoopMetric()

    def Histogram(*_a, **_k):  # type: ignore[misc]
        return _NoopMetric()

    def Gauge(*_a, **_k):  # type: ignore[misc]
        return _NoopMetric()


EXTERNAL_CALLS = Counter(
    "agentos_external_calls_total",
    "External infra API calls",
    ["service", "operation", "status"],  # status: ok | error
)
EXTERNAL_LATENCY = Histogram(
    "agentos_external_latency_seconds",
    "External infra call latency (seconds)",
    ["service", "operation"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10],
)

# Browser-server pool → in-process Chromium fallback. The pool connect path records
# its outcome on EXTERNAL_CALLS{service="browser_pool",operation="connect"} (ok|
# timeout|error). This counter is the ALERT signal: every increment is a degrade to
# an in-process ~1.3GB Chromium launch (the OOM source at low RAM). A rising count
# means the pool is wedged/unreachable — page it, don't let it ride as steady state.
BROWSER_POOL_FALLBACK = Counter(
    "agentos_browser_pool_fallback_total",
    "In-process Chromium launches after a browser-server pool connect failure "
    "(OOM-risk degrade path; rising count = pool wedged/unreachable)",
    ["reason"],  # reason: connect_failed
)

# Browser TLS certificate-validation policy (MR!394 Package 4A, TD-0055 bridge). The
# decision is audited in the log, but a log line is not ALERTABLE — this counter is.
# ``reason=ci_explicit`` > 0 means browser contexts were created with certificate
# validation DISABLED: expected only on the CI cluster while the corporate CA is not yet
# trusted in the images (TD-0054), and a page-worthy signal anywhere else.
# ``refused_*`` > 0 means the bridge flag is set where it is not approved (a misapplied
# deploy overlay) and ``stripped_caller_option`` > 0 means a call site tried to set the
# option itself — both are configuration defects that would otherwise only show in logs.
BROWSER_TLS_POLICY = Counter(
    "agentos_browser_tls_policy_total",
    "Browser TLS certificate-validation decisions by reason (ci_explicit = validation "
    "DISABLED for that context; flag_off/refused_* = validation ON)",
    ["reason"],  # reason: flag_off | ci_explicit | refused_production |
    #                     refused_unknown_environment | stripped_caller_option
)

# Log Center shipping (spec agentos-log-center-shipping, #1865). ``outcome``: shipped |
# dropped_overflow (bounded queue full — the app never waits) | dropped_error (batch given
# up after retries / non-retryable HTTP) | rejected (Elasticsearch refused the item).
LOG_CENTER_RECORDS = Counter(
    "agentos_log_center_records_total",
    "Log records handled by the Log Center shipper, by outcome",
    ["outcome"],
)
# 1 on the current state: disabled | misconfigured (enabled but URL/credential missing or
# invalid — shipping stays OFF, alert on it) | active.
LOG_CENTER_STATE = Gauge(
    "agentos_log_center_state",
    "Log Center shipping state (1 = current)",
    ["state"],
)
