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

N sources replaying one recording fold into ONE map, by DATA only (never name similarity):
the recording the person bound them to (``bound_recording_id``, accepted from a
``_bound_recording_fold`` proposal — always), and for a grounded model analysis
(:func:`fold_iterate_groups` ``plain``) one ``recording_group``, one address with the same
declared param keys (values differ), or one item-numbered name template; an unstamped
analysis (the ``device_recon`` lane double) keeps the legacy N device steps
(``_device_source.order_for_fan_in``; debt ledgered in the stage handoff).

Pure + deterministic, no I/O. Nothing here is specific to any business process.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from services.runtime.recording_params import (
    LAST_MONTH_END,
    LAST_MONTH_START,
    PARAM_TYPES,
    RecordingParamError,
    validate_schema,
)

from ._device_source import build_device_skill, fixed_params_of, is_device_source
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
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    extra_keys: list[str] = []
    for item in raw.get("values") or []:
        value = _text(item.get("value") if isinstance(item, dict) else item)
        if not value or value in seen:
            continue
        seen.add(value)
        label = _text(item.get("label"), 120) if isinstance(item, dict) else ""
        row: dict[str, Any] = {"label": label or value, "value": value}
        # The other per-item fields of the SAME recording (``rows_from_fixed``): each
        # becomes a value of this row and an iterate parameter of its own.
        extra = {_key(k): _text(v) for k, v in ((item.get("extra") if isinstance(item, dict)
                 else None) or {}).items() if _key(k) and _key(k) != key and _text(v)}
        if extra:
            row["extra"] = extra
            extra_keys += [k for k in extra if k not in extra_keys]
        rows.append(row)
        if len(rows) == MAX_ITEMS:
            break
    out = {"key": key, "label": _text(raw.get("label"), 120) or key, "rows": rows}
    if extra_keys:
        out["extra_keys"] = extra_keys
    return out


def _name_tokens(name: Any) -> list[str]:
    return [t for t in re.split(r"[\s_\-]+", _text(name, 200)) if t]


def _varying_token(names: list[str]) -> tuple[list[str], str] | None:
    """``(the token that differs per item, the word before it)`` when the names are one
    template differing in exactly ONE word position (``users_tenant_1`` / ``…_2``)."""
    toks = [_name_tokens(n) for n in names]
    if len(toks) < 2 or len({len(t) for t in toks}) != 1:
        return None
    diff = [i for i in range(len(toks[0])) if len({t[i].casefold() for t in toks}) > 1]
    if len(diff) != 1:
        return None
    at = diff[0]
    return [t[at] for t in toks], (toks[0][at - 1] if at else "")


def _is_ordinal(token: str) -> bool:
    return token.isdigit() or (len(token) == 1 and token.isalpha())


def site_of(raw: Any) -> str:
    """The declared address of a source, normalised structurally (scheme + host lower-case,
    default port and trailing ``/`` dropped, fragment ignored) — ``""`` when it is not an
    http(s) address. Two spellings of one address compare equal; nothing else does."""
    text = _text(raw, 500)
    try:
        parts = urlsplit(text)
        host, port = (parts.hostname or "").rstrip("."), parts.port
    except ValueError:
        return ""
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        return ""
    netloc = host if port in (None, 80 if scheme == "http" else 443) else f"{host}:{port}"
    path = parts.path.rstrip("/")
    return f"{scheme}://{netloc}{path}" + (f"?{parts.query}" if parts.query else "")


def _declared_keys(ds: dict[str, Any]) -> str:
    """The declared shape of a device source: its run-param keys + its fixed-param keys."""
    run = sorted(_key((p or {}).get("key")) for p in ds.get("params") or []
                 if isinstance(p, dict))
    fixed = sorted(fixed_params_of(ds.get("fixed_params")))
    return ",".join(run) + "|" + ",".join(fixed)


def _plain_group_key(ds: dict[str, Any]) -> str:
    """The recording a plain (no ``iterate``, no group) device source replays, by
    STRUCTURAL equality of what it declares: the same address AND the same declared
    run-param and fixed-param keys (only the values may differ); else — for an
    item-numbered name (``… 1`` / ``… A``) — the name template. Never name similarity."""
    url = site_of(ds.get("target_url") or ds.get("url"))
    if url:
        return f"u:{url}|{_declared_keys(ds)}"
    toks = _name_tokens(ds.get("name"))
    if toks and _is_ordinal(toks[-1]):
        keys = sorted(_key((p or {}).get("key")) for p in ds.get("params") or []
                      if isinstance(p, dict))
        return "t:" + " ".join(t.casefold() for t in toks[:-1]) + "|" + ",".join(keys)
    return ""


def rows_from_fixed(names: list[str], fixed: list[dict[str, str]]) -> dict[str, Any] | None:
    """The ``iterate`` read from what differs between the members' fixed params: every
    differing key is a per-item value (the first, sorted, is the map key; the others ride
    in each row's ``extra``) — one row per member, labelled by its name."""
    differing = sorted({k for f in fixed for k in f if len({f.get(k, "") for f in fixed}) > 1})
    key = _key(differing[0]) if differing else ""
    if not key:
        return None
    values = [{"label": n, "value": f.get(differing[0], ""),
               "extra": {k: f.get(k, "") for k in differing[1:]}}
              for n, f in zip(names, fixed)]
    return {"key": key, "label": differing[0], "values": values, "per_item": differing}


def _plain_iterate(members: list[dict[str, Any]]) -> dict[str, Any]:
    """The ``iterate`` of N per-item sources replaying one recording: the fixed fields
    whose values differ per item (:func:`rows_from_fixed`), else the ONE word their names
    differ by (the per-item run parameter, else the word naming the item, is the key).
    Nothing that tells the items apart ⇒ an empty list the person fills (never N copies)."""
    names = [_text(m.get("name"), 120) for m in members]
    fixed = [fixed_params_of(m.get("fixed_params")) for m in members]
    from_fixed = rows_from_fixed(names, fixed)
    if from_fixed:
        return from_fixed
    params = [[p for p in m.get("params") or [] if isinstance(p, dict)] for m in members]
    shared = params[0] if params and all(
        sorted(_key(p.get("key")) for p in ps) == sorted(_key(p.get("key")) for p in params[0])
        for ps in params) else []
    vary = _varying_token(names)
    word = vary[1] if vary and vary[1][:1].isalpha() else ""
    key = (_key(shared[0].get("key")) if len(shared) == 1 else "") or _key(word) or "item"
    label = (_text(shared[0].get("label"), 120) if len(shared) == 1 else "") or word or key
    values = [{"label": n, "value": v} for n, v in zip(names, vary[0])] if vary else []
    return {"key": key, "label": label, "values": values}


def _group_of(ds: dict[str, Any], plain: bool) -> str:
    """Which recording a device source replays, from DATA only: the recording the person
    bound it to (``bound_recording_id`` — :func:`stamp_bound_recordings`), the analyzer's
    ``recording_group``, the same iterated field on the same address, else (``plain``)
    :func:`_plain_group_key`."""
    bound = _text(ds.get("bound_recording_id"), 200)
    if bound:
        return f"r:{bound}"
    group = str(ds.get("recording_group") or "").strip()
    it = ds.get("iterate")
    if group:
        return f"g:{group}"
    if isinstance(it, dict) and it.get("key"):
        # No group named, but the SAME form field iterated on the same address is the
        # same download: one map, not one map per source.
        return f"\x00iterate:{_key(it.get('key'))}|{_text(ds.get('target_url'), 500)}"
    if not isinstance(it, dict) and plain:
        return _plain_group_key(ds)
    return ""


def fold_iterate_groups(sources: list[Any], *, plain: bool = False) -> list[Any]:
    """Sources replaying the SAME recording are ONE map source: the first keeps its place
    (and so its step id — a binding made for it still matches the map body) and records
    the folded members' names (``folded_names`` — the names an analysis rule may still use
    for the map).

    * When any member already says "for each item" (``iterate``; one ``recording_group``,
      or the same ``iterate`` key on the same address) its ``iterate.values`` become the
      union of the group's items (each member's own values, else its ``fixed_params``
      value for the iterate key).
    * Members the person bound to one recording (``bound_recording_id``) always fold — the
      binding is the evidence; the rows are what differs between their fixed params.
    * ``plain`` (a grounded model analysis): N plain device sources of one recording (one
      group, one address with the same declared keys, or one item-numbered name template)
      fold too — :func:`_plain_iterate` reads the items from what differs between them.
      Without it a plain group keeps the legacy N-step shape (``device_recon`` lane double)."""
    groups: dict[str, list[int]] = {}
    names = [_text(ds.get("name")) if isinstance(ds, dict) else "" for ds in sources]
    for i, ds in enumerate(sources):
        if is_device_source(ds):
            group = _group_of(ds, plain)
            if group:
                groups.setdefault(group, []).append(i)
    drop: set[int] = set()
    out = list(sources)
    for group, members in groups.items():
        if len(members) < 2:
            continue
        lead = next((i for i in members if isinstance(sources[i].get("iterate"), dict)), None)
        first = members[0]
        folded = [names[i] for i in members if names[i]]
        if lead is None:
            if not plain and not group.startswith("r:"):
                continue
            raw = _plain_iterate([sources[i] for i in members])
            per_item = set(raw.pop("per_item", None) or [raw["key"]])
            params = [p for p in sources[first].get("params") or []
                      if not (isinstance(p, dict) and _key(p.get("key")) in per_item)]
            fixed = {k: v for k, v in fixed_params_of(sources[first].get("fixed_params")).items()
                     if k not in per_item}
            out[first] = {**sources[first], "iterate": raw, "params": params,
                          "fixed_params": fixed, "folded_names": folded}
        else:
            raw = dict(sources[lead]["iterate"])
            key = raw.get("key")
            values: list[Any] = []
            for i in members:
                it = sources[i].get("iterate")
                if isinstance(it, dict) and it.get("key") == key:
                    values += list(it.get("values") or [])
                fixed = (sources[i].get("fixed_params") or {}).get(key) \
                    if isinstance(sources[i].get("fixed_params"), dict) else None
                if fixed:
                    values.append({"value": fixed})
            out[first] = {**sources[lead], "iterate": {**raw, "values": values},
                          "folded_names": folded}
        drop |= set(members) - {first}
    return [ds for i, ds in enumerate(out) if i not in drop]


def _checked(param: dict[str, Any]) -> dict[str, Any] | None:
    """``param`` when the ONE validator accepts it (with a placeholder bind)."""
    try:
        validate_schema({"schema_version": 2, "expectations": None,
                         "params": [{**param, "bind": dict(_PROBE_BIND), "check": None}]})
    except RecordingParamError:
        return None
    return param


def _proposal(raw: Any, period: dict[str, str] | None = None) -> dict[str, Any] | None:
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
    if ptype in ("date", "datetime"):
        # The run period the person named ("tháng trước", "hôm qua", …) wins; a range
        # end without one keeps the Q2 default (last month). A single date with a named
        # period is the period's start (a month / day picker).
        bounds = ({"start": period["start"], "end": period["end"]} if period
                  else _RANGE_DEFAULTS)
        token = bounds.get(side) or (period["start"] if period else None)
        if token:
            param.update(mode="relative", default={"relative": token})
    return _checked(param) or _checked({**param, "format": None})


def _period_range(period: dict[str, str]) -> list[dict[str, Any]]:
    """``date_from`` / ``date_to`` proposals for a step that names no date field but
    runs over a named period (the person binds them to the recorded fields)."""
    out = []
    for key, label, side in (("date_from", "Từ ngày", "start"), ("date_to", "Đến ngày", "end")):
        param = _checked({
            "key": key, "label": label, "type": "date", "format": None, "enum_values": None,
            "required": True, "mode": "relative", "default": {"relative": period[side]},
            "min": None, "max": None})
        if param:
            out.append(param)
    return out


def param_proposals(ds: Any, iterate: dict[str, Any] | None = None,
                    period: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Typed parameter proposals for a device step (R-5): the source's ``params`` (a date
    range ⇒ ``date`` + ``relative`` "last month", Q2) and, for a map, the iterate key as
    an ``enum`` in ``iterate`` mode. ``period`` — the run period the analysis grounded
    (``_analysis_grounding.analysis_period``) — sets the relative defaults of the dates,
    and proposes a from–to pair when the step names no date at all. Each passed the ONE
    validator; ``bind`` is left for the person to set on the recorded step (the step does
    not exist yet)."""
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
        for extra in iterate.get("extra_keys") or []:
            values = list(dict.fromkeys(r["extra"][extra] for r in iterate["rows"]
                                        if (r.get("extra") or {}).get(extra)))
            param = _checked({
                "key": extra, "label": extra, "type": "enum", "format": None,
                "enum_values": values, "required": True, "mode": "iterate", "default": None,
                "min": None, "max": None}) if values else None
            if param and extra not in keys:
                out.append(param)
                keys.add(extra)
    for raw in (ds.get("params") if isinstance(ds, dict) else None) or []:
        param = _proposal(raw, period)
        if param and param["key"] not in keys:
            out.append(param)
            keys.add(param["key"])
    if period and not any(p["type"] in ("date", "datetime") for p in out):
        out += [p for p in _period_range(period) if p["key"] not in keys]
    return out


def param_set_proposal(map_id: str, iterate: dict[str, Any]) -> dict[str, Any]:
    """The list the map runs over, as the body of ``PUT /workflows/{wf}/param-sets/{map}``
    (``WorkflowParamSetPut``: rows of ``{label, values}``) — data the person confirms."""
    return {"map_step_id": map_id, "login_policy": LOGIN_POLICY,
            "rows": [{"label": r["label"],
                      "values": {iterate["key"]: r["value"], **(r.get("extra") or {})}}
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
    "fold_iterate_groups", "iterate_of", "param_proposals", "param_set_proposal",
    "rows_from_fixed", "site_of",
]
