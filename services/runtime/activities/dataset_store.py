"""Complete dataset sink: register-or-get then persist on one activity context."""
from __future__ import annotations

from typing import Any

from . import register
from .dataset_persist import dataset_persist
from .dataset_register import dataset_register
from .dataset_completeness import build_fetch_envelope


def _records(rows: Any) -> Any:
    try:
        import pandas as pd
        if isinstance(rows, pd.DataFrame):
            return rows.to_dict(orient="records")
    except ImportError:
        pass
    return rows


@register("dataset_store")
async def dataset_store(
    ctx: dict, *, _step_config: dict | None = None, rows: Any = None,
    fetch_receipt: dict | None = None, **_: Any,
) -> dict:
    """Store a frame atomically and expose its runtime-generated ``dataset_id``."""
    records = _records(rows if rows is not None else ctx.get("inputs", {}).get("rows"))
    registered = await dataset_register(ctx, _step_config=_step_config, rows=records)
    config = _step_config or ctx.get("inputs", {}).get("_step_config") or {}
    date_map = registered["business_date_map"]
    envelope = build_fetch_envelope(
        ctx, {**config, "timezone": date_map.get("timezone")},
        dataset_id=registered["dataset_id"], portal=registered["portal"],
        fetch_receipt=fetch_receipt or ctx.get("inputs", {}).get("fetch_receipt"),
    )
    param = date_map.get("param")
    if param:
        if envelope["requested_start"] != envelope["requested_end"]:
            raise ValueError(
                "DATASET_BUSINESS_DATE_AMBIGUOUS: a multi-day fetch requires a per-row "
                "business_date_field"
            )
        ctx.setdefault("inputs", {})[param] = envelope["requested_start"]
    return await dataset_persist(
        ctx, _step_config=_step_config, rows=records,
        dataset_id=registered["dataset_id"],
        fetch_envelope=envelope,
    )


__all__ = ["dataset_store"]
