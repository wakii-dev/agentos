"""Typed IR edits with provenance — the ONLY way a v3 lesson changes the Process IR (spec
teach-compose-v2 R-21, R-31, D-25, D-35).

Harness mapping (rules §0): **Governance** (every change is a typed, attributable record —
source, turn, evidence, actor, time, digest before/after — and a locked skill is immutable
to everything but an explicit, human-authorised review edit) + **Validation** (one apply
path: anchored patch, only-target-changed, lock rule, reference check, fail-loud).

* :func:`make` builds a ``TeachSkillLoopIrEdit`` from the IR before / after one change of
  ONE element: ``patch`` = RFC-6902 ops (``clarify.ops_between`` for the element + a
  ``/questions`` replace when the target's questions moved), digests = ``exam.ir_digest``.
* :func:`apply` applies one edit: stale ``before_digest`` ⇒ :class:`IrEditStale`; patch paths
  re-anchored on ``element_id`` (an edit's path indexes the document it was made on — a
  wiring confirmation's second edit stays valid after the first); review-only ops may write
  only ``review``; ``lock`` / ``unlock`` need ``authorized=True`` (a Portal click or the
  teacher's confirmation — never model output, D-35); ``steps`` are re-ordered with
  ``wiring_checks.order_steps`` after an input change (compile order = list order, D-5);
  ``clarify.assert_only_target_changed`` (``keep_locked``) + the D-35 rule
  (``lesson_state.assert_locked_untouched``) + no new dangling reference — else refused whole.
* :func:`commit` applies a batch in ``seq`` order to a ``process_ir`` state and keeps the
  lesson bookkeeping in the SAME state (so it lands in the same ``mutate_draft`` save): a
  lock writes ``loop.skills[id].element_digest``; a removal clears every loop reference to
  the skill; an added skill raises ``letter_high_water`` (a letter is never reused); an
  ``unused_step_output`` question whose step the batch wired into the flow is closed (K3).

Pure: no model, no I/O.
"""
from __future__ import annotations

import copy
from typing import Any, Iterable, Mapping, Sequence

from . import lesson_state
from .assemble import letter_index, question_id, skill_letter, upgrade_ir
from .clarify import assert_only_target_changed, ops_between
from .enums import SKILL_SECTIONS, IrEditOp, IrEditSource, SkillState
from .exam import ir_digest
from .validate import QUESTIONS, SECTIONS, dead_end_steps, reference_issues, schema_issues
from .wiring_checks import order_steps

#: Ops that touch ``review`` only (D-25).
REVIEW_OPS = frozenset({IrEditOp.LOCK, IrEditOp.UNLOCK, IrEditOp.INVALIDATE})
#: Review ops a person must authorise (click / confirmed question, D-35).
HUMAN_OPS = frozenset({IrEditOp.LOCK, IrEditOp.UNLOCK})
#: Reference findings an edit may never introduce (fail-loud, not a question).
_REF_CODES = frozenset({"dangling_reference", "forward_reference", "duplicate_id"})
_SECTION_NAMES = frozenset(s for s, _ in SECTIONS)


class IrEditInvalid(ValueError):
    """An edit that cannot be applied as typed (named, nothing applied)."""

    code = "IR_EDIT_INVALID"


class IrEditStale(IrEditInvalid):
    """The IR moved since the edit was made (``before_digest`` differs) → re-plan."""

    code = "IR_EDIT_STALE"


# ── lookup + review values ──────────────────────────────────────────────────────────

def position(ir: Mapping[str, Any], element_id: str) -> tuple[str, int] | None:
    for section, _ in SECTIONS:
        for i, el in enumerate(ir.get(section) or []):
            if isinstance(el, Mapping) and el.get("id") == element_id:
                return section, i
    return None


def element(ir: Mapping[str, Any], element_id: str) -> dict[str, Any] | None:
    pos = position(ir, element_id)
    return dict(ir[pos[0]][pos[1]]) if pos else None


def is_locked(el: Mapping[str, Any] | None) -> bool:
    return isinstance(el, Mapping) and (el.get("review") or {}).get("state") \
        == SkillState.LOCKED.value


def locked_review(test_digest: str, actor: str, at: str) -> dict[str, Any]:
    """``review`` of a skill the teacher locked on test ``test_digest`` (D-22)."""
    return {"state": SkillState.LOCKED.value, "test_digest": test_digest, "locked_at": at,
            "locked_by": actor}


def open_review(stale_reason: str | None = None) -> dict[str, Any]:
    """``review`` of a skill back to ``proposed`` (with why, when it left ``locked``)."""
    return {"state": SkillState.PROPOSED.value,
            **({"stale_reason": stale_reason} if stale_reason else {})}


def next_seq(patches: Iterable[Any]) -> int:
    """The next ``seq`` of a session (v2 clarify records carry none)."""
    seqs = [p["seq"] for p in patches or [] if isinstance(p, Mapping)
            and isinstance(p.get("seq"), int) and not isinstance(p.get("seq"), bool)]
    return max(seqs, default=0) + 1


def next_letter(ir: Mapping[str, Any], loop: Mapping[str, Any]) -> str:
    """The letter of a NEW skill: after every letter the IR holds and the lesson ever gave
    (``letter_high_water``) — a removed skill's letter is never reused (D-21)."""
    used = [letter_index(el["letter"]) for s in SKILL_SECTIONS for el in ir.get(s) or []
            if isinstance(el, Mapping) and isinstance(el.get("letter"), str)]
    if isinstance(loop.get("letter_high_water"), str):
        used.append(letter_index(loop["letter_high_water"]))
    return skill_letter(max(used, default=-1) + 1)


# ── building an edit ─────────────────────────────────────────────────────────────────

def diff(before: Mapping[str, Any], after: Mapping[str, Any], element_id: str
         ) -> list[dict[str, Any]]:
    """RFC-6902 ops turning ``before`` into ``after`` for ONE element (paths of ``before``;
    an added element appends with ``/<section>/-``) + ``/questions`` when they moved."""
    was, now = position(before, element_id), position(after, element_id)
    if was is None and now is None:
        raise IrEditInvalid(f"element {element_id!r} is in neither IR")
    section = (was or now)[0]
    old = before[section][was[1]] if was else None
    new = after[section][now[1]] if now else None
    ops = [{"op": "add", "path": f"/{section}/-", "value": copy.deepcopy(new)}] if was is None \
        else ops_between(section, was[1], old, new)
    if list(before.get(QUESTIONS) or []) != list(after.get(QUESTIONS) or []):
        ops.append({"op": "replace", "path": f"/{QUESTIONS}",
                    "value": copy.deepcopy(list(after.get(QUESTIONS) or []))})
    return ops


def make(op: IrEditOp | str, element_id: str, before: Mapping[str, Any],
         after: Mapping[str, Any], *, seq: int, source: IrEditSource | str, actor: str,
         at: str | None = None, turn: int | None = None,
         evidence: Sequence[Mapping[str, Any]] = (),
         grounding: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """A ``TeachSkillLoopIrEdit`` for the change ``before`` → ``after`` of ``element_id``."""
    op = IrEditOp(op)
    return {"seq": int(seq), "op": op.value, "element_id": element_id,
            "patch": diff(before, after, element_id), "before_digest": ir_digest(before),
            "after_digest": ir_digest(after), "source": IrEditSource(source).value,
            "turn": turn, "evidence": [{"turn": int(e["turn"]), "quote": str(e["quote"])}
                                       for e in evidence],
            "actor": actor or "system", "at": at or lesson_state.now_iso(),
            "grounding": [] if op in REVIEW_OPS else [dict(g) for g in grounding]}


def review_edit(ir: Mapping[str, Any], element_id: str, op: IrEditOp | str,
                review: Mapping[str, Any], *, seq: int, source: IrEditSource | str,
                actor: str, at: str | None = None) -> dict[str, Any]:
    """A review-only edit (lock / unlock / invalidate) setting ``review`` of the skill:
    its patch is one op on ``/<section>/<i>/review``."""
    op = IrEditOp(op)
    if op not in REVIEW_OPS:
        raise IrEditInvalid(f"{op.value} is not a review edit")
    pos = position(ir, element_id)
    if pos is None:
        raise IrEditInvalid(f"no skill {element_id!r}")
    edit = make(op, element_id, ir, ir, seq=seq, source=source, actor=actor, at=at)
    edit["patch"] = [{"op": "replace" if "review" in ir[pos[0]][pos[1]] else "add",
                      "path": f"/{pos[0]}/{pos[1]}/review", "value": dict(review)}]
    return edit


# ── applying an edit ─────────────────────────────────────────────────────────────────

def _anchor(path: str, ir: Mapping[str, Any], element_id: str) -> list[str]:
    tokens = [t.replace("~1", "/").replace("~0", "~") for t in path.split("/")[1:]]
    if not tokens or (tokens[0] not in _SECTION_NAMES and tokens != [QUESTIONS]):
        raise IrEditInvalid(f"patch path outside the IR elements: {path}")
    if tokens[0] in _SECTION_NAMES and len(tokens) > 1 and tokens[1] != "-":
        pos = position(ir, element_id)
        if pos is None or pos[0] != tokens[0]:
            raise IrEditInvalid(f"patch path {path} is not on element {element_id!r}")
        tokens[1] = str(pos[1])
    return tokens


def _patch(doc: dict[str, Any], op: Mapping[str, Any], element_id: str) -> None:
    tokens = _anchor(str(op.get("path") or ""), doc, element_id)
    kind = op.get("op")
    parent: Any = doc
    for t in tokens[:-1]:
        parent = parent[int(t)] if isinstance(parent, list) else parent.setdefault(t, {})
    last = tokens[-1]
    if isinstance(parent, list):
        if kind == "add" and last == "-":
            parent.append(copy.deepcopy(op["value"]))
        elif kind == "add":
            parent.insert(int(last), copy.deepcopy(op["value"]))
        elif kind == "replace":
            parent[int(last)] = copy.deepcopy(op["value"])
        elif kind == "remove":
            parent.pop(int(last))
        else:
            raise IrEditInvalid(f"patch op {kind!r} not supported")
    elif kind in ("add", "replace"):
        parent[last] = copy.deepcopy(op["value"])
    elif kind == "remove":
        parent.pop(last)
    else:
        raise IrEditInvalid(f"patch op {kind!r} not supported")


def _review_only(edit: Mapping[str, Any]) -> bool:
    return all(str(o.get("path", "")).rstrip("/").endswith("/review")
               and str(o.get("path", "")).count("/") == 3 for o in edit["patch"])


def apply(ir: Mapping[str, Any], edit: Mapping[str, Any], *, authorized: bool = False,
          order: bool = True) -> dict[str, Any]:
    """The IR after ``edit`` (module docstring). Raises :class:`IrEditStale`,
    :class:`IrEditInvalid`, ``lesson_state.LockedElementTouched`` — nothing applied."""
    before = upgrade_ir(ir)
    op, eid, source = IrEditOp(edit["op"]), str(edit["element_id"]), edit["source"]
    if edit.get("before_digest") != ir_digest(before):
        raise IrEditStale(f"edit {edit.get('seq')} was made on another IR version")
    if op in REVIEW_OPS and not _review_only(edit):
        raise IrEditInvalid(f"{op.value} may write `review` only")
    if op in HUMAN_OPS and not authorized:
        raise lesson_state.LockedElementTouched([eid], f"{op.value} needs a person")
    if op is IrEditOp.INVALIDATE and IrEditSource(source) in lesson_state.MODEL_SOURCES:
        raise IrEditInvalid("invalidate is a platform edit (upstream_change)")
    after = copy.deepcopy(before)
    try:
        for patch_op in edit["patch"]:
            _patch(after, patch_op, eid)
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise IrEditInvalid(f"patch does not apply: {exc}") from exc
    old, new = element(before, eid), element(after, eid)
    if op is not IrEditOp.ADD_ELEMENT and old and new and old.get("letter") != new.get("letter"):
        raise IrEditInvalid(f"the letter of {eid!r} is stable (D-21)")
    checked = after
    if op in HUMAN_OPS:  # the authorised review change of the target is the person's act
        checked = copy.deepcopy(after)
        pos = position(checked, eid)
        if pos and old is not None:
            checked[pos[0]][pos[1]]["review"] = copy.deepcopy(old.get("review"))
            if checked[pos[0]][pos[1]]["review"] is None:
                checked[pos[0]][pos[1]].pop("review")
    lesson_state.assert_locked_untouched(before, checked, source=source)  # named refusal first
    assert_only_target_changed(before, after, {eid}, keep_locked=op not in REVIEW_OPS)
    schema_issues(after)  # a broken document root raises (fail loud)
    known = {(i.code, i.element_id) for i in reference_issues(before)}
    new_refs = [i for i in reference_issues(order_steps(after)) if i.code in _REF_CODES
                and (i.code, i.element_id) not in known]
    if new_refs:
        raise IrEditInvalid("edit leaves dangling references: "
                            + ", ".join(f"{i.element_id}:{i.code}" for i in new_refs))
    if edit.get("after_digest") != ir_digest(after):
        raise IrEditInvalid(f"edit {edit.get('seq')}: after_digest does not match the result")
    # compile order = list order (D-5): re-order steps after an input change — content-free,
    # so done after the digest check; a batch orders once at its end (``commit``)
    return order_steps(after) if order and op is IrEditOp.SET_INPUTS else after


# ── a batch into the process_ir state ───────────────────────────────────────────────

def _drop_refs(loop: dict[str, Any], eid: str) -> None:
    loop["skills"].pop(eid, None)
    if loop.get("cursor") == eid:
        loop["cursor"] = None
    loop["focus_stack"] = [x for x in loop.get("focus_stack") or [] if x != eid]
    route = loop.get("pending_route")
    if route and (route.get("proposed") == eid or eid in route.get("candidates") or []):
        loop["pending_route"] = None
    if (loop.get("pending_unlock") or {}).get("element_id") == eid:
        loop["pending_unlock"] = None


def commit(state: Mapping[str, Any], edits: Sequence[Mapping[str, Any]], *,
           authorized: bool = False) -> dict[str, Any]:
    """``process_ir`` state after ``edits`` (applied in ``seq`` order): ``ir``, ``patches``
    (+ the edits) and the lesson bookkeeping in ``loop`` (module docstring). ``authorized``
    = the caller holds the person's act for the batch's lock / unlock edits."""
    out = copy.deepcopy(dict(state))
    ir = upgrade_ir(out["ir"])
    loop = copy.deepcopy(dict(out.get(lesson_state.LOOP_KEY) or {}))
    ordered = sorted(edits, key=lambda e: e["seq"])
    for edit in ordered:
        ir = apply(ir, edit, authorized=authorized, order=False)
        eid, op = str(edit["element_id"]), IrEditOp(edit["op"])
        if not loop:
            continue
        el = element(ir, eid)
        entry = loop["skills"].get(eid) or {"element_digest": "", "open_questions": [],
                                            "corrections": 0, "last_test": None}
        if el is None:
            _drop_refs(loop, eid)
            continue
        if op is IrEditOp.ADD_ELEMENT and isinstance(el.get("letter"), str):
            high = loop.get("letter_high_water")
            if not isinstance(high, str) or letter_index(el["letter"]) > letter_index(high):
                loop["letter_high_water"] = el["letter"]
        if is_locked(el) or eid in loop["skills"]:
            loop["skills"][eid] = {**entry, "element_digest": lesson_state.element_digest(el)}
    out["ir"] = order_steps(ir) if any(e["op"] == IrEditOp.SET_INPUTS.value
                                       for e in ordered) else ir
    ends = set(dead_end_steps(out["ir"]))
    if out["ir"].get(QUESTIONS):
        out["ir"][QUESTIONS] = [q for q in out["ir"][QUESTIONS] if q.get("element_id") in ends
                                or q.get("id") != question_id(str(q.get("element_id")),
                                                              "unused_step_output")]
    out["patches"] = [*(out.get("patches") or []), *map(dict, edits)]
    if loop:
        out[lesson_state.LOOP_KEY] = loop
    return out


__all__ = ["HUMAN_OPS", "IrEditInvalid", "IrEditStale", "REVIEW_OPS", "apply", "commit",
           "diff", "element", "is_locked", "locked_review", "make", "next_letter", "next_seq",
           "open_review", "position", "review_edit"]
