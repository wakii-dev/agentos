"""``/devices/test-replays`` — "Chạy thử bước này" (spec teach-recorded-workflow-e2e
R-6 / D-6; contract ``create_device_test_replay`` / ``get_device_test_replay``).

Harness: **Validation** (expected ↔ actual diff, deterministic) + **Orchestration**
(an ``edge_jobs`` row of kind ``replay_test`` — never a ``runs`` row). The behaviour
lives in ``services/runtime/devices/replay_test.py``; this module maps HTTP to it.

Access (default-DENY): ``devices.link`` (a test replay runs on the caller's own
machine) AND ownership of the teach session — answered 404 like
``routes_device_recordings._require_session`` (the ONE owner rule for teach
sessions), so a session id is not an existence oracle. Errors ride the ``{detail}``
envelope: ``422`` = ``CodedFieldError`` items (``param_invalid`` / ``param_missing`` /
``recording_invalid``), ``409`` = ``detail: "<code>"``. Audit ``edge.test_replay.run``.
Reads: the latest replay per step of a session (``list_device_test_replays``) and the
failing-step screenshot streamed through the API (``get_device_test_replay_screenshot``,
key taken from the stored row, ``Cache-Control: private, no-store``).
Mounted through ``routes_devices`` (one ``/devices`` router), no ``/api`` prefix.
"""
from __future__ import annotations

from typing import Any, Union

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from ..runtime import teach_events
from ..runtime.devices import replay_test
from ._device_permissions import DEVICES_LINK
from ._device_recording_access import require_recording
from ._devices_shapes import audit
from .auth import Principal, require_permission, tenant_of
from .routes_device_recordings import _require_session

router = APIRouter(tags=["devices"])

#: ``CodedFieldError.reason`` vocabulary (contract); anything else is not echoed.
_FIELD_REASONS = frozenset({"type", "enum", "min", "max", "format", "relative", "required",
                            "duplicate", "bind", "check"})

Scalar = Union[StrictStr, StrictInt, StrictFloat, StrictBool]


class DeviceTestReplayCreateBody(BaseModel):
    """``DeviceTestReplayCreate``."""

    model_config = ConfigDict(extra="forbid")

    teach_session_id: str = Field(min_length=1, max_length=128)
    step_key: str = Field(min_length=1, max_length=128)
    recording_id: str = Field(min_length=1, max_length=128)
    device_id: str | None = Field(default=None, pattern="^dev_[0-9a-f]{8,32}$")
    sample: dict[str, Scalar] | None = None
    param_set_row_key: str | None = Field(default=None, max_length=64)


def _get_store() -> Any:
    from .app import get_store
    return get_store()


def _http(exc: replay_test.TestReplayError) -> HTTPException:
    if exc.status == 422:
        item: dict[str, Any] = {"loc": ["body", "sample", exc.key] if exc.key else ["body"],
                                "msg": str(exc), "type": exc.reason}
        if exc.key:
            item["key"] = exc.key
        if exc.detail in _FIELD_REASONS:
            item["reason"] = exc.detail
        return HTTPException(422, [item])
    if exc.status == 409:
        return HTTPException(409, exc.reason)
    return HTTPException(exc.status, str(exc))


def _require_replay_owner(store: Any, connection: Any, *, tenant_id: str,
                          test_replay_id: str, actor: str) -> None:
    """404 unless the caller owns the replay's teach session — checked BEFORE
    ``replay_test.get``, whose settle-on-read writes (review DEV-12)."""
    session_id = replay_test.session_of(store, connection, tenant_id=tenant_id,
                                        test_replay_id=test_replay_id)
    _require_session(store, connection, tenant_id=tenant_id, teach_session_id=session_id,
                     actor=actor)


@router.post("/devices/test-replays", status_code=202)
async def create_device_test_replay(
    body: DeviceTestReplayCreateBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Queue a test replay of one recording on the caller's own machine. 202."""
    tenant_id, actor = tenant_of(p), p.username
    store = _get_store()
    try:
        with store._conn() as connection:
            _require_session(store, connection, tenant_id=tenant_id,
                             teach_session_id=body.teach_session_id, actor=actor)
            require_recording(store, connection, tenant_id=tenant_id,
                              recording_id=body.recording_id, actor=actor)
            view = replay_test.create(
                store, connection, tenant_id=tenant_id, user_sub=actor,
                teach_session_id=body.teach_session_id, step_key=body.step_key,
                recording_id=body.recording_id, device_id=body.device_id,
                sample=dict(body.sample or {}), param_set_row_key=body.param_set_row_key)
            audit(store, connection, actor=f"user:{actor}", event_type="edge.test_replay.run",
                  tenant_id=tenant_id,
                  payload={"test_replay_id": view["test_replay_id"], "job_id": view["job_id"],
                           "teach_session_id": body.teach_session_id,
                           "step_key": body.step_key, "recording_id": body.recording_id,
                           "recording_version": view["recording_version"],
                           # keys only — sample values are business data
                           "param_keys": sorted(view.get("params") or {})})
            # R-1: both doors see "running the test" (and later `test_replay.done`).
            event = teach_events.append_in_tx(
                connection, session_id=body.teach_session_id, kind="test_replay.started",
                payload={"test_replay_id": view["test_replay_id"], "step_key": body.step_key,
                         "verdict": "pending"},
                door=teach_events.current_door(), tenant_id=tenant_id, missing_ok=True)
    except replay_test.TestReplayError as exc:
        raise _http(exc) from exc
    teach_events.publish(event)
    return view


@router.get("/devices/test-replays/{test_replay_id}")
async def get_device_test_replay(
    test_replay_id: str = Path(pattern="^etr_[0-9a-f]{8,32}$"),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """One test replay, ``stale`` computed now. Owner of the teach session only."""
    tenant_id = tenant_of(p)
    store = _get_store()
    try:
        with store._conn() as connection:
            _require_replay_owner(store, connection, tenant_id=tenant_id,
                                  test_replay_id=test_replay_id, actor=p.username)
            view = replay_test.get(store, connection, tenant_id=tenant_id,
                                   test_replay_id=test_replay_id)
    except replay_test.TestReplayError as exc:
        raise _http(exc) from exc
    return view


@router.get("/devices/test-replays")
async def list_device_test_replays(
    teach_session_id: str = Query(min_length=1, max_length=128),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """``DeviceTestReplayList`` — the newest test replay of every step of a session."""
    tenant_id = tenant_of(p)
    store = _get_store()
    try:
        with store._conn() as connection:
            _require_session(store, connection, tenant_id=tenant_id,
                             teach_session_id=teach_session_id, actor=p.username)
            items = replay_test.list_latest(store, connection, tenant_id=tenant_id,
                                            teach_session_id=teach_session_id)
    except replay_test.TestReplayError as exc:
        raise _http(exc) from exc
    return {"items": items}


@router.get("/devices/test-replays/{test_replay_id}/screenshot")
async def get_device_test_replay_screenshot(
    test_replay_id: str = Path(pattern="^etr_[0-9a-f]{8,32}$"),
    seq: int | None = Query(default=None, ge=0),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> Response:
    """The JPEG the machine took at step ``seq`` (default: the failing step). Owner only;
    no screenshot / object gone ⇒ 404. Never a presigned URL — bytes through the API."""
    tenant_id = tenant_of(p)
    store = _get_store()
    try:
        with store._conn() as connection:
            _require_replay_owner(store, connection, tenant_id=tenant_id,
                                  test_replay_id=test_replay_id, actor=p.username)
            view = replay_test.get(store, connection, tenant_id=tenant_id,
                                   test_replay_id=test_replay_id)
    except replay_test.TestReplayError as exc:
        raise _http(exc) from exc
    key = replay_test.screenshot_key(view, tenant_id=tenant_id, seq=seq)
    body = replay_test.read_screenshot(key) if key else None
    if not body:
        raise HTTPException(404, "Bước này không có ảnh chụp màn hình.")
    return Response(content=body, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store"})


__all__ = ["router"]
