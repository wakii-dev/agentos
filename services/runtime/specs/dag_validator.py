"""Spec-DAG validator (agent-fidelity, activate-time gate).

Type-checks the *data flow* across agents in a team graph BEFORE the graph is
compiled into a runnable ``WorkflowDefinition``. The existing ``validate_graph``
(directive_engine) only checks structural integrity of nodes/edges; this layer
adds the contract the graph alone can't express:

- For every edge ``A -> B``, the *output schema* the producing agent A declares
  must cover what the consuming agent B *requires* on its inputs. When both sides
  declare schemas/types, a missing or mismatched column is a hard error — and we
  attach a concrete remediation: insert a ``mapping`` transform between A and B.
- Orphan edges (an endpoint that is not a graph node) are surfaced as hard
  errors so they can never reach activation as a silent GRAPH_INVALID later.
- Dangling ``input_ref`` across the team: an agent input/operation reference that
  resolves to nothing the team produces.

Design principle — *only assert what is declared* (default). Mock-generated specs
may carry untyped outputs (no per-column ``schema``); by default there is nothing
to type-check and the edge passes (backward-compat, fail-open ONLY where the
contract is genuinely absent — never where a declared contract is violated).

Item B / R-B2 — the optional ``strict_outputs`` flag closes that fail-open: when
ON, an untyped cross-agent contract (a consumer fed by spec-bearing producers that
declare NO per-column schema) becomes a hard ``ERR_UNTYPED_OUTPUT`` error with a
remediation. Default OFF keeps the behaviour byte-identical; an edge whose producer
DID declare a schema is checked the same way in both modes.
"""

from __future__ import annotations

import re
from typing import Any

from .ids import slug_agent_id as _slug  # canonical dual-id slug (fallback-aware)

# Error codes (stable contract for callers/tests). Additive only — never repurpose
# an existing code in a breaking way.
ERR_ORPHAN_EDGE = "ORPHAN_EDGE"
ERR_SCHEMA_MISMATCH = "SCHEMA_MISMATCH"
ERR_DANGLING_INPUT_REF = "DANGLING_INPUT_REF"
#: Item B / R-B2: emitted ONLY under ``strict_outputs=True`` when a consumer has
#: spec-bearing producers but NONE declared a per-column output schema (an untyped
#: cross-agent contract). Off by default → fail-open behaviour byte-identical.
ERR_UNTYPED_OUTPUT = "UNTYPED_OUTPUT"


def _normalize_type(t: Any) -> str | None:
    """Reduce a declared type to a comparable base form.

    ``decimal(18,2)`` ↔ ``decimal``, ``file[]`` ↔ ``file``, ``string`` ↔
    ``string``. Returns None for an empty/undeclared type (nothing to compare).
    """
    if not t or not isinstance(t, str):
        return None
    base = t.strip().lower()
    base = re.sub(r"\(.*\)$", "", base)      # strip precision: decimal(18,2) -> decimal
    base = re.sub(r"\[\]$", "", base)        # strip list marker: file[] -> file
    base = base.strip()
    return base or None


def _types_compatible(produced: str | None, required: str | None) -> bool:
    """Two declared types are compatible when their base forms match.

    Undeclared on either side → compatible (nothing to assert). ``string`` is a
    universal sink (any value renders to text), mirroring how the interpreter
    coerces; otherwise base forms must be equal.
    """
    if produced is None or required is None:
        return True
    if required == "string":
        return True
    return produced == required


def _output_columns(spec: dict) -> tuple[dict[str, str | None], bool]:
    """Flatten an agent's declared output columns → ({column: base_type}, has_schema).

    An output with a per-column ``schema`` contributes each of its columns and
    marks the producer as declaring an *explicit* column contract; an output
    without a schema contributes only its own ``name`` (typed by the output's
    declared ``type``) so a downstream input matching that name still type-checks,
    but does NOT, on its own, assert a closed column set.

    ``has_schema`` is True iff at least one output declared a per-column schema.
    When False, the producer hasn't promised a complete column set, so a consumer
    input that isn't matched is NOT a hard error (no contract to violate) — only a
    declared type *mismatch* on a name that IS produced remains checkable.
    """
    cols: dict[str, str | None] = {}
    has_schema = False
    for out in spec.get("outputs", []) or []:
        if not isinstance(out, dict):
            continue
        schema = out.get("schema")
        if isinstance(schema, dict) and schema:
            has_schema = True
            for col, col_type in schema.items():
                cols[col] = _normalize_type(col_type)
        else:
            name = out.get("name")
            if name:
                cols.setdefault(name, _normalize_type(out.get("type")))
    return cols, has_schema


def _is_dynamic_schema_producer(spec: dict) -> bool:
    """A producer whose output COLUMNS are unknowable at BUILD time — a fetch from an
    external source (browser recording / live / api) or a user upload. A static
    per-column output schema is impossible by construction for such a node, so
    ``strict_outputs`` must EXEMPT it: its missing schema is inherent, NOT the fail-open
    gap a schema could close. The strict contract still binds deterministic producers
    (transforms), whose output columns ARE derivable from their inputs + op.
    """
    if not isinstance(spec, dict):
        return False
    if spec.get("archetype") in ("fetch", "form_upload"):
        return True
    for op in spec.get("operations") or []:
        if isinstance(op, dict) and op.get("kind") == "fetch":
            return True
    return False


def _dynamic_schema_nodes(
    node_ids: set, edges: list, index: dict[str, dict]
) -> set:
    """Node ids whose output columns are unknowable at BUILD time → EXEMPT from
    ``strict_outputs``. Dynamism propagates downstream: a node is dynamic if it is an
    intrinsic dynamic source (fetch/upload), OR it declares no explicit per-column output
    schema AND at least one of its graph producers is dynamic. The propagation stops at
    any node that PINS a schema (an explicit column contract re-establishes a knowable
    set). Fixpoint over the DAG so a filter→report chain fed by a portal fetch is exempt
    end-to-end, while a deterministic, declared-schema producer still binds the contract.
    """
    producers_of: dict[str, list] = {}
    for e in edges:
        if isinstance(e, dict) and e.get("source") and e.get("target"):
            producers_of.setdefault(e["target"], []).append(e["source"])
    specs_by_node = {nid: _spec_for_node(nid, index) for nid in node_ids}
    dynamic = {
        nid for nid, spec in specs_by_node.items()
        if spec is not None and _is_dynamic_schema_producer(spec)
    }
    changed = True
    while changed:
        changed = False
        for nid in node_ids:
            if nid in dynamic:
                continue
            spec = specs_by_node.get(nid)
            if spec is None:
                continue
            _, has_schema = _output_columns(spec)
            if has_schema:
                continue  # an explicit schema pins the column set → no longer dynamic
            if any(p in dynamic for p in producers_of.get(nid, [])):
                dynamic.add(nid)
                changed = True
    return dynamic


def _required_inputs(spec: dict) -> dict[str, str | None]:
    """Flatten what an agent *requires* on its inputs → {name: base_type}.

    Inputs whose ``source`` is ``user`` (or ``upload``/``recording``/``live``)
    come from the run, not from an upstream agent, so they are NOT required to be
    produced by a predecessor. Only inputs sourced from the pipeline are checked.
    """
    reqs: dict[str, str | None] = {}
    external_sources = {"user", "upload", "recording", "live", "api"}
    for inp in spec.get("inputs", []) or []:
        if not isinstance(inp, dict):
            continue
        name = inp.get("name")
        if not name:
            continue
        if (inp.get("source") or "").lower() in external_sources:
            continue
        reqs[name] = _normalize_type(inp.get("type"))
    return reqs


def _spec_index(agent_specs: list[dict]) -> dict[str, dict]:
    """Index specs by exact agent_id AND slug, so node ids bind either way."""
    index: dict[str, dict] = {}
    for spec in agent_specs or []:
        aid = spec.get("agent_id")
        if not aid:
            continue
        index.setdefault(aid, spec)
        index.setdefault(_slug(aid), spec)
    return index


def _spec_for_node(node_id: str, index: dict[str, dict]) -> dict | None:
    return index.get(node_id) or index.get(_slug(node_id))


def validate_spec_dag(
    graph: dict,
    agent_specs: list[dict] | None,
    *,
    strict_outputs: bool = False,
) -> dict[str, Any]:
    """Type-check the data flow of a team graph against its agent specs.

    Args:
        graph: ``{"nodes": [{"id", "data"...}], "edges": [{"source","target"}]}``.
        agent_specs: validated agent_spec dicts (may be empty/None).
        strict_outputs: when True (Item B / R-B2), a consumer whose spec-bearing
            producers declare NO per-column output schema is a hard
            ``ERR_UNTYPED_OUTPUT`` error (an untyped cross-agent contract). When
            False (DEFAULT) the behaviour is byte-identical to before — such an
            edge fails-open (no contract to assert). The flag NEVER affects an edge
            whose producer DID declare a schema; those are checked identically in
            both modes.

    Returns a structured result::

        {
          "ok": bool,
          "errors": [{"code": str, "detail": str}, ...],
          "suggestions": [str, ...],
        }

    Backward-compat: with no agent_specs there is no declared data-flow contract
    to check, so the result is a clean no-op (``ok=True``).
    """
    errors: list[dict[str, str]] = []
    suggestions: list[str] = []

    specs = [s for s in (agent_specs or []) if isinstance(s, dict)]
    if not specs:
        return {"ok": True, "errors": [], "suggestions": []}

    nodes = graph.get("nodes", []) or []
    edges = graph.get("edges", []) or []
    node_ids = {n.get("id") for n in nodes if isinstance(n, dict) and n.get("id")}
    index = _spec_index(specs)
    # Nodes whose output columns are unknowable at build (a portal/upload source + every
    # schema-less transform transitively downstream of one) — exempt from strict_outputs.
    dynamic_nodes = _dynamic_schema_nodes(node_ids, edges, index)

    # 1. Orphan edges — an endpoint that is not a node. (validate_graph also
    # checks this structurally; we re-assert so the spec-DAG result is
    # self-contained and the activate caller can rely on a single verdict.)
    for e in edges:
        if not isinstance(e, dict):
            errors.append({"code": ERR_ORPHAN_EDGE, "detail": "edge is not an object"})
            continue
        src, tgt = e.get("source"), e.get("target")
        if not src or src not in node_ids:
            errors.append({
                "code": ERR_ORPHAN_EDGE,
                "detail": f"edge source {src!r} is not a graph node",
            })
        if not tgt or tgt not in node_ids:
            errors.append({
                "code": ERR_ORPHAN_EDGE,
                "detail": f"edge target {tgt!r} is not a graph node",
            })

    # 2. Schema/type compatibility per consumer, aggregating ALL its producers.
    #
    # A consumer with fan-in (multiple incoming edges) may legitimately source
    # different required columns from different predecessors — column ``txn_id``
    # from A1 and ``amount`` from A2. Checking each edge in isolation would
    # false-fail every producer that doesn't single-handedly satisfy the whole
    # consumer. So we collect, per consumer, the UNION of columns offered by all
    # of its (spec-bearing) producers, then assert each required input once
    # against that union. A required input is satisfied if SOME producer offers a
    # type-compatible column; a missing column is a hard error only when at least
    # one producer declared an explicit per-column schema (a closed contract).
    #
    # incoming[tgt] = list of producer node ids feeding tgt
    incoming: dict[str, list[str]] = {}
    for e in edges:
        if not isinstance(e, dict):
            continue
        src, tgt = e.get("source"), e.get("target")
        if not src or not tgt or src not in node_ids or tgt not in node_ids:
            continue  # orphan already reported; don't double-fault
        incoming.setdefault(tgt, []).append(src)

    for tgt, producers in incoming.items():
        consumer = _spec_for_node(tgt, index)
        if consumer is None:
            # A node without a spec is a noop in build_workflow_definition — no
            # declared contract on the consuming side, so nothing to type-check.
            continue
        required = _required_inputs(consumer)
        if not required:
            continue  # consumer declares no pipeline-sourced inputs

        # Aggregate producers: union of {column -> set of offered base types}, and
        # whether ANY producer declared an explicit per-column schema.
        offered: dict[str, set[str | None]] = {}
        any_producer_has_schema = False
        producer_nodes: list[str] = []
        # Producers that COULD declare a per-column schema (deterministic transforms) —
        # a dynamic-schema producer (fetch/upload) is exempt, so an edge fed ONLY by
        # such producers is not a strict-mode fail-open gap (its schema is unknowable
        # at build, not merely undeclared).
        enforceable_producer_nodes: list[str] = []
        seen_producers: set[str] = set()
        for src in producers:
            if src in seen_producers:
                continue  # duplicate edge A->B — aggregate each producer once
            seen_producers.add(src)
            producer = _spec_for_node(src, index)
            if producer is None:
                continue  # spec-less producer — no declared contract on this edge
            producer_nodes.append(src)
            if src not in dynamic_nodes:
                enforceable_producer_nodes.append(src)
            cols, has_schema = _output_columns(producer)
            any_producer_has_schema = any_producer_has_schema or has_schema
            for col, col_type in cols.items():
                offered.setdefault(col, set()).add(col_type)

        # Item B / R-B2: strict mode. A consumer that requires pipeline inputs and
        # HAS spec-bearing producers, none of which declared a per-column output
        # schema, is an untyped cross-agent contract — the fail-open gap. Surface it
        # ONCE per consumer (not per required input) as a hard error with a concrete
        # remediation. Default-off → this branch is skipped → behaviour unchanged.
        if strict_outputs and enforceable_producer_nodes and not any_producer_has_schema:
            strict_label = (
                f"{enforceable_producer_nodes[0]!r}->{tgt!r}" if len(enforceable_producer_nodes) == 1
                else f"({', '.join(repr(p) for p in enforceable_producer_nodes)})->{tgt!r}"
            )
            errors.append({
                "code": ERR_UNTYPED_OUTPUT,
                "detail": (
                    f"edge {strict_label}: producer(s) declare no per-column output "
                    f"schema, so the data contract for consumer {tgt!r} "
                    f"(requires {sorted(required)}) cannot be enforced "
                    f"(strict_outputs is ON)"
                ),
            })
            suggestions.append(
                f"declare an 'outputs[].schema' (column -> type) on "
                f"{', '.join(repr(p) for p in producer_nodes)} so the contract feeding "
                f"{tgt!r} is type-checked; or set strict_output_schema=False to allow "
                f"untyped producers"
            )
            continue  # untyped contract reported; per-column checks need a schema

        if not offered:
            continue  # no declared contract from any producer

        edge_label = (
            f"{producer_nodes[0]!r}->{tgt!r}" if len(producer_nodes) == 1
            else f"({', '.join(repr(p) for p in producer_nodes)})->{tgt!r}"
        )
        for req_name, req_type in required.items():
            if req_name not in offered:
                # Missing across ALL producers: a hard error only when at least
                # one producer declared an explicit per-column schema (closed
                # contract). Without one, no producer promised a complete column
                # set, so an unmatched consumer input can't be faulted.
                if not any_producer_has_schema:
                    continue
                errors.append({
                    "code": ERR_SCHEMA_MISMATCH,
                    "detail": (
                        f"edge {edge_label}: consumer requires input "
                        f"{req_name!r} but no producer output schema provides it "
                        f"(has: {sorted(offered)})"
                    ),
                })
                suggestions.append(
                    f"insert a 'mapping' transform feeding {tgt!r} "
                    f"to map a producer column onto {req_name!r}"
                )
                continue
            offered_types = offered[req_name]
            # Satisfied if SOME producer offers a type-compatible column.
            if any(_types_compatible(pt, req_type) for pt in offered_types):
                continue
            shown = sorted(t for t in offered_types if t is not None)
            errors.append({
                "code": ERR_SCHEMA_MISMATCH,
                "detail": (
                    f"edge {edge_label}: input {req_name!r} type "
                    f"mismatch — producer={shown!r} consumer={req_type!r}"
                ),
            })
            suggestions.append(
                f"insert a 'mapping' transform feeding {tgt!r} "
                f"to cast {req_name!r} to {req_type!r}"
            )

    # 3. Dangling input_ref across the team. An operation's input_ref must
    # resolve to: one of the agent's own inputs, one of its own operation ids, an
    # '<op_id>.output' form, or a column/output produced upstream within the
    # same agent. A ref that resolves to nothing produced anywhere is dangling.
    for spec in specs:
        own_inputs = {i.get("name") for i in (spec.get("inputs") or []) if isinstance(i, dict) and i.get("name")}
        own_op_ids = {o.get("id") for o in (spec.get("operations") or []) if isinstance(o, dict) and o.get("id")}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            refs: list[str] = []
            ir = op.get("input_ref")
            if ir:
                # input_ref may be a single ref OR a list of refs (a multi-source
                # merge concatenates several declared inputs). Flatten so each ref
                # is checked individually — a bare list is unhashable and would
                # crash the `base in own_inputs` membership test below.
                refs.extend(ir if isinstance(ir, list) else [ir])
            params = op.get("params") or {}
            for key in ("left_ref", "right_ref"):
                v = params.get(key)
                if v:
                    refs.append(v)
            for ref in refs:
                base = ref.split(".", 1)[0] if isinstance(ref, str) else ref
                if base in own_inputs or base in own_op_ids:
                    continue
                errors.append({
                    "code": ERR_DANGLING_INPUT_REF,
                    "detail": (
                        f"agent {spec.get('agent_id')!r} operation "
                        f"{op.get('id')!r} input_ref {ref!r} resolves to nothing "
                        f"the team produces"
                    ),
                })

    return {"ok": not errors, "errors": errors, "suggestions": suggestions}


__all__ = [
    "validate_spec_dag",
    "ERR_ORPHAN_EDGE",
    "ERR_SCHEMA_MISMATCH",
    "ERR_DANGLING_INPUT_REF",
    "ERR_UNTYPED_OUTPUT",
]
