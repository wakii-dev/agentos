"""IR step → executor ops of ONE skill (spec teach-compose-v2 R-4, D-4, D-6; split out of
:mod:`.compile_dag`, which wires the skills into the graph).

Harness mapping (rules §0): **Orchestration** — a step's ops are built deterministically from
the typed IR and the stream headers; every op carries its own ``id`` + data ref so several
ops of one step chain inside the skill (``input_ref`` = an earlier op id — the interpreter
contract ``_chain_normal_form`` also uses).

* ``clean`` / ``aggregate`` — the lowered Rule IR (:func:`.compile_rules.compile_rule_ir`);
* ``merge_concat`` — one ``merge`` concat over every input;
* ``join`` — the links grounded by :func:`.ground_columns.plan_join`: one ``merge`` join on
  ``join_key`` when every input carries the same key names (the executor folds N frames),
  else a chain of two-frame ``merge`` joins (``left_on`` / ``right_on``) in IR order;
* ``reconcile`` — the pairs grounded by :func:`.ground_columns.plan_reconcile`: a right-side
  ``transform`` ``rename`` bridging every differently-spelled paired column (the reconcile
  executor compares the SAME name on both sides), then ``reconcile``.

Anything that cannot be built raises :class:`Pending` (D-6 reason + detail). Pure, no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .._op_columns import columns_after_op
from .compile_rules import UNKNOWN, RuleNotCompilable, Schema, compile_rule_ir
from .enums import KEY_NORMALIZERS, PendingReason
from .ground_columns import Pairing

Op = dict[str, Any]


@dataclass
class Stream:
    ref: str            # the output name a consumer reads
    node: str           # the node a consumer is wired from
    schema: Schema
    out_type: str = "table"


class Pending(Exception):
    def __init__(self, reason: PendingReason, detail: str) -> None:
        super().__init__(detail)
        self.reason, self.detail = PendingReason(reason), detail


def normalizers(spec: Mapping[str, Any], extra: Sequence[str] = ()) -> list[str]:
    norms = list(dict.fromkeys([*(str(n) for n in spec.get("key_normalize") or []), *extra]))
    unknown = [n for n in norms if n not in KEY_NORMALIZERS]
    if unknown:
        raise Pending(PendingReason.RULE_NOT_EXPRESSIBLE, f"cách chuẩn hoá khoá {unknown}")
    return norms


def need(schema: Schema, names: Any) -> None:
    missing = [n for n in names or [] if schema.columns is not None and n not in schema.columns]
    if missing:
        raise Pending(PendingReason.COLUMN_MISSING, f"cột {missing}")


def after(op: tuple[str, dict[str, Any]], schemas: Sequence[Schema]) -> Schema:
    """The schema after ``op`` over ``schemas`` (a column typed differently by two inputs is
    no longer typed; an unknown input header ⇒ unknown)."""
    cols = columns_after_op({"kind": op[0], "params": op[1]}, [s.columns or [] for s in schemas])
    types: dict[str, str] = {}
    formats: dict[str, str | None] = {}
    for s in schemas:
        for c, t in s.types.items():
            fmt = s.formats.get(c)
            same = types.get(c, t) == t and formats.get(c, fmt) == fmt
            types[c], formats[c] = (t, fmt) if same else (UNKNOWN, None)
    if cols is None or any(s.columns is None for s in schemas):
        return Schema()
    return Schema(cols, {c: types.get(c, UNKNOWN) for c in cols},
                  {c: f for c, f in formats.items() if c in cols and f})


def _joined(left: Schema, right: Schema, left_on: Sequence[str], right_on: Sequence[str]
            ) -> Schema:
    if left.columns is None or right.columns is None:
        return Schema()
    shared = (set(left.columns) & set(right.columns)) - (set(left_on) & set(right_on))
    if shared:  # pandas suffixes these — not stated exactly, so not stated at all
        return Schema()
    return after(("merge", {"mode": "concat"}), [left, right])


def _renamed(schema: Schema, mapping: Mapping[str, str]) -> Schema:
    if schema.columns is None:
        return Schema()
    return Schema([mapping.get(c, c) for c in schema.columns],
                  {mapping.get(c, c): t for c, t in schema.types.items()},
                  {mapping.get(c, c): f for c, f in schema.formats.items()})


def _first_question(plan: Pairing | Sequence[Pairing]) -> None:
    links = [plan] if isinstance(plan, Pairing) else list(plan)
    for link in links:
        if link.questions:
            q = link.questions[0]
            raise Pending(q.reason or PendingReason.COLUMN_MISSING,
                          f"cột {list(q.detail.get('columns') or [])}")


def _join_ops(sid: str, spec: Mapping[str, Any], known: list[Stream],
              links: Sequence[Pairing] | None) -> tuple[list[Op], Schema]:
    refs = [s.ref for s in known]
    if links is None:  # a header is unknown: the names as written, two inputs only
        if len(known) != 2:
            raise Pending(PendingReason.SCHEMA_INVALID,
                          f"bước 'join' cần biết cột của {len(known)} bảng để ghép")
        norms = normalizers(spec)
        need(known[0].schema, spec["left_on"])
        need(known[1].schema, spec["right_on"])
        params = {"mode": "join", "left_on": list(spec["left_on"]),
                  "right_on": list(spec["right_on"]), "join_how": spec["how"],
                  **({"key_normalize": norms} if norms else {})}
        return [{"id": f"op_{sid}_0", "kind": "merge", "input_ref": refs, "params": params}], \
            _joined(known[0].schema, known[1].schema, spec["left_on"], spec["right_on"])
    _first_question(links)
    norms = normalizers(spec, [n for link in links for n in link.key_normalize])
    extra = {"key_normalize": norms} if norms else {}
    first = [lft for lft, _ in links[0].keys]
    if all([lft for lft, _ in link.keys] == first and all(lft == r for lft, r in link.keys)
           for link in links):  # one key spelled alike everywhere: the executor folds N frames
        schema = known[0].schema
        for s in known[1:]:
            schema = _joined(schema, s.schema, first, first)
        return [{"id": f"op_{sid}_0", "kind": "merge", "input_ref": refs,
                 "params": {"mode": "join", "join_key": first, "join_how": spec["how"],
                            **extra}}], schema
    ops: list[Op] = []
    schema, prev = known[0].schema, refs[0]
    for i, (link, nxt) in enumerate(zip(links, known[1:])):
        lon, ron = [lft for lft, _ in link.keys], [r for _, r in link.keys]
        ops.append({"id": f"op_{sid}_{i}", "kind": "merge", "input_ref": [prev, nxt.ref],
                    "params": {"mode": "join", "left_on": lon, "right_on": ron,
                               "join_how": spec["how"], **extra}})
        schema, prev = _joined(schema, nxt.schema, lon, ron), f"op_{sid}_{i}"
    return ops, schema


def _reconcile_ops(sid: str, spec: Mapping[str, Any], known: list[Stream],
                   plan: Pairing | None) -> tuple[list[Op], Schema]:
    left, right = known
    if plan is None:  # a header is unknown: the names as written
        keys, compare, renames, extra = list(spec["keys"]), list(spec["compare_fields"]), {}, ()
        for s in known:
            need(s.schema, [*keys, *compare])
    else:
        _first_question(plan)
        keys, compare = [lft for lft, _ in plan.keys], [lft for lft, _ in plan.compare]
        renames, extra = plan.right_renames(), plan.key_normalize
    norms = normalizers(spec, extra)
    ops: list[Op] = []
    right_ref, right_schema = right.ref, right.schema
    if renames:
        ops.append({"id": f"op_{sid}_0", "kind": "transform", "input_ref": right.ref,
                    "params": {"rules": [{"type": "rename", "map": dict(renames)}]}})
        right_ref, right_schema = f"op_{sid}_0", _renamed(right.schema, renames)
    params: dict[str, Any] = {"left_ref": left.ref, "right_ref": right_ref, "key": keys,
                              "compare_fields": compare, "tolerance": spec.get("tolerance", 0)}
    if norms:
        params["key_normalize"] = norms
    ops.append({"id": f"op_{sid}_{len(ops)}", "kind": "reconcile", "params": params})
    return ops, after(("reconcile", params), [left.schema, right_schema])


def step_ops(st: Mapping[str, Any], kind: str, known: list[Stream],
             plan: Pairing | list[Pairing] | None) -> tuple[list[Op], Schema]:
    """The ops of IR step ``st`` over its ``known`` input streams (+ the column ``plan`` of a
    reconcile / join) and the schema after them; raises :class:`Pending`."""
    sid = str(st["id"])
    arity = {"clean": (1, 1), "aggregate": (1, 1), "join": (2, None), "reconcile": (2, 2),
             "merge_concat": (2, None)}[kind]
    if len(known) < arity[0] or (arity[1] is not None and len(known) > arity[1]):
        raise Pending(PendingReason.SCHEMA_INVALID,
                      f"bước '{kind}' cần {arity[0]} nguồn vào, nhận {len(known)}")
    refs = [s.ref for s in known]
    ops: list[Op] = []
    if kind in ("clean", "aggregate"):
        schema = known[0].schema
    elif kind == "merge_concat":
        params = {"mode": "concat", "expected_parts": len(known), "on_missing_part": "fail"}
        ops = [{"id": f"op_{sid}_0", "kind": "merge", "input_ref": refs, "params": params}]
        schema = after(("merge", params), [s.schema for s in known])
    elif kind == "join":
        if not st.get("join"):
            raise Pending(PendingReason.RULE_NEEDS_VALUES, "chưa nêu cột ghép")
        ops, schema = _join_ops(sid, st["join"], known, plan)  # type: ignore[arg-type]
    else:
        if not st.get("reconcile"):
            raise Pending(PendingReason.RULE_NEEDS_VALUES, "chưa nêu khoá đối soát")
        ops, schema = _reconcile_ops(sid, st["reconcile"], known, plan)  # type: ignore[arg-type]
    rule = st.get("rule")
    if rule is None:
        if not ops:
            raise Pending(PendingReason.RULE_NEEDS_VALUES, "chưa có quy tắc")
        return ops, schema
    try:
        compiled = compile_rule_ir(rule, schema)
    except RuleNotCompilable as exc:
        raise Pending(exc.reason, exc.detail) from exc
    prev = ops[-1]["id"] if ops else refs[0]
    for kind_, params in compiled.ops:
        op_id = f"op_{sid}_{len(ops)}"
        ops.append({"id": op_id, "kind": kind_, "input_ref": prev, "params": params})
        prev = op_id
    return ops, compiled.schema


__all__ = ["Pending", "Stream", "after", "need", "normalizers", "step_ops"]
