"""Optional OpenTelemetry helpers with no-op fallback."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator


def get_tracer(name: str):
    try:
        from opentelemetry import trace
        return trace.get_tracer(name)
    except Exception:  # pragma: no cover - optional dependency
        return None


def get_meter(name: str):
    """Return an OTel Meter or None if SDK not available."""
    try:
        from opentelemetry.metrics import get_meter_provider
        return get_meter_provider().get_meter(name)
    except Exception:
        return None


@contextmanager
def span(name: str, **attributes) -> Iterator[None]:
    tracer = get_tracer("ho-agentops")
    if tracer is None:
        yield
        return
    with tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            current.set_attribute(key, value)
        yield
