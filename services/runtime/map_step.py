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
        "map": {"over": {"param_set_id": "wps_…" | null}
                        | {"input": <run input>, "column": <header>, "key": "sheet_row"},
                "body": {"device": <edge_dispatch template>, "skill": <skill template>},
                "concurrency": 1, "collect": "list", "on_item_error": "fail" | "collect",
                "outputs": [<body output names>]}}   (+ "login_policy" when over.input)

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
   list per body output in row order, ``None`` for a missing part. Rows from a run
   input column and ``on_item_error = collect`` live in ``map_items`` (H6).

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
#: H6: a failed child becomes one failed row (``map_items``), the run goes on.
ON_ITEM_ERROR_COLLECT = "collect"
#: Collect-mode child marker / the skill child's device child / a caught failure.
ITEM_ERROR_KEY = "map_item_error"
ITEM_SOURCE_KEY = "map_item_source"
FAILED_KEY = "map_item_failed"
#: H4 ``__read_status`` of a row whose page could not be read at all.
READ_FAILED = "failed"
#: One browser, one person (spec D-7): device children run one at a time.
DEVICE_DEFAULT_CONCURRENCY = 1
#: Items per map when the caller passes none; the run-start seam passes
#: ``config_tunables.get_map_max_rows()`` (same bound as the param-set PUT).
DEFAULT_MAX_ROWS = 500
LOGIN_FRESH = "fresh"
LOGIN_SHARED = "shared"
LOGIN_POLICIES = frozenset({LOGIN_FRESH, LOGIN_SHARED})
PROFILE_DEFAULT = "default"
PROFILE_ISOLATED = "isolated"
#: Machine job kinds that open a browser and therefore always carry a profile.
PROFILED_JOB_KINDS = frozenset({"replay_web"})
DEVICE_SUFFIX = "__device"
#: Keys of the collect output; a body output may not shadow them.
_COLLECT_RESERVED = frozenset({"param_set_id", "total", "expected_parts", "parts"})
_PARAM_SET_ID = re.compile(r"^wps_[0-9a-f]{8,32}$")
_REF = re.compile(r"\$\{([^}]+)\}")


class MapStepError(ValueError):
    """A map that cannot compile or expand. ``ValueError`` so activate maps it to
    GRAPH_INVALID and the load activity fails the run non-retryably. ``code`` names
    the cause a person can act on (``map_rows_empty`` / ``map_rows_over_limit``)."""

    def __init__(self, msg: str, code: str | None = None) -> None:
        super().__init__(msg)
        self.code = code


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


def skill_steps(steps: Any) -> list[dict]:
    """Every skill template of a stored definition: each step and, for a compiled
    ``kind: map`` step, its body's skill (``map.body.skill``). THE walker for
    "which recordings does this workflow replay" (run-start check, run form), so a
    map body is never skipped (review MAP-2)."""
    out: list[dict] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        out.append(step)
        body = (step.get("map") or {}).get("body") if is_map_step(step) else None
        if isinstance(body, dict) and isinstance(body.get("skill"), dict):
            out.append(body["skill"])
    return out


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


def read_failure(result: Any) -> str | None:
    """``__read_reason`` of a row whose machine job succeeded but whose page read FAILED
    (an H4 one-row frame with ``__read_status == "failed"``; TD-1907), else ``None``.
    Inline records or a frame envelope's ``records``; a spilled table is not opened."""
    if not isinstance(result, dict):
        return None
    for value in result.values():
        records = value.get("records") if isinstance(value, dict) else value
        for record in records if isinstance(records, list) else ():
            if isinstance(record, dict) and record.get("__read_status") == READ_FAILED:
                return str(record.get("__read_reason") or "read_failed")
    return None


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
    from .map_items import compile_item_config

    items = compile_item_config(map_id, data)  # over / on_item_error / login_policy
    concurrency = data.get("concurrency", DEVICE_DEFAULT_CONCURRENCY)
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or concurrency < 1:
        raise MapStepError(f"map {map_id!r}: concurrency must be an integer ≥ 1")
    if data.get("collect", COLLECT_LIST) != COLLECT_LIST:
        raise MapStepError(f"map {map_id!r}: collect must be 'list'")
    spec = (skill.get("config") or {}).get("skill_spec") or {}
    outputs = [str(o["name"]) for o in spec.get("outputs") or []
               if isinstance(o, dict) and o.get("name")]
    clash = sorted(set(outputs) & _COLLECT_RESERVED)
    if clash:
        raise MapStepError(f"map {map_id!r}: body output name(s) {clash} are reserved")
    strip = ("depends_on",)
    # ``over.param_set_id`` is INFORMATIONAL (which list was active at activation):
    # expansion always reads the ACTIVE list of (tenant, workflow, step) so an edit
    # of the rows applies to the next run without re-activating (review MAP-14).
    return {
        "over": items.pop("over"),
        "body": {"device": {k: v for k, v in device.items() if k not in strip},
                 "skill": {k: v for k, v in skill.items() if k not in strip}},
        "concurrency": concurrency, "collect": COLLECT_LIST, **items, "outputs": outputs,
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
        # Every step's refs to a body output (also a 2-hop consumer's): the body
        # no longer exists as a step, so ``${out}`` can only mean the map's list.
        for mid in compiled:
            body = compiled[mid]["map"]
            outputs = set(body["outputs"])
            step["inputs"] = _rewrite_value(step.get("inputs") or {}, mid,
                                            maps[mid]["body"], outputs)
            _declare_list_inputs(step, mid)
        out.append(step)
    stamp_default_profiles(out)
    return out


# ── 2. expand (run start) ────────────────────────────────────────────────────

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
            if not isinstance(op, dict) or op.get("kind") != "merge":
                continue
            ref = op.get("input_ref")
            refs = [r for r in (ref if isinstance(ref, list) else [ref]) if r in fed]
            if refs:  # a merge fed by the map directly (one ref or one of a list)
                params = op.setdefault("params", {})
                params["expected_parts"] = sum(fed[r] for r in refs)
                params["on_missing_part"] = "fail"
        step["config"] = {**step["config"], "skill_spec": spec}


def expand_steps(steps: list[dict], param_sets: dict[str, dict], *, tenant_id: str,
                 workflow_id: str, profile_scope: str | None = None,
                 max_rows: int = DEFAULT_MAX_ROWS, breaker: int = 0
                 ) -> tuple[list[dict], list[dict]]:
    """``(steps with every map expanded, [map item for the pending event])``.

    ``param_sets`` maps a map step id to its ACTIVE ``workflow_param_sets`` row
    (``param_set_id``, ``rows``, ``login_policy``). A map without one fails loud —
    a run never silently skips a fan-out. Pure and deterministic: the same param
    set always yields the same ids, profiles and order. ``profile_scope`` is the
    workflow lineage an isolated profile is keyed on (default ``workflow_id``). Rows
    beyond ``max_rows`` fail loud (``map_rows_over_limit``); one map's children and
    collect step are built by ``map_items.expand_one`` (size budget, H6), which also
    applies ``breaker`` (consecutive failed rows that pause a collect-mode map; 0 = off)."""
    from .map_items import expand_one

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
        expanded, items = expand_one(step, param_set, tenant_id=tenant_id,
                                     workflow_id=workflow_id, profile_scope=profile_scope,
                                     max_rows=max_rows, breaker=breaker)
        out += expanded
        totals[step["id"]] = len(items)
        events += [{"step_id": step["id"], "child_step_id": it["device_step_id"],
                    "index": it["index"], "total": len(items), "row_label": it["row_label"],
                    "status": "failed" if it.get("error") else "pending"} for it in items]
    if totals:
        _set_expected_parts(out, totals)
    stamp_default_profiles(out)
    return out, events


def publish_map_item(*, run_id: str, item: dict, status: str,
                     tenant_id: str | None = None) -> None:
    """``map_events.publish_map_item`` (moved for the size budget, MAP-13); imported
    lazily so this module stays stdlib-only at import (sandbox)."""
    from .map_events import publish_map_item as _publish

    _publish(run_id=run_id, item=item, status=status, tenant_id=tenant_id)


# ── 3. collect (workflow body) ───────────────────────────────────────────────

def collect(step: dict, vars_: dict) -> dict:
    """The map's output once every child ran: one list per body output, in row
    order, ``None`` where a child produced nothing (a skipped child) — the merge
    downstream then fails closed with ``parts_missing``. In collect mode (H6) a FAILED
    row — a caught child or a row refused at expansion (``item.error``) — is a one-row
    table ``{__row_key, __url, __read_status: failed, __read_reason}`` instead, and its
    part says ``ok: false`` + ``reason``. A row whose job ran but whose page read
    failed keeps its own frame and is a failed part too (:func:`read_failure`), so the
    run status and ``runs.error`` count what the summary counts. Pure (workflow-safe)."""
    cfg = step.get("map_collect") or {}
    outputs = list(cfg.get("outputs") or [])
    total = int(cfg.get("total") or 0)
    lists: dict[str, list] = {name: [] for name in outputs}
    parts: list[dict] = []
    for item in cfg.get("items") or []:
        result = ({FAILED_KEY: True, "reason": item["error"]} if item.get("error")
                  else vars_.get(item["step_id"]))
        failed = isinstance(result, dict) and bool(result.get(FAILED_KEY))
        ok = isinstance(result, dict) and not result.get("skipped") and not failed
        unread = read_failure(result) if ok else None  # TD-1907: job ok, page unread
        reason = result["reason"] if failed else unread
        parts.append({"index": item["index"], "row_key": item["row_key"],
                      "row_label": item["row_label"], "step_id": item["step_id"],
                      "ok": ok and unread is None, **({"reason": reason} if reason else {})})
        frame = [{"__row_key": item["row_key"], "__url": item.get("url"),
                  "__read_status": "failed", "__read_reason": result["reason"]}] \
            if failed else None
        for name in outputs:
            lists[name].append(result.get(name) if ok else frame)
    return {"param_set_id": cfg.get("param_set_id"), "total": total,
            "expected_parts": total, "parts": parts, **lists}


def run_map_item(execute: Any, step: dict, vars_: dict, outputs: dict, **kw: Any) -> Any:
    """The coroutine the frontier awaits for ``step``: ``execute(...)`` itself unless
    ``step`` is a collect-mode map child (same object ⇒ same commands, replay-safe);
    that one is wrapped so a failure is recorded, not raised (``map_items``)."""
    if step.get(ITEM_ERROR_KEY) != ON_ITEM_ERROR_COLLECT:
        return execute(step, vars_, outputs, **kw)
    from .map_items import collect_child

    return collect_child(execute, step, vars_, outputs, **kw)


__all__ = [
    "LOGIN_POLICIES", "MAP_COLLECT_KIND", "MAP_KIND", "MapStepError", "collect",
    "compile_map_steps", "default_profile", "expand_steps", "is_map_step", "profile_key",
    "publish_map_item", "read_failure", "repoint_body_edges", "run_map_item", "skill_steps",
    "stamp_default_profiles",
]
