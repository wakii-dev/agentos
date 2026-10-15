"""Build-time HARD contract-issue classification for ``spec_workflow``.

Pure helpers split out of ``spec_workflow.py`` (code-health size budget, TD-0368);
``spec_workflow`` re-exports them so callers (``services/api/_teams_contract.py``)
keep importing from one place."""

from __future__ import annotations


# ── Build-time HARD (build-blocking) contract issues ─────────────────────────────
#
# The build gate rejects the STRUCTURAL defects that would otherwise fail SILENTLY at
# run AND have NO legitimate runtime-deferral path inside this module:
#
#   • MISSING_OP_PARAM — a required op param (merge join_key / aggregate group_by /
#     reconcile left_ref+right_ref) the op implementation raises on. Always hard.
#   • ORPHAN_NODE — but ONLY when the node is TRULY disconnected (0-in AND 0-out
#     edges), per the orphan-guard spec RC-2/RC-3 (the wf_7c3a1adf-2f4 add_skill
#     -without-insert_after orphan). A producer that feeds a consumer via a graph
#     EDGE is wired into the DAG even when the consumer's spec doesn't ``${ref}`` its
#     output by name (an ambiguous-fan-in the mock/LLM composer commonly emits) — that
#     is a WIRING signal surfaced to the FE checklist, not a build-blocking orphan.
#
# UNRESOLVED_REF is intentionally NOT build-hard: ``_wire_inputs`` DELIBERATELY leaves
# an ambiguous-fan-in input as the bare ``${name}`` (logged) so the interpreter
# fail-closes at REF-RESOLUTION time — a documented, tested runtime contract of this
# module. Raising at build would contradict that lower-level contract. The validator
# still REPORTS it (the /validate readiness checklist + the activate gate surface it).
# UNDECLARED_SESSION is likewise not build-hard — bound-login LIVENESS is a run/activate
# preflight concern (trial Mode B + session_preflight), not a static-contract one.
# FILTER_COMPLEMENT_OVERLAP (De Morgan cross-step guard) IS build-hard: two ``keep_rows``
# filters meant to partition the same input that OVERLAP (both match=any negations) would
# silently double-count the error rows into the compute branch — refuse the build so the
# team cannot publish/activate silently wrong (reachable on both the intake + propose lanes).
# UNFILLED_PARAM IS build-hard: an op param still holding a ``<PARAM:...>`` placeholder the
# intake/synth never filled has NO run-input surfacing and NO runtime substitution — the op
# would compare against the literal placeholder text and run SILENTLY WRONG. Refuse the build
# so the team cannot publish/activate a doomed run (go-live silent-wrong guard).
_BUILD_HARD_CONTRACT_CODES = frozenset({"MISSING_OP_PARAM", "FILTER_COMPLEMENT_OVERLAP", "UNFILLED_PARAM"})

def _nodes_with_outgoing_edge(definition: dict) -> set[str]:
    """The ids of steps that have an OUTGOING edge — i.e. another step lists them in
    its ``depends_on`` (the built definition's authoritative wiring). A node in this
    set is wired into the DAG and is NOT a truly-disconnected (0-out) orphan, even if
    no downstream ``${ref}`` consumes its output by name."""
    out: set[str] = set()
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        for dep in step.get("depends_on") or []:
            out.add(dep)
    return out


def _is_build_hard(issue: dict, *, has_outgoing: set[str], graph_has_edges: bool) -> bool:
    """Whether a contract issue must BLOCK the build (→ GRAPH_INVALID).

    MISSING_OP_PARAM is always hard. ORPHAN_NODE is hard ONLY for a node DETACHED from a
    REAL DAG — i.e. the graph has at least one edge AND this node has neither an incoming
    edge (the validator already requires that) NOR an OUTGOING edge. This precisely
    targets the confirmed defect (wf_7c3a1adf-2f4: an ``add_skill`` without
    ``insert_after`` dropped a disconnected node ALONGSIDE the existing connected DAG)
    while NOT flagging a pure-parallel team of independent roots (a graph with zero
    edges is either a single-node team or N legitimately-independent skills — not the
    detached-orphan defect). A producer feeding a consumer via a graph edge is likewise
    not a build-orphan (it is wired into the DAG even if the consumer's spec doesn't
    ``${ref}`` its output by name — that ambiguous wiring fail-closes at run).

    NOTE on the zero-edge leniency: on the teams/new path ``validate_graph`` (stricter:
    every node in a >1-node graph must touch an edge) runs FIRST — at every graph edit
    AND at activate — so a zero-edge multi-node graph never reaches this gate there.
    The leniency only matters for DIRECT ``build_workflow_definition`` callers (seeded
    templates / programmatic builds), where N independent skills are a deliberate
    authoring choice, not the add_skill-without-insert_after defect."""
    code = issue.get("code")
    if code in _BUILD_HARD_CONTRACT_CODES:
        return True
    if code == "UNRESOLVED_REF":
        text = str(issue.get("detail") or issue.get("message") or "")
        # Only sub-case (b) — a dangling OP input_ref (an op consuming a name that is
        # neither a declared skill input nor a PRIOR op output) — is a genuine build
        # defect and must hard-block. The producer wording is anchored here (contract_
        # validator.py: "op input reference '<h>' is neither a declared skill input
        # nor a prior operation output"). Sub-cases (a)/(c) ("input reference …",
        # "skill input … resolves to …") are the DELIBERATE ambiguous fan-in that
        # _wire_inputs runtime-defers → intentionally NOT build-hard (see below).
        if "op input reference" in text:
            return True
    if code == "ORPHAN_NODE":
        if not graph_has_edges:
            return False  # no real DAG to be detached from → not the orphan defect
        # ``where`` is ``step:<id>`` — extract the node id and check for an out-edge.
        where = issue.get("where") or ""
        node_id = where[len("step:"):] if where.startswith("step:") else where
        return node_id not in has_outgoing
    return False
