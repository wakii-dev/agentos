"""Process IR → workflow graph (spec teach-compose-v2 R-4, R-5, D-5, D-6).

Harness mapping (rules §0): **Orchestration** — a pure function that wires the typed IR into
the same skill graph the v1 composer produces, through the SAME factories:

* sources → ``_source_adapter.build_source_skill`` (upload / device download) or, for a
  source repeated per item (``map_over``), ``_device_map.build_map_group`` (device body +
  ``map`` node + ``merge`` concat), with the typed parameter proposals of the device step
  (a one-input ``merge_concat`` over that map IS its concat fan-in: ``CompiledDag.folded``);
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

from ...operations._report_projection import apply_column_map
from .._analysis_grounding import emails_in
from .._device_map import build_map_group, iterate_of, param_proposals, param_set_proposal
from .._intake_build_parts import build_report_skill_for
from .._mcp_compose import compose_tail
from .._op_columns import RECONCILE_STATUS_COLUMN
from .._skill_factory import op_to_skill
from ...tools.mcp_policy import ACTION_FLOOR_LEVEL, assert_approval_ancestor
from .._source_adapter import build_source_skill, source_descriptor
from . import metrics as ir_metrics
from .explain_copy import OUTCOME_WORDS
from .compile_rules import Schema, schema_from_sample
from .compile_steps import Pending as _Pending, Stream as _Stream, step_ops
from .enums import PENDING, IrElement, PendingReason
from .ground_columns import Pairing, plan_step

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


#: Copy (vi) of a system-read source without a tool (G-X, D-15: platform copy).
_ACQUIRE_QUESTION = ("Nguồn «{name}» đọc qua hệ thống ({detail}) nhưng chưa nêu công cụ nào để "
                     "đọc — anh/chị chọn công cụ hệ thống, hay đây là file tải từ trang/phần "
                     "mềm (tải lên file mẫu hoặc ghi lại thao tác tải trên máy)?")


def output_projection(columns: Any, have: list[str] | None) -> list[str]:
    """The report projection (G-O): the output's columns that the stream feeding it really
    carries (``have`` = its header; ``None`` = unknown, kept as named). A named column the
    stream lacks is either asked (the person named it, ``validate.column_issues``) or was
    never the person's (``output_column_unstated``, audit) — never a run-time failure."""
    named = [str(c) for c in columns or []]
    return named if have is None else [c for c in named if c in have]


def notification_recipients(note: Mapping[str, Any]) -> list[str]:
    """The addresses a Notification sends to beside the run owner (always notified): the
    e-mails in its recipients after policy (G-N) — read here for the notify AND its test."""
    return list(dict.fromkeys(e for r in note.get("recipients") or [] for e in emails_in(r)))


def _executor_named(column: str) -> bool:
    """A name the reconcile executor wrote, not the person (``X_left``/``X_right``/``_match``)."""
    return column == RECONCILE_STATUS_COLUMN or column.endswith(("_left", "_right"))


def labelled_columns(labels: Any, have: list[str] | None,
                     aliases: Mapping[str, list[str]] | None = None
                     ) -> tuple[list[Any], list[str]]:
    """An Output's columns in the person's words over the stream header ``have`` (AD-ORCH-3):
    the column of that name, else the ONE column a reconcile wrote for it (``aliases``),
    else — one label left, one status column — the status, worded as the Portal shows it.
    Returns ``(report columns, unmapped)``: label or ``{name, from[, map]}`` (built at the
    report); ``unmapped`` = labels left while an executor-named column is still unclaimed
    (the exam asks which is which — never a silent pass)."""
    named = [str(c) for c in labels or []]
    if have is None:
        return list(named), []
    picked: dict[str, Any] = {}
    claimed: set[str] = set()
    for label in named:
        cands = [label] if label in have else \
            [c for c in (aliases or {}).get(label, []) if c in have]
        if len(cands) == 1 and cands[0] not in claimed:
            claimed.add(cands[0])
            picked[label] = label if cands[0] == label else {"name": label, "from": cands[0]}
    left = [lbl for lbl in named if lbl not in picked]
    status = [c for c in have if c == RECONCILE_STATUS_COLUMN and c not in claimed]
    if len(left) == 1 and len(status) == 1 and not (aliases or {}).get(left[0]):
        claimed.add(status[0])
        picked[left[0]] = {"name": left[0], "from": status[0], "map": dict(OUTCOME_WORDS)}
        left = []
    open_cols = [c for c in have if _executor_named(c) and c not in claimed]
    return [picked[lbl] for lbl in named if lbl in picked], left if open_cols else []


def _reconcile_aliases(step: Mapping[str, Any], plan: Any) -> dict[str, list[str]]:
    """label → executor columns of a reconcile: compared pair ``(left, right)`` (right renamed
    to left before the merge) ⇒ ``left_left`` said ``left``, ``left_right`` said ``right``."""
    body = step.get("reconcile") or {}
    pairs = plan.compare if isinstance(plan, Pairing) else \
        [(str(c), str(c)) for c in body.get("compare_fields") or []]
    out: dict[str, list[str]] = {}
    for left, right in pairs:
        out.setdefault(left, []).append(f"{left}_left")
        out.setdefault(right, []).append(f"{left}_right")
    return out


def report_frame(dag: CompiledDag, output_id: str, frame: Any) -> Any:
    """``frame`` as Output ``output_id``'s compiled report writes it, through the executor's
    own projection — what the exam and the skill test grade is what the report delivers."""
    node = next((str(n["id"]) for n in dag.nodes
                 if (n.get("data") or {}).get("ir_element") == output_id), None)
    spec = next((s for s in dag.skill_specs if str(s.get("skill_id")) == node), None)
    if spec is None or str(spec.get("skill_type")) != "report":
        return frame
    params = (spec.get("operations") or [{}])[0].get("params") or {}
    out = apply_column_map(frame, params.get("column_map"))
    columns = [c for c in params.get("columns") or [] if c in out.columns]
    return out[columns] if params.get("columns") else out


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
    #: Output id → its labels no stream column answers (AD-ORCH-3, :func:`labelled_columns`).
    unmapped_columns: dict[str, list[str]] = field(default_factory=dict)
    #: Step id → the element whose node IS that step (a map's own concat fan-in, K1).
    folded: dict[str, str] = field(default_factory=dict)


def _label(el: Mapping[str, Any]) -> str:
    return str(el.get("name") or el.get("id") or "")


def _evidence(el: Mapping[str, Any]) -> list[Any]:
    return list(el.get("evidence") or [])


class _Compiler:
    def __init__(self, ir: Mapping[str, Any], samples: Mapping[str, Mapping[str, Any]]) -> None:
        self.ir, self.samples, self.out = ir, samples, CompiledDag()
        self.streams: dict[str, _Stream] = {}
        self.aliases: dict[str, dict[str, list[str]]] = {}  # stream → label → executor cols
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
                 expected_kind: str, wire_from: list[str], template: str | None = None) -> str:
        eid = str(el["id"])
        asked = self.asked.get(eid)
        text = str(asked["text"]) if asked and asked.get("text") else \
            (template or _QUESTION[reason]).format(name=_label(el), detail=detail)[:300]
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
        template = None
        if reason is None and acquire not in ("upload", "device_recording"):
            # G-X: the canonical system read (``_mcp_compose.build_mcp_read_skill``) needs a
            # catalog tool; the IR Source names none — ask which, never guess a tool.
            reason, template = PendingReason.SCHEMA_INVALID, _ACQUIRE_QUESTION
        if reason is not None:
            node = self._pending(src, reason, acquire if template else "",
                                 expected_kind="fetch", wire_from=[],
                                 template=template)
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
    def _plan(self, st: Mapping[str, Any]) -> Any:
        """The column plan of a reconcile / join (``ground_columns``) on the SAME inputs the
        business checks use: the source sample frames + the stream headers."""
        def columns(eid: str) -> list[str] | None:
            stream = self.streams.get(eid)
            return stream.schema.columns if stream else None
        return plan_step(st, self.ir, self.samples, columns)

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
                self.out.folded[sid] = inputs[0]
                return
            plan = self._plan(st)
            ops, schema = step_ops(st, kind, known, plan)
        except _Pending as exc:
            self._pending(st, exc.reason, exc.detail, expected_kind=skill_type, wire_from=wire_from)
            passthrough = first.schema if first and len(known) == 1 else Schema()
            self.streams[sid] = _Stream(f"{sid}_out", sid, passthrough)
            return
        refs = [s.ref for s in known]
        desc = _label(st)
        spec, node = op_to_skill(
            sid, ops[0], skill_type=skill_type, op_label=op_label,
            mission=desc or f"Bước {kind}.", node_desc=(desc or f"Bước {kind}")[:120],
            input_refs=refs, upstream_types={s.ref: s.out_type for s in known},
            node_type="reconcile" if skill_type == "reconcile" else "transform")
        spec["operations"].extend(ops[1:])
        self.out.skill_specs.append(spec)
        self.out.nodes.append(self._tag(node, sid))
        for src in wire_from:
            self._edge(src, sid)
        self.streams[sid] = _Stream(spec["outputs"][0]["name"], sid, schema)
        carried = _reconcile_aliases(st, plan) if kind == "reconcile" else \
            self.aliases.get(inputs[0], {}) if len(inputs) == 1 else {}
        self.aliases[sid] = {lbl: [c for c in cols if c in (schema.columns or [])]
                             for lbl, cols in carried.items()}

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
            columns, unmapped = labelled_columns(out.get("columns"), stream.schema.columns,
                                                 self.aliases.get(str(out.get("input"))))
            if unmapped:
                self.out.unmapped_columns[str(out["id"])] = unmapped
            spec, node = build_report_skill_for(
                {"name": _label(out), "format": out.get("format"),
                 **({"columns": columns} if columns else {})},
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
            extras = [e for n in notes for e in notification_recipients(n)]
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


__all__ = ["MAP_FAN_IN", "CompiledDag", "compile_ir", "labelled_columns",
           "notification_recipients", "output_projection", "report_frame"]
