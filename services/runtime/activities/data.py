"""Generic data activities (noop, etc.)."""
from __future__ import annotations

from typing import Any

from . import register


@register("noop")
async def noop(ctx: Any, **kwargs: Any) -> dict:
    return {"ok": True, "kwargs": kwargs}
