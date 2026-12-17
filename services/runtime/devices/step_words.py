"""What a step does and which machine it waits for, in words (#3326).

One rule for every place that tells a person about a step: the waiting list of Cowork and
the progress line of a run (Cowork and Portal). The name comes from the definition the run
is pinned to; a step with no name is left unnamed, its id is never shown."""
from __future__ import annotations

import json
import re
import threading
from collections import OrderedDict
from typing import Any
from zoneinfo import ZoneInfo

from .job_reasons import FOLDER_REASONS
from .jobs_transitions import live_run_sql
from .registry_read import PRESENCE_TTL_SECONDS

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
#: ``<id>[3]`` (an item of a map), ``<id>#…`` (one file of a transfer) and ``<id>__device``
#: (its machine half) are the step ``<id>``.
_ITEM = re.compile(r"[\[#].*$")
_DEVICE_SUFFIX = "__device"

#: Names by workflow version, which never changes. These readers are polled (every second by
#: a chat that follows a run), and a definition can be megabytes.
_NAMES: OrderedDict[str, dict[str, str]] = OrderedDict()
_NAMES_MAX = 128
_NAMES_LOCK = threading.Lock()
_ONLINE = ("(d.last_seen_at IS NOT NULL AND d.last_seen_at > NOW() - "
           "make_interval(secs => ?))")


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_definition(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def step_words(definition: dict, step_id: str) -> tuple[str, str]:
    """``(task, title)``: what the graph node says the step does, and the step's own title.
    In a taught process the title is the digital worker's name, in a pack it is the task."""
    task = title = ""
    for node in definition.get("nodes") or []:
        if isinstance(node, dict) and node.get("id") == step_id:
            task = _text((node.get("data") or {}).get("desc"))
    for step in definition.get("steps") or []:
        if isinstance(step, dict) and step.get("id") == step_id:
            title = _text(step.get("title")) or _text(step.get("name"))
    return task, title


def step_names(definition: Any) -> dict[str, str]:
    """``{step id: name}`` of a definition; a step nobody named is left out."""
    definition = _as_definition(definition)
    names = {}
    for step in definition.get("steps") or []:
        if isinstance(step, dict) and step.get("id"):
            # A builder writes the id where nobody gave a title: that is no name either.
            name = next((w for w in step_words(definition, step["id"]) if w and w != step["id"]),
                        None)
            if name:
                names[str(step["id"])] = name
    return names


def run_step_names(store: Any, connection: Any, run_id: str, version: str) -> dict[str, str]:
    """``{step id: name}`` of the definition the run is pinned to (``version`` = its
    ``workflow_version_id``, ``""`` for a run that has none)."""
    with _NAMES_LOCK:
        if version in _NAMES:
            _NAMES.move_to_end(version)
            return _NAMES[version]
    row = store._fetchone(
        connection,
        "SELECT COALESCE(v.definition_json, w.definition_json) AS definition FROM runs r "
        "JOIN workflows w ON w.id = r.workflow_id LEFT JOIN workflow_versions v "
        "ON v.id = r.workflow_version_id WHERE r.run_id = ?", (run_id,))
    names = step_names(dict(row or {}).get("definition"))
    if version:
        with _NAMES_LOCK:
            _NAMES[version] = names
            while len(_NAMES) > _NAMES_MAX:
                _NAMES.popitem(last=False)
    return names


def base_step(step_id: object) -> str:
    return _ITEM.sub("", str(step_id or "")).removesuffix(_DEVICE_SUFFIX)


def machine_label(name: object) -> str:
    """"máy LAPTOP-01"; a machine already called "Máy …" is not said twice."""
    text = _text(name)
    if not text:
        return "một máy của anh chị"
    return f"m{text[1:]}" if text.lower().startswith("máy ") else f"máy {text}"


def waiting_jobs(store: Any, connection: Any, *, tenant_id: str, user_sub: str) -> list[dict]:
    """The person's machine steps that are parked on them, newest first (O-4, #3300).

    ``device_id`` names the machine a step is for, and only while that machine is linked:
    with it gone, any of the person's machines may take the step over."""
    rows = store._fetchall(
        connection,
        "SELECT job_id, edge_jobs.run_id, step_id, kind, edge_jobs.status, degrade_reason, "
        "d.device_id, d.display_name AS device_name, "
        f"COALESCE({_ONLINE}, FALSE) AS device_online, timeout_at, edge_jobs.created_at, "
        # The process by its name: Cowork asks for a folder with it (#3300).
        "w.name AS workflow_name, r.workflow_version_id AS version FROM edge_jobs "
        "JOIN runs r ON r.run_id = edge_jobs.run_id "
        "LEFT JOIN workflows w ON w.id = r.workflow_id "
        "LEFT JOIN edge_devices d ON d.device_id = edge_jobs.device_id "
        "AND d.tenant_id = edge_jobs.tenant_id AND d.status = 'active' "
        "WHERE edge_jobs.tenant_id = ? AND user_scope = ? AND edge_jobs.status = 'degraded' "
        # A run-less job (test replay / login check) is not parked work: its
        # outcome is already its evidence and `requeue` refuses it.
        "  AND edge_jobs.run_id IS NOT NULL "
        # TD-0601: only work a person can still act on — its run is live
        # and its deadline ahead (the lifecycle rule, `jobs_transitions`).
        f"  AND timeout_at > NOW() AND {live_run_sql()} "
        "ORDER BY edge_jobs.created_at DESC LIMIT 50",
        (PRESENCE_TTL_SECONDS, tenant_id, user_sub))
    out = []
    for row in rows:
        item = dict(row)
        names = run_step_names(store, connection, item["run_id"], str(item.pop("version") or ""))
        item["step_name"] = names.get(base_step(item["step_id"]))
        out.append(item)
    return out


#: Why a machine step is parked, as the progress line says it. A reason that is not here
#: still reads as a wait, never as work going on.
_PARKED = {
    "login_required": "Đang chờ anh chị đăng nhập trên {machine}",
    "grant_miss": "Đang chờ anh chị cấp quyền thư mục cho {machine}",
    "manual_input_required": "Đang chờ mã xác nhận trên {machine}",
    "queue_timeout": "Đang chờ anh chị bấm Chạy lại, vì {machine} bận quá lâu",
    "queue_full": "Đang chờ anh chị bấm Chạy lại, vì {machine} có quá nhiều việc",
    "approval_timeout": "Đang chờ anh chị chạy tiếp trên {machine}",
    "device_revoked": "Đang chờ anh chị liên kết lại máy",
}
_PARKED_OTHER = "Đang chờ anh chị xử lý trên {machine}"


def _machine_wait(job: dict) -> str:
    """What the run waits for on a machine; ``""`` when it does not wait."""
    machine = machine_label(job.get("device_name"))
    at = f" từ {job['created_at'].astimezone(_TZ):%H:%M}" if job.get("created_at") else ""
    status, reason = job["status"], job.get("degrade_reason") or ""
    off = " (đang tắt hoặc mất kết nối)" if job["device_name"] and not job["online"] else ""
    if status == "degraded":
        words = _PARKED.get(reason, _PARKED_OTHER)
        if job["kind"] == "file_list" and reason in FOLDER_REASONS:
            words = "Đang chờ chọn thư mục trên {machine}"
        return words.format(machine=machine) + off + at
    if status == "queued" and not job["online"]:
        return f"Đang chờ {machine} mở Cowork và kết nối{at}"
    return ""


def run_step_text(store: Any, run_id: str, step_id: str | None) -> str:
    """One line about the step a running run is at: what it waits for on a machine, else
    the step's name, with the machine that runs it. ``""`` when there is nothing to say.

    A job the machine refused for good, or whose deadline passed, waits for nobody: its row
    stays ``degraded`` while a run that collects errors goes on."""
    from ..activities._edge_outcome import HOST_HARD_DENIALS

    with store._conn() as connection:
        run = dict(store._fetchone(
            connection, "SELECT workflow_version_id AS version FROM runs WHERE run_id = ?",
            (run_id,)) or {})
        names = run_step_names(store, connection, run_id, str(run.get("version") or ""))
        row = store._fetchone(
            connection,
            # Live work first; else the last one, so that the machine of a step that sends
            # file after file is named between two files too.
            "SELECT j.kind, j.step_id, j.status, j.degrade_reason, j.created_at, "
            "(j.timeout_at > NOW() AND (j.status IN ('queued', 'leased', 'running') "
            " OR (j.status = 'degraded' AND NOT COALESCE(j.degrade_reason, '') = ANY(?)))) "
            "AS live, "
            "d.display_name AS device_name, EXISTS (SELECT 1 FROM edge_devices o "
            " WHERE o.status = 'active' AND o.last_seen_at > NOW() - make_interval(secs => ?) "
            " AND CASE WHEN d.device_id IS NULL THEN o.tenant_id = j.tenant_id "
            "  AND o.user_sub = j.user_scope ELSE o.device_id = d.device_id END) AS online "
            "FROM edge_jobs j LEFT JOIN edge_devices d ON d.device_id = j.device_id "
            "AND d.status = 'active' WHERE j.run_id = ? ORDER BY live DESC, j.created_at DESC "
            "LIMIT 1", (sorted(HOST_HARD_DENIALS), PRESENCE_TTL_SECONDS, run_id))
    job = dict(row) if row is not None else None
    if job and not job["live"] and base_step(job["step_id"]) != base_step(step_id):
        job = None  # that step is over
    if job:
        step_id = job["step_id"]
    name = names.get(base_step(step_id))
    wait = _machine_wait(job) if job and job["live"] else ""
    if wait:
        return f"{wait}. Bước: {name}." if name else f"{wait}."
    where = f" trên {machine_label(job['device_name'])}" if job and job["device_name"] else ""
    if not name:
        return f"Đang chạy{where}." if where else ""
    return f"Đang làm{where}: {name}."


__all__ = ["base_step", "machine_label", "run_step_names", "run_step_text", "step_names",
           "step_words", "waiting_jobs"]
