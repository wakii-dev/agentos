"""What the chat says about a run it started — after the relay, and when the run ends.

Spec ``docs/specs/access-request-chat-self-service.html`` R-8 / R-12 (OQ-1, OQ-3 B
2026-10-28). Harness components: **Orchestration** (the run's OWN rows are the only
source — no second read of any system) + **Validation** (every sentence is code-owned
copy plus values the run itself holds; a step's reason is the workflow's own DATA,
``degrade_when_skipped``) + **Observability** (``agentos_chat_run_message_total``).

PURE: no I/O. :mod:`.kb_run_message` writes the result into the Portal conversation;
``services/api/_kb_chat_follow`` streams the relay. Generic: no workflow, system or
use-case name appears here.

Two messages, one composer (:func:`compose`):

* ``run_follow`` — the relay window closed with the run still going (parked on an
  approval / a login, or still running). When steps that DECLARE why their skip
  matters (``degrade_when_skipped``) are already known to be skipped, their reasons
  are said NOW (:func:`skip_notice`), before the approver decides (R-8, OQ-1).
* ``run_result`` — the run ended (succeeded / degraded / rejected / failed …): one
  message, what was asked, how it ended, the run link (R-12). A ``degraded`` run whose
  cause the person can remove themselves carries the ``recheck:<run_id>`` chip (R-8):
  the SAME request, same inputs, same person, started again through the canonical
  confirm door. Which cause it was is DATA (:func:`recheck_offered`, GitLab #1828): the
  declared skip's ``recheck`` flag, re-derived by the engine's own rule — never the
  wording of the reason. A business stop ("AMS khai PL rồi chuyển …") gets no chip.

**Why the notice is safe (no silent-wrong).** A step counts as "will be skipped"
only when its guard is DECIDABLE now — every step it mentions has already finished
— and cleanly ``False``; its ``unless`` and every case ``when`` must be decidable
too. A guard missing a ref evaluates falsy (``specs/guard.py``), so without this
rule a guard waiting on a later step would be "predicted" skipped. The reasons are
then produced by the engine's own terminal rule (``specs/run_terminal``), so the
chat cannot word a skip differently from the run's final ``degraded`` reason.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping, Sequence

from prometheus_client import Counter

from services.runtime.session_runner_gate import SERVER_OWNED_RUN_INPUT_KEYS

if TYPE_CHECKING:
    from .chat_run_chain import ChainContext

#: Chip id prefix of "Em đăng nhập rồi, kiểm lại" (R-8): ``recheck:<run_id>``.
RECHECK_PREFIX = "recheck"
#: The chip's label (spec R-8, verbatim).
RECHECK_LABEL = "Em đăng nhập rồi, kiểm lại"
_RECHECK_RE = re.compile(r"^recheck:([A-Za-z0-9][A-Za-z0-9_.-]{0,118})$")

#: The message kinds (``kb_message.intent`` of the row; closed vocabulary). ``run_recap``
#: = the model-written summary after a ``run_result`` (spec kb-chat-run-recap, ``run_recap``).
KIND_FOLLOW = "run_follow"
KIND_RESULT = "run_result"
KIND_RECAP = "run_recap"
KINDS: tuple[str, ...] = (KIND_FOLLOW, KIND_RESULT, KIND_RECAP)

#: Run input keys the platform stamps (``intent/dispatch.start_run``) — not the request:
#: the attribution keys + every server-owned key (``session_runner_gate``, ONE list —
#: ``_trigger`` / ``_on_behalf_of`` of a chat run, #2201). Feeds the recheck hash.
SERVER_INPUT_KEYS: frozenset[str] = frozenset(
    {"chain", "initiator", "plan_hash", "worker_id", "run_id", "_param_clock"}
) | SERVER_OWNED_RUN_INPUT_KEYS
#: Stamped on a hand-off child's inputs (``activities/handoff.start_handoff``): not the
#: request, so never a row of the message (both are server-owned, hence also stripped
#: from the recheck hash by ``SERVER_INPUT_KEYS``).
HANDOFF_STAMP_KEYS: frozenset[str] = frozenset({"_handoff", "_on_behalf_of"})
#: Rows of "what was asked" in a message (the confirm card's own cap).
MAX_REQUEST_ROWS = 12
ROW_VALUE_CHARS = 200

_FINISHED_STEP = frozenset({"succeeded", "success", "skipped", "failed", "degraded"})
_SKIPPED_STEP = "skipped"

CHAT_RUN_MESSAGE = Counter(
    "agentos_chat_run_message_total",
    "Run messages written into a chat conversation, by kind and outcome",
    ["kind", "outcome"],
)


def recheck_chip_id(run_id: str) -> str:
    """``recheck:<run_id>`` — fail-loud when the run id cannot form one."""
    chip = f"{RECHECK_PREFIX}:{run_id}"
    if not _RECHECK_RE.match(chip):
        raise ValueError(f"run id {run_id!r} cannot form a recheck chip")
    return chip


def recheck_run_of(chip_id: str | None) -> str | None:
    """The run a recheck chip names, else ``None``."""
    found = _RECHECK_RE.match(str(chip_id or ""))
    return found.group(1) if found else None


def request_params(inputs: Mapping[str, Any] | None) -> dict[str, Any]:
    """The person's request = the run's inputs minus what the platform stamped."""
    return {k: v for k, v in dict(inputs or {}).items() if k not in SERVER_INPUT_KEYS}


# ── the run's blackboard, rebuilt from its own rows ───────────────────────────

def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def blackboard(definition: Mapping[str, Any] | None, run: Mapping[str, Any],
               steps: Iterable[Mapping[str, Any]]) -> tuple[dict[str, Any], set[str]]:
    """``(vars, finished_step_ids)`` — the engine's blackboard as far as the rows go.

    Same shape the engine builds (``workflow.py``: ``vars_ = dict(inputs)``, then
    ``vars_[step_id] = result`` or ``{"skipped": True}``). A declared input the run
    did not get is ``None`` (known-empty), not absent."""
    out: dict[str, Any] = {}
    for spec in _as_dict(definition).get("inputs") or ():
        name = str(spec.get("name") or "") if isinstance(spec, Mapping) else str(spec)
        if name:
            out[name] = None
    out.update(_as_dict(run.get("inputs_json") if run.get("inputs_json") is not None
                        else run.get("inputs")))
    finished: set[str] = set()
    for row in steps or ():
        step_id = str(row.get("step_id") or "")
        status = str(row.get("status") or "")
        if not step_id or status not in _FINISHED_STEP:
            continue
        finished.add(step_id)
        out[step_id] = ({"skipped": True} if status == _SKIPPED_STEP
                        else _as_dict(row.get("outputs_json") if row.get("outputs_json")
                                      is not None else row.get("outputs")))
    return out, finished


def _mentions(expr: str, step_ids: Iterable[str]) -> set[str]:
    return {s for s in step_ids
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(s)}(?![A-Za-z0-9_])", expr)}


def _decidable(expr: str, step_ids: set[str], finished: set[str]) -> bool:
    return _mentions(expr, step_ids) <= finished


def skip_notice(definition: Mapping[str, Any] | None, run: Mapping[str, Any],
                steps: Iterable[Mapping[str, Any]]) -> str | None:
    """The reasons of the declared skips already certain on a run still going, or
    ``None``. See the module docstring for the decidability rule."""
    from ..specs.guard import eval_guard_tristate
    from ..specs.run_terminal import CASES_KEY, DECLARE_KEY, UNLESS_KEY, terminal_run_status

    declared = [s for s in _as_dict(definition).get("steps") or ()
                if isinstance(s, Mapping) and isinstance(s.get(DECLARE_KEY), Mapping)]
    if not declared:
        return None
    rows = list(steps or ())
    vars_, finished = blackboard(definition, run, rows)
    step_ids = {str(s.get("id") or "") for s in _as_dict(definition).get("steps") or ()
                if isinstance(s, Mapping) and s.get("id")}
    certain: list[Mapping[str, Any]] = []
    for step in declared:
        step_id = str(step.get("id") or "")
        spec = step[DECLARE_KEY]
        exprs = [str(spec.get(UNLESS_KEY) or "")] + [
            str(c.get("when") or "") for c in spec.get(CASES_KEY) or ()
            if isinstance(c, Mapping)]
        if not all(_decidable(e, step_ids, finished) for e in exprs if e.strip()):
            continue
        if step_id in finished:
            if _as_dict(vars_.get(step_id)).get("skipped"):
                certain.append(step)
            continue
        guard = str(step.get("guard") or "")
        if guard and _decidable(guard, step_ids, finished) \
                and eval_guard_tristate(guard, dict(vars_)) is False:
            certain.append(step)
    if not certain:
        return None
    predicted = {str(s.get("id")): {"skipped": True} for s in certain}
    _status, _out, reason = terminal_run_status(certain, predicted, degrade_enabled=True,
                                                vars_=vars_)
    from .chat_run_chain import public_reason  # the chat quotes a reason one way (#2113)

    return public_reason(reason) or None


def _is_handoff(step: Mapping[str, Any]) -> bool:
    """A hand-off step: the engine starts a child run and writes NO ``run_steps`` row for it
    (``workflow.py`` ``handoff`` branch), skipped or not."""
    ref = step.get("skill_ref")
    return step.get("type") == "handoff" or (
        isinstance(ref, Mapping) and ref.get("skill_id") == "workflow_handoff")


def _handoff_ran(step: Mapping[str, Any], vars_: Mapping[str, Any]) -> bool:
    """A hand-off step has no row to say whether it ran, so its own guard does: it ran when
    it has no guard or the guard is cleanly TRUE on the rebuilt blackboard (the engine skips
    on anything else, ``guard`` false / unevaluable)."""
    from ..specs.guard import eval_guard_tristate

    guard = str(step.get("guard") or "").strip()
    return not guard or eval_guard_tristate(guard, dict(vars_)) is True


def recheck_offered(definition: Mapping[str, Any] | None, run: Mapping[str, Any],
                    steps: Iterable[Mapping[str, Any]]) -> bool:
    """Does the chat offer «Em đăng nhập rồi, kiểm lại» for this run? (R-8, #1828)

    Only a ``degraded`` run. Its causes are re-derived from the run's OWN rows with the
    engine's terminal rule (``specs/run_terminal.degrade_causes``): a declared skip on a
    finished run is a step with a ``skipped`` row OR no row at all (the Temporal path
    writes none). Offered when any cause is flagged ``recheck`` (a first sign-in, a
    connection, a permission the person can fix). Not offered when every cause is a
    business stop. UNKNOWN — no definition, no declared cause found, or the re-derived
    sentence differs from ``runs.error`` (another definition, a different blackboard) —
    keeps the chip: it was the behaviour before #1828 and a re-run is harmless."""
    from ..specs.run_terminal import DECLARE_KEY, degrade_causes, join_reasons

    if str(run.get("status") or "") != "degraded":
        return False
    defined = [s for s in _as_dict(definition).get("steps") or ()
               if isinstance(s, Mapping) and s.get("id")]
    vars_, finished = blackboard(definition, run, steps)
    for step in defined:
        step_id = str(step["id"])
        if isinstance(step.get(DECLARE_KEY), Mapping) and step_id not in finished:
            if _is_handoff(step) and _handoff_ran(step, vars_):
                continue  # a hand-off writes no run_steps row even when it ran (#2960)
            vars_[step_id] = {"skipped": True}
    causes = degrade_causes(defined, vars_, vars_=vars_)
    if not causes or join_reasons(causes) != str(run.get("error") or "").strip():
        return True
    return any(recheck for _reason, recheck in causes)


def recheck_of_run(store: Any, run: Mapping[str, Any]) -> bool:
    """:func:`recheck_offered` for a run read from the ``store`` — the run's PINNED definition
    and its own step rows. The ONE answer for the live relay, the transcript's status card
    and the compose below (#2953: no door words a business stop as «dừng giữa chừng»)."""
    from .chat_run_chain import definition_of

    return recheck_offered(definition_of(store, run), run,
                           store.list_steps(str(run.get("run_id") or "")))


# ── composing one message ────────────────────────────────────────────────────

@dataclass(frozen=True)
class RunMessage:
    """One message about a run: its kind, the (guard-cleared) text and the cards."""

    kind: str
    run_id: str
    phase: str
    text: str
    cards: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    held: bool = False
    #: The workflow's name (a conversation opened for the run is named after it).
    title: str = ""
    #: Every run this message speaks for, when a hand-off is involved (else empty).
    chain_run_ids: tuple[str, ...] = ()
    #: A ``run_recap`` message will follow this ``run_result`` (spec kb-chat-run-recap R-7).
    recap_expected: bool = False


def request_rows(definition: Mapping[str, Any] | None,
                 inputs: Mapping[str, Any] | None) -> list[tuple[str, str]]:
    """``(label, value)`` of each given input, in the definition's order and wording."""
    from .chat_cards import _labels_of, into_field, row_value_text

    labels = _labels_of(definition)
    # Not what the person asked: platform stamps (``_…``) and what another workflow handed over.
    handed_over = {str(spec.get("name")) for spec in _as_dict(definition).get("inputs") or ()
                   if isinstance(spec, Mapping) and spec.get("handoff_only")}
    params = {k: v for k, v in request_params(inputs).items()
              if k not in HANDOFF_STAMP_KEYS and not str(k).startswith("_")
              and k not in handed_over}
    ordered = [n for n in labels if n in params] + [n for n in params if n not in labels]
    rows: list[tuple[str, str]] = []
    for name in ordered:
        value = params.get(name)
        # A list input (several order codes) reads "A, B", never Python's ['A', 'B'] (#2021).
        text = "" if value in (None, {}) else row_value_text(value, into_field(definition, name))
        if not text:
            continue
        rows.append((labels.get(name, name), _clip(text)))
    return rows[:MAX_REQUEST_ROWS]


def _clip(text: str) -> str:
    """#2511: a long value is cut at the last line break / sentence / word before
    :data:`ROW_VALUE_CHARS` and ends with «…» — never mid-sentence after a «⇒» (a W1-02
    «Tóm tắt kết quả kiểm tra» read «… AR chưa có phiếu chi ⇒»). The full text stays on the
    run page (the card's «Mở lượt chạy» link)."""
    if len(text) <= ROW_VALUE_CHARS:
        return text
    head = text[:ROW_VALUE_CHARS]
    for mark in ("\n", ". ", "; ", " "):
        cut = head.rfind(mark)
        if cut >= ROW_VALUE_CHARS // 2:
            head = head[:cut + (1 if mark in (". ", "; ") else 0)]
            break
    return head.rstrip(" ⇒→-—:;,\n") + " …"


#: The follow message's own sentences (``compose``); the transcript overlay
#: (``api/_kb_chat_viewer``) finds them again through :func:`restate_follow`, never by a copy.
APPROVAL_SENT = "Em đã gửi yêu cầu đi duyệt."
FOLLOW_PROMISE = "Có kết quả em sẽ báo ngay trong hội thoại này."
#: Opens the line of a part not done (``{}`` = «gửi» while parked, else «làm»).
NOTICE_LINE = "Phần chưa {} được: "
_HEAD_LINE = re.compile(r"^(«[^»\n]*»: )(.*)$")


def follow_headline(phase: str) -> str:
    """The phase sentence a run still going (``run_follow``) is written with."""
    from .chat_cards import _PHASE_TEXT

    return APPROVAL_SENT if phase == "awaiting_approval" \
        else _PHASE_TEXT.get(phase) or _PHASE_TEXT["running"]


def restate_follow(text: str, *, stored_phase: str, live_text: str, drop_promise: bool) -> str:
    """A stored ``run_follow`` text whose run has moved on (#2961): the phase sentence of the
    first line becomes ``live_text`` (the live status card's own), and ``FOLLOW_PROMISE`` goes
    when the run ended (``drop_promise``). Every other line — skip notice, hand-off line, request
    rows, tool reply — stays. A first line that is not exactly «name»: + the stored phase's
    sentence (an older row, a held refusal) comes back unchanged."""
    lines = str(text or "").split("\n")
    head = _HEAD_LINE.match(lines[0])
    if not head or head.group(2) != follow_headline(stored_phase):
        return text
    lines[0] = head.group(1) + live_text
    if drop_promise:
        lines = [line for line in lines if line != FOLLOW_PROMISE]
    return "\n".join(lines)


def _headline(phase: str, run: Mapping[str, Any], notice: str | None,
              recheck: bool = True) -> str:
    from .chat_cards import DEGRADED_HANDOFF_TEXT, REJECTED_TEXT

    if phase == "succeeded" and str(run.get("outcome") or "") == "rejected":
        reason = str(_as_dict(run.get("outcome_detail")).get("reason") or "").strip()
        return REJECTED_TEXT + (f" Lý do: {reason}" if reason else "")
    if phase == "degraded":
        from .chat_run_chain import public_reason

        reason = public_reason(run.get("error"))
        if recheck:
            return "Đã dừng giữa chừng." + (f" {reason}" if reason else "")
        # A business stop: the part not done is said like on every other ended card (#2997).
        return DEGRADED_HANDOFF_TEXT + (f"\n{NOTICE_LINE.format('làm')}{reason}" if reason else "")
    unable = "gửi" if phase == "awaiting_approval" else "làm"
    return follow_headline(phase) + (f"\n{NOTICE_LINE.format(unable)}{notice}" if notice else "")


def compose(
    *, run: Mapping[str, Any], steps: Sequence[Mapping[str, Any]],
    definition: Mapping[str, Any] | None, name: str, turn_id: str | None = None,
    tool_reply: str | None = None, approval_card: Mapping[str, Any] | None = None,
    guard: Callable[[str], str | None],
    result_card: Mapping[str, Any] | None = None,
    chain: ChainContext | None = None,
) -> RunMessage:
    """The message for ``run`` as it stands. ``guard`` = the end-user output guard
    (``surface_cowork.guard_answer`` bound; fail-closed) — a refusal replaces the text
    and the run card loses its reason, which carried the same words (rules §4.6).
    ``result_card`` = the validated ``run_result`` card (``run_result_chat``), placed
    right after ``run_status``; dropped on a refusal like the approval card (spec
    chat-run-result-tables R-10). The text never changes for it (AD-3).
    ``chain`` (``chat_run_chain.chain_context``, spec chat-inline-approval R-1/R-5): ``run``
    is reached through a hand-off; ``None`` leaves the message exactly as it was."""
    from . import chat_cards as cards
    from .chat_card_schema import TERMINAL_RUN_PHASES
    from .chat_stream import _step_progress
    from .run_failure import failure_sentence
    from ..devices.step_words import step_names

    run_id = str(run.get("run_id") or "")
    phase = str(run.get("status") or "pending")
    terminal = phase in TERMINAL_RUN_PHASES
    borrowed = bool(chain and chain.borrowed)  # another person's run (#2372): no derived text
    notice = None if terminal or borrowed else skip_notice(definition, run, steps)
    offer_recheck = False if borrowed else recheck_offered(definition, run, steps)
    failure = "" if borrowed else failure_sentence(  # where and why it stopped (#3345)
        run, steps, step_names(definition), reason=chain.failure_reason if chain else None)
    because = f" {failure}" if failure else ""
    lines = [f"«{name}»: {_headline(phase, run, notice, offer_recheck)}{because}"]
    if chain and chain.from_name:
        lines.append(f"Việc này được chuyển tiếp từ «{chain.from_name}».")
    if not borrowed:  # another person's run: its inputs are theirs (#2372)
        lines += [f"• {label}: {value}" for label, value in
                  request_rows(definition, run.get("inputs_json") or run.get("inputs"))]
    if tool_reply:
        lines.append(str(tool_reply))
    chip_offered = offer_recheck and not (chain and chain.handed)
    if chip_offered:
        lines.append(f"Xử lý xong, anh chị bấm «{RECHECK_LABEL}» để em chạy lại đúng "
                     "yêu cầu này.")
    elif not terminal:
        lines.append(FOLLOW_PROMISE)
    if chain and chain.note:
        lines.append(chain.note)
    text = "\n".join(lines)
    refusal = guard(text)
    done, current = _step_progress(steps)
    steps_total = len(_as_dict(definition).get("steps") or ())
    status = cards.run_status(
        run_id=run_id, workflow_id=str(run.get("workflow_id") or ""), phase=phase,
        step_index=done, steps_total=max(steps_total, done), step_id=current,
        status_text=cards.DEGRADED_HANDOFF_TEXT
        if phase == "degraded" and not offer_recheck
        else (f"{cards._PHASE_TEXT[phase]}{because}" if because and not refusal
              else cards.rejected_text(run)),
        degraded_reason=None if refusal else (str(run.get("error") or "") or None))
    built: list[dict[str, Any]] = [status]
    if chain and not refusal:
        built.extend(dict(c) for c in chain.result_cards)
    if result_card and not refusal:
        built.append(dict(result_card))
    if approval_card and not refusal:
        built.append(dict(approval_card))
    if chip_offered:
        chip = cards.next_steps([{"id": recheck_chip_id(run_id), "label": RECHECK_LABEL,
                                  "kind": "chip"}], turn_id)
        if chip:
            built.append(chip)
    return RunMessage(kind=KIND_RESULT if terminal else KIND_FOLLOW, run_id=run_id,
                      phase=phase, text=refusal or text, cards=tuple(built),
                      held=bool(refusal), title=name,
                      chain_run_ids=chain.run_ids if chain else ())


__all__ = [
    "APPROVAL_SENT", "CHAT_RUN_MESSAGE", "FOLLOW_PROMISE", "HANDOFF_STAMP_KEYS", "KINDS",
    "KIND_FOLLOW", "KIND_RECAP", "KIND_RESULT", "NOTICE_LINE", "RECHECK_LABEL",
    "RECHECK_PREFIX", "RunMessage",
    "SERVER_INPUT_KEYS", "blackboard", "compose", "follow_headline", "recheck_chip_id",
    "recheck_offered", "recheck_run_of", "request_params", "request_rows", "restate_follow",
    "skip_notice",
]
