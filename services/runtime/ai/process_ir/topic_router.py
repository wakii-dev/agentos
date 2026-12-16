"""Topic router of the teaching loop: which skill a teacher turn is about (spec
teach-compose-v2 R-33, D-36; T-34).

A long lesson jumps between skills ("à, bước B lúc nãy …"). Each turn is booked in
``process_ir.loop.turn_index`` with ONE route and the skills it belongs to, BEFORE any model
call, so the context assembler (D-33) and the grounding gate (D-34) give a turn only to the
skill it is about — contexts are never mixed.

* **deterministic first** — :func:`.refs.resolve` (letter, name, id; the one resolver shared
  with the wiring grammar). One skill ⇒ ``explicit``: the old cursor is pushed on
  ``focus_stack`` and the cursor moves; a skill already on the stack pops back to it;
  "quay lại" pops one. A correction aimed at a LOCKED skill ⇒ ``pending_unlock`` (unlocking
  is a person's act, D-35). Two or more skills ⇒ the wiring grammar (D-26): parsed ⇒
  ``wiring``, else ``ambiguous`` + "bước nào?" with letter buttons. Nothing applied.
* **no reference** — the columns the turn names (whole phrase, folded) decide: none owned only
  by another skill ⇒ ``cursor``; one owned only by another skill ⇒ the turn is booked
  ``ambiguous`` (context for no skill) and the classifier is asked.
* **classifier = a proposal** — :func:`classify`: ``context.assemble("route_classify")`` →
  redaction → the ONE gateway call with ``json_schema_output=True``; the answer is a closed
  enum (letters ∪ ``cursor`` / ``new`` / ``general``). A letter becomes
  ``loop.pending_route`` + a deterministic confirmation question; only the teacher's
  confirmation (:func:`confirm_route`, a button, or a bare "đúng" / letter answer) rebooks
  the turn ``classifier_confirmed``. Failure / budget / ``new`` ⇒ stays ``ambiguous`` and Tím
  asks for the step's name (degrade-to-resolvable).
* Plan phase: every turn is booked ``cursor`` with no skill (it is plan context; booking it
  ``general`` or to a skill would disqualify plan evidence at the plan-exit audit, g6 R2).

Harness (rules §0): **Context** (turn → one skill) · **Governance** (classifier only proposes;
unlock only by a person) · **Observability** (``agentos_teach_route_total{route}``). Never
writes the IR; the loop is persisted only through :func:`.lesson_state.save`.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from jsonschema import Draft202012Validator

from .._op_grounding import fold
from . import lesson_state
from . import metrics as ir_metrics
from . import refs, wiring
from .assemble import upgrade_ir
from .enums import SKILL_SECTIONS, ContextCallKind, LoopPhase, RouteKind
from .validate import stream_columns

FEATURE = "teach_ir.route_classify"
ROUTE_TEMPERATURE = 0.0
_TOOL = "submit_route"
CURSOR, NEW, GENERAL = "cursor", "new", "general"

#: Folded phrases that send the teacher back to the skill before a topic switch.
BACK_PHRASES: tuple[tuple[str, ...], ...] = (("quay", "lai"), ("tro", "lai"), ("quay", "ve"))
#: Last folded word that makes a turn without "?" a question (no correction in it).
QUESTION_ENDINGS = frozenset({"khong", "chua", "nhi", "sao", "gi", "nao"})
#: Whole-turn answers to a pending route proposal (folded).
YES = frozenset({("dung",), ("dung", "roi"), ("dung", "vay"), ("phai",), ("phai", "roi"),
                 ("u",), ("vang",), ("ok",), ("dong", "y"), ("chinh", "xac")})
NO = frozenset({("khong",), ("sai",), ("khong", "phai"), ("sai", "roi"), ("khong", "dung")})

ASK_WHICH_VI = "Anh/chị đang nói về bước nào ạ? ({options})"
ASK_NAME_VI = "Anh/chị nói giúp em chữ cái hoặc tên của bước đang nói tới nhé?"
ASK_NEW_VI = ("Lượt này có vẻ là một bước mới. Anh/chị muốn thêm bước mới, hay đang nói về "
              "bước nào ạ?")
CONFIRM_ROUTE_VI = "Em hiểu lượt này nói về bước {label} — đúng không ạ?"
ASK_UNLOCK_VI = "Bước {label} đã khoá. Anh/chị có muốn mở khoá bước {letter} để sửa không ạ?"


class RouteError(ValueError):
    """A routing request the lesson state cannot take (caller bug) — named, nothing written."""


@dataclass(frozen=True)
class RouteDecision:
    """The booking of one turn. ``loop`` already holds it (``turn_index`` entry, cursor,
    focus, pending fields); ``candidates`` = skills the classifier may choose between
    (``needs_classifier``); ``ask`` = ``{code, text, options: [letter]}`` Tím says next."""

    route: RouteKind
    skill_ids: tuple[str, ...]
    loop: dict[str, Any]
    needs_classifier: bool = False
    candidates: tuple[str, ...] = ()
    ask: dict[str, Any] | None = None
    unlock: str | None = None
    answered: int | None = None  # the turn whose pending route this turn answered
    columns: tuple[str, ...] = field(default=())


# ── helpers ─────────────────────────────────────────────────────────────────────────────

def _skills(ir: Mapping[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
    return {el["id"]: (section, el) for section in SKILL_SECTIONS
            for el in ir.get(section) or []
            if isinstance(el, dict) and isinstance(el.get("id"), str)}


def _label(ir: Mapping[str, Any], eid: str) -> str:
    el = _skills(ir)[eid][1]
    name = el.get("name") or el.get("sample_file") or eid
    return f"{el['letter']} «{name}»" if el.get("letter") else f"«{name}»"


def _letters(ir: Mapping[str, Any], ids: Sequence[str]) -> list[str]:
    by_id = {e.element_id: e.letter for e in refs.skill_entries(ir)}
    return [str(by_id[i]) for i in ids if by_id.get(i)]


def _ask(code: str, text: str, ir: Mapping[str, Any], ids: Sequence[str] = ()) -> dict[str, Any]:
    return {"code": code, "text": text, "options": _letters(ir, ids)}


def _ask_which(ir: Mapping[str, Any], ids: Sequence[str]) -> dict[str, Any]:
    letters = _letters(ir, ids)
    if not letters:
        return _ask("route_name", ASK_NAME_VI, ir)
    return _ask("route_which", ASK_WHICH_VI.format(options=", ".join(letters)), ir, ids)


def is_question(text: str) -> bool:
    """A question (asks, corrects nothing): a ``?``, or a closing question word."""
    words = fold(text).split()
    return "?" in str(text or "") or bool(words) and words[-1] in QUESTION_ENDINGS


def is_confirmation(text: str) -> bool:
    """A bare yes / no (the closed :data:`YES` ∪ :data:`NO` answers): it confirms or declines,
    it asks for no change — never a correction of the skill it is booked to (k9b K11)."""
    return tuple(fold(text).split()) in YES | NO


def _says_back(text: str) -> bool:
    words = tuple(fold(text).split())
    return any(words[i:i + len(p)] == p for p in BACK_PHRASES for i in range(len(words)))


def skill_columns(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]] = ()
                  ) -> dict[str, frozenset[str]]:
    """Columns each skill reads or yields (:func:`.validate.stream_columns`); an output owns
    its own ``columns`` or its input's; a notification owns none."""
    streams = stream_columns(ir, samples)
    out: dict[str, frozenset[str]] = {}
    for eid, (section, el) in _skills(ir).items():
        cols: list[str] = list(streams.get(eid) or [])
        if section == "steps":
            cols += [c for i in el.get("inputs") or [] for c in streams.get(i) or []]
        elif section == "outputs":
            cols += list(el.get("columns") or streams.get(str(el.get("input"))) or [])
        out[eid] = frozenset(cols)
    return out


def mentioned_columns(text: str, columns: Sequence[str]) -> tuple[str, ...]:
    """``columns`` written in ``text`` as a whole folded phrase (longest first, no overlap
    double count is needed: membership only)."""
    hay = f" {fold(text)} "
    return tuple(sorted(c for c in set(columns) if fold(c) and f" {fold(c)} " in hay))


def _rebook(loop: dict[str, Any], turn: int, route: RouteKind, skill_ids: Sequence[str]) -> None:
    for entry in loop["turn_index"]:
        if entry["turn"] == turn:
            entry["route"], entry["skill_ids"] = route.value, list(dict.fromkeys(skill_ids))
            return
    raise RouteError(f"turn {turn} is not booked")


def _focus(loop: dict[str, Any], target: str) -> None:
    """Move the cursor to ``target``: back to it when it is on the stack, else push."""
    stack: list[str] = loop["focus_stack"]
    if loop["cursor"] == target:
        return
    if target in stack:
        loop["focus_stack"] = stack[:stack.index(target)]
    elif loop["cursor"] is not None:
        loop["focus_stack"] = [*stack, loop["cursor"]]
    loop["cursor"] = target


def _unlock_needed(ir: Mapping[str, Any], target: str, text: str) -> bool:
    return target in lesson_state.locked_ids(ir) and not is_question(text)


# ── deterministic routing ───────────────────────────────────────────────────────────────

def route(ir: Mapping[str, Any], loop: Mapping[str, Any], turns: Sequence[str], *, turn: int,
          message_id: str | None, samples: Sequence[Mapping[str, Any]] = (),
          at: str | None = None) -> RouteDecision:
    """Book turn ``turn`` (``turns[turn]``, the stored redacted text) — pure, no model.

    The returned loop holds the booking; ``needs_classifier`` ⇒ the caller persists it, THEN
    calls :func:`classify` (the turn is ``ambiguous`` = context for no skill until then)."""
    if not 0 <= turn < len(turns):
        raise RouteError(f"turn {turn} is not in process_ir.turns (n={len(turns)})")
    ir = upgrade_ir(ir)
    text = str(turns[turn])
    out = copy.deepcopy(dict(loop))
    pending = out.get("pending_route")
    if pending is not None:
        answer = _pending_answer(ir, text)
        if answer is not None:
            return _answer(ir, out, turns, turn=turn, message_id=message_id, at=at,
                           choice=answer[0], accepted=answer[1])
        out["pending_route"] = None  # superseded: the proposal is dropped, nothing applied

    def book(route_: RouteKind, ids: Sequence[str], **kw: Any) -> RouteDecision:
        booked = lesson_state.record_turn(out, turn=turn, message_id=message_id,
                                          route=route_, skill_ids=ids, at=at)
        if not kw.get("needs_classifier"):
            ir_metrics.record_route(route_)
        return RouteDecision(route_, tuple(dict.fromkeys(ids)), booked, **kw)

    if out.get("phase") == LoopPhase.PLAN.value:
        return book(RouteKind.CURSOR, ())  # plan context (g6 R2)
    res = refs.resolve(text, ir)
    if res.ambiguous:
        cands = tuple(dict.fromkeys(c for a in res.ambiguous for c in a.candidates))
        return book(RouteKind.AMBIGUOUS, (), ask=_ask_which(ir, cands))
    ids = res.element_ids
    if len(ids) >= 2:  # the D-26 grammar (no model on this path)
        if wiring.parse(text, ir) is not None:
            return book(RouteKind.WIRING, ids)
        return book(RouteKind.AMBIGUOUS, (), ask=_ask_which(ir, ids))
    if len(ids) == 1:
        return _to(ir, out, book, RouteKind.EXPLICIT, ids[0], text, turn)
    if _says_back(text) and out["focus_stack"]:
        out["cursor"] = out["focus_stack"][-1]
        out["focus_stack"] = out["focus_stack"][:-1]
        return book(RouteKind.CURSOR, (out["cursor"],))
    owned = skill_columns(ir, samples)
    cursor = out.get("cursor")
    named = mentioned_columns(text, [c for cols in owned.values() for c in cols])
    mine = owned.get(cursor, frozenset()) if cursor else frozenset()
    foreign = [c for c in named if c not in mine]
    if foreign:
        owners = tuple(eid for eid in owned if eid != cursor and owned[eid] & set(foreign))
        cands = ((cursor,) if cursor and mine & set(named) else ()) + owners
        return book(RouteKind.AMBIGUOUS, (), needs_classifier=True, candidates=cands,
                    columns=tuple(foreign))
    if cursor is not None:
        return _to(ir, out, book, RouteKind.CURSOR, cursor, text, turn)
    if is_question(text):
        return book(RouteKind.GENERAL, ())
    return book(RouteKind.AMBIGUOUS, (), ask=_ask("route_name", ASK_NAME_VI, ir))


def _unlock_ask(ir: Mapping[str, Any], target: str) -> dict[str, Any]:
    letter = _letters(ir, [target])
    return _ask("unlock", ASK_UNLOCK_VI.format(label=_label(ir, target),
                                               letter=letter[0] if letter else ""), ir, [target])


def _to(ir, out, book, route_: RouteKind, target: str, text: str, turn: int) -> RouteDecision:
    """Book the turn to ONE skill (cursor moves there); a correction of a locked skill asks
    to unlock it — the edit waits in ``pending_unlock`` (D-35)."""
    _focus(out, target)
    if not _unlock_needed(ir, target, text):
        return book(route_, (target,))
    out["pending_unlock"] = {"element_id": target, "turn": turn}
    return book(route_, (target,), ask=_unlock_ask(ir, target), unlock=target)


def release(loop: Mapping[str, Any], element_id: str) -> dict[str, Any]:
    """After ``element_id`` was locked (finished): back to the skill before the topic switch
    when it was the cursor and the stack is not empty. Pure."""
    out = copy.deepcopy(dict(loop))
    if out.get("cursor") == element_id and out.get("focus_stack"):
        out["cursor"] = out["focus_stack"][-1]
        out["focus_stack"] = out["focus_stack"][:-1]
    out["focus_stack"] = [e for e in out.get("focus_stack") or [] if e != element_id]
    return out


# ── classifier (proposal only) ──────────────────────────────────────────────────────────

def classify(ir: Mapping[str, Any], loop: Mapping[str, Any], turns: Sequence[str], *,
             turn: int, samples: Sequence[Mapping[str, Any]] = (), tenant_id: str,
             llm: Any = None) -> str | None:
    """The model's reading of turn ``turn``: a skill id, ``"new"``, ``"general"``, or ``None``
    (no usable answer / context over budget). Never writes. The turn must already be booked
    ``ambiguous`` in ``loop`` (D-36: booking before any model call)."""
    from .. import injection_defense
    from ..llm_service import LLMService
    from . import context as lesson_context
    from .extract import redact_parts

    entry = next((e for e in loop.get("turn_index") or [] if e.get("turn") == turn), None)
    if entry is None or entry.get("route") != RouteKind.AMBIGUOUS.value or entry["skill_ids"]:
        raise RouteError(f"turn {turn} must be booked ambiguous before the classifier runs")
    ir = upgrade_ir(ir)
    by_letter = {str(e.letter): e.element_id for e in refs.skill_entries(ir) if e.letter}
    cursor = loop.get("cursor")
    enum = [*sorted(by_letter), *([CURSOR] if cursor else []), NEW, GENERAL]
    try:
        ctx = lesson_context.assemble(ContextCallKind.ROUTE_CLASSIFY, ir=ir, loop=loop,
                                      turns=turns, samples=samples, target=None,
                                      current_turn=turn)
    except lesson_context.ContextBudgetExceeded:
        return None  # degrade: Tím asks for the step's name
    parts, _, report, _, _ = redact_parts([ctx.text], {}, tenant_id)
    schema = {"type": "object", "additionalProperties": False, "required": ["skill"],
              "properties": {"skill": {"type": "string", "enum": enum}}}
    current = next((k for k, v in by_letter.items() if v == cursor), None)
    system, user, _ = injection_defense.defended_prompt(
        "You decide which skill of a data process one teacher sentence is about. Skills are "
        "named only by the letters listed. Answer one letter; `cursor` = the skill being "
        f"taught now ({current or 'none'}); `new` = a skill that does not exist yet; "
        "`general` = a general question that changes no skill. Never invent a letter.",
        f"{parts[0]}\n\nWhich skill is the teacher sentence [turn {turn}] about?", surface="process_ir")
    resp = (llm or LLMService()).complete_with_tool(
        feature=FEATURE, system_prompt=system, user_prompt=user,
        tools=[{"name": _TOOL, "description": "Submit the skill", "input_schema": schema}],
        tool_choice={"type": "tool", "name": _TOOL}, max_tokens=ctx.budget.output_tokens,
        temperature=ROUTE_TEMPERATURE, json_schema_output=True,
        metadata={"tenant_id": tenant_id or "__default__", "dataset_kind": "synthetic",
                  "redaction_applied": not report.get("skipped", True)})
    answer = getattr(resp, "tool_input", None)
    if not isinstance(answer, dict) or not Draft202012Validator(schema).is_valid(answer):
        return None
    choice = answer["skill"]
    if choice == CURSOR:
        return str(cursor)
    return by_letter.get(choice, choice)


def propose(ir: Mapping[str, Any], loop: Mapping[str, Any], *, turn: int, choice: str | None,
            candidates: Sequence[str] = ()) -> RouteDecision:
    """The loop after the classifier answered for ``turn``: a skill ⇒ ``pending_route`` +
    the confirmation question (nothing applied); ``general`` ⇒ rebooked ``general``;
    ``new`` / ``None`` ⇒ stays ``ambiguous`` with a question. Pure."""
    ir = upgrade_ir(ir)
    out = copy.deepcopy(dict(loop))
    skills = _skills(ir)
    if choice == GENERAL:
        _rebook(out, turn, RouteKind.GENERAL, ())
        ir_metrics.record_route(RouteKind.GENERAL)
        return RouteDecision(RouteKind.GENERAL, (), out)
    if choice in skills:
        cands = tuple(dict.fromkeys([choice, *[c for c in candidates if c in skills]]))
        out["pending_route"] = {"turn": turn, "proposed": choice, "candidates": list(cands)}
        ask = _ask("route_confirm", CONFIRM_ROUTE_VI.format(label=_label(ir, choice)), ir,
                   cands)
        return RouteDecision(RouteKind.AMBIGUOUS, (), out, candidates=cands, ask=ask)
    ir_metrics.record_route(RouteKind.AMBIGUOUS)
    text = ASK_NEW_VI if choice == NEW else ASK_NAME_VI
    return RouteDecision(RouteKind.AMBIGUOUS, (), out, ask=_ask(
        "route_new" if choice == NEW else "route_name", text, ir, candidates))


def confirm_route(ir: Mapping[str, Any], loop: Mapping[str, Any], turns: Sequence[str], *,
                  turn: int, choice: str | None) -> RouteDecision:
    """The teacher's answer to ``pending_route`` (button): a skill ⇒ the turn becomes
    ``classifier_confirmed`` to it and the cursor moves there (locked + correction ⇒
    ``pending_unlock``); ``None`` ⇒ rejected, the turn stays ``ambiguous`` and Tím asks for
    the step's name. Pure; validated."""
    ir = upgrade_ir(ir)
    out = copy.deepcopy(dict(loop))
    pending = out.get("pending_route")
    if pending is None or pending["turn"] != turn:
        raise RouteError(f"no route proposal is waiting for turn {turn}")
    out["pending_route"] = None
    if choice is None:
        ir_metrics.record_route(RouteKind.AMBIGUOUS)
        return RouteDecision(RouteKind.AMBIGUOUS, (), out,
                             ask=_ask("route_name", ASK_NAME_VI, ir))
    if choice not in _skills(ir):
        raise RouteError(f"{choice!r} is not a skill of the IR")
    _rebook(out, turn, RouteKind.CLASSIFIER_CONFIRMED, (choice,))
    _focus(out, choice)
    ir_metrics.record_route(RouteKind.CLASSIFIER_CONFIRMED)
    ask, unlock = None, None
    if _unlock_needed(ir, choice, str(turns[turn])):
        unlock, ask = choice, _unlock_ask(ir, choice)
        out["pending_unlock"] = {"element_id": choice, "turn": turn}
    lesson_state.validate_loop(out)
    return RouteDecision(RouteKind.CLASSIFIER_CONFIRMED, (choice,), out, ask=ask, unlock=unlock)


def _pending_answer(ir: Mapping[str, Any], text: str) -> tuple[str | None, bool] | None:
    """A whole-turn answer to the pending proposal: ``(None, True)`` yes, ``(None, False)``
    no, ``(element_id, True)`` a named skill; ``None`` = not an answer."""
    words = tuple(fold(text).split())
    if words in YES:
        return None, True
    if words in NO:
        return None, False
    named = _whole_turn_ref(ir, text)
    return (named, True) if named is not None else None


def _whole_turn_ref(ir: Mapping[str, Any], text: str) -> str | None:
    """The ONE skill a turn names as a whole — the reference alone ("C", "Đơn lớn") or behind
    a cue word, as the Portal button / a teacher says it ("Bước C", "kỹ năng c")."""
    res = refs.resolve(text, ir)
    if res.ambiguous or len({(r.start, r.end) for r in res.refs}) != 1 \
            or len(res.element_ids) != 1:
        return None
    ref = res.refs[0]
    lead = tuple(fold(text[:ref.start]).split())
    return res.element_ids[0] if not fold(text[ref.end:]).split() \
        and lead in ((), *refs.CUE_WORDS) else None


def _answer(ir, out, turns, *, turn, message_id, at, choice, accepted) -> RouteDecision:
    pending = out["pending_route"]
    target = (choice or pending["proposed"]) if accepted else None
    decided = confirm_route(ir, out, turns, turn=pending["turn"], choice=target)
    booked = lesson_state.record_turn(decided.loop, turn=turn, message_id=message_id,
                                      route=RouteKind.GENERAL, skill_ids=(), at=at)
    ir_metrics.record_route(RouteKind.GENERAL)  # the answer itself is context for no skill
    return RouteDecision(RouteKind.GENERAL, (), booked, ask=decided.ask, unlock=decided.unlock,
                         answered=pending["turn"])


# ── session door (load → book → save → classify → save) ─────────────────────────────────

def route_session(session: Mapping[str, Any], *, turn: int, message_id: str | None,
                  tenant_id: str, actor: str | None, expect_version: int, llm: Any = None,
                  store: Any = None, at: str | None = None) -> RouteDecision:
    """Route turn ``turn`` of ``session`` and persist the loop. The booking is SAVED before
    the classifier is called (D-36); its proposal is saved in a second version-checked
    write. ``DraftStaleError`` propagates (→ 409, re-hydrate)."""
    from . import compose

    state = session.get(compose.STATE_KEY)
    if not isinstance(state, Mapping) or not isinstance(state.get("ir"), Mapping):
        raise RouteError("session has no process IR — nothing to route")
    ir, turns = upgrade_ir(state["ir"]), [str(t) for t in state.get("turns") or []]
    samples = compose.session_samples(session)
    decision = route(ir, lesson_state.load(session), turns, turn=turn, message_id=message_id,
                     samples=samples, at=at)
    saved = lesson_state.save(session, decision.loop, tenant_id=tenant_id, actor=actor,
                              expect_version=expect_version, action="lesson_route", at=at,
                              store=store)
    decision = RouteDecision(decision.route, decision.skill_ids, saved,
                             decision.needs_classifier, decision.candidates, decision.ask,
                             decision.unlock, decision.answered, decision.columns)
    if not decision.needs_classifier:
        return decision
    choice = classify(ir, saved, turns, turn=turn, samples=samples, tenant_id=tenant_id,
                      llm=llm)
    proposed = propose(ir, saved, turn=turn, choice=choice, candidates=decision.candidates)
    final = lesson_state.save(session, proposed.loop, tenant_id=tenant_id, actor=actor,
                              expect_version=int(saved["resume"]["draft_version"]),
                              action="lesson_route", at=at, store=store)
    return RouteDecision(proposed.route, proposed.skill_ids, final, False,
                         proposed.candidates, proposed.ask, None, None, decision.columns)


__all__ = [
    "ASK_NAME_VI", "ASK_NEW_VI", "ASK_UNLOCK_VI", "ASK_WHICH_VI", "BACK_PHRASES",
    "CONFIRM_ROUTE_VI", "FEATURE", "RouteDecision", "RouteError", "classify", "confirm_route",
    "is_question", "mentioned_columns", "propose", "release", "route", "route_session",
    "skill_columns",
]
