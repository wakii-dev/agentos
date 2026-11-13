"""Declarative graph bindings for skill_types implemented by runtime activities."""
from __future__ import annotations

from typing import Any

# Activity-backed skill_types are registered here, not in the interpreter op-family:
# they perform I/O and therefore compile to executable ``activity`` steps.
ACTIVITY_BY_SKILL_TYPE = {
    "dataset_sink": "dataset_store",
    "dataset_source": "dataset_read",
    # Spec teach-recorded-workflow-e2e D-12 (TD-0662): ``notify`` SENDS, so it is an
    # I/O activity — never an interpreter spec, never a noop.
    "notify": "notify_send",
}

OUTPUTS_BY_SKILL_TYPE = {
    "dataset_sink": ("dataset_id",),
    "dataset_source": ("frame", "dataset_id"),
    "notify": ("notify_receipt",),
}
OUTPUTS_BY_ACTIVITY = {
    activity: OUTPUTS_BY_SKILL_TYPE[skill_type]
    for skill_type, activity in ACTIVITY_BY_SKILL_TYPE.items()
}
REQUIRED_INPUTS_BY_SKILL_TYPE = {"dataset_sink": ("rows",)}


def bind_activity_node(node: dict[str, Any]) -> dict[str, Any]:
    """Return a graph node carrying canonical ``_activity``/``_inputs`` metadata.

    Explicit bindings win.  A standard discriminated ``dataset_ref`` in upstream
    mode becomes a namespaced DAG reference; this is structural reference wiring,
    independent of portal/use-case data.
    """
    data = dict(node.get("data") or {})
    kind = str(data.get("stepType") or node.get("type") or "")
    activity = data.get("_activity") or node.get("activity") or ACTIVITY_BY_SKILL_TYPE.get(kind)
    if not activity:
        return node
    config = data.get("config") if isinstance(data.get("config"), dict) else {}
    inputs = dict(data.get("_inputs") or node.get("inputs") or {})
    dataset_ref = config.get("dataset_ref")
    if isinstance(dataset_ref, dict) and dataset_ref.get("mode") == "upstream":
        producer = dataset_ref.get("from_step")
        if isinstance(producer, str) and producer:
            inputs["dataset_id"] = "${" + producer + ".dataset_id}"
    data.update({"_activity": activity, "_inputs": inputs})
    return {**node, "data": data}


def activity_binding(node: dict[str, Any]) -> tuple[str, dict, dict] | None:
    """Return ``(activity, inputs, config)`` for a normalized graph node."""
    normalized = bind_activity_node(node)
    data = normalized.get("data") or {}
    activity = data.get("_activity")
    if not activity:
        return None
    config = data.get("config") if isinstance(data.get("config"), dict) else {}
    return str(activity), dict(data.get("_inputs") or {}), dict(config)


def activity_output_names(node: dict[str, Any]) -> tuple[str, ...]:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    kind = str(data.get("stepType") or node.get("type") or "")
    activity = str(data.get("_activity") or node.get("activity") or "")
    return OUTPUTS_BY_SKILL_TYPE.get(kind) or OUTPUTS_BY_ACTIVITY.get(activity, ())


def compile_activity_step(
    node: dict[str, Any], *, step_id: str, title: str,
    dependency_specs: list[dict] | None = None, dependency_nodes: list[dict] | None = None,
) -> dict:
    binding = activity_binding(node)
    if binding is None:
        raise ValueError(f"activity node {step_id!r} has no registered activity binding")
    name, inputs, config = binding
    data = node.get("data") or {}
    kind = str(data.get("stepType") or node.get("type") or "")
    required = REQUIRED_INPUTS_BY_SKILL_TYPE.get(kind, ())
    dep_outputs = [out.get("name") for spec in (dependency_specs or [])
                   for out in (spec.get("outputs") or []) if out.get("name")]
    for dep in dependency_nodes or []:
        dep_outputs.extend(activity_output_names(dep))
    dep_outputs = list(dict.fromkeys(dep_outputs))
    if len(required) == 1 and required[0] not in inputs:
        preferred = [name for name in ("frame", "rows") if name in dep_outputs]
        if len(preferred) == 1:
            inputs[required[0]] = "${" + preferred[0] + "}"
        elif len(dep_outputs) == 1:
            inputs[required[0]] = "${" + dep_outputs[0] + "}"
        elif dep_outputs:
            raise ValueError(
                f"activity node {step_id!r} cannot deterministically wire {required[0]!r}; "
                f"dependency outputs are {dep_outputs}"
            )
    if kind == "dataset_sink" and "fetch_receipt" not in inputs:
        dependencies = [dep.get("id") for dep in (dependency_nodes or []) if dep.get("id")]
        if len(dependencies) == 1:
            inputs["fetch_receipt"] = "${" + dependencies[0] + ".fetch_receipt}"
    step = {"id": step_id, "type": "activity", "title": title,
            "activity": name, "inputs": inputs, "config": config}
    provenance = data.get("provenance")
    if isinstance(provenance, dict):
        step["provenance"] = dict(provenance)
    return step


__all__ = [
    "ACTIVITY_BY_SKILL_TYPE", "OUTPUTS_BY_SKILL_TYPE", "OUTPUTS_BY_ACTIVITY",
    "REQUIRED_INPUTS_BY_SKILL_TYPE", "activity_binding",
    "activity_output_names", "bind_activity_node",
    "compile_activity_step",
]
