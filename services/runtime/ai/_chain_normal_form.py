"""Normal form of a composed op graph: ONE preparation skill per stream segment (spec
``teach-recorded-workflow-e2e`` D-2; rules §3 — persona = one skill type = one job).

Harness mapping (rules §0): **Orchestration** — a deterministic canonicalisation of the
DAG the classic composer wired, run once over the whole graph after every op has become a
skill (source branches, column alignment, the fan-in chain, rules released by the
compose-time regate) and before naming, cards and the runnability gate. Fusion is a
property of the GRAPH, not of the loop that happened to emit an op.

A maximal run of skills ``A → B → …`` fuses into ``A`` when, for every link:

* the edge is the producer's ONLY consumer and the consumer's ONLY producer, and the
  consumer reads exactly the producer's single output;
* both are the SAME skill type, and the skill-type registry says that type is a
  deterministic data-preparation stage (``category == "transform"``,
  ``execution_mode == "deterministic"``) — the kinds are not re-listed here;
* every op of both is single-input: in the type's op family and not a fan-in kind
  (``work_chain.FAN_IN_KINDS``).

So a run never crosses a fan-in (merge / reconcile), a device or fetch step, a map, a
detect, a report, an approval, a notify (governance cards carry no spec) or a change of
skill type. The fused skill keeps ``A``'s id, inputs and output name; ``B``'s ops follow
in order, the first chained to ``A``'s last op by ``input_ref`` = op id (the interpreter's
contract), and every reference to ``B``'s output is re-pointed to ``A``'s. Applying the
pass to its own result changes nothing (idempotent).

Pure + deterministic, no I/O. Nothing here names a business process.
"""
from __future__ import annotations

import copy
from typing import Any

from services.runtime.skill_types import get_category, get_execution_mode, op_family

from .work_chain import FAN_IN_KINDS

#: The registry facets that make a skill type a fusable preparation stage.
_PREP_CATEGORY = "transform"
_PREP_EXECUTION = "deterministic"


def _out_name(spec: dict[str, Any]) -> str:
    outs = spec.get("outputs") or []
    return str(outs[0].get("name") or "") if len(outs) == 1 and isinstance(outs[0], dict) else ""


def is_preparation_skill(spec: dict[str, Any]) -> bool:
    """A single-input, deterministic data-preparation skill (registry facets)."""
    stype = str(spec.get("skill_type") or "")
    try:
        if get_category(stype) != _PREP_CATEGORY or get_execution_mode(stype) != _PREP_EXECUTION:
            return False
    except KeyError:
        return False
    ops = spec.get("operations") or []
    family = op_family(stype)
    return bool(ops) and bool(_out_name(spec)) and all(
        isinstance(op, dict) and op.get("kind") in family and op.get("kind") not in FAN_IN_KINDS
        and op.get("id") for op in ops)


def _replace_ref(spec: Any, old: str, new: str) -> Any:
    """``spec`` reading ``new`` where it read ``old`` — only in the places that NAME an
    input: ``inputs[].name``, each op's ``input_ref`` (a string or a list) and a two-input
    op's ``params.left_ref`` / ``right_ref``. Any other param, a mission or any text that
    happens to equal the name is left as written (review CMP-15)."""
    if not isinstance(spec, dict):
        return spec
    out = dict(spec)
    if isinstance(spec.get("inputs"), list):
        out["inputs"] = [{**d, "name": new} if isinstance(d, dict) and d.get("name") == old
                         else d for d in spec["inputs"]]
    if isinstance(spec.get("operations"), list):
        ops = []
        for op in spec["operations"]:
            ref = op.get("input_ref") if isinstance(op, dict) else None
            if ref == old:
                op = {**op, "input_ref": new}
            elif isinstance(ref, list) and old in ref:
                op = {**op, "input_ref": [new if r == old else r for r in ref]}
            params = op.get("params") if isinstance(op, dict) else None
            if isinstance(params, dict) and old in (params.get("left_ref"),
                                                    params.get("right_ref")):
                op = {**op, "params": {**params, **{k: new for k in ("left_ref", "right_ref")
                                                     if params.get(k) == old}}}
            ops.append(op)
        out["operations"] = ops
    return out


def _join(first: str, second: str, limit: int) -> str:
    return f"{first or ''}; {second or ''}".strip("; ")[:limit]


def canonical_op_graph(specs: list[dict[str, Any]], nodes: list[dict[str, Any]],
                       edges: list[dict[str, Any]],
                       ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """The normal form of ``(skill_specs, nodes, edges)`` — see the module docstring.

    Returns new lists (inputs are not mutated); order of the survivors is kept. Edges are
    ``{source, target}`` dicts (extra keys are carried)."""
    specs = copy.deepcopy(specs)
    nodes = copy.deepcopy(nodes)
    edges = [dict(e) for e in edges]
    by_id = {s.get("skill_id"): s for s in specs if isinstance(s, dict)}
    node_by_id = {n.get("id"): n for n in nodes if isinstance(n, dict)}
    removed: set[str] = set()
    changed = True
    while changed:
        changed = False
        for a in specs:
            a_id = a.get("skill_id")
            if a_id in removed or not is_preparation_skill(a):
                continue
            outgoing = [e for e in edges if e.get("source") == a_id]
            if len(outgoing) != 1:
                continue
            b = by_id.get(outgoing[0].get("target"))
            if b is None or b is a or b.get("skill_type") != a.get("skill_type") \
                    or not is_preparation_skill(b):
                continue
            b_id = b["skill_id"]
            a_out = _out_name(a)
            reads = [str((d or {}).get("name") or "") for d in b.get("inputs") or []
                     if isinstance(d, dict)]
            if reads != [a_out] or [e for e in edges if e.get("target") == b_id] != [outgoing[0]]:
                continue
            _absorb(a, b, node_by_id.get(a_id), node_by_id.get(b_id))
            b_out = _out_name(b)
            specs[:] = [_replace_ref(s, b_out, a_out) if s is not a and s is not b else s
                        for s in specs]
            by_id = {s.get("skill_id"): s for s in specs if isinstance(s, dict)}
            edges[:] = [{**e, "source": a_id} if e.get("source") == b_id else e
                        for e in edges if e is not outgoing[0]]
            removed.add(b_id)
            changed = True
            break
    return ([s for s in specs if s.get("skill_id") not in removed],
            [n for n in nodes if n.get("id") not in removed], edges)


def _absorb(a: dict[str, Any], b: dict[str, Any], a_node: dict[str, Any] | None,
            b_node: dict[str, Any] | None) -> None:
    """``b``'s ops (in order) join ``a`` (in place); wording joins ``a``'s mission/line."""
    ops = a["operations"]
    b_ops = copy.deepcopy(b["operations"])
    b_ops[0]["input_ref"] = ops[-1]["id"]
    ops.extend(b_ops)
    a["mission"] = _join(a.get("mission", ""), b.get("mission", ""), 500)
    a["acceptance_criteria"] = list(a.get("acceptance_criteria") or []) + [
        c for c in b.get("acceptance_criteria") or [] if c not in (a.get("acceptance_criteria") or [])]
    if a_node is not None:
        data = a_node.setdefault("data", {})
        b_desc = ((b_node or {}).get("data") or {}).get("desc") or ""
        data["desc"] = _join(data.get("desc", ""), b_desc, 120)


__all__ = ["canonical_op_graph", "is_preparation_skill"]
