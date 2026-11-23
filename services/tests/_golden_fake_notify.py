"""``notify_send`` on the FPT Chat double of the offline golden engine (split out of
``_golden_fake_engine`` for its size budget; behaviour unchanged)."""
from __future__ import annotations

from typing import Any


def notify_double(engine: Any, run: dict, step: dict) -> Any:
    """``notify_send`` on the FPT Chat double; a refusal is the activity's LAST attempt
    (no retry offline) and follows its rule 12 (``config.on_failure``)."""
    from services.runtime.activities.notify_send import (
        ON_FAILURE_REPORT, _on_failure, _receipt,
    )

    config = step.get("config") or {}
    outcome = engine.notify(engine._state[run["run_id"]]["vars"]) if engine.notify else "sent"
    engine.notified.append({"run_id": run["run_id"], "step_id": step["id"], **config,
                            "outcome": outcome})
    field = str(((config.get("digest") or {}).get("report_field")) or "")
    if outcome == "sent":
        # a digest naming report_field always answers failed_rows (hr-07b, B 2026-11-23)
        return _receipt("sent", channel=config.get("channel"), failed_rows=[]) if field else None
    if _on_failure(config) != ON_FAILURE_REPORT:
        raise RuntimeError(f"NOTIFY_SEND_FAILED: {outcome}")
    extra = {}
    if field:  # every row of the refused step, as the activity reports them
        from services.runtime.executor import _resolve_value

        items = _resolve_value((step.get("inputs") or {}).get("items"),
                               engine._state[run["run_id"]]["vars"]) or []
        items = items.get("records", []) if isinstance(items, dict) else items
        extra["failed_rows"] = [{field: r.get(field), "error": f"NOTIFY_SEND_FAILED:{outcome}"}
                                for r in items]
    return _receipt("failed", channel=config.get("channel"), error="NOTIFY_SEND_FAILED",
                    outcome=outcome, recipients_count=1, message_id=None, **extra)


__all__ = ["notify_double"]
