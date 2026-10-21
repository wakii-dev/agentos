"""Map (fan-out) step — one device skill × a parameter list (spec
``teach-recorded-workflow-e2e`` R-7 / R-20, D-7; ADR-0090).

Harness (rules §0): **Orchestration** — a DSL structure, not a skill type (registry
of 17 unchanged). The list is DATA (``workflow_param_sets``, edited in the form or by
chat): adding a row never changes the workflow's structure. Pure functions only; the
DB side lives in ``workflow_param_sets_store``.

1. **Compile** (activate, ``ai/spec_workflow``): a graph node ``kind: "map"`` with
   ``data.body = <device-recording fetch node>`` folds the body's ``<body>__device``
   machine step + its skill step into ONE stored step::

       {"id": "map_0", "type": "noop", "kind": "map", "inputs": {…body free refs…},
        "map": {"over": {"param_set_id": "wps_…" | null},
                "body": {"device": <edge_dispatch template>, "skill": <skill template>},
                "concurrency": 1, "collect": "list", "on_item_error": "fail",
                "outputs": [<body output names>]}}

   (``dsl.StepType`` has no ``map``; every engine branches on ``kind``.) Edges of the
   body attach to the map; a consumer's ``${<output>}`` becomes ``${map_0.<output>}``,
   declared ``file[]`` (one table per row).
2. **Expand** (run start, ``load_workflow_def`` activity — frozen in history): N
   ``<body>__device[i]`` + N ``<body>[i]`` children and a ``map_collect`` step under
   the map's id. Stable ids ⇒ a retried child is the same ``(run_id, step_id)`` edge
   job. Concurrency c chains device child i after i-c (c = 1: one browser, one
   person). A ``merge`` fed by the map gets ``expected_parts = N`` (fail-closed
   ``parts_missing``).
3. **Collect** (workflow body, deterministic): done when every child is done; one
   list per body output in row order, ``None`` for a missing part.

Profiles (R-20): a one-shot device step ⇒ ``{mode: default, key: null}``; a map
child with ``login_policy = fresh`` ⇒ ``{mode: isolated, key:
sha256(tenant|workflow_id|step_id|row_key)}`` — ids only, never an account. Profile
and ``map_item`` travel in the machine step's ``inputs`` (read by ``edge_dispatch``).
Module-level imports are stdlib only (``workflow_frontier`` runs in the sandbox).
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
from typing import Any

logger = logging.getLogger("agentos.runtime.map_step")

MAP_KIND = "map"
MAP_COLLECT_KIND = "map_collect"
#: Executable step type that carries a map / collect step (``dsl.StepType`` has no
#: ``map``). An engine that does not know ``kind`` must refuse it, never no-op it.
MAP_STEP_TYPE = "noop"
COLLECT_LIST = "list"
ON_ITEM_ERROR_FAIL = "fail"
#: One browser, one person (spec D-7): device children run one at a time.
DEVICE_DEFAULT_CONCURRENCY = 1
#: Same ceiling as ``WorkflowParamSetPut.rows.maxItems``.
MAX_ROWS = 50
LOGIN_FRESH = "fresh"
LOGIN_SHARED = "shared"
LOGIN_POLICIES = frozenset({LOGIN_FRESH, LOGIN_SHARED})
PROFILE_DEFAULT = "default"
PROFILE_ISOLATED = "isolated"
#: Machine job kinds that open a browser and therefore always carry a profile.
PROFILED_JOB_KINDS = frozenset({"replay_web"})
DEVICE_SUFFIX = "__device"
#: ``RunMapItemEvent.status``; the metric counts the outcomes only.
MAP_ITEM_STATUSES = frozenset(
    {"pending", "running", "ok", "failed", "awaiting_login", "account_mismatch"})
METRIC_STATUSES = frozenset({"ok", "failed", "awaiting_login", "account_mismatch"})
#: Keys of the collect output; a body output may not shadow them.
_COLLECT_RESERVED = frozenset({"param_set_id", "total", "expected_parts", "parts"})
_PARAM_SET_ID = re.compile(r"^wps_[0-9a-f]{8,32}$")
_REF = re.compile(r"\$\{([^}]+)\}")


class MapStepError(ValueError):
    """A map that cannot compile or expand. ``ValueError`` so activate maps it to
    GRAPH_INVALID and the load activity fails the run non-retryably."""


# ── shared helpers ───────────────────────────────────────────────────────────

def is_map_step(step: Any) -> bool:
    return isinstance(step, dict) and step.get("kind") == MAP_KIND


def is_map_collect_step(step: Any) -> bool:
    return isinstance(step, dict) and step.get("kind") == MAP_COLLECT_KIND


def child_step_id(base_id: str, index: int) -> str:
    """Stable child id ``<base>[i]`` — ``fetch_0__device[2]``, ``fetch_0[2]``."""
    return f"{base_id}[{index}]"


def profile_key(tenant_id: str, workflow_id: str, step_id: str, row_key: str) -> str:
    """``sha256(tenant|workflow_id|step_id|row_key)`` hex — the isolated profile's
    directory name, from ids only (never a label/value/account). Empty or ``|``-bearing
    parts fail loud (the join would stop being unambiguous)."""
    parts = (tenant_id, workflow_id, step_id, row_key)
    for name, part in zip(("tenant_id", "workflow_id", "step_id", "row_key"), parts):
        if not isinstance(part, str) or not part or "|" in part:
            raise MapStepError(f"profile key part {name} must be a non-empty id without '|'")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def default_profile(label: str | None = None) -> dict:
    return {"mode": PROFILE_DEFAULT, "key": None, "label": label}


def isolated_profile(key: str, label: str | None = None) -> dict:
    return {"mode": PROFILE_ISOLATED, "key": key, "label": label}


def stamp_default_profiles(steps: list[dict]) -> None:
    """R-20a: a browser machine step without a profile runs in the person's own Chrome
    profile. Applied at compile AND run start (definitions activated before R-20)."""
    for step in steps:
        if not isinstance(step, dict) or step.get("activity") != "edge_dispatch":
            continue
        inputs = step.get("inputs")
        if isinstance(inputs, dict) and inputs.get("kind") in PROFILED_JOB_KINDS \
                and not isinstance(inputs.get("profile"), dict):
            inputs["profile"] = default_profile()


def _wire_value(value: Any) -> str:
    """Typed row value → the string a replay's ``dynamic_params`` carry (``true``, ``3``)."""
    return value if isinstance(value, str) else json.dumps(value)


# ── 1. compile (activate) ────────────────────────────────────────────────────

def _node_kind(node: dict) -> str | None:
    data = node.get("data") or {}
    return data.get("stepType") or node.get("type")


def map_nodes(nodes: list[dict]) -> dict[str, dict]:
    """``{map node id: its data}`` — a map names its body by node id
    (``data.body``); a body belongs to exactly one map and is never itself a map."""
    found: dict[str, dict] = {}
    bodies: dict[str, str] = {}
    for node in nodes or []:
        if not isinstance(node, dict) or _node_kind(node) != MAP_KIND or not node.get("id"):
            continue
        data = dict(node.get("data") or {})
        body = data.get("body")
        if not isinstance(body, str) or not body:
            raise MapStepError(f"map node {node['id']!r} names no body node (data.body)")
        if body in bodies:
            raise MapStepError(f"node {body!r} is the body of two maps "
                               f"({bodies[body]!r}, {node['id']!r})")
        bodies[body] = node["id"]
        found[node["id"]] = data
    for mid, data in found.items():
        if data["body"] in found:
            raise MapStepError(f"map {mid!r}: a map cannot be the body of another map")
    return found


def repoint_body_edges(nodes: list[dict], edges: list[dict]) -> list[dict]:
    """Edges that touch a map's body attach to the map (the body runs inside it);
    a map↔body edge disappears, duplicates collapse. No map ⇒ ``edges`` as is."""
    maps = map_nodes(nodes)
    if not maps:
        return edges
    owner = {data["body"]: mid for mid, data in maps.items()}
    out: list[dict] = []
    seen: set[tuple] = set()
    for edge in edges or []:
        if not isinstance(edge, dict):
            continue
        src = owner.get(edge.get("source"), edge.get("source"))
        tgt = owner.get(edge.get("target"), edge.get("target"))
        if src == tgt or (src, tgt) in seen:
            continue
        seen.add((src, tgt))
        out.append({**edge, "source": src, "target": tgt})
    return out


def _rewrite_ref(expr: str, map_id: str, body_id: str, outputs: set[str]) -> str:
    alts = []
    for alt in expr.split(" || "):
        core = alt.strip()
        bare = core[:-1] if core.endswith("?") else core
        if bare in outputs:
            alt = alt.replace(bare, f"{map_id}.{bare}", 1)
        elif bare.startswith(f"{body_id}."):
            alt = alt.replace(f"{body_id}.", f"{map_id}.", 1)
        alts.append(alt)
    return " || ".join(alts)


def _rewrite_value(value: Any, map_id: str, body_id: str, outputs: set[str]) -> Any:
    if isinstance(value, str):
        return _REF.sub(lambda m: "${" + _rewrite_ref(m.group(1), map_id, body_id, outputs)
                        + "}", value)
    if isinstance(value, dict):
        return {k: _rewrite_value(v, map_id, body_id, outputs) for k, v in value.items()}
    if isinstance(value, list):
        return [_rewrite_value(v, map_id, body_id, outputs) for v in value]
    return value


def _map_config(map_id: str, data: dict, device: dict, skill: dict) -> dict:
    over = data.get("over") or {}
    param_set_id = over.get("param_set_id") if isinstance(over, dict) else None
    if param_set_id is not None and not (
            isinstance(param_set_id, str) and _PARAM_SET_ID.match(param_set_id)):
        raise MapStepError(f"map {map_id!r}: over.param_set_id {param_set_id!r} is not wps_…")
    concurrency = data.get("concurrency", DEVICE_DEFAULT_CONCURRENCY)
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or concurrency < 1:
        raise MapStepError(f"map {map_id!r}: concurrency must be an integer ≥ 1")
    if data.get("collect", COLLECT_LIST) != COLLECT_LIST:
        raise MapStepError(f"map {map_id!r}: collect must be 'list'")
    if data.get("on_item_error", ON_ITEM_ERROR_FAIL) != ON_ITEM_ERROR_FAIL:
        raise MapStepError(f"map {map_id!r}: on_item_error must be 'fail'")
    spec = (skill.get("config") or {}).get("skill_spec") or {}
    outputs = [str(o["name"]) for o in spec.get("outputs") or []
               if isinstance(o, dict) and o.get("name")]
    clash = sorted(set(outputs) & _COLLECT_RESERVED)
    if clash:
        raise MapStepError(f"map {map_id!r}: body output name(s) {clash} are reserved")
    strip = ("depends_on",)
    return {
        "over": {"param_set_id": param_set_id},
        "body": {"device": {k: v for k, v in device.items() if k not in strip},
                 "skill": {k: v for k, v in skill.items() if k not in strip}},
        "concurrency": concurrency, "collect": COLLECT_LIST,
        "on_item_error": ON_ITEM_ERROR_FAIL, "outputs": outputs,
    }


def _declare_list_inputs(step: dict, map_id: str) -> None:
    """A consumer input fed by ``${map.<output>}`` receives one table per row:
    declare it ``file[]`` so the interpreter hands the op a list of frames."""
    spec = (step.get("config") or {}).get("skill_spec")
    if not isinstance(spec, dict):
        return
    fed = {k for k, v in (step.get("inputs") or {}).items()
           if isinstance(v, str) and "${" + map_id + "." in v}
    if not fed:
        return
    spec = copy.deepcopy(spec)
    for decl in spec.get("inputs") or []:
        if isinstance(decl, dict) and decl.get("name") in fed:
            decl["type"] = "file[]"
    step["config"] = {**step["config"], "skill_spec": spec}


def compile_map_steps(steps: list[dict], nodes: list[dict],
                      deps: dict[str, list[str]]) -> list[dict]:
    """Fold each map's body into one ``kind: map`` step (see the module docstring)
    and stamp the default profile on every other browser machine step. ``deps``
    (``spec_workflow``'s edge map) is updated in place so the barrier checks see
    the folded graph. Fail-loud (:class:`MapStepError`) on a body that is not a
    device-recording download."""
    maps = map_nodes(nodes)
    if not maps:
        stamp_default_profiles(steps)
        return steps
    by_id = {s.get("id"): s for s in steps if isinstance(s, dict)}
    folded: set[str] = set()
    compiled: dict[str, dict] = {}
    for mid, data in maps.items():
        body_id = data["body"]
        device_id = f"{body_id}{DEVICE_SUFFIX}"
        placeholder, skill, device = by_id.get(mid), by_id.get(body_id), by_id.get(device_id)
        if placeholder is None:
            raise MapStepError(f"map node {mid!r} did not compile to a step")
        dev_in = (device or {}).get("inputs") or {}
        if (skill is None or skill.get("type") != "ai_generated" or device is None
                or device.get("activity") != "edge_dispatch"
                or dev_in.get("kind") not in PROFILED_JOB_KINDS or dev_in.get("expect")):
            raise MapStepError(
                f"map {mid!r}: body {body_id!r} must be a skill that downloads a file by "
                "replaying a recording on the person's machine (fetch, device_recording)")
        step = {"id": mid, "type": MAP_STEP_TYPE, "kind": MAP_KIND,
                "title": placeholder.get("title") or data.get("label") or mid,
                "inputs": {k: v for k, v in (skill.get("inputs") or {}).items()
                           if not k.startswith("_")},
                "map": _map_config(mid, data, device, skill)}
        if placeholder.get("depends_on"):
            step["depends_on"] = list(placeholder["depends_on"])
        compiled[mid] = step
        folded.update({body_id, device_id})
        deps.pop(body_id, None)
        deps.pop(device_id, None)
    out: list[dict] = []
    for step in steps:
        sid = step.get("id") if isinstance(step, dict) else None
        if sid in folded:
            continue
        if sid in compiled:
            out.append(compiled[sid])
            continue
        stray = sorted(set(step.get("depends_on") or []) & folded)
        if stray:
            raise MapStepError(f"step {sid!r} depends on {stray}, which run inside a map")
        for mid in set(step.get("depends_on") or []) & set(compiled):
            body = compiled[mid]["map"]
            outputs = set(body["outputs"])
            step["inputs"] = _rewrite_value(step.get("inputs") or {}, mid,
                                            maps[mid]["body"], outputs)
            _declare_list_inputs(step, mid)
        out.append(step)
    stamp_default_profiles(out)
    return out


# ── 2. expand (run start) ────────────────────────────────────────────────────

def _expand_one(step: dict, param_set: dict, *, tenant_id: str,
                workflow_id: str) -> tuple[list[dict], list[dict]]:
    from services.runtime.ai.device_step import DEVICE_OBJECT_KEY_INPUT

    mid = step["id"]
    cfg = step.get("map") or {}
    rows = param_set.get("rows")
    if not isinstance(rows, list) or not rows:
        raise MapStepError(f"map {mid!r}: the parameter list is empty — add at least one row")
    if len(rows) > MAX_ROWS:
        raise MapStepError(f"map {mid!r}: {len(rows)} rows exceed the limit of {MAX_ROWS}")
    login = param_set.get("login_policy") or LOGIN_FRESH
    if login not in LOGIN_POLICIES:
        raise MapStepError(f"map {mid!r}: unknown login_policy {login!r}")
    device_t, skill_t = cfg["body"]["device"], cfg["body"]["skill"]
    concurrency = int(cfg.get("concurrency") or DEVICE_DEFAULT_CONCURRENCY)
    upstream = list(step.get("depends_on") or [])
    total = len(rows)
    children: list[dict] = []
    items: list[dict] = []
    seen_keys: set[str] = set()
    for i, row in enumerate(rows):
        row_key, label = row.get("row_key"), row.get("label")
        if not isinstance(row_key, str) or not row_key or row_key in seen_keys:
            raise MapStepError(f"map {mid!r}: row {i} has a missing or repeated row_key")
        seen_keys.add(row_key)
        label = label if isinstance(label, str) and label else row_key
        dev_id = child_step_id(device_t["id"], i)
        skill_id = child_step_id(skill_t["id"], i)
        device = copy.deepcopy(device_t)
        inputs = device["inputs"]
        inputs["step_id"] = dev_id
        inputs["dynamic_params"] = {
            **(inputs.get("dynamic_params") or {}),
            **{str(k): _wire_value(v) for k, v in (row.get("values") or {}).items()}}
        inputs["profile"] = (
            isolated_profile(profile_key(tenant_id, workflow_id, mid, row_key), label)
            if login == LOGIN_FRESH else default_profile(label))
        inputs["map_item"] = {"step_id": mid, "index": i, "total": total,
                              "row_label": label, "row_key": row_key}
        device.update(id=dev_id, title=f"{device.get('title') or dev_id} — {label}",
                      map_of=mid)
        device_deps = upstream + (
            [child_step_id(device_t["id"], i - concurrency)] if i >= concurrency else [])
        if device_deps:
            device["depends_on"] = device_deps
        skill = copy.deepcopy(skill_t)
        skill.update(id=skill_id, title=f"{skill.get('title') or skill_id} — {label}",
                     map_of=mid, depends_on=[*upstream, dev_id])
        skill.setdefault("inputs", {})[DEVICE_OBJECT_KEY_INPUT] = "${" + dev_id + ".object_key}"
        children += [device, skill]
        items.append({"index": i, "row_key": row_key, "row_label": label,
                      "step_id": skill_id, "device_step_id": dev_id})
    collect = {"id": mid, "type": MAP_STEP_TYPE, "kind": MAP_COLLECT_KIND,
               "title": step.get("title") or mid,
               "depends_on": [it["step_id"] for it in items],
               "map_collect": {"param_set_id": param_set.get("param_set_id"),
                               "total": total, "outputs": list(cfg.get("outputs") or []),
                               "items": items}}
    return [*children, collect], items


def _set_expected_parts(steps: list[dict], totals: dict[str, int]) -> None:
    """A ``merge`` whose ``input_ref`` is an input fed by ``${map.…}`` must see
    exactly N parts (fail-closed): N comes from the param set, i.e. from data."""
    for step in steps:
        spec = (step.get("config") or {}).get("skill_spec") if isinstance(step, dict) else None
        if not isinstance(spec, dict):
            continue
        fed: dict[str, int] = {}
        for name, value in (step.get("inputs") or {}).items():
            for mid, total in totals.items():
                if isinstance(value, str) and "${" + mid + "." in value:
                    fed[name] = total
        if not fed:
            continue
        spec = copy.deepcopy(spec)
        for op in spec.get("operations") or []:
            ref = op.get("input_ref") if isinstance(op, dict) else None
            if op.get("kind") == "merge" and isinstance(ref, str) and ref in fed:
                params = op.setdefault("params", {})
                params["expected_parts"] = fed[ref]
                params["on_missing_part"] = "fail"
        step["config"] = {**step["config"], "skill_spec": spec}


def expand_steps(steps: list[dict], param_sets: dict[str, dict], *, tenant_id: str,
                 workflow_id: str) -> tuple[list[dict], list[dict]]:
    """``(steps with every map expanded, [map item for the pending event])``.

    ``param_sets`` maps a map step id to its ACTIVE ``workflow_param_sets`` row
    (``param_set_id``, ``rows``, ``login_policy``). A map without one fails loud —
    a run never silently skips a fan-out. Pure and deterministic: the same param
    set always yields the same ids, profiles and order."""
    out: list[dict] = []
    events: list[dict] = []
    totals: dict[str, int] = {}
    for step in steps:
        if not is_map_step(step):
            out.append(step)
            continue
        param_set = param_sets.get(step["id"])
        if not param_set:
            raise MapStepError(
                f"map {step['id']!r} has no active parameter list — fill it in before running")
        expanded, items = _expand_one(step, param_set, tenant_id=tenant_id,
                                      workflow_id=workflow_id)
        out += expanded
        totals[step["id"]] = len(items)
        events += [{"step_id": step["id"], "child_step_id": it["device_step_id"],
                    "index": it["index"], "total": len(items),
                    "row_label": it["row_label"]} for it in items]
    if totals:
        _set_expected_parts(out, totals)
    stamp_default_profiles(out)
    return out, events


# ── 3. collect (workflow body) ───────────────────────────────────────────────

def collect(step: dict, vars_: dict) -> dict:
    """The map's output once every child ran: one list per body output, in row
    order, ``None`` where a child produced nothing (a skipped child) — the merge
    downstream then fails closed with ``parts_missing``. Pure (workflow-safe)."""
    cfg = step.get("map_collect") or {}
    outputs = list(cfg.get("outputs") or [])
    total = int(cfg.get("total") or 0)
    lists: dict[str, list] = {name: [] for name in outputs}
    parts: list[dict] = []
    for item in cfg.get("items") or []:
        result = vars_.get(item["step_id"])
        ok = isinstance(result, dict) and not result.get("skipped")
        parts.append({"index": item["index"], "row_key": item["row_key"],
                      "row_label": item["row_label"], "step_id": item["step_id"], "ok": ok})
        for name in outputs:
            lists[name].append(result.get(name) if ok else None)
    return {"param_set_id": cfg.get("param_set_id"), "total": total,
            "expected_parts": total, "parts": parts, **lists}


# ── run events + metric ──────────────────────────────────────────────────────

_ITEMS_TOTAL: Any = None


def _items_counter() -> Any:
    global _ITEMS_TOTAL
    if _ITEMS_TOTAL is None:
        from prometheus_client import Counter

        _ITEMS_TOTAL = Counter(
            "agentos_map_items_total",
            "Map (fan-out) items by outcome (spec teach-recorded-workflow-e2e R-7)",
            ["status"])
    return _ITEMS_TOTAL


def publish_map_item(*, run_id: str, item: dict, status: str,
                     tenant_id: str | None = None) -> None:
    """One ``map_item`` run event (``RunMapItemEvent``: ``step_id`` = the map, ``index``,
    ``total``, ``row_label``, ``child_step_id``) + an outcome in
    ``agentos_map_items_total{status}``. Publishing is best-effort (the durable state
    is the step/job row); an unknown status raises."""
    if status not in MAP_ITEM_STATUSES:
        raise ValueError(f"unknown map item status {status!r}")
    if status in METRIC_STATUSES:
        _items_counter().labels(status=status).inc()
    data = {"step_id": item["step_id"], "child_step_id": item.get("child_step_id"),
            "index": int(item["index"]), "total": int(item["total"]),
            "row_label": item.get("row_label"), "status": status}
    from services.api.run_frames import RunFrameInvalid, publish_run_frame
    try:  # the ONE validated run-frame publisher (contract RunMapItemEvent)
        publish_run_frame(run_id, "map_item", data, tenant=tenant_id)
    except RunFrameInvalid:
        raise  # an emitter bug, never a bus hiccup: fail loud
    except Exception as exc:  # noqa: BLE001 — notification only, state is durable
        logger.warning("map_item publish failed (run=%s step=%s): %s",
                       run_id, item.get("step_id"), exc)


__all__ = [
    "LOGIN_POLICIES", "MAP_COLLECT_KIND", "MAP_KIND", "MapStepError", "collect",
    "compile_map_steps", "default_profile", "expand_steps", "is_map_step", "profile_key",
    "publish_map_item", "repoint_body_edges", "stamp_default_profiles",
]
