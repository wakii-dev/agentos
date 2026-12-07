"""A run that hands nothing back — the ``on_no_handback`` contract of a ``handoff`` step (#2517).

A ``handoff`` step starts its child DETACHED: the parent never learns how the child ended. A
parent that needs the child to hand a result on (W1-01 → a use case → W1-02 / W1-04) declares,
on the hand-off step, what the CHILD must do when it ends without handing to any of
``targets``::

    "on_no_handback": {
      "when": "${route.concludes?}",           # resolved in the PARENT; not true ⇒ no contract
      "targets": ["wf_a", "wf_b"],              # a hand to one of these = "handed back"
      "target_workflow": "wf_a",                # where the fallback hand goes
      "item_key": "${ticket.key}:conclusion",
      "handoff_inputs": {...},                  # resolved in the PARENT
      "reason_input": "no_result_reason",      # the input that receives the reason
      "single_card": true, "business_keys": [...]   # optional, as on any handoff step
    }

``start_handoff`` stamps the resolved contract (``when`` true) on the child as the platform key
``_handoff.on_no_handback`` — never copied from step inputs. When the child ends
(:data:`ENDED_STATUSES`: not ``cancelled``, not waiting) with no step result ``{handoff: true, target_workflow ∈ targets}`` (a reused hand
counts), the engine makes ONE ordinary hand-off ``_no_handback`` (same activity, same
idempotency: ``spawn_key(handoff, child_run, "_no_handback", item_key)``). The reason is the
first sentence of a ``degraded`` run's reason (≤ :data:`MAX_REASON_CHARS`), else ``""`` — a
failure text is never forwarded; the receiving workflow words the fallback.

Pure and deterministic (Temporal sandbox): only the arguments are read.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

# Module level: this runs in the Temporal workflow sandbox (no call-time import).
from .run_terminal import review_codes

#: ``workflow.patched`` id of the engine tail (decided only when the contract is present).
PATCH = "no-handback-tail-v1"
#: #2533: a ``degraded`` run whose stop declared a ``review`` code (it opened a «Cần xử lý» row,
#: #2489) was handed to a person — no fallback hand. Asked only for a degraded run with a contract.
REVIEW_PATCH = "no-handback-review-v1"
CONTRACT_KEY = "on_no_handback"
HANDOFF_KEY = "_handoff"
STEP_ID = "_no_handback"
MAX_REASON_CHARS = 200
_REQUIRED = ("targets", "target_workflow", "handoff_inputs", "reason_input")
_OPTIONAL = ("when", "item_key", "single_card", "business_keys")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
#: End of the first sentence: ``.!?`` (not after a digit: «2. In Progress») before a space /
#: end, a line break, or the `` · `` that joins two degrade reasons (``run_terminal``).
_SENTENCE_END = re.compile(r"(?<![0-9])[.!?](?=\s|$)|\n| · ")
_TRUE = (True, 1, "true", "True", "1")
#: The ends the tail answers (``cancelled`` = a person stopped the run; a waiting run has not
#: ended — the dev executor returns on ``awaiting_approval`` too).
ENDED_STATUSES = ("succeeded", "degraded", "failed", "partially_failed")


def contract_problem(raw: Any) -> str | None:
    """Why a declared contract is malformed (compile time), else ``None``."""
    if not isinstance(raw, dict):
        return "must be an object"
    unknown = sorted(set(raw) - set(_REQUIRED) - set(_OPTIONAL))
    missing = [k for k in _REQUIRED if k not in raw]
    if unknown or missing:
        return f"unknown keys {unknown} / missing keys {missing}"
    targets = raw["targets"]
    if (not isinstance(targets, list) or not targets
            or not all(isinstance(t, str) and _ID.match(t) for t in targets)):
        return "'targets' must be a non-empty list of workflow ids"
    if not isinstance(raw["target_workflow"], str) or not _ID.match(raw["target_workflow"]):
        return "'target_workflow' must be a workflow id"
    if not isinstance(raw["handoff_inputs"], dict):
        return "'handoff_inputs' must be an object"
    if not isinstance(raw["reason_input"], str) or not _NAME.match(raw["reason_input"]):
        return "'reason_input' must be an input name"
    if not isinstance(raw.get("item_key", ""), str):
        return "'item_key' must be a string"
    if "single_card" in raw and not isinstance(raw["single_card"], bool):
        return "'single_card' must be true or false"
    if "business_keys" in raw:   # the step's own rule (#2259), never a second one
        from ..activities.handoff_compile import business_keys_problem

        problem = business_keys_problem(raw["business_keys"])
        if problem or raw.get("single_card") is not True:
            return f"'business_keys' {problem or 'needs single_card: true'}"
    return None


def stamp(resolved: Any) -> dict[str, Any] | None:
    """The contract a child carries (``when`` resolved true and the shape valid), else ``None``."""
    if not isinstance(resolved, dict) or contract_problem(resolved):
        return None
    if "when" in resolved and resolved["when"] not in _TRUE:
        return None
    return {k: v for k, v in resolved.items() if k != "when"}


def contract_of(vars_: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The contract stamped on this run, or ``None``."""
    hand = (vars_ or {}).get(HANDOFF_KEY)
    found = hand.get(CONTRACT_KEY) if isinstance(hand, Mapping) else None
    return dict(found) if isinstance(found, Mapping) and found.get("target_workflow") else None


def _is_target(workflow_id: Any, targets: list[str]) -> bool:
    """``workflow_id`` is one of ``targets`` or its tenant instance (``<id>.<tenant>``)."""
    wid = str(workflow_id or "")
    return any(wid == t or wid.startswith(t + ".") for t in targets)


def handed_back(results: Mapping[str, Any] | None, targets: list[str]) -> bool:
    """A step of the run handed (or folded a hand) to one of ``targets``."""
    return any(isinstance(r, Mapping) and r.get("handoff") is True
               and _is_target(r.get("target_workflow"), targets)
               for r in (results or {}).values())


def first_sentence(text: Any) -> str:
    """The first sentence of ``text``, at most :data:`MAX_REASON_CHARS` (cut on a word)."""
    s = str(text or "").strip()
    end = _SENTENCE_END.search(s)
    s = (s[:end.start() + (1 if s[end.start()] in ".!?" else 0)] if end else s).strip()
    if len(s) > MAX_REASON_CHARS:
        cut = s[:MAX_REASON_CHARS - 1]
        s = (cut[:cut.rfind(" ")] if " " in cut else cut).rstrip(" ,;:—-") + "…"
    return s


def reviewed_stop(steps: Any, outputs: Any, vars_: Mapping[str, Any] | None) -> bool:
    """#2533: the run's stop declared a ``review`` code — the SAME pure rule
    (``run_terminal.review_codes``) that opens its ``needs_review`` row (``auto_run_failure``),
    so «in the Cần xử lý queue» and «no fallback hand» can never disagree."""
    return bool(review_codes(steps, outputs, vars_=vars_))


def tail_handoff(contract: Mapping[str, Any] | None, *, status: str, error: Any,
                 results: Mapping[str, Any] | None,
                 reviewed: bool = False) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """``(step, resolved)`` of the fallback hand for a run that ended with ``status``, or ``None``
    (no contract, not ended — cancelled or waiting —, or the run handed back). ``resolved`` is what a ``handoff`` step's
    inputs resolve to — the caller passes both to the engine's ordinary hand-off path."""
    if not contract or status not in ENDED_STATUSES:
        return None
    if reviewed and status == "degraded":   # #2533: already handed to a person («Cần xử lý»)
        return None
    targets = [str(t) for t in contract.get("targets") or []]
    if handed_back(results, targets):
        return None
    reason = first_sentence(error) if status == "degraded" else ""
    target = str(contract["target_workflow"])
    resolved: dict[str, Any] = {
        "target_workflow": target, "allowed_targets": [target],
        "item_key": str(contract.get("item_key") or ""),
        "inputs": {**dict(contract.get("handoff_inputs") or {}),
                   str(contract["reason_input"]): reason}}
    for key in ("single_card", "business_keys"):
        if contract.get(key) is not None:
            resolved[key] = contract[key]
    return {"id": STEP_ID, "inputs": {}}, resolved


__all__ = ["CONTRACT_KEY", "ENDED_STATUSES", "MAX_REASON_CHARS", "PATCH", "REVIEW_PATCH", "STEP_ID",
           "contract_of", "contract_problem", "first_sentence", "handed_back", "reviewed_stop",
           "stamp", "tail_handoff"]
