"""``POST /devices/recordings`` — keep steps recorded on the person's own machine.

Spec `docs/specs/v3-device-execution.html` O-2, handoff
`docs/_handoff/v3-cowork-teach-device-done.md` IR-1(a). Harness component
(rules §0): **Context** — a taught recording is grounding data for a skill; the
reliability of replaying it comes from the deterministic step schema, not from a
model.

Why this route exists at all
----------------------------
A recording can already be created two ways, and neither fits "I recorded it in
my own tab":

* ``POST /{skill_id}/recordings/start`` spins up a **server-side** browser
  (`routes_recording.py` → ``BrowserRecorder``). That is the opposite of BYOT:
  the point of recording on the machine is that the sign-in, the OTP and the
  cookies stay there.
* ``PUT /{skill_id}/recordings/{recording_id}`` edits an **existing** row, so it
  cannot be the first save of a recording that has no row yet.

So this is the missing *create*: the machine sends the steps it captured, the
server starts no browser, and the row lands in ``skill_recordings`` — the one
table taught browser steps live in — with the same status (`draft`), the same
versioning rule and the same shape the Step Editor and the replay engine already
read. Nothing downstream learns that this recording came from a laptop.

What the server decides, and what the machine may not
-----------------------------------------------------
``tenant_id`` comes from the verified token (``tenant_of`` is fail-closed) and
``recorded_by``/``created_by`` from the caller's own identity — there is no input
for either, so a machine cannot file a recording into another tenant or under
somebody else's name. ``version`` is derived from the table (``MAX + 1``), and
``status`` is always ``draft``: promotion to ``tested``/``active`` stays with the
lifecycle module (`runtime/skills/recording_lifecycle.py`), which is where the
copy-on-write and upgrade-proposal rules live.

``steps`` is validated against ``RECORDED_STEPS_ARRAY_SCHEMA`` — the same schema
``recording_engine.stop()`` validates the server's own recordings with — and
rejected, never repaired: a step the replay engine cannot read must fail here,
loudly, while the person is still in front of the machine that produced it.
"""
from __future__ import annotations

import logging
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.session_recording_policy import login_boundary_seq
from ..runtime.skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA
from ..runtime.skills.recording_lifecycle import next_version
from ..runtime.devices import recording_effect, step_recordings
from .teams_session_store import get_teams_session_store
from ._devices_shapes import audit
from ._recording_shared import HttpTargetUrl
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_device_recordings")

router = APIRouter(tags=["devices"])

#: Upper bound on one recording. A portal flow is tens of steps; a payload with
#: thousands is either a loop that never stopped or an attempt to fill the table,
#: and refusing is cheaper than storing it and discovering that later.
MAX_STEPS = 1000

#: The permission every other ``skill_recordings`` writer resolves
#: (`routes_recording*.py`). Deliberately NOT ``devices.link``: what is being
#: written is a *recording*, so it is gated like a recording — a person who may
#: keep a recording from the Portal may keep the same recording from their
#: laptop, and one that may not, may not do it through this door either.
RECORDING_PERMISSION = "recording.manage"


class DeviceRecordingCreateBody(BaseModel):
    """Steps captured on the machine, plus who owns them.

    Exactly one owner must be named, because ``skill_recordings`` says so
    (`chk_skill_recordings_owner`): either a published ``skill_id``, or a
    provisional pair ``source_key`` + ``team_session_id`` for a recording taught
    before its skill exists (the teach wizard's case). ``extra="forbid"`` keeps
    ``tenant_id``, ``status`` and ``version`` server-decided.
    """

    model_config = ConfigDict(extra="forbid")

    steps: list[dict] = Field(min_length=1, max_length=MAX_STEPS)
    skill_id: str | None = Field(default=None, min_length=1, max_length=128)
    source_key: str | None = Field(default=None, min_length=1, max_length=128)
    team_session_id: str | None = Field(default=None, min_length=1, max_length=128)
    # R-4: the Dạy việc step this recording was made for. Both or neither; with
    # them the recording is bound to that step (`teach_step_recordings`).
    teach_session_id: str | None = Field(default=None, min_length=1, max_length=128)
    step_key: str | None = Field(default=None, min_length=1, max_length=128)
    name: str | None = Field(default=None, max_length=200)
    target_url: HttpTargetUrl | None = Field(default=None, max_length=2048)
    # TD-0674: the recorder's read/write classification, stored as given. Absent ⇒
    # NULL, which every reader treats as `write` (a pause before the commit point).
    effect: Literal["read", "write"] | None = None


class RecordingEffectBody(BaseModel):
    """The teacher's read/write classification of one recording (TD-0674)."""

    model_config = ConfigDict(extra="forbid")

    effect: Literal["read", "write"]


class StepBindingBody(BaseModel):
    """Attach an existing recording to a step of a Dạy việc session (R-4)."""

    model_config = ConfigDict(extra="forbid")

    teach_session_id: str = Field(min_length=1, max_length=128)
    step_key: str = Field(min_length=1, max_length=128)


def _get_store() -> Any:
    from .app import get_store as _get_store_impl

    return _get_store_impl()


def _validate_steps(steps: list[dict]) -> None:
    """Reject anything the replay engine could not read. 422, never a repair."""
    import jsonschema

    try:
        jsonschema.validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)
    except jsonschema.ValidationError as exc:
        # `exc.json_path` names the offending step, so the machine's log says
        # which step is wrong instead of "invalid recording".
        raise HTTPException(
            422,
            f"Các bước ghi được không đúng định dạng tại {exc.json_path}: "
            f"{exc.message}",
        ) from exc


def _teach_step(body: DeviceRecordingCreateBody) -> tuple[str, str] | None:
    """`(teach_session_id, step_key)` or None. Half a pair is a 400, and so is a
    second session id next to it: two session ids would make the binding a guess."""
    teach = (body.teach_session_id or "").strip() or None
    step_key = (body.step_key or "").strip() or None
    if bool(teach) != bool(step_key):
        raise HTTPException(400, "Cần cả `teach_session_id` lẫn `step_key` để gắn bản ghi vào bước.")
    if teach and (body.team_session_id or "").strip():
        raise HTTPException(
            400, "Chỉ gửi `teach_session_id` (phiên Dạy việc), không kèm `team_session_id`.")
    return (teach, step_key) if teach and step_key else None


def _resolve_owner(body: DeviceRecordingCreateBody) -> tuple[str | None, str | None, str | None]:
    """`(skill_id, source_key, team_session_id)` after the owner rule.

    Fail-loud on both halves of the rule: naming both owners is ambiguous (which
    one would a later reader trust?), and naming neither would hit a database
    CHECK as a 500 instead of telling the caller what is missing.

    A recording made FOR a Dạy việc step (R-4) is provisional under that session
    with the step as its source — so re-recording the same step versions up.
    """
    teach = _teach_step(body)
    skill_id = (body.skill_id or "").strip() or None
    source_key = (body.source_key or "").strip() or None
    session_id = (body.team_session_id or "").strip() or None
    if teach and not skill_id:
        session_id, source_key = teach[0], source_key or teach[1]
    if skill_id and (source_key or session_id):
        raise HTTPException(
            400,
            "Chỉ chọn MỘT chủ sở hữu: `skill_id` (kỹ năng đã có) hoặc "
            "`source_key` + `team_session_id` (bản ghi tạm của phiên dạy việc).",
        )
    if not skill_id and not (source_key and session_id):
        raise HTTPException(
            400,
            "Thiếu chủ sở hữu bản ghi: cần `skill_id`, hoặc cả `source_key` và "
            "`team_session_id`.",
        )
    return skill_id, source_key, session_id


def _assert_skill_exists(store: Any, connection: Any, *, skill_id: str,
                         tenant_id: str) -> None:
    """A recording must belong to a skill of the caller's own tenant.

    Without this the insert would fail on the foreign key (a 500), or — for a
    skill_id that exists in ANOTHER tenant — succeed and file the recording
    across the isolation boundary.
    """
    row = store._fetchone(
        connection, "SELECT id FROM skills WHERE id = ? AND tenant_id = ?",
        (skill_id, tenant_id))
    if row is None:
        raise HTTPException(404, f"Không tìm thấy kỹ năng {skill_id!r}.")


def _next_provisional_version(store: Any, connection: Any, *, tenant_id: str,
                              team_session_id: str, source_key: str) -> int:
    """``MAX + 1`` for a provisional recording.

    Mirrors the keys of `idx_skill_recordings_draft_source_version` (the unique
    index for rows with no skill yet), which is the same scope
    ``routes_recording.py::recording_stop`` versions a provisional recording by —
    a different scope here would let two writers mint the same version and lose
    one of them to the index.
    """
    row = store._fetchone(
        connection,
        "SELECT COALESCE(MAX(version), 0) AS mv FROM skill_recordings "
        "WHERE tenant_id = ? AND team_session_id = ? AND source_key = ?",
        (tenant_id, team_session_id, source_key))
    return int(dict(row or {}).get("mv") or 0) + 1


@router.post("/devices/recordings", status_code=201)
async def create_device_recording(
    body: DeviceRecordingCreateBody,
    p: Principal = Depends(require_permission(RECORDING_PERMISSION)),
) -> dict:
    """Persist a recording made in the person's own browser session. 201.

    No browser is started here — that is the whole point (O-2): the steps were
    captured on the machine, in the session the person is already signed in to,
    and this route only writes them down.

    ``session_phase_end`` is derived from the ``__login_phase_end`` marker the
    recorder inserted, through the one helper that owns that conversion
    (`session_recording_policy.login_boundary_seq`), so replay skips exactly the
    sign-in the person performed by hand and nothing else.
    """
    tenant_id, actor = tenant_of(p), p.username
    teach = _teach_step(body)
    skill_id, source_key, session_id = _resolve_owner(body)
    _validate_steps(body.steps)
    boundary = login_boundary_seq(body.steps)
    recording_id = f"rec_{uuid4().hex[:12]}"

    store = _get_store()
    with store._conn() as connection:
        if teach:
            _require_session(store, connection, tenant_id=tenant_id,
                             teach_session_id=teach[0], actor=actor)
        if skill_id:
            _assert_skill_exists(store, connection, skill_id=skill_id,
                                 tenant_id=tenant_id)
            version = next_version(store, skill_id=skill_id, tenant_id=tenant_id)
        else:
            version = _next_provisional_version(
                store, connection, tenant_id=tenant_id,
                team_session_id=str(session_id), source_key=str(source_key))
        store._exec(
            connection,
            "INSERT INTO skill_recordings "
            "(id, skill_id, tenant_id, name, version, current_version, "
            " recorded_steps, recorded_at, recorded_by, created_by, status, "
            " session_phase_end, team_session_id, source_key, target_url, effect) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,'draft',?,?,?,?,?)",
            (recording_id, skill_id, tenant_id, (body.name or "").strip(),
             version, version, store._json(body.steps), store._now(), actor,
             actor, boundary, session_id, source_key, body.target_url, body.effect),
        )
        if teach:
            step_recordings.bind(
                store, connection, tenant_id=tenant_id, teach_session_id=teach[0],
                step_key=teach[1], recording_id=recording_id, actor=actor,
                recorded_here=True)
        audit(store, connection, actor=f"user:{actor}",
              event_type="device.recording.saved", tenant_id=tenant_id,
              payload={"recording_id": recording_id, "skill_id": skill_id,
                       "source_key": source_key,
                       "team_session_id": session_id,
                       "teach_session_id": teach[0] if teach else None,
                       "step_key": teach[1] if teach else None,
                       "step_count": len(body.steps),
                       "session_phase_end": boundary, "effect": body.effect})
    logger.info("device recording saved id=%s skill=%s steps=%d boundary=%d",
                recording_id, skill_id or source_key, len(body.steps), boundary)
    return {"recording_id": recording_id, "skill_id": skill_id,
            "source_key": source_key, "team_session_id": session_id,
            "teach_session_id": teach[0] if teach else None,
            "step_key": teach[1] if teach else None,
            "version": version, "status": "draft",
            "step_count": len(body.steps), "session_phase_end": boundary}


def _require_session(store: Any, connection: Any, *, tenant_id: str,
                     teach_session_id: str, actor: str) -> None:
    """404 for a session that is not the caller's — never a binding to a session id
    somebody made up (the G-3 failure: a capture id filed as one), nor to a
    co-worker's draft in the same tenant.

    Owner rule = ``_teams_session.require_session`` (a session with an ``owner``
    is that person's; a legacy one without stays tenant-scoped), answered as 404
    rather than 403 so a session id is not an existence oracle across users."""
    # The ONE owner of `team_sessions` SQL is the session store (guarded by
    # test_teams_session_store_dsn_guard); `store`/`connection` stay in the
    # signature so callers keep their transaction for the binding itself.
    del store, connection
    session = get_teams_session_store().get_scoped(teach_session_id, tenant_id)
    owner = (session or {}).get("owner") if isinstance(session, dict) else None
    if session is None or (owner and owner != actor):
        raise HTTPException(404, f"Không tìm thấy phiên Dạy việc {teach_session_id!r}.")


@router.get("/devices/recordings/sessions/{teach_session_id}")
async def list_session_recordings(
    teach_session_id: str,
    p: Principal = Depends(require_permission(RECORDING_PERMISSION)),
) -> dict:
    """The recordings bound to each step of a Dạy việc session (R-4: the step
    shows "Đã ghi: N bước"; the list also offers recordings to reuse)."""
    tenant_id = tenant_of(p)
    store = _get_store()
    with store._conn() as connection:
        _require_session(store, connection, tenant_id=tenant_id,
                         teach_session_id=teach_session_id, actor=p.username)
        rows = step_recordings.list_for_session(
            store, connection, tenant_id=tenant_id, teach_session_id=teach_session_id)
    return {"teach_session_id": teach_session_id, "steps": [
        {"step_key": r["step_key"], "recording_id": r["recording_id"],
         "recorded_here": bool(r["recorded_here"]), "name": r.get("name") or "",
         "version": r.get("version"), "status": r.get("status"),
         "target_url": r.get("target_url"), "step_count": int(r.get("step_count") or 0),
         "effect": r.get("effect"),
         "recorded_at": _iso(r.get("recorded_at")), "bound_at": _iso(r.get("bound_at"))}
        for r in rows]}


@router.post("/devices/recordings/{recording_id}/attach")
async def attach_recording_to_step(
    recording_id: str, body: StepBindingBody,
    p: Principal = Depends(require_permission(RECORDING_PERMISSION)),
) -> dict:
    """Reuse an existing recording for another step (R-4: three tax codes, one
    portal recording). Replaces the step's previous binding. 404 for a session
    or recording outside the caller's tenant."""
    tenant_id, actor = tenant_of(p), p.username
    teach_session_id, step_key = body.teach_session_id.strip(), body.step_key.strip()
    if not teach_session_id or not step_key:
        raise HTTPException(400, "`teach_session_id` và `step_key` không được rỗng.")
    store = _get_store()
    with store._conn() as connection:
        _require_session(store, connection, tenant_id=tenant_id,
                         teach_session_id=teach_session_id, actor=actor)
        if step_recordings.recording_in_tenant(
                store, connection, tenant_id=tenant_id, recording_id=recording_id) is None:
            raise HTTPException(404, f"Không tìm thấy bản ghi {recording_id!r}.")
        binding = step_recordings.bind(
            store, connection, tenant_id=tenant_id, teach_session_id=teach_session_id,
            step_key=step_key, recording_id=recording_id, actor=actor, recorded_here=False)
        audit(store, connection, actor=f"user:{actor}",
              event_type="device.recording.attached", tenant_id=tenant_id,
              payload=binding)
    return binding


@router.put("/devices/recordings/{recording_id}/effect")
async def set_recording_effect(
    recording_id: str, body: RecordingEffectBody,
    p: Principal = Depends(require_permission(RECORDING_PERMISSION)),
) -> dict:
    """The teacher classifies a recording read or write (TD-0674, the Teach form).
    `read` on a frozen recording is a 409 (re-record or edit it: a new draft);
    `write` — tightening — is always allowed. 404 outside the caller's tenant."""
    tenant_id, actor = tenant_of(p), p.username
    store = _get_store()
    with store._conn() as connection:
        try:
            changed = recording_effect.set_effect(
                store, connection, tenant_id=tenant_id, recording_id=recording_id,
                effect=body.effect)
        except recording_effect.RecordingEffectError as exc:
            raise HTTPException(404 if exc.reason == "not_found" else 409, str(exc)) from exc
        audit(store, connection, actor=f"user:{actor}",
              event_type="recording.effect_changed", tenant_id=tenant_id,
              payload={"recording_id": recording_id, "from": changed["from"],
                       "to": body.effect})
    return {"recording_id": recording_id, "effect": body.effect}


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (value or None)


__all__ = ["MAX_STEPS", "RECORDING_PERMISSION", "router"]
