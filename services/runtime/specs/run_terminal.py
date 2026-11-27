"""The terminal status of a finished run — ``succeeded`` or ``degraded``.

WHY this module exists (gap F-2, found while building the Golden-2 tool hub):
``runs.status`` has admitted ``degraded`` since the v3 vocabulary landed
(``migrations/_status_vocab.py``: "the run finished but not the way it was
asked"), yet **no writer ever produced it**. A run whose guard skipped the step
that was the whole point — "file the ticket" — still ended ``succeeded``. That is
exactly the silent-wrong rules.md §0 forbids: the API reported success for work
that did not happen.

The fix belongs to the **Orchestration** component (the engine owns run
lifecycle), not to the chat layer: a card that said "degraded" while the row said
"succeeded" would make the API lie about its own database.

The contract is DATA, declared per step in the workflow definition::

    {"id": "create_ticket", ..., "guard": "...",
     "degrade_when_skipped": {"reason": "<one sentence, shown to the person>"}}

Read it as: *if this step is skipped, the run did not achieve its purpose — end
it ``degraded`` and say why.* A definition that declares nothing keeps today's
behaviour byte-for-byte, so this cannot change the outcome of any existing
workflow (blast radius zero); the loader
(``workforce_seed/loader.py``) validates the shape at seed time, so a malformed
declaration fails LOUD where a human can fix it, never inside a workflow body
(where a non-``FailureError`` would merely retry the task forever).

Pure + deterministic: same ``(steps, outputs)`` in, same decision out — which is
what makes it safe to call from Temporal workflow code (behind
``workflow.patched``, so an in-flight pre-patch run replays unchanged).
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

# Module level (never inside a function): this runs in the Temporal workflow sandbox,
# where a call-time import is a trapdoor (``specs/guard.py`` docstring).
from .guard import GUARD_ERROR_KEY, eval_guard_tristate
from .text_render import render_text

#: ``workflow.patched`` id guarding the new terminal decision.
DEGRADE_PATCH = "run-degraded-on-declared-skip-v1"

STATUS_SUCCEEDED = "succeeded"
STATUS_DEGRADED = "degraded"

#: The step field that declares the degrade semantics (DATA, see module docstring).
DECLARE_KEY = "degrade_when_skipped"

#: Ceiling on the assembled reason: it lands in ``runs.error`` and is shown in a
#: chat card, so it must stay a sentence, not a transcript.
MAX_REASON_CHARS = 500

#: Optional ``degrade_when_skipped.cases`` (spec mcp-aegis-jira-confluence R-5/R-16):
#: ``[{"when": "<guard expression>", "reason": "<sentence with ${ref}s>"}]``. When the step
#: is skipped, every case whose ``when`` is cleanly TRUE on the run's blackboard gives its
#: rendered reason (in order, joined); none ⇒ the plain ``reason``. So one declaration can
#: say WHICH precondition failed ("không tìm thấy tài khoản 90099 trên Jira") instead of
#: listing every possibility. ``${a.rows.*.name}`` renders a list as ``a, b, c``.
CASES_KEY = "cases"

#: Optional ``degrade_when_skipped.unless`` (spec mcp-aegis-jira-confluence R-18): a guard
#: that, cleanly TRUE on the run's blackboard, makes the skip EXPECTED — the step had no job
#: on this run (no ticket to comment on), so the run is not degraded by it. Tristate like
#: the step guard: an unknown ref is not TRUE, so a doubtful skip still degrades (fail-loud).
UNLESS_KEY = "unless"

#: Optional ``degrade_when_skipped.recheck`` and ``cases[].recheck`` (GitLab #1828, spec
#: access-request-chat-self-service R-8): ``true`` = the person can remove THIS cause
#: themselves (a first sign-in, a connection, a permission) and the SAME request run again
#: may then get further — so the chat offers «Em đăng nhập rồi, kiểm lại». Absent/false =
#: a business stop (the run reached its conclusion; a person takes it from here), where
#: re-running the same request would only stop at the same place. Each sentence carries
#: its own flag: the plain ``reason`` the top-level one, a case its own.
RECHECK_KEY = "recheck"

#: Optional ``degrade_when_skipped.review`` and ``cases[].review`` (GitLab #2489, spec
#: ams-needs-review-queue D-1): a code (``[a-z0-9_]+``) saying the stop is a case the AI was
#: NOT SURE about — the run goes to the "Cần xử lý" queue of the approvals page
#: (``auto_run_failure``, kind ``needs_review``) instead of a ticket comment. Absent ⇒ the
#: degrade means what it always meant (no queue row).
REVIEW_KEY = "review"
_REVIEW_CODE = re.compile(r"[a-z0-9_]+")


def review_code_ok(declared: Mapping[str, Any]) -> bool:
    """:data:`REVIEW_KEY` is absent or a code ``[a-z0-9_]+`` (the seed gate, ``pack_checks``)."""
    code = declared.get(REVIEW_KEY)
    return code is None or (isinstance(code, str) and _REVIEW_CODE.fullmatch(code) is not None)


def _review_code(declared: Mapping[str, Any]) -> str:
    code = declared.get(REVIEW_KEY)
    return code.strip() if isinstance(code, str) else ""


def _case_reasons(declared: Mapping[str, Any],
                  vars_: Mapping[str, Any] | None) -> list[tuple[str, bool, str]]:
    if vars_ is None:
        return []
    out: list[tuple[str, bool, str]] = []
    for case in declared.get(CASES_KEY) or ():
        if not isinstance(case, Mapping):
            continue
        if eval_guard_tristate(str(case.get("when") or ""), dict(vars_)) is True:
            text = render_text(str(case.get("reason") or ""), vars_).strip()
            if text:
                out.append((text, case.get(RECHECK_KEY) is True, _review_code(case)))
    return out


def _guard_error_cause(step_id: str, result: Any) -> str:
    """The reason sentence of a step skipped because its guard did not evaluate
    (``guard_error`` in the skip record, ``specs.guard.skip_record``); ``""`` otherwise.
    Spec ams-w1-auto-access-monitor R-1: "không comment, không lý do" is the bug."""
    if not (isinstance(result, Mapping) and result.get("skipped")):
        return ""
    error = str(result.get(GUARD_ERROR_KEY) or "").strip()
    if not error:
        return ""
    return f"bước '{step_id}' không chạy vì điều kiện lỗi ({error})"


def declared_degrade_reason(step: Mapping[str, Any]) -> str | None:
    """The reason a step declares for degrading the run, or ``None``.

    Shape errors return ``None`` here (the loader is the fail-loud gate); a step
    that declares the key with an empty reason gets a generic one from
    :func:`terminal_run_status`, because "it stopped and we cannot say why" is
    still better than reporting success.
    """
    declared = step.get(DECLARE_KEY)
    if not isinstance(declared, Mapping):
        return None
    return str(declared.get("reason") or "").strip()


def terminal_run_status(
    steps: Sequence[Any] | None,
    outputs: Any,
    *,
    degrade_enabled: bool,
    vars_: Mapping[str, Any] | None = None,
) -> tuple[str, Any, str | None]:
    """``(status, outputs, error)`` for the run that just drained its steps.

    ``degrade_enabled`` is the caller's ``workflow.patched(DEGRADE_PATCH)`` value:
    ``False`` reproduces the pre-patch command stream exactly (always
    ``succeeded``), so replaying an in-flight run cannot diverge.

    A step counts as skipped when its blackboard entry carries ``skipped`` —
    the marker the engine writes for a guard that evaluated false
    (``workflow.py``: ``vars_[step_id] = {"skipped": True, "guard": ...}``), in
    both the frontier and the legacy linear loop, and for barrier steps too.

    ``vars_`` (the run's blackboard: inputs + step results) lets a declaration's
    :data:`CASES_KEY` pick and fill the sentence; without it only ``reason`` is used.
    """
    if not degrade_enabled:
        return STATUS_SUCCEEDED, outputs, None
    causes = degrade_causes(steps, outputs, vars_=vars_)
    if not causes:
        return STATUS_SUCCEEDED, outputs, None
    return STATUS_DEGRADED, outputs, join_reasons(causes)


#: Engine-provided run variable (GitLab #1831): the degrade reasons KNOWN when a step starts,
#: worded exactly like ``runs.error`` — so a step can tell the requester why nothing was
#: done (e.g. the ticket comment of an access request approved without a valid target).
SKIP_REASONS_VAR = "_skip_reasons"


def skip_reasons_so_far(steps: Sequence[Any] | None, outputs: Any,
                        vars_: Mapping[str, Any] | None) -> str:
    """:func:`join_reasons` of :func:`degrade_causes` over the steps finished so far."""
    return join_reasons(degrade_causes(steps, outputs, vars_=vars_))


def join_reasons(causes: Sequence[tuple[str, bool]]) -> str:
    """The ``runs.error`` sentence of :func:`degrade_causes` — one place for the format."""
    return " · ".join(text for text, _recheck in causes)[:MAX_REASON_CHARS]


def degrade_causes(
    steps: Sequence[Any] | None,
    outputs: Any,
    *,
    vars_: Mapping[str, Any] | None = None,
) -> list[tuple[str, bool]]:
    """``[(reason, recheck)]`` — every declared skip that degrades the run, in step order.

    The ONE rule behind :func:`terminal_run_status` (the engine) and the chat that words
    the result (``ai/chat_run_followup``): ``recheck`` is the sentence's
    :data:`RECHECK_KEY` flag. Empty ⇒ the run is not degraded.

    A step's result is read from ``outputs`` first; when ``outputs`` has none for it
    (missing key or ``None``), from ``vars_[step_id]`` if that is a mapping. GitLab #2049:
    the frontier branch runs each step with an outputs dict of its OWN (empty until the
    wave merges), so ``${_skip_reasons}`` saw no skipped sibling and the comment read
    "lý do: ." — yet the engine always stores a step's result in ``vars_[step_id]``.
    Still pure: only the two arguments are read."""
    return [(text, recheck) for text, recheck, _review in _causes(steps, outputs, vars_)]


def review_codes(
    steps: Sequence[Any] | None,
    outputs: Any,
    *,
    vars_: Mapping[str, Any] | None = None,
) -> list[str]:
    """The :data:`REVIEW_KEY` codes of the causes that degrade the run, in step order, no
    duplicates — same rule as :func:`degrade_causes` (GitLab #2489). Empty ⇒ no cause asked
    for a person's review (the run is not degraded, or degraded for another reason)."""
    out: list[str] = []
    for _text, _recheck, review in _causes(steps, outputs, vars_):
        if review and review not in out:
            out.append(review)
    return out


def _causes(steps: Sequence[Any] | None, outputs: Any,
            vars_: Mapping[str, Any] | None) -> list[tuple[str, bool, str]]:
    results = outputs if isinstance(outputs, Mapping) else {}
    causes: list[tuple[str, bool, str]] = []
    for step in steps or ():
        if not isinstance(step, Mapping):
            continue
        step_id = str(step.get("id") or "")
        result = results.get(step_id)
        if result is None and vars_ is not None:
            from_vars = vars_.get(step_id)
            if isinstance(from_vars, Mapping):
                result = from_vars
        broken = _guard_error_cause(step_id, result)
        if broken:  # R-1: a guard that broke is a reason on its own, declared or not
            causes.append((broken, False, ""))
            continue
        reason = declared_degrade_reason(step)
        if reason is None:
            continue
        if isinstance(result, Mapping) and result.get("skipped"):
            declared = step.get(DECLARE_KEY) or {}
            unless = str(declared.get(UNLESS_KEY) or "").strip()
            if unless and vars_ is not None and eval_guard_tristate(unless, dict(vars_)) is True:
                continue
            cases = _case_reasons(declared, vars_)
            causes.extend(cases or [(reason or f"bước '{step_id}' không chạy",
                                     declared.get(RECHECK_KEY) is True,
                                     _review_code(declared))])
    return causes


__all__ = [
    "CASES_KEY",
    "DECLARE_KEY",
    "DEGRADE_PATCH",
    "MAX_REASON_CHARS",
    "RECHECK_KEY",
    "REVIEW_KEY",
    "STATUS_DEGRADED",
    "SKIP_REASONS_VAR",
    "STATUS_SUCCEEDED",
    "UNLESS_KEY",
    "declared_degrade_reason",
    "degrade_causes",
    "join_reasons",
    "review_code_ok",
    "review_codes",
    "skip_reasons_so_far",
    "terminal_run_status",
]
