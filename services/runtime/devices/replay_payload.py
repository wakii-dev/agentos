"""The ``replay_web`` job's steps, loaded from the recording at dispatch time
(spec ``tax-reconciliation-onboarding`` R-5).

Harness mapping (rules §0): **Context** — ground the machine job in the taught
recording (``skill_recordings``), the one table recorded browser steps live in.

A workflow definition carries only ``recording_id`` + the step's fixed params; the
steps themselves are read here, when the job is queued, so

* re-recording a portal changes every step that references it, with no re-publish;
* one recording backs several steps that differ only by params (three tax codes);
* a step whose recording is gone fails with ``recording_missing`` — loudly, at
  the step, before anything is sent to a laptop.

The machine contract is unchanged (``apps/cowork/src-tauri/src/jobs.rs::payload``):
``steps``, ``dynamic_params``, ``origin``, ``recording_id``. ``{{runtime.X}}``
placeholders — the syntax the recording editor and the server replay write — are
substituted here through ``replay_engine._substitute`` (the one substitution), so
the extension, which only knows ``${X}``, never sees them; ``dynamic_params`` still
travels for any ``${X}`` the extension resolves itself and for the host's login
notice ("Đăng nhập … cho MST …").
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

#: Statuses a step must not replay. ``archived`` is a recording someone retired;
#: ``needs_rerecord`` is one the lifecycle flagged as broken.
_UNUSABLE_STATUSES: dict[str, str] = {
    "archived": "recording_missing",
    "needs_rerecord": "recording_needs_rerecord",
}

#: ``${X}`` — the placeholder the extension resolves (``steps.ts::resolveValue``).
_EXTENSION_PARAM_RE = re.compile(r"\$\{([a-zA-Z0-9_.-]+)\}")

#: Step fields a placeholder may sit in (the fields ``replay_engine`` substitutes).
_PARAM_FIELDS = ("value", "url")


class ReplayPayloadError(ValueError):
    """The recording cannot be turned into a job. ``reason`` is a bounded code."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


def _json(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return default if value is None else value


def _origin(url: Any) -> str | None:
    """``scheme://host[:port]`` of a web URL, else ``None``."""
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def _referenced_keys(steps: list[dict]) -> list[str]:
    """Every param key a step references, ``{{runtime.X}}`` and ``${X}``, in order."""
    from ..ai.spec_inputs import extract_recording_param_keys

    keys = list(extract_recording_param_keys(steps))
    for step in steps:
        for field in _PARAM_FIELDS:
            text = step.get(field)
            if isinstance(text, str):
                keys.extend(m.group(1) for m in _EXTENSION_PARAM_RE.finditer(text))
    return list(dict.fromkeys(keys))


def _run_scalars(run_inputs: Any, keys: list[str]) -> dict[str, str]:
    """Run-form values for the keys the recording references — and only those, so
    an unrelated run input never travels to a laptop."""
    if not isinstance(run_inputs, dict):
        return {}
    out: dict[str, str] = {}
    for key in keys:
        value = run_inputs.get(key)
        if isinstance(value, (str, int, float)) and not isinstance(value, bool):
            out[key] = str(value)
    return out


def _resolve_params(config: Any, steps: list[dict], fixed: dict[str, str],
                    run_inputs: Any) -> tuple[dict[str, str], list[str]]:
    from ..ai.spec_inputs import extract_recording_param_formats
    from ..recording_params import RecordingParamError, resolve_param_config

    referenced = _referenced_keys(steps)
    supplied = {**_run_scalars(run_inputs, referenced), **fixed}
    try:
        resolved = (resolve_param_config(
            config, supplied, formats=extract_recording_param_formats(steps))
            if config else dict(supplied))
    except RecordingParamError as exc:
        raise ReplayPayloadError("param_missing", f"Tham số bản ghi chưa đủ: {exc}") from exc
    missing = [key for key in referenced if not str(resolved.get(key, "")).strip()]
    if missing:
        raise ReplayPayloadError(
            "param_missing",
            "Bản ghi cần giá trị cho " + ", ".join(repr(k) for k in missing)
            + " nhưng bước không khai và lần chạy cũng không có.")
    return resolved, referenced


def _substituted(steps: list[dict], params: dict[str, str]) -> list[dict]:
    from ..replay_engine import _substitute

    out: list[dict] = []
    for step in steps:
        copy = dict(step)
        for field in _PARAM_FIELDS:
            if isinstance(copy.get(field), str):
                try:
                    copy[field] = _substitute(copy[field], params)
                except ValueError as exc:  # {{credentials.*}} or a missing key
                    raise ReplayPayloadError("param_invalid", str(exc)) from exc
        out.append(copy)
    return out


def replay_web_material(
    store: Any, connection: Any, *, tenant_id: str, recording_id: Any,
    fixed_params: Any = None, run_inputs: Any = None,
) -> dict[str, Any]:
    """``{steps, dynamic_params, origin}`` — the ``replay_web`` job's recording part.

    Tenant-scoped: a recording of another tenant is ``recording_missing``, exactly
    like one that does not exist (no oracle). Raises :class:`ReplayPayloadError`.
    """
    if not isinstance(recording_id, str) or not recording_id.strip():
        raise ReplayPayloadError(
            "recording_missing", "Bước chạy trên máy chưa gắn bản ghi thao tác nào.")
    if fixed_params is not None and not (isinstance(fixed_params, dict) and all(
            isinstance(k, str) and isinstance(v, str) for k, v in fixed_params.items())):
        raise ReplayPayloadError(
            "param_invalid", "`dynamic_params` của bước phải là {tên: chuỗi}.")
    row = store._fetchone(  # noqa: SLF001 — runtime store boundary
        connection,
        "SELECT recorded_steps, dynamic_param_config, target_url, status "
        "FROM skill_recordings WHERE id = ? AND tenant_id = ?",
        (recording_id.strip(), tenant_id))
    if row is None:
        raise ReplayPayloadError(
            "recording_missing",
            f"Không tìm thấy bản ghi thao tác {recording_id!r} — hãy ghi lại trên Cowork.")
    data = dict(row)
    status = str(data.get("status") or "")
    if status in _UNUSABLE_STATUSES:
        raise ReplayPayloadError(
            _UNUSABLE_STATUSES[status],
            f"Bản ghi thao tác {recording_id!r} đang ở trạng thái {status!r}, không chạy được.")
    steps = _json(data.get("recorded_steps"), [])
    if not isinstance(steps, list) or not steps or not all(isinstance(s, dict) for s in steps):
        raise ReplayPayloadError(
            "recording_missing", f"Bản ghi thao tác {recording_id!r} không có bước nào.")
    config = _json(data.get("dynamic_param_config"), [])
    resolved, referenced = _resolve_params(config, steps, dict(fixed_params or {}), run_inputs)
    origin = _origin(data.get("target_url")) or next(
        (o for o in (_origin(s.get("url")) for s in steps) if o), None)
    if origin is None:
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác {recording_id!r} không cho biết trang web nào (thiếu địa chỉ), "
            "máy không thể kiểm danh sách trang được phép.")
    # Fixed params always travel (the host names the login with them); run values
    # only for the keys the recording uses.
    dynamic = {k: resolved[k] for k in (*referenced, *(fixed_params or {})) if k in resolved}
    return {
        "steps": _substituted(steps, resolved),
        "dynamic_params": dynamic,
        "origin": origin,
    }




def refusal(exc: ReplayPayloadError) -> Exception:
    """The step failure for a recording that cannot run: non-retryable (waiting
    does not record a portal), typed, and naming the reason so the run page can
    say which step needs a recording (R-5)."""
    from temporalio.exceptions import ApplicationError

    return ApplicationError(
        f"{exc.reason}: {exc}", exc.reason, type="EdgeRecordingUnusable",
        non_retryable=True)


__all__ = ["ReplayPayloadError", "refusal", "replay_web_material"]
