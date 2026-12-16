"""Wiring of the teaching loop: teacher sentence → IR reference fields (spec teach-compose-v2
R-22, D-26, D-35; T-20).

Harness mapping (rules §0): **Context** (skills named only through :mod:`.refs`),
**Validation** (the six R-22 checks, :mod:`.wiring_checks`), **Governance** (an LLM reading is
only a *proposal*, read back deterministically and applied only once the teacher confirms;
a locked skill is unlocked only by that confirmation, D-35).

* :func:`parse` — the deterministic grammar (D-26): clauses split on ``;`` / new line / ``.``;
  ``X rồi|sau đó|xong|→|-> Y`` (a list item ``B và C`` fans out / in); ``X và Y song
  song|cùng lúc|đồng thời`` (no edge between them: one that read the other reads the other's
  inputs); ``khi có P, Q và R thì Z`` / ``Z dùng|ghép|đối soát|gộp P và Q`` / ``từ P và Q …
  Z`` (``Z`` reads ``[P, Q, R]`` in order; a group ``AB`` stands for its last skill);
  ``duyệt trước khi X``. A clause it cannot read ⇒ ``None`` (never a guess).
* :func:`propose` — grammar first, else the LLM fallback (``context.assemble`` +
  ``complete_with_tool(json_schema_output=True)``, letters as an enum); ``text=None`` ⇒ Tím
  reads back the IR's own edges. Returns a ``WiringProposal``; never writes.
* :func:`confirm_edits` — the typed IrEdits of a confirmed proposal (digest-checked); applying
  and persisting them is ``ir_edit.apply`` + ``mutate_draft`` (T-19/T-22).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from jsonschema import Draft202012Validator

from services.time_utils import utc_now_iso
from .._op_grounding import fold
from . import metrics as ir_metrics
from . import refs
from .assemble import skill_order, upgrade_ir
from .enums import (ContextCallKind, GroundingBy, IrEditOp, IrEditSource, LeafKind,
                    SkillStaleReason, WiringOutcome, WiringSource)
from .validate import element_index
from .exam import ir_digest
from .wiring_checks import FIELD, canon, check, letters, refs_of, sha, skill_edges
from .wiring_checks import order_steps, readback

WIRING_TEMPERATURE = 0.0
FEATURE = "teach_ir.wiring"
_TOOL = "submit_wiring"
_SOURCE_OF = {WiringSource.GRAMMAR: IrEditSource.WIRING_GRAMMAR,
              WiringSource.LLM: IrEditSource.WIRING_LLM_CONFIRMED,
              WiringSource.TIM: IrEditSource.TIM_PROPOSAL}

# ── grammar vocabulary (folded) ───────────────────────────────────────────────────────
WHEN, THEN, FROM, CHAIN, AND, PAR, USE, APPROVE, FILL, OP = (
    "when", "then", "from", "chain", "and", "par", "use", "approve", "fill", "op")
_PHRASES: dict[tuple[str, ...], str] = {
    ("khi", "co"): WHEN, ("thi",): THEN, ("tu",): FROM, ("roi",): CHAIN, ("sau", "do"): CHAIN,
    ("xong",): CHAIN, ("xong", "roi"): CHAIN, ("va",): AND, ("song", "song"): PAR,
    ("cung", "luc"): PAR, ("dong", "thoi"): PAR, ("dung",): USE, ("ghep",): USE,
    ("doi", "soat"): USE, ("gop",): USE, ("tong", "hop"): USE, ("thanh",): USE, ("ra",): USE,
    ("duyet", "truoc", "khi"): APPROVE, ("buoc",): FILL, ("ky", "nang"): FILL,
    ("skill",): FILL, ("chay",): FILL, ("->",): CHAIN, ("=>",): CHAIN, ("→",): CHAIN,
    (",",): AND}
_GAP = re.compile(r"->|=>|→|,|\w+|\S", re.UNICODE)
_SEPARATORS = set(";\n.")


class WiringError(ValueError):
    """A wiring that cannot become IR references — named, nothing applied (fail loud)."""

    def __init__(self, code: str, message_vi: str, letters: Sequence[str] = ()) -> None:
        super().__init__(f"{code}: {message_vi}")
        self.code, self.message_vi, self.letters = code, message_vi, list(letters)


@dataclass
class Parsed:
    """What the grammar read: target id → its sources in order; parallel pairs; the
    elements an approval must gate."""

    assign: dict[str, list[str]] = field(default_factory=dict)
    parallel: list[tuple[str, str]] = field(default_factory=list)
    approve: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class WiringPlan:
    """One proposal: its schema dict plus what :func:`confirm_edits` needs. ``state()`` is
    the JSON the caller keeps until the teacher confirms (the LLM reading is not
    reproducible, so the plan — not the text — is what is confirmed)."""

    source: WiringSource
    assign: dict[str, list[str]]
    approvals: dict[str, str]
    ir_after: dict[str, Any]
    changed: tuple[str, ...]
    locked: tuple[str, ...]
    proposal: dict[str, Any]

    @property
    def confirmable(self) -> bool:
        return all(c["ok"] for c in self.proposal["checks"])

    @property
    def auto_apply(self) -> bool:
        """Grammar reading, every check ok, no locked skill touched ⇒ applies without asking."""
        return self.source is WiringSource.GRAMMAR and self.confirmable and not self.locked

    def state(self) -> dict[str, Any]:
        return {"source": self.source.value, "assign": self.assign,
                "approvals": self.approvals, "proposal_digest": self.proposal["proposal_digest"]}


# ── the grammar ──────────────────────────────────────────────────────────────────────

def _clauses(text: str, res: refs.Resolution) -> list[tuple[int, int]]:
    """Clause spans: split at ``; \\n .`` outside every reference span."""
    inside = {i for r in res.refs for i in range(r.start, r.end)}
    out, start = [], 0
    for i, ch in enumerate(text + ";"):
        if ch in _SEPARATORS and i not in inside:
            if text[start:i].strip():
                out.append((start, i))
            start = i + 1
    return out


def _gap_tokens(gap: str) -> list[tuple[str, Any]] | None:
    raw = _GAP.findall(gap)
    words = [fold(w) if re.match(r"\w", w) else w for w in raw]
    out: list[tuple[str, Any]] = []
    i = 0
    while i < len(words):
        for n in (3, 2, 1):
            if tuple(words[i:i + n]) in _PHRASES:
                out.append((_PHRASES[tuple(words[i:i + n])], None))
                i += n
                break
        else:
            return None  # an unknown word: not this grammar
    return out


def _tokens(text: str, span: tuple[int, int], res: refs.Resolution
            ) -> list[tuple[str, Any]] | None:
    s, e = span
    groups: dict[int, list[refs.SkillRef]] = {}
    for r in res.refs:  # a name that IS a grammar word ("Đối soát") reads as the word
        word = r.by is refs.RefBy.NAME and tuple(fold(text[r.start:r.end]).split()) in _PHRASES
        if s <= r.start and r.end <= e and not word:
            groups.setdefault(r.group, []).append(r)
    out: list[tuple[str, Any]] = []
    pos = s
    for _, members in sorted(groups.items(), key=lambda g: g[1][0].start):
        gap = _gap_tokens(text[pos:members[0].start])
        if gap is None:
            return None
        out += gap + [(OP, members[-1].element_id)]  # a group stands for its last skill
        pos = members[0].end
    tail = _gap_tokens(text[pos:e])
    return None if tail is None else [t for t in out + tail if t[0] != FILL]


def _list(toks: list[tuple[str, Any]], i: int) -> tuple[list[str], int] | None:
    if i >= len(toks) or toks[i][0] != OP:
        return None
    items, i = [toks[i][1]], i + 1
    while i < len(toks) and toks[i][0] == AND:
        while i < len(toks) and toks[i][0] == AND:
            i += 1
        if i >= len(toks) or toks[i][0] != OP:
            return None
        items.append(toks[i][1])
        i += 1
    return items, i


def _reads(out: Parsed, target: str, sources: Sequence[str]) -> None:
    have = out.assign.setdefault(target, [])
    have += [x for x in sources if x not in have]


def _clause(toks: list[tuple[str, Any]], out: Parsed) -> bool:
    kinds = [k for k, _ in toks]
    end = len(toks)

    def tail_ok(i: int) -> bool:
        return all(k == USE for k in kinds[i:])

    if kinds[:1] in ([WHEN], [FROM]):
        got = _list(toks, 1)
        if got is None:
            return False
        sources, i = got
        while i < end and kinds[i] in ((THEN,) if kinds[0] == WHEN else (THEN, CHAIN, USE)):
            i += 1
        if i >= end or kinds[i] != OP or not tail_ok(i + 1):
            return False
        _reads(out, toks[i][1], sources)
        return True
    if kinds == [APPROVE, OP]:
        out.approve.append(toks[1][1])
        return True
    if kinds[:2] == [OP, USE]:
        got = _list(toks, 2)
        if got is None or not tail_ok(got[1]):
            return False
        _reads(out, toks[0][1], got[0])
        return True
    items: list[list[str]] = []
    i = 0
    while True:
        got = _list(toks, i)
        if got is None:
            return False
        item, i = got
        if i < end and kinds[i] == PAR:
            out.parallel += [(a, b) for n, a in enumerate(item) for b in item[n + 1:]]
            i += 1
        items.append(item)
        if i >= end or tail_ok(i):
            break
        if kinds[i] != CHAIN:
            return False
        i += 1
    if len(items) == 1:
        return len(items[0]) > 1 and PAR in kinds
    for prev, nxt in zip(items, items[1:]):
        for target in nxt:
            _reads(out, target, prev)
    return True


def parse(text: str, ir: Mapping[str, Any]) -> Parsed | None:
    """The deterministic reading of ``text`` (module docstring); ``None`` when any clause is
    not this grammar, a reference is ambiguous, or nothing was said."""
    text = str(text or "")
    res = refs.resolve(text, ir)
    if res.ambiguous:
        return None
    out = Parsed()
    spans = _clauses(text, res)
    for span in spans:
        toks = _tokens(text, span, res)
        if not toks or not _clause(toks, out):
            return None
    return out if spans else None


# ── reading → IR fields ──────────────────────────────────────────────────────────────

def _bad(code: str, text: str, ids: Sequence[str], ir: Mapping[str, Any]) -> WiringError:
    named = letters(ids, ir)
    return WiringError(code, text.format(", ".join(named)), named)


def _resolve_parallel(ir: Mapping[str, Any], parsed: Parsed) -> dict[str, list[str]]:
    """``X và Y song song``: a skill reading the other (not said in this sentence) reads the
    other's inputs instead; said explicitly ⇒ the sentence contradicts itself."""
    index = element_index(ir)
    assign = {k: list(v) for k, v in parsed.assign.items()}
    for x, y in parsed.parallel:
        for a, b in ((x, y), (y, x)):
            if b not in index:
                continue
            now = assign.get(b) if b in assign else refs_of(index[b][1], index[b][0])
            if a not in now:
                continue
            if b in parsed.assign:
                raise _bad("WIRING_CONTRADICTION", "Câu nối dây vừa nói {0} song song vừa "
                           "nối chúng với nhau.", [a, b], ir)
            up = assign.get(a) if a in assign else refs_of(index[a][1], index[a][0])
            assign[b] = list(dict.fromkeys(u for r in now for u in (up if r == a else [r])))
    return assign


def apply(ir: Mapping[str, Any], assign: Mapping[str, Sequence[str]],
          approvals: Mapping[str, str]) -> dict[str, Any]:
    """The IR with ``assign`` written into the existing reference fields (D-26: Step.inputs,
    Output.input, Notification.after, Approval.before_step) and steps in topological order.
    A reading the IR cannot hold raises :class:`WiringError` naming the letters."""
    out = json.loads(canon(dict(ir)))
    index = element_index(out)
    feeds = {"steps": ("sources", "steps"), "outputs": ("sources", "steps"),
             "notifications": ("sources", "steps", "outputs")}
    for target, sources in assign.items():
        section, el = index.get(target, (None, None))
        if section not in feeds:
            raise _bad("WIRING_EDGE_INVALID", "{0} là bước đọc dữ liệu, không nhận đầu vào từ "
                       "bước khác.", [target], out)
        wrong = [s for s in sources if index.get(s, ("",))[0] not in feeds[section]]
        if wrong or not sources:
            raise _bad("WIRING_EDGE_INVALID", "Không nối được vào {0}: đầu vào không hợp lệ.",
                       [*wrong, target], out)
        single = section != "steps" or el.get("kind") in ("clean", "aggregate")
        if single and len(sources) != 1:
            raise _bad("WIRING_EDGE_INVALID", "{0} chỉ nhận đúng một đầu vào.", [target], out)
        el[FIELD[section]] = list(sources) if section == "steps" else sources[0]
    for apr_id, target in approvals.items():
        index[apr_id][1]["before_step"] = target
    return order_steps(out)


def _approvals(ir: Mapping[str, Any], targets: Sequence[str]) -> dict[str, str]:
    aprs = [a for a in ir.get("approvals") or [] if isinstance(a, Mapping)]
    if not targets:
        return {}
    if len(aprs) != 1 or len(set(targets)) != 1:
        raise _bad("APPROVAL_UNNAMED", "Em chưa rõ bước duyệt nào đứng trước {0}.",
                   list(dict.fromkeys(targets)), ir)
    return {str(aprs[0]["id"]): targets[-1]}


# ── proposals ────────────────────────────────────────────────────────────────────────

def plan(ir: Mapping[str, Any], assign: Mapping[str, Sequence[str]], *, source: WiringSource,
         approvals: Mapping[str, str] | None = None,
         samples: Sequence[Mapping[str, Any]] = ()) -> WiringPlan:
    """The proposal of ``assign`` over ``ir`` (an IR read through ``upgrade_ir``)."""
    approvals = dict(approvals or {})
    assign = {str(k): [str(x) for x in v] for k, v in assign.items()}
    after = apply(ir, assign, approvals)
    before_index, after_index = element_index(ir), element_index(after)
    changed = tuple(e for e in [*skill_order(ir), *approvals]
                    if refs_of(before_index[e][1], before_index[e][0])
                    != refs_of(after_index[e][1], after_index[e][0]))
    locked = tuple(e for e in changed if (before_index[e][1].get("review") or {})
                   .get("state") == "locked")
    edges = [letters([a, b], after) for a, b in skill_edges(after)]
    digest = sha({"ir": ir_digest(ir), "assign": assign, "approvals": approvals,
                   "source": source.value})
    proposal = {"proposal_digest": digest, "edges": edges, "source": source.value,
                "confirmed": False, "readback": readback(edges, locked, approvals, ir),
                "checks": check(after, samples)}
    return WiringPlan(source, assign, approvals, after, changed, locked, proposal)


def _session_parts(session: Mapping[str, Any]) -> tuple[dict[str, Any], Mapping[str, Any], Any]:
    from . import compose
    state = session.get(compose.STATE_KEY)
    if not isinstance(state, Mapping) or not isinstance(state.get("ir"), Mapping):
        raise WiringError("IR_MISSING", "Bản nháp chưa có quy trình — hãy đề xuất đội trước.")
    return upgrade_ir(state["ir"]), state, compose.session_samples(session)


def fallback_assign(ir: Mapping[str, Any], text: str, *, state: Mapping[str, Any],
                    samples: Sequence[Mapping[str, Any]], tenant_id: str, llm: Any = None
                    ) -> dict[str, list[str]]:
    """The LLM reading of ``text``: edges by letter through ``context.assemble`` (D-33) and the
    one gateway call; ``{target: [sources]}``. Never applied here (a proposal)."""
    from .. import injection_defense
    from ..llm_service import LLMService
    from . import context as lesson_context
    from .extract import redact_parts
    entries = [e for e in refs.skill_entries(ir) if e.letter]
    allowed = [str(e.letter) for e in entries]
    stored = [str(t) for t in state.get("turns") or []]
    ctx = lesson_context.assemble(  # D-33: bounded input, budget fail-loud, output cap
        ContextCallKind.WIRING_FALLBACK, ir=ir, loop=state.get("loop") or {},
        turns=[*stored, text], samples=samples, target=None, current_turn=len(stored))
    parts, _, report, _, _ = redact_parts([ctx.text], {}, tenant_id)  # one pass, D-33 body
    schema = {"type": "object", "additionalProperties": False, "required": ["edges"],
              "properties": {"edges": {"type": "array", "maxItems": 4 * max(len(allowed), 1),
                                       "items": {"type": "array", "minItems": 2, "maxItems": 2,
                                                 "items": {"type": "string", "enum": allowed}}}}}
    system, user, _ = injection_defense.defended_prompt(
        "You read one sentence in which a teacher wires the skills of a data process. Skills "
        "are named only by the letters listed. Return every edge [from, to]: `to` reads the "
        "output of `from`. Use only listed letters; skills said to run in parallel have no edge "
        "between them; never invent a skill.",
        f"{parts[0]}\n\nReturn the edges of the teacher sentence [turn {len(stored)}].", surface="process_ir")
    resp = (llm or LLMService()).complete_with_tool(
        feature=FEATURE, system_prompt=system, user_prompt=user,
        tools=[{"name": _TOOL, "description": "Submit the wiring edges", "input_schema": schema}],
        tool_choice={"type": "tool", "name": _TOOL}, max_tokens=ctx.budget.output_tokens,
        temperature=WIRING_TEMPERATURE, json_schema_output=True,
        metadata={"tenant_id": tenant_id or "__default__", "dataset_kind": "synthetic",
                  "redaction_applied": not report.get("skipped", True)})
    answer = getattr(resp, "tool_input", None)
    if not isinstance(answer, dict) or not Draft202012Validator(schema).is_valid(answer) \
            or not answer["edges"]:
        raise WiringError("WIRING_UNPARSED", "Em chưa hiểu cách nối các bước — anh/chị nói lại "
                          "theo mẫu “A rồi B; khi có B và C thì D” giúp em?")
    by_letter = {str(e.letter): e.element_id for e in entries}
    assign: dict[str, list[str]] = {}
    for a, b in answer["edges"]:
        have = assign.setdefault(by_letter[b], [])
        if by_letter[a] not in have:
            have.append(by_letter[a])
    return assign


def propose_plan(session: Mapping[str, Any], text: str | None, *, tenant_id: str,
                 llm: Any = None) -> WiringPlan:
    """:func:`propose` returning the whole :class:`WiringPlan` (for the skill loop)."""
    ir, state, samples = _session_parts(session)
    if text is None:
        source, assign, approvals = WiringSource.TIM, {}, {}
    else:
        parsed = parse(text, ir)
        source = WiringSource.GRAMMAR if parsed is not None else WiringSource.LLM
        try:
            if parsed is None:
                assign, approvals = fallback_assign(ir, text, state=state, samples=samples,
                                                    tenant_id=tenant_id, llm=llm), {}
            else:
                assign = _resolve_parallel(ir, parsed)
                approvals = _approvals(ir, parsed.approve)
        except WiringError as exc:
            outcome = (WiringOutcome.UNPARSED if exc.code == "WIRING_UNPARSED"
                       else WiringOutcome.REJECTED)
            ir_metrics.record_wiring_parse(source, outcome)
            raise
    try:
        result = plan(ir, assign, source=source, approvals=approvals, samples=samples)
    except WiringError:
        ir_metrics.record_wiring_parse(source, WiringOutcome.REJECTED)
        raise
    outcome = (WiringOutcome.APPLIED if result.auto_apply else WiringOutcome.PROPOSED
               if result.confirmable else WiringOutcome.REJECTED)
    ir_metrics.record_wiring_parse(source, outcome)
    return result


def propose(session: Mapping[str, Any], text: str | None, *, tenant_id: str,
            llm: Any = None) -> dict[str, Any]:
    """D-29 ``wiring.propose`` → ``WiringProposal`` (never writes)."""
    return propose_plan(session, text, tenant_id=tenant_id, llm=llm).proposal


def confirm_edits(ir: Mapping[str, Any], plan_state: Mapping[str, Any], proposal_digest: str,
                  *, actor: str, next_seq: int, turn: int | None = None,
                  samples: Sequence[Mapping[str, Any]] = (), at: str | None = None
                  ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """``(IrEdits, wired IR)`` of the plan the teacher confirmed. Refused when the IR moved
    since the proposal (``WIRING_STALE``) or a check fails (``WIRING_NOT_CONFIRMABLE``). A
    locked skill whose input changes gets an ``unlock`` edit first (D-35: the confirmation
    is the teacher's explicit unlock)."""
    ir = upgrade_ir(ir)
    source = WiringSource(plan_state["source"])
    result = plan(ir, plan_state["assign"], source=source,
                  approvals=plan_state.get("approvals") or {}, samples=samples)
    if proposal_digest != result.proposal["proposal_digest"] \
            or proposal_digest != plan_state.get("proposal_digest"):
        raise WiringError("WIRING_STALE", "Quy trình đã đổi sau khi em đề xuất nối dây — em "
                          "đề xuất lại nhé.")
    if not result.confirmable:
        failed = [c for c in result.proposal["checks"] if not c["ok"]]
        raise WiringError("WIRING_NOT_CONFIRMABLE", " ".join(c["text"] for c in failed),
                          [x for c in failed for x in c["letters"]])
    at = at or utc_now_iso()
    edits: list[dict[str, Any]] = []
    doc = json.loads(canon(dict(ir)))
    positions = {el.get("id"): (sec, i) for sec in (*FIELD, "sources")
                 for i, el in enumerate(doc.get(sec) or []) if isinstance(el, Mapping)}
    after_index = element_index(result.ir_after)

    def edit(op: IrEditOp, eid: str, path: str, value: Any, exists: bool) -> None:
        before = ir_digest(doc)
        sec, i = positions[eid]
        doc[sec][i][path] = value
        leaf = [{"path": f"/{sec}/{i}/{path}", "leaf": LeafKind.REF.value,
                 "by": GroundingBy.ENUM.value}] if op is IrEditOp.SET_INPUTS else []
        edits.append({"seq": next_seq + len(edits), "op": op.value, "element_id": eid,
                      "patch": [{"op": "replace" if exists else "add",
                                 "path": f"/{sec}/{i}/{path}", "value": value}],
                      "before_digest": before, "after_digest": ir_digest(doc),
                      "source": _SOURCE_OF[source].value, "turn": turn, "evidence": [],
                      "actor": actor, "at": at, "grounding": leaf})

    for eid in result.changed:
        sec, i = positions[eid]
        if eid in result.locked:
            edit(IrEditOp.UNLOCK, eid, "review", {
                "state": "proposed", "stale_reason": SkillStaleReason.WIRING_CHANGED.value},
                True)
        field_name = FIELD[sec]
        edit(IrEditOp.SET_INPUTS, eid, field_name, after_index[eid][1][field_name],
             field_name in doc[sec][i])
    return edits, result.ir_after


def confirm_pending(ir: Mapping[str, Any], loop: Mapping[str, Any], proposal_digest: str,
                    **kw: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """:func:`confirm_edits` of the plan stored in ``loop.wiring.pending``
    (``lesson_state.set_wiring_pending``); none stored ⇒ ``WIRING_STALE``."""
    pending = (loop.get("wiring") or {}).get("pending")
    if not isinstance(pending, Mapping):
        raise WiringError("WIRING_STALE", "Em chưa có đề xuất nối dây nào chờ xác nhận — "
                          "em đề xuất lại nhé.")
    return confirm_edits(ir, pending, proposal_digest, **kw)


__all__ = ["FEATURE", "Parsed", "WiringError", "WiringPlan", "apply", "check",
           "confirm_edits", "confirm_pending", "fallback_assign", "parse", "plan", "propose",
           "propose_plan"]
