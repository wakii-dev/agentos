"""(teach session, step) → recording bindings (spec ``tax-reconciliation-onboarding``
R-4 / G-3). Table: ``migrations/teach_step_recordings.py``.

Harness mapping (rules §0): **Context** — the explicit key that ties a recording
made on a person's machine to the step of the Dạy việc draft it was made for.
Before this, Cowork filed a recording under the extension's capture id as
``team_session_id`` and the proposal binding matched on that column, so a
machine recording could never meet its step. Binding by an explicit
``(teach_session_id, step_key)`` pair replaces the guess with a key; one
recording may back several steps (same portal, different params).

Every function takes the caller's tenant and filters by it — the tenant is an
isolation boundary, never something a request body may name.
"""
from __future__ import annotations

from typing import Any

from .recording_effect import EFFECTS  # the column's ONE vocabulary (re-exported)


class StepRecordingError(ValueError):
    """A request that cannot be honoured. ``reason`` is a bounded code
    (``recording_invalid`` for a step-list save); ``field_reason`` / ``key`` name what
    was wrong (``CodedFieldError.reason`` / ``.key``)."""

    def __init__(self, reason: str, message: str, *, field_reason: str | None = None,
                 key: str | None = None) -> None:
        self.reason, self.field_reason, self.key = reason, field_reason, key
        super().__init__(message)


def recording_in_tenant(store: Any, connection: Any, *, tenant_id: str,
                        recording_id: str) -> dict | None:
    """``{id, status, skill_id, team_session_id, recorded_by}`` of a recording in the
    tenant, else None.
    ``skill_id`` NULL + a ``team_session_id`` = a provisional teach recording, which
    belongs to that session's owner (the caller applies the owner rule)."""
    row = store._fetchone(  # noqa: SLF001
        connection,
        "SELECT id, status, skill_id, team_session_id, recorded_by FROM skill_recordings "
        "WHERE id = ? AND tenant_id = ?", (recording_id, tenant_id))
    return dict(row) if row else None


def bind(store: Any, connection: Any, *, tenant_id: str, teach_session_id: str,
         step_key: str, recording_id: str, actor: str, recorded_here: bool) -> dict:
    """Point ``step_key`` of the session at ``recording_id`` (replaces a prior one)."""
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO teach_step_recordings (tenant_id, teach_session_id, step_key, "
        "recording_id, recorded_here, bound_by, bound_at) VALUES (?,?,?,?,?,?,NOW()) "
        "ON CONFLICT (tenant_id, teach_session_id, step_key) DO UPDATE SET "
        "recording_id = EXCLUDED.recording_id, recorded_here = EXCLUDED.recorded_here, "
        "bound_by = EXCLUDED.bound_by, bound_at = NOW()",
        (tenant_id, teach_session_id, step_key, recording_id, recorded_here, actor))
    _recording_saved_event(store, connection, tenant_id=tenant_id,
                           teach_session_id=teach_session_id, step_key=step_key,
                           recording_id=recording_id)
    return {"teach_session_id": teach_session_id, "step_key": step_key,
            "recording_id": recording_id, "recorded_here": recorded_here}


def _recording_saved_event(store: Any, connection: Any, *, tenant_id: str,
                           teach_session_id: str, step_key: str, recording_id: str) -> None:
    """Spec teach-recorded-workflow-e2e D-13 (T-6): a step now points at a recording
    version ⇒ one ``recording.saved`` event in the binding's transaction. The wake-up
    is sent before the caller commits (this function does not own the transaction);
    the session stream re-reads Postgres until the row is visible, so it is never lost."""
    from services.runtime import teach_events

    row = store._fetchone(  # noqa: SLF001
        connection, "SELECT version FROM skill_recordings WHERE id = ? AND tenant_id = ?",
        (recording_id, tenant_id))
    version = int(dict(row)["version"] or 1) if row else 1
    event = teach_events.append_in_tx(
        connection, session_id=teach_session_id, kind="recording.saved", tenant_id=tenant_id,
        door=teach_events.current_door(), missing_ok=True,
        payload={"recording_id": recording_id, "version": max(version, 1),
                 "step_key": step_key})
    teach_events.publish(event)


def list_for_session(store: Any, connection: Any, *, tenant_id: str,
                     teach_session_id: str) -> list[dict]:
    """Every bound step of a session, with what the step shows ("Đã ghi: N bước")."""
    rows = store._fetchall(  # noqa: SLF001
        connection,
        "SELECT b.step_key, b.recording_id, b.recorded_here, b.bound_at, r.name, "
        "r.version, r.status, r.target_url, r.recorded_at, r.effect, "
        "jsonb_array_length(r.recorded_steps) AS step_count "
        "FROM teach_step_recordings b JOIN skill_recordings r "
        "ON r.id = b.recording_id AND r.tenant_id = b.tenant_id "
        "WHERE b.tenant_id = ? AND b.teach_session_id = ? ORDER BY b.step_key",
        (tenant_id, teach_session_id))
    return [dict(row) for row in rows]


def bindings_for_session(store: Any, connection: Any, *, tenant_id: str,
                         teach_session_id: str) -> dict[str, str]:
    """``{step_key: recording_id}`` for a session — what proposal binding reads."""
    rows = store._fetchall(  # noqa: SLF001
        connection,
        "SELECT step_key, recording_id FROM teach_step_recordings "
        "WHERE tenant_id = ? AND teach_session_id = ?",
        (tenant_id, teach_session_id))
    return {dict(row)["step_key"]: dict(row)["recording_id"] for row in rows}


def rebind_recording(store: Any, connection: Any, *, tenant_id: str, from_recording_id: str,
                     to_recording_id: str) -> int:
    """Every teach step bound to ``from_recording_id`` now points at its new version
    (spec teach-recorded-workflow-e2e R-3: saving the step list mints a version and the
    step must follow it, or its card and its test replay would read the old one)."""
    cur = store._exec(  # noqa: SLF001
        connection,
        "UPDATE teach_step_recordings SET recording_id = ?, bound_at = NOW() "
        "WHERE tenant_id = ? AND recording_id = ?",
        (to_recording_id, tenant_id, from_recording_id))
    return int(getattr(cur, "rowcount", 0) or 0)


# ── step list (R-3 / R-4): what a save may change, validated before any write ──



def derive_effect(steps: list[dict]) -> str | None:
    """The recording's read/write class from its steps' ``effect`` (MCP R-13, per step in
    the teach step list): ``write`` if any step writes, ``read`` when every step is
    classified ``read``, else ``None`` — unclassified, which R-13 treats as a write."""
    effects = [s.get("effect") for s in steps
               if isinstance(s, dict) and s.get("action") != "__login_phase_end"]
    if "write" in effects:
        return "write"
    return "read" if effects and all(e == "read" for e in effects) else None


def recording_effect_of(stored: Any, steps: list[dict]) -> str | None:
    """The class an existing recording has: its stored ``skill_recordings.effect`` (the
    recorder's / Teach form's, TD-0674) when set, else :func:`derive_effect` of its
    steps. ``None`` = unclassified ⇒ write (``recording_effect.effect_of``)."""
    return stored if stored in EFFECTS else derive_effect(steps)


def submit_point(steps: list[dict], recording_id: str = "") -> int | None:
    """``seq`` the machine pauses before (``write_approvals.commit_point`` — the ONE
    algorithm, never re-implemented), or ``None`` when the recording has none."""
    from .replay_payload import ReplayPayloadError
    from .write_approvals import commit_point, replayed_steps

    try:
        return commit_point(replayed_steps(steps), recording_id=recording_id)
    except ReplayPayloadError:
        return None


def _invalid(message: str, *, reason: str, key: str | None = None) -> StepRecordingError:
    return StepRecordingError("recording_invalid", message, field_reason=reason, key=key)


def _remap_refs(config: Any, old_steps: list[dict], seq_map: dict[int, int]) -> Any:
    """A v2 schema with every ``bind``/``check`` moved to its step's new ``seq``; a bound
    step that was deleted refuses the save by name. A legacy list has no ``seq`` (its
    placeholders travel inside the steps) and is returned unchanged."""
    from ..recording_params import normalize_schema

    if not isinstance(config, dict):
        return config
    schema = normalize_schema(config, steps=old_steps)
    for param in schema["params"]:
        for kind in ("bind", "check"):
            ref = param.get(kind)
            if not isinstance(ref, dict):
                continue
            if ref.get("step_seq") not in seq_map:
                raise _invalid(
                    f"Bước {ref.get('step_seq')} đang gắn tham số {param['key']!r} ({kind}) "
                    "nên không xoá được — bỏ tham số trước.", reason=kind, key=param["key"])
            param[kind] = {**ref, "step_seq": seq_map[ref["step_seq"]]}
    return schema


#: A broken ``screenshot`` field → the editor's own wording (spec recording-screenshot-evidence
#: R-1, = ``ScreenshotStepCells.tsx``); any other schema break keeps the schema's message.
_SCREENSHOT_FIELD_REASONS: dict[str, str] = {
    "name": "tên ảnh chỉ gồm chữ thường không dấu, số và dấu gạch nối, bắt đầu bằng chữ, "
            "tối đa 63 ký tự.",
    "scope": "vùng chụp phải là cả trang, phần đang hiện trên màn hình hoặc một vùng trên trang.",
    "selectors": "chụp một vùng cần dấu nhận biết của vùng đó.",
    "mask": "mỗi vùng che cần một dấu nhận biết hợp lệ.",
}


def _schema_reason(steps: list, exc: Any) -> str:
    """A schema error as a reason naming the step by its ``seq`` (and, for a screenshot
    field, what to fix) instead of a JSON path only."""
    path = list(exc.absolute_path)
    idx = path[0] if path and isinstance(path[0], int) else None
    step = steps[idx] if idx is not None and isinstance(steps[idx], dict) else None
    if step is None:
        return f"Bước ghi sai định dạng tại {exc.json_path}: {exc.message}"
    field = path[1] if len(path) > 1 else None
    if field is None and exc.validator == "required" and isinstance(exc.instance, dict):
        field = next((k for k in exc.validator_value if k not in exc.instance), None)
    reason = _SCREENSHOT_FIELD_REASONS.get(field) if step.get("action") == "screenshot" else None
    return (f"Bước {step.get('seq', idx)}: {reason}" if reason else
            f"Bước {step.get('seq', idx)} sai định dạng tại {exc.json_path}: {exc.message}")


def _validate_steps(steps: list, schema: dict) -> None:
    import jsonschema

    try:
        jsonschema.validate(steps, schema)
    except jsonschema.ValidationError as exc:
        raise _invalid(_schema_reason(steps, exc), reason="format") from exc


def check_screenshot_steps(steps: list) -> None:
    """ONLY the ``screenshot`` rules (spec recording-screenshot-evidence R-1): each
    screenshot step valid per ``RECORDED_STEP_SCHEMA`` (name pattern, scope, selectors
    when ``element``, mask shape) + names unique per recording. Other steps are not
    looked at — a save path that never schema-checked its list keeps accepting it.
    Raises ``StepRecordingError("recording_invalid")`` whose message names the step."""
    from ..skill_types._schemas import RECORDED_STEP_SCHEMA, duplicate_screenshot_names

    shots = [s for s in steps or [] if isinstance(s, dict) and s.get("action") == "screenshot"]
    _validate_steps(shots, {"type": "array", "items": RECORDED_STEP_SCHEMA})
    for name in duplicate_screenshot_names(shots):
        seqs = [s.get("seq") for s in shots if s.get("name") == name]
        raise _invalid(f"Bước {seqs[1]}: tên ảnh {name!r} đã dùng cho bước chụp {seqs[0]} — "
                       "mỗi ảnh cần một tên riêng.", reason="duplicate", key=name)


def check_recorded_steps(steps: list) -> None:
    """The step-list editor's client list: the WHOLE ``RECORDED_STEPS_ARRAY_SCHEMA`` (as
    before this spec) + :func:`check_screenshot_steps`."""
    from ..skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA

    _validate_steps(steps, RECORDED_STEPS_ARRAY_SCHEMA)
    check_screenshot_steps(steps)


#: What the step-list editor may change on a kept step (R-3): its read/write class and
#: the "this step sends the form" mark. Everything else is what was RECORDED.
EDITABLE_STEP_FIELDS: frozenset[str] = frozenset({"effect", "submits"})


def _kept_step(recorded: dict, edited: dict, seq: int) -> dict:
    """A kept step rebuilt from the STORED version (review DEV-8): the client contributes
    only :data:`EDITABLE_STEP_FIELDS`; a recorded field it sends with another value
    (action, selectors, url, value, …) is refused by name — a save never replays
    something that was not recorded. A field it leaves out keeps its recorded value."""
    changed = sorted(k for k, v in edited.items()
                     if k not in EDITABLE_STEP_FIELDS and k != "seq" and recorded.get(k) != v)
    if changed:
        raise _invalid(f"Bước {recorded['seq']}: chỉ sửa được hiệu ứng và bước gửi; "
                       f"{', '.join(changed)} là dữ liệu đã ghi — ghi lại nếu cần đổi.",
                       reason="format")
    return {**recorded, **{k: edited[k] for k in EDITABLE_STEP_FIELDS if k in edited},
            "seq": seq}


def prepare_step_list(old_steps: list[dict], new_steps: Any, *, config: Any,
                      recording_id: str = "", old_effect: str | None = None) -> dict:
    """Validate an edited step list (delete / reorder / per-step ``effect`` + ``submits``)
    against the version it edits; returns ``{steps, config, seq_map, submit_seq, effect,
    session_phase_end}`` or raises ``StepRecordingError("recording_invalid")``.

    * every kept step names an EXISTING ``seq`` once (the editor removes and reorders, it
      does not invent steps); steps are renumbered in their new order and every parameter
      ``bind``/``check`` follows its step;
    * the recording's R-13 commit point (unless it is classified ``read``) must survive:
      deleting the step the machine pauses before is refused, never re-guessed;
    * a recording classified ``write`` must still have a commit point.

    ``old_effect`` is the edited row's stored ``skill_recordings.effect`` (the recorder's
    or the Teach form's class, TD-0674); when set it wins over the old steps' own marks."""
    from ..session_recording_policy import login_boundary_seq

    if not isinstance(new_steps, list) or not new_steps:
        raise _invalid("Bản ghi phải còn ít nhất một bước.", reason="required")
    check_recorded_steps(new_steps)
    old_seqs = [s["seq"] for s in old_steps if isinstance(s, dict) and isinstance(s.get("seq"), int)]
    kept = [s["seq"] for s in new_steps]
    if len(set(kept)) != len(kept) or not set(kept) <= set(old_seqs):
        raise _invalid("Danh sách bước chỉ được xoá / sắp lại bước của bản ghi này "
                       "(seq lạ hoặc trùng).", reason="duplicate")
    old_by_seq = {s["seq"]: s for s in old_steps
                  if isinstance(s, dict) and isinstance(s.get("seq"), int)}
    bad = [s["seq"] for s in new_steps if s.get("effect") not in (None, *EFFECTS)]
    if bad:
        raise _invalid(f"Bước {bad[0]}: hiệu ứng phải là read hoặc write.", reason="enum")
    old_commit = (None if recording_effect_of(old_effect, old_steps) == "read"
                  else submit_point(old_steps, recording_id))
    if old_commit is not None and old_commit not in kept:
        raise _invalid(f"Bước {old_commit} là bước gửi (điểm xác nhận R-13) nên không xoá "
                       "được — ghi lại bản ghi nếu quy trình đã đổi.", reason="check")
    start = min(old_seqs) if old_seqs else 0
    seq_map = {old: start + i for i, old in enumerate(kept)}
    steps = [_kept_step(old_by_seq[step["seq"]], step, seq_map[step["seq"]])
             for step in new_steps]
    check_screenshot_steps(steps)  # the SAVED list (a kept step is the stored one, R-1)
    effect = derive_effect(steps)
    submit_seq = submit_point(steps, recording_id) if effect != "read" else None
    if effect == "write" and submit_seq is None:
        raise _invalid("Bản ghi có bước ghi nhưng không còn bước gửi sau khi điền biểu mẫu.",
                       reason="check")
    return {"steps": steps, "config": _remap_refs(config, old_steps, seq_map),
            "seq_map": seq_map, "submit_seq": submit_seq, "effect": effect,
            "session_phase_end": login_boundary_seq(steps)}


__all__ = [
    "EDITABLE_STEP_FIELDS",
    "EFFECTS",
    "StepRecordingError",
    "bind",
    "bindings_for_session",
    "check_recorded_steps",
    "check_screenshot_steps",
    "derive_effect",
    "submit_point",
    "list_for_session",
    "prepare_step_list",
    "rebind_recording",
    "recording_effect_of",
    "recording_in_tenant",
]
