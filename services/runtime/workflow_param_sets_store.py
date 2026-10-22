"""``workflow_param_sets`` — the rows a map step iterates (spec
``teach-recorded-workflow-e2e`` R-7 / R-20, D-7 / D-14; ADR-0090).

Harness mapping (rules §0): **Context** (the list a map fans out over is DATA,
edited in the form or by chat — never baked into the definition) + **Validation**
(every row value goes through the ONE parameter validator,
``recording_params.validate_params``, against the body recording's ``iterate``
parameters).

* One ``active`` row per (tenant, workflow, map step); an edit archives it and
  inserts a new one (soft-delete by ``status`` — every earlier list stays readable).
* ``row_key`` (``wpr_…``) is minted here and kept across edits: the isolated browser
  profile of a row is keyed on it (``map_step.profile_key``), so re-ordering or
  re-labelling rows never moves a sign-in to another row. A client may only send
  back keys of the current list.
* Tenant isolation: every query filters ``tenant_id`` explicitly (RLS is a
  declarative backstop, not FORCEd — stage-0 AD-S0B-3).

:func:`expand_maps_for_run` is the run-start seam (``load_workflow_def`` activity):
it reads the active lists, expands every map (``map_step.expand_steps``) and emits
the ``pending`` ``map_item`` events.
"""
from __future__ import annotations

import secrets
from typing import Any

from . import map_step
from .map_step import MapStepError

PARAM_SET_PREFIX = "wps_"
ROW_KEY_PREFIX = "wpr_"
ITERATE_MODE = "iterate"
STATUS_ACTIVE = "active"
STATUS_ARCHIVED = "archived"
_COLUMNS = ("param_set_id, workflow_id, step_id, rows, login_policy, status, "
            "updated_by, updated_at")


class ParamSetInvalid(ValueError):
    """Rows refused by validation. ``errors`` are CodedFieldError items
    (``{loc, msg, type, key, reason}``, contracts ``CodedUnprocessable``)."""

    def __init__(self, errors: list[dict]) -> None:
        self.errors = errors
        super().__init__("; ".join(e["msg"] for e in errors))


class NotAMapStep(LookupError):
    """``step_id`` is not a map step of the workflow's definition (route → 404)."""


def _error(loc: list, msg: str, *, type_: str = "param_invalid", key: str | None = None,
           reason: str | None = None) -> dict:
    return {"loc": loc, "msg": msg, "type": type_, "key": key, "reason": reason}


def mint_param_set_id() -> str:
    return f"{PARAM_SET_PREFIX}{secrets.token_hex(8)}"


def mint_row_key() -> str:
    return f"{ROW_KEY_PREFIX}{secrets.token_hex(8)}"


def map_step_of(definition: Any, step_id: str) -> dict:
    """The stored ``kind: map`` step ``step_id`` of a definition, else
    :class:`NotAMapStep`."""
    steps = (definition or {}).get("steps") if isinstance(definition, dict) else None
    for step in steps or []:
        if map_step.is_map_step(step) and step.get("id") == step_id:
            return step
    raise NotAMapStep(f"bước {step_id!r} không phải bước lặp (map) của quy trình")


def iterate_schema(store: Any, *, tenant_id: str, step: dict) -> dict:
    """The body recording's typed schema reduced to its ``iterate`` parameters —
    what one map row supplies. Tenant-scoped: another tenant's recording is
    ``recording_invalid`` exactly like a missing one."""
    from .recording_params import RecordingParamError, normalize_schema

    device = ((step.get("map") or {}).get("body") or {}).get("device") or {}
    recording_id = (device.get("inputs") or {}).get("recording_id")
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT dynamic_param_config FROM skill_recordings "
               "WHERE id = %s AND tenant_id = %s", (recording_id, tenant_id))
    if row is None:
        raise ParamSetInvalid([_error(
            ["body", "rows"], f"bản ghi thao tác {recording_id!r} của bước lặp không còn",
            type_="recording_invalid")])
    try:
        schema = normalize_schema(dict(row).get("dynamic_param_config"))
    except RecordingParamError as exc:
        raise ParamSetInvalid([_error(["body", "rows"], f"tham số của bản ghi hỏng: {exc}",
                                      type_="recording_invalid")]) from exc
    params = [p for p in schema.get("params") or []
              if isinstance(p, dict) and p.get("mode") == ITERATE_MODE]
    return {**schema, "params": params}


def validate_rows(schema: dict, rows: list[dict]) -> list[dict]:
    """Each row's ``values`` against the iterate schema (the ONE validator). Unknown
    keys are refused by name (a value no step would ever use is a silent no-op).
    Returns the rows unchanged; raises :class:`ParamSetInvalid` with every bad row."""
    from .recording_params import ParamInvalid, validate_params

    allowed = {p.get("key") for p in schema.get("params") or []}
    errors: list[dict] = []
    for i, row in enumerate(rows):
        values = row.get("values") or {}
        unknown = sorted(k for k in values if k not in allowed)
        for key in unknown:
            errors.append(_error(["body", "rows", i, "values", key],
                                 f"tham số {key!r} không phải tham số lặp của bản ghi",
                                 key=key, reason="unknown"))
        if unknown:
            continue
        try:
            validate_params(schema, dict(values))
        except ParamInvalid as exc:
            errors.append(_error(["body", "rows", i, "values", exc.key or ""], str(exc),
                                 type_=exc.code, key=exc.key or None, reason=exc.reason))
    if errors:
        raise ParamSetInvalid(errors)
    return rows


def _shape(row: Any) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    updated_at = data.get("updated_at")
    return {
        "param_set_id": data["param_set_id"], "workflow_id": data["workflow_id"],
        "step_id": data["step_id"], "rows": list(data.get("rows") or []),
        "login_policy": data["login_policy"], "status": data["status"],
        "updated_by": data.get("updated_by"),
        "updated_at": updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at,
    }


def get_active(store: Any, *, tenant_id: str, workflow_id: str, step_id: str) -> dict | None:
    with store._conn() as c:
        return _shape(store._fetchone(
            c, f"SELECT {_COLUMNS} FROM workflow_param_sets WHERE tenant_id = %s "
               "AND workflow_id = %s AND step_id = %s AND status = 'active'",
            (tenant_id, workflow_id, step_id)))


def active_for_steps(store: Any, conn: Any, *, tenant_id: str, workflow_id: str,
                     step_ids: list[str]) -> dict[str, dict]:
    rows = store._fetchall(
        conn, f"SELECT {_COLUMNS} FROM workflow_param_sets WHERE tenant_id = %s "
              "AND workflow_id = %s AND status = 'active' AND step_id = ANY(%s)",
        (tenant_id, workflow_id, list(step_ids)))
    return {r["step_id"]: r for r in (_shape(x) for x in rows) if r}


def lock_key(tenant_id: str, workflow_id: str, step_id: str) -> str:
    """The advisory-lock key of one map step's list (writers of it are serialised)."""
    return f"workflow_param_sets|{tenant_id}|{workflow_id}|{step_id}"


def profile_scope(store: Any, conn: Any, *, tenant_id: str, workflow_id: str) -> str:
    """The workflow LINEAGE an isolated profile is keyed on (review MAP-10, AD-PI-1):
    every workflow activated from one teach session (``activated_by_session``) is one
    lineage, so a re-activation keeps each row's sign-in; a workflow without a session
    is its own lineage (``workflow_id``)."""
    row = store._fetchone(conn, "SELECT activated_by_session FROM workflows WHERE id = %s "
                                "AND tenant_id = %s", (workflow_id, tenant_id))
    session = str((dict(row) if row else {}).get("activated_by_session") or "")
    return f"teach-session:{session}" if session and "|" not in session else workflow_id


def lineage_rows(store: Any, conn: Any, *, tenant_id: str, workflow_id: str,
                 step_id: str) -> list[dict]:
    """The rows of the newest ACTIVE list of ``step_id`` on ANOTHER workflow of the
    same lineage (same teach session) — what a re-activation inherits row keys from."""
    row = store._fetchone(
        conn, "SELECT ps.rows FROM workflow_param_sets ps JOIN workflows w "
              "ON w.id = ps.workflow_id AND w.tenant_id = ps.tenant_id "
              "WHERE ps.tenant_id = %s AND ps.step_id = %s AND ps.status = 'active' "
              "AND ps.workflow_id <> %s AND w.activated_by_session = ("
              "SELECT activated_by_session FROM workflows WHERE id = %s AND tenant_id = %s) "
              "ORDER BY ps.updated_at DESC, ps.param_set_id LIMIT 1",
        (tenant_id, step_id, workflow_id, workflow_id, tenant_id))
    return [r for r in (dict(row)["rows"] if row else None) or [] if isinstance(r, dict)]


def adopt_row_keys(rows: list[dict], prior: list[dict]) -> list[dict]:
    """``rows`` (no ``row_key``, e.g. a teach form draft) with the key of the prior row
    they ARE: same values first, then same label; each prior key used once. A row
    that matches nothing gets no key (minted on write)."""
    import json

    def ident(r: dict) -> str:
        return json.dumps(r.get("values") or {}, sort_keys=True, default=str)

    free = [p for p in prior if isinstance(p.get("row_key"), str) and p["row_key"]]
    out = [dict(r) for r in rows]
    for same in (ident, lambda r: r.get("label")):
        for row in out:
            if row.get("row_key"):
                continue
            hit = next((p for p in free if same(p) == same(row)), None)
            if hit is not None:
                row["row_key"] = hit["row_key"]
                free.remove(hit)
    return out


def replace_rows(store: Any, *, tenant_id: str, workflow_id: str, step_id: str,
                 rows: list[dict], login_policy: str, actor: str, conn: Any = None,
                 adopt_keys: frozenset[str] | set[str] = frozenset()) -> dict:
    """Archive the active list and store ``rows`` as the new one, in ONE
    transaction (the old row is locked first; ``conn`` = the caller's transaction).
    Returns ``{param_set, previous_id, added, removed}`` — ``removed`` row keys are
    rows whose isolated profile the machine should delete. Raises
    :class:`ParamSetInvalid` for a ``row_key`` that is neither in the current list nor
    in ``adopt_keys`` (keys inherited from the lineage, :func:`lineage_rows`), or
    repeated."""
    if conn is None:
        with store._conn() as c:
            return replace_rows(store, tenant_id=tenant_id, workflow_id=workflow_id,
                                step_id=step_id, rows=rows, login_policy=login_policy,
                                actor=actor, conn=c, adopt_keys=adopt_keys)
    if login_policy not in map_step.LOGIN_POLICIES:
        raise ParamSetInvalid([_error(["body", "login_policy"],
                                      f"login_policy {login_policy!r} không hợp lệ")])
    new_id = mint_param_set_id()
    c = conn
    # Serialise writers of one list (review MAP-9): two first PUTs would both see
    # no active row and the second INSERT would hit the partial unique index (500).
    # Held to the end of this transaction; the second writer then archives the first.
    store._exec(c, "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (lock_key(tenant_id, workflow_id, step_id),))
    prev = _shape(store._fetchone(
        c, f"SELECT {_COLUMNS} FROM workflow_param_sets WHERE tenant_id = %s "
           "AND workflow_id = %s AND step_id = %s AND status = 'active' FOR UPDATE",
        (tenant_id, workflow_id, step_id)))
    prev_keys = {r.get("row_key") for r in (prev or {}).get("rows") or []}
    stored: list[dict] = []
    errors: list[dict] = []
    seen: set[str] = set()
    for i, row in enumerate(rows):
        key = row.get("row_key")
        if key and key not in prev_keys and key not in adopt_keys:
            errors.append(_error(["body", "rows", i, "row_key"],
                                 f"row_key {key!r} không thuộc danh sách hiện tại",
                                 key="row_key", reason="unknown"))
        elif key and key in seen:
            errors.append(_error(["body", "rows", i, "row_key"],
                                 f"row_key {key!r} lặp lại", key="row_key",
                                 reason="duplicate"))
        key = key or mint_row_key()
        seen.add(key)
        stored.append({"row_key": key, "label": row["label"],
                       "values": dict(row.get("values") or {})})
    if errors:
        raise ParamSetInvalid(errors)
    if prev:
        store._exec(
            c, "UPDATE workflow_param_sets SET status = 'archived', updated_by = %s, "
               "updated_at = NOW() WHERE param_set_id = %s AND tenant_id = %s",
            (actor, prev["param_set_id"], tenant_id))
    store._exec(
        c, "INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, "
           "step_id, rows, login_policy, status, created_by, updated_by) "
           "VALUES (%s, %s, %s, %s, %s, %s, 'active', %s, %s)",
        (new_id, tenant_id, workflow_id, step_id, store._json(stored), login_policy,
         actor, actor))
    param_set = _shape(store._fetchone(
        c, f"SELECT {_COLUMNS} FROM workflow_param_sets WHERE param_set_id = %s "
           "AND tenant_id = %s", (new_id, tenant_id)))
    return {"param_set": param_set, "previous_id": (prev or {}).get("param_set_id"),
            "added": sorted(seen - prev_keys), "removed": sorted(prev_keys - seen)}


def expand_maps_for_run(store: Any, defn: dict, *, run_id: str | None = None) -> dict:
    """Run start: expand every map of ``defn`` from its ACTIVE list and stamp the
    default browser profile on every other machine step (R-20a, also for
    definitions activated before R-20). Called by the ``load_workflow_def``
    activity, so the expansion is frozen into the run's history and a replay never
    re-reads the list. A map without a list (or with a bad one) fails the run
    non-retryably and by name — never a silently skipped fan-out."""
    steps = defn.get("steps") or []
    if not any(map_step.is_map_step(s) for s in steps):
        map_step.stamp_default_profiles(steps)
        return defn
    from temporalio.exceptions import ApplicationError

    from .workflow_versions import runtime_load

    run_id = run_id or runtime_load.current_run_id()
    workflow_id = str(defn.get("id") or "")
    tenant_id = ""
    try:
        if not run_id:
            raise MapStepError("a map step expands only inside a run (no run id)")
        with store._conn() as c:
            row = store._fetchone(c, "SELECT tenant_id FROM runs WHERE run_id = %s", (run_id,))
            tenant_id = str((dict(row) if row else {}).get("tenant_id") or "")
            if not tenant_id:
                raise MapStepError(f"run {run_id!r} has no tenant — cannot read a parameter list")
            sets = active_for_steps(
                store, c, tenant_id=tenant_id, workflow_id=workflow_id,
                step_ids=[s["id"] for s in steps if map_step.is_map_step(s)])
            scope = profile_scope(store, c, tenant_id=tenant_id, workflow_id=workflow_id)
        for step in steps:  # MAP-7: rows against the body recording's CURRENT schema
            if map_step.is_map_step(step) and sets.get(step["id"]):
                validate_rows(iterate_schema(store, tenant_id=tenant_id, step=step),
                              sets[step["id"]]["rows"])
        expanded, items = map_step.expand_steps(
            steps, sets, tenant_id=tenant_id, workflow_id=workflow_id, profile_scope=scope)
    except MapStepError as exc:
        raise ApplicationError(f"MAP_EXPANSION_FAILED: {exc}", type="MAP_EXPANSION_FAILED",
                               non_retryable=True) from exc
    except ParamSetInvalid as exc:  # a stale row fails BEFORE any child reaches a laptop
        raise ApplicationError(f"MAP_EXPANSION_FAILED: param_invalid: {exc}",
                               type="MAP_EXPANSION_FAILED", non_retryable=True) from exc
    for item in items:
        map_step.publish_map_item(run_id=run_id, item=item, status="pending",
                                  tenant_id=tenant_id)
    return {**defn, "steps": expanded}


__all__ = [
    "ITERATE_MODE", "NotAMapStep", "PARAM_SET_PREFIX", "ParamSetInvalid", "ROW_KEY_PREFIX",
    "active_for_steps", "adopt_row_keys", "expand_maps_for_run", "lineage_rows",
    "profile_scope", "get_active", "iterate_schema", "lock_key",
    "map_step_of",
    "mint_param_set_id", "mint_row_key", "replace_rows", "validate_rows",
]
