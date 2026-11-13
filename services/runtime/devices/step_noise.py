"""Deterministic noise hints for a recorded step list (spec teach-recorded-workflow-e2e
D-4 / R-3). No model: the same steps always give the same hints.

Harness mapping (rules §0): **Context** — the step list shown in the teach card and the
Studio is the data a replay will execute; hints help the person drop what a replay does
not need. **They are suggestions only** — nothing is removed here; the person decides and
the save path (``recording_lifecycle.save_step_list``) re-validates what they kept.

Rules (D-4), each with a stable ``reason`` code the Portal renders:

* ``repeated_passive`` — a scroll / hover / focus immediately repeated with the same
  action: every step of the run but the last is a hint (the last one may open a menu).
* ``duplicate_click`` — a click identical to the click right before it (same target,
  same page): a double-recorded click.
* ``click_no_effect`` — a click the recorder flagged as changing neither the DOM nor the
  URL (``dom_changed: false`` on the step, and the page URL is unchanged at the next
  step). Without the recorder's flag nothing is guessed.
* ``after_last_download`` — a step after the recording's last artifact step — a
  ``download``, a ``capture_page`` or a ``screenshot`` (the file is already in hand). A
  ``read_text`` read-back is never hinted (it is the result).
* ``typed_then_cleared`` — text typed into a field that is later emptied in the same
  field with no state-changing step in between: both steps do nothing together.

Never hinted: the sign-in boundary marker, a step marked ``submits`` (the R-13 commit
point), a sensitive field, and every step a parameter ``bind`` / ``check`` points at.
"""
from __future__ import annotations

from typing import Any

from .replay_payload import ARTIFACT_ACTIONS

#: Actions that only move the viewport / pointer. ``scroll`` / ``focus`` are listed for
#: recorders that emit them; ``RECORDED_STEP_SCHEMA`` admits ``hover`` today.
PASSIVE_ACTIONS: frozenset[str] = frozenset({"scroll", "hover", "focus"})
#: A ``screenshot`` step (spec recording-screenshot-evidence R-1) is passive — it changes
#: nothing on the page, so it is never a write commit point (``write_commit_point``) — but
#: unlike a scroll its PNG IS a result: it counts as a kept file below, so a typed text it
#: shows and the steps that lead to it are never hinted as noise, and two shots in a row
#: are two results, not a ``repeated_passive`` run (it is NOT in :data:`PASSIVE_ACTIONS`).
SCREENSHOT_ACTION = "screenshot"
#: Steps whose outcome is a kept file: the device lane's artifacts + a server screenshot.
_RESULT_ACTIONS: frozenset[str] = frozenset({*ARTIFACT_ACTIONS, SCREENSHOT_ACTION})
#: Steps that change page state, or keep a file of it — a typed-then-cleared pair
#: spanning one is not noise (a ``capture_page`` in between saves the typed text).
_STATE_CHANGING: frozenset[str] = frozenset(
    {"click", "navigate", "new_page", "close_page", *_RESULT_ACTIONS})
_LOGIN_PHASE_END = "__login_phase_end"
_FIELD_ACTIONS: frozenset[str] = frozenset({"input", "select"})

REASONS: tuple[str, ...] = (
    "repeated_passive", "duplicate_click", "click_no_effect", "after_last_download",
    "typed_then_cleared",
)


def _target(step: dict) -> tuple:
    """A comparable identity of what a step acts on: its selectors, as recorded."""
    return tuple((s.get("strategy"), s.get("value")) for s in (step.get("selectors") or [])
                 if isinstance(s, dict))


def _protected(step: dict, bound: set[int]) -> bool:
    return (step.get("action") == _LOGIN_PHASE_END or step.get("submits") is True
            or step.get("sensitive") is True or step.get("seq") in bound)


def _passive_runs(steps: list[dict]) -> dict[int, str]:
    out: dict[int, str] = {}
    for i in range(len(steps) - 1):
        action = steps[i].get("action")
        if action in PASSIVE_ACTIONS and steps[i + 1].get("action") == action:
            out[i] = "repeated_passive"
    return out


def _clicks(steps: list[dict]) -> dict[int, str]:
    out: dict[int, str] = {}
    for i, step in enumerate(steps):
        if step.get("action") != "click":
            continue
        prev = steps[i - 1] if i else None
        if (prev is not None and prev.get("action") == "click" and _target(prev)
                and _target(prev) == _target(step) and prev.get("url") == step.get("url")):
            out[i] = "duplicate_click"
            continue
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        if step.get("dom_changed") is False and (nxt is None or nxt.get("url") == step.get("url")):
            out[i] = "click_no_effect"
    return out


def _after_download(steps: list[dict]) -> dict[int, str]:
    last = max((i for i, s in enumerate(steps) if s.get("action") in _RESULT_ACTIONS),
               default=None)
    if last is None:
        return {}
    return {i: "after_last_download" for i in range(last + 1, len(steps))
            if steps[i].get("action") != "read_text"}


def _typed_then_cleared(steps: list[dict]) -> dict[int, str]:
    out: dict[int, str] = {}
    for i, step in enumerate(steps):
        if step.get("action") not in _FIELD_ACTIONS or not step.get("value"):
            continue
        for j in range(i + 1, len(steps)):
            later = steps[j]
            if later.get("action") in _STATE_CHANGING:
                break
            if later.get("action") in _FIELD_ACTIONS and _target(later) == _target(step):
                if later.get("value") in ("", None):
                    out[i] = out[j] = "typed_then_cleared"
                break
    return out


def suggest_noise(steps: list[Any], *, bound_seqs: set[int] | None = None) -> list[dict]:
    """``[{seq, reason}]`` in step order — one hint per step (first rule wins, in the
    order of :data:`REASONS`). ``bound_seqs`` = the ``seq`` every parameter
    ``bind`` / ``check`` points at (never hinted)."""
    rows = [s for s in steps if isinstance(s, dict)]
    bound = set(bound_seqs or ())
    hints: dict[int, str] = {}
    for rule in (_passive_runs, _clicks, _after_download, _typed_then_cleared):
        for index, reason in rule(rows).items():
            hints.setdefault(index, reason)
    return [{"seq": rows[i].get("seq"), "reason": hints[i]} for i in sorted(hints)
            if not _protected(rows[i], bound)]


__all__ = ["PASSIVE_ACTIONS", "REASONS", "suggest_noise"]
