"""Process IR → workflow graph (spec teach-compose-v2 R-4, R-5, D-5, D-6).

Harness mapping (rules §0): **Orchestration** — a pure function that wires the typed IR into
the same skill graph the v1 composer produces, through the SAME factories:

* sources → ``_source_adapter.build_source_skill`` (upload / device download) or, for a
  source repeated per item (``map_over``), ``_device_map.build_map_group`` (device body +
  ``map`` node + ``merge`` concat), with the typed parameter proposals of the device step
  (a ``merge_concat`` step whose only input is that map source IS the group's concat
  fan-in — no second merge);
* steps → ONE op→skill path, ``_skill_factory.op_to_skill`` (a Rule IR lowered by
  :mod:`.compile_rules`; ``merge`` concat / join; ``reconcile``); several executor ops of
  one step chain inside that skill by ``input_ref`` = previous op id (the interpreter
  contract ``_chain_normal_form`` also uses);
* outputs → ``_intake_build_parts.build_report_skill_for``; approvals + notification →
  ``_mcp_compose.compose_tail``; each approval is wired immediately upstream of its
  ``before_step`` element and proven there by ``mcp_policy.assert_approval_ancestor``.

Anything that cannot be compiled — an IR question on the element, a rule the executor
vocabulary cannot run, a wrong arity, an unknown input — becomes a ``pending`` node (D-6)
IN PLACE: no op, a typed :class:`~.enums.PendingReason`, the question, the element's
evidence, the kind it is expected to become, and the same in/out edges a real node would
have. Its output name is the one the real skill will have, so downstream ops are already
wired to it and nothing re-wires when it is answered. Step / pending node id = IR element
id. Deterministic (same IR + samples ⇒ identical result), no I/O, no model call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .._analysis_grounding import emails_in
from .._device_map import build_map_group, iterate_of, param_proposals, param_set_proposal
from .._intake_build_parts import build_report_skill_for
from .._mcp_compose import compose_tail
from .._op_columns import columns_after_op
from .._skill_factory import op_to_skill
from ...tools.mcp_policy import ACTION_FLOOR_LEVEL, assert_approval_ancestor
from .._source_adapter import build_source_skill, source_descriptor
from . import metrics as ir_metrics
from .compile_rules import UNKNOWN, RuleNotCompilable, Schema, compile_rule_ir, schema_from_sample
from .enums import KEY_NORMALIZERS, PENDING, IrElement, PendingReason

#: Step kind → (skill_type, op label, executor op kind of the step's first op).
_STEP_SKILL: dict[str, tuple[str, str, str]] = {
    "clean": ("transform", "transform", "transform"),
    "aggregate": ("transform", "aggregate", "aggregate"),
    "merge_concat": ("transform", "merge", "merge"),
    "join": ("transform", "merge", "merge"),
    "reconcile": ("reconcile", "reconcile", "reconcile"),
}
#: Platform-composed question per pending reason (D-15: never model text).
_QUESTION: dict[PendingReason, str] = {
    PendingReason.RULE_NOT_EXPRESSIBLE: "Bước '{name}' chưa chạy được như mô tả ({detail}). "
                                        "Anh/chị mô tả lại quy tắc này giúp em?",
    PendingReason.RULE_NEEDS_VALUES: "Bước '{name}' còn thiếu thông tin ({detail}). "
                                     "Anh/chị bổ sung giúp em?",
    PendingReason.SCHEMA_INVALID: "Bước '{name}' chưa đủ cấu trúc để dựng ({detail}).",
    PendingReason.EVIDENCE_MISSING: "Em chưa thấy chỗ anh/chị nói về '{name}'. Bước này có cần không?",
    PendingReason.RULE_NO_EFFECT: "Bước '{name}' chạy trên dữ liệu mẫu không thay đổi gì ({detail}).",
    PendingReason.COLUMN_MISSING: "Bước '{name}' nhắc tới cột không có trong dữ liệu ({detail}).",
    PendingReason.BUSINESS_CHECK_FAILED: "Bước '{name}' chưa khớp với cách anh/chị mô tả ({detail}).",
}


#: Graph-node ``data`` flag of a map group's concat fan-in (read by the dry run, D-7).
MAP_FAN_IN = "map_fan_in"


@dataclass
class CompiledDag:
    """``compile_ir`` result: the graph pieces T-8 assembles into a team proposal."""

    skill_specs: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    rule_questions: list[dict[str, Any]] = field(default_factory=list)
    governance_cards: list[dict[str, Any]] = field(default_factory=list)
    card_extra: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class _Stream:
    ref: str            # the output name a consumer reads
    node: str           # the node a consumer is wired from
    schema: Schema
    out_type: str = "table"


class _Pending(Exception):
    def __init__(self, reason: PendingReason, detail: str) -> None:
        super().__init__(detail)
        self.reason, self.detail = PendingReason(reason), detail


def _label(el: Mapping[str, Any]) -> str:
    return str(el.get("name") or el.get("id") or "")


def _evidence(el: Mapping[str, Any]) -> list[Any]:
    return list(el.get("evidence") or [])


class _Compiler:
    def __init__(self, ir: Mapping[str, Any], samples: Mapping[str, Mapping[str, Any]]) -> None:
        self.ir, self.samples, self.out = ir, samples, CompiledDag()
        self.streams: dict[str, _Stream] = {}
        self.map_sources: set[str] = set()   # sources compiled as a map group (fan-in inside)
        # One question per element decides its pending reason: the FIRST in IR order
        # (extraction's questions precede validation's — the T-5 contract). Later ones stay
        # in the IR for the clarify loop; they never override the first.
        self.asked: dict[str, Mapping[str, Any]] = {}
        for q in ir.get("questions") or []:
            if isinstance(q, Mapping):
                self.asked.setdefault(str(q.get("element_id")), q)
        self.params = [p.get("param") for p in ir.get("params") or []
                       if isinstance(p, Mapping) and isinstance(p.get("param"), Mapping)]

    # ── shared plumbing ──────────────────────────────────────────────────────────────
    def _edge(self, source: str, target: str) -> None:
        edge = {"id": f"e_{source}_{target}", "source": source, "target": target}
        if edge not in self.out.edges:
            self.out.edges.append(edge)

    def _tag(self, node: dict[str, Any], element_id: str) -> dict[str, Any]:
        node.setdefault("data", {})["ir_element"] = element_id
        return node

    def _pending(self, el: Mapping[str, Any], reason: PendingReason, detail: str, *,
                 expected_kind: str, wire_from: list[str]) -> str:
        eid = str(el["id"])
        asked = self.asked.get(eid)
        text = str(asked["text"]) if asked and asked.get("text") else \
            _QUESTION[reason].format(name=_label(el), detail=detail)[:300]
        self.out.nodes.append({
            "id": eid, "type": PENDING, "kind": PENDING, "status": PENDING,
            "reason": reason.value, "question": text, "ir_element": eid,
            "evidence": _evidence(el), "expected_kind": expected_kind,
            "data": {"label": _label(el), "desc": text[:120], "ir_element": eid}})
        for src in wire_from:
            self._edge(src, eid)
        self.out.rule_questions.append({
            "op_index": None, "kind": PENDING, "reason": reason.value, "rule": _label(el)[:300],
            "question": text, "element_id": eid})
        ir_metrics.record_pending(reason)
        return eid

    def kind_questions(self) -> None:
        """A question on a whole element KIND (``element_id`` = an :class:`IrElement` value:
        extraction got no valid answer for that kind) has no node to hold — it becomes a
        pending card on its own, so the person sees it and activation waits (D-6)."""
        kinds = {k.value for k in IrElement}
        for eid, q in self.asked.items():
            if eid in kinds:
                reason = PendingReason(q["reason"])
                self.out.rule_questions.append({
                    "op_index": None, "kind": PENDING, "reason": reason.value,
                    "rule": eid, "question": str(q.get("text") or ""), "element_id": eid})

    def _asked_reason(self, eid: str) -> PendingReason | None:
        q = self.asked.get(eid)
        return PendingReason(q["reason"]) if q else None

    # ── sources ──────────────────────────────────────────────────────────────────────
    def _source_schema(self, src: Mapping[str, Any]) -> Schema:
        sample = self.samples.get(str(src["id"])) or {}
        columns = sample.get("columns") or src.get("columns")
        return schema_from_sample(columns, sample.get("rows"))

    def source(self, index: int, src: Mapping[str, Any]) -> None:
        sid, acquire = str(src["id"]), str(src.get("acquire") or "")
        schema = self._source_schema(src)
        ref_out = f"{sid}_out"
        reason = self._asked_reason(sid)
        if reason is None and acquire not in ("upload", "device_recording"):
            reason, detail = PendingReason.RULE_NOT_EXPRESSIBLE, f"nguồn '{acquire}' chưa hỗ trợ"
        else:
            detail = ""
        if reason is not None:
            node = self._pending(src, reason, detail, expected_kind="fetch", wire_from=[])
            self.streams[sid] = _Stream(ref_out, node, schema)
            return
        ds: dict[str, Any] = {"name": _label(src),
                              "access_method": "device_recording" if acquire == "device_recording"
                              else "upload"}
        mapping = src.get("map_over") if acquire == "device_recording" else None
        if isinstance(mapping, Mapping):
            key = str(mapping["over_param"])
            label = next((str(p.get("label")) for p in self.params if p.get("key") == key), key)
            ds["iterate"] = {"key": key, "label": label,
                             "values": [str(v) for v in mapping.get("values") or []]}
        descriptor = source_descriptor(ds)
        iterate = iterate_of(ds)
        if iterate is not None:
            group = build_map_group(index, descriptor, iterate)
            parts = mapping.get("expected_parts") or len(iterate["rows"]) or None
            if parts:
                group.specs[1]["operations"][0]["params"]["expected_parts"] = int(parts)
            self.out.skill_specs.extend(group.specs)
            self.out.nodes.extend(self._tag(n, sid) for n in group.nodes)
            fan_in = next(n for n in group.nodes if n["id"] == group.output_node)
            fan_in["data"][MAP_FAN_IN] = True  # a server data node: dry-run on the sample
            self.map_sources.add(sid)
            for e in group.edges:
                self._edge(e["source"], e["target"])
            self.out.card_extra[group.body_id] = {
                "map_step_id": group.map_id,
                "param_set_proposal": param_set_proposal(group.map_id, iterate),
                "param_proposals": self._proposals(ds, iterate)}
            if not iterate["rows"]:
                self.out.rule_questions.append({
                    "op_index": None, "kind": "map_items", "reason": "items_missing",
                    "rule": _label(src)[:300], "map_step_id": group.map_id, "element_id": sid,
                    "question": (f"'{_label(src)}' cần chạy cho những {iterate['label']} nào? "
                                 "Anh/chị nhập danh sách (mỗi dòng một mục).")[:300]})
            self.streams[sid] = _Stream(group.output_ref, group.output_node, schema)
            return
        spec, node = build_source_skill(index, descriptor)
        self.out.skill_specs.append(spec)
        self.out.nodes.append(self._tag(node, sid))
        if acquire == "device_recording":
            proposals = self._proposals(ds, None)
            if proposals:
                self.out.card_extra[spec["skill_id"]] = {"param_proposals": proposals}
        self.streams[sid] = _Stream(spec["outputs"][0]["name"], node["id"], schema,
                                    spec["outputs"][0].get("type", "table"))

    def _proposals(self, ds: dict[str, Any], iterate: dict[str, Any] | None) -> list[dict]:
        """The map's iterate parameter (canonical factory) + the IR's typed parameters."""
        out = list(param_proposals(ds, iterate, None)) if iterate else []
        keys = {p.get("key") for p in out}
        out += [dict(p) for p in self.params if p.get("key") not in keys]
        return out

    # ── steps ────────────────────────────────────────────────────────────────────────
    def step(self, st: Mapping[str, Any]) -> None:
        sid, kind = str(st["id"]), str(st.get("kind") or "")
        skill_type, op_label, _first = _STEP_SKILL.get(kind, ("transform", "transform", ""))
        inputs = [str(i) for i in st.get("inputs") or []]
        known = [self.streams[i] for i in inputs if i in self.streams]
        wire_from = [s.node for s in known]
        first = known[0] if known else None
        try:
            reason = self._asked_reason(sid)
            if reason is not None:
                raise _Pending(reason, "")
            if kind not in _STEP_SKILL:
                raise _Pending(PendingReason.SCHEMA_INVALID, f"loại bước '{kind}'")
            if len(known) != len(inputs) or not inputs:
                missing = [i for i in inputs if i not in self.streams]
                raise _Pending(PendingReason.SCHEMA_INVALID, f"đầu vào chưa có: {missing}")
            if kind == "merge_concat" and len(inputs) == 1 and inputs[0] in self.map_sources:
                self.streams[sid] = known[0]  # "gộp N file" = the map's own concat fan-in
                return
            ops, schema = self._ops(st, kind, known)
        except _Pending as exc:
            self._pending(st, exc.reason, exc.detail, expected_kind=skill_type, wire_from=wire_from)
            passthrough = first.schema if first and len(known) == 1 else Schema()
            self.streams[sid] = _Stream(f"{sid}_out", sid, passthrough)
            return
        refs = [s.ref for s in known]
        head_id, head_kind, head_params = f"op_{sid}_0", ops[0][0], ops[0][1]
        head: dict[str, Any] = {"id": head_id, "kind": head_kind, "params": head_params,
                                "input_ref": refs if head_kind == "merge" else refs[0]}
        if head_kind == "reconcile":
            head["params"] = {**head_params, "left_ref": refs[0], "right_ref": refs[1]}
            head.pop("input_ref")
        desc = _label(st)
        spec, node = op_to_skill(
            sid, head, skill_type=skill_type, op_label=op_label,
            mission=desc or f"Bước {kind}.", node_desc=(desc or f"Bước {kind}")[:120],
            input_refs=refs, upstream_types={s.ref: s.out_type for s in known},
            node_type="reconcile" if skill_type == "reconcile" else "transform")
        prev = head_id
        for i, (op_kind, params) in enumerate(ops[1:], start=1):
            spec["operations"].append({"id": f"op_{sid}_{i}", "kind": op_kind,
                                       "input_ref": prev, "params": params})
            prev = f"op_{sid}_{i}"
        self.out.skill_specs.append(spec)
        self.out.nodes.append(self._tag(node, sid))
        for src in wire_from:
            self._edge(src, sid)
        self.streams[sid] = _Stream(spec["outputs"][0]["name"], sid, schema)

    def _ops(self, st: Mapping[str, Any], kind: str, known: list[_Stream],
             ) -> tuple[list[tuple[str, dict[str, Any]]], Schema]:
        arity = {"clean": (1, 1), "aggregate": (1, 1), "join": (2, 2), "reconcile": (2, 2),
                 "merge_concat": (2, None)}[kind]
        if len(known) < arity[0] or (arity[1] is not None and len(known) > arity[1]):
            raise _Pending(PendingReason.SCHEMA_INVALID,
                           f"bước '{kind}' cần {arity[0]} nguồn vào, nhận {len(known)}")
        head: list[tuple[str, dict[str, Any]]] = []
        if kind in ("clean", "aggregate"):
            schema = known[0].schema
        elif kind == "merge_concat":
            head = [("merge", {"mode": "concat", "expected_parts": len(known),
                               "on_missing_part": "fail"})]
            schema = self._after(head[0], known)
        elif kind == "join":
            spec = st.get("join") or {}
            if not spec:
                raise _Pending(PendingReason.RULE_NEEDS_VALUES, "chưa nêu cột ghép")
            norms = self._normalizers(spec)
            head = [("merge", {"mode": "join", "left_on": list(spec["left_on"]),
                               "right_on": list(spec["right_on"]), "join_how": spec["how"],
                               **({"key_normalize": norms} if norms else {})})]
            self._need(known[0].schema, spec["left_on"])
            self._need(known[1].schema, spec["right_on"])
            schema = self._joined(known, spec)
        else:
            spec = st.get("reconcile") or {}
            if not spec:
                raise _Pending(PendingReason.RULE_NEEDS_VALUES, "chưa nêu khoá đối soát")
            norms = self._normalizers(spec)
            params: dict[str, Any] = {"key": list(spec["keys"]),
                                      "compare_fields": list(spec["compare_fields"]),
                                      "tolerance": spec.get("tolerance", 0)}
            if norms:
                params["key_normalize"] = norms
            for s in known:
                self._need(s.schema, [*spec["keys"], *spec["compare_fields"]])
            head = [("reconcile", params)]
            schema = self._after(head[0], known)
        rule = st.get("rule")
        if rule is None:
            if not head:
                raise _Pending(PendingReason.RULE_NEEDS_VALUES, "chưa có quy tắc")
            return head, schema
        try:
            compiled = compile_rule_ir(rule, schema)
        except RuleNotCompilable as exc:
            raise _Pending(exc.reason, exc.detail) from exc
        return head + compiled.ops, compiled.schema

    @staticmethod
    def _normalizers(spec: Mapping[str, Any]) -> list[str]:
        norms = [str(n) for n in spec.get("key_normalize") or []]
        unknown = [n for n in norms if n not in KEY_NORMALIZERS]
        if unknown:
            raise _Pending(PendingReason.RULE_NOT_EXPRESSIBLE, f"cách chuẩn hoá khoá {unknown}")
        return norms

    @staticmethod
    def _need(schema: Schema, names: Any) -> None:
        missing = [n for n in names or [] if schema.columns is not None and n not in schema.columns]
        if missing:
            raise _Pending(PendingReason.COLUMN_MISSING, f"cột {missing}")

    @staticmethod
    def _after(op: tuple[str, dict[str, Any]], known: list[_Stream]) -> Schema:
        cols = columns_after_op({"kind": op[0], "params": op[1]},
                                [s.schema.columns or [] for s in known])
        types: dict[str, str] = {}
        formats: dict[str, str | None] = {}
        for s in known:  # a column typed differently by two inputs is no longer typed
            for c, t in s.schema.types.items():
                fmt = s.schema.formats.get(c)
                same = types.get(c, t) == t and formats.get(c, fmt) == fmt
                types[c], formats[c] = (t, fmt) if same else (UNKNOWN, None)
        if cols is None or any(s.schema.columns is None for s in known):
            return Schema()
        return Schema(cols, {c: types.get(c, UNKNOWN) for c in cols},
                      {c: f for c, f in formats.items() if c in cols and f})

    def _joined(self, known: list[_Stream], spec: Mapping[str, Any]) -> Schema:
        left, right = known[0].schema, known[1].schema
        if left.columns is None or right.columns is None:
            return Schema()
        shared = (set(left.columns) & set(right.columns)) - (set(spec["left_on"]) & set(spec["right_on"]))
        if shared:  # pandas suffixes these — not stated exactly, so not stated at all
            return Schema()
        return self._after(("merge", {"mode": "concat"}), known)

    # ── outputs + governance ─────────────────────────────────────────────────────────
    def outputs(self) -> list[str]:
        outs = [o for o in self.ir.get("outputs") or [] if isinstance(o, Mapping)]
        report_nodes: list[str] = []
        for i, out in enumerate(outs):
            stream = self.streams.get(str(out.get("input")))
            if stream is None or self._asked_reason(str(out["id"])) is not None:
                reason = self._asked_reason(str(out["id"])) or PendingReason.SCHEMA_INVALID
                report_nodes.append(self._pending(
                    out, reason, f"đầu vào '{out.get('input')}'", expected_kind="report",
                    wire_from=[stream.node] if stream else []))
                continue
            spec, node = build_report_skill_for(
                {"name": _label(out), "format": out.get("format"),
                 **({"columns": list(out["columns"])} if out.get("columns") else {})},
                stream.ref, index=None if len(outs) == 1 else i, input_type=stream.out_type)
            self.out.skill_specs.append(spec)
            self.out.nodes.append(self._tag(node, str(out["id"])))
            self._edge(stream.node, node["id"])
            report_nodes.append(node["id"])
        return report_nodes

    def governance(self, after: list[str]) -> None:
        """Approvals sit where the teacher put them (R-8, D-9): ``Approval.before_step`` names
        the element the person approves BEFORE — the gate is wired between that element's
        entry node(s) and every node feeding them, so every path into it waits. An approval
        whose ``before_step`` compiles to no node (or that carries a question) is a pending
        node (D-6) ahead of the notify. ``compose_tail`` stays the one card/node factory;
        the notify follows the reports (or the pending approvals) as before."""
        approvals = [a for a in self.ir.get("approvals") or [] if isinstance(a, Mapping)]
        notes = [n for n in self.ir.get("notifications") or [] if isinstance(n, Mapping)]
        placed: list[tuple[Mapping[str, Any], list[str]]] = []
        tail: list[str] = []
        for apr in approvals:
            aid, target = str(apr["id"]), str(apr.get("before_step") or "")
            reason = self._asked_reason(aid)
            entries = self._entries(target) if reason is None else []
            if reason is None and entries:
                placed.append((apr, entries))
                continue
            tail.append(self._pending(apr, reason or PendingReason.SCHEMA_INVALID,
                                      f"duyệt trước '{target}'", expected_kind="approval",
                                      wire_from=after))
        gates = [{"role": str(a.get("approver") or "quản lý"), "required_action": "phê duyệt"}
                 for a, _ in placed]
        cards, nodes, _chain = compose_tail(gates, [], [])  # wiring is per before_step below
        for (apr, entries), node in zip(placed, nodes):
            self.out.nodes.append(self._tag(node, str(apr["id"])))
            self._gate_before(node["id"], entries)
        self.out.governance_cards.extend(cards)
        if notes:
            extras = [e for n in notes for r in n.get("recipients") or [] for e in emails_in(r)]
            n_cards, n_nodes, n_edges = compose_tail(
                [], tail or after, [], notify={"extras": list(dict.fromkeys(extras))})
            self.out.governance_cards.extend(n_cards)
            self.out.nodes.extend(self._tag(n, str(notes[0]["id"])) for n in n_nodes)
            for e in n_edges:
                self._edge(e["source"], e["target"])
        self._prove_gates([(node["id"], entries) for (_, entries), node in zip(placed, nodes)])

    def _entries(self, element_id: str) -> list[str]:
        """Entry node(s) of an IR element: its nodes no other node of the same element feeds
        (a mapped source = its map/body head; a step / output / pending = its one node)."""
        own = [str(n["id"]) for n in self.out.nodes
               if str(n.get("ir_element") or (n.get("data") or {}).get("ir_element")) == element_id]
        inner = {e["target"] for e in self.out.edges if e["source"] in own and e["target"] in own}
        return [n for n in own if n not in inner]

    def _gate_before(self, gate: str, entries: list[str]) -> None:
        """Re-route every edge into ``entries`` (from outside them) through ``gate``."""
        incoming = [e for e in self.out.edges if e["target"] in entries and e["source"] not in entries]
        self.out.edges = [e for e in self.out.edges if e not in incoming]
        for src in dict.fromkeys(e["source"] for e in incoming):
            self._edge(src, gate)
        for entry in entries:
            self._edge(gate, entry)

    def _prove_gates(self, placed: list[tuple[str, list[str]]]) -> None:
        """Fail loud unless each gate is an approval ancestor of its entries (the ONE
        approval-ancestor proof, ``mcp_policy.assert_approval_ancestor``, at the action floor)
        AND dominates them: no root reaches an entry once the gate is removed."""
        parents: dict[str, list[str]] = {str(n["id"]): [] for n in self.out.nodes}
        for e in self.out.edges:
            parents.setdefault(e["target"], []).append(e["source"])
        kinds = {str(n["id"]): str(n.get("type")) for n in self.out.nodes}
        assert_approval_ancestor(
            {"steps": [{"id": i, "type": kinds.get(i), "depends_on": p} for i, p in parents.items()]},
            levels={e: ACTION_FLOOR_LEVEL for _, entries in placed for e in entries})
        for gate, entries in placed:
            seen = {i for i, p in parents.items() if not p and i != gate}
            frontier = list(seen)
            while frontier:
                cur = frontier.pop()
                for e in self.out.edges:
                    if e["source"] == cur and e["target"] != gate and e["target"] not in seen:
                        seen.add(e["target"])
                        frontier.append(e["target"])
            if seen & set(entries):
                raise ValueError(f"approval {gate!r} does not gate every path into {entries}")

def compile_ir(ir: Mapping[str, Any],
               samples: Mapping[str, Mapping[str, Any]] | None = None) -> CompiledDag:
    """Compile a (validated) Process IR into ``(skill_specs, nodes, edges, rule_questions)``
    + governance cards + per-source card extras. ``samples`` = ``{source id: {columns, rows}}``
    (the sample rows type the columns; absent ⇒ ``Source.columns`` with unknown types).

    Elements compile in IR order: sources, steps (each step may read only earlier sources /
    steps), outputs, then governance: each approval before its ``before_step`` element, the
    notify after the reports (or after the terminal steps when the teacher named no output —
    R-8b: no invented report)."""
    c = _Compiler(ir, samples or {})
    for i, src in enumerate(s for s in ir.get("sources") or [] if isinstance(s, Mapping)):
        c.source(i, src)
    for st in (s for s in ir.get("steps") or [] if isinstance(s, Mapping)):
        c.step(st)
    after = c.outputs()
    if not after:  # the data sinks: stream ends nothing else reads
        consumed = {e["source"] for e in c.out.edges}
        after = list(dict.fromkeys(s.node for s in c.streams.values() if s.node not in consumed))
    if ir.get("approvals") or ir.get("notifications"):
        c.governance(after)
    c.kind_questions()
    return c.out


__all__ = ["MAP_FAN_IN", "CompiledDag", "compile_ir"]
