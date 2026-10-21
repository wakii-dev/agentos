"""Source branches of a composed team: each input source → its skill(s) → its own
preparation ops, ending in ONE output the fan-in chain consumes (spec
``teach-recorded-workflow-e2e`` R-2 / R-9, D-2).

Harness mapping (rules §0): **Context** (an analysis op names the source it prepares —
``detailed_operations[].applies_to`` — so a rule taught on one file stays on that file's
branch instead of being guessed onto the joined data) + **Orchestration** (the branch
wiring the classic composer hands to its fan-in chain) — through the ONE op→skill path
(``_skill_factory.op_to_skill``) and the shared param synthesizer
(``_synth_params.synthesize_op_params``), exactly like the main chain.

A branch is:

* a one-shot source (``_source_adapter.build_source_skill``: upload / api / portal /
  device download), or a device download repeated per item — body + ``map`` + ``merge``
  (``_device_map.build_map_group``);
* followed by the source's own preparation ops (``transform`` / ``aggregate`` /
  ``detect``), in analysis order, each reading the previous output.

Pure + deterministic, no I/O. Nothing here is specific to any business process; an
analysis without ``iterate`` / ``applies_to`` composes exactly as before.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ._device_map import build_map_group, iterate_of, param_proposals, param_set_proposal
from ._device_source import is_device_source
from ._intake_build_parts import slugify
from ._reground_ops import synth_provenance
from ._skill_factory import op_to_skill
from ._source_adapter import build_source_skill, source_descriptor
from ._synth_params import columns_after_op, synthesize_op_params
from .work_chain import ENTRY_MODE_ANALYSIS

#: Single-input kinds a source branch can carry (fan-in kinds stay on the main chain).
PREP_KINDS: frozenset[str] = frozenset({"transform", "aggregate", "detect"})
_PREP_SKILL_TYPE = {"transform": "transform", "aggregate": "transform", "detect": "detect"}


@dataclass
class Branches:
    """Everything the source side contributes to a proposal."""

    source_specs: list[dict[str, Any]] = field(default_factory=list)
    source_nodes: list[dict[str, Any]] = field(default_factory=list)
    extra_specs: list[dict[str, Any]] = field(default_factory=list)  # merge + prep skills
    extra_nodes: list[dict[str, Any]] = field(default_factory=list)  # map + merge + prep
    edges: list[dict[str, Any]] = field(default_factory=list)
    outputs: list[tuple[str, str]] = field(default_factory=list)     # (ref, node) per branch
    output_names: list[str] = field(default_factory=list)            # ds name per branch
    binding: dict[str, str] = field(default_factory=dict)            # source node → ds name
    card_extra: dict[str, dict[str, Any]] = field(default_factory=dict)
    headers: dict[str, list[str]] = field(default_factory=dict)      # branch ref → header


def _norm(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def split_prep_ops(analysis: dict[str, Any], source_names: list[str]
                   ) -> tuple[dict[str, list[tuple[int, dict]]], dict[str, Any]]:
    """``({source name → [(index, op)]}, analysis without those ops)``. An op is a
    preparation op when its ``applies_to`` names exactly one input source and its kind
    is single-input (:data:`PREP_KINDS`); any other ``applies_to`` is ignored — the op
    stays on the main chain (never dropped)."""
    names = {_norm(n): n for n in source_names if n}
    prep: dict[str, list[tuple[int, dict]]] = {}
    rest: list[Any] = []
    for idx, op in enumerate(analysis.get("detailed_operations") or []):
        target = names.get(_norm(op.get("applies_to"))) if isinstance(op, dict) else None
        kind = str(op.get("kind") or "").strip().lower() if isinstance(op, dict) else ""
        if target and kind in PREP_KINDS:
            prep.setdefault(target, []).append((idx, op))
        else:
            rest.append(op)
    if not prep:
        return {}, analysis
    return prep, {**analysis, "detailed_operations": rest}


def headers_by_output_ref(source_specs: list[dict[str, Any]], samples: list[Any] | None,
                          ) -> dict[str, list[str]]:
    """``{source output ref: that source's real header}`` via the ONE file↔source binder.

    AD-5: the uploaded files are keyed by the Portal's slot id, the sources by their
    business name — ``sample_source_binding.bind_upload_inputs`` is the single place that
    pairs them (by evidence, never by position). A source with no bound file simply has
    no entry, and param synthesis falls back to its prose hints for that branch."""
    if not samples:
        return {}
    from .sample_source_binding import bind_upload_inputs

    bound = bind_upload_inputs(source_specs, samples)
    if not bound:
        return {}
    out: dict[str, list[str]] = {}
    for spec in source_specs:
        outputs = spec.get("outputs") or []
        if not outputs or not isinstance(outputs[0], dict):
            continue
        ref = str(outputs[0].get("name") or "")
        for decl in spec.get("inputs") or []:
            sample = bound.get(str((decl or {}).get("name") or "")) if isinstance(decl, dict) else None
            if ref and sample is not None:
                out[ref] = list(sample.columns)
                break
    return out


def _prep_chain(br: Branches, src_id: str, ops: list[tuple[int, dict]], ref: str, node: str,
                analysis: dict[str, Any]) -> tuple[str, str]:
    """Chain the source's preparation ops after ``(ref, node)`` → the branch output."""
    header = list(br.headers.get(ref, []))
    for pos, (idx, dop) in enumerate(ops):
        kind = str(dop.get("kind")).strip().lower()
        op: dict[str, Any] = {
            "id": f"op_{kind}_{src_id}_{pos}", "kind": kind, "input_ref": ref,
            "params": synthesize_op_params(
                kind, mission=str(analysis.get("summary") or ""),
                business_rules=analysis.get("business_rules") or [],
                source_headers=[header], available_columns=header)}
        if dop.get("source_br"):
            op["source_br"] = [str(b) for b in dop["source_br"] if b]
        desc = " ".join(str(dop.get("description") or "").split())
        skill_id = f"{src_id}_prep_{pos}_{kind}"
        spec, prep_node = op_to_skill(
            skill_id, op, skill_type=_PREP_SKILL_TYPE[kind], op_label=kind,
            mission=desc or f"Chuẩn bị dữ liệu nguồn ({kind}).",
            node_desc=(desc or f"Chuẩn bị dữ liệu ({kind})")[:120], input_refs=[ref],
            node_type="detect" if kind == "detect" else "transform",
            provenance=synth_provenance(
                {"intake_idx": idx, "entry_mode": ENTRY_MODE_ANALYSIS}, op["params"]))
        br.extra_specs.append(spec)
        br.extra_nodes.append(prep_node)
        br.edges.append({"source": node, "target": skill_id})
        ref, node = spec["outputs"][0]["name"], skill_id
        header = columns_after_op(op, [header]) or []
        br.headers[ref] = header
    return ref, node


def compose_source_branches(sources: list[Any], analysis: dict[str, Any],
                            samples: list[Any] | None) -> tuple[Branches, dict[str, Any]]:
    """Build every input branch → ``(Branches, the analysis the main chain composes)``."""
    br = Branches()
    named = [ds for ds in sources if isinstance(ds, dict)]
    prep, main_analysis = split_prep_ops(
        analysis, [str(ds.get("name") or "") for ds in named])
    pending: list[tuple[dict, str, str, str]] = []   # (ds, src_id, ref, node)
    for i, ds in enumerate(named):
        descriptor = source_descriptor(ds)
        iterate = iterate_of(ds)
        if iterate is not None:
            group = build_map_group(i, descriptor, iterate)
            br.source_specs.append(group.specs[0])
            br.source_nodes.append(group.nodes[0])
            br.extra_specs.append(group.specs[1])
            br.extra_nodes.extend(group.nodes[1:])
            br.edges.extend(group.edges)
            br.card_extra[group.body_id] = {
                "map_step_id": group.map_id,
                "param_set_proposal": param_set_proposal(group.map_id, iterate),
                "param_proposals": param_proposals(ds, iterate)}
            src_id, ref, node = group.body_id, group.output_ref, group.output_node
        else:
            spec, node_obj = build_source_skill(i, descriptor)
            br.source_specs.append(spec)
            br.source_nodes.append(node_obj)
            src_id, ref, node = spec["skill_id"], spec["outputs"][0]["name"], node_obj["id"]
            proposals = param_proposals(ds) if is_device_source(ds) else []
            if proposals:
                br.card_extra[src_id] = {"param_proposals": proposals}
        br.binding[src_id] = str(ds.get("name") or "")
        pending.append((ds, src_id, ref, node))
    br.headers.update(headers_by_output_ref(br.source_specs, samples))
    for ds, src_id, ref, node in pending:
        ops = prep.get(str(ds.get("name") or ""))
        if ops:
            ref, node = _prep_chain(br, slugify(src_id, fallback=src_id), ops, ref, node,
                                    analysis)
        br.outputs.append((ref, node))
        br.output_names.append(str(ds.get("name") or ""))
    return br, main_analysis


__all__ = ["Branches", "PREP_KINDS", "compose_source_branches", "headers_by_output_ref",
           "split_prep_ops"]
