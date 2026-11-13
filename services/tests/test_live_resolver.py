"""Generic live-fetch resolver — run-path wiring (resolve_live_fetch_data).

Mirrors the resolve_price_fetch_data run-path tests: a registry-driven dispatch that
threads a generically-resolvable live op's rows into fetch_data[op_id], SKIPS price
(dedicated resolver — no double-resolution) and unwired/bare ops, and fail-louds on an
unknown capability / zero rows. The generic dispatch is exercised with a SYNTHETIC
registered capability + a fake activity (no per-usecase coupling).
"""
from __future__ import annotations

import pytest

from services.runtime.activities import REGISTRY
from services.runtime.activities.live_resolver import resolve_live_fetch_data
from services.runtime.specs.live_capabilities import (
    LIVE_CAPABILITY_BY_METHOD,
    LiveCapability,
)

_PRICE = "fetch_competitor_prices"


def _live_spec(op_id: str, access_method: str | None) -> dict:
    params: dict = {"source": "live"}
    if access_method is not None:
        params["access_method"] = access_method
    return {"skill_id": "ag", "operations": [{"id": op_id, "kind": "fetch", "params": params}]}


@pytest.fixture
def synthetic_generic_cap(monkeypatch):
    """Register a SYNTHETIC generic-resolvable capability + a fake records-returning
    activity, so the generic dispatch path is exercised without a per-usecase coupling.
    Returns the access_method. Teardown is automatic (monkeypatch.setitem)."""
    am = "fake_live_cap"
    cap = LiveCapability(
        access_method=am, label="Fake", description="synthetic test capability",
        generic_resolvable=True, activity="fake_live_activity", records_key="records",
    )
    monkeypatch.setitem(LIVE_CAPABILITY_BY_METHOD, am, cap)

    async def fake_activity(ctx, *, run_id=None, fetch=None, **kw):
        return {"records": [{"sku": "S1", "price": 100}, {"sku": "S2", "price": 200}]}

    monkeypatch.setitem(REGISTRY, "fake_live_activity", fake_activity)
    return am


# ── dispatch ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_resolver_noop_without_live_op():
    spec = {"operations": [{"id": "x", "kind": "merge", "params": {}}]}
    out = await resolve_live_fetch_data(
        spec, {"fetch_data": {"y": 1}}, run_id="r", task_id="t", inputs={}, store=None)
    assert out == {"fetch_data": {"y": 1}}


@pytest.mark.asyncio
async def test_resolver_threads_generic_capability_rows(synthetic_generic_cap):
    spec = _live_spec("op_live", synthetic_generic_cap)
    out = await resolve_live_fetch_data(
        spec, {}, run_id="r1", task_id="t1", inputs={}, store=None)
    frame = out["fetch_data"]["op_live"]
    assert list(frame.columns) == ["sku", "price"]
    assert frame.iloc[0]["sku"] == "S1"
    assert len(frame) == 2


@pytest.mark.asyncio
async def test_resolver_skips_price_no_double_resolution():
    """Price has a DEDICATED resolver (generic_resolvable=False) → the generic resolver
    must NOT touch its op (no double-resolution, no activity invocation)."""
    from services.runtime.workers.bootstrap_price_intel import (
        COMPETITOR_PRICES_TABLE, FETCH_PRICES_SPEC)

    out = await resolve_live_fetch_data(
        FETCH_PRICES_SPEC, {}, run_id="r", task_id="t", inputs={}, store=None)
    # The price op is left for resolve_price_fetch_data — not populated here.
    assert COMPETITOR_PRICES_TABLE not in (out.get("fetch_data") or {})


@pytest.mark.asyncio
async def test_resolver_unknown_access_method_fails_loud():
    spec = _live_spec("op_live", "totally_unknown_cap")
    with pytest.raises(RuntimeError, match="unknown capability"):
        await resolve_live_fetch_data(
            spec, {}, run_id="r", task_id="t", inputs={}, store=None)


@pytest.mark.asyncio
async def test_resolver_bare_live_is_left_for_fail_closed():
    """A bare 'live' op (no access_method) is left untouched → it fail-closes to
    FetchNotAvailable downstream, never crashes the run."""
    spec = _live_spec("op_live", None)
    out = await resolve_live_fetch_data(
        spec, {}, run_id="r", task_id="t", inputs={}, store=None)
    assert "op_live" not in (out.get("fetch_data") or {})


@pytest.mark.asyncio
async def test_resolver_fail_closed_on_zero_rows(monkeypatch):
    am = "empty_live_cap"
    cap = LiveCapability(access_method=am, label="Empty", description="returns nothing",
                         generic_resolvable=True, activity="empty_live_activity")
    monkeypatch.setitem(LIVE_CAPABILITY_BY_METHOD, am, cap)

    async def empty_activity(ctx, *, run_id=None, fetch=None, **kw):
        return {"records": []}

    monkeypatch.setitem(REGISTRY, "empty_live_activity", empty_activity)
    spec = _live_spec("op_live", am)
    with pytest.raises(RuntimeError, match="no rows"):
        await resolve_live_fetch_data(
            spec, {}, run_id="r", task_id="t", inputs={}, store=None)


@pytest.mark.asyncio
async def test_resolver_leaves_already_supplied_op_untouched(synthetic_generic_cap):
    """A fixture snapshot (trial) wins — the resolver never re-invokes the activity."""
    sentinel = object()
    spec = _live_spec("op_live", synthetic_generic_cap)
    out = await resolve_live_fetch_data(
        spec, {"fetch_data": {"op_live": sentinel}},
        run_id="r", task_id="t", inputs={}, store=None)
    assert out["fetch_data"]["op_live"] is sentinel
