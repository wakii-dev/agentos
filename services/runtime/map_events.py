"""Map (fan-out) run events + metric (spec ``teach-recorded-workflow-e2e`` R-7 / R-16).

Split out of ``map_step`` for the size budget (rules §6.2, review MAP-13); ``map_step``
re-exports :func:`publish_map_item` so every caller keeps one import. Harness:
**Observability** — one ``map_item`` frame per item state through the ONE validated
run-frame publisher, and an outcome counter ``agentos_map_items_total{status}``.
Module-level imports are stdlib only (``map_step`` runs in the workflow sandbox).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.map_step")

#: ``RunMapItemEvent.status``; the metric counts the outcomes only.
MAP_ITEM_STATUSES = frozenset(
    {"pending", "running", "ok", "failed", "awaiting_login", "account_mismatch"})
METRIC_STATUSES = frozenset({"ok", "failed", "awaiting_login", "account_mismatch"})

_ITEMS_TOTAL: Any = None


def _items_counter() -> Any:
    global _ITEMS_TOTAL
    if _ITEMS_TOTAL is None:
        from prometheus_client import Counter

        _ITEMS_TOTAL = Counter(
            "agentos_map_items_total",
            "Map (fan-out) items by outcome (spec teach-recorded-workflow-e2e R-7)",
            ["status"])
    return _ITEMS_TOTAL


def publish_map_item(*, run_id: str, item: dict, status: str,
                     tenant_id: str | None = None) -> None:
    """One ``map_item`` run event (``RunMapItemEvent``: ``step_id`` = the map, ``index``,
    ``total``, ``row_label``, ``child_step_id``) + an outcome in
    ``agentos_map_items_total{status}``. Publishing is best-effort (the durable state
    is the step/job row); an unknown status raises."""
    if status not in MAP_ITEM_STATUSES:
        raise ValueError(f"unknown map item status {status!r}")
    if status in METRIC_STATUSES:
        _items_counter().labels(status=status).inc()
    data = {"step_id": item["step_id"], "child_step_id": item.get("child_step_id"),
            "index": int(item["index"]), "total": int(item["total"]),
            "row_label": item.get("row_label"), "status": status}
    from services.api.run_frames import RunFrameInvalid, publish_run_frame
    try:  # the ONE validated run-frame publisher (contract RunMapItemEvent)
        publish_run_frame(run_id, "map_item", data, tenant=tenant_id)
    except RunFrameInvalid:
        raise  # an emitter bug, never a bus hiccup: fail loud
    except Exception as exc:  # noqa: BLE001 — notification only, state is durable
        logger.warning("map_item publish failed (run=%s step=%s): %s",
                       run_id, item.get("step_id"), exc)


__all__ = ["MAP_ITEM_STATUSES", "METRIC_STATUSES", "publish_map_item"]
