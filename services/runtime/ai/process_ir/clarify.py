"""The clarification loop as an IR PATCH (spec teach-compose-v2 R-9, D-10, D-20).

A question in the Process IR is tied to ONE element (``Question.element_id``). When the
person answers it in chat, :func:`answer_v2`:

1. re-extracts ONLY that element through the per-element extractor of :mod:`.extract`
   (same gateway call, same narrowed contract schema, one repair, element-level
   consensus) — the answer is appended as a NEW instruction turn (the person's own words,
   never the assistant's paraphrase), the question + the element's current value ride
   along as context; an item answer is narrowed to exactly one item with the same id;
2. grounds + re-validates that element with the T-5 pipeline (``assemble_ir`` offsets,
   ``apply_governance``, ``validate_ir``, ``business_issues``) — only findings ON the
   element become its questions; every other element and question stays byte-for-byte
   (asserted here, fail-loud: a violation is a code bug, never persisted);
3. recompiles the WHOLE patched IR deterministically with T-8's reusable halves
   (``compose.compose_from_ir``: T-6 compile + dry run under the draft's stored clock) and
   persists draft + ``team_sessions.data.process_ir`` (``{ir, patches, turns,
   source_turns, gaps, …}``, one patch record = JSON-Patch ops + attempt + outcome) in ONE
   version-checked ``mutate_draft`` (``compose.persist``); one audit event per patch.
   No re-extraction of anything else ⇒ T-8's idempotent ``propose_v2`` keeps the answers.

At most :data:`MAX_ANSWERS` answers per element; the next one records the element in
``gaps`` as "chưa biểu diễn được" and leaves it pending (no re-extraction, no recompile).

Harness mapping (rules §0): **Context** (IR patch per turn, evidence = the answer turn),
**Validation** (schema + T-5 checks on the patched element, only-target-changed
invariant), **Governance** (answer cap → gap, audit per patch). The answer turn is a
``teams_chat`` turn — guarded in/out by ``chat_worker_guard`` before/after the tool that
calls this (D-15: no new conversational surface; question copy is platform-authored).
"""
from __future__ import annotations

import copy
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from jsonschema import Draft202012Validator

from services.notifications.channels import CHANNEL_PHRASES

from .._text_provenance import instruction_text
from ..job_analyzer import _ensure_policy_registered
from ..llm_service import LLMService
from . import prompts
from .assemble import assemble_ir, attach_questions, upgrade_ir
from .business_checks import business_issues
from .derive import rewire_streams
from .enums import IrElement, PendingReason
from .extract import (
    CONSENSUS_ELEMENTS,
    CONSENSUS_SAMPLES,
    RULE_STEP_KINDS,
    SampleFile,
    ElementAsk,
    sample_candidates,
    redact_parts,
    ExtractionRun,
    stream_columns,
    unredact_item,
)
from .governance import apply_governance
from .validate import QUESTION, QUESTIONS, SECTIONS, IrIssue, validate_ir
from .version import COMPOSE_V2, ComposeVersionUnsupported, session_compose_version

logger = logging.getLogger("agentos.runtime.ai.process_ir.clarify")

#: Answers per element that trigger a re-extraction (R-9 "tối đa 3 lượt mỗi phần tử").
MAX_ANSWERS = 3
GAP_STATUS = "chưa biểu diễn được"
#: ``team_sessions.data`` key (D-20) and its sub-keys.
PROCESS_IR_KEY = "process_ir"
IR, PATCHES, TURNS, SOURCE_TURNS, GAPS = "ir", "patches", "turns", "source_turns", "gaps"
DERIVED = "derived_questions"
#: Pending reasons that are about the Rule IR of a clean/aggregate step (⇒ re-ask the rule).
RULE_REASONS = frozenset({PendingReason.RULE_NOT_EXPRESSIBLE.value,
                          PendingReason.RULE_NEEDS_VALUES.value,
                          PendingReason.RULE_NO_EFFECT.value,
                          PendingReason.COLUMN_MISSING.value})
_SECTION_OF = {IrElement.SOURCE: "sources", IrElement.STEP: "steps", IrElement.OUTPUT: "outputs",
               IrElement.NOTIFICATION: "notifications", IrElement.APPROVAL: "approvals",
               IrElement.PARAM: "params"}
_KIND_OF = {v: k for k, v in _SECTION_OF.items()}
#: Sections whose element must not disappear on an answer (others reference them).
_KEEP_ON_DROP = frozenset({"sources", "steps", "params"})


class ClarifyError(RuntimeError):
    """An answer that cannot be applied — named, resolvable, never a silent no-op."""

    def __init__(self, code: str, message_vi: str) -> None:
        super().__init__(f"{code}: {message_vi}")
        self.code, self.message_vi = code, message_vi


@dataclass(frozen=True)
class Target:
    """The element a question is about: one item, or a whole kind (T-4 AD-T4-7)."""
    element_id: str
    section: str
    index: int | None          # None ⇒ kind-level question (``element_id`` = kind value)
    kind: IrElement            # what is re-extracted (RULE for a clean/aggregate rule)

    @property
    def kind_level(self) -> bool:
        return self.index is None


# ── state helpers (pure) ──────────────────────────────────────────────────────

def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def open_questions(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Open questions in the order the compiler reads them (``compose.compose_from_ir``):
    the IR's own, then the DERIVED ones (dry run / frame business checks, D-7 / D-8 —
    recomputed on every compose, stored beside the IR as ``derived_questions``) — minus
    those whose element is recorded as a gap. A derived question holds a pending node
    exactly like an IR one, so it must be answerable the same way (review Pass 2)."""
    gapped = {g.get("element_id") for g in state.get(GAPS) or [] if isinstance(g, Mapping)}
    out: list[dict[str, Any]] = []
    seen: set[Any] = set()
    for q in [*((state.get(IR) or {}).get(QUESTIONS) or []),
              *(state.get(DERIVED) or [])]:
        if isinstance(q, Mapping) and q.get("element_id") not in gapped \
                and q.get("id") not in seen:
            seen.add(q.get("id"))
            out.append(dict(q))
    return out


def answers_so_far(state: Mapping[str, Any], element_id: str) -> int:
    return sum(1 for p in state.get(PATCHES) or []
               if isinstance(p, Mapping) and p.get("element_id") == element_id
               and p.get("outcome") != "gap")


def pick_question(state: Mapping[str, Any], element_id: str | None) -> dict[str, Any]:
    """The open question answered: the first one ON ``element_id``, or (``None``) the first
    open question in IR order — the one the Portal shows first."""
    for q in open_questions(state):
        if element_id is None or q.get("element_id") == element_id:
            return q
    raise ClarifyError("NO_OPEN_QUESTION",
                       "Không có câu hỏi nào đang mở cho phần này của bản nháp.")


def locate(ir: Mapping[str, Any], question: Mapping[str, Any]) -> Target:
    eid = str(question.get("element_id") or "")
    for section, _ in SECTIONS:
        for i, el in enumerate(ir.get(section) or []):
            if isinstance(el, Mapping) and el.get("id") == eid:
                kind = _KIND_OF[section]
                if section == "steps" and el.get("kind") in RULE_STEP_KINDS and (
                        question.get("reason") in RULE_REASONS
                        or str(question.get("id", "")).startswith("q_rule_")):
                    kind = IrElement.RULE
                return Target(eid, section, i, kind)
    if eid in {k.value for k in _SECTION_OF}:
        kind = IrElement(eid)
        return Target(eid, _SECTION_OF[kind], None, kind)
    raise ClarifyError("ELEMENT_NOT_FOUND", "Câu hỏi trỏ tới phần tử không còn trong bản nháp.")


def ops_between(section: str, index: int | None, before: Any, after: Any,
                rule: bool = False) -> list[dict[str, Any]]:
    """RFC-6902-shaped ops of one element patch (audit/history, D-10)."""
    if index is None:
        return [{"op": "replace", "path": f"/{section}", "value": after}]
    path = f"/{section}/{index}" + ("/rule" if rule else "")
    if _canon(before) == _canon(after):
        return []
    if after is None:
        return [{"op": "remove", "path": path}]
    if before is None:
        return [{"op": "add", "path": path, "value": after}]
    return [{"op": "replace", "path": path, "value": after}]


def assert_only_target_changed(before: Mapping[str, Any], after: Mapping[str, Any],
                               target_ids: set[str], *, keep_locked: bool = False) -> None:
    """R-9 invariant: every element and question NOT about the target is byte-identical
    and in the same order. ``keep_locked`` (v3, D-25): a skill locked in ``before`` is
    byte-identical too even when targeted (only a review edit may touch it). A violation
    is a code bug ⇒ raise (never persisted)."""
    if keep_locked:
        locked = {e.get("id") for section, _ in SECTIONS for e in before.get(section) or []
                  if (e.get("review") or {}).get("state") == "locked"}
        if [_canon(e) for s, _ in SECTIONS for e in before.get(s) or [] if e.get("id") in locked] \
                != [_canon(e) for s, _ in SECTIONS for e in after.get(s) or []
                    if e.get("id") in locked]:
            raise AssertionError(f"IR edit touched locked skill(s) {sorted(locked)}")
    for section, _ in [*SECTIONS, (QUESTIONS, "")]:
        key = "element_id" if section == QUESTIONS else "id"
        keep = [_canon(e) for e in before.get(section) or [] if e.get(key) not in target_ids]
        now = [_canon(e) for e in after.get(section) or [] if e.get(key) not in target_ids]
        if keep != now:
            raise AssertionError(f"IR patch touched {section} outside {sorted(target_ids)}")


# ── re-extraction of ONE element ─────────────────────────────────────────────

def _context(question: Mapping[str, Any], current: Any, answer_turn: int) -> str:
    shown = _canon(current) if current is not None else "(none)"
    return ("Clarification — re-extract ONLY the element below; every other element is "
            f"fixed.\nElement {question.get('element_id')} (current value): {shown}\n"
            f"Question the platform asked: {question.get('text', '')}\n"
            f"The person's answer is [turn {answer_turn}]; it is new evidence. Keep the id.")


def _single(schema: dict[str, Any], kind: IrElement, element_id: str) -> dict[str, Any]:
    schema["properties"]["items"].update(minItems=1, maxItems=1)
    props = schema["$defs"][prompts.ELEMENT_DEFS[kind]]["properties"]
    props["id"] = {"type": "string", "enum": [element_id]}
    return schema


def _v3_body(ctx: Any, answer_turn: int) -> str:
    """The non-turn part of an assembled context (D-33) + the edit instruction."""
    from .context import render
    body = render({}, ctx.element, ctx.summaries, ctx.other_skills, ctx.sample_rows, ctx.enums)
    return (body.split("\n\n", 2)[2] + f"\n\nThe teacher's words [turn {answer_turn}] are new "
            "evidence: return ONLY the skill being taught (same id); read-only skills stay.")


def reextract(target: Target, question: Mapping[str, Any], *, ir: Mapping[str, Any],
              source_turns: Sequence[str], stored_turns: Sequence[str] | None, answer: str,
              samples: Sequence[SampleFile], tenant_id: str, llm: LLMService,
              context: Any = None) -> tuple[Any, list[dict[str, Any]], list[str]]:
    """Ask the model again for the target only → ``(items | rule answer, questions, turns)``.

    One redaction pass over the old turns + the answer + the context (one token map); the
    old turns must come out exactly as stored (the IR's offsets index them) ⇒ else raise.
    ``context`` (v3, a ``context.AssembledContext``): only its selected turns and its
    bounded body reach the model, the request is budget-gated by kind (D-25, D-33); a
    ``target.index`` past the section end = a new element (``skill_add``)."""
    _ensure_policy_registered()
    instr = [instruction_text(t) for t in [*source_turns, answer]]
    rows = ir.get(target.section) or []
    current = (ir.get(target.section) if target.kind_level
               else rows[target.index] if target.index < len(rows) else None)
    if target.kind is IrElement.RULE:
        current = (current or {}).get("rule")
    body = _context(question, current, len(source_turns)) if context is None \
        else _v3_body(context, len(source_turns))
    parts, cands, report, token_map, _ = redact_parts(
        [*instr, body], sample_candidates(samples), tenant_id)
    model_turns, context_text = parts[:-1], parts[-1]
    if stored_turns is not None and model_turns[:len(stored_turns)] != list(stored_turns):
        raise ClarifyError("TURNS_DRIFT", "Các lượt mô tả gốc đã đổi — cần đề xuất lại bản nháp.")
    sent: Any = model_turns if context is None else {t: model_turns[t] for t in context.turn_ids}
    run = ExtractionRun(llm, tenant_id, not report.get("skipped", True),
                        context_kind=None if context is None else context.kind)
    files = {s.file: list(s.columns) for s in samples}
    sources, steps = list(ir.get("sources") or []), list(ir.get("steps") or [])
    known = {s["id"]: s.get("name") or s.get("sample_file") or s.get("acquire", "")
             for s in sources}
    known.update({s["id"]: s.get("name") or s.get("kind", "") for s in steps})
    if target.kind is IrElement.RULE:
        step = ir["steps"][target.index]
        cols = stream_columns(step, {e["id"]: e for e in sources + steps}, files)
        user = prompts.rule_user_prompt(turns=sent, step=step, columns=cols,
                                        candidates={c: cands[c] for c in cols if c in cands})
        got = run.items(ElementAsk(IrElement.RULE, prompts.rule_schema(columns=cols),
                             f"{user}\n\n{context_text}"), whole=True)
        if got and "rule" in got:
            got = {"rule": unredact_item({"rule": got["rule"]}, token_map)["rule"]}
        return got, run.questions, model_turns
    narrow: dict[str, Any] = {
        IrElement.SOURCE: {"param_keys": [p["param"]["key"] for p in ir.get("params") or []]},
        IrElement.STEP: {"source_ids": [s["id"] for s in sources]},
        IrElement.NOTIFICATION: {"refs": list(known), "channels": list(CHANNEL_PHRASES)},
        IrElement.PARAM: {}}.get(target.kind, {"refs": list(known)})
    schema = prompts.element_schema(target.kind, files=list(files),
                                    turns=len(model_turns) if context is None else context.turn_ids,
                                    columns=[c for cs in files.values() for c in cs], **narrow)
    if not target.kind_level:
        schema = _single(schema, target.kind, target.element_id)
    user = prompts.user_prompt(turns=sent, files=files, known=known)
    k = CONSENSUS_SAMPLES if target.kind in CONSENSUS_ELEMENTS else 1
    items = [unredact_item(i, token_map)
             for i in run.items(ElementAsk(target.kind, schema, f"{user}\n\n{context_text}", k))]
    for item in items:
        if target.kind is IrElement.SOURCE and item.get("sample_file") in files:
            item["columns"] = list(files[item["sample_file"]])
    return items, run.questions, model_turns


# ── apply the patch (T-5 on the target only) ──────────────────────────────────

def _question_from(q: Mapping[str, Any], element_id: str) -> dict[str, Any]:
    tail = f"clarify_{element_id}_{q['reason']}".lower()
    qid = "q_" + "".join(c if c.isalnum() else "_" for c in tail)
    return {"id": qid, "element_id": element_id, "reason": q["reason"], "text": q["text"]}


def _rule_question(got: Any, step: Mapping[str, Any]) -> dict[str, Any] | None:
    """A rule answer that is not a Rule IR ⇒ the platform question for it (T-4 parity)."""
    if got and "rule" in got:
        return None
    reason = PendingReason(got["pending"]) if got and "pending" in got \
        else PendingReason.SCHEMA_INVALID
    return {"reason": reason.value, "text": prompts.question_text(
        reason, IrElement.RULE, str(step.get("name") or step.get("id")))}


def _patch_rule(out: dict[str, Any], target: Target, got: Any,
                asked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    step = out["steps"][target.index]
    before = copy.deepcopy(step.get("rule"))
    question = _rule_question(got, step)
    if question:
        asked.append(question)
    else:
        # the UN-narrowed contract (narrowed ⊂ contract: a miss is a code bug — fail loud)
        Draft202012Validator(prompts.contract_rule_schema()).validate(got["rule"])
        step["rule"] = got["rule"]
    return ops_between("steps", target.index, before, step.get("rule"), rule=True)


def _patch_items(ir: Mapping[str, Any], out: dict[str, Any], target: Target, got: Any, *,
                 turns: Sequence[str], sample_dicts: list[dict[str, Any]],
                 channels: Mapping[str, Sequence[str]], recipient_policy: Any,
                 issues: list[IrIssue]) -> tuple[list[dict[str, Any]], set[str]]:
    section, idx, eid = target.section, target.index, target.element_id
    assembled = assemble_ir({section: list(got or [])}, turns=turns, samples=sample_dicts)
    issues += assembled.issues
    grounded = assembled.ir[section]
    if target.kind_level:
        out[section] = grounded
    elif grounded:
        out[section][idx] = grounded[0]
    elif got and section not in _KEEP_ON_DROP:
        out[section].pop(idx)       # grounded nowhere but pasted data ⇒ dropped (D-15)
    elif got:                       # a source/step/param others reference: keep + ask again
        issues.append(IrIssue("evidence_missing", eid, PendingReason.EVIDENCE_MISSING))
    gov_ir, gov = apply_governance(out, turns=turns, channels=channels,
                                   recipient_policy=recipient_policy)
    issues += gov
    if target.kind_level:
        out[section] = list(gov_ir[section])
        if section in ("steps", "outputs"):  # a model reading: the end of its stream (K3)
            issues += rewire_streams(out, only={e.get("id") for e in out[section]})
        return (ops_between(section, None, ir.get(section), out[section]),
                {e.get("id") for e in out[section]} | {eid})
    mine = next((e for e in gov_ir[section] if e.get("id") == eid), None)
    pos = next((i for i, e in enumerate(out[section]) if e.get("id") == eid), None)
    if pos is not None and mine is not None:
        out[section][pos] = mine
    elif pos is not None and section not in _KEEP_ON_DROP:
        out[section].pop(pos)       # governance rejected it (B / C / F)
    if section in ("steps", "outputs"):
        issues += rewire_streams(out, only={eid})
    after = next((e for e in out[section] if e.get("id") == eid), None)
    return ops_between(section, idx, ir[section][idx], after), {eid}


def apply_patch(ir: Mapping[str, Any], target: Target, got: Any,
                extract_questions: Sequence[Mapping[str, Any]], *, turns: Sequence[str],
                samples: Sequence[SampleFile], channels: Mapping[str, Sequence[str]],
                recipient_policy: Any) -> tuple[dict[str, Any], list[dict[str, Any]], set[str]]:
    """The patched IR, its JSON-Patch ops and the target ids. Pure (no model, no I/O):
    the target is replaced, grounded, governed and validated; the questions of the target
    are rebuilt from those findings only; everything else is asserted unchanged."""
    sample_dicts = [{"file": s.file, "columns": list(s.columns),
                     "rows": [list(r) for r in s.rows]} for s in samples]
    old_ids = {target.element_id}
    if target.kind_level:
        old_ids |= {e.get("id") for e in ir.get(target.section) or []}
    out = copy.deepcopy(dict(ir))
    out[QUESTIONS] = [q for q in out.get(QUESTIONS) or [] if q.get("element_id") not in old_ids]
    asked = [dict(q) for q in extract_questions if q.get("reason")]
    issues: list[IrIssue] = []
    if target.kind is IrElement.RULE:
        ops, new_ids = _patch_rule(out, target, got, asked), {target.element_id}
    else:
        ops, new_ids = _patch_items(ir, out, target, got, turns=turns,
                                    sample_dicts=sample_dicts, channels=channels,
                                    recipient_policy=recipient_policy, issues=issues)
    issues += validate_ir(out, turns=turns, samples=sample_dicts)
    issues += business_issues(out, turns=turns, samples=sample_dicts)
    out[QUESTIONS] = list(out[QUESTIONS]) + list(
        {q["id"]: q for q in (_question_from(a, target.element_id) for a in asked)}.values())
    out = attach_questions(out, [i for i in issues
                                 if i.action == QUESTION and i.element_id in new_ids])
    target_ids = old_ids | new_ids
    assert_only_target_changed(ir, out, target_ids)
    return out, ops, target_ids


# ── the D-20 entry ───────────────────────────────────────────────────────────

def _audit(tenant_id: str, session_id: str, actor: str, record: Mapping[str, Any]) -> None:
    from ..ai_team_audit import record_audit_event
    record_audit_event(tenant_id=tenant_id, session_id=session_id, user_id=actor,
                       action="ir_patch", phase="clarify",
                       before_state={"element_id": record["element_id"],
                                     "attempt": record["attempt"]},
                       after_state={"outcome": record["outcome"],
                                    "paths": [o["path"] for o in record.get("ops") or []]})


def recompose(session: Mapping[str, Any], state: dict[str, Any], *, tenant_id: str,
              samples: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """T-8's reusable halves over the PATCHED IR: compile (T-6, whole IR) + dry run under
    the draft's stored clock + persist through ``mutate_draft`` (draft and ``process_ir``
    in ONE mutation, version-checked). No extraction ⇒ no other element can move."""
    from ..trial_runner import trial_clock
    from . import compose
    composed = compose.compose_from_ir(
        state[IR], turns=state[TURNS], samples=samples,
        run_clock=state.get("dry_run_clock") or trial_clock(compose.run_now()),
        name=str(session.get("name") or ""))
    state["derived_questions"] = composed.derived_questions
    compose.persist(session, composed, state, tenant_id=tenant_id, action="answer_question")
    return compose.proposal_response(composed.team_proposal)


def answer_v2(session: dict[str, Any], *, element_id: str | None, text: str, tenant_id: str,
              locale: str = "vi", actor: str = "", llm: LLMService | None = None,
              recompose_fn: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """Apply the person's ``text`` as the answer to the open question on ``element_id``
    (``None`` = the first open question) and return the recomposed ``team_proposal`` with
    a ``clarify`` summary (module docstring). Raises :class:`ClarifyError` (named) and
    :class:`ComposeVersionUnsupported` (not a v2 session)."""
    del locale  # platform copy is vi (D-15); kept for the D-20 signature
    from ...notify_recipient_policy import for_tenant_or_closed
    from . import compose
    version = session_compose_version(session)
    if version != COMPOSE_V2:
        raise ComposeVersionUnsupported(version, "only a v2 session has an IR to patch")
    answer = str(text or "").strip()
    state = session.get(PROCESS_IR_KEY)
    if not answer:
        raise ClarifyError("ANSWER_EMPTY", "Câu trả lời trống.")
    if not isinstance(state, Mapping) or not isinstance(state.get(IR), Mapping):
        raise ClarifyError("IR_MISSING", "Bản nháp chưa có quy trình — hãy đề xuất đội trước.")
    sid = str(session.get("session_id") or "")
    question = pick_question(state, element_id)
    eid = str(question["element_id"])
    attempt = answers_so_far(state, eid) + 1
    record: dict[str, Any] = {"element_id": eid, "question_id": question.get("id"),
                              "attempt": attempt,
                              "at": datetime.now(timezone.utc).isoformat()}
    new_state = dict(state)
    if attempt > MAX_ANSWERS:  # R-9: the 4th answer records the gap; the node stays pending
        record.update(outcome="gap", ops=[])
        new_state[GAPS] = [*(state.get(GAPS) or []),
                           {"element_id": eid, "reason": question.get("reason"),
                            "status": GAP_STATUS, "at": record["at"]}]
        new_state[PATCHES] = [*(state.get(PATCHES) or []), record]
        from services.api.teams_session_store import get_teams_session_store
        get_teams_session_store().update(sid, expect_tenant=tenant_id,
                                         **{PROCESS_IR_KEY: new_state})
        _audit(tenant_id, sid, actor, record)
        return {**compose.proposal_response(session.get("team_proposal") or {}),
                "clarify": _summary(record, new_state)}
    base = list(state.get(SOURCE_TURNS) or compose.request_turns(session))  # the request = turn 0
    samples = compose.session_samples(session)
    files = [SampleFile(str(s["file"]), tuple(s["columns"]), tuple(map(tuple, s["rows"])))
             for s in samples]
    ir = upgrade_ir(state[IR])  # D-29: a stored 2.0 IR is read as 2.1 (fail loud otherwise)
    target = locate(ir, question)
    got, asked, turns = reextract(target, question, ir=ir, source_turns=base,
                                  stored_turns=state.get(TURNS), answer=answer,
                                  samples=files, tenant_id=tenant_id, llm=llm or LLMService())
    patched, ops, target_ids = apply_patch(
        ir, target, got, asked, turns=turns, samples=files, channels=CHANNEL_PHRASES,
        recipient_policy=for_tenant_or_closed(tenant_id))
    still = [q for q in patched.get(QUESTIONS) or [] if q.get("element_id") in target_ids]
    record.update(outcome="pending" if still else "resolved", ops=ops, answer_turn=len(base))
    new_state.update({IR: patched, TURNS: turns, SOURCE_TURNS: [*base, answer],
                      PATCHES: [*(state.get(PATCHES) or []), record]})
    result = (recompose_fn or recompose)(session, new_state, tenant_id=tenant_id,
                                         samples=samples)
    _audit(tenant_id, sid, actor, record)
    return {**result, "clarify": _summary(record, new_state)}


def _summary(record: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    return {"element_id": record["element_id"], "question_id": record.get("question_id"),
            "attempt": record["attempt"], "max_answers": MAX_ANSWERS,
            "outcome": record["outcome"],
            "open_questions": [{"id": q.get("id"), "element_id": q.get("element_id"),
                                "reason": q.get("reason")} for q in open_questions(state)]}


__all__ = ["ClarifyError", "GAP_STATUS", "MAX_ANSWERS", "PROCESS_IR_KEY", "Target", "answer_v2",
           "answers_so_far", "apply_patch", "assert_only_target_changed", "locate",
           "open_questions", "ops_between", "pick_question", "recompose", "reextract"]
