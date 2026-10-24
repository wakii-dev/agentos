"""The workflow-level parts a row gains (factory S1d) — ``_pack_from_template_build``.

``extend`` takes the row's capability parts (``_pack_from_template_steps.cover``) and
applies, in order, the rules of ``_pack_from_template_flow``: part order (G-e), the
evidence rule for attachment parts (G-a), the dispatch route lookup before a handoff
with no named target (G-g), the comparison part after the read phase (W3 G-2) and the
hand-back handoff of a row naming a workflow (G-f). ``fill`` then writes the params a
generated part already knows (route keys, bound target, hand-back target); everything
else stays ``TODO_AUTHOR`` for the author. A part is ``(status, definition, keys,
special)``; ``special`` is ``None`` or ``(kind, arg)``.
"""
from __future__ import annotations

import _pack_from_template_flow as FLOW

DISPATCH = "dispatch"


def _definition(library: list, skill_id: str, error: type[Exception]):
    found = [d for d in library if d.skill_id == skill_id]
    if not found:
        raise error(f"config names definition {skill_id!r}, not a published library "
                    "definition")
    return sorted(found, key=lambda d: tuple(int(x) for x in d.version.split(".")))[-1]


def extend(parts: list, row: dict, flow: FLOW.Flow, wf_ctx: dict, library: list,
           statuses: tuple, error: type[Exception]) -> list:
    mapped, new = statuses
    out = [(s, d, k, None) for s, d, k in FLOW.order_parts(parts, flow)]
    # G-a: an attachment part only after an evidence producer (never the row's only part)
    kept = []
    for part in out:
        if (FLOW.is_attachment(part[2], flow) and not wf_ctx.get("evidence")
                and len(out) > 1):
            wf_ctx.setdefault("dropped", []).append(part[2])
            continue
        kept.append(part)
        if FLOW.produces_evidence(part[0], part[1], new, flow):
            wf_ctx["evidence"] = True
    out = kept
    dispatch = flow.section(DISPATCH)
    handback = flow.section("handback")
    target = FLOW.handback_target(row, flow)
    handoff_id = handback.get("definition") or dispatch.get("definition")
    # G-g: a handoff naming no workflow routes through the use-case table
    if dispatch and target is None:
        at = next((i for i, p in enumerate(out)
                   if p[1] is not None and p[1].skill_id == dispatch["definition"]), None)
        if at is not None:
            route = _definition(library, dispatch["route_definition"], error)
            out[at] = (*out[at][:3], (DISPATCH, None))
            out.insert(at, (mapped, route, [], (FLOW.ROUTE, None)))
    # comparison after the read phase
    if wf_ctx.get("compare_tt") == int(row["tt"]):
        compare = _definition(library, flow.section("compare")["definition"], error)
        out.append((mapped, compare, [], (FLOW.COMPARE, None)))
    # G-f: a row naming a workflow hands back to it
    if target is not None and handoff_id:
        at = next((i for i, p in enumerate(out)
                   if p[1] is not None and p[1].skill_id == handoff_id), None)
        if at is not None:
            out[at] = (*out[at][:3], (FLOW.HANDBACK, target))
        else:
            out.append((mapped, _definition(library, handoff_id, error), [],
                        (FLOW.HANDBACK, target)))
    return out



def suffix(special, flow: FLOW.Flow) -> str | None:
    if special is None or special[0] == DISPATCH:
        return None
    section = {FLOW.ROUTE: DISPATCH}.get(special[0], special[0])
    return str(flow.section(section).get("suffix") or special[0])


def fill(step: dict, special, flow: FLOW.Flow, wf_ctx: dict) -> None:
    """Write what the generator knows for a generated part (the rest is authored)."""
    if special is None:
        return
    kind, arg = special
    params = step.setdefault("params", {})
    if kind == FLOW.ROUTE:
        key = flow.section("dispatch")["key_column"]
        params.update(left_on=[key], right_on=[key])
        step["inputs"] = {"reference": f"${{table.{FLOW.route_table_name(flow)}}}"}
        wf_ctx["route_id"] = step["id"]
        wf_ctx["uses_routes"] = True
    elif kind == DISPATCH:
        params["target_workflow"] = FLOW.route_binding(flow, wf_ctx["route_id"])
    elif kind == FLOW.HANDBACK:
        target = wf_ctx["workflow_id"](arg)
        params.update(target_workflow=target, allowed_targets=[target])


__all__ = ["DISPATCH", "extend", "fill", "suffix"]
