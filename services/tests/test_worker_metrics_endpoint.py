"""The worker must be able to publish its own metrics — and not by accident (TD-0128).

Five of the seven ``apply_tls_opts`` call sites, and every session probe the replay path
performs, run inside the Temporal worker. Only the API served ``/metrics``, so a TLS bypass
honoured in a worker incremented a counter nobody could scrape and the WARNING log was the
only signal — which defeats the purpose the metric was added for.

The endpoint is OPT-IN. A security-relevant change must not open an HTTP listener because
someone deployed a new image, and when it IS enabled it is unauthenticated (the Prometheus
scrape convention), so the default has to be "expose nothing".
"""
from __future__ import annotations

import pytest

from services.api.config_infra import get_worker_metrics_port


@pytest.mark.parametrize(
    "value,expected",
    (
        (None, 0),        # unset  → nothing is exposed
        ("", 0),
        ("0", 0),
        ("9100", 9100),
        (" 9100 ", 9100),  # trimmed like every other accessor
        ("abc", 0),        # a typo must never open a port on a guess
        ("-1", 0),
        ("99999", 0),      # out of range
        ("9100;rm -rf /", 0),
        # Reviewed 2026-07-27: ``str.isdigit()`` is true for non-ASCII digit forms too, so
        # these used to (a) open a port from a fullwidth typo and (b) raise ValueError out of
        # the accessor — killing worker startup instead of exposing nothing.
        ("９１００", 0),     # fullwidth digits
        ("٩١٠٠", 0),       # Arabic-Indic digits
        ("٣", 0),
        ("²", 0),          # isdigit() true, int() invalid
        ("1_0", 0),
        ("9100.0", 0),
    ),
)
def test_the_port_accessor_is_fail_safe(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("AGENTOPS_WORKER_METRICS_PORT", raising=False)
    else:
        monkeypatch.setenv("AGENTOPS_WORKER_METRICS_PORT", value)
    assert get_worker_metrics_port() == expected


def test_the_default_exposes_nothing(monkeypatch):
    """The whole point: a new image must not start listening on its own."""
    monkeypatch.delenv("AGENTOPS_WORKER_METRICS_PORT", raising=False)
    assert get_worker_metrics_port() == 0


def test_the_worker_starts_no_server_when_unconfigured(monkeypatch):
    from services.runtime import worker

    monkeypatch.delenv("AGENTOPS_WORKER_METRICS_PORT", raising=False)
    started: list[int] = []
    import prometheus_client

    monkeypatch.setattr(prometheus_client, "start_http_server", lambda p: started.append(p))
    worker._start_metrics_endpoint()
    assert started == []


def test_the_worker_serves_the_registry_when_configured(monkeypatch):
    from services.runtime import worker

    monkeypatch.setenv("AGENTOPS_WORKER_METRICS_PORT", "9187")
    started: list[int] = []
    import prometheus_client

    monkeypatch.setattr(prometheus_client, "start_http_server", lambda p: started.append(p))
    worker._start_metrics_endpoint()
    assert started == [9187]


def test_a_bind_failure_never_stops_the_worker(monkeypatch, caplog):
    """A worker that cannot publish metrics must still process workflows."""
    from services.runtime import worker

    monkeypatch.setenv("AGENTOPS_WORKER_METRICS_PORT", "9187")
    import prometheus_client

    def _boom(_port):
        raise OSError("address already in use")

    monkeypatch.setattr(prometheus_client, "start_http_server", _boom)
    worker._start_metrics_endpoint()  # must not raise
    assert any("could not bind" in r.message for r in caplog.records)


def test_the_worker_publishes_the_session_gate_counters():
    """What the endpoint is FOR: the worker-side counters must be on the default registry."""
    from prometheus_client import REGISTRY

    from services.runtime import session_probe_metrics  # noqa: F401  (registers them)

    # prometheus_client reports a Counter's family name WITHOUT the _total suffix, which the
    # exposition format then appends — assert the family so this does not become a naming quiz.
    names = {metric.name for metric in REGISTRY.collect()}
    assert "agentops_session_gate_infra_refusals" in names
    assert "agentops_session_gate_decisions" in names
    assert "agentops_session_probe_outcomes" in names
