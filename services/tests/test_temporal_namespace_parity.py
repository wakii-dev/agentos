"""MR-C / P0-4 guard: the API Temporal client MUST connect on the SAME namespace
as the worker (services/runtime/worker.py uses get_temporal_namespace()).

Before the fix, services/api/app.py connected with NO namespace= → the API landed
on Temporal's "default" namespace while the worker listened on the configured one,
so every start_workflow / signal / cancel was orphaned (prod-only, invisible in
dev where namespace == "default"). This test pins the parity so it cannot regress.
"""
from __future__ import annotations

import asyncio

import services.api.app as app
from services.api.config import get_temporal_namespace


def test_api_client_connects_on_configured_namespace(monkeypatch):
    captured: dict = {}

    class _FakeClient:
        @staticmethod
        async def connect(host, **kwargs):
            captured["host"] = host
            captured["namespace"] = kwargs.get("namespace")
            return object()

    # The function imports Client lazily from temporalio.client, so patch there.
    import temporalio.client as tc

    monkeypatch.setattr(tc, "Client", _FakeClient)
    monkeypatch.setenv("AGENTOPS_TEMPORAL_HOST", "temporal.example.test:7233")
    # Reset the module-level singleton so connect() actually runs.
    monkeypatch.setattr(app, "_temporal_client", None, raising=False)

    client = asyncio.run(app._get_temporal_client())

    assert client is not None, "expected a connected client when host is set"
    assert captured.get("namespace") == get_temporal_namespace(), (
        "API client namespace must equal the worker's get_temporal_namespace() — "
        f"got {captured.get('namespace')!r} vs {get_temporal_namespace()!r}"
    )
