"""Pass 1 of the deterministic intake builder: INPUT sources → producer skills/nodes.

Split out of ``intake_builder.build_from_mapped`` (TD-0176, 500-LOC guardrail) without a
behaviour change: the same loop, the same order, the same outputs — returned as one
:class:`SourceProducers` record the builder folds into its own lists. Pure +
deterministic, no LLM, no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ._intake_build_parts import build_api_skill, build_portal_skill
from ._intake_build_wiring import _register_source_name
from ._intake_sheet_binding import (
    apply_portal_sheets,
    bind_source_sheets,
    build_ingest_producers,
    sheet_display_names,
)


@dataclass
class SourceProducers:
    """What Pass 1 produced, in intake SOURCE order."""

    skill_specs: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[dict[str, Any]] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)
    source_producers: list[tuple[str, str]] = field(default_factory=list)
    input_types: dict[str, str] = field(default_factory=dict)
    source_display_names: list[str] = field(default_factory=list)
    source_name_to_output: dict[str, str] = field(default_factory=dict)


def build_source_producers(
    sources: list[Any], confirmed: set[str],
    source_sheets: dict[str, list[dict[str, Any]]] | None,
) -> SourceProducers:
    """INPUT sources → producer NODES. portal → a fetch skill (recording replay +
    declared session); file/folder → a WIRED ingest skill (R-02 option b); api → a fetch
    skill. Output-role sources are deliverables (the report skill builds them). The FIRST
    transform later fans in from ALL ``source_producers`` so a ≥2-input consumer has ≥2
    producers and spec_workflow._wire_inputs's sole-dep name-divergence heuristic never
    mis-fires."""
    skill_specs: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    issues: list[str] = []
    unresolved: list[dict[str, Any]] = []
    source_producers: list[tuple[str, str]] = []  # (output ref name, producer node id)
    input_types: dict[str, str] = {}  # ref name → declared type (always table here)
    # Confirmed producer source DISPLAY-names, in intake SOURCE order — the ``options`` a
    # source_choice unresolved renders (spec intake-resolvable-inputs R-2). Deterministic.
    source_display_names: list[str] = []
    # Issue-1 root fix: a reconcile's left/right may name a SOURCE by its DISPLAY name
    # (the FE ReconcilePicker shows "BI FPTShop", not the internal ``cong_bi_data`` ref).
    # Map every source's display-name (+ its ASCII slug) to the output ref it produces so
    # ``_resolve_source_name_refs`` can rewrite a display-name left/right into the real
    # produced output — without it the build rejected "left_ref 'BI FPTShop' does not
    # resolve …" (the exact reported case). Deterministic, last-writer-wins on a dup name.
    source_name_to_output: dict[str, str] = {}
    for i, src in enumerate(sources):
        if not isinstance(src, dict):
            continue
        ref = f"sources[{i}]"
        if src.get("role") == "output":
            continue  # a produced deliverable, not an input — see report skill
        if ref not in confirmed:
            continue  # not user-confirmed (or an unknown map-or-refuse seed) → skip
        kind = src.get("kind")
        binding = bind_source_sheets(i, src, (source_sheets or {}).get(str(src.get("name") or "")))
        if binding.unresolved is not None:
            unresolved.append(binding.unresolved)
        if kind == "portal":
            # The session dict (3rd element) is the DECLARED login requirement; it is
            # derivable from the definition itself (``derive_required_sessions`` reads
            # the pending recording-fetch op), so it is not re-threaded here.
            spec, node, _session = build_portal_skill(i, src)
            apply_portal_sheets(spec, binding.sheets)
            producers = [(spec, node)]
        elif kind in ("file", "folder"):
            producers = build_ingest_producers(i, src, binding.sheets)
        elif kind == "api":
            # API source → a fetch skill (source="api"); url/auth configured post-build via
            # the fetch-config route, run-time data threaded by resolve_api_fetch_data.
            spec, node = build_api_skill(i, src)
            producers = [(spec, node)]
        else:
            # An input kind that was confirmed but is not buildable here (e.g. email):
            # the mapper should have routed it to unmapped[]; refuse clearly (R-07).
            issues.append(
                f"Nguồn '{src.get('name') or ref}' loại '{kind}' chưa dựng được "
                f"(map-or-refuse) — không thể đưa vào luồng."
            )
            continue
        produced = [(node, out) for spec, node in producers for out in spec["outputs"]]
        for spec, node in producers:
            skill_specs.append(spec)
            nodes.append(node)
        for (node, out), display in zip(produced, sheet_display_names(src, binding.sheets, len(produced))):
            out_name = out["name"]
            source_producers.append((out_name, node["id"]))
            input_types[out_name] = str(out.get("type") or "table")
            _register_source_name(source_name_to_output, display, node["id"], out_name)
            # Candidate for a source_choice unresolved's ``options`` (intake source order).
            source_display_names.append(str(display or out_name))
    return SourceProducers(
        skill_specs=skill_specs, nodes=nodes, issues=issues, unresolved=unresolved,
        source_producers=source_producers, input_types=input_types,
        source_display_names=source_display_names,
        source_name_to_output=source_name_to_output,
    )


__all__ = ["SourceProducers", "build_source_producers"]
