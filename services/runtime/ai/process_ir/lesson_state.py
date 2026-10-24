"""Durable lesson state of a v3 teaching session (spec teach-compose-v2 T-33 — R-28, R-29,
R-31, D-22, D-32, D-35).

Harness mapping (rules §0): **Context** (the lesson state — not the chat transcript — is the
SoT every later turn is grounded on: which turn belongs to which skill, the cursor, the open
questions, the locked digests) + **Governance** (a locked skill is immutable to everything but
an explicit unlock; a write never clobbers a concurrent one).

Where it lives (D-32): ``team_sessions.data.process_ir.loop``, next to ``ir`` / ``patches`` /
``turns`` — no new table, no migration. Shape = ``TeachSkillLoopLessonState`` in
``contracts/schemas/teach-skill-loop.schema.json`` (T-29); every read and write is validated
against it (fail-loud, :class:`LessonStateInvalid`).

* :func:`load` — read the loop of a session; a session that predates it (v2: ``process_ir``
  without ``loop``) is upgraded deterministically (phase ``plan``, empty turn index,
  ``letter_high_water`` = highest letter of the IR read as 2.1, locked skills seeded with
  their digest). A stored loop whose locked-skill digest no longer matches its IR element is
  refused (:class:`LockedElementTouched`) — never silently re-stamped.
* :func:`record_turn` — append one ``turn_index`` entry; idempotent by ``message_id`` (a
  retried chat turn never books twice). Pure: returns a new loop.
* :func:`save` — the ONE writer of the loop: ``teams_draft_mutations.mutate_draft`` with
  ``expect_version`` (a concurrent write ⇒ ``DraftStaleError`` → 409 ``DRAFT_VERSION_STALE``,
  the client re-hydrates), the patch touches only ``process_ir`` (IR, patches and turns are
  copied from the in-lock blob — an IR change goes through ``compose.persist``),
  ``invalidate_trial=False``. Saving an unchanged loop writes nothing.
* :func:`element_digest` / :func:`assert_locked_untouched` — the D-22 digest and the D-35 lock
  rule, deterministic: an edit that changes (or removes) a skill locked BEFORE it is refused
  whole; an edit whose provenance went through a model may not change a locked skill's review
  either (only an explicit unlock — review-only, digest unchanged — opens it, then a next edit
  may change it).

No model, no chat transcript, no direct SQL: this module never imports the LLM gateway or
the chat-message store, and writes ``team_sessions`` only through ``mutate_draft``.
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Iterable, Mapping

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from . import metrics
from .assemble import letter_index, skill_letter, upgrade_ir
from .compose import LOOP_KEY, STATE_KEY
from .enums import (
    LESSON_SCHEMA,
    SKILL_SECTIONS,
    IrEditSource,
    LessonErrorCode,
    LoopPhase,
    RouteKind,
    SkillState,
)
from .validate import SCHEMA_DIR

#: Key of the lesson state inside ``team_sessions.data.process_ir`` (D-32): ``LOOP_KEY``,
#: defined in :mod:`.compose` so its writer (``persist``) can carry the state forward.
#: ``resume.updated_at`` of a state upgraded from a session that never had one — a fixed
#: instant keeps the upgrade deterministic (same blob ⇒ same state, byte for byte).
UPGRADED_AT = "1970-01-01T00:00:00Z"
#: Element members the digest ignores (D-22): platform review + display letter.
DIGEST_EXCLUDED = frozenset({"review", "letter"})
#: Edit provenances whose content went through a model (D-35): they may never change a
#: locked skill, not even its review (unlock is human-only).
MODEL_SOURCES = frozenset({IrEditSource.TEACHER_TURN, IrEditSource.TIM_PROPOSAL,
                           IrEditSource.WIRING_LLM_CONFIRMED})
_LOOP_SCHEMA = "teach-skill-loop.schema.json"
_SCHEMA_FILES = (_LOOP_SCHEMA, "process-ir.schema.json", "rule-ir.schema.json",
                 "recording-param-schema.schema.json")


class LessonStateInvalid(ValueError):
    """The lesson state breaks its contract or an invariant (fail-loud, never repaired)."""

    code = "LESSON_STATE_INVALID"


class LockedElementTouched(RuntimeError):
    """A change reached a locked skill outside an explicit unlock (D-35) → HTTP 409
    ``SKILL_LOCKED``. Nothing of the change is applied."""

    code = LessonErrorCode.LOCKED_ELEMENT_TOUCHED.value

    def __init__(self, element_ids: Iterable[str], detail: str = "") -> None:
        self.element_ids = tuple(element_ids)
        super().__init__(f"locked skill(s) touched: {', '.join(self.element_ids)}"
                         + (f" ({detail})" if detail else ""))


# ── digest + lock rule (D-22, D-35) ──────────────────────────────────────────────────

def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def element_digest(element: Mapping[str, Any]) -> str:
    """sha256 of the canonical JSON of a skill element without ``review`` / ``letter``
    (D-22). A non-JSON value raises (fail-loud) instead of being stringified."""
    body = {k: v for k, v in element.items() if k not in DIGEST_EXCLUDED}
    return hashlib.sha256(_canon(body).encode("utf-8")).hexdigest()


def _skills(ir: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {el["id"]: el for section in SKILL_SECTIONS for el in ir.get(section) or []
            if isinstance(el, Mapping) and isinstance(el.get("id"), str)}


def _is_locked(element: Mapping[str, Any]) -> bool:
    review = element.get("review")
    return isinstance(review, Mapping) and review.get("state") == SkillState.LOCKED.value


def locked_ids(ir: Mapping[str, Any]) -> tuple[str, ...]:
    """Ids of the skills whose ``review.state`` is ``locked``, in document order."""
    return tuple(eid for eid, el in _skills(ir).items() if _is_locked(el))


def locked_touched(before_ir: Mapping[str, Any], after_ir: Mapping[str, Any], *,
                   source: IrEditSource | str) -> tuple[str, ...]:
    """Skills locked in ``before_ir`` that ``after_ir`` changes against the lock rule: digest
    changed or element removed (any source), or review changed by a model-sourced edit."""
    model = IrEditSource(source) in MODEL_SOURCES
    after = _skills(after_ir)
    out: list[str] = []
    for eid, el in _skills(before_ir).items():
        if not _is_locked(el):
            continue
        new = after.get(eid)
        if new is None or element_digest(new) != element_digest(el) or (
                model and new.get("review") != el.get("review")):
            out.append(eid)
    return tuple(out)


def assert_locked_untouched(before_ir: Mapping[str, Any], after_ir: Mapping[str, Any], *,
                            source: IrEditSource | str) -> None:
    """Refuse the whole edit (:class:`LockedElementTouched`) when :func:`locked_touched` finds
    anything; counts ``agentos_teach_locked_edit_rejected_total{source}``."""
    touched = locked_touched(before_ir, after_ir, source=source)
    if touched:
        metrics.record_locked_edit_rejected(IrEditSource(source).value)
        raise LockedElementTouched(touched, f"source={IrEditSource(source).value}")


# ── contract ─────────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    docs = {}
    for name in _SCHEMA_FILES:
        path = SCHEMA_DIR / name
        if not path.is_file():
            raise FileNotFoundError(f"lesson contract missing: {path} (ship contracts/schemas)")
        docs[name] = json.loads(path.read_text(encoding="utf-8"))
    loop = docs[_LOOP_SCHEMA]
    registry: Registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs.values())
    schema = {"$schema": loop["$schema"], "$id": loop["$id"],
              "$ref": "#/$defs/TeachSkillLoopLessonState", "$defs": loop["$defs"]}
    return Draft202012Validator(schema, registry=registry)


def validate_loop(loop: Any) -> None:
    """Raise :class:`LessonStateInvalid` when ``loop`` does not match the contract."""
    errors = sorted(_validator().iter_errors(loop), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        where = "/".join(str(p) for p in first.absolute_path) or "(root)"
        raise LessonStateInvalid(f"lesson state invalid at {where}: {first.message}"
                                 + (f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""))


def _check_locked(ir: Mapping[str, Any], loop: Mapping[str, Any]) -> None:
    """Every locked skill must carry the digest it was locked with, and still match it."""
    skills = _skills(ir)
    missing = [eid for eid in locked_ids(ir) if eid not in loop["skills"]]
    if missing:
        raise LessonStateInvalid(f"locked skill(s) without lesson bookkeeping: {missing}")
    drift = [eid for eid in locked_ids(ir)
             if loop["skills"][eid]["element_digest"] != element_digest(skills[eid])]
    if drift:
        raise LockedElementTouched(drift, "IR element no longer matches its lock digest")


def _check_refs(loop: Mapping[str, Any], ir: Mapping[str, Any], n_turns: int) -> None:
    """Writer-side invariants the schema cannot express."""
    skills = _skills(ir)
    seen_turns: set[int] = set()
    seen_messages: set[str] = set()
    for entry in loop["turn_index"]:
        if entry["turn"] >= n_turns:
            raise LessonStateInvalid(f"turn_index points past process_ir.turns: {entry['turn']}")
        if entry["turn"] in seen_turns:
            raise LessonStateInvalid(f"turn {entry['turn']} booked twice")
        if entry["message_id"] is not None and entry["message_id"] in seen_messages:
            raise LessonStateInvalid(f"message {entry['message_id']} booked twice")
        seen_turns.add(entry["turn"])
        if entry["message_id"] is not None:
            seen_messages.add(entry["message_id"])
    live = [loop["cursor"], *loop["focus_stack"]]
    if loop["pending_route"] is not None:
        live += [loop["pending_route"]["proposed"], *loop["pending_route"]["candidates"]]
    if loop["pending_unlock"] is not None:
        live.append(loop["pending_unlock"]["element_id"])
    unknown = sorted({eid for eid in live if eid is not None and eid not in skills})
    if unknown:
        raise LessonStateInvalid(f"lesson state names unknown skill(s): {unknown}")


# ── read ─────────────────────────────────────────────────────────────────────────────

def _process_ir(session: Mapping[str, Any]) -> Mapping[str, Any]:
    state = session.get(STATE_KEY)
    if not isinstance(state, Mapping) or not isinstance(state.get("ir"), Mapping):
        raise LessonStateInvalid("session has no process IR — nothing to teach yet")
    return state


def initial_loop(ir: Mapping[str, Any], *, draft_version: int) -> dict[str, Any]:
    """The deterministic upgrade of a session without a lesson state (D-32)."""
    upgraded = upgrade_ir(ir)
    letters = [letter_index(el["letter"]) for el in _skills(upgraded).values()
               if isinstance(el.get("letter"), str)]
    skills = _skills(upgraded)
    return {
        "lesson_schema": LESSON_SCHEMA, "phase": LoopPhase.PLAN.value, "cursor": None,
        "focus_stack": [], "turn_index": [],
        "skills": {eid: {"element_digest": element_digest(skills[eid]), "open_questions": [],
                         "corrections": 0, "last_test": None}
                   for eid in locked_ids(upgraded)},
        "letter_high_water": skill_letter(max(letters)) if letters else None,
        "pending_route": None, "pending_unlock": None, "wiring": {}, "exam": None,
        "resume": {"updated_at": UPGRADED_AT, "updated_by": None,
                   "draft_version": int(draft_version)},
    }


def load(session: Mapping[str, Any]) -> dict[str, Any]:
    """The lesson state of ``session`` (a deep copy), upgraded when absent; validated against
    the contract and the lock digests (fail-loud)."""
    state = _process_ir(session)
    ir = upgrade_ir(state["ir"])
    stored = state.get(LOOP_KEY)
    if stored is None:
        loop = initial_loop(ir, draft_version=int(session.get("draft_version") or 0))
    else:
        loop = copy.deepcopy(dict(stored)) if isinstance(stored, Mapping) else stored
    validate_loop(loop)
    _check_locked(ir, loop)
    return loop


# ── pure updates ─────────────────────────────────────────────────────────────────────

def now_iso() -> str:
    """UTC now as ISO 8601 with ``Z`` (the contract's date-time)."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def record_turn(loop: Mapping[str, Any], *, turn: int, message_id: str | None,
                route: RouteKind | str, skill_ids: Iterable[str],
                at: str | None = None) -> dict[str, Any]:
    """A new loop with one more ``turn_index`` entry. Idempotent by ``message_id``: the same
    message booked again (same turn) returns the loop unchanged; the same message on another
    turn, or a turn booked twice, raises :class:`LessonStateInvalid`. Pure (no write)."""
    out = copy.deepcopy(dict(loop))
    for entry in out["turn_index"]:
        if message_id is not None and entry["message_id"] == message_id:
            if entry["turn"] != turn:
                raise LessonStateInvalid(
                    f"message {message_id} already booked as turn {entry['turn']}, not {turn}")
            return out
        if entry["turn"] == turn:
            raise LessonStateInvalid(f"turn {turn} already booked")
    out["turn_index"].append({"turn": int(turn), "message_id": message_id,
                              "at": at or now_iso(), "route": RouteKind(route).value,
                              "skill_ids": list(dict.fromkeys(skill_ids))})
    return out


def set_wiring_pending(loop: Mapping[str, Any], plan_state: Mapping[str, Any]
                       ) -> dict[str, Any]:
    """A new loop holding ``plan_state`` (``wiring.WiringPlan.state()``) as the proposal the
    teacher has to confirm: the LLM reading is not reproducible, so the plan is stored and
    ``wiring.confirm_pending`` applies it (D-26, D-32). Pure; validated."""
    out = copy.deepcopy(dict(loop))
    pending = {k: copy.deepcopy(plan_state[k])
               for k in ("source", "assign", "approvals", "proposal_digest")}
    out["wiring"] = {**out.get("wiring", {}), "pending": pending,
                     "proposal_digest": pending["proposal_digest"]}
    validate_loop(out)
    return out


def mark_wiring_confirmed(loop: Mapping[str, Any], proposal_digest: str) -> dict[str, Any]:
    """A new loop after the pending proposal ``proposal_digest`` was applied: recorded as
    ``confirmed_digest``, ``pending`` cleared. Another digest ⇒ :class:`LessonStateInvalid`."""
    out = copy.deepcopy(dict(loop))
    pending = (out.get("wiring") or {}).get("pending")
    if not pending or pending.get("proposal_digest") != proposal_digest:
        raise LessonStateInvalid("no pending wiring proposal with this digest")
    out["wiring"] = {**out["wiring"], "pending": None, "confirmed_digest": proposal_digest}
    validate_loop(out)
    return out


# ── write ────────────────────────────────────────────────────────────────────────────

def _content(loop: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in loop.items() if k != "resume"}


def save(session: Mapping[str, Any], loop: Mapping[str, Any], *, tenant_id: str,
         actor: str | None, expect_version: int, action: str = "lesson_state",
         at: str | None = None, store: Any = None,
         extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Persist ``loop`` as ``process_ir.loop`` (+ ``extra``: read-model keys of
    ``process_ir`` beside it, e.g. the last full exam result) through ``mutate_draft``
    (version-checked
    against ``expect_version``; ``DraftStaleError`` propagates → 409, re-hydrate). Returns
    the saved loop (``resume`` stamped with ``actor``, ``at`` and the new draft version), or
    the stored one unchanged when the content did not change (no write, no version bump).

    Refuses (nothing written): a contract / invariant violation (:class:`LessonStateInvalid`),
    and a loop that re-stamps the digest of a locked skill (:class:`LockedElementTouched`)."""
    from services.api.teams_draft_mutations import mutate_draft
    from services.api.teams_session_store import get_teams_session_store

    if isinstance(expect_version, bool) or not isinstance(expect_version, int):
        raise TypeError("expect_version must be the int draft_version the loop was built on")
    sid = str(session["session_id"])
    saved: list[dict[str, Any]] = []  # the loop build_patch settled on (in-lock)

    def build_patch(before: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        state = _process_ir(before)
        ir = upgrade_ir(state["ir"])
        current = state.get(LOOP_KEY)
        new = copy.deepcopy(dict(loop))
        validate_loop(new)
        _check_refs(new, ir, len(state.get("turns") or []))
        _check_locked(ir, new)
        if isinstance(current, Mapping) and _content(current) == _content(new):
            saved.append(copy.deepcopy(dict(current)))
            return {}, []  # unchanged: mutate_draft refuses with NO_CHANGES, caught below
        new["resume"] = {"updated_at": at or now_iso(), "updated_by": actor,
                         "draft_version": int(before.get("draft_version") or 0) + 1}
        validate_loop(new)
        if extra and LOOP_KEY in extra:
            raise LessonStateInvalid("extra may not carry the loop")
        process_ir = {**copy.deepcopy(dict(state)), **copy.deepcopy(dict(extra or {})),
                      LOOP_KEY: new}
        metrics.observe_lesson_state_bytes(len(_canon(process_ir).encode("utf-8")))
        saved.append(new)
        return {STATE_KEY: process_ir}, []

    from services.api.teams_draft_mutations import DraftNoChangeError

    try:
        mutate_draft(store or get_teams_session_store(), sid, tenant_id, action=action,
                     target="lesson", build_patch=build_patch, invalidate_trial=False,
                     expect_version=expect_version)
    except DraftNoChangeError:
        if not saved:
            raise
    return saved[-1]


__all__ = [
    "DIGEST_EXCLUDED", "LOOP_KEY", "LessonStateInvalid", "LockedElementTouched",
    "MODEL_SOURCES", "UPGRADED_AT", "assert_locked_untouched", "element_digest",
    "initial_loop", "load", "locked_ids", "locked_touched", "mark_wiring_confirmed", "now_iso",
    "record_turn", "save", "set_wiring_pending", "validate_loop",
]
