"""Per-element Process IR extraction (spec teach-compose-v2 R-3, R-13, D-1, D-9, D-14, D-15).

The ONLY place v2 compose asks a model anything. Each element kind is one small forced-tool
call through the single LLM gateway (``LLMService.complete_with_tool``, feature
``teach_ir.<element>`` ⇒ one ``ai_invocations`` row per call, temperature 0, token caps),
whose tool schema is the CONTRACT narrowed with enums from the data (:mod:`.prompts`).
An answer that fails the schema gets exactly ONE repair turn listing the located problems;
still invalid ⇒ the element becomes a question (R-9). The variance set (sources,
parameters, notifications, approvals) is asked :data:`CONSENSUS_SAMPLES` times and only
facts a majority states survive (element-level self-consistency; ids, names and wording
are not facts). The model never writes graph structure — the deterministic compiler does.

Harness mapping (rules §0): **Tool** (one gateway, closed schemas) · **Validation** (JSON
Schema + one repair + majority vote, fail-loud counts) · **Security** (redaction before
the model — the requirement-text policy entry ``job_analyzer.apply_redaction``, strict ⇒
fail-closed; only the person's instruction lines are sent, pasted data is cut by
``_text_provenance``; sample cells reach the model only as redacted candidate values of
the column a rule reads) · **Observability** (``agentos_teach_ir_*`` metrics, D-14).

Order (each round needs ids of the previous one): params → sources (``map_over`` names a
param key) → steps (inputs name sources) → one more step call for exactly the instruction
clauses no element covers yet (:mod:`.coverage`, G-S1) → {one Rule IR per clean/aggregate
step, outputs, notifications, approvals} in parallel. Evidence quotes stay as the model wrote
them against :attr:`ExtractionResult.turns` — the text the model saw — so the IR assembler
computes offsets on exactly that text (D-2, Pass 1 F5). Every other field is unredacted.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match

from services.notifications.channels import CHANNEL_PHRASES

from .. import injection_defense
from .._text_provenance import header_line, instruction_text
from ..job_analyzer import RedactionStrictError, _ensure_policy_registered, apply_redaction
from ..llm_service import LLMService, LLMUnavailableError
from ..redactor import Redactor
from . import context as lesson_context
from . import metrics as ir_metrics
from . import prompts
from .coverage import answering, merge_in_order, uncovered_clauses
from .derive import bind_samples, split_per_input
from .enums import (
    IR_VERSION, ConsensusResult, ContextCallKind, ExtractOutcome, IrElement, PendingReason,
    StepKind,
)

logger = logging.getLogger(__name__)

#: Answers per element of the variance set (odd ⇒ no tie when all parse; D-13 constant).
CONSENSUS_SAMPLES = 3
CONSENSUS_ELEMENTS = frozenset({IrElement.SOURCE, IrElement.PARAM,
                                IrElement.NOTIFICATION, IrElement.APPROVAL})
#: Structured extraction, not generation: greedy decoding (same reason as the v1 analyzer).
EXTRACT_TEMPERATURE = 0.0
#: Output-token cap per call — small schemas, small answers (a runaway answer fails loud).
MAX_TOKENS: dict[IrElement, int] = {
    IrElement.SOURCE: 1500, IrElement.PARAM: 1500, IrElement.STEP: 2500,
    IrElement.RULE: 2500, IrElement.OUTPUT: 800, IrElement.NOTIFICATION: 800,
    IrElement.APPROVAL: 800,
}
#: Rule kinds whose cleaning logic is one Rule IR (D-5: clean, aggregate).
RULE_STEP_KINDS = frozenset({StepKind.CLEAN.value, StepKind.AGGREGATE.value})
MAX_CANDIDATES = 8          # distinct sample values shown per column read by a rule
MAX_CANDIDATE_CHARS = 60
MAX_PROBLEMS = 12           # located schema problems shown in the repair turn
_PART_SEP = "\n␞\n"    # record separator: one redaction pass, one token map
#: Not facts for the vote (wording, display, ids, evidence).
_NOT_FACTS = frozenset({"id", "name", "label", "key", "evidence", "approver",
                        "recipients", "values"})
_IR_FIELDS = {IrElement.SOURCE: "sources", IrElement.STEP: "steps",
              IrElement.OUTPUT: "outputs", IrElement.NOTIFICATION: "notifications",
              IrElement.APPROVAL: "approvals", IrElement.PARAM: "params"}


@dataclass(frozen=True)
class SampleFile:
    """A sample file attached to the session (header + a few rows), or a pasted header."""
    file: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...] = ()


@dataclass
class ExtractionResult:
    """Extracted elements before assembly (T-5 assigns offsets, checks refs and spans)."""
    turns: list[str]
    elements: dict[str, list[dict[str, Any]]]
    questions: list[dict[str, Any]] = field(default_factory=list)
    split: dict[str, int] = field(default_factory=dict)
    security_events: list[str] = field(default_factory=list)
    redaction_report: dict[str, Any] = field(default_factory=dict)

    def partial_ir(self) -> dict[str, Any]:
        """The eight ProcessIr arrays (offsets not yet computed)."""
        return {"ir_version": IR_VERSION, **{k: list(self.elements.get(k, []))
                                         for k in _IR_FIELDS.values()},
                "questions": list(self.questions)}


@dataclass
class ElementAsk:
    element: IrElement
    schema: dict[str, Any]
    user: str
    samples: int = 1


# ── validation ──────────────────────────────────────────────────────────────

def _leaves(err: ValidationError) -> list[ValidationError]:
    return [leaf for sub in err.context for leaf in _leaves(sub)] if err.context else [err]


def _located(err: ValidationError) -> str:
    """The problem inside the ``oneOf``/``anyOf`` branch that got FURTHEST into the answer
    (deepest path; ``best_match`` on a tie) — "col: 'Z' is not one of …", not "no branch"."""
    leaves = _leaves(err)
    depth = max(len(leaf.absolute_path) for leaf in leaves)
    deepest = best_match([leaf for leaf in leaves if len(leaf.absolute_path) == depth])
    path = "/".join(str(p) for p in deepest.absolute_path) or "(root)"
    return f"{path}: {deepest.message[:200]}"


def schema_problems(schema: dict[str, Any], answer: Any) -> list[str]:
    """Located problems of ``answer`` against ``schema`` (``[]`` = valid)."""
    if not isinstance(answer, dict):
        return ["(root): the answer is not a JSON object"]
    errors = sorted(Draft202012Validator(schema).iter_errors(answer),
                    key=lambda e: list(e.absolute_path))
    return list(dict.fromkeys(_located(e) for e in errors))[:MAX_PROBLEMS]


# ── one call + its one repair ───────────────────────────────────────────────

def _call(llm: LLMService, element: IrElement, system: str, user: str,
          schema: dict[str, Any], meta: dict[str, Any]) -> Any:
    name = prompts.tool_name(element)
    resp = llm.complete_with_tool(
        feature=f"teach_ir.{element.value}", system_prompt=system, user_prompt=user,
        tools=[{"name": name, "description": f"Submit the {element.value} elements",
                "input_schema": schema}],
        tool_choice={"type": "tool", "name": name}, metadata=meta,
        max_tokens=MAX_TOKENS[element], temperature=EXTRACT_TEMPERATURE,
        # ADR-0092: schema-enforced output where the tier's endpoint supports it (OQ-2);
        # elsewhere the forced tool path, unchanged. The validation below runs either way.
        json_schema_output=True)
    return resp.tool_input


def _ask_once(llm: LLMService, ask: ElementAsk, meta: dict[str, Any]
              ) -> tuple[Any, ExtractOutcome, list[str]]:
    t0 = time.monotonic()
    try:
        system, user, _ = injection_defense.defended_prompt(
            prompts.system_prompt(ask.element), ask.user, surface="process_ir")
        answer = prompts.mint_ids(ask.element, _call(llm, ask.element, system, user, ask.schema, meta))
        problems = schema_problems(ask.schema, answer)
        outcome = ExtractOutcome.VALID
        if problems:  # exactly ONE repair turn, told what the schema rejected
            answer = prompts.mint_ids(ask.element, _call(
                llm, ask.element, system, prompts.repair_prompt(user, answer, problems),
                ask.schema, meta))
            problems = schema_problems(ask.schema, answer)
            outcome = ExtractOutcome.QUESTION if problems else ExtractOutcome.REPAIRED
    except LLMUnavailableError:
        ir_metrics.record_extract(ask.element, ExtractOutcome.ERROR)
        raise
    finally:
        ir_metrics.observe_extract_seconds(ask.element, time.monotonic() - t0)
    ir_metrics.record_extract(ask.element, outcome)
    if problems:
        logger.warning("teach_ir.%s: schema-invalid after repair: %s",
                       ask.element.value, problems[:3])
    return (None if problems else answer), outcome, problems


def _parallel(fns: Sequence[Callable[[], Any]]) -> list[tuple[Any, BaseException | None]]:
    """Run ``fns`` concurrently; results in SUBMISSION order as ``(value, error)``."""
    def capture(fn: Callable[[], Any]) -> tuple[Any, BaseException | None]:
        try:
            return fn(), None
        except Exception as exc:  # noqa: BLE001 - handed back to the caller, who re-raises
            return None, exc
    if len(fns) <= 1:
        return [capture(fn) for fn in fns]
    with ThreadPoolExecutor(max_workers=len(fns), thread_name_prefix="teach-ir") as pool:
        futures = [pool.submit(contextvars.copy_context().run, capture, fn) for fn in fns]
    return [f.result() for f in futures]


# ── element-level consensus ─────────────────────────────────────────────────

def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canon(value).encode()).hexdigest()


def _facts(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _facts(v) for k, v in value.items() if k not in _NOT_FACTS}
    if isinstance(value, list):
        return [_facts(v) for v in value]
    return value


def _keyed(items: list[dict[str, Any]]) -> list[tuple[tuple[str, int], dict[str, Any]]]:
    seen: dict[str, int] = {}
    out = []
    for item in items:
        ident = _canon(_facts(item))
        seen[ident] = seen.get(ident, 0) + 1
        out.append(((ident, seen[ident]), item))
    return out


def vote(answers: list[list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], int]:
    """Majority vote over valid answers → ``(kept items, identities dropped)``.

    A fact (wording-free identity + occurrence) is kept with ≥ ``valid // 2 + 1`` answers;
    its item is the holder with the smallest content digest; order follows the answer that
    agrees most with the majority (digest on a tie) — any order of the same answers gives
    the same result. Pure."""
    if not answers:
        return [], 0
    need = len(answers) // 2 + 1
    keyed = [_keyed(a) for a in answers]
    holders: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for answer in keyed:
        for key, item in answer:
            holders.setdefault(key, []).append(item)
    kept = {k for k, v in holders.items() if len(v) >= need}
    base = min(keyed, key=lambda a: (-sum(k in kept for k, _ in a), _digest([i for _, i in a])))
    order = [k for k, _ in base if k in kept] + sorted(kept - {k for k, _ in base})
    return ([min(holders[k], key=_digest) for k in order], len(holders) - len(kept))


def _unique_ids(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    for item in items:
        base, n = item.get("id", ""), 1
        while item.get("id") in seen:
            n += 1
            item["id"] = f"{base}_{n}"
        seen.add(item.get("id", ""))
    return items


# ── the extraction ──────────────────────────────────────────────────────────

class ExtractionRun:
    """``context_kind`` (v3, D-33): every request is checked on ``context.BUDGETS`` before
    the gateway — over ⇒ ``ContextBudgetExceeded``, no model call (``None`` = v2)."""

    def __init__(self, llm: LLMService, tenant_id: str, redaction_applied: bool,
                 context_kind: ContextCallKind | None = None) -> None:
        self.llm, self.tenant_id = llm, tenant_id
        self.redaction_applied = redaction_applied
        self.context_kind = context_kind
        self.questions: list[dict[str, Any]] = []
        self.split: dict[str, int] = {}

    def meta(self, sample: int | None) -> dict[str, Any]:
        meta = {"tenant_id": self.tenant_id or "__default__", "dataset_kind": "synthetic",
                "redaction_applied": self.redaction_applied}
        if sample is not None:  # one ai_invocations row per consensus answer
            meta["consensus_sample"] = sample
        return meta

    def question(self, element: IrElement, element_id: str, reason: PendingReason,
                 name: str = "") -> None:
        qid = "q_" + "".join(c if c.isalnum() else "_" for c in
                             f"{element.value}_{element_id}".lower())
        self.questions.append({"id": qid, "element_id": element_id, "reason": reason.value,
                               "text": prompts.question_text(reason, element, name)})

    def items(self, ask: ElementAsk, *, whole: bool = False) -> Any:
        """Ask once (or k times + vote); a kind no answer satisfies becomes a question.
        ``whole`` = return the first valid answer object as is (Rule IR call)."""
        k = ask.samples
        if self.context_kind is not None:  # the whole first request: system + user + schema
            system, user, _ = injection_defense.defended_prompt(
                prompts.system_prompt(ask.element), ask.user, surface="process_ir")
            lesson_context.check(self.context_kind, lesson_context.estimate_tokens(
                system, user, json.dumps(ask.schema, ensure_ascii=False)))
        runs = _parallel([lambda i=i: _ask_once(self.llm, ask, self.meta(i if k > 1 else None))
                          for i in range(k)])
        errors = [e for _, e in runs if e is not None]
        for err in errors:  # only a gateway outage of SOME samples is tolerated
            if not isinstance(err, LLMUnavailableError):
                raise err
        valid = [r[0] for r, e in runs if e is None and r[0] is not None]
        if len(errors) == k:
            raise errors[0]
        if whole:
            return valid[0] if valid else None
        if not valid:
            self.question(ask.element, ask.element.value, PendingReason.SCHEMA_INVALID)
            return []
        answers = [list(a.get("items") or []) for a in valid]
        if k == 1:
            return answers[0]
        kept, dropped = vote(answers)
        ir_metrics.record_consensus(ask.element, ConsensusResult.SPLIT if dropped
                                    else ConsensusResult.AGREED)
        if dropped:
            self.split[ask.element.value] = dropped
        return kept


def _sample_files(raw_turns: Sequence[str], samples: Sequence[SampleFile]
                  ) -> dict[str, list[str]]:
    files = {s.file: list(s.columns) for s in samples if s.file and s.columns}
    for turn in raw_turns:
        for line in str(turn or "").splitlines():
            found = header_line(line)
            if found and found[0] not in files:
                files[found[0]] = found[1]
    return files


def sample_candidates(samples: Sequence[SampleFile]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s in samples:
        for row in s.rows:
            for col, value in zip(s.columns, row):
                if isinstance(value, str) and value.strip():
                    vals = out.setdefault(col, [])
                    v = value.strip()[:MAX_CANDIDATE_CHARS]
                    if v not in vals and len(vals) < MAX_CANDIDATES:
                        vals.append(v)
    return out


def redact_parts(turns: list[str], cands: dict[str, list[str]], tenant_id: str
            ) -> tuple[list[str], dict[str, list[str]], dict[str, Any], Any, list[str]]:
    """One redaction pass (one token map) over the turns + candidate values, then the
    injection sanitizer. A pass that changes the part count is refused (fail-closed)."""
    flat = [(c, v) for c, vals in cands.items() for v in vals]
    parts = [*turns, *(v for _, v in flat)]
    text, report, token_map = apply_redaction(_PART_SEP.join(parts), tenant_id)
    out = text.split(_PART_SEP) if parts else []
    if len(out) != len(parts):
        raise RedactionStrictError("redaction changed the part structure; refusing to send")
    events: list[str] = []
    clean = []
    for part in out:
        cleaned, found = injection_defense.sanitize_input(part)
        clean.append(cleaned)
        events.extend(found)
    red_cands: dict[str, list[str]] = {}
    for (col, _), value in zip(flat, clean[len(turns):]):
        red_cands.setdefault(col, []).append(value)
    return clean[:len(turns)], red_cands, report, token_map, events


def unredact_item(item: dict[str, Any], token_map: Any) -> dict[str, Any]:
    if token_map is None:
        return item
    red = Redactor()
    return {k: (v if k == "evidence" else red.unredact_obj(v, token_map))
            for k, v in item.items()}


def stream_columns(step: dict[str, Any], by_id: dict[str, dict[str, Any]],
                    files: dict[str, list[str]], depth: int = 0) -> list[str]:
    cols: list[str] = []
    for ref in step.get("inputs") or []:
        node = by_id.get(ref) or {}
        if ref.startswith("src_"):
            cols += files.get(node.get("sample_file") or "", [])
        elif node and depth < len(by_id):
            cols += stream_columns(node, by_id, files, depth + 1)
    return list(dict.fromkeys(cols)) or [c for cs in files.values() for c in cs]


def extract_process_ir(turns: Sequence[str], samples: Sequence[SampleFile] = (), *,
                       tenant_id: str, llm: LLMService | None = None,
                       plan_budget: bool = False) -> ExtractionResult:
    """Extract every element kind of a taught process from the chat ``turns``.

    ``plan_budget`` = v3 plan phase (D-33): ``turns`` = ``process_ir.turns`` (never the chat
    transcript / an assistant message); each element call is checked on the ``plan_element``
    budget first — over ⇒ :class:`.context.ContextBudgetExceeded` (no model call).

    Raises :class:`RedactionStrictError` (redaction cannot guarantee a PII-free payload)
    and :class:`LLMUnavailableError` (every answer of an element failed at the gateway):
    the caller maps both to its own error contract — never a silent partial IR."""
    _ensure_policy_registered()
    llm = llm or LLMService()
    files = _sample_files(turns, samples)
    instr = [instruction_text(t) for t in turns]
    model_turns, cands, report, token_map, events = redact_parts(
        instr, sample_candidates(samples), tenant_id)
    run = ExtractionRun(llm, tenant_id, not report.get("skipped", True),
                        ContextCallKind.PLAN_ELEMENT if plan_budget else None)
    n = len(model_turns)

    def ask(element: IrElement, user: str, **narrow: Any) -> list[dict[str, Any]]:
        k = CONSENSUS_SAMPLES if element in CONSENSUS_ELEMENTS else 1
        schema = prompts.element_schema(element, turns=n, files=list(files),
                                        columns=[c for cs in files.values() for c in cs],
                                        **narrow)
        return _unique_ids(run.items(ElementAsk(element, schema, user, k)))

    base_user = prompts.user_prompt(turns=model_turns, files=files)
    params = ask(IrElement.PARAM, base_user)
    keys = [p["param"]["key"] for p in params]
    sources = ask(IrElement.SOURCE, base_user, param_keys=keys)
    uploads = [{"file": s.file, "columns": list(s.columns)} for s in samples]
    bound = bind_samples(sources, uploads)  # the session's upload records (data provenance)
    for src in sources:  # columns come from the sample file, never from the model
        if src["id"] in bound:
            src["sample_file"] = bound[src["id"]][0]
        if src.get("sample_file") in files:
            src["columns"] = list(files[src["sample_file"]])
    known = {s["id"]: s.get("name") or s.get("sample_file") or s["acquire"] for s in sources}
    steps = ask(IrElement.STEP, prompts.user_prompt(turns=model_turns, files=files,
                                                    known=known), source_ids=list(known))
    # G-S1: instruction clauses no element covers yet ⇒ ONE more step call for exactly them.
    gaps = uncovered_clauses(model_turns, [*params, *sources, *steps])
    if gaps:
        with_steps = {**known, **{s["id"]: s.get("name") or s["kind"] for s in steps}}
        more = answering(ask(IrElement.STEP, prompts.user_prompt(
            turns=model_turns, files=files, known=with_steps,
            uncovered=[(t, text) for t, _, _, text in gaps]), source_ids=list(known)),
            gaps, model_turns)
        steps = merge_in_order(steps, _unique_ids(steps + more)[len(steps):], model_turns)
    steps = split_per_input(steps, RULE_STEP_KINDS, {**known, **{
        s["id"]: s.get("name") or s["kind"] for s in steps}})  # one-table kind per input
    by_id = {**{s["id"]: s for s in sources}, **{s["id"]: s for s in steps}}
    known.update({s["id"]: s.get("name") or s["kind"] for s in steps})
    refs = list(known)
    tail_user = prompts.user_prompt(turns=model_turns, files=files, known=known)
    rule_steps = [s for s in steps if s.get("kind") in RULE_STEP_KINDS]

    def rule_job(step: dict[str, Any]) -> Callable[[], Any]:
        cols = stream_columns(step, by_id, files)
        user = prompts.rule_user_prompt(turns=model_turns, step=step, columns=cols,
                                        candidates={c: cands[c] for c in cols if c in cands})
        return lambda: run.items(ElementAsk(IrElement.RULE, prompts.rule_schema(columns=cols),
                                      user), whole=True)

    jobs: list[Callable[[], Any]] = [
        lambda: ask(IrElement.OUTPUT, tail_user, refs=refs),
        lambda: ask(IrElement.NOTIFICATION, tail_user, refs=refs,
                    channels=list(CHANNEL_PHRASES)),
        lambda: ask(IrElement.APPROVAL, tail_user, refs=refs),
        *(rule_job(s) for s in rule_steps)]
    results = _parallel(jobs)
    for _, err in results:
        if err is not None:
            raise err
    outputs, notifications, approvals = (r for r, _ in results[:3])
    approvals = [a for a in approvals if a.get("intent") == "approve"]  # D-9: only approve
    rule_validator = Draft202012Validator(prompts.contract_rule_schema())
    for step, (answer, _) in zip(rule_steps, results[3:]):
        label = step.get("name") or step["id"]
        if answer is None:
            run.question(IrElement.RULE, step["id"], PendingReason.SCHEMA_INVALID, label)
        elif "pending" in answer:
            run.question(IrElement.RULE, step["id"], PendingReason(answer["pending"]), label)
        else:
            rule = unredact_item({"rule": answer["rule"]}, token_map)["rule"]
            rule_validator.validate(rule)  # contract check, fail loud (narrowed ⊂ contract)
            step["rule"] = rule

    elements = {_IR_FIELDS[IrElement.PARAM]: params, _IR_FIELDS[IrElement.SOURCE]: sources,
                _IR_FIELDS[IrElement.STEP]: steps, _IR_FIELDS[IrElement.OUTPUT]: outputs,
                _IR_FIELDS[IrElement.NOTIFICATION]: notifications,
                _IR_FIELDS[IrElement.APPROVAL]: approvals}
    for element, name in _IR_FIELDS.items():
        validator = Draft202012Validator(prompts.contract_element_schema(element))
        elements[name] = [unredact_item(i, token_map) for i in elements[name]]
        for item in elements[name]:
            validator.validate(item)  # narrowed ⊂ contract: a miss is a code bug, fail loud
    return ExtractionResult(turns=model_turns, elements=elements, questions=run.questions,
                            split=run.split, security_events=events,
                            redaction_report=report)


__all__ = [
    "CONSENSUS_ELEMENTS", "CONSENSUS_SAMPLES", "EXTRACT_TEMPERATURE", "ElementAsk",
    "ExtractionResult", "ExtractionRun", "MAX_TOKENS", "RedactionStrictError", "SampleFile",
    "extract_process_ir", "redact_parts", "sample_candidates", "schema_problems",
    "stream_columns", "unredact_item", "vote",
]
