"""Price-intelligence fetch activity (W5 T-5.1).

``fetch_competitor_prices`` is the Temporal activity that the An Dò Giá
(price_crawler) persona's ``fetch`` step dispatches. It selects the connector via
the factory (MOCK by default; live HTTP crawler only when ``price_crawler_live``
is ON for the tenant), fetches a price for each target, and returns rows with the
SHARED CONTRACT columns ``{sku, competitor, price, currency, url, fetched_at}``.

It registers like the finance fetch activities (``@register``, same ``(ctx, **inputs)
-> dict`` shape) but runs on a SEPARATE task-queue (``agentops-price-crawler``)
so a slow / rate-limited competitor crawl can never block the finance fetch queue
or the control-plane queue. The downstream comparator (An So Giá) reconciles these
records against our prices.

Targets come from the step inputs: ``targets`` (a list of {sku, url, competitor})
or the ``fetch`` op's ``params.targets``. With NO targets the mock adapter returns
a deterministic sample (so a demo run still produces rows); the live crawler with
no targets returns nothing (it never invents URLs to crawl).
"""
from __future__ import annotations

import logging
from typing import Any

from . import register

logger = logging.getLogger(__name__)


def _resolve_targets(inputs: dict, kwargs: dict) -> list[dict]:
    """Collect price targets from the many shapes a step payload can carry.

    Looks (in order) at an explicit ``targets`` kwarg, ``inputs.targets``, the
    nested run-inputs (``inputs._inputs.targets`` on the Temporal worker path),
    and a ``fetch``/``config.fetch`` op block's ``targets``/``params.targets``.
    Always returns a list of dicts (possibly empty)."""
    def _as_list(val: Any) -> list[dict]:
        if isinstance(val, list):
            return [v for v in val if isinstance(v, dict)]
        return []

    # Direct kwarg / input.
    for src in (kwargs.get("targets"), inputs.get("targets")):
        found = _as_list(src)
        if found:
            return found
    # Nested run inputs (Temporal worker merges the step payload over _inputs).
    nested = inputs.get("_inputs")
    if isinstance(nested, dict):
        found = _as_list(nested.get("targets"))
        if found:
            return found
    # A fetch op / config.fetch block.
    for block_key in ("fetch", "config"):
        block = kwargs.get(block_key) or inputs.get(block_key)
        if isinstance(block, dict):
            fetch_block = block.get("fetch") if block_key == "config" else block
            if isinstance(fetch_block, dict):
                found = _as_list(fetch_block.get("targets"))
                if found:
                    return found
                params = fetch_block.get("params")
                if isinstance(params, dict):
                    found = _as_list(params.get("targets"))
                    if found:
                        return found
    return []


def _resolve_tenant(ctx: dict) -> str | None:
    """Resolve the run's tenant (chain) for the per-tenant ``price_crawler_live``
    flag, regardless of run path (in-process vs Temporal-nested inputs)."""
    inputs = ctx.get("inputs") or {}
    return (
        inputs.get("_run_chain")
        or (inputs.get("_inputs") or {}).get("_run_chain")
        or ctx.get("tenant_id")
    )


@register("fetch_competitor_prices")
async def fetch_competitor_prices(
    ctx: dict, *, run_id: str | None = None, **kwargs: Any
) -> dict[str, Any]:
    """Fetch competitor prices → rows with the contract columns.

    Returns ``{"records": [...], "price_records": [...], "count": N, "source":
    "mock"|"live", "currency": "VND"}``. ``records`` and ``price_records`` are the
    SAME list (two keys so a downstream ``fetch_data`` / comparator can reference
    either name); each row is a dict with ``{sku, competitor, price, currency, url,
    fetched_at}``.
    """
    from ..price_crawler import PriceTarget, get_price_connector, TargetNotAllowedError

    inputs = ctx.get("inputs") or {}
    tenant_id = _resolve_tenant(ctx)
    raw_targets = _resolve_targets(inputs, kwargs)
    targets = [PriceTarget.from_obj(t) for t in raw_targets]

    connector = get_price_connector(tenant_id=tenant_id)
    source = getattr(connector, "adapter_name", "mock")
    try:
        records = await connector.fetch(targets)
    except TargetNotAllowedError:
        # A ValueError → non-retryable: re-crawling an un-approved host never
        # becomes allowed. Re-raise so the activity fails loudly (legal gate).
        logger.warning("price crawl rejected by ToS allowlist (run=%s)", run_id)
        raise
    finally:
        try:
            await connector.aclose()
        except Exception as exc:  # noqa: BLE001 - cleanup only
            logger.warning("price connector close failed: %s", exc)

    rows = [r.to_dict() for r in records]
    logger.info(
        "fetch_competitor_prices: %d record(s) via %s adapter (run=%s)",
        len(rows), source, run_id,
    )
    return {
        "records": rows,
        "price_records": rows,
        "count": len(rows),
        "source": source,
        "currency": rows[0]["currency"] if rows else "VND",
    }


async def resolve_price_fetch_data(
    agent_spec: dict, fetch: dict | None, *, run_id, task_id, inputs: dict, store,
) -> dict:
    """Crawl every competitor-price fetch op in ``agent_spec`` and inject the rows
    as the op's ``fetch_data[op_id]`` frame — the run-path wiring that turns An Dò
    Giá's ``fetch`` op (metadata) into live data (correction ④: the fetch op is
    metadata; the real crawl goes through the ACTIVITY and its output is threaded
    into ``fetch_data``). Mirrors ``resolve_browser_recording_fetch_data`` and runs
    in the prod ``run_agent_spec`` activity (inside the activity, NOT the
    deterministic workflow body).

    A fetch op qualifies when ``params.access_method == 'fetch_competitor_prices'``.
    An op already supplied (a fixture snapshot in a trial) is left untouched. With
    the ``price_crawler_live`` flag OFF the connector is the deterministic MOCK; ON
    it is the real crawler (allowlist/robots/rate-limit enforced inside it — a
    ToS rejection raises ``TargetNotAllowedError`` ⊂ ValueError → non-retryable).

    Fail-closed: a crawl that yields ZERO records RAISES (never a silent empty
    frame — an empty competitor table would fake a green "no undercuts" report).
    """
    ops = (agent_spec or {}).get("operations") or []
    price_ops = [
        op for op in ops
        if op.get("kind") == "fetch"
        and (op.get("params") or {}).get("access_method") == "fetch_competitor_prices"
    ]
    if not price_ops:
        return dict(fetch or {})

    # One records→frame construction everywhere (see run_agent_spec_exec).
    from ..specs.run_agent_spec_exec import records_to_frame

    out = dict(fetch or {})
    fetch_data = dict(out.get("fetch_data") or {})
    ctx = {"run_id": run_id, "task_id": task_id, "store": store, "inputs": inputs}
    for op in price_ops:
        op_id = op.get("id")
        if op_id in fetch_data:
            continue  # already supplied (e.g. a fixture snapshot in a trial)
        # Pass the op's params block through so per-op targets
        # (params.params.targets) are found when the run inputs carry none
        # (run-level ``targets`` win — see ``_resolve_targets``'s order).
        result = await fetch_competitor_prices(
            ctx, run_id=run_id, fetch=dict(op.get("params") or {}))
        rows = result.get("records") or []
        if not rows:
            raise RuntimeError(
                f"competitor-price fetch {op_id!r} produced no records "
                f"(source={result.get('source')}) — refusing to fabricate an "
                f"empty competitor table")
        fetch_data[op_id] = records_to_frame(rows)
    out["fetch_data"] = fetch_data
    return out
