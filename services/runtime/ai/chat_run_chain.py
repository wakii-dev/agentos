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

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .chat_card_schema import PARKED_RUN_PHASES

logger = logging.getLogger("agentos.runtime.ai.chat_run_chain")

#: Hand-offs followed from a run (equal to ``activities/handoff.MAX_DEPTH``, the limit at
#: which the engine refuses another one; asserted equal in tests).
MAX_DEPTH = 3
#: Runs in one chain: a run may hold several hand-off steps, and each child costs reads.
MAX_RUNS = 12
#: ``activities/handoff.INITIATOR`` (asserted equal in tests).
HANDOFF_INITIATOR = "handoff"
#: Portal path of a run (same as ``chat_run_followup.RUN_PATH``).
RUN_PATH = "/runs/{run_id}"

STOP_DEPTH = "depth"
STOP_UNREADABLE = "unreadable"

_SUCCEEDED = "succeeded"
#: Longest failure reason quoted in a message: a sentence, not a transcript.
MAX_FAILURE_CHARS = 240
#: Said when a failed run's error is not a sentence meant for a person.
GENERIC_FAILURE = "Một bước của quy trình gặp lỗi hệ thống; chi tiết ở trang lượt chạy."
_ERROR_TYPE_PREFIX = re.compile(r"^(?:[A-Za-z_][\w.]*:\s+)+")
#: Text written for a person in this product is Vietnamese; an English or code-shaped
#: error is internal until proved otherwise, so it never reaches the chat. Engine refusals
#: are Vietnamese too but quote ids and lists (``allowed_targets``, ``['wf_a']``), and a
#: connection error quotes an address: those count as code-shaped as well.
_VIETNAMESE = re.compile(r"[À-ỹ]")
_INTERNAL_MARKER = re.compile(
    r"traceback|exception|://|\bfile \"|\bselect\b|\binsert\b|psycopg|temporal|\.py\b"
    r"|\w_\w|[\[\]{}]|\b\d{1,3}(?:\.\d{1,3}){3}\b|:\d{2,5}\b|\.(?:svc|local|internal)\b",
    re.IGNORECASE)


@dataclass(frozen=True)
class RunChain:
    """``runs[0]`` is the run asked about; the rest are its hand-off descendants, pre-order."""

    runs: tuple[Mapping[str, Any], ...]
    stopped: str | None = None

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


def walk(root: Mapping[str, Any], *, read_run: Callable[[str], Mapping[str, Any] | None],
         read_definition: Callable[[Mapping[str, Any]], Mapping[str, Any] | None]) -> RunChain:
    """The chain from ``root`` (module docstring). A run already in the chain is not visited
    again, which is what makes a cycle or two steps reusing one child safe."""
    runs: list[Mapping[str, Any]] = [root]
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
            if not _genuine(child, parent=run, step_id=step_id, target=target,
                            definition=definition):
                logger.warning("chat chain: run %s step %s names %s, not followed",
                               run.get("run_id"), step_id, child_id)
                stopped.append(STOP_UNREADABLE)
                continue
            seen.add(child_id)
            runs.append(child)  # type: ignore[arg-type]  # _genuine: not None
            visit(child, depth + 1)  # type: ignore[arg-type]

    visit(root, 0)
    return RunChain(runs=tuple(runs), stopped=stopped[0] if stopped else None)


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


def safe_failure_reason(run: Mapping[str, Any]) -> str:
    """Why a run failed, in words a person may read. ``runs.error`` is ``"TYPE: message"``
    (``workflow_step_policy._describe_failure``): the message is quoted only when it is a
    sentence written for a person (Vietnamese, no code or URL). Anything else is internal
    and gives :data:`GENERIC_FAILURE`, never the raw text. The composed message then passes
    the output guard like a degraded reason does."""
    text = _ERROR_TYPE_PREFIX.sub("", str(run.get("error") or "").strip(), count=1)
    if not text or not _VIETNAMESE.search(text) or _INTERNAL_MARKER.search(text):
        return GENERIC_FAILURE
    return text[:MAX_FAILURE_CHARS]


def _stop_note(chain: RunChain) -> str | None:
    path = RUN_PATH.format(run_id=chain.run_ids[-1])
    if chain.stopped == STOP_DEPTH:
        return (f"Chuỗi chuyển giao dài hơn {MAX_DEPTH} nấc nên em dừng theo dõi tại đây, "
                f"anh chị xem tiếp ở trang lượt chạy: {path}")
    if chain.stopped == STOP_UNREADABLE:
        return f"Em không theo tiếp được một lượt chuyển giao, anh chị xem ở trang: {path}"
    return None


def chain_context(chain: RunChain, *,
                  result_cards: tuple[dict[str, Any], ...] = ()) -> ChainContext | None:
    """``None`` when the message has nothing to say about a hand-off."""
    target = chain.effective
    handed = str(target.get("initiator") or "") == HANDOFF_INITIATOR
    note = _stop_note(chain)
    if not chain.handed_off and not handed and note is None:
        return None
    root = chain.runs[0]
    moved = str(target.get("run_id") or "") != str(root.get("run_id") or "")
    return ChainContext(
        handed=handed,
        from_name=str(root.get("workflow_name") or root.get("workflow_id") or "") if moved else "",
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


def chain_from_store(store: Any, run: Mapping[str, Any]) -> RunChain:
    """:func:`walk` over a ``Store``."""
    return walk(run, read_run=store.get_run, read_definition=lambda r: definition_of(store, r))


def pending_approval(store: Any, run_id: str) -> dict[str, Any] | None:
    """The pending approval row of ``run_id`` (the run belongs to the caller's chain)."""
    rows = store.list_approvals(status="pending", run_id=run_id)
    return dict(rows[0]) if rows else None


__all__ = [
    "ChainContext", "GENERIC_FAILURE", "HANDOFF_INITIATOR", "MAX_DEPTH", "MAX_RUNS", "RunChain",
    "STOP_DEPTH", "STOP_UNREADABLE", "chain_context", "chain_from_store", "definition_of",
    "effective_run", "handoff_refs", "pending_approval", "safe_failure_reason", "walk",
]
