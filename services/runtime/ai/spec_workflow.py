"""Graph + agent_specs → runnable WorkflowDefinition (agent-fidelity spec, R-05/P2).

A team's ``current_graph`` (nodes/edges) is NOT a runnable ``WorkflowDefinition``
(which needs ``steps``). This builds the executable form on activation: each graph
node that has a generated ``agent_spec`` becomes an ``ai_generated`` step carrying
that spec (the executor's ``_run_ai_generated_step`` runs it through the
interpreter); nodes without a spec become ``noop`` (honest — they don't act yet,
but the workflow stays runnable). Edges become ``depends_on``.

The original ``nodes``/``edges``/``parallel_groups`` are preserved as extra keys
(``WorkflowDefinition`` allows extras) so existing graph-shaped consumers — the UI
renderer, ``get_activated_workflow`` — keep working.

Input wiring: each spec input is bound to ``${<input_name>}``. For a source node
that resolves from the run inputs; for a downstream node it resolves from an
upstream step output of the same name (the executor flattens step outputs into
``ctx.vars`` by key).

Name-divergence handling: when a downstream input name does NOT match any upstream
output name (the convention breaks), and the node has exactly ONE dependency that
declares exactly ONE output, the input is wired explicitly to that upstream
output's name (``${<upstream_output>}``) instead of trusting the bare name to
resolve. If the wiring is ambiguous (multiple deps, or the sole dep declares
multiple outputs), it is left as ``${<input_name>}`` and logged — the interpreter
then fail-closes on the unresolved ref rather than fabricating data.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from services.runtime.specs.ids import slug_agent_id as _slug  # canonical dual-id slug
from services.runtime.specs.step_vocab import (  # MR-N / P2-2 canonical DSL vocab
    EXECUTABLE_STEP_TYPES,
    map_designer_kind,
)
from services.runtime.ai.spec_inputs import (  # BUG-v3 recording-binding resolution
    _is_recording_fetch_op,
    is_pending_recording_id,
    normalize_curly_user_params,  # RC1: {{name}} → ${slug}
    sync_user_param_inputs,  # RC2: declare source:"user" run-inputs at the shared seam
)

logger = logging.getLogger("agentops.ai.spec_workflow")


def _resolve_risky_action(spec: dict | None, data: dict) -> bool:
    """Return True when the node's resolved agent is a ``risky_action`` persona.

    W6 / OQ-3 (the pre_action audit gate). The orchestrator must EMIT an
    ``agent.pre_action`` audit + BLOCK the side effect unless approved BEFORE a
    risky_action step (e.g. An Đăng Bài ``publish.post``, mirroring An Long
    ``resubmit.einvoice``) acts. The workflow body is deterministic and cannot query
    the registry, so the marker is STAMPED here at BUILD time (API process — registry
    access is legal) and the body branches on the cheap ``step['risky_action']``
    boolean. The body still independently re-resolves the spec at activity time
    (worker-side ``_enforce_risky_preconditions``); this marker only TELLS the body
    which steps to route through the pre_action emitter + gate.

    Resolution order (all best-effort, fail-SAFE to NORMAL on any miss/error — a
    risky agent that is somehow unresolved is caught fail-CLOSED by the worker's
    capability gate, so a False here never opens an un-gated hole):
      1. an explicit ``data.riskLevel`` / ``data.risk_level`` on the node —
         ESCALATE-ONLY: a declared ``risky_action`` marks the step risky without a
         registry hit, but a declared non-risky level NEVER short-circuits the
         registry (node data is client/LLM-composed; letting it DE-escalate a
         registered risky_action persona below the gate would be fail-open);
      2. the registry, looked up by the bound spec's ``agent_id``;
      3. the registry, looked up by the node's declared ``capability``.
    """
    declared = (data.get("riskLevel") or data.get("risk_level") or "").strip()
    if declared == "risky_action":
        return True
    try:
        from services.runtime.agents.registry import agent_registry

        if spec and spec.get("agent_id"):
            resolved = agent_registry.lookup(spec["agent_id"])
            if resolved is not None:
                return getattr(resolved, "risk_level", "normal") == "risky_action"
        cap = data.get("capability") or data.get("capabilityId")
        if cap:
            for s in agent_registry.find_by_capability(cap):
                if getattr(s, "risk_level", "normal") == "risky_action":
                    return True
    except Exception as exc:  # noqa: BLE001 - marker is a build-time hint; a registry
        # hiccup must NOT fail the build. Fail-safe to normal (the worker-side
        # capability gate is the authoritative fail-closed backstop).
        logger.warning("risky_action marker resolution skipped for %s: %s",
                       (spec or {}).get("agent_id"), exc)
    return False


def find_unspecified_nodes(graph: dict, agent_specs: list[dict] | None) -> list[str]:
    """Return ids of nodes flagged ``needs_spec`` that have NO matching agent_spec.

    A node added in the interactive editor carries ``data.needs_spec === true`` but
    no executable ``agent_spec`` yet. ``build_workflow_definition`` would compile
    such a node to a SILENT ``{type: noop}`` step (it doesn't act), so activating a
    team with one is a silent no-op. The activate path uses this to BLOCK (422
    NEEDS_SPEC) instead — the UI warning alone can't cover a resumed session or a
    direct API activate. A node clears the gate the moment a matching spec exists
    (e.g. after the user trains it), even if the ``needs_spec`` flag lingers.

    Spec matching mirrors ``build_workflow_definition`` exactly (exact id, then
    slug-normalized) so "marked but actually has a spec" never false-blocks.
    """
    raw_specs = [s for s in (agent_specs or []) if s.get("agent_id")]
    specs_by_id = {s["agent_id"] for s in raw_specs}
    specs_by_slug = {_slug(s["agent_id"]) for s in raw_specs}
    blocked: list[str] = []
    for n in graph.get("nodes", []) or []:
        nid = n.get("id")
        if not nid:
            continue
        data = n.get("data") or {}
        if not data.get("needs_spec"):
            continue
        if nid in specs_by_id or _slug(nid) in specs_by_slug:
            continue  # a real spec exists → it will execute, not a silent noop
        blocked.append(nid)
    return blocked


def _wire_inputs(
    spec: dict,
    nid: str,
    depends_on: list[str],
    node_spec: dict[str, dict],
    all_output_names: set[str],
    workflow_id: str,
) -> dict[str, str]:
    """Resolve each spec input to a ``${ref}`` binding.

    Resolution order per input ``name``:

    1. ``name`` matches some upstream DECLARED output  → ``${name}`` (convention).
    2. else the node has exactly ONE dependency declaring exactly ONE output →
       ``${<that output name>}`` (explicit cross-step wiring; survives name drift).
    3. else (a source node with no deps, or an ambiguous fan-in) → ``${name}``,
       which resolves from run inputs for a source or fail-closes downstream.
    """
    inputs: dict[str, str] = {}
    # Specs of the upstream dependencies that we actually have.
    dep_specs = [node_spec[d] for d in depends_on if d in node_spec]
    sole_dep_outputs: list[str] = []
    if len(dep_specs) == 1:
        sole_dep_outputs = [
            o["name"] for o in dep_specs[0].get("outputs", []) or [] if o.get("name")
        ]

    for inp in spec.get("inputs", []) or []:
        name = inp.get("name")
        if not name:
            continue
        # RC3: a ``source:"user"`` input is a SCALAR value the user supplies on the run
        # form — NOT an upstream data output. It must ALWAYS wire to ``${name}`` (resolved
        # from the run inputs), never through the sole-dependency heuristic below. Without
        # this guard a user param whose name matches no output (e.g. ``nam_sinh``) on a node
        # with exactly one dependency+output was wrongly bound to that upstream TABLE
        # (``${file_..._data}``): the run form never surfaced it (it looked like an upstream
        # ref, not a free var) AND at run time the param resolved to the whole frame →
        # ``_coerce_param_value`` crashed coercing a DataFrame to the param's type.
        # Same for a ``source:"upload"`` input: it is the user's file drop on the run form.
        # A form_upload source placed downstream of another node (e.g. two sheet sources of
        # one workbook chained ``danh_ba → tang_ca_thang``) was otherwise bound to that
        # upstream's frame — the run form lost the file field and the agent received the
        # other source's rows ("no readable file resolved from [{…}]").
        if inp.get("source") in ("user", "upload"):
            inputs[name] = "${" + name + "}"
            continue
        if name in all_output_names:
            inputs[name] = "${" + name + "}"
            continue
        if len(dep_specs) == 1 and len(sole_dep_outputs) == 1:
            # Explicit wiring: name diverges from the upstream output, but there
            # is exactly one upstream output to bind to. Use it.
            upstream = sole_dep_outputs[0]
            inputs[name] = "${" + upstream + "}"
            logger.info(
                "build_workflow_definition(%s): node %r input %r wired to upstream "
                "output %r (name divergence resolved via sole dependency)",
                workflow_id, nid, name, upstream,
            )
            continue
        if depends_on and (len(dep_specs) != 1 or len(sole_dep_outputs) != 1):
            # Ambiguous fan-in (or sole dep with 0/many outputs): do NOT guess.
            # Leave the bare ref; the interpreter fail-closes on the unresolved
            # input rather than fabricating a binding.
            logger.warning(
                "build_workflow_definition(%s): node %r input %r does not match any "
                "upstream output and wiring is ambiguous (%d dep-specs, %d sole-outputs) "
                "— left as ${%s}; interpreter will fail-closed if unresolved",
                workflow_id, nid, name, len(dep_specs), len(sole_dep_outputs), name,
            )
        inputs[name] = "${" + name + "}"
    if len(depends_on) == 1:
        inputs["_fetch_receipt"] = "${" + depends_on[0] + ".fetch_receipt?}"
    return inputs


def _topo_sort_steps(
    steps: list[dict[str, Any]], *, workflow_id: str
) -> list[dict[str, Any]]:
    """Reorder ``steps`` into a topological linearization of their ``depends_on``.

    The Temporal prod engine schedules steps on the ``depends_on`` FRONTIER with true
    intra-run parallelism (``workflow.RunWorkflow._run_frontier``, gated by
    ``intra-run-parallel-frontier-v1``): independent steps run concurrently and a
    fan-in step runs only AFTER its producers — so correctness no longer depends on
    array order. This topo-sort is still emitted (defence-in-depth) for two reasons:
    (1) a pre-patch in-flight run replays the LEGACY linear loop, which DOES read
    steps in array order, so a valid linearization keeps that replay correct; and
    (2) it gives the barrier-edge coherence check (``_assert_barriers_are_ancestors``)
    a stable "ordered after" relation. Every step is therefore listed after all of
    its dependencies.

    Kahn reuse: the actual topological sort is delegated to the cleanly importable
    Kahn implementation in ``orchestration_designer._topo_sort`` (the one whose
    result was previously discarded — used here as the single Kahn engine). We feed
    it the step ids (in their original array order) as ``node_ids`` and each
    ``depends_on`` edge as ``{source: dep, target: step}``; it returns a node-id
    order that respects original insertion order for independent (indegree-0)
    nodes, so a list that is ALREADY topologically ordered is returned UNCHANGED
    (no breakage for the 15 shipped, already-ordered templates).

    Raises ``ValueError`` on a cycle (``_topo_sort`` returns ``None``) — caught by
    ``activate_flow`` and surfaced as ``GRAPH_INVALID``. This is defense-in-depth:
    ``validate_graph`` already rejects cycles upstream. We do NOT silently drop
    edges to break the cycle.
    """
    from .orchestration_designer import _topo_sort

    step_ids = [s["id"] for s in steps]
    edges: list[dict[str, str]] = []
    for s in steps:
        tgt = s["id"]
        for dep in s.get("depends_on") or []:
            edges.append({"source": dep, "target": tgt})

    order = _topo_sort(step_ids, edges)
    if order is None:
        raise ValueError(
            f"workflow {workflow_id!r} graph has a dependency cycle — cannot "
            "linearize steps for the Temporal engine"
        )

    if order == step_ids:
        # Already a valid topological order (the common case — every shipped
        # template). Return the original list untouched (identity-stable).
        return steps

    by_id = {s["id"]: s for s in steps}
    return [by_id[sid] for sid in order]


def _assert_parallel_groups_coherent(
    parallel_groups: list[Any],
    deps: dict[str, list[str]],
    node_ids: set[str | None],
    workflow_id: str,
) -> None:
    """Validate that every ``parallel_groups`` member set is CO-READY under the
    ``depends_on`` frontier (MR-N / P2-2).

    A parallel group declares "these nodes run concurrently". That holds ONLY if
    every member shares the SAME predecessor set (``deps``) — otherwise a member
    with an extra dependency cannot start until that dep finishes, so the group
    cannot actually run in parallel and the scheduler silently linearizes it.
    Reject incoherent groups loudly (``ValueError`` → GRAPH_INVALID) rather than
    ship a false parallelism claim.

    Members that are not real nodes are skipped (edge/node validation owns that).
    A group of <2 real members is trivially coherent.
    """
    for group in parallel_groups:
        if not isinstance(group, (list, tuple, set)):
            continue
        members = [m for m in group if m in node_ids]
        if len(members) < 2:
            continue
        # Frontier = the SET of predecessors of each member. Co-ready ⇔ identical.
        frontiers = {m: frozenset(deps.get(m) or []) for m in members}
        distinct = set(frontiers.values())
        if len(distinct) > 1:
            detail = "; ".join(
                f"{m} depends_on {sorted(frontiers[m]) or '∅'}" for m in members
            )
            raise ValueError(
                f"workflow {workflow_id!r} parallel group {sorted(members)} is "
                f"INCOHERENT — members are not co-ready under the same depends_on "
                f"frontier ({detail}); they cannot run in parallel"
            )


# R-09 (Lane F1) — the BARRIER executable step *types*. MUST stay in lock-step with
# the runtime registry ``services.runtime.workflow.BARRIER_STEP_TYPES`` (the frontier
# scheduler's barrier partition). A pin test (``test_barrier_registry.py``) asserts
# the two are identical so a new barrier type can never be added to one without the
# other. ``risky_action`` is a per-step MARKER (``step['risky_action']``), not a type
# — handled separately by ``_step_is_barrier``.
BARRIER_STEP_TYPES: frozenset[str] = frozenset({"governance_gate", "approval"})


def _step_is_barrier(step: dict) -> bool:
    """A step that GATES the steps depending on it: a typed governance gate /
    human approval, OR any step carrying the ``risky_action`` marker (its
    pre_action gate can BLOCK the run). Mirrors the runtime ``_is_barrier``
    predicate in ``workflow._run_frontier`` (registry-driven, R-09 / Lane F2)."""
    return step.get("type") in BARRIER_STEP_TYPES or bool(step.get("risky_action"))


def _assert_barriers_are_ancestors(
    steps: list[dict[str, Any]],
    deps: dict[str, list[str]],
    workflow_id: str,
) -> None:
    """R-09 (Lane F1) — every BARRIER step must be a ``depends_on``-ANCESTOR of every
    step it governs, else raise ``ValueError`` (→ activate maps to GRAPH_INVALID).

    WHY — the frontier scheduler (``workflow._run_frontier``) serializes a barrier
    (governance_gate / approval / risky_action) ONLY relative to the steps that
    declare a ``depends_on`` PATH to it. The LEGACY linear loop accidentally
    protected a barrier against EVERY step listed AFTER it in the array (array order
    == execution order). When such an array-ordered team is run on the frontier with
    NO edge from the barrier to a step it was meant to gate, that step runs in the
    SAME parallel batch as — or before — the barrier, defeating the gate. This
    restates the legacy guarantee as an explicit EDGE requirement: a step ordered
    AFTER a barrier in the (already topo-sorted) ``steps`` array must be a
    depends_on-DESCENDANT of that barrier (reachable from it).

    Steps ordered BEFORE a barrier, or that ARE the barrier, are not governed by it.
    A step on a genuinely INDEPENDENT branch that is authored to run before the
    barrier in the topo order is likewise not governed — so a legitimately parallel
    sibling branch placed earlier is fine; only a step the array puts AFTER the
    barrier yet leaves unreachable is rejected.

    Pure graph reachability (BFS over ``deps`` reversed) — no I/O, activate-time only.
    """
    barriers = [s for s in steps if _step_is_barrier(s)]
    if not barriers:
        return

    # Forward adjacency (predecessor → successors) from the deduped ``deps`` (which
    # is target → [sources]). Used to compute each barrier's descendant set.
    successors: dict[str, list[str]] = {s["id"]: [] for s in steps}
    for tgt, srcs in deps.items():
        for src in srcs:
            if src in successors:
                successors[src].append(tgt)

    # Position of each step in the (topo-sorted) array — "after" = strictly greater.
    order_index = {s["id"]: i for i, s in enumerate(steps)}

    def _descendants(root: str) -> set[str]:
        seen: set[str] = set()
        stack = list(successors.get(root, ()))
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.add(n)
            stack.extend(successors.get(n, ()))
        return seen

    for barrier in barriers:
        bid = barrier["id"]
        b_pos = order_index[bid]
        reachable = _descendants(bid)
        # Every step AFTER the barrier in the array must be reachable from it.
        ungoverned = [
            s["id"] for s in steps
            if order_index[s["id"]] > b_pos and s["id"] not in reachable
        ]
        if ungoverned:
            kind = (
                "risky_action"
                if barrier.get("risky_action") and barrier.get("type") not in BARRIER_STEP_TYPES
                else barrier.get("type")
            )
            raise ValueError(
                f"workflow {workflow_id!r} barrier step {bid!r} ({kind}) does NOT "
                f"gate {sorted(ungoverned)} — those steps run AFTER it but declare no "
                f"depends_on path to it, so the parallel frontier would run them "
                f"un-gated. Add a depends_on edge from {bid!r} to each so the gate is "
                f"a real ancestor (R-09 barrier-edge coherence)."
            )


def _warn_sibling_flat_key_collisions(
    steps: list[dict[str, Any]],
    node_spec: dict[str, dict],
    deps: dict[str, list[str]],
    workflow_id: str,
) -> list[str]:
    """R-10 (Lane G1) — AUTHORING WARN when two PARALLEL SIBLINGS emit the same flat
    ``${key}``.

    The frontier scheduler flattens each step's outputs into the shared ``vars_`` by
    NAME via ``setdefault`` (first writer wins), in a deterministic array-index order.
    Two co-ready siblings (same ``depends_on`` predecessor set) that each declare an
    output with the SAME name therefore SILENTLY shadow each other: a downstream
    ``${key}`` ref resolves to whichever sibling has the lower array index, not "the
    one the author meant". That is determinism-safe but AMBIGUOUS authoring — surface
    it so the author disambiguates by using the namespaced ``${step.key}`` ref (which
    is never flattened) instead of the bare ``${key}``.

    Pure detection (no mutation); returns the list of human-readable warning strings
    (also logged). Members not bound to a spec contribute no output names.
    """
    # Group co-ready siblings by their predecessor (depends_on) set.
    by_frontier: dict[frozenset[str], list[str]] = {}
    for s in steps:
        sid = s["id"]
        by_frontier.setdefault(frozenset(deps.get(sid) or []), []).append(sid)

    warnings: list[str] = []
    for siblings in by_frontier.values():
        if len(siblings) < 2:
            continue
        # Map each declared flat output name → the siblings that emit it.
        name_emitters: dict[str, list[str]] = {}
        for sid in siblings:
            spec = node_spec.get(sid)
            if not spec:
                continue
            for out in spec.get("outputs", []) or []:
                name = out.get("name")
                if name:
                    name_emitters.setdefault(name, []).append(sid)
        for name, emitters in name_emitters.items():
            if len(emitters) < 2:
                continue
            msg = (
                f"workflow {workflow_id!r}: parallel siblings {sorted(emitters)} each "
                f"emit the same flat output {name!r} — a downstream ${{{name}}} ref "
                f"resolves to only ONE of them (deterministic array-index order). "
                f"Use a namespaced ${{step.{name}}} ref to bind the intended sibling."
            )
            warnings.append(msg)
            logger.warning("%s", msg)
    return warnings


# A RUN-LEVEL input ref is a SIMPLE ``${name}`` (an identifier in braces). A dotted
# or compound ref (``${a.b}``, ``${x || y}``) is an upstream/blackboard reference —
# resolved from step outputs, never a value the user supplies — so it is excluded.
_RUN_INPUT_REF = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}")


def derive_run_inputs(
    steps: list[dict],
    all_output_names: set[str],
    node_spec: dict[str, dict] | None = None,
) -> list[dict]:
    """Derive the workflow's RUN-LEVEL (user-supplied) ``inputs`` declaration.

    ``_wire_inputs`` binds each step input to a ``${ref}``. A ref that is NOT produced
    by any upstream step output is a FREE VARIABLE the user must supply at run time —
    a file upload, a date, an enum, a string. The materializer never surfaced these to
    the workflow's top-level ``inputs`` array, so the run form (RunNew) rendered
    "no parameters needed" and the run then failed on the missing value (e.g. the
    ``file_upload_*`` of an upload-source fetch agent). This collects every simple
    ``${name}`` ref across all step inputs that is not an upstream output, and types it
    from the agent_spec input declarations (``file``/``file[]``/``enum``/``date``/
    ``string``/``bool``/…) so the run form can render + require it.

    Order is deterministic — first appearance across the already-topo-sorted ``steps``
    — so this stays activate-time determinism-safe (mirrors ``_topo_sort_steps``).
    """
    spec_inputs: dict[str, dict] = {}
    for spec in (node_spec or {}).values():
        for inp in spec.get("inputs", []) or []:
            n = inp.get("name")
            if n and n not in spec_inputs:
                spec_inputs[n] = inp

    declared: list[dict] = []
    seen: set[str] = set()
    for step in steps:
        raw = step.get("inputs")
        if not isinstance(raw, dict):
            continue
        for val in raw.values():
            if not isinstance(val, str):
                continue
            for m in _RUN_INPUT_REF.finditer(val):
                name = m.group(1)
                if name in all_output_names or name in seen:
                    continue
                seen.add(name)
                decl = spec_inputs.get(name) or {}
                decl_type = decl.get("type") or "string"
                src = decl.get("source")
                # An UPLOAD input (``source == "upload"``) is a user file drop on the
                # run form. Its agent_spec ``type`` encodes the RUNTIME frame shape
                # (single file → ``table``, folder/multi → ``file[]``) — NOT the FORM
                # contract. The run form (RunNew) renders a FileDrop ONLY for
                # ``file``/``file[]``; a ``table`` upload was drawn as a text field.
                # Map to the form's file type by cardinality (``file[]`` for a folder/
                # multi whose declared type ends ``[]``, else a single ``file``) so the
                # FileDrop renders. The agent_spec type is left untouched (runtime
                # coercion unchanged). ``source`` is carried so the FE can defend even
                # against a stored definition that predates this.
                if src == "upload" and decl_type not in ("file", "file[]"):
                    entry_type = "file[]" if str(decl_type).endswith("[]") else "file"
                else:
                    entry_type = decl_type
                entry: dict[str, Any] = {
                    "name": name,
                    "type": entry_type,
                    "required": decl.get("required", True),
                }
                if src == "upload":
                    entry["source"] = "upload"
                # Carry through the render-relevant facets when the spec declared them
                # (``accept`` lets the run form's FileDrop filter to the right
                # extensions instead of a hardcoded default).
                for key in ("values", "description", "format", "accept"):
                    if decl.get(key):
                        entry[key] = decl[key]
                if decl.get("default") is not None:
                    entry["default"] = decl["default"]
                declared.append(entry)
    return declared


def _resolve_recording_id_for_spec(
    spec: dict, nid: str | None, recording_bindings: dict[str, str] | None,
) -> dict:
    """Forward (build/activate) recording-binding fix (BUG-v3): when a spec carries a
    PENDING recording-fetch op (``recording_id`` = ``rec_pending_<agent>``) and the agent
    has a REAL taught recording in ``recording_bindings`` (keyed by spec agent_id / node
    id / raw proposal id), rewrite the op's ``recording_id`` to the real one so the
    PUBLISHED definition stores the taught recording — not the sentinel.

    Returns a NEW spec dict when an op was rewritten, the SAME object otherwise (the hot
    path for every non-recording / already-taught spec). Pure; fail-open — an agent with
    no real binding keeps its sentinel (it is genuinely untaught)."""
    if not recording_bindings:
        return spec
    agent_id = spec.get("agent_id")
    # isinstance guards: degrade a non-str (even unhashable) id to "no binding" rather
    # than TypeError mid-activate (same hardening as resolve_pending_recording_ops).
    real_id = (
        recording_bindings.get(agent_id) if isinstance(agent_id, str) else None
    ) or (recording_bindings.get(nid) if isinstance(nid, str) else None)
    if not real_id and isinstance(nid, str) and nid:
        # ``nid`` may be the RAW proposal id (e.g. "An Khải"); the bindings also key by
        # its slug. _slug only runs when nid is a real str (it cannot take None).
        real_id = recording_bindings.get(_slug(nid))
    if not real_id:
        return spec
    ops = spec.get("operations")
    if not isinstance(ops, list):
        return spec
    changed = False
    new_ops: list[Any] = []
    for op in ops:
        # Same predicate the read path uses (spec_inputs.resolve_pending_recording_ops)
        # — ONE definition of "a pending recording-fetch op", no drift.
        if _is_recording_fetch_op(op) and is_pending_recording_id(
            (op.get("params") or {}).get("recording_id")
        ):
            new_op = dict(op)
            new_op["params"] = {**(op.get("params") or {}), "recording_id": real_id}
            new_ops.append(new_op)
            changed = True
            logger.info(
                "build_workflow_definition: resolved pending recording op %r of agent %r "
                "→ real recording %r", op.get("id"), agent_id, real_id,
            )
        else:
            new_ops.append(op)
    if not changed:
        return spec
    return {**spec, "operations": new_ops}


def build_workflow_definition(
    graph: dict,
    agent_specs: list[dict] | None,
    *,
    workflow_id: str,
    name: str,
    domain: str = "",
    recording_bindings: dict[str, str] | None = None,
) -> dict:
    """Build a runnable WorkflowDefinition dict from a team graph + agent_specs.

    ``recording_bindings`` (BUG-v3, optional) maps an agent (spec agent_id / node id / raw
    proposal id) → the REAL taught recording id held in its ``config_draft.recording_id``.
    When provided, a node whose recording-fetch op still carries the ``rec_pending_*``
    sentinel is resolved to the real recording so the PUBLISHED definition stores it (a
    later run replays the taught recording, and the run form no longer shows a false
    "cần dạy"). Build it with ``recording_bindings_from_proposal(team_proposal.agents)``."""
    raw_specs = [s for s in (agent_specs or []) if s.get("agent_id")]
    # Exact-id index first; slug-normalized index as a fallback so a node id that
    # diverges from the slugged agent_id (e.g. node "An Khoa" ↔ spec "an_khoa")
    # still binds instead of silently degrading to a no-op.
    specs_by_id = {s["agent_id"]: s for s in raw_specs}
    specs_by_slug: dict[str, dict] = {}
    for s in raw_specs:
        specs_by_slug.setdefault(_slug(s["agent_id"]), s)
    from .activity_graph import bind_activity_node
    nodes = [bind_activity_node(n) for n in (graph.get("nodes", []) or [])]
    edges = graph.get("edges", []) or []
    node_ids = {n.get("id") for n in nodes if n.get("id")}

    # incoming edges → depends_on (filtered to real nodes so the definition's own
    # depends_on validator can never see a dangling reference). Deduped so a
    # duplicate edge can't pollute the dependency list.
    deps: dict[str, list[str]] = {}
    for e in edges:
        src, tgt = e.get("source"), e.get("target")
        if src in node_ids and tgt in node_ids and src != tgt:
            bucket = deps.setdefault(tgt, [])
            if src not in bucket:
                bucket.append(src)

    # Bind real nodes to specs so downstream wiring sees declared outputs.
    node_spec: dict[str, dict] = {}
    seen_ids: set[str] = set()
    for n in nodes:
        nid = n.get("id")
        if not nid:
            continue
        if nid in seen_ids:
            # Duplicate node id would collapse to one step in the scheduler
            # (step.id is the node key) and silently lose work — reject loudly.
            raise ValueError(f"duplicate node id {nid!r} in graph — cannot build a unique-step workflow")
        seen_ids.add(nid)
        spec = specs_by_id.get(nid) or specs_by_slug.get(_slug(nid))
        if spec:
            # RC1 + RC2 (shared build seam — runs for EVERY lane: intake + classic +
            # activate, so a run-time parameter surfaces no matter WHERE the user toggled
            # it, and only ONCE). First canonicalize any LLM ``{{name}}`` placeholder to
            # ``${slug}`` (RC1), THEN declare the matching ``source:"user"`` run-input
            # (RC2 — was only run on the per-agent Đặc tả save). Both are pure + idempotent
            # (a spec with no run-param, or one already declared, is returned unchanged), so
            # this never alters the 15 shipped templates / usecase seeds. Runs BEFORE the
            # wiring + ``derive_run_inputs`` passes so the declared input flows into both.
            spec = normalize_curly_user_params(spec)
            spec = sync_user_param_inputs(spec)
            node_spec[nid] = spec

    all_output_names: set[str] = set()
    for spec in node_spec.values():
        for out in spec.get("outputs", []) or []:
            if out.get("name"):
                all_output_names.add(out["name"])
    from .activity_graph import activity_output_names
    for node in nodes:
        all_output_names.update(activity_output_names(node))

    matched_spec_ids: set[str] = set()
    steps: list[dict[str, Any]] = []
    for n in nodes:
        nid = n.get("id")
        if not nid:
            continue
        data = n.get("data") or {}
        title = data.get("label") or data.get("title") or nid
        depends_on = deps.get(nid) or None
        spec = node_spec.get(nid)
        # Resolve pending recording ids before embedding the published spec.
        if spec is not None and recording_bindings:
            spec = _resolve_recording_id_for_spec(spec, nid, recording_bindings)

        # Canonical mapping keeps gates, approvals and activities executable.
        declared_kind = data.get("stepType") or n.get("type")
        if declared_kind:
            executable_type = map_designer_kind(declared_kind, has_spec=bool(spec))
        else:
            executable_type = "ai_generated" if spec else "noop"

        if executable_type == "activity":
            from .activity_graph import compile_activity_step
            step = compile_activity_step(
                n, step_id=nid, title=title,
                dependency_specs=[node_spec[d] for d in (depends_on or []) if d in node_spec],
                dependency_nodes=[node for node in nodes if node.get("id") in (depends_on or [])])
        elif executable_type == "ai_generated" and spec:
            matched_spec_ids.add(spec["agent_id"])
            inputs = _wire_inputs(
                spec, nid, depends_on or [], node_spec, all_output_names, workflow_id
            )
            step: dict[str, Any] = {
                "id": nid, "type": "ai_generated", "title": title,
                "inputs": inputs, "config": {"agent_spec": spec},
            }
        elif executable_type == "approval":
            # A human-in-the-loop approval node: carry its approver role + guard so
            # the engines' approval branch enforces it (auto-skip on guard-false,
            # else wait for the approve signal). Inputs (if any) flow as the
            # approval payload.
            if spec:
                matched_spec_ids.add(spec["agent_id"])
            step = {"id": nid, "type": "approval", "title": title}
            role = data.get("approverRole") or data.get("approver_role") or data.get("role")
            if role:
                step["approver_role"] = role
            if data.get("guard"):
                step["guard"] = data["guard"]
            if data.get("amountExpr") or data.get("amount_expr"):
                step["amount_expr"] = data.get("amountExpr") or data.get("amount_expr")
        elif executable_type == "governance_gate":
            # A policy gate node: carry policy / action / guard so the engines'
            # governance_gate branch evaluates + ENFORCES it (deny → block,
            # escalate → human approval). Inputs flow as the policy context.
            if spec:
                matched_spec_ids.add(spec["agent_id"])
            step = {"id": nid, "type": "governance_gate", "title": title}
            policy = data.get("policy")
            action = data.get("action") or data.get("condition")
            if policy:
                step["policy"] = policy
            if action:
                step["action"] = action
            if data.get("guard"):
                step["guard"] = data["guard"]
            if data.get("amountExpr") or data.get("amount_expr"):
                step["amount_expr"] = data.get("amountExpr") or data.get("amount_expr")
            # The gate's inputs become its policy_context (resolved deterministically
            # in the workflow body). Wire them like a spec node when we have one.
            if spec:
                step["inputs"] = _wire_inputs(
                    spec, nid, depends_on or [], node_spec, all_output_names, workflow_id
                )
        else:
            # ``noop`` (untyped+specless, or a spec-backed kind with no spec yet).
            step = {"id": nid, "type": "noop", "title": title}

        # Defence-in-depth: build_workflow_definition must emit ONLY executable
        # step types the engines branch on. map_designer_kind is total, so this can
        # only trip on a future refactor — fail loud (→ activate maps to
        # GRAPH_INVALID) rather than ship an undispatchable step.
        if step["type"] not in EXECUTABLE_STEP_TYPES:
            raise ValueError(
                f"workflow {workflow_id!r} node {nid!r} compiled to non-executable "
                f"step type {step['type']!r} (not in {sorted(EXECUTABLE_STEP_TYPES)})"
            )

        # W6 / OQ-3: stamp the ``risky_action`` marker (resolved from the registry
        # at build time) so the deterministic workflow body knows to route this step
        # through the pre_action audit emitter + governance BLOCK before it acts. Only
        # set when True (keeps the definition diff-clean for the 99% non-risky steps).
        if _resolve_risky_action(spec, data):
            step["risky_action"] = True

        if depends_on:
            step["depends_on"] = depends_on
        steps.append(step)

    # P1-3 (MR-G / MR-N): the Temporal prod engine schedules ``steps`` on the
    # ``depends_on`` FRONTIER (``RunWorkflow._run_frontier``) — independent steps run
    # CONCURRENTLY and a fan-in step runs only AFTER its producers, so run-time
    # correctness no longer depends on array order. We STILL topologically sort here
    # (defence-in-depth) so the emitted ``steps`` array is a valid linearization for
    # (a) a pre-patch in-flight run that replays the LEGACY linear loop (which DOES
    # read array order) and (b) the barrier-edge coherence check below, which needs a
    # stable "ordered after" relation. This runs at ACTIVATE time (not in the workflow
    # body), so it is determinism-safe. An already-topo-ordered graph (all 15
    # shipped templates) is returned UNCHANGED (stable Kahn). A cycle raises
    # ValueError → activate_flow maps it to GRAPH_INVALID (defense-in-depth;
    # validate_graph already rejects cycles upstream — we do NOT silently drop edges).
    steps = _topo_sort_steps(steps, workflow_id=workflow_id)

    # MR-N / P2-2: parallel_groups COHERENCE. A declared parallel group asserts
    # "these nodes run concurrently" — which is only TRUE if they are co-ready under
    # the SAME depends_on frontier (identical predecessor set). If two members have
    # different predecessors, one cannot start until the other's extra dep finishes,
    # so the group is a LIE the scheduler would silently linearize. Reject loudly →
    # activate_flow maps the ValueError to GRAPH_INVALID. (No runtime behaviour
    # change; a validate-time assertion only. Members not present as real nodes are
    # ignored — edge/node validation owns that error class.) Uses the deduped
    # ``deps`` already computed from the real edges.
    _assert_parallel_groups_coherent(
        graph.get("parallel_groups", []) or [], deps, node_ids, workflow_id
    )

    # R-09 (Lane F1): BARRIER-EDGE COHERENCE. The frontier scheduler serializes a
    # governance_gate / approval / risky_action barrier ONLY against steps with a
    # ``depends_on`` path to it; the legacy linear loop accidentally protected it via
    # array order. Assert every barrier is a real depends_on-ANCESTOR of every step it
    # governs (a step ordered after it) — else GRAPH_INVALID — so a graph that drops
    # the gate→step edge cannot publish and silently run un-gated under parallel.
    # Runs AFTER the topo-sort so "ordered after" reflects the real linearization.
    _assert_barriers_are_ancestors(steps, deps, workflow_id)

    # R-10 (Lane G1): AUTHORING WARN — two parallel siblings emitting the SAME flat
    # ``${key}`` silently shadow each other under the frontier's setdefault-flatten.
    # Surface it (non-blocking) so the author prefers a namespaced ``${step.key}`` ref.
    _warn_sibling_flat_key_collisions(steps, node_spec, deps, workflow_id)

    # Any spec that never bound to a node is an orphan: the user authored an agent
    # that the graph has no place for. It won't run — surface it (don't bury it),
    # so a divergence between the proposal/graph and the specs is observable.
    orphans = [s["agent_id"] for s in raw_specs if s["agent_id"] not in matched_spec_ids]
    if orphans:
        logger.warning(
            "build_workflow_definition(%s): %d agent_spec(s) did not match any graph node "
            "and will NOT execute: %s", workflow_id, len(orphans), orphans,
        )

    # Surface the RUN-LEVEL inputs the user must supply (free ${refs} not produced
    # upstream) as the workflow's top-level ``inputs`` so the run form (RunNew) can
    # render + require them — without this an upload-source fetch agent's file input
    # is referenced by the steps but invisible to the form, so the run is created
    # without it and fails. Honor any inputs the graph explicitly declares
    # (authoritative type/order), then append derived free-vars for the rest.
    explicit_inputs = [
        i for i in (graph.get("inputs") or []) if isinstance(i, dict) and i.get("name")
    ]
    explicit_names = {i["name"] for i in explicit_inputs}
    derived_inputs = [
        i for i in derive_run_inputs(steps, all_output_names, node_spec)
        if i["name"] not in explicit_names
    ]

    definition = {
        "id": workflow_id,
        "name": name,
        "version": "1.0.0",
        "domain": domain or None,
        "steps": steps,
        "inputs": explicit_inputs + derived_inputs,
        # Preserved for display / graph-shaped consumers (extra keys allowed).
        "nodes": nodes,
        "edges": edges,
        "parallel_groups": graph.get("parallel_groups", []),
    }

    # R-04 / RC-4 (intake CONTRACT gate, Phase 2): the front-door contract validator
    # is now the AUTHORITATIVE structural gate. The old behaviour at this point only
    # *logged* a spec-without-node orphan; the directive engine could leak a TRULY
    # disconnected node — a spec'd node with NO incoming edge AND NO outgoing edge (the
    # wf_7c3a1adf-2f4 add_agent-without-insert_after orphan) — or a missing required op
    # param (merge join_key / aggregate group_by / reconcile left_ref+right_ref) that
    # was logged-then-run and failed SILENTLY at run. Run the validator on the
    # just-built definition and RAISE ``ValueError`` (→ activate_flow maps it to
    # GRAPH_INVALID) on any BUILD-HARD issue so the team cannot publish/activate.
    # ``required_sessions`` is the team's OWN non-pending recording-fetch sessions (a
    # taught recording = the session need is declared; the bound-login LIVENESS is a
    # run/activate preflight + trial-Mode-B concern, NOT a static-contract one).
    # UNRESOLVED_REF (the documented ``_wire_inputs`` ambiguous-fan-in runtime-deferral)
    # and UNDECLARED_SESSION are REPORTED (FE readiness checklist + activate gate) but
    # not build-hard — see ``_BUILD_HARD_CONTRACT_CODES``. Never weakens the valid
    # finance/usecase templates (verified against all 6 builtin teams + golden — they
    # raise zero build-hard issues).
    _raise_on_hard_contract_issues(definition, workflow_id=workflow_id)

    return definition


# ── Build-time HARD (build-blocking) contract issues ─────────────────────────────
#
# The build gate rejects the STRUCTURAL defects that would otherwise fail SILENTLY at
# run AND have NO legitimate runtime-deferral path inside this module:
#
#   • MISSING_OP_PARAM — a required op param (merge join_key / aggregate group_by /
#     reconcile left_ref+right_ref) the op implementation raises on. Always hard.
#   • ORPHAN_NODE — but ONLY when the node is TRULY disconnected (0-in AND 0-out
#     edges), per the orphan-guard spec RC-2/RC-3 (the wf_7c3a1adf-2f4 add_agent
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


def _self_declared_sessions(definition: dict) -> list[dict]:
    """The team's OWN non-pending recording-fetch sessions, treated as DECLARED for
    the build-time contract gate.

    A taught (non-pending) recording means the team has DECLARED it needs that login
    session — its binding/liveness is verified later (trial Mode B + run-start
    preflight via ``session_preflight.browser_recording_bindings``), not at build. A
    PENDING (``rec_pending_*``) recording is still un-taught: it is NOT a declared
    session (the teach gate owns it), so it is excluded here — but the build does not
    block on it either (``UNDECLARED_SESSION`` is non-build-hard above)."""
    return [s for s in derive_required_sessions(definition) if not s.get("pending")]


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
    targets the confirmed defect (wf_7c3a1adf-2f4: an ``add_agent`` without
    ``insert_after`` dropped a disconnected node ALONGSIDE the existing connected DAG)
    while NOT flagging a pure-parallel team of independent roots (a graph with zero
    edges is either a single-node team or N legitimately-independent agents — not the
    detached-orphan defect). A producer feeding a consumer via a graph edge is likewise
    not a build-orphan (it is wired into the DAG even if the consumer's spec doesn't
    ``${ref}`` its output by name — that ambiguous wiring fail-closes at run).

    NOTE on the zero-edge leniency: on the teams/new path ``validate_graph`` (stricter:
    every node in a >1-node graph must touch an edge) runs FIRST — at every graph edit
    AND at activate — so a zero-edge multi-node graph never reaches this gate there.
    The leniency only matters for DIRECT ``build_workflow_definition`` callers (seeded
    templates / programmatic builds), where N independent agents are a deliberate
    authoring choice, not the add_agent-without-insert_after defect."""
    code = issue.get("code")
    if code in _BUILD_HARD_CONTRACT_CODES:
        return True
    if code == "UNRESOLVED_REF":
        text = str(issue.get("detail") or issue.get("message") or "")
        # Only sub-case (b) — a dangling OP input_ref (an op consuming a name that is
        # neither a declared agent input nor a PRIOR op output) — is a genuine build
        # defect and must hard-block. The producer wording is anchored here (contract_
        # validator.py: "op input reference '<h>' is neither a declared agent input
        # nor a prior operation output"). Sub-cases (a)/(c) ("input reference …",
        # "agent input … resolves to …") are the DELIBERATE ambiguous fan-in that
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


def _raise_on_hard_contract_issues(definition: dict, *, workflow_id: str) -> None:
    """Run the front-door contract validator on a built definition and RAISE
    ``ValueError`` on any build-HARD (structural) issue so activate_flow maps it to
    GRAPH_INVALID.

    Imported lazily to avoid an import cycle (``contract_validator`` imports
    ``derive_required_sessions`` from this module). Fail-closed on the validator's own
    error class, but a validator IMPORT failure must never silently disable the gate —
    re-raise as a ValueError so activation refuses rather than ships an unvalidated
    team."""
    try:
        from services.runtime.ai.contract_validator import contract_validate
    except Exception as exc:  # noqa: BLE001 — gate must fail CLOSED, never silently off
        raise ValueError(
            f"contract validator unavailable for workflow {workflow_id!r}: {exc}"
        ) from exc

    issues = contract_validate(
        definition, required_sessions=_self_declared_sessions(definition)
    )
    has_outgoing = _nodes_with_outgoing_edge(definition)
    graph_has_edges = bool(definition.get("edges"))
    hard = [
        i for i in issues
        if _is_build_hard(i, has_outgoing=has_outgoing, graph_has_edges=graph_has_edges)
    ]
    if hard:
        detail = "; ".join(
            f"{i.get('code')} at {i.get('where')}: {i.get('message')}" for i in hard
        )
        logger.warning(
            "build_workflow_definition(%s): contract gate REJECTED %d hard issue(s): %s",
            workflow_id, len(hard), detail,
        )
        raise ValueError(f"contract validation failed: {detail}")


def derive_required_sessions(
    source: dict | list, *, agent_specs: list[dict] | None = None,
) -> list[dict]:
    """R-07: the LOGIN SESSIONS a team needs so the trial (Mode B) + the run form gate
    on the right portal binding.

    ``session_preflight.derive_required_sessions`` reports the *direct-read* tax
    portals (fetch.cqt/bi/einvoice) — and INTENTIONALLY excludes browser-recording
    fetches there (their login is bound at CAPTURE, so a node-graph stays one-click).
    But the REAL trial's Mode B must replay a taught recording, which DOES need a bound
    login session at run time (``resolve_browser_recording_fetch_data`` fail-closes
    "no bound login session" otherwise). So a recording-fetch op IS a session
    requirement for the trial/run-form gate — this function surfaces it.

    Detection (structural, deterministic): a fetch op is a session requirement when
    ``_is_recording_fetch_op`` holds (``source=="recording"`` AND
    ``access_method=="browser_recording"``). Each such op yields::

        {"source_system": "browser_recording",
         "kind": "browser_replay",
         "agent_id": <spec agent_id>,
         "recording_id": <recording_id>,
         "pending": <True iff the recording is the rec_pending_* sentinel>}

    ``pending`` lets the gate distinguish "needs a session bound" (a real, taught
    recording) from "needs teaching first" (still a sentinel — no session to bind yet).

    ``source`` may be a built ``WorkflowDefinition`` (``.steps[].config.agent_spec``),
    a raw graph + ``agent_specs`` (proposal-time, before build), or a bare list of
    agent_specs. De-duped by ``recording_id`` (a recording shared across steps counts
    once), first-seen order. Pure + fail-open (a malformed input yields ``[]``)."""
    specs: list[tuple[str | None, dict]] = []  # (node/step id, agent_spec)

    def _collect_from_steps(steps: Any) -> None:
        for step in steps if isinstance(steps, list) else []:
            if not isinstance(step, dict):
                continue
            spec = (step.get("config") or {}).get("agent_spec")
            if isinstance(spec, dict):
                specs.append((step.get("id"), spec))

    if isinstance(source, dict) and isinstance(source.get("steps"), list):
        _collect_from_steps(source["steps"])
    elif isinstance(source, list):
        for s in source:
            if isinstance(s, dict):
                specs.append((s.get("agent_id"), s))
    # Explicit agent_specs (proposal-time: raw graph carries no embedded specs).
    for s in (agent_specs or []):
        if isinstance(s, dict):
            specs.append((s.get("agent_id"), s))

    out: list[dict] = []
    seen: set[str] = set()
    for _nid, spec in specs:
        agent_id = spec.get("agent_id")
        for op in (spec.get("operations") or []):
            if not _is_recording_fetch_op(op):
                continue
            rid = (op.get("params") or {}).get("recording_id")
            dedupe_key = str(rid) if rid else f"__norec__{agent_id}"
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            out.append({
                "source_system": "browser_recording",
                "kind": "browser_replay",
                "agent_id": agent_id,
                "recording_id": rid,
                "pending": is_pending_recording_id(rid),
            })
    return out


def derive_run_inputs_from_definition(definition: dict) -> list[dict]:
    """Read-time fallback: derive run-level inputs from a STORED WorkflowDefinition.

    A legacy team-built workflow whose top-level ``inputs`` was never populated
    (materialized before the build-time fix) still carries everything needed to
    reconstruct them: each persisted step holds its ``config.agent_spec`` (with
    declared inputs/outputs) and its ``${ref}`` wiring. This lets the run form render
    + require the file/date/enum inputs WITHOUT re-activating the team."""
    steps = definition.get("steps") or []
    node_spec: dict[str, dict] = {}
    all_output_names: set[str] = set()
    from .activity_graph import activity_output_names
    for step in steps:
        if not isinstance(step, dict):
            continue
        all_output_names.update(activity_output_names(step))
        spec = (step.get("config") or {}).get("agent_spec")
        if isinstance(spec, dict) and spec.get("agent_id"):
            node_spec[step.get("id") or spec["agent_id"]] = spec
            for out in spec.get("outputs", []) or []:
                if isinstance(out, dict) and out.get("name"):
                    all_output_names.add(out["name"])
    return derive_run_inputs(steps, all_output_names, node_spec)


__all__ = [
    "build_workflow_definition",
    "derive_run_inputs",
    "derive_run_inputs_from_definition",
    "derive_required_sessions",
    "BARRIER_STEP_TYPES",  # R-09: activate-time mirror of workflow.BARRIER_STEP_TYPES
]
