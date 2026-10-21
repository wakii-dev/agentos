"""Device step "for each item" → a MAP node over ONE device download (spec
``teach-recorded-workflow-e2e`` R-2 / R-7, D-2; ADR-0090) + typed parameter proposals
(R-5, Q2).

Harness mapping (rules §0): **Orchestration** (the composer emits exactly the map DSL the
compiler folds — ``map_step.compile_map_steps``: a ``map`` node whose ``data.body`` names
ONE device-recording fetch skill, wired upstream → map → a ``merge`` consumer whose input
is named like the body output) + **Context** (the per-item values are DATA — a proposed
``param_set`` the person saves with ``PUT /workflows/{wf}/param-sets/{step}``, never N
copied nodes) + **Validation** (every proposed parameter goes through the ONE validator,
``recording_params.validate_schema``; a proposal it refuses is dropped, never repaired by
guessing).

The analysis expresses "the same download for each of N items" with ``iterate`` on a
``device_recording`` data source (``_job_analyzer_schema_parts.DATA_SOURCE_ITEM_SCHEMA``)::

    {"iterate": {"key": "account_code", "label": "Chi nhánh",
                 "values": [{"label": "Chi nhánh A", "value": "A-01"}, …]}}

The legacy shape (N sources sharing a ``recording_group``) still composes N device steps
(``_device_source.order_for_fan_in``) — the ``device_recon`` lane depends on it (debt
ledgered in the stage handoff).

Pure + deterministic, no I/O. Nothing here is specific to any business process.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from services.runtime.recording_params import (
    LAST_MONTH_END,
    LAST_MONTH_START,
    PARAM_TYPES,
    RecordingParamError,
    validate_schema,
)

from ._device_source import build_device_skill, is_device_source
from ._intake_build_parts import slugify
from ._skill_factory import op_to_skill

#: Same ceiling as ``map_step.MAX_ROWS`` / ``WorkflowParamSetPut.rows.maxItems``.
MAX_ITEMS = 50
#: One browser, one person (spec D-7) — the map's default concurrency.
MAP_CONCURRENCY = 1
#: A fresh, isolated browser profile per row (R-20): each item logs in on its own.
LOGIN_POLICY = "fresh"
#: Keys the spec names for the two ends of a period (R-5, Q2) — a ``range`` marker
#: from the analysis wins; these are the documented fallbacks.
_RANGE_KEYS = {"date_from": "start", "from_date": "start", "date_to": "end", "to_date": "end"}
_RANGE_DEFAULTS = {"start": LAST_MONTH_START, "end": LAST_MONTH_END}
#: A proposal is checked with a placeholder bind (the recording's ``seq`` does not exist
#: until the person records it); only the bind is placeholder, never the rest.
_PROBE_BIND = {"step_seq": 0, "field": "value"}


@dataclass
class MapGroup:
    """The nodes one ``iterate`` source becomes: body + map + merge."""

    specs: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    output_ref: str = ""
    output_node: str = ""
    body_id: str = ""
    map_id: str = ""


def _text(value: Any, limit: int = 200) -> str:
    return str(value).strip()[:limit] if isinstance(value, (str, int, float)) \
        and not isinstance(value, bool) else ""


def _key(raw: Any) -> str:
    key = slugify(_text(raw, 64), fallback="")
    return key if key and key[0].isalpha() else ""


def iterate_of(ds: Any) -> dict[str, Any] | None:
    """The repaired ``iterate`` of a device source, or ``None`` when it has none.

    ``key`` becomes an ASCII snake id (the parameter key); ``values`` keep their order,
    drop empty / duplicate values and stop at :data:`MAX_ITEMS`. An iterate whose key is
    unusable is ``None`` (the source stays a one-shot device step — never a guessed key).
    An empty value list is kept: the map is still the structure, the person fills the
    list in the form."""
    if not is_device_source(ds) or not isinstance(ds.get("iterate"), dict):
        return None
    raw = ds["iterate"]
    key = _key(raw.get("key"))
    if not key:
        return None
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw.get("values") or []:
        value = _text(item.get("value") if isinstance(item, dict) else item)
        if not value or value in seen:
            continue
        seen.add(value)
        label = _text(item.get("label"), 120) if isinstance(item, dict) else ""
        rows.append({"label": label or value, "value": value})
        if len(rows) == MAX_ITEMS:
            break
    return {"key": key, "label": _text(raw.get("label"), 120) or key, "rows": rows}


def _checked(param: dict[str, Any]) -> dict[str, Any] | None:
    """``param`` when the ONE validator accepts it (with a placeholder bind)."""
    try:
        validate_schema({"schema_version": 2, "expectations": None,
                         "params": [{**param, "bind": dict(_PROBE_BIND), "check": None}]})
    except RecordingParamError:
        return None
    return param


def _proposal(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    key = _key(raw.get("key"))
    ptype = str(raw.get("type") or "text").strip().lower()
    if not key or ptype not in PARAM_TYPES or ptype == "enum":
        return None  # an enum without its values is not a proposal, it is a question
    param: dict[str, Any] = {
        "key": key, "label": _text(raw.get("label"), 120) or key, "type": ptype,
        "format": _text(raw.get("format"), 32) or None, "enum_values": None,
        "required": True, "mode": "runtime", "default": None, "min": None, "max": None}
    side = str(raw.get("range") or "").strip().lower() or _RANGE_KEYS.get(key, "")
    if ptype in ("date", "datetime") and side in _RANGE_DEFAULTS:
        param.update(mode="relative", default={"relative": _RANGE_DEFAULTS[side]})
    return _checked(param) or _checked({**param, "format": None})


def param_proposals(ds: Any, iterate: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Typed parameter proposals for a device step (R-5): the source's ``params`` (a date
    range ⇒ ``date`` + ``relative`` "last month", Q2) and, for a map, the iterate key as
    an ``enum`` in ``iterate`` mode. Each passed the ONE validator; ``bind`` is left for
    the person to set on the recorded step (the step does not exist yet)."""
    out: list[dict[str, Any]] = []
    keys: set[str] = set()
    if iterate and iterate["rows"]:
        param = _checked({
            "key": iterate["key"], "label": iterate["label"], "type": "enum", "format": None,
            "enum_values": [r["value"] for r in iterate["rows"]], "required": True,
            "mode": "iterate", "default": None, "min": None, "max": None})
        if param:
            out.append(param)
            keys.add(param["key"])
    for raw in (ds.get("params") if isinstance(ds, dict) else None) or []:
        param = _proposal(raw)
        if param and param["key"] not in keys:
            out.append(param)
            keys.add(param["key"])
    return out


def param_set_proposal(map_id: str, iterate: dict[str, Any]) -> dict[str, Any]:
    """The list the map runs over, as the body of ``PUT /workflows/{wf}/param-sets/{map}``
    (``WorkflowParamSetPut``: rows of ``{label, values}``) — data the person confirms."""
    return {"map_step_id": map_id, "login_policy": LOGIN_POLICY,
            "rows": [{"label": r["label"], "values": {iterate["key"]: r["value"]}}
                     for r in iterate["rows"]]}


def build_map_group(index: int, descriptor: dict[str, Any], iterate: dict[str, Any]) -> MapGroup:
    """One device download replayed per item: the body skill (the ordinary device fetch),
    the ``map`` node (S1-C DSL), and the ``merge`` (concat) that collects one table per
    item — its input named like the body output so the compiler rewires it to
    ``${<map>.<output>}`` and sets ``expected_parts = N`` at run start (fail-closed)."""
    body_spec, body_node = build_device_skill(index, descriptor)
    body_id = body_spec["skill_id"]
    body_out = body_spec["outputs"][0]["name"]
    map_id, merge_id = f"{body_id}_map", f"{body_id}_merge"
    name = str(descriptor.get("name") or body_id)
    merge_spec, merge_node = op_to_skill(
        merge_id,
        {"id": f"op_merge_{body_id}", "kind": "merge", "input_ref": body_out,
         "params": {"mode": "concat", "on_missing_part": "fail"}},
        skill_type="transform", op_label="merge",
        mission=f"Gộp các file '{name}' tải về cho từng {iterate['label']} thành một bảng.",
        node_desc=f"Gộp file của từng {iterate['label']}"[:120], input_refs=[body_out])
    map_node = {"id": map_id, "type": "map", "data": {
        "label": f"Lặp cho từng {iterate['label']}"[:120],
        "desc": f"Chạy '{name}' một lần cho mỗi dòng của danh sách"[:120],
        "body": body_id, "concurrency": MAP_CONCURRENCY, "collect": "list",
        "on_item_error": "fail"}}
    return MapGroup(
        specs=[body_spec, merge_spec], nodes=[body_node, map_node, merge_node],
        # map → body is the containment edge (the compiler drops it); map → merge wires
        # the collected list to its consumer.
        edges=[{"source": map_id, "target": body_id}, {"source": map_id, "target": merge_id}],
        output_ref=merge_spec["outputs"][0]["name"], output_node=merge_id,
        body_id=body_id, map_id=map_id)


__all__ = [
    "LOGIN_POLICY", "MAP_CONCURRENCY", "MAX_ITEMS", "MapGroup", "build_map_group",
    "iterate_of", "param_proposals", "param_set_proposal",
]
