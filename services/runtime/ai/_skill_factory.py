"""The ONE op→skill wrapper — a single run-time op becomes a role-named skill.

teams-wizard-coherence P2b (Option A — unify classic onto the ONE op→skill composer).
This is the SHARED leaf that turns ONE buildable run-time op (``{kind, params, …}``)
into a persona-named ``skill_spec`` + graph node, so the intake builder
(``build_transform_skill``) and the classic ``analysis``-lane composer
(``team_compose.compose_team_from_analysis``) wrap ops THROUGH THE SAME function —
NO second op→skill path, ONE naming SoT (:func:`skill_labels.resolve_persona`).

Why a leaf module: ``build_transform_skill`` (``_intake_build_transforms``) and the
classic composer both call this; placing it here (it imports ONLY
``skill_labels``) keeps the import direction one-way and cycle-free.

Pure + deterministic, no I/O. The op is carried VERBATIM (its kind/params/refs are
the caller's concern — the intake lane builds it via ``_build_transform_op``, the
classic lane via the synthesizer's param-generation); this only does the skill
WRAPPING (id → persona name → skill_type → declared inputs/outputs → the one op,
optionally provenance-stamped).
"""
from __future__ import annotations

from typing import Any

from .skill_labels import resolve_persona

#: code_gen OFF by default — a composed skill only runs its declared, registered op
#: (no escape-hatch custom python). The SINGLE definition of this constant; the intake
#: build parts import it from here so there is ONE source (was duplicated in
#: ``_intake_build_parts``).
NO_CODE_GEN: dict[str, Any] = {"escape_hatch": False, "custom_python": None}

# Output content-kind is an operation contract, not a caller preference.  Keep the
# exceptional kinds here in the shared op→skill factory so intake/classic composition
# cannot disagree.  Unlisted tabular operations retain the established table default.
_OP_OUTPUT_TYPES: dict[str, str] = {"extract": "structured_data", "tool_call": "structured_data"}


def op_output_type(op: dict[str, Any]) -> str:
    # An MCP read (fetch source="mcp") returns the tool's JSON object, not a table.
    if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "mcp":
        return "structured_data"
    return _OP_OUTPUT_TYPES.get(str(op.get("kind") or ""), "table")


def is_terminal_op(op: dict[str, Any]) -> bool:
    return str(op.get("kind") or "") == "extract"


def op_to_skill(
    skill_id: str,
    op: dict[str, Any],
    *,
    skill_type: str,
    op_label: str,
    mission: str,
    node_desc: str,
    input_refs: list[str],
    upstream_types: dict[str, str] | None = None,
    out_name: str | None = None,
    node_type: str | None = None,
    provenance: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Wrap ONE buildable run-time ``op`` into a role-named ``(skill_spec, node)``.

    Args:
        skill_id: the skill/step id (also the graph node id). Unique within the team.
        op: a buildable run-time op dict (``{id, kind, params, input_ref?, …}``) — built
            by the caller (intake ``_build_transform_op`` / classic synthesizer). Carried
            verbatim; only ``provenance`` may be added (below).
        skill_type: the run-time skill_type this op maps to (transform/reconcile/detect/…),
            used as the spec ``skill_type`` AND the persona's skill_type tier.
        op_label: the SOURCE-level verb/kind (intake ``filter``/``join`` or analysis
            ``reconcile``/``detect``) — the persona's ``op_kind`` so the SAME job surfaces
            the SAME teammate (``resolve_persona`` op tier, then the skill_type tier).
        mission: the skill's mission line.
        node_desc: the graph node's ``data.desc`` (the task one-liner).
        input_refs: the producer-output names this op consumes — one declared spec input
            per ref (typed from ``upstream_types``, ``table`` default), ``source:"skill"``.
        upstream_types: ``{ref → declared type}`` for the input refs (optional).
        out_name: the skill's single output name (default ``f"{skill_id}_out"``).
        node_type: the graph node ``type`` (default ``"transform"``).
        provenance: optional op-level lineage (``{intake_idx, entry_mode}``) stamped onto
            the op (Q4 contract — additive; the op validates with OR without it). The
            intake lane passes ``None`` here and stamps later (byte-identical pre-coherence
            behaviour); the classic lane stamps ``entry_mode='analysis'`` here.

    Returns ``(skill_spec, node)`` — both plain JSON-able dicts (one skill, one op).
    """
    final_out = out_name or f"{skill_id}_out"
    persona = resolve_persona(skill_type, op_kind=op_label)
    inputs = [
        {"name": ref, "type": (upstream_types or {}).get(ref, "table"), "source": "skill"}
        for ref in input_refs
    ]
    op_final = dict(op)
    if provenance:
        op_final["provenance"] = dict(provenance)
    spec = {
        "skill_id": skill_id,
        "name": persona,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [{"name": final_out, "type": op_output_type(op_final)}],
        "operations": [op_final],
        "acceptance_criteria": [],
        "code_gen": dict(NO_CODE_GEN),
        "version": 1,
    }
    node = {
        "id": skill_id,
        "data": {"label": persona, "desc": node_desc},
        "type": node_type or "transform",
    }
    return spec, node


def apply_names_to_nodes(
    nodes: list[dict[str, Any]], skill_specs: list[dict[str, Any]]
) -> None:
    """Sync each graph node's display label to its skill's FINAL ``spec["name"]`` in place.

    The post-pass companion to :func:`skill_labels.assign_team_display_names`: that
    renames the specs to personal names ("An Hải"), this propagates the name onto the graph
    node (matched by ``node["id"] == spec["skill_id"]``) so the personal name reaches EVERY
    consumer of the node label — the FE canvas, AND the built definition's ``step.title``
    (which ``spec_workflow`` derives from ``node.data.label``, hence the Đề xuất card name +
    the Đặc tả header). Without this the spec would say "An Hải" while the node/step still
    said the role title — a boundary-shape mismatch across the 3 wizard steps.

    Preserves ``data.desc`` (the task one-liner). A node with no matching spec — a
    governance gate (approval/notify) that is not in ``skill_specs`` — is LEFT UNTOUCHED, so
    governance steps keep their role label. Mutates ``nodes`` in place; deterministic."""
    name_by_id = {
        s.get("skill_id"): s.get("name")
        for s in skill_specs
        if isinstance(s, dict) and s.get("skill_id") and s.get("name")
    }
    for node in nodes:
        if not isinstance(node, dict):
            continue
        new_name = name_by_id.get(node.get("id"))
        if not new_name:
            continue
        data = node.setdefault("data", {})
        data["label"] = new_name
        data["title"] = new_name


__all__ = ["op_to_skill", "op_output_type", "is_terminal_op", "NO_CODE_GEN", "apply_names_to_nodes"]
