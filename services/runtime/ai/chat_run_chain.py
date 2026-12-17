"""The run a chat should talk about: a run, then the runs it handed work to.

Spec ``docs/specs/chat-inline-approval.html`` R-1 / R-5 (#1910 part 2). Harness component:
**Orchestration**. A ``handoff`` step ends when the child run is minted, so the parent
ends ``succeeded`` whatever becomes of the child: a chat reading only the parent said
"Xong việc" over a child that failed or waits for an approver.

* :func:`walk` follows the children a run names in ``runs.outputs_json`` (``{run_id,
  handoff: true, target_workflow}``, ``triggers.workflows.run_handoff_step``) — pre-order,
  in the definition's step order, at most :data:`MAX_DEPTH` hand-offs deep and
  :data:`MAX_RUNS` runs wide, same tenant only, cycle-safe. Going past a limit or meeting
  a child it may not read stops there and says so (``RunChain.stopped``), never silently.
* :func:`effective_run` picks the one run the message is about.

**A step output is not proof.** A tool or model step can return any JSON, so a child counts
only when the platform says so: ``initiator = handoff``, the workflow the output names, the
same tenant, and either ``parent_run_id`` = this run or a hand-off that reused a live run
(``activities/handoff.live_handoff``, which looks across parents): a step DECLARED ``type:
handoff`` in this run's definition AND the same acting person. Another person's run on the
same item stops the walk (``STOP_UNREADABLE``): its inputs, result tables and error are theirs.
A chat user reads a child's status only through this walk from their own run; no run-read
right changes anywhere (``routes_runs_views`` is untouched).

Reads are injected (no API import); a run whose outputs name no hand-off costs no read, so
such a run behaves exactly as before. Generic: no workflow or use-case name appears here.
"""
from __future__ import annotations

import ast
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from ..activities.handoff import MAX_CHAIN_DEPTH as _ENGINE_MAX_DEPTH
from .chat_card_schema import PARKED_RUN_PHASES
from .kb_persona_copy import RUN_ERROR_PUBLIC

logger = logging.getLogger("agentos.runtime.ai.chat_run_chain")

#: Hand-offs followed from a run: THE engine's limit (``activities/handoff.MAX_CHAIN_DEPTH``: a segment of MAX_DEPTH, one re-entry boundary; the
#: depth at which it refuses another one) — one constant, imported (#2373).
MAX_DEPTH = _ENGINE_MAX_DEPTH
#: Runs in one chain: a run may hold several hand-off steps, and each child costs reads.
MAX_RUNS = 12
#: ``activities/handoff.INITIATOR`` (asserted equal in tests).
HANDOFF_INITIATOR = "handoff"
#: Portal path of a run (same as ``routes_kb_chat_intent.RUN_PATH``).
RUN_PATH = "/runs/{run_id}"

STOP_DEPTH = "depth"
STOP_UNREADABLE = "unreadable"

_SUCCEEDED = "succeeded"
_AWAITING_APPROVAL = "awaiting_approval"
#: Longest failure reason quoted in a message: a sentence, not a transcript.
MAX_FAILURE_CHARS = 240
#: Said when a run's error is not a sentence meant for a person (persona copy, P5.7).
GENERIC_FAILURE = RUN_ERROR_PUBLIC
_ERROR_TYPE_PREFIX = re.compile(r"^(?:[A-Za-z_][\w.]*:\s+)+")
# ── #2113: what of a run's error the chat may quote ─────────────────────────────────
# A declared reason (Vietnamese, written for a person) may interpolate a step's
# ``"TYPE: message"`` error. Only the TECHNICAL fragment is removed; the sentence stays.
#: An exception class quoted inside a sentence and its message, up to ``)`` / ``·`` / end.
_ERROR_CLASS = re.compile(
    r"\b[A-Z][A-Za-z0-9_]*(?:Error|Exception)\b:?\s*(?P<payload>[^)·]*)")
#: A message that is not written for a person (an upstream response, ids, paths).
_TECHNICAL = re.compile(r"[{}\"]|\w_\w|\bstatus\b|\bresponse\b|\brequest.?id\b|\.py\b",
                        re.IGNORECASE)
#: Fragments removed wherever they stand: a JSON object, a request id, an HTTP status.
_FRAGMENTS = (
    re.compile(r"\{[^{}]*\}"),
    re.compile(r"\"?\brequest[ _-]?id\b\"?\s*[:=]?\s*\"?[0-9A-Fa-f-]{8,}\"?", re.IGNORECASE),
    re.compile(r"\b(?:http\s+)?status(?:\s+code)?\s*[:=]?\s*\d{3}\b", re.IGNORECASE),
)
#: A whole dump (stack trace, SQL): nothing in it is a sentence for a person.
_DUMP = re.compile(r"traceback|psycopg|\bfile \"|\.py\b|\bselect\b.+\bfrom\b|\binsert\s+into\b",
                   re.IGNORECASE)
_VIETNAMESE = re.compile(r"[À-ỹ]")
#: A FAILED run's error is an exception message, not a declared sentence: Vietnamese is
#: not enough there — one quoting ids, lists or addresses stays internal (#1910).
_INTERNAL_MARKER = re.compile(
    r"exception|://|\bselect\b|\binsert\b|temporal|\w_\w|[\[\]{}]"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b|:\d{2,5}\b|\.(?:svc|local|internal)\b", re.IGNORECASE)
_BRACKETS = re.compile(r"\(\s*([^()]*?)\s*[:;,·\s]*\)")
_SPACE_BEFORE = re.compile(r"\s+([,.;:)])")
_EDGES = " \t\n,;:·—-"
#: A for_each step wraps its items' errors (``step_for_each.ForEachError``): the error itself is
#: the ``repr`` of the first failed item's (#3345).
_ITEM_ERROR = re.compile(
    r"item\(s\) failed: \[.*?'error': (?P<text>'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")", re.DOTALL)
#: What a system answered through the gateway (``mcp_aegis_result``): a JSON body, cut at 300.
_UPSTREAM = re.compile(
    r"(?:(?<![\w.-])[\w.-]+ báo lỗi:\s*)?call failed, status:\s*\d{3}\s*,\s*response:\s*(?=\{)")
#: Where a declared sentence that quotes a cut body goes on: its closing bracket, or the next part.
_SENTENCE_GOES_ON = re.compile(r"\)\s*(?=[·—–;,.]|$)|\s·\s")
_UPSTREAM_MESSAGE = re.compile(r"\"message\"\s*:\s*(\"(?:[^\"\\]|\\.)*\")")
#: A value the redactor took out; its token is an internal id for nobody to read.
_MASK = re.compile(r"«[A-Z]+(?:_[A-Z]+)*_\d+»")
_MASKED = "(đã ẩn)"


@dataclass(frozen=True)
class RunChain:
    """``runs[0]`` is the run asked about; the rest are its hand-off descendants, pre-order."""

    runs: tuple[Mapping[str, Any], ...]
    stopped: str | None = None
    #: Run ids reached only as a REUSED child of another person's chain (#2372): the chat may
    #: show their pending approval card, nothing else of them.
    borrowed: frozenset[str] = frozenset()
    #: Child run id → the run in ``runs`` that handed it the work.
    parents: Mapping[str, str] = field(default_factory=dict)

    def parent_of(self, run_id: str) -> Mapping[str, Any] | None:
        wanted = self.parents.get(run_id)
        return next((r for r in self.runs if str(r.get("run_id") or "") == wanted), None)

    @property
    def effective(self) -> Mapping[str, Any]:
        return effective_run(self.runs)

    @property
    def run_ids(self) -> tuple[str, ...]:
        return tuple(str(r.get("run_id") or "") for r in self.runs)

    @property
    def handed_off(self) -> bool:
        return len(self.runs) > 1


@dataclass(frozen=True)
class ChainContext:
    """What ``chat_run_followup.compose`` adds for a run reached through a hand-off.
    ``None`` is passed for a run that has nothing to do with one (message unchanged)."""

    #: The message is about a hand-off child: its recheck chip cannot work (R-8 re-runs the
    #: caller's OWN run; a child's initiator is ``handoff``).
    handed: bool = True
    from_name: str = ""
    failure_reason: str | None = None
    note: str | None = None
    #: Every run this message speaks for (``next_step.chain_run_ids``); empty for one run.
    run_ids: tuple[str, ...] = ()
    #: ``run_result`` cards of the runs that led here: a run's tables stay in the chat.
    result_cards: tuple[dict[str, Any], ...] = ()
    #: The message's run is a borrowed one (#2372): no request rows, no result, no failure text.
    borrowed: bool = False


def _status(run: Mapping[str, Any]) -> str:
    return str(run.get("status") or "")


def _clean(run: Mapping[str, Any]) -> bool:
    """Finished as asked. A refused approval ends ``succeeded`` too (``outcome = rejected``)."""
    return _status(run) == _SUCCEEDED and str(run.get("outcome") or "") != "rejected"


def _same_person(child: Mapping[str, Any], parent: Mapping[str, Any]) -> bool:
    """Both runs act for one person (``activities/handoff.acting_subject``, the engine's rule)."""
    from ..activities.handoff import acting_subject

    return acting_subject(dict(child)) == acting_subject(dict(parent))


def handoff_refs(run: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """``(step_id, child_run_id, target_workflow)`` named by ``run``'s outputs, by step id."""
    outputs = run.get("outputs_json")
    if not isinstance(outputs, Mapping):
        return []
    refs = []
    for step_id, value in outputs.items():
        if isinstance(value, Mapping) and value.get("handoff") is True and value.get("run_id"):
            refs.append((str(step_id), str(value["run_id"]),
                         str(value.get("target_workflow") or "")))
    return sorted(refs)


def _steps_of(definition: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    steps = definition.get("steps") if isinstance(definition, Mapping) else None
    return [s for s in steps or () if isinstance(s, Mapping)]


def _in_step_order(refs: list[tuple[str, str, str]],
                   definition: Mapping[str, Any] | None) -> list[tuple[str, str, str]]:
    """Definition order; a step the definition does not list goes last, by id (``refs`` is
    sorted, and the sort is stable). JSONB keeps no key order, so this is what makes several
    hand-offs of one run come out the same every time."""
    order = {str(s.get("id")): i for i, s in enumerate(_steps_of(definition))}
    return sorted(refs, key=lambda ref: order.get(ref[0], len(order)))


def _genuine(child: Mapping[str, Any] | None, *, parent: Mapping[str, Any], step_id: str,
             target: str, definition: Mapping[str, Any] | None) -> bool:
    """The module docstring's rule: is ``child`` really this step's hand-off?"""
    if not child or str(child.get("tenant_id") or "") != str(parent.get("tenant_id") or ""):
        return False
    if str(child.get("initiator") or "") != HANDOFF_INITIATOR:
        return False
    if target and str(child.get("workflow_id") or "") != target:
        return False
    if str(child.get("parent_run_id") or "") == str(parent.get("run_id") or ""):
        return True
    return _same_person(child, parent) and any(
        str(s.get("id")) == step_id and s.get("type") == "handoff" for s in _steps_of(definition))


def _borrowable(child: Mapping[str, Any] | None, *, parent: Mapping[str, Any], step_id: str,
                target: str, may_decide: Callable[[Mapping[str, Any]], bool] | None) -> bool:
    """#2372: a child the hand-off REUSED (``live_handoff``) belongs to another chain, so
    :func:`_genuine` refuses it. Its PENDING APPROVAL may still reach the person who asked, but
    only when the step output says ``reused``, the platform says hand-off child of this tenant
    and workflow, it waits on an approval, and ``may_decide`` (the decide route's own gates, for
    the asker) says yes. Anything else stays unreadable."""
    outputs = parent.get("outputs_json")
    value = outputs.get(step_id) if isinstance(outputs, Mapping) else None
    if may_decide is None or not child or not isinstance(value, Mapping) \
            or value.get("reused") is not True or value.get("handoff") is not True:
        return False
    return (str(child.get("tenant_id") or "") == str(parent.get("tenant_id") or "")
            and str(child.get("initiator") or "") == HANDOFF_INITIATOR
            and bool(target) and str(child.get("workflow_id") or "") == target
            and _status(child) == _AWAITING_APPROVAL and bool(may_decide(child)))


def walk(root: Mapping[str, Any], *, read_run: Callable[[str], Mapping[str, Any] | None],
         read_definition: Callable[[Mapping[str, Any]], Mapping[str, Any] | None],
         may_decide: Callable[[Mapping[str, Any]], bool] | None = None) -> RunChain:
    """The chain from ``root`` (module docstring). A run already in the chain is not visited
    again, which is what makes a cycle or two steps reusing one child safe. ``may_decide``
    (asker-specific; ``None`` = never) admits a reused child's pending approval, see
    :func:`_borrowable`."""
    runs: list[Mapping[str, Any]] = [root]
    borrowed: set[str] = set()
    parents: dict[str, str] = {}
    seen = {str(root.get("run_id") or "")}
    stopped: list[str] = []

    def visit(run: Mapping[str, Any], depth: int) -> None:
        refs = handoff_refs(run)
        if not refs:
            return
        if depth >= MAX_DEPTH:
            stopped.append(STOP_DEPTH)
            return
        definition = read_definition(run)
        for step_id, child_id, target in _in_step_order(refs, definition):
            if child_id in seen:
                continue
            if len(runs) >= MAX_RUNS:
                stopped.append(STOP_DEPTH)
                return
            child = read_run(child_id)
            if _borrowable(child, parent=run, step_id=step_id, target=target,
                           may_decide=may_decide) and not _genuine(
                    child, parent=run, step_id=step_id, target=target, definition=definition):
                seen.add(child_id)
                borrowed.add(child_id)
                runs.append(child)  # type: ignore[arg-type]  # _borrowable: not None
                continue  # never walk on into another person's chain
            if not _genuine(child, parent=run, step_id=step_id, target=target,
                            definition=definition):
                logger.warning("chat chain: run %s step %s names %s, not followed",
                               run.get("run_id"), step_id, child_id)
                stopped.append(STOP_UNREADABLE)
                continue
            seen.add(child_id)
            runs.append(child)  # type: ignore[arg-type]  # _genuine: not None
            parents[child_id] = str(run.get("run_id") or "")
            visit(child, depth + 1)  # type: ignore[arg-type]

    visit(root, 0)
    return RunChain(runs=tuple(runs), stopped=stopped[0] if stopped else None,
                    borrowed=frozenset(borrowed), parents=parents)


def effective_run(runs: tuple[Mapping[str, Any], ...]) -> Mapping[str, Any]:
    """The run the chat speaks about: first descendant not finished cleanly (still going,
    parked, failed, degraded, refused …), else the last one.

    The root is special on two counts: parked on a person it comes first (that person acts
    before anything after it matters), and when every descendant is clean a root that did
    not itself succeed still wins, so its stop is not hidden behind a clean child."""
    root = runs[0]
    if _status(root) in PARKED_RUN_PHASES:
        return root
    for run in runs[1:]:
        if not _clean(run):
            return run
    return runs[-1] if _clean(root) else root


def _answer_at(text: str, start: int, alone: bool) -> tuple[str, int]:
    """The sentence for a person in the JSON body at ``start`` (``""`` = none) and its end."""
    try:
        body, end = json.JSONDecoder().raw_decode(text, start)
        nested = body.get("error")
        said = body.get("message") or (nested.get("message") if isinstance(nested, dict) else "")
    except ValueError:  # cut in the middle: up to where the sentence around it goes on
        found = _UPSTREAM_MESSAGE.search(text, start)
        rest = None if alone else _SENTENCE_GOES_ON.search(text, found.end() if found else start)
        end = rest.start() if rest else len(text)
        try:
            said = json.loads(found.group(1)) if found else ""
        except ValueError:
            said = ""
    said = said.strip() if isinstance(said, str) else ""
    return (said if _VIETNAMESE.search(said) and not _TECHNICAL.search(said) else ""), end


def without_error_type(error: Any) -> str:
    """``"TYPE: message"`` → ``message``."""
    return _ERROR_TYPE_PREFIX.sub("", str(error or "").strip(), count=1)


def _item_error(error: Any) -> str:
    """A for_each step's failure: the first failed item's own error; else ``error`` as it is."""
    text = str(error or "")
    if wrapped := _ITEM_ERROR.search(text):
        try:
            return str(ast.literal_eval(wrapped.group("text")))
        except (ValueError, SyntaxError):
            pass  # unreadable: stays what it was, never quoted
    return text


def _in_their_words(error: Any, *, alone: bool = False) -> str:
    """The system's own sentence in place of the gateway's ``call failed, status: …,
    response: {…}``; the text around it stays. ``alone``: an exception message, where
    nothing follows the body, so a cut one goes to the end."""
    text = str(error or "")
    out, at = [], 0
    while found := _UPSTREAM.search(text, at):
        said, end = _answer_at(text, found.end(), alone)
        out += [text[at:found.start()], said]
        at = end
    return "".join(out) + text[at:]


def public_reason(error: Any) -> str:
    """``runs.error`` as the chat may show it — ONE rule for every chat place that quotes
    it (failure line, degraded reason, skip notice, ``run_status`` card), #2113.

    Only the technical fragment is removed, the declared sentence stays: an exception
    class (``McpCallActivityError:``) always, with its message unless that message is a
    Vietnamese sentence for a person; a JSON object, a request id, an HTTP status;
    credentials, URLs and addresses as ``run_recap_facts.scrub_error`` masks them.
    :data:`GENERIC_FAILURE` only when no Vietnamese is left or the text is a dump (stack
    trace, SQL). Empty ⇒ ``""``. The raw text stays on the run page and in the logs."""
    from .run_recap_facts import scrub_error

    error = _in_their_words(error)
    raw = scrub_error(error, limit=len(error) + 1)
    if not raw:
        return ""
    if _DUMP.search(raw):
        return GENERIC_FAILURE

    def _class(match: re.Match[str]) -> str:
        payload = match.group("payload")
        for_person = _VIETNAMESE.search(payload) and not _TECHNICAL.search(payload)
        return payload if for_person else ""

    text = _ERROR_CLASS.sub(_class, raw)
    for fragment in _FRAGMENTS:
        text = fragment.sub("", text)
    text = _BRACKETS.sub(lambda m: f"({m.group(1)})" if m.group(1) else "", text)
    text = _SPACE_BEFORE.sub(r"\1", " ".join(text.split())).strip(_EDGES)
    return text if _VIETNAMESE.search(text) else GENERIC_FAILURE


def safe_failure_reason(run: Mapping[str, Any]) -> str:
    """Why a run FAILED, in words a person may read, never empty. ``runs.error`` is
    ``"TYPE: message"`` (``workflow_step_policy._describe_failure``): the type is dropped,
    then :func:`public_reason`; an exception message still quoting ids, lists or addresses
    after that gives :data:`GENERIC_FAILURE` (a degraded reason is a declared sentence
    and keeps them — «Confluence: …», «SO_123»)."""
    text = _in_their_words(without_error_type(_item_error(run.get("error"))), alone=True)
    shown = _MASK.sub(_MASKED, public_reason(text))
    if not shown or _INTERNAL_MARKER.search(shown):
        return GENERIC_FAILURE
    return shown[:MAX_FAILURE_CHARS]


def _stop_note(chain: RunChain) -> str | None:
    path = RUN_PATH.format(run_id=chain.run_ids[-1])
    if chain.stopped == STOP_DEPTH:
        return (f"Chuỗi chuyển giao dài hơn {MAX_DEPTH} nấc nên em dừng theo dõi tại đây, "
                f"anh chị xem tiếp ở trang lượt chạy: {path}")
    if chain.stopped == STOP_UNREADABLE:
        return f"Em không theo tiếp được một lượt chuyển giao, anh chị xem ở trang: {path}"
    return None


def chain_context(chain: RunChain, *, result_cards: tuple[dict[str, Any], ...] = (),
                  name_of: Callable[[Mapping[str, Any]], str] | None = None,
                  parent: Mapping[str, Any] | None = None) -> ChainContext | None:
    """``None`` when the message has nothing to say about a hand-off. ``name_of(run)`` = how
    the chat names the run's workflow (``chat_cards.display_title``); default the raw name.
    ``parent`` = the run that handed the effective run its work: the card of a child composed
    from the child itself still says where it came from (#2985). The card always names the
    step just before the effective run, however far up the walk started (#2997)."""
    target = chain.effective
    handed = str(target.get("initiator") or "") == HANDOFF_INITIATOR
    note = _stop_note(chain)
    if not chain.handed_off and not handed and note is None:
        return None
    if str(target.get("run_id") or "") in chain.borrowed:
        return ChainContext(handed=True, note=note, run_ids=chain.run_ids, borrowed=True)
    source = chain.parent_of(str(target.get("run_id") or "")) or (parent if handed else None)
    from_name = "" if source is None else name_of(source) if name_of else str(
        source.get("workflow_name") or source.get("workflow_id") or "")
    return ChainContext(
        handed=handed,
        from_name=from_name,
        failure_reason=safe_failure_reason(target) if handed and _status(target) == "failed"
        else None,
        note=note,
        run_ids=chain.run_ids if chain.handed_off else (),
        result_cards=result_cards)


def definition_of(store: Any, run: Mapping[str, Any]) -> dict[str, Any] | None:
    """The definition THIS run executes (its pinned version, else the live row)."""
    from ..workflow_versions.runtime_load import definition_for_activity

    definition, _source = definition_for_activity(store, str(run.get("workflow_id") or ""),
                                                  run_id=str(run.get("run_id") or ""))
    return definition


def chain_from_store(store: Any, run: Mapping[str, Any], *,
                     may_decide: Callable[[Mapping[str, Any]], bool] | None = None) -> RunChain:
    """:func:`walk` over a ``Store``."""
    return walk(run, read_run=store.get_run, read_definition=lambda r: definition_of(store, r),
                may_decide=may_decide)


def pending_approval(store: Any, run_id: str) -> dict[str, Any] | None:
    """The pending approval row of ``run_id`` (the run belongs to the caller's chain)."""
    rows = store.list_approvals(status="pending", run_id=run_id)
    return dict(rows[0]) if rows else None


__all__ = [
    "ChainContext", "GENERIC_FAILURE", "HANDOFF_INITIATOR", "MAX_DEPTH", "MAX_RUNS", "RunChain",
    "STOP_DEPTH", "STOP_UNREADABLE", "chain_context", "chain_from_store", "definition_of",
    "effective_run", "handoff_refs", "pending_approval", "public_reason", "safe_failure_reason",
    "without_error_type",
    "walk",
]
