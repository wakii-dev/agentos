"""Source branches of a composed team: each input source → its skill(s) → its own
preparation ops, ending in ONE output the fan-in chain consumes (spec
``teach-recorded-workflow-e2e`` R-2 / R-9, D-2).

Harness mapping (rules §0): **Context** (a rule runs on the stream that owns the columns
it names — ``_column_ownership.place_ops``, grounded in the real headers — so a rule
taught on one file stays on that file's branch; a rule nothing places is asked back,
never guessed onto the joined data) + **Orchestration** (the branch
wiring the classic composer hands to its fan-in chain) — through the ONE op→skill path
(``_skill_factory.op_to_skill``) and the shared param synthesizer
(``_synth_params.synthesize_op_params``), exactly like the main chain.

A branch is:

* a one-shot source (``_source_adapter.build_source_skill``: upload / api / portal /
  device download), or a device download repeated per item — body + ``map`` + ``merge``
  (``_device_map.build_map_group``);
* followed by the source's own preparation ops (``transform`` / ``aggregate`` /
  ``detect``), in analysis order, each reading the previous output — one skill per op
  here; consecutive same-kind preparation skills become ONE skill in the composer's
  single normal-form pass (``_chain_normal_form.canonical_op_graph``), not in this loop.

Pure + deterministic, no I/O. Nothing here is specific to any business process.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ._analysis_grounding import analysis_period, is_grounded
from ._column_ownership import (
    PREP_KINDS, Stream, bind_headers, declared_columns, place_ops, resolve, stream_aliases,
)
from ._device_map import (
    build_map_group, fold_iterate_groups, iterate_of, iterate_period, param_proposals,
    param_set_proposal, settle_iterate, site_of,
)
from ._device_source import is_device_action, is_device_source
from ._intake_build_parts import slugify
from ._op_grounding import regate_rule_ops
from ._reground_ops import synth_provenance
from ._skill_factory import op_to_skill
from .sample_source_binding import UploadedSample, bind_upload_inputs
from ._source_adapter import build_source_skill, source_descriptor
from ._synth_params import columns_after_op, synthesize_op_params
from ._rule_params import compile_rule, is_uncompiled, unbuilt_question
from .work_chain import ENTRY_MODE_ANALYSIS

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
    questions: list[dict[str, Any]] = field(default_factory=list)    # rules held as asks


def hold_open_questions(analysis: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """R-9: a rule that cannot be run as stated is ASKED, never composed into an op —
    one the analysis marks with an ``open_question`` (too vague to apply), or one the
    analyzer could not find in the person's words (``grounded: false``). Returns
    ``(questions, analysis without those rules)``; each keeps the rule's wording and its
    position."""
    questions: list[dict[str, Any]] = []
    kept: list[Any] = []
    for idx, op in enumerate(analysis.get("detailed_operations") or []):
        kind = str(op.get("kind") or "").strip().lower() if isinstance(op, dict) else ""
        ask = " ".join(str(op.get("open_question") or "").split()) if isinstance(op, dict) else ""
        rule = " ".join(str(op.get("description") or "").split())[:300] \
            if isinstance(op, dict) else ""
        ungrounded = isinstance(op, dict) and op.get("grounded") is False
        if kind in PREP_KINDS and (ask or ungrounded):
            questions.append({
                "op_index": idx, "kind": kind, "rule": rule,
                "reason": "open_question" if ask else "ungrounded",
                "question": (ask or f"Mô tả chưa nêu quy tắc '{rule or kind}' — "
                             "anh/chị có cần bước này không?")[:300]})
        else:
            kept.append(op)
    if not questions:
        return [], analysis
    return questions, {**analysis, "detailed_operations": kept}


def text_header_samples(analysis: dict[str, Any]) -> list[UploadedSample]:
    """The headers the person WROTE in their description, as samples (the analyzer
    stamps them as ``grounding.headers = [{file, columns}]``, each read from the text) —
    the same evidence an uploaded file gives, for a person who pasted the header line."""
    grounding = analysis.get("grounding") if isinstance(analysis.get("grounding"), dict) else {}
    out: list[UploadedSample] = []
    for i, item in enumerate(grounding.get("headers") or []):
        if not isinstance(item, dict):
            continue
        cols = tuple(str(c) for c in item.get("columns") or [] if isinstance(c, str) and c)
        if cols:
            out.append(UploadedSample(f"text:{i}", str(item.get("file") or ""), cols))
    return out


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
        compiled = compile_rule(kind, dop, header)  # runs as its executor kind (aggregate/derive)
        op: dict[str, Any] = {
            "id": f"op_{kind}_{src_id}_{pos}", "kind": compiled[0] if compiled else kind,
            "input_ref": ref,
            "params": compiled[1] if compiled else synthesize_op_params(
                kind, mission=str(analysis.get("summary") or ""),
                business_rules=analysis.get("business_rules") or [],
                source_headers=[header], available_columns=header)}
        if not compiled and is_uncompiled(kind, op["params"]):  # PA P1: asked, never composed
            br.questions.append(unbuilt_question(kind, str(dop.get("description") or ""), idx))
            continue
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


def _bound_by_stream(br: Branches, samples: list[UploadedSample]) -> dict[str, UploadedSample]:
    """``{stream name: sample}`` for the samples the ONE upload binder paired."""
    bound = bind_upload_inputs(br.source_specs, samples)
    out: dict[str, UploadedSample] = {}
    for spec in br.source_specs:
        for decl in spec.get("inputs") or []:
            sample = bound.get(str((decl or {}).get("name") or "")) if isinstance(decl, dict) else None
            name = br.binding.get(spec.get("skill_id") or "")
            if sample is not None and name:
                out[name] = sample
    return out


def _items_question(name: str, map_id: str, label: str) -> dict[str, Any]:
    """R-9: the map is the structure; its list is data the person gives — asked, never
    invented as N copies."""
    return {"op_index": None, "kind": "map_items", "reason": "items_missing", "rule": name,
            "map_step_id": map_id,
            "question": f"'{name}' cần chạy cho những {label} nào? Anh/chị nhập danh sách "
                        f"{label} (mỗi dòng một mục)."[:300]}


def declared_reads(sources: list[dict[str, Any]], analysis: dict[str, Any],
                   ) -> tuple[dict[str, str], int]:
    """What the person declared READING, from the analysis' own steps: ``({source name:
    the grounded quote of the fetch op whose ``applies_to`` resolves to it}, number of
    fetch ops that name no source)``. Resolution is the ONE stream resolver
    (``_column_ownership.resolve``) — never a guess on the name's shape."""
    streams = [Stream(str(ds.get("name") or ""), aliases=stream_aliases(ds)) for ds in sources]
    reads: dict[str, str] = {}
    unattributed = 0
    for op in analysis.get("detailed_operations") or []:
        if not isinstance(op, dict) or str(op.get("kind") or "").strip().lower() != "fetch":
            continue
        name = resolve(op.get("applies_to"), streams) if op.get("applies_to") else None
        if name is None:
            unattributed += 1
        elif name not in reads:
            reads[name] = " ".join(str(op.get("quote") or op.get("description") or "")
                                   .split()).casefold()
    return reads, unattributed


def drop_write_targets(analysis: dict[str, Any]) -> dict[str, Any]:
    """MEAS3 D1: a system the workflow WRITES to (a recorded form submit — a
    ``system_actions`` item with ``access_method: device_recording``) is not a data source
    unless the person declared reading it. In a grounded analysis a device input source is
    removed from ``data_sources`` when there is such a write, no ``fetch`` op declares
    reading that source (:func:`declared_reads`), no fetch op is left unattributed (it
    could be that read — the source is kept, never guessed away), and — when both sides
    wrote an address — its address is one the write targets. The write step itself is
    composed by ``_mcp_compose`` as before.

    It runs on the ANALYSIS, before anything else reads the sources (the sample fold
    counts the sources that acquire data — a write target must not be one of them).

    Never silent (review Pass 3 REV3-4): the names removed are recorded in
    ``grounding.write_targets`` and :func:`write_target_cards` shows each one to the person
    as a non-blocking card (``rule_questions``) — they can say "đọc dữ liệu từ đó" if wrong."""
    if not is_grounded(analysis):
        return analysis
    writes = [a for a in analysis.get("system_actions") or [] if is_device_action(a)]
    if not writes:
        return analysis
    sources = list(analysis.get("data_sources") or [])
    inputs = [ds for ds in sources if isinstance(ds, dict) and ds.get("role") != "output"]
    reads, unattributed = declared_reads(inputs, analysis)
    if unattributed:
        return analysis
    sites = {site_of(a.get("target_url")) for a in writes}

    def target(ds: Any) -> bool:
        if not isinstance(ds, dict) or ds.get("role") == "output" or not is_device_source(ds):
            return False
        site = site_of(ds.get("target_url") or ds.get("url"))
        return str(ds.get("name") or "") not in reads \
            and (not site or "" in sites or site in sites)
    kept = [ds for ds in sources if not target(ds)]
    if len(kept) == len(sources):
        return analysis
    grounding = dict(analysis.get("grounding") or {})
    grounding["write_targets"] = [str(ds.get("name") or "") for ds in sources if target(ds)]
    return {**analysis, "data_sources": kept, "grounding": grounding}


def write_target_cards(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """One non-blocking ``rule_questions`` card per source :func:`drop_write_targets` removed."""
    names = (analysis.get("grounding") or {}).get("write_targets") \
        if isinstance(analysis.get("grounding"), dict) else None
    return [{"op_index": None, "kind": "write_target", "reason": "write_target_not_source",
             "blocking": False, "rule": name[:300],
             "question": (f"“{name}” được hiểu là nơi ghi kết quả, không phải nguồn đọc dữ "
                          "liệu. Nếu cần đọc dữ liệu từ đó, anh/chị nói rõ bước tải/đọc.")[:300]}
            for name in names or [] if isinstance(name, str)]


def compose_source_branches(sources: list[Any], analysis: dict[str, Any],
                            samples: list[Any] | None) -> tuple[Branches, dict[str, Any]]:
    """Build every input branch → ``(Branches, the analysis the main chain composes)``.

    Rules are placed by data flow (``_column_ownership.place_ops``): the stream that owns
    the columns a rule names, else the stream its ``applies_to`` names by evidence, else
    after the fan-in when sketched there — anything else is asked back."""
    br = Branches()
    given = [ds for ds in sources if isinstance(ds, dict)]
    named = fold_iterate_groups(given, plain=is_grounded(analysis),
                                reads=declared_reads(given, analysis)[0])
    period = analysis_period(analysis)
    pending: list[tuple[dict, str, str, str]] = []   # (ds, src_id, ref, node)
    for i, raw_ds in enumerate(named):
        # R-7 map gate: ≥ 2 items or a run-time list; a period / one item is no fan-out.
        ds = named[i] = settle_iterate(raw_ds)
        ds_period = period or iterate_period(raw_ds)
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
                "param_proposals": param_proposals(ds, iterate, ds_period)}
            if not iterate["rows"]:
                br.questions.append(_items_question(
                    str(ds.get("name") or group.body_id), group.map_id, iterate["label"]))
            src_id, ref, node = group.body_id, group.output_ref, group.output_node
        else:
            spec, node_obj = build_source_skill(i, descriptor)
            br.source_specs.append(spec)
            br.source_nodes.append(node_obj)
            src_id, ref, node = spec["skill_id"], spec["outputs"][0]["name"], node_obj["id"]
            proposals = param_proposals(ds, None, ds_period) if is_device_source(ds) else []
            if proposals:
                br.card_extra[src_id] = {"param_proposals": proposals}
        br.binding[src_id] = str(ds.get("name") or "")
        pending.append((ds, src_id, ref, node))
    uploaded = list(samples or [])
    br.headers.update(headers_by_output_ref(br.source_specs, uploaded))
    streams = [Stream(str(ds.get("name") or ""), aliases=stream_aliases(ds),
                      members=[str(n) for n in ds.get("folded_names") or []])
               for ds in named]
    # Uploaded files pair through the ONE upload binder; the rest (a device download's
    # sample, a header the person wrote) by the words of their file name.
    bind_headers(streams, uploaded + text_header_samples(analysis),
                 _bound_by_stream(br, uploaded))
    declared_columns(streams, named, list(analysis.get("detailed_operations") or []))
    # The real sample headers are definitive now: a rule the analyzer held for a column
    # it could not see is released when the file has it, and held when it has not. A
    # header the person WROTE is not re-applied here — the analysis-time gate already
    # read it from the text, and it cannot show the columns a later step creates.
    # (``UploadedSample`` carries the header only, so there are no rows to pass.)
    known = [c for sample in uploaded for c in getattr(sample, "columns", ()) or ()]
    if known:
        analysis = regate_rule_ops(analysis, headers=known)
    held, analysis = hold_open_questions(analysis)
    br.questions[:0] = held
    # ``op_index`` of every question = the op's index in the analysis (one numbering base
    # for every card — review CMP-18): placement numbers the ops left after the hold.
    asked = {q["op_index"] for q in held}
    original = [i for i in range(len(analysis.get("detailed_operations") or []) + len(asked))
                if i not in asked]
    for (ds, _src, ref, _node), stream in zip(pending, streams):
        if stream.header and not br.headers.get(ref):
            br.headers[ref] = list(stream.header)   # synthesis reads the real header too
    placement = place_ops(analysis, streams)
    br.questions += [{**q, "op_index": original[q["op_index"]]}
                     if isinstance(q.get("op_index"), int) and q["op_index"] < len(original)
                     else q for q in placement.questions]
    for ds, src_id, ref, node in pending:
        ops = placement.on_stream.get(str(ds.get("name") or ""))
        if ops:
            ref, node = _prep_chain(br, slugify(src_id, fallback=src_id), ops, ref, node,
                                    analysis)
        br.outputs.append((ref, node))
        br.output_names.append(str(ds.get("name") or ""))
    return br, {**analysis, "detailed_operations": placement.main_ops}


__all__ = ["Branches", "PREP_KINDS", "compose_source_branches", "declared_reads",
           "drop_write_targets", "headers_by_output_ref", "hold_open_questions",
           "text_header_samples", "write_target_cards"]
