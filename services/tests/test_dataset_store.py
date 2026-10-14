"""Composite dataset sink keeps runtime registration and persistence inseparable."""
from __future__ import annotations

import asyncio
from datetime import date


def test_dataset_store_passes_runtime_id_to_persist(monkeypatch):
    from services.runtime.activities import dataset_store as module

    calls = []

    async def register(ctx, **kwargs):
        calls.append(("register", ctx, kwargs))
        # Mirror the real dataset_register receipt: the composite consumes the resolved
        # id, the canonical portal and the business_date_map to build the fetch envelope.
        return {
            "dataset_id": "runtime-id", "created": True, "portal": "portal",
            "column_signature": "sig",
            "business_date_map": {"param": None, "timezone": "Asia/Ho_Chi_Minh"},
        }

    async def persist(ctx, **kwargs):
        calls.append(("persist", ctx, kwargs))
        return {"dataset_id": kwargs["dataset_id"], "rows_in": len(kwargs["rows"])}

    def envelope(ctx, config, *, dataset_id, portal, fetch_receipt):
        # Envelope construction is exercised end-to-end by the coverage PG traces; this
        # focused unit test only asserts the composite hands the runtime id + shared ctx
        # + a server-owned envelope to persist, so the envelope builder is stubbed.
        return {
            "fetch_id": "fetch-1", "tenant_id": "portal-tenant", "dataset_id": dataset_id,
            "portal": portal, "requested_start": date(2026, 9, 1),
            "requested_end": date(2026, 9, 1),
        }

    monkeypatch.setattr(module, "dataset_register", register)
    monkeypatch.setattr(module, "dataset_persist", persist)
    monkeypatch.setattr(module, "build_fetch_envelope", envelope)
    ctx = {"inputs": {}, "activity_uow": object()}
    receipt = asyncio.run(module.dataset_store(
        ctx, _step_config={"portal": "portal"}, rows=[{"id": 1}]
    ))

    assert receipt == {"dataset_id": "runtime-id", "rows_in": 1}
    assert calls[0][1] is calls[1][1] is ctx
    assert calls[1][2]["dataset_id"] == "runtime-id"
    # persist receives the server-owned envelope, never a client-supplied one.
    assert calls[1][2]["fetch_envelope"]["dataset_id"] == "runtime-id"
