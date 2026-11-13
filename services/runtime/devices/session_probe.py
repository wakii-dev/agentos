"""Is the person still signed in to the sites a process needs, on their machine?
(spec teach-recorded-workflow-e2e R-13 / R-20c / D-11)

Harness mapping (rules §0): **Governance** (HITL: a dead login is found BEFORE the
firing and handed to the person — notice + the sign-in page opened in the right
profile) + **Observability** (``agentos_device_session_probe_total``).

Not to be confused with ``services/runtime/session_probe.py`` (server-side vault
sessions). This module is the machine side: one ``device_session_probes`` row and one
``session_probe`` job (L0, read-only) per distinct (machine, origin, profile) of a
workflow version's machine steps.

* targets — gathered from the version the schedule would run (``resolve_pin_for_schedule``):
  every ``edge_dispatch`` ``replay_web`` step (its recording's site + its ``profile``),
  and every row of a map step's param set when ``login_policy = fresh`` (an isolated
  profile per row, R-20b). A step without a profile runs in the default profile (R-20a).
* machine — the schedule owner's freshest machine holding ``replay_web``. Offline ⇒
  ``result = offline`` + notice; for a scheduled check the job still queues (O-5).
* de-dup — the partial unique index (tenant, workflow, firing, origin, profile_key):
  a re-sent tick re-reads the same row and queues nothing.

Lead time and login wait are DATA (B: "độ sớm là dữ liệu"): documented defaults here,
overridable per tenant through the existing ``tenant_config`` store — no new flag system.
"""
from __future__ import annotations

import json
import logging
import secrets
from dataclasses import dataclass
from typing import Any

from . import capabilities as caps_module, jobs as jobs_module
from .metrics import record_probe
from .profiles import normalise_profile

logger = logging.getLogger("agentos.runtime.devices.session_probe")

#: How long before a scheduled firing the machine's logins are checked (R-13).
PROBE_LEAD_MINUTES_DEFAULT = 30
#: How long a run parked on ``awaiting_login`` waits before failing ``login_timeout``.
LOGIN_WAIT_MINUTES_DEFAULT = 4 * 60
#: ``tenant_config`` keys that override the two defaults (minutes, integer > 0).
TENANT_KEY_PROBE_LEAD = "devices.session_probe_lead_minutes"
TENANT_KEY_LOGIN_WAIT = "devices.login_wait_minutes"
#: A sign-in window stays requested for this long (the person may be away).
OPEN_LOGIN_TIMEOUT_SECONDS = 4 * 3600
_PROBE_STEP_ID, _OPEN_LOGIN_STEP_ID = "session_probe", "open_login"
_JOB_RESULT = {"succeeded": "ok", "failed": "error", "cancelled": "error"}
_DEGRADED_RESULT = {jobs_module.DEGRADE_LOGIN_REQUIRED: "login_required",
                    jobs_module.DEGRADE_TIMEOUT: "offline"}
_COLUMNS = ("probe_id, tenant_id, device_id, origin, url, profile_key, profile_mode, "
            "workflow_id, step_id, row_label, firing_at, result, job_id, notified_at, "
            "created_at, finished_at")


class ProbeError(ValueError):
    """A probe request that cannot be honoured; ``status`` is the HTTP answer."""

    def __init__(self, message: str, *, status: int = 404) -> None:
        self.status = status
        super().__init__(message)


@dataclass(frozen=True)
class Target:
    step_id: str
    origin: str
    url: str
    profile: dict
    row_label: str | None = None


def _minutes(store: Any, tenant_id: str, key: str, default: int) -> int:
    from ..tenant_config_store import get_value

    raw = get_value(store, tenant_id, key)
    try:
        value = int(str(raw).strip()) if raw is not None else default
    except ValueError:
        logger.warning("tenant %s: %s=%r is not an integer — using %s", tenant_id, key, raw,
                       default)
        return default
    return value if value > 0 else default


def lead_minutes(store: Any, tenant_id: str) -> int:
    return _minutes(store, tenant_id, TENANT_KEY_PROBE_LEAD, PROBE_LEAD_MINUTES_DEFAULT)


def login_wait_minutes(store: Any, tenant_id: str) -> int:
    return _minutes(store, tenant_id, TENANT_KEY_LOGIN_WAIT, LOGIN_WAIT_MINUTES_DEFAULT)


def _json(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return default if value is None else value


def _definition(store: Any, connection: Any, *, tenant_id: str, workflow_id: str) -> dict:
    """The definition a firing would run: the schedule's pinned version, else the
    workflow row. 404 for a workflow outside the tenant."""
    from ..workflow_versions.store import resolve_pin_for_schedule

    wf = store._fetchone(  # noqa: SLF001
        connection, "SELECT definition_json FROM workflows WHERE id = ? AND tenant_id = ?",
        (workflow_id, tenant_id))
    if wf is None:
        raise ProbeError(f"Không tìm thấy quy trình {workflow_id!r}.")
    version_id = resolve_pin_for_schedule(connection.cursor(), workflow_id)
    if version_id:
        row = store._fetchone(  # noqa: SLF001
            connection, "SELECT definition_json FROM workflow_versions WHERE id = ?",
            (version_id,))
        if row is not None:
            return _json(dict(row)["definition_json"], {})
    return _json(dict(wf)["definition_json"], {})


#: Whose machine a firing runs on (O-5, the ``_on_behalf_of`` a firing is stamped
#: with): the schedule's creator, else the workflow's owner, else its creator. The ONE
#: spelling for the manual check and the scheduled sweep (review DEV-13); ``s`` is a
#: ``workflow_schedules`` row, ``w`` its ``workflows`` row. Constants only.
RUNNER_SQL = "COALESCE(NULLIF(s.created_by, ''), NULLIF(w.owner_sub, ''), w.created_by)"


def workflow_runner(store: Any, connection: Any, *, tenant_id: str | None,
                    workflow_id: str) -> str | None:
    """Whose machine a firing of this workflow runs on (:data:`RUNNER_SQL`), reading the
    workflow's live schedule first (an enabled, active one), like the sweep does. ALSO the
    identity a scheduled run acts for (``session_runner_gate.schedule_run_actor``, review
    PE R-2), which knows only the workflow id (a primary key): ``tenant_id=None``."""
    scoped = "" if tenant_id is None else " AND w.tenant_id = ?"
    row = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {RUNNER_SQL} AS runner FROM workflows w LEFT JOIN workflow_schedules s "
        f"ON s.workflow_id = w.id WHERE w.id = ?{scoped} "
        "ORDER BY (s.enabled AND s.status = 'active') DESC NULLS LAST, s.id LIMIT 1",
        (workflow_id,) + (() if tenant_id is None else (tenant_id,)))
    return (dict(row).get("runner") or None) if row else None


def _site(store: Any, connection: Any, *, tenant_id: str, recording_id: str) -> tuple[str, str]:
    """``(origin, url)`` the probe opens: the first page the REPLAY opens — after the
    person's sign-in phase (``__login_phase_end``, the extension's ``replayStartIndex``),
    else the recording's page. Never the recorded sign-in page itself: a sign-in page
    always "needs a login" (``detectLogin``: password field / login path), so probing it
    reported every live session as expired (T-11 lane)."""
    from .replay_payload import _origin

    row = store._fetchone(  # noqa: SLF001
        connection, "SELECT target_url, recorded_steps FROM skill_recordings "
        "WHERE id = ? AND tenant_id = ?", (recording_id, tenant_id))
    if row is None:
        return "", ""
    data = dict(row)
    steps = [s for s in _json(data["recorded_steps"], []) if isinstance(s, dict)]
    marker = next((i for i, s in enumerate(steps) if s.get("action") == "__login_phase_end"),
                  -1)
    replayed = [s.get("url") for s in steps[marker + 1:]] if marker >= 0 else []
    urls = replayed + [data.get("target_url")] + [s.get("url") for s in steps]
    url = next((u for u in urls if _origin(u)), None)
    return (_origin(url) or "", url or "") if url else ("", "")


#: A recording whose replayed steps are only these, with ≥ 1 ``capture_page``, is
#: "capture-only" (H1 — the extension's ``isCaptureOnly``): its replay never stops at a
#: sign-in page, so a login probe must not block it.
CAPTURE_ONLY_ACTIONS = frozenset({"navigate", "wait", "capture_page"})


def _capture_only(store: Any, connection: Any, *, tenant_id: str, recording_id: str) -> bool:
    row = store._fetchone(  # noqa: SLF001
        connection, "SELECT recorded_steps FROM skill_recordings WHERE id = ? AND tenant_id = ?",
        (recording_id, tenant_id))
    steps = [s for s in _json(dict(row)["recorded_steps"], []) if isinstance(s, dict)] \
        if row is not None else []
    marker = next((i for i, s in enumerate(steps) if s.get("action") == "__login_phase_end"),
                  -1)
    actions = [str(s.get("action") or "") for s in steps[marker + 1:]]
    return "capture_page" in actions and set(actions) <= CAPTURE_ONLY_ACTIONS


def _map_rows(store: Any, connection: Any, *, tenant_id: str, workflow_id: str,
              step_id: str) -> list[tuple[str, str | None, dict]]:
    """``[(row_key, label, profile)]`` of a map step's active param set."""
    row = store._fetchone(  # noqa: SLF001
        connection, "SELECT rows, login_policy FROM workflow_param_sets WHERE tenant_id = ? "
        "AND workflow_id = ? AND step_id = ? AND status = 'active'",
        (tenant_id, workflow_id, step_id))
    if row is None:
        return []
    from ..map_step import LOGIN_FRESH, default_profile, isolated_profile, profile_key
    from ..workflow_param_sets_store import profile_scope

    data = dict(row)
    scope = profile_scope(store, connection, tenant_id=tenant_id, workflow_id=workflow_id)
    out = []
    for item in _json(data["rows"], []):
        key, label = str(item.get("row_key") or ""), item.get("label") or item.get("row_key")
        raw = (isolated_profile(profile_key(tenant_id, scope, step_id, key), label)
               if (data.get("login_policy") or LOGIN_FRESH) == LOGIN_FRESH
               else default_profile(label))
        out.append((key, label, normalise_profile(raw)))
    return out


def targets_for_workflow(store: Any, connection: Any, *, tenant_id: str, workflow_id: str,
                         step_id: str | None = None) -> list[Target]:
    """Every distinct (origin, profile) the version's machine steps sign in to."""
    from ..map_step import is_map_step

    seen: dict[tuple[str, str], Target] = {}
    for step in _definition(store, connection, tenant_id=tenant_id,
                            workflow_id=workflow_id).get("steps") or []:
        if not isinstance(step, dict):
            continue
        sid = str(step.get("id") or "")
        is_map = is_map_step(step)
        # S1-C compiled map: {kind: map, map: {body: {device: <edge_dispatch step>}}}
        body = (((step.get("map") or {}).get("body") or {}).get("device") or {}
                if is_map else step)
        inputs = body.get("inputs") if isinstance(body.get("inputs"), dict) else {}
        if step_id and step_id not in (sid, str(body.get("id") or "")):
            continue
        if body.get("activity") != "edge_dispatch" or inputs.get("kind") != "replay_web":
            continue
        recording_id = inputs.get("recording_id")
        if isinstance(recording_id, str) and _capture_only(
                store, connection, tenant_id=tenant_id, recording_id=recording_id):
            continue  # no sign-in to check: the server verifies the captured page (H1)
        origin, url = (_site(store, connection, tenant_id=tenant_id, recording_id=recording_id)
                       if isinstance(recording_id, str) else ("", ""))
        if not origin:
            logger.warning("probe: step %s of %s has no recorded site — skipped", sid,
                           workflow_id)
            continue
        if is_map:
            rows = _map_rows(store, connection, tenant_id=tenant_id, workflow_id=workflow_id,
                             step_id=sid)
            variants = [(label, prof) for _key, label, prof in rows]
        else:
            label = (inputs.get("map_item") or {}).get("row_label") if isinstance(
                inputs.get("map_item"), dict) else None
            variants = [(label, normalise_profile(inputs.get("profile"), label=label))]
        for label, prof in variants:
            seen.setdefault((origin, prof.get("key") or ""),
                            Target(step_id=sid, origin=origin, url=url, profile=prof,
                                   row_label=label))
    return list(seen.values())


def _machine(store: Any, connection: Any, *, tenant_id: str, owner_sub: str) -> tuple[str, bool]:
    """``(device_id, online)`` — the owner's freshest machine that may open a browser."""
    from . import active_devices_for

    linked = [d for d in active_devices_for(store, connection, tenant_id=tenant_id,
                                            user_sub=owner_sub, online_only=False)
              if caps_module.permits(d.get("capabilities"), "session_probe")]
    if not linked:
        raise ProbeError("Chưa có máy nào của chủ quy trình được cấp quyền chạy trình duyệt.")
    online = {d["device_id"] for d in active_devices_for(
        store, connection, tenant_id=tenant_id, user_sub=owner_sub, online_only=True)}
    device_id = linked[0]["device_id"]
    return device_id, device_id in online


def _queue(store: Any, connection: Any, *, kind: str, probe: dict, owner_sub: str,
           timeout_s: int, label: str | None = None) -> dict:
    profile = normalise_profile(
        {"mode": probe["profile_mode"], "key": probe["profile_key"] or None},
        label=probe.get("row_label"))
    payload = {"kind": kind, "level": 0, "origin": probe["origin"],
               "url": probe.get("url") or probe["origin"]}
    if label:
        payload["label"] = label
    return jobs_module.create_runless(
        store, connection, tenant_id=probe["tenant_id"], kind=kind,
        step_id=_PROBE_STEP_ID if kind == "session_probe" else _OPEN_LOGIN_STEP_ID,
        payload=payload, user_scope=owner_sub, timeout_s=timeout_s, profile=profile,
        probe_id=probe["probe_id"], device_id=probe["device_id"])


def create_probes(store: Any, connection: Any, *, tenant_id: str, owner_sub: str,
                  workflow_id: str, step_id: str | None = None, firing_at: Any = None,
                  queue_offline: bool = False, job_timeout_s: int = 30 * 60) -> list[dict]:
    """One probe (+ ``session_probe`` job) per target. A scheduled check (``firing_at``)
    is idempotent per firing; an offline machine gets ``result = offline`` and — only
    for a scheduled check (``queue_offline``) — the job still queues."""
    targets = targets_for_workflow(store, connection, tenant_id=tenant_id,
                                   workflow_id=workflow_id, step_id=step_id)
    if not targets:
        return []
    device_id, online = _machine(store, connection, tenant_id=tenant_id, owner_sub=owner_sub)
    out = []
    for t in targets:
        probe_id = f"dsp_{secrets.token_hex(8)}"
        result = "pending" if online else "offline"
        inserted = store._fetchone(  # noqa: SLF001
            connection,
            "INSERT INTO device_session_probes (probe_id, tenant_id, device_id, origin, url, "
            "profile_key, profile_mode, workflow_id, step_id, row_label, firing_at, result) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (tenant_id, workflow_id, firing_at, "
            "origin, profile_key) WHERE workflow_id IS NOT NULL AND firing_at IS NOT NULL "
            "DO NOTHING RETURNING probe_id",
            (probe_id, tenant_id, device_id, t.origin, t.url, t.profile.get("key") or "",
             t.profile["mode"], workflow_id, t.step_id, t.row_label, firing_at, result))
        if inserted is None:  # this firing was already checked for this (origin, profile)
            existing = store._fetchone(  # noqa: SLF001
                connection, f"SELECT {_COLUMNS} FROM device_session_probes WHERE tenant_id = ? "
                "AND workflow_id = ? AND firing_at = ? AND origin = ? AND profile_key = ?",
                (tenant_id, workflow_id, firing_at, t.origin, t.profile.get("key") or ""))
            out.append(view(dict(existing)))
            continue
        probe = get_row(store, connection, tenant_id=tenant_id, probe_id=probe_id)
        if online or queue_offline:
            job = _queue(store, connection, kind="session_probe", probe=probe,
                         owner_sub=owner_sub, timeout_s=job_timeout_s)
            store._exec(connection, "UPDATE device_session_probes SET job_id = ? "  # noqa: SLF001
                        "WHERE probe_id = ?", (job["job_id"], probe_id))
            probe["job_id"] = job["job_id"]
        if not online:
            record_probe("offline", probe["profile_mode"])
        out.append(view(probe))
    return out


def get_row(store: Any, connection: Any, *, tenant_id: str, probe_id: str) -> dict:
    row = store._fetchone(  # noqa: SLF001
        connection, f"SELECT {_COLUMNS} FROM device_session_probes "
        "WHERE probe_id = ? AND tenant_id = ?", (probe_id, tenant_id))
    if row is None:
        raise ProbeError("Không tìm thấy lần kiểm phiên.")
    return dict(row)


def open_login(store: Any, connection: Any, *, tenant_id: str, probe_id: str,
               user_sub: str | None = None, require_online: bool = True) -> dict:
    """Queue ``open_login`` (L0) in the probe's profile. ``user_sub`` given ⇒ it must own
    the machine (404 otherwise); ``require_online`` ⇒ 409 when the machine is off."""
    from . import active_devices_for

    probe = get_row(store, connection, tenant_id=tenant_id, probe_id=probe_id)
    owner = dict(store._fetchone(  # noqa: SLF001
        connection, "SELECT user_sub FROM edge_devices WHERE device_id = ?",
        (probe["device_id"],)) or {}).get("user_sub")
    if not owner or (user_sub is not None and owner != user_sub):
        raise ProbeError("Không tìm thấy lần kiểm phiên.")
    online = {d["device_id"] for d in active_devices_for(
        store, connection, tenant_id=tenant_id, user_sub=owner, online_only=True)}
    if require_online and probe["device_id"] not in online:
        raise ProbeError("Máy đang tắt hoặc chưa mở Cowork.", status=409)
    label = f"Đăng nhập cho: {probe['row_label']}" if probe.get("row_label") else None
    return _queue(store, connection, kind="open_login", probe=probe, owner_sub=owner,
                  timeout_s=OPEN_LOGIN_TIMEOUT_SECONDS, label=label)


def ingest(store: Any, connection: Any, job: dict) -> list[str]:
    """Settle the probe of a reported (or expired) ``session_probe`` job.
    ``login_required`` also opens the sign-in page in the same profile; a job past its
    deadline settles ``offline``. Returns the probe ids to notify (the caller sends the
    notice after commit — :func:`login_notice.notify_probe`)."""
    if job.get("kind") != "session_probe" or not job.get("probe_id"):
        return []
    status = job.get("status")
    if status == "degraded":
        # A check nobody answered before its deadline is a machine that was not there
        # to answer (off, asleep, Cowork closed): `offline`, which the person is told.
        result = _DEGRADED_RESULT.get(str(job.get("degrade_reason") or ""), "error")
    else:
        result = _JOB_RESULT.get(str(status))
    if result is None:
        return []
    row = store._fetchone(  # noqa: SLF001
        connection, "UPDATE device_session_probes SET result = ?, finished_at = NOW() "
        "WHERE probe_id = ? AND result IN ('pending', 'offline') "
        "RETURNING probe_id, tenant_id, profile_mode", (result, job["probe_id"]))
    if row is None:
        return []
    probe = dict(row)
    record_probe(result, probe["profile_mode"])
    if result == "offline":
        return [probe["probe_id"]]
    if result != "login_required":
        return []
    open_login(store, connection, tenant_id=probe["tenant_id"], probe_id=probe["probe_id"],
               require_online=False)
    return [probe["probe_id"]]


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (value or None)


def view(row: dict) -> dict:
    """``DeviceSessionProbe`` (contract shape)."""
    return {"probe_id": row["probe_id"], "device_id": row["device_id"],
            "workflow_id": row.get("workflow_id"), "step_id": row.get("step_id"),
            "origin": row["origin"], "profile_mode": row["profile_mode"],
            "profile_key": row.get("profile_key") or None, "row_label": row.get("row_label"),
            "result": row["result"], "job_id": row.get("job_id"),
            "firing_at": _iso(row.get("firing_at")), "notified_at": _iso(row.get("notified_at")),
            "created_at": _iso(row.get("created_at")), "finished_at": _iso(row.get("finished_at"))}


__all__ = ["LOGIN_WAIT_MINUTES_DEFAULT", "OPEN_LOGIN_TIMEOUT_SECONDS",
           "PROBE_LEAD_MINUTES_DEFAULT", "ProbeError", "RUNNER_SQL", "TENANT_KEY_LOGIN_WAIT",
           "TENANT_KEY_PROBE_LEAD", "Target", "create_probes", "get_row", "ingest",
           "lead_minutes", "login_wait_minutes", "open_login", "targets_for_workflow", "view",
           "workflow_runner"]
