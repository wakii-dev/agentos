"""Transactional write door for coherent Teams draft mutations.

``analysis`` is the intent source of truth.  This module only projects the
implementation stores: executable specs, topology and proposal cards.  Every
write locks the PostgreSQL row, validates against the freshly-read blob, writes
one patch/version, and returns a receipt suitable for post-commit SSE emission.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Any, Callable
from uuid import uuid4

from services.runtime.ai.skill_identity import (
    canonical_skill_id,
    is_non_op_skill_type,
    is_non_op_node,
)

CANONICAL_DRAFT_FIELDS = frozenset(
    {"analysis", "intake_spec", "skill_specs", "team_proposal", "current_graph", "trial_status"}
)


class DraftMutationError(RuntimeError):
    code = "DRAFT_MUTATION_FAILED"


class DraftInvariantError(DraftMutationError):
    code = "DRAFT_INVARIANT_INVALID"


class DraftSpecEditRefused(DraftInvariantError):
    """The spec-edit prepare step returned a non-ok outcome (``invalid`` or
    ``not_found``). Carries the FULL outcome dict so the caller can preserve the
    pre-refactor error contract (``spec_validation_problem`` with structured
    ``validation_errors``) instead of degrading to a generic mutation-layer error.
    """

    code = "SPEC_EDIT_REFUSED"

    def __init__(self, outcome: dict[str, Any]) -> None:
        super().__init__(f"spec edit refused: {outcome.get('status')}")
        self.outcome = outcome


class DraftGraphInvalidError(DraftInvariantError):
    """Graph topology / edge validation failed.

    Carries the STRUCTURED list of ``validate_graph`` errors so callers can preserve
    the chat-tool contract (``{error: 'GRAPH_INVALID', validation_errors: [...]}``)
    the model prompt is trained against — a joined string in the base exception
    message would erase the array the model repair loop reads.
    """

    code = "GRAPH_INVALID"

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.validation_errors = list(errors)


class DraftNoChangeError(DraftMutationError):
    code = "NO_CHANGES"


class DraftStaleError(DraftMutationError):
    """Optimistic-CAS conflict: the draft advanced past the version the caller based
    its (expensive, out-of-transaction) work on.

    A writer that composes a full patch OUTSIDE the row lock — e.g. ``build_team``
    running the LLM composer/orchestrator before it can lock — must not blind-write
    that snapshot over a concurrent commit (a graph edit / spec edit / rival build).
    ``mutate_draft(expect_version=…)`` re-reads the version INSIDE the lock and raises
    this when it moved, so the stale patch is rejected fail-loud instead of silently
    clobbering the intervening edit (R-7 / R-8). The caller re-reads the draft and
    rebuilds rather than retrying blindly.
    """

    code = "DRAFT_STALE"


@dataclass(frozen=True)
class MutationReceipt:
    action_id: str
    action: str
    target: str
    changed: bool
    changed_fields: tuple[str, ...]
    before_version: int
    after_version: int
    validation: str = "ok"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["changed_fields"] = list(self.changed_fields)
        return data


def _version(blob: dict[str, Any]) -> int:
    try:
        return int(blob.get("draft_version") or 0)
    except (TypeError, ValueError):
        raise DraftInvariantError("draft_version must be an integer") from None


def _spec_map(specs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        canonical_skill_id(spec.get("skill_id")): spec
        for spec in specs if isinstance(spec, dict) and canonical_skill_id(spec.get("skill_id"))
    }


def topo_order_ids(graph: dict[str, Any]) -> list[str]:
    """Canonical node ids of ``graph`` in topological (flow) order (R-13).

    Kahn with a declaration-order tiebreak so the result is TOTAL and STABLE; any
    cycle remnant (should not happen — validate_graph rejects cycles) is appended in
    declaration order rather than dropped. Used to order the proposal cards by the
    actual workflow flow instead of spec append order, so a skill inserted mid-chain
    shows in its wired position (not at the bottom)."""
    import heapq

    nodes = [
        canonical_skill_id(n.get("id"))
        for n in graph.get("nodes", []) if isinstance(n, dict) and canonical_skill_id(n.get("id"))
    ]
    pos = {nid: i for i, nid in enumerate(nodes)}
    adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    indeg: dict[str, int] = {nid: 0 for nid in nodes}
    for e in graph.get("edges", []):
        if not isinstance(e, dict):
            continue
        s, t = canonical_skill_id(e.get("source")), canonical_skill_id(e.get("target"))
        if s in indeg and t in indeg:
            adj[s].append(t)
            indeg[t] += 1
    ready = [pos[n] for n in nodes if indeg[n] == 0]
    heapq.heapify(ready)
    out: list[str] = []
    seen: set[str] = set()
    while ready:
        nid = nodes[heapq.heappop(ready)]
        if nid in seen:
            continue
        seen.add(nid)
        out.append(nid)
        for t in adj[nid]:
            indeg[t] -= 1
            if indeg[t] == 0:
                heapq.heappush(ready, pos[t])
    out.extend(nid for nid in nodes if nid not in seen)  # cycle remnant → decl order
    return out


def _order_skills_by_graph(
    skills: list[dict[str, Any]], graph: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Stable-sort proposal cards by graph topological order (R-13). Cards whose id is
    not a graph node keep their relative order at the end (stable sort)."""
    if not graph:
        return skills
    order = {nid: i for i, nid in enumerate(topo_order_ids(graph))}
    fallback = len(order)
    return sorted(skills, key=lambda a: order.get(canonical_skill_id(a.get("id")), fallback))


def assert_membership_coherent(
    graph: dict[str, Any], specs: list[dict[str, Any]], proposal: dict[str, Any],
) -> None:
    spec_ids = set(_spec_map(specs))
    node_ids = {
        canonical_skill_id(node.get("id"))
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and not is_non_op_node(node)
        and not (node.get("data") or {}).get("activity_backed")
    }
    proposal_ids = {
        canonical_skill_id(skill.get("id"))
        for skill in proposal.get("skills", [])
        if isinstance(skill, dict) and not skill.get("needs_spec")
        and not skill.get("activity_backed")
        and not is_non_op_skill_type(skill.get("skill_type"))
    }
    if spec_ids != node_ids or spec_ids != proposal_ids:
        raise DraftInvariantError(
            f"executable membership differs: specs={sorted(spec_ids)}, "
            f"graph={sorted(node_ids)}, proposal={sorted(proposal_ids)}"
        )


def project_specs_to_proposal(
    proposal: dict[str, Any], specs: list[dict[str, Any]], graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    projected = deepcopy(proposal or {})
    specs_by_id = _spec_map(specs)
    nodes_by_id = {
        canonical_skill_id(node.get("id")): node
        for node in (graph or {}).get("nodes", []) if isinstance(node, dict)
    }
    skills: list[dict[str, Any]] = []
    for original in projected.get("skills", []) or []:
        if not isinstance(original, dict):
            continue
        skill = deepcopy(original)
        cid = canonical_skill_id(skill.get("id"))
        spec = specs_by_id.get(cid)
        if spec is not None:
            skill["skill_spec"] = deepcopy(spec)
            skill["name"] = spec.get("name") or skill.get("name")
            skill["mission"] = spec.get("mission") or skill.get("mission")
            skill["skill_type"] = spec.get("skill_type") or skill.get("skill_type")
        node = nodes_by_id.get(cid)
        if node is not None:
            skill["config_draft"] = deepcopy((node.get("data") or {}).get("config", {}))
        skills.append(skill)
    # R-13: keep card order aligned to the workflow flow when a graph is available.
    projected["skills"] = _order_skills_by_graph(skills, graph)
    return projected


def reconcile_membership_projection(
    proposal: dict[str, Any], specs: list[dict[str, Any]], graph: dict[str, Any],
) -> dict[str, Any]:
    """Rebuild executable proposal cards from specs; preserve governance cards."""
    existing = {
        canonical_skill_id(skill.get("id")): deepcopy(skill)
        for skill in (proposal or {}).get("skills", [])
        if isinstance(skill, dict) and canonical_skill_id(skill.get("id"))
    }
    node_by_id = {
        canonical_skill_id(node.get("id")): node
        for node in graph.get("nodes", []) if isinstance(node, dict)
    }
    skills: list[dict[str, Any]] = []
    for spec in specs:
        cid = canonical_skill_id(spec.get("skill_id"))
        node = node_by_id.get(cid, {})
        raw_id = node.get("id") or spec.get("skill_id")
        card = existing.get(cid, {})
        card.update({
            "id": raw_id,
            "name": spec.get("name") or card.get("name") or raw_id,
            "skill_type": spec.get("skill_type") or node.get("type") or "transform",
            "mission": spec.get("mission") or card.get("mission") or "",
            "skill_spec": deepcopy(spec),
            # node config wins; card facts it lacks (MCP tool, recording_id) survive
            "config_draft": {**deepcopy(card.get("config_draft") or {}),
                             **deepcopy((node.get("data") or {}).get("config", {}))},
        })
        skills.append(card)
    skills.extend(
        deepcopy(skill) for skill in (proposal or {}).get("skills", [])
        if isinstance(skill, dict) and is_non_op_skill_type(skill.get("skill_type"))
    )
    represented = {canonical_skill_id(skill.get("id")) for skill in skills}
    for node in graph.get("nodes", []):
        data = node.get("data") or {}
        cid = canonical_skill_id(node.get("id"))
        if (data.get("needs_spec") or data.get("activity_backed")) and cid not in represented:
            skills.append({
                "id": node.get("id"),
                "name": data.get("label") or data.get("title") or node.get("id"),
                "skill_type": node.get("type") or data.get("stepType") or "transform",
                "mission": data.get("mission") or data.get("desc") or "",
                "config_draft": deepcopy(data.get("config") or {}),
                "needs_spec": bool(data.get("needs_spec")),
                "activity_backed": bool(data.get("activity_backed")),
                "activity": data.get("_activity"),
            })
    projected = deepcopy(proposal or {})
    # R-13: order cards by the workflow flow (graph topo), not spec append order, so an
    # skill inserted mid-chain shows in its wired position instead of at the bottom.
    projected["skills"] = _order_skills_by_graph(skills, graph)
    assert_membership_coherent(graph, specs, projected)
    return projected


def _splice_downstream_refs(
    specs: list[dict[str, Any]], upstream: dict[str, Any] | None,
    new_spec: dict[str, Any], *, new_id: str,
) -> None:
    """R-14: rewire the data-flow when a skill is inserted after ``upstream``.

    The new skill reads ``upstream``'s output; every OTHER spec that used to consume
    ``upstream``'s output (the former downstream consumers) must now read the NEW
    skill's output — mirroring the edge reconnect at the ``input_ref`` level. Without
    this the inserted skill is spliced into the EDGE topology only, the consumers keep
    reading the upstream directly (bypassing it), and the runtime hands the inserted
    node no data (``transform expects a DataFrame, got NoneType``). Fan-out: ALL former
    consumers are rewired. No-ops when there is no upstream (append, not insert) or the
    new skill produces no output. Mutates the (deep-copied) spec dicts in place."""
    if upstream is None:
        return
    up_outs = {o.get("name") for o in upstream.get("outputs", []) if isinstance(o, dict) and o.get("name")}
    new_outs = [o.get("name") for o in new_spec.get("outputs", []) if isinstance(o, dict) and o.get("name")]
    if not up_outs or not new_outs:
        return
    new_out = new_outs[0]
    if new_out in up_outs:
        return  # degenerate: new skill re-emits the same output name — nothing to splice
    for s in specs:
        if canonical_skill_id(s.get("skill_id")) in (new_id, canonical_skill_id(upstream.get("skill_id"))):
            continue  # the inserted skill keeps reading upstream; upstream is unchanged
        # Rewire declared skill inputs (the spec-level input declarations).
        for inp in s.get("inputs", []) or []:
            if isinstance(inp, dict) and inp.get("name") in up_outs:
                inp["name"] = new_out
        # Rewire operations[].input_ref — the per-op data-flow binding that the
        # contract validator + interpreter resolve against declared inputs. Without
        # this the op still points to the OLD upstream output name which no longer
        # matches a declared input → UNRESOLVED_REF build-hard block.
        for op in s.get("operations") or []:
            if not isinstance(op, dict):
                continue
            ref = op.get("input_ref")
            if isinstance(ref, str) and ref in up_outs:
                op["input_ref"] = new_out
            elif isinstance(ref, list):
                op["input_ref"] = [new_out if r in up_outs else r for r in ref]


PatchBuilder = Callable[[dict[str, Any]], tuple[dict[str, Any], list[str]]]


def build_graph_operations_patch(
    before: dict[str, Any], operations: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    """Canonical graph-op → coherent graph/spec/proposal patch."""
    from services.runtime.ai._skill_factory import op_to_skill
    from services.runtime.ai.directive_engine import apply_operations, validate_graph
    from services.runtime.ai.orchestration_designer import _find_parallel_groups
    from services.runtime.specs.validator import validate_skill_spec

    graph = before.get("current_graph") or {}
    after_graph, changes = apply_operations(graph, operations)
    errors = validate_graph(after_graph)
    if errors:
        # Structured GRAPH_INVALID so the chat tool_result + graph-ops HTTP route keep
        # their published contract (a joined string in the base exception would erase
        # the array the model's repair loop reads).
        raise DraftGraphInvalidError(errors)
    if not changes:
        raise DraftNoChangeError("graph operations produced no change")
    node_ids = [n.get("id") for n in after_graph.get("nodes", []) if n.get("id")]
    after_graph["parallel_groups"] = _find_parallel_groups(
        node_ids, [{"source": e["source"], "target": e["target"]}
                   for e in after_graph.get("edges", [])
                   if e.get("source") and e.get("target")],
    )
    specs = list(before.get("skill_specs") or [])
    membership_changed = False
    for operation in operations:
        if operation.get("type") == "remove_skill":
            cid = canonical_skill_id(operation.get("skill_id"))
            specs = [s for s in specs if canonical_skill_id(s.get("skill_id")) != cid]
            membership_changed = True
        elif operation.get("type") == "add_skill":
            skill = operation.get("skill") or {}
            raw_op = skill.get("operation")
            if not isinstance(raw_op, dict) or not raw_op.get("kind") or not isinstance(raw_op.get("params"), dict):
                if skill.get("needs_spec"):
                    membership_changed = True
                    continue
                raise DraftInvariantError(
                    "add_skill requires skill.operation with validated kind and params"
                )
            node_id = str(skill.get("id") or skill.get("name") or "").strip()
            if not node_id:
                raise DraftInvariantError("add_skill requires a stable id or name")
            insert_after = operation.get("insert_after")
            upstream = next(
                (s for s in specs
                 if canonical_skill_id(s.get("skill_id")) == canonical_skill_id(insert_after)),
                None,
            )
            refs = list(skill.get("input_refs") or [])
            if not refs and upstream:
                refs = [o.get("name") for o in upstream.get("outputs", []) if o.get("name")]
            spec, _ = op_to_skill(
                canonical_skill_id(node_id), raw_op,
                skill_type=str(skill.get("skill_type") or "transform"),
                op_label=str(raw_op.get("kind")),
                mission=str(skill.get("mission") or skill.get("name") or raw_op.get("kind")),
                node_desc=str(skill.get("mission") or skill.get("name") or ""),
                input_refs=refs,
            )
            validation = validate_skill_spec(spec)
            if not validation.ok:
                raise DraftInvariantError(
                    "; ".join(f"{e.path}: {e.message}" for e in validation.errors)
                )
            specs.append(spec)
            _splice_downstream_refs(specs, upstream, spec, new_id=canonical_skill_id(node_id))
            membership_changed = True
    proposal = before.get("team_proposal") or {}
    gone = {canonical_skill_id(o.get("skill_id")) for o in operations  # a removed approval
            if isinstance(o, dict) and o.get("type") == "remove_skill"}  # has no spec
    proposal = {**proposal, "skills": [s for s in proposal.get("skills") or []
                                       if canonical_skill_id((s or {}).get("id")) not in gone]}
    proposal = (
        reconcile_membership_projection(proposal, specs, after_graph)
        if membership_changed else project_specs_to_proposal(proposal, specs, after_graph)
    )
    # Assert coherence ONLY after a membership change (add_skill/remove_skill): it is
    # that op's post-condition, not a heal-all gate. A topology-only op cannot worsen
    # membership, and blocking it on drift a legacy session inherited would strand it.
    if membership_changed:
        assert_membership_coherent(after_graph, specs, proposal)
    return {
        "current_graph": after_graph, "skill_specs": specs, "team_proposal": proposal,
    }, ["current_graph", "skill_specs", "team_proposal"], changes


def mutate_draft(
    store: Any, session_id: str, tenant_id: str, *, action: str, target: str,
    build_patch: PatchBuilder, invalidate_trial: bool = True,
    expect_version: int | None = None,
) -> MutationReceipt:
    """Run one coherent mutation under the store's canonical row lock.

    ``expect_version`` is an OPTIONAL optimistic compare-and-set: when supplied, the
    version read INSIDE the lock must equal it or the mutation is rejected with
    :class:`DraftStaleError`. Writers that build their patch from a snapshot read
    BEFORE the lock (e.g. ``build_team`` composing via the LLM outside the
    transaction) pass the version they observed, so a concurrent commit in the gap
    fails them loud instead of letting the stale patch clobber it (R-7/R-8). Writers
    whose ``build_patch`` reads only the fresh in-lock ``before`` blob leave it None.
    """
    from services.api.teams_trial_state import no_verdict_payload, read_trial_authority

    with store.locked_session(session_id, tenant_id) as locked:
        before = deepcopy(locked.data)
        before_version = _version(before)
        if expect_version is not None and before_version != expect_version:
            raise DraftStaleError(
                f"draft changed under the mutation (expected v{expect_version}, "
                f"found v{before_version}); reload the draft and rebuild"
            )
        patch, fields = build_patch(before)
        from services.runtime.ai._reground_ops import reground_analysis_change  # T-14
        patch, fields = reground_analysis_change(before, patch, fields)  # see its docstring
        changed_fields = tuple(dict.fromkeys(fields))
        unknown = set(changed_fields) - CANONICAL_DRAFT_FIELDS
        if unknown:
            raise DraftInvariantError(f"unknown changed_fields: {sorted(unknown)}")
        if not patch or all(before.get(k) == v for k, v in patch.items()):
            raise DraftNoChangeError(f"{action} produced no durable change")
        after_version = before_version + 1
        patch = dict(patch)
        patch["draft_version"] = after_version
        if invalidate_trial:
            authority = read_trial_authority(before)
            patch.update(no_verdict_payload(authority.generation + 1))
            if "trial_status" not in changed_fields:
                changed_fields += ("trial_status",)
        affected = locked.merge(patch)
        if affected != 1:
            raise DraftMutationError(f"mutation affected {affected} rows")
    return MutationReceipt(
        action_id=uuid4().hex, action=action, target=target, changed=True,
        changed_fields=changed_fields, before_version=before_version,
        after_version=after_version,
    )


def project_spec_edit(
    store: Any, session_id: str, tenant_id: str, *, skill_id: str,
    prepare: Callable[[dict[str, Any]], dict[str, Any]], action: str = "edit_skill_operations",
) -> tuple[MutationReceipt, dict[str, Any]]:
    outcome_holder: dict[str, Any] = {}

    def build(before: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        outcome = prepare(before)
        outcome_holder.update(outcome)
        if outcome.get("status") != "ok":
            # Structured refusal so the HTTP layer can preserve the pre-refactor
            # spec_validation_problem contract (validation_errors list + skill_id +
            # session_id) instead of degrading to a generic WORKFLOW_CONTRACT_INVALID.
            raise DraftSpecEditRefused(outcome)
        return {
            "skill_specs": outcome["skill_specs"],
            "team_proposal": outcome["team_proposal"],
        }, ["skill_specs", "team_proposal"]

    receipt = mutate_draft(
        store, session_id, tenant_id, action=action, target=skill_id,
        build_patch=build, invalidate_trial=True,
    )
    return receipt, outcome_holder


__all__ = [
    "CANONICAL_DRAFT_FIELDS", "DraftGraphInvalidError", "DraftInvariantError",
    "DraftMutationError", "DraftNoChangeError", "DraftSpecEditRefused",
    "DraftStaleError", "MutationReceipt", "assert_membership_coherent",
    "build_graph_operations_patch", "mutate_draft", "project_spec_edit",
    "project_specs_to_proposal", "reconcile_membership_projection",
]
