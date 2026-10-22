"""Classic ``analysis`` → op-derived team, through the ONE op→skill composer.

teams-wizard-coherence **P2b** (Option A — unify the classic lane onto the SAME op→skill
composer the structured intake uses). This module is the classic-lane INGESTION adapter +
composer entry: it turns a job ``analysis`` into a BUILDABLE canonical op-chain (sources ←
``data_sources``, the transform chain's params synthesized via the SHARED
:func:`operation_synthesizer.synthesize_op_params`, deliverables ← output sources, gates ←
``human_gates``) and composes the team THROUGH the SAME shared factories the intake builder
uses — :func:`_skill_factory.op_to_skill` (the ONE op→skill wrapper, role-named via
:func:`skill_labels.resolve_persona` — the ONE naming SoT), the intake SOURCE factories
(``build_portal_skill`` / ``build_ingest_skill`` / ``build_api_skill``) and REPORT factory
(``build_report_skills``), and the SAME runnable-definition builder + contract gate
(``spec_workflow.build_workflow_definition``).

This RETIRES, for the ``/propose`` (classic) path, ``team_composer.propose_team``'s LLM
skill-decomposition + random-naming AND ``operation_synthesizer.synthesize_operations``'
per-skill op-attachment: the ops are synthesized op-FIRST during composition (the param-gen
is REUSED, not the skill-attachment), each op→skill is role-named (NOT a random "An Quang")
and stamped ``provenance.{intake_idx, entry_mode:'analysis'}`` for the wizard's "← từ Phân
tích" lineage. There is NO ``if intake else classic`` downstream: the only branch is the
op-SOURCE selection at ingestion (``intake.transforms`` vs ``analysis``).

The composer is GENERIC (architecture-conformance §1): no per-case symbol, no per-case
chain — the use-case (reconciliation, …) is only a TEST. Pure compute + deterministic (no
LLM, no I/O); the runnability of every produced team is GATED by
``build_workflow_definition`` (a refusal → ``{ok: False, issues}``, never a broken team).
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.operations._key_normalize import KEY_NORMALIZERS

from ._analysis_grounding import fold_notify_actions, notify_request, requested_gates
from ._skill_factory import apply_names_to_nodes, op_to_skill
from ._intake_build_parts import build_report_skills, slugify
from ._reground_ops import synth_provenance
from ._sample_sources import fold_sample_sources
from ._chain_normal_form import canonical_op_graph
from ._compose_sources import compose_source_branches
from ._device_source import device_card_config, order_for_fan_in
from ._mcp_compose import compose_mcp_part, compose_tail, is_mcp_source, mcp_card_config
from ._source_adapter import recording_id_of
from ._rule_params import (
    compile_rule, index_of, is_uncompiled, nth_of_kind, unbuilt_question)
from ._synth_params import (
    ordered_union,
    columns_after_op,
    reconcile_rename_map,
    synthesize_op_params,
)
from .skill_labels import assign_team_display_names
from .spec_inputs import _input_sources, _is_generated_source
from .spec_workflow import build_workflow_definition
from .work_chain import (
    CHAIN_OP_KINDS,
    ENTRY_MODE_ANALYSIS,
    CanonicalOpChain,
    analysis_to_chain,
    detailed_op_for_kind,
)

logger = logging.getLogger("agentos.runtime.ai.team_compose")

# ── Canonical op-kind → run-time skill_type (the skill role for an op). A subset/mirror
#    of the intake ``_OP_KIND_TO_SKILL_TYPE`` extended with ``detect`` (an analysis op
#    kind the intake transform-vocabulary has no verb for — handled generically here, the
#    very gap that blocked routing classic through ``build_from_mapped``). The KEYS mirror
#    ``work_chain.CHAIN_OP_KINDS`` (the canonical chain taxonomy + coherence now live in
#    ``work_chain`` — P6b); the drift-guard below keeps the two in lock-step. ─────────────
_SKILL_TYPE_FOR_KIND: dict[str, str] = {
    "merge": "transform",
    "aggregate": "transform",
    "transform": "transform",
    "reconcile": "reconcile",
    "detect": "detect",
}

# DRY drift-guard: the skill_type map must cover EXACTLY the canonical chain kinds the
# work_chain normalizer can emit (so a new chain kind can never reach op_to_skill without a
# declared skill_type, and a stale skill_type entry can never linger). Fails LOUD at import.
assert set(_SKILL_TYPE_FOR_KIND) == CHAIN_OP_KINDS, (
    "team_compose._SKILL_TYPE_FOR_KIND must mirror work_chain.CHAIN_OP_KINDS exactly: "
    f"{set(_SKILL_TYPE_FOR_KIND) ^ CHAIN_OP_KINDS}"
)


def _build_op_chain(
    analysis: dict[str, Any],
    chain: CanonicalOpChain,
    source_outputs: list[tuple[str, str]],
    headers_by_ref: dict[str, list[str]] | None = None,
    questions: list[dict] | None = None,
) -> tuple[list[dict], list[dict], list[dict], str | None, str | None]:
    """Build the op-derived transform skills from the canonical op-chain (op→skill + wiring).

    Consumes the :class:`work_chain.CanonicalOpChain` the classic ingestion normalizer
    (:func:`work_chain.analysis_to_chain`) produced — ITERATES ``chain.ops`` (the single
    model both lanes build + consume, P6b). Returns ``(skill_specs, nodes, edges,
    terminal_output, terminal_node)``. For each canonical op: BUILDABLE params are
    synthesized via the shared :func:`synthesize_op_params` (the analysis sketch params are
    NOT buildable run-time params), the op is wrapped into a role-named skill through
    :func:`op_to_skill` (ONE op→skill path) carrying the canonical op's ``provenance``
    ({intake_idx = chain position, entry_mode: 'analysis'}) + ``description`` (the analyst's
    wording), and its BR trace (``source_br``) is read from the SAME matched sketch via
    :func:`work_chain.detailed_op_for_kind` (kept coupled to the description). Wiring: a
    ``reconcile`` reads the two source outputs (left/right); a ``merge`` fans in ALL source
    outputs; a single-input op reads the prior op output (or the lone source). Linear +
    coherent — the report consumes the TERMINAL op output.
    """
    mission_blob = str(analysis.get("summary") or "")
    business_rules = analysis.get("business_rules") or []
    # AD-5: the REAL header of each source output (empty when nothing was sampled), in
    # source order — so a reconcile joins on a column the files actually have.
    headers = headers_by_ref or {}
    src_refs = [ref for ref, _ in source_outputs]
    src_nodes = [nid for _, nid in source_outputs]
    src_headers = [list(headers.get(ref, [])) for ref in src_refs]

    specs: list[dict] = []
    nodes: list[dict] = []
    edges: list[dict] = []
    prev_output: str | None = None
    prev_node: str | None = None
    # O-1a: the columns that really exist at the CURRENT op's input. The first op reads the
    # sources (a ≥2-source chain always has a fan-in head, so their union IS its input), and
    # every later op inherits the EXACT output of the previous one — ``[]`` when that cannot
    # be stated, which makes a generated predicate fall back to the scaffold + the activate
    # gate instead of naming a column that may be gone.
    avail: list[str] = ordered_union(src_headers)
    kind_seen: dict[str, int] = {}

    for pos, canonical_op in enumerate(chain.ops):
        kind = canonical_op.kind or "transform"
        idx = int(canonical_op.provenance.get("intake_idx", pos))  # the chain position
        skill_type = _SKILL_TYPE_FOR_KIND.get(kind, "transform")
        skill_id = f"op_{idx}_{kind}"
        # A reconcile only compares columns spelled the SAME on both sides, so when the two
        # files name the money column differently AND the rules carry an amount threshold,
        # the composer bridges them with the rename step the transform op already has
        # (``reconcile_rename_map``) — synthesized BEFORE the params below, which are then
        # derived from the ALIGNED headers.
        align_map: dict[str, str] = {}
        op_headers = src_headers
        if kind == "reconcile" and len(source_outputs) == 2:
            align_map = reconcile_rename_map(src_headers, business_rules)
            if align_map:
                op_headers = [src_headers[0],
                              [align_map.get(c, c) for c in src_headers[1]]]
        # The analysis op this chain op stands for (same-kind ops keep analysis order).
        dop_index, dop = nth_of_kind(analysis.get("detailed_operations"), kind,
                                     kind_seen.get(kind, 0))
        kind_seen[kind] = kind_seen.get(kind, 0) + 1
        compiled = compile_rule(kind, dop, avail)  # runs as its executor kind (aggregate/derive)
        op: dict[str, Any] = {
            "id": f"op_{kind}_{idx}",
            "kind": compiled[0] if compiled else kind,
            "params": compiled[1] if compiled else synthesize_op_params(
                kind, mission=mission_blob, business_rules=business_rules,
                source_headers=op_headers, available_columns=avail,
            ),
        }
        if not compiled and is_uncompiled(kind, op["params"]):  # PA P1: asked, never composed
            if questions is not None and (dop.get("description") or canonical_op.description):
                questions.append(unbuilt_question(
                    kind, dop.get("description") or canonical_op.description, dop_index))
            continue
        # A key rule folded into this reconcile (``_column_ownership._with_key_rules``)
        # runs as the executor's own normalizers, on both sides (review CMP-2).
        folded_kn = [n for n in (canonical_op.params or {}).get("key_normalize") or []
                     if kind == "reconcile" and n in KEY_NORMALIZERS]
        if folded_kn:
            op["params"]["key_normalize"] = list(dict.fromkeys(
                [*(op["params"].get("key_normalize") or []), *folded_kn]))
        # BR trace from the SAME sketch work_chain read the description from (kept coupled).
        op_brs = [str(b) for b in (detailed_op_for_kind(analysis, kind).get("source_br") or []) if b]
        if op_brs:
            op["source_br"] = op_brs
        desc = canonical_op.description

        if kind == "reconcile" and len(source_outputs) >= 2:
            left_ref, left_node = src_refs[0], src_nodes[0]
            if len(source_outputs) == 2:
                right_ref, right_node = src_refs[1], src_nodes[1]
            else:
                # >2 sources: reconcile source[0] against a MERGE of the rest, so EVERY
                # source feeds the pipeline (no orphan-source build refusal). The user
                # refines which sources pair up in the Đặc tả form. The pre-merge is a
                # real op-derived skill (role-named, analysis provenance) like any other.
                merge_id = f"op_{idx}_premerge"
                merge_op = {
                    "id": f"op_premerge_{idx}", "kind": "merge",
                    "input_ref": list(src_refs[1:]),
                    "params": {**synthesize_op_params("merge"), "expected_parts": len(src_refs) - 1},
                }
                m_spec, m_node = op_to_skill(
                    merge_id, merge_op, skill_type="transform", op_label="merge",
                    mission="Gộp các nguồn còn lại trước khi đối soát.",
                    node_desc="Gộp các nguồn còn lại", input_refs=list(src_refs[1:]),
                    provenance=synth_provenance(
                        {"intake_idx": idx, "entry_mode": ENTRY_MODE_ANALYSIS},
                        merge_op["params"]),
                )
                specs.append(m_spec)
                nodes.append(m_node)
                for pid in src_nodes[1:]:
                    edges.append({"source": pid, "target": merge_id})
                right_ref, right_node = m_spec["outputs"][0]["name"], merge_id
            if align_map:
                # Bridge the differently-spelled compare column(s) on the RIGHT source.
                align_id = f"op_{idx}_align"
                align_op = {
                    "id": f"op_align_{idx}", "kind": "transform", "input_ref": right_ref,
                    "params": {"rules": [{"type": "rename", "map": dict(align_map)}]},
                }
                renamed = ", ".join(f"{src} → {dst}" for src, dst in align_map.items())
                a_spec, a_node = op_to_skill(
                    align_id, align_op, skill_type="transform", op_label="transform",
                    mission=f"Đổi tên cột để so sánh được: {renamed}.",
                    node_desc=f"Đổi tên cột: {renamed}"[:120], input_refs=[right_ref],
                    provenance=synth_provenance(
                        {"intake_idx": idx, "entry_mode": ENTRY_MODE_ANALYSIS},
                        align_op["params"]),
                )
                specs.append(a_spec)
                nodes.append(a_node)
                edges.append({"source": right_node, "target": align_id})
                right_ref, right_node = a_spec["outputs"][0]["name"], align_id
            op["params"]["left_ref"], op["params"]["right_ref"] = left_ref, right_ref
            input_refs, wire_from = [left_ref, right_ref], [left_node, right_node]
            in_headers = [op_headers[0], ordered_union(op_headers[1:])]
        elif kind == "merge" and prev_output is None and len(src_refs) > 1:
            op["input_ref"] = list(src_refs)
            op["params"]["expected_parts"] = len(src_refs)
            input_refs, wire_from = list(src_refs), list(src_nodes)
            in_headers = list(src_headers)
        elif prev_output is not None:
            op["input_ref"] = prev_output
            input_refs, wire_from = [prev_output], ([prev_node] if prev_node else [])
            in_headers = [list(avail)]
        else:  # first single-input op with exactly one source
            ref = src_refs[0] if src_refs else "input_data"
            op["input_ref"] = ref
            input_refs = [ref]
            wire_from = [src_nodes[0]] if src_nodes else []
            in_headers = [src_headers[0] if src_headers else []]

        spec, node = op_to_skill(
            skill_id, op, skill_type=skill_type, op_label=kind,
            mission=desc or f"Bước {kind}.", node_desc=(desc or f"Bước {kind}")[:120],
            input_refs=input_refs,
            node_type=skill_type if skill_type in ("reconcile", "detect") else "transform",
            # T-14: stamped with the FINAL params (the wiring refs above are already
            # merged in), so a later rule change can tell this op apart from one the
            # user edited by hand and re-derive ONLY the former.
            provenance=synth_provenance(canonical_op.provenance, op["params"]),
        )
        specs.append(spec)
        nodes.append(node)
        for pid in wire_from:
            edges.append({"source": pid, "target": skill_id})
        prev_output = spec["outputs"][0]["name"]
        prev_node = skill_id
        avail = columns_after_op(op, in_headers) or []

    return specs, nodes, edges, prev_output, prev_node


def _deliverables(analysis: dict[str, Any], *, extraction: bool = False) -> list[dict[str, Any]]:
    """Map declared output sources to report deliverables without format coercion."""
    outs = [
        {"name": str(ds.get("name") or "Báo cáo"),
         # No default here: ``build_report_skill_for`` picks the default FOR THE CHANNEL
         # (an inline deliverable defaulted to xlsx is an op the report runtime rejects).
         **({"format": str(ds["format"])} if ds.get("format") else {}),
         "description": str(ds.get("description") or ""),
         **({"channel": ds["channel"]} if ds.get("channel") else {}),
         **({"filename": ds["filename"]} if ds.get("filename") else {}),
         **({"language": ds["language"]} if ds.get("language") else {})}
        for ds in (analysis.get("data_sources") or [])
        if isinstance(ds, dict) and _is_generated_source(ds)
    ]
    if outs:
        return outs
    if extraction:
        return [{"name": "Báo cáo", "implicit_extraction_default": True,
                 "description": "Báo cáo kết quả trích xuất."}]
    return [{"name": "Báo cáo", "format": "xlsx", "description": "Báo cáo kết quả."}]


def _card_from_spec(spec: dict[str, Any], *, sources: list[str] | None = None,
                    extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """A team_proposal skill CARD from a built skill_spec (id/name/skill_type/mission +
    embedded spec + config_draft carrying a recording_id when the spec has one, plus the
    branch's proposals — map list, typed parameters — when it has any)."""
    config_draft: dict[str, Any] = {**device_card_config(spec), **mcp_card_config(spec),
                                    **(extra or {})}
    rid = recording_id_of(spec)
    if rid:
        config_draft["recording_id"] = rid
    if spec.get("skill_type") == "report":
        report_op = next((op for op in (spec.get("operations") or [])
                          if isinstance(op, dict) and op.get("kind") == "report"), {})
        config_draft["language"] = (report_op.get("params") or {}).get("language", "vi")
    card = {
        "id": spec["skill_id"],
        "name": spec.get("name") or spec["skill_id"],
        "skill_type": spec.get("skill_type") or "transform",
        "mission": spec.get("mission") or "",
        "config_draft": config_draft,
        "is_new_type": False,
        "skill_spec": spec,
    }
    if sources:
        card["sources"] = list(sources)
    return card


def compose_team_from_analysis(
    analysis: dict[str, Any], *, tenant_id: str = "", name: str = "", locale: str = "vi",
    samples: list[Any] | None = None,
) -> dict[str, Any]:
    """Compose an op-derived, role-named, RUNNABLE team from a job ``analysis``.

    The classic-lane entry of the ONE op→skill composer (teams-wizard-coherence P2b).
    Returns — ALWAYS (never raises for a build refusal):

      * ``{"ok": True, "data": {skills, skill_specs, current_graph, new_types_needed}}`` —
        ``skills`` are role-named cards (each data skill embeds its ``skill_spec``);
        ``skill_specs`` is the flat spec list; ``current_graph`` is nodes+edges+parallel.
      * ``{"ok": False, "issues": [...]}`` — the runnable-definition builder + contract gate
        REFUSED (a non-buildable team) — surfaced, never shipped.

    Composition: sources (``data_sources`` role=input) → source skills (intake SOURCE
    factories); the canonical transform chain (:func:`work_chain.analysis_to_chain`) →
    op-derived skills (:func:`op_to_skill`, ``provenance.entry_mode='analysis'``);
    deliverables → report skills (intake REPORT factory); ``human_gates`` → approval+notify
    cards. Wired into a DAG and GATED by ``build_workflow_definition`` (the SAME runnable
    builder intake uses).
    """
    if not isinstance(analysis, dict):
        return {"ok": False, "issues": ["analysis must be an object"]}
    # "Send the result over FPT Chat" is the notify step, never a write into a company
    # system (an action node behind an approval) — folded before anything is composed.
    analysis = fold_notify_actions(analysis)
    # The analysis sketched its own steps — also when the grounding gate dropped every
    # one of them (``_op_grounding``): then the chain is empty, never the invented default.
    grounding = analysis.get("grounding") if isinstance(analysis.get("grounding"), dict) else {}
    op_stats = grounding.get("ops") if isinstance(grounding.get("ops"), dict) else {}
    sketched = any(isinstance(d, dict) for d in analysis.get("detailed_operations") or []) \
        or int(op_stats.get("sketched") or 0) > 0

    # mcp-enablement R-4: tool reads/writes are checked against the tenant's allowed tools
    # (refused, never dropped) and kept out of the tabular chain (a tool returns an object).
    mcp = compose_mcp_part(analysis, tenant_id=tenant_id)
    if mcp.issues:
        return {"ok": False, "issues": mcp.issues}
    # A pasted sample header grounds a declared source's columns; it is not a source.
    analysis, sample_questions = fold_sample_sources(analysis)
    sources = [ds for ds in order_for_fan_in(_input_sources(analysis)) if not is_mcp_source(ds)]
    # ── 1. SOURCE branches: a source skill (or a device download per item: body + map +
    #    merge), then that source's own preparation ops (``applies_to``) — R-2 / R-9. ──
    br, chain_analysis = compose_source_branches(sources, analysis, samples)
    source_specs, source_nodes = br.source_specs, br.source_nodes
    source_outputs, source_binding = br.outputs, br.binding

    if not source_outputs and not mcp.present:
        return {"ok": False, "issues": [
            "Không có nguồn dữ liệu đầu vào nào để dựng đội — hãy bổ sung nguồn dữ liệu."]}

    # ── 2. Canonical transform op-chain → op-derived skills (op→skill, provenance). The
    #    classic ingestion normalizer ``work_chain.analysis_to_chain`` builds the SAME
    #    ``CanonicalOpChain`` dataclass the intake lane builds (``intake_transforms_to_chain``)
    #    — so BOTH lanes literally build + consume the ONE canonical model (P6b). The
    #    chain-coherence/fan-in normalization lives in work_chain; here we just iterate
    #    ``chain.ops`` → ``op_to_skill``. ──
    unbuilt: list[dict] = []
    chain_specs, chain_nodes, chain_edges, terminal_output, terminal_node = _build_op_chain(
        chain_analysis,
        analysis_to_chain(chain_analysis, n_sources=len(source_outputs), sketched=sketched),
        source_outputs, br.headers, questions=unbuilt,
    ) if source_outputs else ([], [], [], None, None)
    br.questions += [{**q, "op_index": index_of(  # one numbering base (review CMP-18)
        analysis.get("detailed_operations"), q["kind"], q["rule"])} for q in unbuilt]
    terminal_type = chain_specs[-1]["outputs"][0].get("type", "table") if chain_specs else "table"
    if terminal_output is None and len(source_outputs) == 1:
        # An empty chain (every rule sits on the source branch or was asked back): the
        # deliverable reads the branch output as it is — nothing is invented in between.
        terminal_output, terminal_node = source_outputs[0]
        terminal_type = next((o.get("type", "table") for spec in source_specs + br.extra_specs
                              for o in (spec.get("outputs") or [])[:1]
                              if o.get("name") == terminal_output), "table")

    report_specs: list[dict] = []
    report_nodes: list[dict] = []
    report_edges: list[dict] = []
    report_terminal = terminal_node
    if terminal_output:
        # Analysis deliverables read the terminal output.
        for rep_spec, rep_node, src_node in build_report_skills(
            _deliverables(analysis, extraction=terminal_type == "structured_data"),
            terminal_output, terminal_node, input_type=terminal_type,
        ):
            report_specs.append(rep_spec)
            report_nodes.append(rep_node)
            if src_node is not None:
                report_edges.append({"source": src_node, "target": rep_node["id"]})
            report_terminal = rep_node["id"]

    # ── 4. GOVERNANCE cards (approval per gate + notify) — NON_OP, after the report. ──
    #    Only what the analysis asks for (``_analysis_grounding``): a read-only flow gets
    #    no approval it did not name, and no message nobody asked for (D-2 / D-3, R-15).
    # A write held as a question is still a write: the approvals it carries stay.
    gate_cards, gate_nodes, gate_edges = compose_tail(
        requested_gates(analysis, has_writes=bool(mcp.write_nodes or mcp.questions)),
        [report_terminal] + [n["id"] for n in mcp.read_nodes],
        mcp.write_nodes, notify=notify_request(analysis),
    )

    # ── 5. Assemble graph + specs, then GATE on runnability (build_workflow_definition). ──
    # The normal form (spec D-2): one preparation skill per stream segment, decided once
    # over the whole wired graph — branch rules, the reconcile's column alignment, rules
    # after the fan-in — never by the loop that emitted an op.
    skill_specs, nodes, raw_edges = canonical_op_graph(
        source_specs + mcp.read_specs + br.extra_specs + chain_specs + report_specs
        + mcp.write_specs,
        source_nodes + mcp.read_nodes + br.extra_nodes + chain_nodes + report_nodes
        + mcp.write_nodes + gate_nodes,
        br.edges + chain_edges + report_edges + gate_edges)
    # teams-wizard-coherence P6a: give every skill a UNIQUE PERSONAL display name
    # ("An Hải", deterministic + stable via the ONE naming SoT) — overriding the role-title
    # placeholder op_to_skill set — then sync the graph node labels so the Đề xuất card
    # (built from these specs below), the Đặc tả header and the graph node all show the SAME
    # personal name. The role/Tổ stays each skill's ``skill_type`` (the FE maps it → Tổ
    # badge); governance gate nodes carry no spec → keep their role label (skipped by sync).
    assign_team_display_names(skill_specs)
    apply_names_to_nodes(nodes, skill_specs)
    # Stamp each edge with the ``e_{source}_{target}`` id the FE renderer + the
    # directive_engine (graph-op edits) + the graph-ops route expect — the SAME edge
    # contract ``orchestration_designer`` produced for the classic graph. Build the
    # id-bearing edges ONCE and use them for both the runnability gate and current_graph.
    edges = [
        {"id": f"e_{e['source']}_{e['target']}", "source": e["source"], "target": e["target"]}
        for e in raw_edges
    ]

    workflow_id = slugify(name or "classic_workflow", fallback="classic_workflow")
    try:
        build_workflow_definition(
            {"nodes": nodes, "edges": edges}, skill_specs,
            workflow_id=workflow_id, name=name or "Đội xử lý",
            domain=str(analysis.get("domain_detected") or ""),
        )
    except ValueError as exc:
        logger.warning("compose_team_from_analysis: build refused for %r: %s", workflow_id, exc)
        return {"ok": False, "issues": [
            "Không dựng được đội chạy được từ phân tích — "
            "một số bước còn thiếu cấu hình (hãy bổ sung chi tiết)."]}

    # ── 6. Cards: source/report/chain skills carry their embedded spec; gates NON_OP. ──
    spec_by_id = {s["skill_id"]: s for s in skill_specs}
    skill_cards: list[dict] = []
    for node in source_nodes:
        nid = node["id"]
        bound = source_binding.get(nid)
        skill_cards.append(_card_from_spec(spec_by_id[nid], sources=[bound] if bound else None,
                                           extra=br.card_extra.get(nid)))
    for spec in mcp.read_specs:
        bound = mcp.read_sources.get(spec["skill_id"])
        skill_cards.append(_card_from_spec(spec_by_id[spec["skill_id"]],
                                           sources=[bound] if bound else None))
    skill_cards.extend(_card_from_spec(spec_by_id[s["skill_id"]]) for s in br.extra_specs
                       if s["skill_id"] in spec_by_id)
    for spec in (spec_by_id[s["skill_id"]] for s in chain_specs if s["skill_id"] in spec_by_id):
        # bind a reconcile card to the two sources it compares (Đặc tả editing aid).
        srcs = None
        op0 = (spec.get("operations") or [{}])[0]
        if op0.get("kind") == "reconcile":
            srcs = [n for n in br.output_names[:2] if n]
        skill_cards.append(_card_from_spec(spec, sources=srcs or None))
    for spec in report_specs:
        skill_cards.append(_card_from_spec(spec_by_id[spec["skill_id"]]))
    # Graph order: approvals → writes (each behind its approval) → the notify (last).
    skill_cards.extend(c for c in gate_cards if c["skill_type"] != "notify")
    skill_cards.extend(_card_from_spec(spec_by_id[spec["skill_id"]]) for spec in mcp.write_specs)
    skill_cards.extend(c for c in gate_cards if c["skill_type"] == "notify")

    current_graph = {"nodes": nodes, "edges": edges, "parallel_groups": []}
    return {"ok": True, "data": {
        "skills": skill_cards,
        "skill_specs": skill_specs,
        "current_graph": current_graph,
        "new_types_needed": [],
        # R-9: rules too vague to run — asked back to the person, never composed.
        "rule_questions": br.questions + mcp.questions + sample_questions,
    }}


__all__ = ["compose_team_from_analysis"]
