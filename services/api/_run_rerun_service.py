"""Re-run a finished run from its detail page (spec run-rerun, GitLab #2684).

Harness mapping (rules G0): **Context** — the inputs of a new run come back from the
stored record of the old one (``runs.inputs_json``), not from a person's memory;
**Validation** — those inputs then go through every check of ``POST /runs`` again
against the CURRENT workflow (``_run_start_flow``), so a value the newest version no
longer accepts is refused on its input, never silently run.

ONE place decides what of an old run may come back (:func:`rerun_inputs_of`): only the
keys the current workflow declares as run inputs; never a ``_*`` key, ``chain`` or a
server-owned stamp (``_handoff`` / ``_spawn_key`` / ``_on_behalf_of`` / the clock …).
The same filter backs ``GET /v2/runs/{id}/inputs``, the ``mode`` of the
``run.rerun_requested`` audit and ``dropped_inputs``. A re-run never opens a second
dispatch path: both Portal buttons start the new run through ``POST /runs`` with
``rerun_of`` (D-1); this module only loads + gates the source run.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from .errors import workflow_problem

logger = logging.getLogger("agentos.api.run_rerun")

#: Statuses of a run that has ended (spec R-5): only these may be re-run.
TERMINAL_STATUSES = frozenset({"succeeded", "partially_failed", "failed", "degraded",
                               "cancelled"})
#: Object keys a person's upload lands under (``routes_uploads``); a value with this
#: prefix is a file of the run, shown by name and re-checked for existence.
_FILE_KEY_PREFIX = "tenants/"


def stored_inputs(run: dict) -> dict:
    """The run row's recorded inputs (``store._row`` parses ``inputs_json`` into
    ``inputs``; a raw JSON string is parsed too). ``{}`` when nothing is recorded."""
    inputs = run.get("inputs")
    if not isinstance(inputs, dict):
        raw = run.get("inputs_json")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                raw = None
        inputs = raw if isinstance(raw, dict) else {}
    return inputs


def declared_inputs(definition: Any) -> list[dict]:
    """The run inputs the current workflow declares — the definition's ``inputs`` or,
    for a legacy team-built workflow without them, the ones derived from its steps (the
    same rule ``GET /workflows/{id}`` serves the run form)."""
    if not isinstance(definition, dict):
        return []
    declared = definition.get("inputs")
    if not declared:
        from services.runtime.ai.spec_workflow import derive_run_inputs_from_definition

        declared = derive_run_inputs_from_definition(definition)
    return [d for d in declared or [] if isinstance(d, dict) and d.get("name")]


async def served_definition(workflow_id: str, principal) -> dict:
    """The run inputs the Portal run form shows for ``workflow_id`` — exactly what
    ``GET /workflows/{id}`` serves (declared / derived inputs + a taught recording's
    runtime params such as ``from_Date`` + the upload-type fixes) — as a definition-shaped
    ``{"inputs": [...]}`` for :func:`declared_inputs`. Review Pass 1: filtering by the raw
    ``definition_json.inputs`` dropped every recording runtime param (the "tháng trước"
    case of R-4) as ``dropped_inputs``, so "Chạy lại" of a recording workflow always
    failed ``param_missing``. Call it only after the tenant / worker gate
    (``resolve_workflow_for_run``) passed."""
    from .routes_workflows import get_workflow

    workflow = await get_workflow(workflow_id, principal)
    return {"inputs": [d for d in (workflow.get("inputs") or []) if isinstance(d, dict)]}


def _is_user_key(key: Any) -> bool:
    """A key a person typed or uploaded — never a server stamp (``_*``, ``chain``)."""
    from services.runtime.session_runner_gate import SERVER_OWNED_RUN_INPUT_KEYS

    return (isinstance(key, str) and bool(key) and not key.startswith("_")
            and key != "chain" and key not in SERVER_OWNED_RUN_INPUT_KEYS)


def user_inputs(inputs: dict | None, definition: Any) -> tuple[dict, list[str]]:
    """``(kept, dropped)``: the person's keys of ``inputs`` the current workflow still
    declares, and the names of the person's keys it no longer declares (sorted)."""
    names = {str(d["name"]) for d in declared_inputs(definition)}
    kept: dict = {}
    dropped: list[str] = []
    for key, value in (inputs or {}).items():
        if not _is_user_key(key):
            continue
        if key in names:
            kept[key] = value
        else:
            dropped.append(key)
    return kept, sorted(dropped)


def file_keys(value: Any) -> list[str]:
    """The tenant object keys a run input value names (one key or a list of keys)."""
    refs = value if isinstance(value, (list, tuple)) else [value]
    return [r for r in refs if isinstance(r, str) and r.lstrip("/").startswith(_FILE_KEY_PREFIX)]


def rerun_inputs_of(run: dict, definition: Any) -> dict:
    """What of ``run`` comes back for a re-run (D-2): ``inputs`` (non-file values),
    ``files`` (``{input: [{key, filename}]}`` — the old run's uploads, shown by name) and
    ``dropped_inputs`` (keys the current workflow no longer declares)."""
    kept, dropped = user_inputs(stored_inputs(run), definition)
    inputs: dict = {}
    files: dict[str, list[dict]] = {}
    for key, value in kept.items():
        keys = file_keys(value)
        if keys:
            files[key] = [{"key": k, "filename": PurePosixPath(k).name} for k in keys]
        else:
            inputs[key] = value
    return {"inputs": inputs, "files": files, "dropped_inputs": dropped}


def has_clock(run: dict) -> bool:
    """The old run carries a frozen parameter clock (MAP-1); without one a re-run
    resolves relative values against the re-run instant (R-4)."""
    from services.runtime.run_param_check import PARAM_CLOCK_KEY

    return stored_inputs(run).get(PARAM_CLOCK_KEY) is not None


def rerun_clock(run: dict) -> datetime | None:
    """The instant a re-run of ``run`` checks + freezes its relative values against
    (D-3): the old run's ``_param_clock`` in its own zone; None (= now) when the old run
    has none. A malformed clock is a server bug — refused, never silently "now"."""
    from zoneinfo import ZoneInfo

    from services.runtime.run_param_check import ParamClockInvalid, clock_of

    try:
        at, zone = clock_of(stored_inputs(run))
    except ParamClockInvalid as exc:
        logger.error("rerun refused: run %s has a malformed parameter clock: %s",
                     run.get("run_id"), exc)
        raise _problem("RESOURCE_CONFLICT", run, "Mốc thời gian của ca trước bị hỏng.",
                       "The previous run's parameter clock is malformed.",
                       reason="clock_invalid") from exc
    return at.astimezone(ZoneInfo(zone)) if at is not None else None


def rerun_mode(submitted: dict | None, run: dict, definition: Any) -> str:
    """``as_is`` when the person's submitted values equal what :func:`rerun_inputs_of`
    gave back (the "Chạy lại" button), else ``edited`` ("Sửa dữ liệu rồi chạy")."""
    old, _ = user_inputs(stored_inputs(run), definition)
    new, _ = user_inputs(submitted, definition)
    return "as_is" if new == old else "edited"


def _problem(code: str, run: dict | None, detail: str, detail_en: str, *,
             reason: str, run_id: str | None = None):
    return workflow_problem(
        code, detail=detail, detail_en=detail_en, scope="run", phase="start",
        resource_id=run_id or (run or {}).get("run_id"),
        resolution="Mở lại ca làm từ danh sách rồi thử lại.",
        resolution_en="Open the run again from the list and retry.",
        extensions={"reason": reason})


def load_rerun_source(store, run_id: str, principal, *, workflow_id: str) -> dict:
    """The run ``rerun_of`` names, gated as ``GET /runs/{id}`` is (D-3, R-6): unknown ⇒
    404; not visible to the caller (``_run_visible_to``: own run, admin, oversight) ⇒
    403; another workflow's run ⇒ 422; still running / waiting ⇒ 409."""
    from .routes_runs_views import _run_visible_to

    run = store.get_run(run_id)
    if not run:
        raise _problem("RUN_NOT_FOUND", None, "Không tìm thấy ca làm cần chạy lại.",
                       "The run to re-run was not found.", reason="rerun_source_missing",
                       run_id=run_id)
    if not _run_visible_to(run, principal):
        raise _problem("PERMISSION_DENIED", run, "Bạn không xem được ca làm này nên không "
                       "chạy lại được.", "You cannot view this run, so you cannot re-run it.",
                       reason="rerun_source_forbidden")
    if run.get("workflow_id") != workflow_id:
        raise _problem("VALIDATION_ERROR", run, "Ca làm này thuộc quy trình khác.",
                       "This run belongs to another workflow.",
                       reason="rerun_workflow_mismatch")
    assert_terminal(run)
    return run


def assert_terminal(run: dict) -> None:
    """A run still running / waiting cannot be re-run (R-5) ⇒ 409."""
    if run.get("status") not in TERMINAL_STATUSES:
        raise _problem("RESOURCE_CONFLICT", run, "Ca làm chưa kết thúc nên chưa chạy lại "
                       "được.", "The run has not finished yet, so it cannot be re-run.",
                       reason="rerun_source_not_finished")


def can_rerun(store, run: dict, principal) -> bool:
    """The server's ``can_rerun`` (D-5) for a run the caller already sees: ended ∧ the
    run names a workflow ∧ the caller may START that workflow now — its tenant + THE run
    rule (``resolve_workflow_for_run`` → ``membership_access.may_trigger``:
    ``runs.trigger`` ∧ assignment, or an explicit runner row of its worker — spec
    kb-chat-intent-access R-9 / OQ-7, B 2026-12-11). No separate ``runs.trigger`` check
    here: re-run follows exactly the rule of run. The Portal shows the buttons only on
    this flag."""
    from fastapi import HTTPException

    from .auth import tenant_of
    from .errors import AppException
    from . import _run_start_service as start_service

    workflow_id = run.get("workflow_id")
    if run.get("status") not in TERMINAL_STATUSES or not workflow_id:
        return False
    try:
        start_service.resolve_workflow_for_run(store, workflow_id, tenant_of(principal),
                                               principal=principal)
    except (AppException, HTTPException):
        return False
    return True


def without_source_files(inputs: dict | None, run: dict) -> dict:
    """``inputs`` minus the file keys the source run already used (D-2): those were
    authorized when that run started and the caller may view it, so the Portal upload
    registry (``require_owned_uploads``, keyed by uploader) is asked only about NEW
    files — an admin / approver re-running a co-worker's run keeps its files."""
    old = {k for v in stored_inputs(run).values() for k in file_keys(v)}
    out: dict = {}
    for key, value in (inputs or {}).items():
        if isinstance(value, list):
            rest = [ref for ref in value if ref not in old]
            if rest:
                out[key] = rest
        elif not (isinstance(value, str) and value in old):
            out[key] = value
    return out


__all__ = [
    "TERMINAL_STATUSES", "assert_terminal", "can_rerun", "declared_inputs", "file_keys",
    "has_clock", "load_rerun_source", "rerun_clock", "rerun_inputs_of", "rerun_mode",
    "served_definition", "stored_inputs", "user_inputs", "without_source_files",
]
