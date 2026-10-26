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
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .recording_effect import effect_of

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

#: R-8 — the recorded action that reads one result field back after a form submit.
READ_TEXT_ACTION = "read_text"
#: The recorded action that downloads a file (``apps/cowork-extension/src/record.ts``,
#: ``Page.downloadWillBegin``). A job with one needs ``payload.download_dir`` (TD-1135).
DOWNLOAD_ACTION = "download"
#: H1: the page's HTML saved as a file through the SAME download watcher ⇒ same
#: ``download_dir``. :data:`ARTIFACT_ACTIONS` = steps whose outcome is an uploaded file.
CAPTURE_PAGE_ACTION = "capture_page"
ARTIFACT_ACTIONS: frozenset[str] = frozenset({DOWNLOAD_ACTION, CAPTURE_PAGE_ACTION})
NAVIGATE_ACTION = "navigate"
#: Steps up to this marker are the person's own sign-in, never replayed (``replayStartIndex``).
LOGIN_PHASE_END_ACTION = "__login_phase_end"
#: ``PolicyPackGrant.mode`` the host accepts a write into (``enforcer.rs``: a write
#: into a ``read`` grant is ``grant_miss``).
WRITE_GRANT_MODE = "read_write"
#: Output names ``edge_dispatch`` already returns; a read-back field may not shadow one.
#: :func:`download_target` refusals that describe the person's MACHINE (its grants and
#: capabilities), not the recording: fixed on the Devices page, answered 409 by the test
#: replay API (``replay_test.create``).
MACHINE_STATE_REASONS: frozenset[str] = frozenset({
    "download_grant_missing", "download_write_capability_missing",
})
RESERVED_RESULT_FIELDS: frozenset[str] = frozenset({
    "ok", "job_id", "device_id", "kind", "status", "object_key", "sha256", "bytes",
    "result_ref", "result",
})


class ReplayPayloadError(ValueError):
    """The recording cannot be turned into a job. ``reason`` is a bounded code;
    ``key`` names the parameter for ``param_invalid`` / ``param_missing``."""

    def __init__(self, reason: str, message: str, *, key: str | None = None,
                 detail: str | None = None) -> None:
        self.reason = reason
        self.key = key
        self.detail = detail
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


def _run_clock(run_inputs: Any) -> tuple[Any, str]:
    """The run's frozen parameter clock (``run_param_check.clock_of``, review MAP-1):
    relative values resolve in the schedule's zone at the run's instant, identically
    for every map child and retry. A malformed clock fails the send, named."""
    from ..run_param_check import ParamClockInvalid, clock_of

    try:
        return clock_of(run_inputs)
    except ParamClockInvalid as exc:
        raise ReplayPayloadError("param_invalid", f"Mốc thời gian của lượt chạy hỏng: {exc}",
                                 detail="relative") from exc


def _typed_params(config: dict, supplied: dict[str, str], run_inputs: Any = None
                  ) -> dict[str, str]:
    """Spec teach-recorded-workflow-e2e R-5: a ``schema_version`` 2 parameter schema is
    checked by THE one validator (``recording_params.validate_params``) at send time —
    a bad or missing value fails here, named, before anything reaches a laptop — and
    rendered by the one formatter (``render_values``: ``format`` applied). Relative
    values resolve against the run's frozen clock (:func:`_run_clock`)."""
    from ..recording_params import (
        ParamInvalid, RecordingParamError, render_values, validate_params,
    )

    at, zone = _run_clock(run_inputs)
    try:
        typed = validate_params(config, dict(supplied), now=at, tz=zone)
    except ParamInvalid as exc:
        raise ReplayPayloadError(
            exc.code if exc.code in ("param_invalid", "param_missing") else "param_invalid",
            f"Tham số {exc.key!r} không hợp lệ ({exc.reason}).", key=exc.key,
            detail=exc.reason) from exc
    except RecordingParamError as exc:  # the stored schema itself is unreadable
        raise ReplayPayloadError(
            "recording_invalid", f"Schema tham số của bản ghi không hợp lệ: {exc}") from exc
    return {**supplied, **render_values(config, typed)}


def _resolve_params(config: Any, steps: list[dict], fixed: dict[str, str],
                    run_inputs: Any) -> tuple[dict[str, str], list[str]]:
    from ..ai.spec_inputs import extract_recording_param_formats
    from ..recording_params import RecordingParamError, resolve_param_config

    referenced = _referenced_keys(steps)
    supplied = {**_run_scalars(run_inputs, referenced), **fixed}
    if isinstance(config, dict):  # schema_version 2 (typed, D-5)
        resolved = _typed_params(config, supplied, run_inputs)
        missing = [key for key in referenced if not str(resolved.get(key, "")).strip()]
        if missing:
            raise ReplayPayloadError(
                "param_missing", "Bản ghi cần giá trị cho " + ", ".join(map(repr, missing)),
                key=missing[0], detail="required")
        return resolved, referenced
    try:
        at, zone = _run_clock(run_inputs)
        resolved = (resolve_param_config(
            config, supplied, formats=extract_recording_param_formats(steps),
            now=(at or datetime.now(timezone.utc)).astimezone(ZoneInfo(zone)))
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


def _as_opened(url: Any, params: dict[str, str]) -> Any:
    """``url`` as the extension opens it: ``${X}`` from ``dynamic_params``, one pass like
    ``steps.ts::resolveValue`` (a missing key was already refused by _resolve_params)."""
    if not isinstance(url, str):
        return url
    return _EXTENSION_PARAM_RE.sub(lambda m: params.get(m.group(1), m.group(0)), url)


def _parametric(recorded_url: Any, final_url: Any) -> bool:
    """Did a parameter decide this URL? A ``{{runtime.X}}`` / ``${X}`` in the recorded
    text, or a typed ``bind`` that replaced the field (the URL changed)."""
    return isinstance(recorded_url, str) and (
        "{{runtime." in recorded_url or bool(_EXTENSION_PARAM_RE.search(recorded_url))
        or final_url != recorded_url)


def job_origin(recorded: list[dict], final: list[dict], *, target_url: Any,
               recording_id: str, params: dict[str, str] | None = None) -> str:
    """The ONE web origin of a job, from the steps AFTER parameter substitution (H9).

    ``recorded`` = steps as stored; ``final`` = after ``apply_binds`` + :func:`_substituted`
    (index-aligned); ``${X}`` resolved from ``params`` for this check only (the steps that
    travel keep it). Only REPLAYED navigates count — after the first ``__login_phase_end``
    (``replayStartIndex``; no marker ⇒ all). Rules, fail-loud before queueing:

    * origin = ``target_url``'s origin when it is a web URL, else the first replayed
      ``navigate``'s substituted origin, else (no such navigate) the first step URL's;
    * a replayed ``navigate`` whose URL a PARAMETER decided (:func:`_parametric`) must be
      http(s) once substituted (``recording_invalid``) and on the job origin
      (``origin_mismatch``) — a row's link may not take the job to another site;
    * a FIXED recorded URL (an SSO hop included) is what was taught: never refused here."""
    values = dict(params or {})
    start = next((i + 1 for i, s in enumerate(recorded)
                  if s.get("action") == LOGIN_PHASE_END_ACTION), 0)
    navigates: list[tuple[Any, str | None, bool]] = []  # (seq, origin, parametric)
    for before, after in zip(recorded[start:], final[start:]):
        url = _as_opened(after.get("url"), values)
        if after.get("action") != NAVIGATE_ACTION or not isinstance(url, str) or not url.strip():
            continue
        parametric = _parametric(before.get("url"), url)
        where = _origin(url)
        if where is None and parametric:
            raise ReplayPayloadError(
                "recording_invalid",
                f"Bước {after.get('seq')!r} của bản ghi {recording_id!r} mở một địa chỉ không "
                "phải trang web (http/https), máy không thể kiểm danh sách trang được phép.")
        navigates.append((after.get("seq"), where, parametric))
    origin = _origin(_as_opened(target_url, values)) or next(
        (where for _, where, _p in navigates if where), None) or next(
        (o for o in (_origin(_as_opened(s.get("url"), values)) for s in final) if o), None)
    if origin is None:
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác {recording_id!r} không cho biết trang web nào (thiếu địa chỉ), "
            "máy không thể kiểm danh sách trang được phép.")
    stray = next(((seq, where) for seq, where, parametric in navigates
                  if parametric and where != origin), None)
    if stray is not None:
        raise ReplayPayloadError(
            "origin_mismatch",
            f"Bước {stray[0]!r} của bản ghi {recording_id!r} mở trang {stray[1]} — khác trang "
            f"{origin} của việc này. Mỗi lần chạy chỉ được làm trên một trang web; hãy kiểm "
            "lại đường dẫn (cột link trong bảng tính) hoặc ghi lại thao tác.",
            detail=stray[1])
    return origin


def result_fields_of(steps: list[dict], *, recording_id: str, expect_result: bool) -> list[str]:
    """The ``result_field`` of every ``read_text`` step, in order (R-8).

    A form-submit job (``expect_result``) must read at least one result back — a submit
    nobody can confirm is the silent-wrong this path refuses. A download job must read
    none (its outcome is the file; the host refuses a report carrying both). Names are
    unique and never shadow an output ``edge_dispatch`` already returns."""
    fields = [str(s.get("result_field") or "") for s in steps
              if s.get("action") == READ_TEXT_ACTION]
    if not expect_result:
        if fields:
            raise ReplayPayloadError(
                "recording_invalid",
                f"Bản ghi thao tác {recording_id!r} có bước đọc kết quả, nhưng bước này "
                "tải file — đọc kết quả chỉ dùng cho bước gửi biểu mẫu.")
        return []
    if not fields:
        raise ReplayPayloadError(
            "recording_no_result",
            f"Bản ghi thao tác {recording_id!r} gửi biểu mẫu nhưng không có bước đọc kết "
            "quả nào — hãy ghi thêm bước đọc mã/thông báo trả về để xác nhận đã gửi.")
    bad = sorted({f for f in fields if not f or f in RESERVED_RESULT_FIELDS})
    if bad or len(set(fields)) != len(fields):
        raise ReplayPayloadError(
            "recording_invalid",
            f"Tên kết quả của bản ghi {recording_id!r} trống, trùng hoặc trùng tên dành "
            f"riêng: {bad or fields}.")
    return fields


def download_target(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
                    device_id: str | None, job_kind: str) -> dict[str, str]:
    """``{device_id, download_dir}`` for a job that downloads a file (TD-1135, B
    2026-10-23): the root of a ``read_write`` grant in the pack IN FORCE for one of the
    person's machines (``policy_pack.active_pack`` — the pack the host enforces), in
    the form the person picked it on that machine (an absolute device path,
    ``routes_device_grants._clean_root``). The host moves the downloaded file into that
    folder through its WRITE grant check (``browser_job.rs::upload_download``), so any
    other value is ``grant_miss`` on the laptop.

    Candidates: the named machine, else every active machine of the person that may run
    ``job_kind``, freshest heartbeat first; the first one holding a ``read_write`` grant
    AND the ``file.write`` capability wins (its first such grant, in the order the person
    set). The caller PINS the job to that ``device_id``: grants are per machine, so
    another laptop leasing it would refuse the folder.

    ``file.write`` is the capability ``policy_pack.build_pack`` turns into
    ``approval.write_effects="grant"`` (same constant, ``capabilities.CAPABILITY_FILE_WRITE``):
    a machine without it is signed ``deny`` and its host refuses the job with
    ``write_denied`` before any step runs, whatever folder it was granted (L5,
    2026-10-24). Failures, before anything is queued — never a payload the host can only
    refuse:

    * no candidate with a ``read_write`` grant ⇒ ``download_grant_missing``;
    * a ``read_write`` grant only on machines without ``file.write`` ⇒
      ``download_write_capability_missing`` (``detail`` names the capability)."""
    from . import active_devices_for, capabilities as caps_module, policy_pack

    linked = active_devices_for(store, connection, tenant_id=tenant_id, user_sub=user_sub,
                                online_only=False)
    write_denied = False
    for device in linked:
        if device_id and device.get("device_id") != device_id:
            continue
        if not caps_module.permits(device.get("capabilities"), job_kind):
            continue
        pack = policy_pack.active_pack(store, connection, tenant_id=tenant_id,
                                       device_id=device["device_id"], user_sub=user_sub)
        root = next((g["root"] for g in (pack or {}).get("grants") or []
                     if isinstance(g, dict) and g.get("mode") == WRITE_GRANT_MODE
                     and isinstance(g.get("root"), str) and g["root"].strip()), None)
        if not root:
            continue
        held = device.get("capabilities")
        if not isinstance(held, (list, tuple)) or caps_module.CAPABILITY_FILE_WRITE not in held:
            write_denied = True
            continue
        return {"device_id": device["device_id"], "download_dir": root}
    if write_denied:
        raise ReplayPayloadError(
            "download_write_capability_missing",
            "Bản ghi có bước tải file nhưng máy có thư mục \"Đọc và ghi\" chưa được cấp "
            f"quyền ghi tệp ({caps_module.CAPABILITY_FILE_WRITE}) — chủ máy cần cấp cho máy "
            "quyền \"Ghi tệp trong thư mục được cấp\" (trang Thiết bị) và một thư mục "
            "\"Đọc và ghi\", rồi chạy lại.",
            detail=caps_module.CAPABILITY_FILE_WRITE)
    raise ReplayPayloadError(
        "download_grant_missing",
        "Bản ghi có bước tải file nhưng chưa có máy nào của bạn được cấp một thư mục "
        "\"Đọc và ghi\" để nhận file — hãy cấp thư mục trong trang Thiết bị rồi chạy lại.")


def replay_web_material(
    store: Any, connection: Any, *, tenant_id: str, recording_id: Any, user_sub: str,
    device_id: str | None = None, job_kind: str = "replay_web",
    fixed_params: Any = None, run_inputs: Any = None, expect_result: bool = False,
) -> dict[str, Any]:
    """``{steps, dynamic_params, origin, effect}`` — the ``replay_web`` job's recording
    part, plus ``result_fields`` for a form-submit job (``expect_result``, R-8).
    ``effect`` is the recording's read/write classification (TD-0674, NULL ⇒
    ``write`` via ``recording_effect.effect_of``); it decides whether the job pauses
    for a confirmation and is NOT part of the machine payload (the caller pops it).

    A recording with a ``download`` step also yields ``download_dir`` + ``device_id``
    (:func:`download_target`, TD-1135): ``download_dir`` travels in the payload,
    ``device_id`` is the machine whose grant it is — NOT payload, the caller pops it and
    pins the job there. ``device_id`` (argument) narrows the candidates to one machine.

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
        "SELECT recorded_steps, dynamic_param_config, target_url, status, effect "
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
    result_fields = result_fields_of(
        steps, recording_id=recording_id.strip(), expect_result=expect_result)
    config = _json(data.get("dynamic_param_config"), [])
    resolved, referenced = _resolve_params(config, steps, dict(fixed_params or {}), run_inputs)
    # Fixed params always travel (the host names the login with them); run values
    # only for the keys the recording uses.
    dynamic = {k: resolved[k] for k in (*referenced, *(fixed_params or {})) if k in resolved}
    recorded = steps
    if isinstance(config, dict):  # typed schema: bound fields first (``bind.step_seq``)
        from ..recording_params import apply_binds

        steps = apply_binds(steps, config, resolved)
    substituted = _substituted(steps, resolved)
    origin = job_origin(recorded, substituted, target_url=data.get("target_url"),
                        recording_id=recording_id.strip(), params=dynamic)
    material: dict[str, Any] = {
        "steps": substituted,
        "dynamic_params": dynamic,
        "origin": origin,
        "effect": effect_of(data.get("effect")),
    }
    if checks := account_checks(config, resolved):
        material["account_checks"] = checks
    if expect_result:
        material["result_fields"] = result_fields
    if any(s.get("action") in ARTIFACT_ACTIONS for s in steps):
        material.update(download_target(
            store, connection, tenant_id=tenant_id, user_sub=user_sub,
            device_id=device_id, job_kind=job_kind))
    return material


def account_checks(config: Any, values: dict[str, Any]) -> list[dict]:
    """R-8: every typed param with ``check: {step_seq, op}`` → what the host compares the
    signed-in account against — read from that step's element BEFORE the step acts
    (AD-S1G-4: nothing at or after it runs in the wrong account), ``op`` ∈
    ``equals | contains`` after trim + whitespace collapse + NFC (case counts). ONE
    builder for a test replay and a real run (a map row signs in by hand, so the run is
    where the wrong-account download must be stopped). A legacy config has no checks."""
    if not isinstance(config, dict):
        return []
    from ..recording_params import normalize_schema

    out = []
    for p in normalize_schema(config)["params"]:
        check = p.get("check")
        if isinstance(check, dict) and isinstance(check.get("step_seq"), int):
            value = values.get(p["key"])
            expected = "" if value is None else str(value).strip()
            if not expected:  # an account check with nothing to compare against fails
                # HERE, named — not later on the laptop (D-5, review DEV-10)
                raise ReplayPayloadError(
                    "param_missing", f"Tham số {p['key']!r} dùng để kiểm tài khoản đăng "
                    "nhập nhưng chưa có giá trị.", key=p["key"], detail="required")
            out.append({"key": p["key"], "step_seq": check["step_seq"],
                        "op": check.get("op") or "equals", "expected": expected})
    return out


def refusal(exc: ReplayPayloadError) -> Exception:
    """The step failure for a recording that cannot run: non-retryable (waiting
    does not record a portal), typed, and naming the reason so the run page can
    say which step needs a recording (R-5)."""
    from temporalio.exceptions import ApplicationError

    return ApplicationError(
        f"{exc.reason}: {exc}", exc.reason, type="EdgeRecordingUnusable",
        non_retryable=True)


__all__ = ["ARTIFACT_ACTIONS", "CAPTURE_PAGE_ACTION", "DOWNLOAD_ACTION",
           "LOGIN_PHASE_END_ACTION", "MACHINE_STATE_REASONS", "NAVIGATE_ACTION",
           "READ_TEXT_ACTION", "RESERVED_RESULT_FIELDS", "ReplayPayloadError",
           "WRITE_GRANT_MODE", "download_target", "job_origin", "refusal",
           "replay_web_material", "result_fields_of"]
