"""Deterministic intake → WorkflowDefinition builder (Phase 4, R-01 / R-04).

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-01 deterministic
builder, R-04 validate gate, R-09 IntakeSpec persisted SoT).

The CORE INVARIANT (R-01) is that the LLM never *composes* the flow. The extractor
fills a fixed ``IntakeSchema`` and the mapper proposes element→primitive mappings;
THIS module turns the user-CONFIRMED ``MappedProposal`` + the source ``IntakeSchema``
into the graph + agent_specs DETERMINISTICALLY — no LLM, no network, no randomness.
Same (intake, mapped) ⇒ byte-identical ``WorkflowDefinition`` (back-compat /
determinism, asserted by the test).

What it builds (R-02 source/transform primitives — see the per-factory docstrings in
``_intake_build_parts`` for the op-level detail):

* a PORTAL input source → a ``fetch`` agent replaying a browser recording (pending
  ``rec_pending_<agent>`` sentinel until taught) + a DECLARED login session.
* a FILE / FOLDER input source → a run-level user UPLOAD bound to a WIRED ingest agent
  (R-02 option b — its output ``${ref}``'d downstream), NEVER a standalone/orphan node.
* the TRANSFORM chain → one transform agent per buildable verb (``join``/``merge`` →
  ``merge``, ``group`` → ``aggregate``, ``derive`` → ``derive_column``, ``filter`` →
  ``transform``, ``reconcile`` → ``reconcile``, ``pivot`` → ``pivot``), edges wired by
  ``${ref}`` data dependency. The report consumes the TERMINAL (last) transform's output.
* the OUTPUT deliverable(s) → ONE ``report`` agent PER declared output, each consuming the
  terminal transform output (a fan-out) and writing a DISTINCT filename. A single output
  keeps the historic ``report_output`` ids (back-compat); N outputs become
  ``report_output_<i>`` (e.g. ALEPAY's 7 deliverable files).

What it REFUSES (map-or-refuse, R-07 — never a fake op): a GENUINELY UNBUILT op (a verb
the registry has no op for) confirmed in ``mapped[]`` returns a clear issue (the second,
fail-closed gate after the mapper). ``derive``/``pivot`` ARE built, so they do not refuse.

The build delegates to ``spec_workflow.build_workflow_definition`` (the SoT graph →
WorkflowDefinition builder), which runs ``contract_validate`` internally and raises
``ValueError`` (GRAPH_INVALID) on any build-hard issue. THIS module CATCHES that and
returns ``{ok: False, issues:[…]}`` — it NEVER crashes the caller (R-04 fail-closed
gate, not a 500).

"""
from __future__ import annotations
import logging
from typing import Any

from ._intake_build_parts import (
    build_api_agent,
    build_portal_agent,
    build_report_agents,
    build_transform_agent,
    confirmed_refs,
    slugify,
)
from ._contract_dead_end import dead_end_issues
from ._intake_build_checks import build_checks_stage
from ._intake_build_messages import _friendly_spec_issue, _humanize_build_failure  # noqa: F401
from .intake_schema import (
    TRANSFORM_OP_TO_PRIMITIVE,
    is_buildable_transform,
    multi_source_join_issue,
)
from ._intake_document_build import omit_redundant_document_steps
from ._intake_retention import append_retention_nodes
from .spec_workflow import build_workflow_definition
from .work_chain import attach_op_source_br, intake_transforms_to_chain

# teams-wizard-coherence P6a — personal display-name post-pass (the ONE naming SoT) + its
# node-label sync companion (shared with the classic composer; pure, leaf imports).
from ._agent_factory import apply_names_to_nodes
from .persona_registry import assign_team_display_names

logger = logging.getLogger("agentops.runtime.intake_builder")

# The deterministic agent/op/node FACTORIES live in the private companion
# ``_intake_build_parts.py`` (split out to keep this public module under the 500-LOC
# code guardrail). This module owns the ORCHESTRATION + the public API.

# Source-name resolution + input-ref wiring helpers live in the private companion
# ``_intake_build_wiring.py`` (split out to keep this module under the 500-LOC guardrail).
from ._intake_build_wiring import (  # noqa: E402,F401  (late import after module docstring/comments; re-used by build_from_mapped below)
    _FIRST_TRANSFORM_SOURCE_CAPACITY,
    _multi_input_refs,
    _norm_name,
    _register_source_name,
    _resolve_source_name_refs,
    advance_source_lineage,
    infer_source_ref,
    init_source_lineage,
    normalize_transform_refs,
    output_branch_tap_steps,
    resolve_output_ref,
)

# Resolvable-input model (spec intake-resolvable-inputs): the DRAFT + typed ``unresolved``
# entries a RESOLVABLE gap emits INSTEAD of a hard refuse. The reusable model + builders live
# in the private companion so this module's additions stay minimal (500-LOC guardrail).
from ._intake_resolvable import (  # noqa: E402
    incomplete_union_unresolved,
    join_inputs_unresolved,
    source_choice_unresolved,
)
# Workbook sheet binding (spec excel-multi-sheet-selection): sampled-sheet inventory per source
# name (``source_sheets``) → bound sheet(s) on the producer, or a sheet_choice resolvable.
from ._intake_sheet_binding import (  # noqa: E402
    apply_portal_sheets,
    bind_source_sheets,
    build_ingest_producers,
    sheet_display_names,
)


# ── Public API ───────────────────────────────────────────────────────────────────


def build_from_mapped(
    intake: dict[str, Any],
    mapped: dict[str, Any],
    *,
    tenant_id: str,
    name: str,
    source_columns: dict[str, list[str]] | None = None,
    analysis: dict[str, Any] | None = None,
    source_sheets: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Deterministically build a runnable ``WorkflowDefinition`` from a CONFIRMED
    ``MappedProposal`` + its source ``IntakeSchema`` (R-01 builder, R-04 gate). NO LLM —
    same ``(intake, mapped)`` ⇒ byte-identical definition.

    Args:
        intake: the (schema-valid) ``IntakeSchema`` dict — ``intake_schema.example()``.
        mapped: the ``MappedProposal`` dict (``map_intake(...).as_dict()``) as confirmed/
            edited by the user. Only ``mapped[]`` entries with ``unknown == False`` are
            built; ``unmapped[]`` seeds are skipped (Phase 6).
        tenant_id: the owning tenant (tenant-scoped artifact, R-09). Required.
        name: the workflow display name. Required.
        analysis: session ``analysis`` (Intent SoT); when given, each op inherits ``source_br``.
    Returns a dict — ALWAYS (never raises for a build/contract failure):
        * ``{"ok": True, "definition": <WorkflowDefinition>, "unresolved": [...]}`` —
          contract-valid + runnable. ``unresolved`` is a list of typed FLAT dicts for any
          RESOLVABLE gap DEGRADED to a draft (spec intake-resolvable-inputs): a
          ``source_choice`` (ambiguous branch step) or ``op_param`` (incomplete union). EMPTY
          when nothing was ambiguous — a clean intake builds a BYTE-IDENTICAL definition.
        * ``{"ok": False, "issues": [<str>, …], "unresolved": [...]}`` — a clear refusal
          (UNBUILT op, multi-source with NO buildable fan-in, GRAPH_INVALID — NOT a crash,
          R-04). ``unresolved`` carries any resolvable gaps found before the refusal.

    ``ValueError`` from ``tenant_id`` / ``name`` misuse is the ONLY raise (a caller bug);
    a structurally-bad intake/mapped returns issues.
    """
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("tenant_id is required (tenant-scoped intake artifact, R-09)")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name is required for the built workflow")
    if not isinstance(intake, dict):
        return {"ok": False, "issues": ["intake must be an IntakeSchema dict"], "unresolved": []}
    if not isinstance(mapped, dict):
        return {"ok": False, "issues": ["mapped must be a MappedProposal dict"], "unresolved": []}

    sources = intake.get("sources") if isinstance(intake.get("sources"), list) else []
    transforms = intake.get("transforms") if isinstance(intake.get("transforms"), list) else []
    outputs = intake.get("output") if isinstance(intake.get("output"), list) else []
    transforms, outputs = omit_redundant_document_steps(sources, transforms, outputs)
    mapped_rows = mapped.get("mapped") if isinstance(mapped.get("mapped"), list) else []
    mapped_refs = {str(m.get("element_ref")) for m in mapped_rows if isinstance(m, dict)}
    confirmed = confirmed_refs(mapped_rows)

    agent_specs: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    issues: list[str] = []
    # Typed RESOLVABLE gaps degraded to a DRAFT (spec intake-resolvable-inputs): source_choice
    # (ambiguous branch step) + op_param (incomplete union). Emitted in intake order.
    unresolved: list[dict[str, Any]] = []

    # ── Pass 1: INPUT sources → producer NODES. portal → a fetch agent (recording
    #    replay + declared session); file/folder → a WIRED ingest agent (R-02 option b).
    #    Output-role sources are deliverables (the report agent). The FIRST transform
    #    fans in from ALL ``source_producers`` so a ≥2-input consumer has ≥2 producers and
    #    spec_workflow._wire_inputs's sole-dep name-divergence heuristic never mis-fires.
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
            continue  # a produced deliverable, not an input — see report agent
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
            spec, node, _session = build_portal_agent(i, src)
            apply_portal_sheets(spec, binding.sheets)
            producers = [(spec, node)]
        elif kind in ("file", "folder"):
            producers = build_ingest_producers(i, src, binding.sheets)
        elif kind == "api":
            # API source → a fetch agent (source="api"); url/auth configured post-build via
            # the fetch-config route, run-time data threaded by resolve_api_fetch_data.
            spec, node = build_api_agent(i, src)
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
            agent_specs.append(spec)
            nodes.append(node)
        for (node, out), display in zip(produced, sheet_display_names(src, binding.sheets, len(produced))):
            out_name = out["name"]
            source_producers.append((out_name, node["id"]))
            input_types[out_name] = str(out.get("type") or "table")
            _register_source_name(source_name_to_output, display, node["id"], out_name)
            # Candidate for a source_choice unresolved's ``options`` (intake source order).
            source_display_names.append(str(display or out_name))

    producer_refs = [ref for ref, _ in source_producers]
    source_node_ids = [nid for _, nid in source_producers]

    # ── Pass 2: TRANSFORM chain → one agent per CONFIRMED buildable verb, in intake
    #    order. The FIRST transform consumes the source producer_refs; each later one
    #    consumes the prior transform's single output (linear, topologically coherent).
    #    An UNBUILT confirmed verb refuses (no fake op, R-07).
    prev_output: str | None = None
    prev_node_id: str | None = None
    # B2: join_inputs DRAFT prefers an unconsumed producer for its placeholder second input,
    # avoiding an orphaned source that the contract gate would reject.
    consumed_refs: set[str] = set()
    last_transform_node: str | None = None
    last_transform_output: str | None = None  # the TERMINAL transform's output ref
    # Chain-wiring invariant accounting: every CONFIRMED buildable transform must end up a
    # real wired step (none silently dropped); counts asserted equal in Pass 3.
    confirmed_buildable_transforms = 0
    wired_transforms = 0
    # output → producer; multi-input ops wire every referenced producer rather than a linear prev.
    output_to_node: dict[str, str] = {out: nid for out, nid in source_producers}
    # "Tn" → produced output, populated while transforms wire; source names use the alias map.
    step_output: dict[str, str] = {}
    # Per-source lineage (spec intake-source-ref-lineage): lets a SOURCE/step ref resolve to
    # that source's CURRENT branch head so prior custom steps flow into a later join/reconcile.
    source_head, output_lineage, forked_sources = init_source_lineage(source_producers)
    retention_output, retention_node = append_retention_nodes(
        retentions=intake.get("retentions") or [], confirmed=confirmed, sources=sources, analysis=analysis,
        legacy_step_refs={f"T{i + 1}" for i, item in enumerate(transforms) if isinstance(item, dict)},
        terminal_output=source_producers[0][0] if len(source_producers) == 1 else None,
        terminal_node=source_producers[0][1] if len(source_producers) == 1 else None,
        nodes=nodes, edges=edges, input_types=input_types, output_to_node=output_to_node,
        step_output=step_output, source_name_to_output=source_name_to_output,
        issues=issues, source_columns=source_columns,
    )
    if retention_output and retention_node:
        prev_output, prev_node_id = retention_output, retention_node
    # P2a (teams-wizard-coherence Q1/Q4): drive Pass 2 off the CANONICAL op-chain — order +
    # per-op provenance.intake_idx == position in transforms[], so loop key ``i`` is identical
    # to the prior ``enumerate(transforms)`` index; the only delta is the additive provenance.
    op_chain = intake_transforms_to_chain(transforms)
    # Output-branch SIDE-TAP set (intake-dag-wiring): step-ids an OUTPUT reads DIRECTLY via
    # from_ref that are NOT the backbone terminal — each wires WITHOUT advancing the backbone
    # (a QC/side filter must not chain into + empty the main chain). The loop ANDs each with
    # ``explicit_refs is None`` (an explicit ref → not a tap).
    side_tap_steps = output_branch_tap_steps(outputs, transforms, confirmed)
    # DEGRADE-not-dead-end gate (spec intake-resolvable-inputs R-1): the capacity guard below
    # degrades an ambiguous single-input branch step to a source_choice DRAFT only when a
    # buildable fan-in exists downstream; with NO fan-in it REFUSES (fail-loud, silent drop).
    # ``multi_source_join_issue`` = SoT for "≥2 producers + no fan-in" (str ⇒ refuse, None ⇒ ok).
    multi_join_refusal = multi_source_join_issue(intake, mapped)
    for canonical_op in op_chain.ops:
        i = int(canonical_op.provenance.get("intake_idx", -1))
        if not (0 <= i < len(transforms)) or not isinstance(transforms[i], dict):
            continue  # defensive: the chain only emits in-range dict transforms
        tr = transforms[i]
        ref = f"transforms[{i}]"
        if ref not in confirmed:
            if ref not in mapped_refs:  # never mapped at all (e.g. added by an edit) → say so
                issues.append(f"Bước T{i + 1} ({tr.get('description') or tr.get('op')}) chưa được "
                              f"ánh xạ nên chưa đưa được vào luồng — hãy phân tích lại hoặc xác nhận bước này.")
            continue
        verb = canonical_op.verb
        if not is_buildable_transform(verb):
            # A confirmed-but-unbuilt verb → refuse with a clear issue. (derive/pivot
            # are buildable now; this fires only for a verb with no registered op.)
            issues.append(
                f"Phép biến đổi '{verb}' ({ref}) chưa được xây dựng — "
                f"không thể dựng op giả. Hãy gửi yêu cầu bổ sung năng lực (map-or-refuse)."
            )
            continue
        # CONFIRMED + buildable → it MUST become a wired step below (or the build refuses
        # with an issue); a silent skip would drop it + leave the report on a stale upstream.
        confirmed_buildable_transforms += 1

        params = dict(canonical_op.params)  # canonical op params, carried through verbatim
        # Issue-1 root fix: a reconcile's left/right may NAME a source by display-name
        # ("BI FPTShop") — rewrite those to the source's produced output ref BEFORE wiring
        # so the build resolves them instead of failing "does not resolve to an input …".
        params = _resolve_source_name_refs(verb, params, source_name_to_output)
        # intake-dag-wiring R-1/R-4: translate this transform's TOP-LEVEL refs
        # (from_ref/left_ref/right_ref naming a source or a prior step "Tn") into the params
        # keys the wiring reads, resolving each to a produced output ref. An UNRESOLVABLE ref
        # is a clear refusal (never a silent fall-back to linear-prior wiring the wrong data).
        params, ref_issue = normalize_transform_refs(
            tr, params, step_output, source_name_to_output,
            source_head, forked_sources, output_lineage)
        if ref_issue is not None:
            issues.append(ref_issue)
            continue
        # A reconcile whose left/right reference KNOWN prior outputs wires from those two
        # specific producers; otherwise the linear default (first→sources, later→prior).
        explicit_refs = _multi_input_refs(verb, params, output_to_node)
        # Side-branch TAP: this step is read DIRECTLY by an OUTPUT (its step-id is in the
        # precomputed side_tap_steps — output-referenced + non-terminal) AND it has no explicit
        # ref of its own → it must emit its side output but NOT advance the linear backbone (else
        # the NEXT transform would consume this side/QC branch instead of the main upstream, the
        # revenue-chain-emptied-by-a-QC-filter defect). An explicit-ref transform keeps its path.
        is_side_tap = explicit_refs is None and f"T{i + 1}" in side_tap_steps
        # Set below when the capacity guard degrades an ambiguous branch step to a DRAFT
        # (wired to the first source as a placeholder) — like a tap, it does NOT advance
        # the backbone, so a LATER ambiguous branch step also degrades (not chains off it).
        is_source_choice_draft = False
        if explicit_refs is not None:
            inrefs = explicit_refs
            wire_from = [output_to_node[r] for r in explicit_refs]
        elif prev_output is None:
            inrefs = list(producer_refs)  # first / ambiguous branch transform reads the sources
            wire_from = list(source_node_ids)
            # R-07 honesty guard: a first transform handed MORE confirmed sources than
            # its op can consume (filter/group read 1 table; reconcile reads 2) would
            # SILENTLY ignore the extras at run — refuse with a clear issue instead.
            capacity = _FIRST_TRANSFORM_SOURCE_CAPACITY.get(TRANSFORM_OP_TO_PRIMITIVE.get(verb) or "", 1)
            if capacity is not None and len(inrefs) > capacity:
                if multi_join_refusal is None:
                    # RESOLVABLE ambiguity — a buildable fan-in exists downstream, so this is
                    # a branch step reading ONE of the sources. R-3 (deterministic inference):
                    # FIRST try to infer which source it reads from its referenced columns
                    # matching EXACTLY ONE known source header (source_columns). A unique match
                    # → wire to THAT source + NO unresolved (auto-resolved, no manual pick).
                    # Ambiguous / header-unknown (e.g. a portal source not sampled at build) →
                    # DEGRADE (R-1): source_choice unresolved + DRAFT wired to the FIRST source
                    # placeholder (user picks; activation blocked until unresolved==0, R-5).
                    inferred_ref: str | None = None
                    if source_columns:
                        from .intake_column_check import referenced_columns
                        try:
                            _refcols = referenced_columns(tr)
                        except Exception:  # noqa: BLE001 - a malformed op infers nothing
                            _refcols = set()
                        inferred_name = infer_source_ref(_refcols, source_columns)
                        if inferred_name:
                            cand = (
                                source_name_to_output.get(inferred_name)
                                or source_name_to_output.get(_norm_name(inferred_name))
                            )
                            if cand and cand in output_to_node:
                                inferred_ref = cand
                    if inferred_ref is not None:
                        inrefs = [inferred_ref]
                        wire_from = [output_to_node[inferred_ref]]
                        is_source_choice_draft = True  # a branch head — do not advance backbone
                    else:
                        # NOT a backbone step (see is_source_choice_draft in the advance guard
                        # below) so a later ambiguous branch also degrades.
                        unresolved.append(
                            source_choice_unresolved(i, verb, source_display_names)
                        )
                        inrefs = [producer_refs[0]]
                        wire_from = source_node_ids[:1]
                        is_source_choice_draft = True
                else:
                    # NO buildable fan-in → handing all sources to a single-input op would
                    # SILENTLY drop the extras at run (R-07 honesty breach) → REFUSE (fail-loud;
                    # multi-source with no fan-in is a genuine dead-end, not a resolvable input).
                    unused = ", ".join(f"'{r}'" for r in inrefs[capacity:])
                    issues.append(
                        f"Bước '{verb}' ({ref}) chỉ dùng được {capacity} nguồn đầu vào "
                        f"nhưng có {len(inrefs)} nguồn đã xác nhận — dữ liệu {unused} sẽ "
                        f"không được dùng. Hãy thêm bước gộp (join/merge) trước bước này, "
                        f"hoặc bỏ nguồn không cần."
                    )
                    continue
        else:
            # B2 (spec intake-branch-wiring-trial-gate R-2): a MID-CHAIN 2-input op
            # (join/reconcile) whose left_ref/right_ref did NOT resolve would SILENTLY
            # linear-wire to ONE input (prev), dropping its second table (the reported
            # silent join mis-wire). Signal a 2-input op by its join signature (left_on/
            # right_on, or an explicit reconcile). When ≥1 OTHER producer exists, DEGRADE
            # to a join_inputs DRAFT — wire prev + one placeholder producer + emit the
            # unresolved marker so the trial/activate gate blocks and the user names the two
            # branches — instead of the silent single-input mis-wire. The draft ADVANCES the
            # backbone (unlike a source_choice branch placeholder) because a join's output IS
            # consumed downstream. Clean intakes never reach here (their refs resolve →
            # explicit_refs set) so this is additive, no regression (R-6).
            is_two_input = (
                verb == "reconcile"
                or bool(params.get("left_on")) or bool(params.get("right_on"))
                or (verb in ("join", "merge") and params.get("mode") == "join")
            )
            # Prefer an UNCONSUMED producer for the placeholder 2nd input (deterministic —
            # output_to_node is insertion-ordered); fall back to any other producer.
            other_ref = next(
                (r for r in output_to_node if r != prev_output and r not in consumed_refs),
                None,
            ) or next((r for r in output_to_node if r != prev_output), None)
            if is_two_input and other_ref is not None:
                inrefs = [prev_output, other_ref]
                wire_from = [output_to_node[r] for r in inrefs if r in output_to_node]
                unresolved.append(join_inputs_unresolved(
                    i, verb, list(source_display_names) + list(step_output.keys())
                ))
            else:
                inrefs = [prev_output]        # later transforms consume the prior output
                wire_from = [prev_node_id] if prev_node_id else []
        consumed_refs.update(r for r in inrefs if isinstance(r, str))
        spec, node, issue = build_transform_agent(
            i, verb, params, canonical_op.description,
            input_refs=inrefs, upstream_input_types=input_types,
        )
        if issue is not None:
            issues.append(issue)
            continue
        agent_specs.append(spec)
        nodes.append(node)
        # T-2: an incomplete-but-buildable union (mode=union with an EMPTY union_columns —
        # the bare {"mode":"union"} the extractor emits) is KEPT as a DRAFT node (the schema
        # requires the key present, not non-empty; merge.py runs it once filled) + flagged as
        # an op_param unresolved. Detected additively by inspecting the BUILT op — no change
        # to the union param-passing in _intake_build_transforms (MR #359).
        union_gap = incomplete_union_unresolved(spec, i, verb)
        if union_gap is not None:
            unresolved.append(union_gap)
        # Q4 lineage: stamp the canonical op's provenance ({intake_idx, entry_mode:'intake'})
        # onto the built op. Additive/optional per the P0 op-schema (validate_agent_spec
        # accepts an op with OR without it) — the single behavioural delta vs the pre-coherence
        # build, linking each agent op back to its Phân tích (intake) op for the wizard's
        # "← từ Phân tích" lineage. A built transform always carries exactly one op.
        if spec.get("operations"):
            spec["operations"][0]["provenance"] = dict(canonical_op.provenance)
        out_name = spec["outputs"][0]["name"]
        input_types[out_name] = str(spec["outputs"][0].get("type") or "table")
        output_to_node[out_name] = node["id"]
        # Record this step's output under its 1-based intake id so a LATER transform's
        # from_ref/left_ref/right_ref naming "T{i+1}" resolves (R-1). Keyed by intake index
        # (not wired-order) so the id stays stable even if an earlier transform was skipped.
        step_output[f"T{i + 1}"] = out_name

        # Advance per-source lineage (spec intake-source-ref-lineage): linear extension →
        # advance head; non-head read → fork; multi-input → lineage None.
        advance_source_lineage(inrefs, out_name, source_head, output_lineage, forked_sources)

        # Edges: wire each chosen producer to this transform (data dependency).
        for pid in wire_from:
            edges.append({"source": pid, "target": node["id"]})
        wired_transforms += 1  # a TAP / source-choice DRAFT is still a real wired step (counted)
        if not is_side_tap and not is_source_choice_draft:
            # Advance the LINEAR backbone — but ONLY for a main-chain transform. A side tap OR
            # a source_choice DRAFT (an ambiguous branch placeholder wired to the first source)
            # has already emitted its output + registered step_output[T{i+1}] above, so its
            # output still resolves; it just must NOT become the new prev (a later ambiguous
            # branch step must degrade too, reading the sources — not chain off this draft) nor
            # the terminal (the primary output resolves to the last MAIN-chain step).
            prev_output = out_name
            prev_node_id = node["id"]
            last_transform_node = node["id"]
            last_transform_output = out_name  # the terminal advances with each MAIN-chain transform

    if not issues and wired_transforms != confirmed_buildable_transforms:
        raise AssertionError(
            "intake_builder dropped a confirmed buildable transform without an issue: "
            f"confirmed={confirmed_buildable_transforms} wired={wired_transforms}"
        )
    # The terminal is the LAST wired transform's output (advanced per wired transform),
    # falling back to a lone source only when there is no transform at all.
    terminal_output = last_transform_output or retention_output or (producer_refs[0] if producer_refs else None)
    terminal_node = last_transform_node or retention_node or (source_node_ids[0] if source_node_ids else None)
    if last_transform_node is None and retention_node is None and len(source_producers) > 1:
        # No (buildable) transform to fan the sources in: the report could only consume
        # ONE source and the rest would be detached. The contract gate would reject the
        # orphan anyway (GRAPH_INVALID) — refuse FIRST with a clear, actionable issue.
        # SINGLE readiness SoT: emit the SAME VI issue map_intake's readiness uses for this
        # case (multi_source_join_issue), so map-readiness "sẵn sàng" and the build refusal
        # can never disagree. The helper reasons over the raw (intake, mapped) and only
        # fires here (no transform built to fan in) — a non-fan-in FIRST transform is
        # caught earlier by the capacity guard (_FIRST_TRANSFORM_SOURCE_CAPACITY).
        issues.append(
            multi_source_join_issue(intake, mapped)
            or (
                f"Có {len(source_producers)} nguồn đầu vào nhưng không có bước gộp "
                f"(join/merge) nào dựng được — báo cáo chỉ dùng được một nguồn. "
                f"Hãy thêm bước gộp các nguồn trước khi xuất kết quả."
            )
        )

    # An UNRESOLVABLE from_ref is a clear refusal (R-4); a single/no-from_ref output keeps the
    # historic terminal wiring.
    if terminal_output:
        terminal_type = input_types.get(terminal_output, "table")
        report_outputs = [o for o in outputs if isinstance(o, dict)]
        if terminal_type == "structured_data" and not report_outputs:
            report_outputs = [{
                "name": "Báo cáo", "implicit_extraction_default": True,
                "description": "Báo cáo kết quả trích xuất.",
            }]
        valid_outputs = report_outputs
        # Pre-resolve each output's producer; collect refusals for unresolvable refs.
        output_routes: dict[int, tuple[str | None, str | None]] = {}
        for out in valid_outputs:
            ref, node, out_issue = resolve_output_ref(
                out, step_output, source_name_to_output, output_to_node
            )
            if out_issue is not None:
                issues.append(out_issue)
            output_routes[id(out)] = (ref, node)
        # "tách + duyệt": with ``checks`` the deliverables read the VALID rows behind a human
        # gate, and flagged rows get their own file (``_intake_build_checks``).
        stage = None if issues else build_checks_stage(
            intake.get("checks"), terminal_output, terminal_node,
            approver_role=intake.get("checks_approver"), input_type=terminal_type)
        if stage is not None:
            agent_specs.extend(stage.specs)
            nodes.extend(stage.nodes)
            edges.extend(stage.edges)
            terminal_output, terminal_node = stage.terminal_output, stage.terminal_node
        if not issues:
            def _ref_for(out: dict[str, Any]) -> tuple[str | None, str | None]:
                return output_routes.get(id(out), (None, None))

            for rep_spec, rep_node, src_node in build_report_agents(
                report_outputs, terminal_output, terminal_node,
                ref_for=_ref_for, input_type=terminal_type,
            ):
                agent_specs.append(rep_spec)
                nodes.append(rep_node)
                if src_node is not None:
                    edges.append({"source": src_node, "target": rep_node["id"]})
                if stage is not None:  # every deliverable also waits on the human gate
                    edges.extend(stage.gate_edges([rep_node["id"]]))

    # ── Refuse early on a build that has no runnable substance or hit a refusal.
    if not agent_specs:
        issues.insert(0, "Không có thành phần nào dựng được từ các mapping đã xác nhận.")
    if issues:
        return {"ok": False, "issues": issues, "unresolved": unresolved}

    # Rule-attribution: inherit each op's source_br by op-kind for the coverage gate (shared).
    attach_op_source_br(agent_specs, analysis)

    # teams-wizard-coherence P6a: assign UNIQUE PERSONAL names (deterministic, ONE naming
    # SoT) + sync node labels — spec_workflow derives step.title from node.data.label, so the
    # personal name reaches the Đề xuất card + Đặc tả header (one name, 3 steps). Tổ=archetype.
    assign_team_display_names(agent_specs)
    apply_names_to_nodes(nodes, agent_specs)

    # No explicit run-level inputs: file/folder UPLOADS are declared on their wired
    # ingest agents, and build_workflow_definition.derive_run_inputs surfaces them to
    # the definition's top-level ``inputs`` (run form) — bound to a step (R-02).
    graph: dict[str, Any] = {"nodes": nodes, "edges": edges}

    # ── Build + contract gate. build_workflow_definition runs contract_validate and
    #    raises ValueError (GRAPH_INVALID) on any build-hard issue → catch + surface the
    #    contract issues; NEVER crash the caller (R-04 fail-closed gate).
    workflow_id = slugify(name, fallback="intake_workflow")
    try:
        definition = build_workflow_definition(
            graph,
            agent_specs,
            workflow_id=workflow_id,
            name=name,
            domain=str(intake.get("domain") or ""),
        )
    except ValueError as exc:
        # Issue-1: NEVER leak the raw GRAPH_INVALID exception (it embeds op-param names,
        # ${refs}, <op>.output, agent_ids). Map the contract CODES in it to friendly VI
        # lines an accountant understands; keep the raw technical text in the log for devs.
        logger.warning("intake build GRAPH_INVALID for %r: %s", workflow_id, exc)
        return {"ok": False, "issues": _humanize_build_failure(str(exc)), "unresolved": unresolved}

    # An intake declares its deliverables (``output[]``): a data step that reaches none of them
    # is a mis-wire (a join that skipped the "hours" derive) — refuse, naming the step. A DRAFT
    # with open gaps (``unresolved``) keeps its placeholders; the check runs once they are closed.
    dead = [] if unresolved else dead_end_issues(definition.get("steps") or [])
    if dead:
        return {"ok": False, "issues": [i["message"] for i in dead], "unresolved": unresolved}

    # Schema gate: build_workflow_definition runs contract_validate (orphan/ref/param/
    # session) but NOT validate_agent_spec — so a structurally-built but schema-invalid
    # agent_spec would pass the build and only blow up later at dry-run/run. Validate each
    # spec here and fail LOUD at build (R-04) rather than silently shipping a bad spec.
    from services.runtime.specs.validator import validate_agent_spec

    spec_issues: list[str] = []
    for step in definition.get("steps", []):
        spec = (step.get("config") or {}).get("agent_spec")
        if not isinstance(spec, dict):
            continue
        result = validate_agent_spec(spec)
        if not result.ok:
            # Issue-1: a schema SpecError carries a technical path (operations/0/params/
            # left_ref) + an English message referencing op params / ${refs} / <op>.output —
            # NEVER surface that to an accountant. Log it for devs; surface ONE friendly line.
            aid = spec.get("agent_id") or step.get("id")
            detail = "; ".join(f"{e.path}: {e.message}" for e in result.errors)
            logger.warning("intake build: agent %r schema-invalid: %s", aid, detail)
            spec_issues.append(_friendly_spec_issue(spec))
    if spec_issues:
        # Dedup while preserving order (several specs may map to the same friendly line).
        seen: set[str] = set()
        deduped = [s for s in spec_issues if not (s in seen or seen.add(s))]
        return {"ok": False, "issues": deduped, "unresolved": unresolved}

    return {"ok": True, "definition": definition, "unresolved": unresolved}


__all__ = ["build_from_mapped"]
