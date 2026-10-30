"""Per-field evidence gate of the Process IR (spec teach-compose-v2 R-32, D-34) — anti-invention.

Harness mapping (rules §0): **Validation** + **Security**. Element-level evidence already
exists (``assemble._ground_evidence``). This gate goes down to every LEAF a model can invent
and classifies it (D-34, :class:`.enums.LeafKind`):

* **value** — Rule IR ``lit``, ``date_add.days``, ``reconcile.tolerance``, map values /
  ``expected_parts``, a parameter's ``default`` / ``min`` / ``max`` / ``enum_values``,
  recipients, approver, channel, output (file) name. Grounded ONLY by (a) a span of the
  instruction text of a teacher turn that belongs to the element (:func:`allowed_turns`) —
  located with :func:`.validate.locate`, amounts read with
  :func:`.business_checks.read_amounts`, a channel by its registry phrase
  (``governance._channel_in``) — or (b) a real sample cell ``{file, row, column}`` checked
  with ``assemble._cell_ok``. A number said in a turn routed to ANOTHER skill or to
  ``general`` / ``ambiguous`` never grounds this element (the trap numbers of D-37).
* **ref** — column names, element ids, the bound sample file, the iterated param key: a
  closed DATA vocabulary (headers, ids, files) ⇒ ``by: enum``. A ref outside it is not
  reverted here: :func:`.validate.validate_ir` already asks (``column_missing`` /
  ``dangling_reference``) — one owner per question. Names a rule DECLARES (``as``, ``to``,
  a param ``key``) ⇒ ``by: schema``.
* **structure** — node kinds, operators, ``keep``, ``how``, normalizer names, booleans,
  a governance-derived relative date: the schema's closed vocabulary ⇒ ``by: schema``;
  right or wrong is decided by the skill test on the sample rows + the teacher's lock.

Labels (``name`` of a source / step, a param ``label``) are display copy, not data the run
uses — not gated. Ids, letters, ``review``, ``evidence`` and the platform-composed members
(``template``, ``page_reader``, the run-file map) are platform-owned. Any OTHER key
is classified **value** (fail-closed: an unknown leaf needs evidence; a test pins that every
schema property is classified explicitly).

:func:`ground_edit` gates one edit (only the leaves it added or changed); :func:`audit`
re-checks a whole IR (plan → skills, and before the exam ⇒ ``IR_UNGROUNDED``). A value with
no evidence is reverted (an edited leaf) or set to ``null`` (an added leaf, a plan leaf) and
becomes ONE ``ir_field_ungrounded`` question on its element — degrade-to-resolvable, never a
silently invented number. Pure + deterministic, no LLM, no I/O.
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, NamedTuple, Sequence

from services.notifications.channels import CHANNEL_PHRASES

from .assemble import _cell_ok, attach_questions
from .business_checks import read_amounts
from .clarify import ops_between
from .enums import GroundingAudit, GroundingBy, IrEditSource, LeafKind, LessonErrorCode, \
    PendingReason, RouteKind
from .governance import _channel_in
from .metrics import record_ungrounded_field
from .prompts import PLATFORM_COMPOSED_FIELDS
from .validate import QUESTIONS, SECTIONS, locate, nfc, question, turn_parts

CODE = "ir_field_ungrounded"

#: Leaf classes by property name (all three IR contracts). ``name`` is a value only on an
#: output (the file the run writes); elsewhere it is a display label.
VALUE_KEYS = frozenset({"lit", "days", "tolerance", "values", "expected_parts", "default",
                        "min", "max", "enum_values", "recipients", "approver", "channel"})
REF_KEYS = frozenset({"col", "select_columns", "from", "group_by", "keys", "compare_fields",
                      "left_on", "right_on", "columns", "column", "inputs", "input", "after",
                      "before_step", "sample_file", "over_param"})
DECLARED_KEYS = frozenset({"as", "to", "key"})
STRUCTURE_KEYS = frozenset({"kind", "acquire", "how", "key_normalize", "cmp", "test", "op",
                            "fn", "keep", "normalizer", "run_date", "intent", "type", "mode",
                            "required", "format", "relative", "field", "step_seq",
                            "account_check", "file_kind", "required_columns",
                            "schema_version"})
LABEL_KEYS = frozenset({"label"})
#: Members only the PLATFORM composes (``prompts.PLATFORM_COMPOSED_FIELDS``, page_read_plan):
#: never offered to a model, so never a model leaf — the subtree is not walked. ``column``
#: stays a REF: the same name is a model-authored column reference elsewhere.
PLATFORM_COMPOSED_KEYS = frozenset(
    f for fields in PLATFORM_COMPOSED_FIELDS.values() for f in fields) - REF_KEYS
#: Platform-owned members — never a model leaf.
SKIP_KEYS = frozenset({"id", "letter", "review", "evidence"}) | PLATFORM_COMPOSED_KEYS
_ELEMENT_REF_KEYS = frozenset({"inputs", "input", "after", "before_step"})
_EXCLUDED_ROUTES = frozenset({RouteKind.GENERAL.value, RouteKind.AMBIGUOUS.value})


@dataclass(frozen=True)
class Leaf:
    path: str           # JSON Pointer in the IR
    key: str            # property the leaf sits under (list items inherit it)
    value: Any
    kind: LeafKind


@dataclass(frozen=True)
class UngroundedLeaf:
    """A value leaf no allowed turn and no sample cell supports (:func:`audit`)."""

    element_id: str
    path: str
    leaf: LeafKind
    value: Any


class GroundedEdit(NamedTuple):
    ir: dict[str, Any]
    grounding: list[dict[str, Any]]   # TeachSkillLoopGrounding items (IrEdit.grounding)
    questions: list[dict[str, Any]]   # ProcessIrQuestion items (ir_field_ungrounded)


class IrUngroundedError(RuntimeError):
    """The exam was asked on an IR that still holds value leaves without evidence (409)."""

    code = LessonErrorCode.IR_UNGROUNDED.value

    def __init__(self, leaves: Sequence[UngroundedLeaf]) -> None:
        super().__init__(f"{len(leaves)} IR value leaves without evidence")
        self.leaves = list(leaves)


# ── leaves ───────────────────────────────────────────────────────────────────────────

def _esc(token: Any) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def classify(key: str, value: Any, section: str) -> LeafKind | None:
    """Leaf class of ``value`` under property ``key`` (``None`` = label, not gated)."""
    if key == "name":
        return LeafKind.VALUE if section == "outputs" else None
    if key in LABEL_KEYS:
        return None
    if isinstance(value, bool) or key in STRUCTURE_KEYS:
        return LeafKind.STRUCTURE
    if key in REF_KEYS or key in DECLARED_KEYS:
        return LeafKind.REF
    return LeafKind.VALUE   # VALUE_KEYS and anything unknown (fail-closed)


def _walk(node: Any, path: str, key: str, section: str) -> Iterator[Leaf]:
    if isinstance(node, Mapping):
        for k, v in node.items():
            if k not in SKIP_KEYS:
                yield from _walk(v, f"{path}/{_esc(k)}", str(k), section)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}/{i}", key, section)
    elif node is not None:
        kind = classify(key, node, section)
        if kind is not None:
            yield Leaf(path, key, node, kind)


def element_leaves(el: Mapping[str, Any], section: str, base: str = "") -> list[Leaf]:
    """Every gated leaf of one element; paths are ``base`` + the pointer inside it."""
    return list(_walk(el, base, "", section))


def _find(ir: Mapping[str, Any], element_id: str) -> tuple[str, int, dict[str, Any]] | None:
    for section, _ in SECTIONS:
        for i, el in enumerate(ir.get(section) or []):
            if isinstance(el, dict) and el.get("id") == element_id:
                return section, i, el
    return None


# ── evidence ─────────────────────────────────────────────────────────────────────────

def allowed_turns(element: Mapping[str, Any], turn_index: Sequence[Mapping[str, Any]]
                  ) -> list[int]:
    """Turns that may ground ``element``: the turns routed to it (``turn_index.skill_ids``)
    plus its own evidence turns — except a turn routed to another skill or to ``general`` /
    ``ambiguous`` (D-34: another skill's numbers never ground this one)."""
    eid = element.get("id")
    owned, foreign = set(), set()
    for entry in turn_index or []:
        turn = entry.get("turn") if isinstance(entry, Mapping) else None
        if not isinstance(turn, int) or isinstance(turn, bool):
            continue
        ids = list(entry.get("skill_ids") or [])
        if eid in ids:
            owned.add(turn)
        elif ids or entry.get("route") in _EXCLUDED_ROUTES:
            foreign.add(turn)
    cited = {ev["turn"] for ev in element.get("evidence") or []
             if isinstance(ev, Mapping) and isinstance(ev.get("turn"), int)
             and not isinstance(ev.get("turn"), bool)}
    return sorted(owned | (cited - foreign))


def _number_forms(v: float) -> list[str]:
    if float(v).is_integer():
        n = int(abs(v))
        return list(dict.fromkeys([str(n), f"{n:,}".replace(",", "."), f"{n:,}"]))
    s = repr(abs(float(v)))
    return [s, s.replace(".", ",")]


def _bounded(text: str, start: int, end: int) -> bool:
    """The located span is a whole token: no letter/digit glued on, and not the head or
    tail of a grouped number (``5`` inside ``5.000`` / ``15``)."""
    before = text[start - 1] if start > 0 else " "
    after = text[end] if end < len(text) else " "
    nxt = text[end + 1] if end + 1 < len(text) else " "
    prev = text[start - 2] if start > 1 else " "
    return not before.isalnum() and not after.isalnum() \
        and not (after in ".," and nxt.isdigit()) and not (before in ".," and prev.isdigit())


def _locate_token(token: str, text: str) -> bool:
    offset = 0
    while offset <= len(text):
        span = locate(token, text[offset:])
        if span is None:
            return False
        a, b = span[0] + offset, span[1] + offset
        if _bounded(text, a, b):
            return True
        offset = a + 1
    return False


def _in_text(key: str, value: Any, text: str) -> bool:
    if key == "channel":
        return bool(_channel_in(text, {str(value): CHANNEL_PHRASES.get(str(value), ())}))
    if isinstance(value, (int, float)):
        target = abs(float(value))
        if any(abs(a - target) < 1e-9 or (pct and abs(a / 100 - target) < 1e-12)
               for a, pct in read_amounts(text)):
            return True
        return any(_locate_token(form, text) for form in _number_forms(value))
    return _locate_token(nfc(value).strip(), text)


def _same_cell(cell: Any, value: Any) -> bool:
    if cell is None or isinstance(cell, bool) or isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        if isinstance(cell, (int, float)):
            return abs(float(cell) - float(value)) < 1e-9
        text = nfc(cell).strip()
        negative = text.startswith("-")
        return negative == (value < 0) and text.lstrip("-") in _number_forms(value)
    return nfc(cell).strip().casefold() == nfc(value).strip().casefold() != ""


def value_evidence(key: str, value: Any, turns_allowed: Sequence[int], *,
                   turns: Sequence[str], samples: Sequence[Mapping[str, Any]]
                   ) -> dict[str, Any] | None:
    """Where ``value`` is grounded: ``{by: turn, turn}`` (instruction text of an allowed
    turn, never its pasted data) else ``{by: cell, file, row, column}`` else ``None``."""
    for turn in turns_allowed:
        parts = turn_parts(turns, turn)
        if parts and _in_text(key, value, parts[0]):
            return {"by": GroundingBy.TURN.value, "turn": turn}
    if key == "channel":
        return None
    for s in samples:
        if not isinstance(s, Mapping):
            continue
        columns = list(s.get("columns") or [])
        for r, row in enumerate(s.get("rows") or []):
            for c, cell in enumerate(row if isinstance(row, (list, tuple)) else []):
                if c < len(columns) and _same_cell(cell, value):
                    ev = {"file": s.get("file"), "row": r, "column": columns[c]}
                    if _cell_ok(ev, samples):
                        return {"by": GroundingBy.CELL.value, **ev}
    return None


def _vocabulary(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]]) -> set[str]:
    """The closed data vocabulary of refs: headers, element ids, files, param keys and every
    name a rule declares (``as`` / ``to``)."""
    words = {nfc(c) for s in samples if isinstance(s, Mapping) for c in s.get("columns") or []}
    words |= {nfc(s.get("file")) for s in samples if isinstance(s, Mapping)}
    for section, _ in SECTIONS:
        for el in ir.get(section) or []:
            if not isinstance(el, Mapping):
                continue
            words.add(nfc(el.get("id")))
            words |= {nfc(c) for c in el.get("columns") or []}
            words |= {nfc(lf.value) for lf in element_leaves(el, section)
                      if lf.key in DECLARED_KEYS}
    return words - {""}


def _ref_grounding(leaf: Leaf, vocab: set[str]) -> dict[str, Any] | None:
    if leaf.key in DECLARED_KEYS:
        return {"path": leaf.path, "leaf": leaf.kind.value, "by": GroundingBy.SCHEMA.value}
    if nfc(leaf.value) in vocab:
        return {"path": leaf.path, "leaf": leaf.kind.value, "by": GroundingBy.ENUM.value}
    return None   # validate_ir asks (column_missing / dangling_reference)


# ── edit gate ────────────────────────────────────────────────────────────────────────

def _canon(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def _tokens(path: str) -> list[str]:
    return [t.replace("~1", "/").replace("~0", "~") for t in path.split("/")[1:]]


def _get(node: Any, tokens: Sequence[str]) -> Any:
    for t in tokens:
        if isinstance(node, list) and t.isdigit() and int(t) < len(node):
            node = node[int(t)]
        elif isinstance(node, Mapping) and t in node:
            node = node[t]
        else:
            return _MISSING
    return node


_MISSING = object()


def _set(node: Any, tokens: Sequence[str], value: Any) -> None:
    parent = _get(node, tokens[:-1])
    last = tokens[-1]
    parent[int(last) if isinstance(parent, list) else last] = value


def _same_slot(before: Any, after: Any, tokens: Sequence[str]) -> bool:
    """``after``'s leaf at ``tokens`` is an EDIT of ``before``'s leaf (revert to it), not a
    new node sitting at an old position (null it). Inside a list item (a rule row step, a
    list literal) the item must be unchanged apart from this leaf; outside lists the path
    must simply have existed."""
    lists = [k for k in range(len(tokens)) if isinstance(_get(after, tokens[:k]), list)]
    if not lists:
        return _get(before, tokens) is not _MISSING
    k = lists[-1]
    if k == len(tokens) - 1:                            # the leaf is itself a list item
        lb, la, i = _get(before, tokens[:k]), _get(after, tokens[:k]), int(tokens[k])
        return isinstance(lb, list) and len(lb) == len(la) and i < len(lb) \
            and all(_canon(x) == _canon(y) for j, (x, y) in enumerate(zip(lb, la)) if j != i)
    item_b, old = _get(before, tokens[:k + 1]), _get(before, tokens)
    if item_b is _MISSING or old is _MISSING:
        return False
    item_a = copy.deepcopy(_get(after, tokens[:k + 1]))
    _set(item_a, tokens[k + 1:], old)
    return _canon(item_a) == _canon(item_b)


def _show(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int) and not isinstance(v, bool):
        return f"«{v:,}»".replace(",", ".")
    return f"«{v}»"


def _questions(ir: Mapping[str, Any], misses: Mapping[str, list[Any]]) -> list[dict[str, Any]]:
    """ONE ``ir_field_ungrounded`` question per element naming its values — id + copy from
    the one owner (``assemble.attach_questions`` / ``_QUESTION_TEXT``)."""
    issues = [question("ir_field_ungrounded", eid, PendingReason.IR_FIELD_UNGROUNDED,
                       values=list(dict.fromkeys(_show(v) for v in values)))
              for eid, values in misses.items() if values]
    return list(attach_questions({**ir, QUESTIONS: []}, issues)[QUESTIONS]) if issues else []


def ground_edit(before: Mapping[str, Any], after: Mapping[str, Any], *,
                turns: Sequence[str], turn_index: Sequence[Mapping[str, Any]],
                samples: Sequence[Mapping[str, Any]], target: str,
                source: str = IrEditSource.TEACHER_TURN.value) -> GroundedEdit:
    """Gate the leaves an edit of element ``target`` added or changed (D-34).

    ``before`` / ``after`` are whole IRs (``after`` = the model's re-extraction applied).
    Returns ``(after', grounding[], questions[])``: an ungrounded value leaf is reverted to
    its previous value (an edited leaf) or set to ``null`` (an added leaf) and named in one
    ``ir_field_ungrounded`` question. A value the element already held (moved, not new) is
    kept without a grounding entry — :func:`audit` stays its gate. ``source`` = the edit's
    ``IrEditSource`` (metric label)."""
    out = copy.deepcopy(dict(after))
    found_after, found_before = _find(out, target), _find(before, target)
    if found_after is None:
        return GroundedEdit(out, [], [])
    section, idx, el = found_after
    old = found_before[2] if found_before else None
    if not ops_between(section, idx, old, el):
        return GroundedEdit(out, [], [])
    base = f"/{section}/{idx}"
    old_leaves = {lf.path: lf for lf in element_leaves(old, section)} if old else {}
    held = Counter(_canon(lf.value) for lf in old_leaves.values() if lf.kind is LeafKind.VALUE)
    turns_ok = allowed_turns(el, turn_index)
    vocab = _vocabulary(out, samples)
    grounding: list[dict[str, Any]] = []
    misses: list[Any] = []
    for lf in element_leaves(el, section):
        prev = old_leaves.get(lf.path)
        if prev is not None and _canon(prev.value) == _canon(lf.value):
            continue                                    # unchanged leaf
        path = base + lf.path
        if lf.kind is LeafKind.STRUCTURE:
            grounding.append({"path": path, "leaf": lf.kind.value, "by": GroundingBy.SCHEMA.value})
            continue
        if lf.kind is LeafKind.REF:
            g = _ref_grounding(Leaf(path, lf.key, lf.value, lf.kind), vocab)
            grounding += [g] if g else []
            continue
        ev = value_evidence(lf.key, lf.value, turns_ok, turns=turns, samples=samples)
        if ev is not None:
            grounding.append({"path": path, "leaf": lf.kind.value, **ev})
        elif held[_canon(lf.value)] > 0:
            held[_canon(lf.value)] -= 1                 # carried over, not introduced
        else:
            tokens = _tokens(lf.path)
            keep = old is not None and prev is not None and _same_slot(old, el, tokens)
            _set(el, tokens, copy.deepcopy(prev.value) if keep else None)
            misses.append(lf.value)
            record_ungrounded_field(source, LeafKind.VALUE)
    return GroundedEdit(out, grounding, _questions(out, {target: misses}))


# ── whole-IR audit ───────────────────────────────────────────────────────────────────

def _audit(ir: Mapping[str, Any], turns: Sequence[str], turn_index: Sequence[Mapping[str, Any]],
           samples: Sequence[Mapping[str, Any]]) -> tuple[int, list[UngroundedLeaf]]:
    total, out = 0, []
    for section, _ in SECTIONS:
        for i, el in enumerate(ir.get(section) or []):
            if not isinstance(el, Mapping):
                continue
            turns_ok = allowed_turns(el, turn_index)
            for lf in element_leaves(el, section, f"/{section}/{i}"):
                if lf.kind is not LeafKind.VALUE:
                    continue
                total += 1
                if value_evidence(lf.key, lf.value, turns_ok, turns=turns, samples=samples) is None:
                    out.append(UngroundedLeaf(str(el.get("id")), lf.path, lf.kind, lf.value))
    return total, out


def audit(ir: Mapping[str, Any], *, turns: Sequence[str],
          turn_index: Sequence[Mapping[str, Any]], samples: Sequence[Mapping[str, Any]],
          stage: str | None = None) -> list[UngroundedLeaf]:
    """Every value leaf of ``ir`` without evidence (D-34). ``stage`` (``GroundingAudit``:
    ``plan_exit`` / ``exam``) labels the metric; ``None`` = a read-only check."""
    leaves = _audit(ir, turns, turn_index, samples)[1]
    if stage is not None:
        for lf in leaves:
            record_ungrounded_field(GroundingAudit(stage).value, lf.leaf)
    return leaves


def exam_grounding(ir: Mapping[str, Any], *, turns: Sequence[str],
                   turn_index: Sequence[Mapping[str, Any]],
                   samples: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """``ExamResult.grounding`` = ``{value_leaves, ungrounded}``; raises
    :class:`IrUngroundedError` (``IR_UNGROUNDED``, 409) when any value leaf is ungrounded."""
    total, leaves = _audit(ir, turns, turn_index, samples)
    for lf in leaves:
        record_ungrounded_field(GroundingAudit.EXAM.value, lf.leaf)
    if leaves:
        raise IrUngroundedError(leaves)
    return {"value_leaves": total, "ungrounded": 0}


def demote(ir: Mapping[str, Any], leaves: Sequence[UngroundedLeaf]
           ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Plan → skills (rules §8.6 "demote to null"): each leaf set to ``null`` + one
    ``ir_field_ungrounded`` question per element. Returns ``(ir', questions)``."""
    out = copy.deepcopy(dict(ir))
    misses: dict[str, list[Any]] = {}
    for lf in leaves:
        tokens = _tokens(lf.path)
        if _get(out, tokens) is not _MISSING:
            _set(out, tokens, None)
            misses.setdefault(lf.element_id, []).append(lf.value)
    return out, _questions(out, misses)


__all__ = ["CODE", "GroundedEdit", "IrUngroundedError", "Leaf", "UngroundedLeaf",
           "allowed_turns", "audit", "classify", "demote", "element_leaves", "exam_grounding",
           "ground_edit", "value_evidence"]
