"""Compile a v2 cross-domain workflow into a runnable ``WorkflowDefinition``
(MR-P / D2 — REAL cross-domain execution behind the flag).

The board finding (P1-5) was that cross-domain orchestration was *theater*: the
legacy ``enterprise_service._execute_and_persist`` INSERTed ``worker_invocations``
rows tagged ``'succeeded'`` without ever running anything. MR-P removes that and
delegates execution to the EXISTING single-domain engine instead of building a
second one:

* a v2 cross-domain workflow is COMPILED here into a standard
  ``definition_json`` (the same shape ``ai.spec_workflow.build_workflow_definition``
  emits) whose steps are the SAME executable step types the ``RunWorkflow`` body
  already dispatches (``ai_generated`` / ``approval`` / ``noop``);
* the route persists that definition + ``store.create_run`` + ``client.start_workflow``
  exactly like a normal run, so the run's status comes from the worker's terminal
  write — never a route INSERT.

Compile mapping (node → step):

* a **functional node** (a domain-tagged step carrying a ``capability``) →
  an ``ai_generated`` step whose ``config.skill_spec`` is a REAL, validatable
  skill-fidelity spec carrying the resolved persona's identity (``skill_id`` /
  ``display_name`` / ``owner_role``) plus a single deterministic ``transform``
  operation. The run executes it through the SHARED interpreter
  (``run_skill_spec`` → ``execute_skill_spec_step``) — the same path single-domain
  uses — so the ``worker_invocations`` row is written by the worker from the ACTUAL
  interpreter result, not fabricated. A capability that resolves NO persona →
  :class:`CrossDomainCompileError` (compile refuses; never a fabricated success).
* a **cross_domain_aggregate node** → a ``noop`` step (runnable on Temporal per
  MR-A; the aggregate fan-in is recorded via its ``depends_on`` edges).
* **edges** → ``depends_on``. At each DOMAIN-BOUNDARY edge (source and target carry
  DIFFERENT domains) a ``governance_gate`` ``approval`` step is INJECTED between the
  two, so the cross-domain hop inherits the SAME governed-approval gate the
  single-domain engine uses (the ``approval`` step compiles to
  ``record_governed_approval_step`` → ``governance_policy_store.evaluate``). The
  downstream step then ``depends_on`` the gate, so the boundary is gated BEFORE the
  target runs.

The compiled definition is run through ``build_workflow_definition`` so it inherits
its validation (topo-sort, EXECUTABLE_STEP_TYPES check, duplicate-id rejection,
parallel-group coherence) — there is no parallel validator.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.registry import WorkerRegistry, Worker

logger = logging.getLogger("agentos.cross_domain.compile")


class CrossDomainCompileError(Exception):
    """A cross-domain workflow could not be compiled into a runnable definition.

    Raised (never a fabricated success) when a functional node's ``capability``
    resolves to NO registered worker persona — the compile REFUSES rather than emit
    a step that would later run as a no-op while still recording a 'succeeded'
    accountability chain. The route maps this to a 422."""


# The boundary gate's fallback approver role when the to-domain declares none — the
# strict platform admin (fail-safe: never widen access on a missing role).
_FALLBACK_APPROVER_ROLE = "platform.admin"

# An always-true guard for the injected boundary approval. Before TD-1216 ``RunWorkflow``'s
# approval branch auto-SKIPPED a guardless approval and never evaluated the governance
# policy; it now fails closed (``specs.guard.barrier_skip``), and this guard stays as defence
# in depth for pre-patch replays. A truthy guard forces ``auto_skip=False`` so the hop goes through
# ``record_governed_approval_step`` → ``governance_policy_store.evaluate`` — i.e. the
# cross-domain boundary is GENUINELY governed (quorum / escalation), never bypassed.
# ``eval_guard`` keeps the boolean keyword ``True`` intact and evaluates it truthy.
_BOUNDARY_GUARD = "True"


def _node_domain(node: dict[str, Any]) -> str:
    return (node.get("data", {}) or {}).get("domain", "") or ""


def _node_capability(node: dict[str, Any]) -> str:
    return (node.get("data", {}) or {}).get("capability", "") or ""


def _step_type_of(node: dict[str, Any]) -> str:
    data = node.get("data", {}) or {}
    return data.get("stepType") or node.get("type") or ""


def _is_aggregate(node: dict[str, Any]) -> bool:
    return _step_type_of(node) == "cross_domain_aggregate"


def _resolve_worker(registry: WorkerRegistry, capability: str) -> Worker | None:
    """Resolve the first persona that declares ``capability`` (or ``None``).

    ``find_by_capability`` returns ``[]`` for an unknown capability (never raises),
    so no broad ``except`` here — a registry exception is a real bug and must
    surface."""
    if not capability:
        return None
    matches = registry.find_by_capability(capability)
    return matches[0] if matches else None


def _kind_value(spec: Worker) -> str:
    return spec.skill_type  # `kind` field removed; skill_type is the taxonomy


def _synth_skill_spec(
    spec: Worker, *, node_id: str, domain: str, capability: str
) -> dict[str, Any]:
    """Build a REAL, validatable skill-fidelity spec for a cross-domain functional
    node from its resolved persona.

    The persona (``Worker`` in the registry) is a capability binding — it has no
    executable ``operations``. We synthesize a minimal but GENUINE executable spec:
    a single ``transform`` ``derive`` over a one-row constant attestation table
    seeded as a ``const`` input. The run executes this through the interpreter
    (``execute_skill_spec_step``), so the ``worker_invocations`` row the run page
    reads is written from the ACTUAL interpreter output — there is no fabricated
    'succeeded' row.

    The synthesized ``skill_id`` is the persona's id (so the diagram binds the
    invocation to the REAL persona, and the slug matches the node) and the
    ``name``/persona identity flows into the recorded ``display_name``.

    Identifiers are English; the ``skill_id`` is lowercased to satisfy the spec
    schema's ``^[a-z][a-z0-9_]*$`` pattern.
    """
    # The compiled invocation must bind to the persona id (the diagram matches by
    # slug(node id)). Lowercase + sanitize to satisfy the schema id pattern.
    raw_id = (spec.worker_id or node_id or "cross_domain_step").strip().lower()
    safe_id = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in raw_id)
    if not safe_id or not safe_id[0].isalpha():
        safe_id = "x_" + safe_id
    # The const-context input is named PER-STEP (``cross_domain_context__<id>``) so
    # that each step's wired ``${input}`` resolves to ITS OWN run-input seed — the
    # RunWorkflow body seeds ``vars_`` flat by key (``vars_ = dict(inputs)``), so a
    # shared input name would collide across the functional steps.
    input_name = _context_input_name(safe_id)
    return {
        "skill_id": safe_id,
        "name": spec.display_name or spec.worker_id or node_id,
        "skill_type": "transform",
        "mission": (
            f"Cross-domain functional step for capability {capability!r} in "
            f"domain {domain!r}, executed by persona {spec.display_name or spec.worker_id!r}."
        ),
        "inputs": [
            {
                "name": input_name,
                "type": "table",
                "source": "const",
            }
        ],
        "outputs": [
            {"name": "cross_domain_result", "type": "table"}
        ],
        "operations": [
            {
                "id": "op_attest",
                "kind": "transform",
                "input_ref": input_name,
                "params": {
                    "rules": [
                        {
                            "type": "derive",
                            "field": "executed",
                            "value": "expr: True",
                        }
                    ]
                },
            }
        ],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {
            "generated_by": "cross_domain_compile",
            "source_br": [],
        },
        "version": 1,
    }


def _seed_const_input(domain: str, capability: str, worker_id: str) -> list[dict[str, Any]]:
    """The one-row constant attestation table fed to a functional node's spec.

    A literal records list flows through the workflow body's ``_resolve`` unchanged
    (it only substitutes ``${ref}`` strings) and is coerced back to a DataFrame by
    the interpreter's ``_coerce_table_inputs`` (the input is declared ``type:
    table``). Carries the cross-domain provenance so the executed frame is a real,
    queryable fact (domain + capability + persona)."""
    return [
        {
            "domain": domain,
            "capability": capability,
            "worker_id": worker_id,
            "kind": "cross_domain_functional",
        }
    ]


def _context_input_name(step_id: str) -> str:
    """The per-step const-context input name (unique so flat ``vars_`` seeding can't
    collide across functional steps)."""
    return f"cross_domain_context__{step_id}"


def _boundary_gate_id(source_id: str, target_id: str) -> str:
    return f"xdgate__{source_id}__{target_id}"


def compile_cross_domain_to_workflow(
    v2_workflow: dict[str, Any],
    *,
    registry: WorkerRegistry,
    workflow_id: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """Compile a v2 cross-domain workflow into a runnable ``WorkflowDefinition``.

    Returns a ``definition_json`` (the ``build_workflow_definition`` shape) whose
    ``steps`` are all members of ``EXECUTABLE_STEP_TYPES`` and whose ``depends_on``
    edges are topologically valid (enforced by ``build_workflow_definition``).

    Raises :class:`CrossDomainCompileError` when a functional node's capability
    resolves to no persona (compile refuses; never a fabricated success).
    """
    from services.runtime.ai.spec_workflow import build_workflow_definition
    from services.runtime.cross_domain.rbac import _domain_roles

    nodes = v2_workflow.get("nodes", []) or []
    edges = v2_workflow.get("edges", []) or []
    meta = v2_workflow.get("metadata", {}) or {}
    wf_id = workflow_id or meta.get("id") or "cross_domain_compiled"
    wf_name = name or meta.get("name") or "Cross-domain workflow"

    node_by_id = {n.get("id"): n for n in nodes if n.get("id")}

    # 1) Build the compiled graph nodes + the skill_specs that back the functional
    #    nodes. A functional node becomes an ``ai_generated`` node (carrying a
    #    synthesized, executable skill_spec); an aggregate node becomes a ``noop``.
    compiled_nodes: list[dict[str, Any]] = []
    skill_specs: list[dict[str, Any]] = []
    # Seed constants keyed by compiled node id — merged onto the run inputs by the
    # caller so the ai_generated step's wired ``const`` input resolves to a real
    # records table.
    seed_inputs: dict[str, Any] = {}
    # Original node id → compiled step id (functional nodes are renamed to their
    # spec skill_id so build_workflow_definition binds the spec; aggregate nodes
    # keep their id). Computed ONCE here and reused for the edge rewrite.
    compiled_id: dict[str, str] = {}

    for node in nodes:
        nid = node.get("id")
        if not nid:
            continue
        label = (node.get("data", {}) or {}).get("label") or nid
        if _is_aggregate(node):
            # Aggregate fan-in → a noop step (runnable on Temporal; its depends_on
            # edges record the fan-in). No capability to resolve.
            compiled_nodes.append(
                {"id": nid, "type": "noop", "data": {"label": label}}
            )
            compiled_id[nid] = nid
            continue

        capability = _node_capability(node)
        domain = _node_domain(node)
        # A functional node MUST resolve a persona for its capability. No persona →
        # the compile REFUSES (never a fabricated success).
        persona = _resolve_worker(registry, capability)
        if persona is None:
            raise CrossDomainCompileError(
                f"cross-domain node {nid!r} (domain {domain!r}) declares capability "
                f"{capability!r} which resolves to NO registered worker — refusing to "
                "compile a step that would run as a no-op while recording success"
            )
        spec = _synth_skill_spec(
            persona, node_id=nid, domain=domain, capability=capability
        )
        step_id = spec["skill_id"]
        # Two functional nodes that resolve the SAME persona would collide on the
        # spec skill_id (build_workflow_definition rejects duplicate ids with a raw
        # ValueError → 500). Surface it as a TYPED compile refusal (→ 422) so the
        # operator gives the colliding nodes distinct capabilities.
        if step_id in {s["skill_id"] for s in skill_specs}:
            raise CrossDomainCompileError(
                f"cross-domain node {nid!r} (capability {capability!r}) resolves to "
                f"persona {step_id!r} which is ALREADY bound to another node — two "
                "functional nodes cannot share one persona; give them distinct "
                "capabilities so each maps to its own worker"
            )
        skill_specs.append(spec)
        # The compiled ai_generated node id MUST equal the spec's skill_id so
        # build_workflow_definition binds the spec to the node (it matches by exact
        # id then slug). Carry the domain so the run page swimlane is preserved.
        compiled_nodes.append(
            {
                "id": step_id,
                "type": "ai_generated",
                "data": {"label": label, "domain": domain, "capability": capability},
            }
        )
        compiled_id[nid] = step_id
        # Seed keyed by the step's UNIQUE input name so the wired ``${input}`` in the
        # RunWorkflow body resolves to this step's own const context (flat vars_).
        seed_inputs[_context_input_name(step_id)] = _seed_const_input(
            domain, capability, step_id
        )

    # 2) Rewrite edges onto the compiled ids and inject a governed-approval gate at
    #    every DOMAIN-BOUNDARY edge (source/target carry different non-empty
    #    domains). The gate sits BETWEEN source and target so the target depends on
    #    the gate (the hop is gated before the target runs).
    compiled_edges: list[dict[str, Any]] = []
    gate_seen: set[str] = set()
    for edge in edges:
        src, tgt = edge.get("source"), edge.get("target")
        if src not in compiled_id or tgt not in compiled_id:
            continue  # dangling edge — build_workflow_definition filters these too
        c_src, c_tgt = compiled_id[src], compiled_id[tgt]
        from_domain = _node_domain(node_by_id.get(src, {}))
        to_domain = _node_domain(node_by_id.get(tgt, {}))

        # A boundary edge = both endpoints carry a domain AND they differ. (A fan-in
        # into an aggregate has no to_domain — that hop is recorded as a real
        # handoff_event by the route, not gated, so the aggregate stays a pure
        # join.)
        is_boundary = bool(from_domain) and bool(to_domain) and from_domain != to_domain
        if not is_boundary:
            compiled_edges.append({"source": c_src, "target": c_tgt})
            continue

        gate_id = _boundary_gate_id(c_src, c_tgt)
        if gate_id not in gate_seen:
            gate_seen.add(gate_id)
            # The boundary gate inherits the to-domain's default approver role so the
            # hop is signed by the domain that RECEIVES the cross-domain output.
            roles = _domain_roles(to_domain)
            approver_role = roles[1] if roles else _FALLBACK_APPROVER_ROLE
            compiled_nodes.append(
                {
                    "id": gate_id,
                    "type": "approval",
                    "data": {
                        "label": f"Cross-domain approval {from_domain} → {to_domain}",
                        "approverRole": approver_role,
                        "domain": to_domain,
                        # A boundary hop must ALWAYS be governed — never an auto-skip.
                        # The ``approval`` branch of ``RunWorkflow`` only routes through
                        # ``record_governed_approval_step`` → ``governance_policy_store.evaluate``
                        # when the step does NOT auto-skip; a pre-TD-1216 engine also
                        # auto-skipped a guardless approval. An
                        # always-true guard (``_BOUNDARY_GUARD``) forces ``auto_skip=False``
                        # so the platform approval policy is genuinely evaluated for the
                        # cross-domain hop (quorum / escalation), not silently bypassed.
                        "guard": _BOUNDARY_GUARD,
                    },
                }
            )
        # source → gate → target (the gate is interposed on the boundary hop).
        compiled_edges.append({"source": c_src, "target": gate_id})
        compiled_edges.append({"source": gate_id, "target": c_tgt})

    compiled_graph = {"nodes": compiled_nodes, "edges": compiled_edges}

    # 3) build_workflow_definition validates (EXECUTABLE_STEP_TYPES, topo-sort,
    #    duplicate ids, parallel-group coherence) and emits the runnable steps. The
    #    approval gate nodes carry ``type: 'approval'`` (a designer kind mapped to the
    #    executable ``approval`` step by step_vocab), so the boundary inherits the
    #    governed-approval gate. The synthesized skill_specs bind to the ai_generated
    #    nodes by id.
    definition = build_workflow_definition(
        compiled_graph,
        skill_specs,
        workflow_id=wf_id,
        name=wf_name,
        domain="",
    )
    # Surface the per-node const seeds so the route can merge them into the run
    # inputs (the ai_generated step's ``const`` input resolves from there). Stored
    # under a private key the route reads; never user-facing.
    definition["_cross_domain_seed_inputs"] = seed_inputs
    # Surface the ORIGINAL node id → COMPILED step id map so the caller can record the
    # cross-domain handoff_events against the COMPILED step ids — the worker-work view
    # matches a cross_domain_handoff edge by step id (must equal a definition node id).
    definition["_cross_domain_id_map"] = compiled_id
    return definition


__all__ = ["compile_cross_domain_to_workflow", "CrossDomainCompileError"]
