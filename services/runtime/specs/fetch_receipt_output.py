"""Propagate trusted fetch metadata alongside an agent's business outputs."""
from __future__ import annotations

from typing import Any


def receipt_outputs(fetch: dict[str, Any] | None, inputs: dict[str, Any]) -> dict[str, Any]:
    receipts = (fetch or {}).get("fetch_receipts") or {}
    if isinstance(receipts, dict) and len(receipts) == 1:
        return {"fetch_receipt": next(iter(receipts.values()))}
    if isinstance(receipts, dict) and receipts:
        return {"fetch_receipts": receipts}
    upstream = inputs.get("_fetch_receipt") or inputs.get("fetch_receipt")
    if isinstance(upstream, dict):
        return {"fetch_receipt": upstream}
    return {}


__all__ = ["receipt_outputs"]
