"""Run-stream frames both doors render the same way (spec teach-recorded-workflow-e2e
D-13 / R-16): ``map_item``, ``awaiting_login``, ``run_result``.

The ONE validated publisher. Every emitter reaches it — directly
(:func:`publish_run_frame`, the map fan-out) or through ``Store.audit`` (which routes
these three event types here instead of publishing the raw audit payload), so a frame
on ``runs:{run_id}`` always matches its closed contract shape (``RunMapItemEvent`` /
``RunAwaitingLoginEvent`` / ``RunResultEvent``) or is refused loudly. Light on purpose
(no FastAPI import): the Temporal worker calls it too. Split out of ``routes_streams``.
"""
from __future__ import annotations

import re
from typing import Any

from .sse_bus import sse_bus, topic_run_events

_MAP_ITEM_STATUS = ("pending", "running", "ok", "failed", "awaiting_login", "account_mismatch")
_NARRATIVE_STATUS = ("verified", "held", "none")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
#: kind → (required keys, optional keys) — mirrors the OpenAPI schemas (closed objects).
RUN_FRAME_KEYS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "map_item": (frozenset({"step_id", "index", "total", "status"}),
                 frozenset({"child_step_id", "row_label"})),
    "awaiting_login": (frozenset({"step_id", "origin", "profile_mode"}),
                       frozenset({"job_id", "row_label", "profile_key"})),
    "run_result": (frozenset({"run_id", "narrative_status"}), frozenset()),
}


class RunFrameInvalid(ValueError):
    """A run-stream frame that does not match its contract shape (never published)."""


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _check_run_frame(run_id: str, kind: str, data: dict[str, Any]) -> None:
    if kind not in RUN_FRAME_KEYS:
        raise RunFrameInvalid(f"unknown run frame kind {kind!r}")
    required, optional = RUN_FRAME_KEYS[kind]
    keys = set(data)
    if missing := required - keys:
        raise RunFrameInvalid(f"{kind}: missing {sorted(missing)}")
    if extra := keys - required - optional:
        raise RunFrameInvalid(f"{kind}: unexpected {sorted(extra)}")
    for key in ("child_step_id", "row_label", "job_id"):
        if data.get(key) is not None and not isinstance(data[key], str):
            raise RunFrameInvalid(f"{kind}: {key} must be a string or null")
    if kind == "map_item":
        index, total = data["index"], data["total"]
        ok = (_is_text(data["step_id"]) and isinstance(index, int) and isinstance(total, int)
              and not isinstance(index, bool) and 0 <= index < total
              and data["status"] in _MAP_ITEM_STATUS)
    elif kind == "awaiting_login":
        mode, key = data["profile_mode"], data.get("profile_key")
        ok = (_is_text(data["step_id"]) and _is_text(data["origin"])
              and (mode, key is None) in (("default", True), ("isolated", False))
              and (key is None or bool(_SHA256_HEX.match(str(key)))))
    else:
        ok = data["run_id"] == run_id and data["narrative_status"] in _NARRATIVE_STATUS
    if not ok:
        raise RunFrameInvalid(f"{kind}: payload does not match its contract shape")


def publish_run_frame(run_id: str, kind: str, data: dict[str, Any], *,
                      tenant: str | None = None) -> int:
    """Validate, then publish one ``map_item`` / ``awaiting_login`` / ``run_result``
    frame on the run's stream → the frame's event id (``Last-Event-ID``).

    Emitters (map fan-out, device login gate, run summary) call this instead of
    ``sse_bus.publish_sync`` so both doors receive the exact contract shape. An
    isolated profile must carry its sha256 ``profile_key``; a default one carries
    none (the key never names an account)."""
    _check_run_frame(run_id, kind, data)
    return sse_bus.publish_sync(topic_run_events(run_id), kind, dict(data),
                                run_id=run_id, tenant=tenant)


def publish_run_event(run_id: str, event_type: str, data: dict[str, Any], *,
                      tenant: str | None = None) -> dict[str, Any]:
    """``Store.audit``'s run-topic fan-out → the data it published. One of the three
    contract kinds goes through :func:`publish_run_frame` WITHOUT the audit extras
    (``actor``; ``run_id`` unless the shape requires it — the shapes are closed);
    any other event keeps the legacy envelope (``run_id`` added, published as is)."""
    if event_type in RUN_FRAME_KEYS:
        required, optional = RUN_FRAME_KEYS[event_type]
        frame = {k: v for k, v in data.items() if k in required | optional}
        if "run_id" in required:
            frame.setdefault("run_id", run_id)
        publish_run_frame(run_id, event_type, frame, tenant=tenant)
        return frame
    data = {**data, "run_id": data.get("run_id", run_id)}
    sse_bus.publish_sync(topic_run_events(run_id), event_type, data, run_id=run_id,
                         tenant=tenant)
    return data


__all__ = ["RUN_FRAME_KEYS", "RunFrameInvalid", "publish_run_event", "publish_run_frame"]
