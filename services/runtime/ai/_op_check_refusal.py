"""Why a structured rule check could not be grounded — codes + the ONE next move each.

R-6 / G-5. A refusal is DATA, not prose. The activate gate's ``NEEDS_REFINEMENT`` says
"this step has no real condition", which left the chat lane in a LOOP: the model had already
written the ``business_rules[].check`` the generic hint told it to write, so the block
carried no next move and the turn repeated (``docs/_handoff/v3-stage3-unblock-stage-4-done.md``:
O-1 activation 3/5, root cause at the Validation layer, not the model's). These codes name
WHICH reading was missing.

Separate module for two reasons, both structural:

* ``_synth_params`` sits against the 500-LOC guardrail with no legacy baseline (rules §6.2),
  and this is pure copy that module does not read.
* every string here is **platform-authored** and looked up VERBATIM by code. Nothing a user
  (or an uploaded document) wrote can reach the model through a hint as an instruction
  (rules §4) — the same policy as ``_chat_contract_feedback._FIX_BY_CODE``, which forwards
  these. Keeping the copy in one file that imports nothing makes that auditable by reading
  it.

The codes themselves are produced by ``_synth_params._ground_check``, the SAME function that
produces (or withholds) the predicate, so an explanation can never describe a different rule
from the one the composer actually built.
"""
from __future__ import annotations

REFUSAL_CHECK_MISSING = "CHECK_MISSING"
REFUSAL_CHECK_INVALID = "CHECK_INVALID"
REFUSAL_ROLE_HAS_NO_READING = "ROLE_HAS_NO_NUMERIC_READING"
REFUSAL_ROLE_COLUMN_ABSENT = "ROLE_COLUMN_ABSENT"
REFUSAL_ROLE_COLUMN_SIDE_AMBIGUOUS = "ROLE_COLUMN_SIDE_AMBIGUOUS"
REFUSAL_DIFF_OP_NOT_A_TOLERANCE = "DIFF_OP_IS_NOT_A_TOLERANCE"
REFUSAL_DIFF_AMBIGUOUS = "DIFF_THRESHOLD_AMBIGUOUS"
REFUSAL_DIFF_NEEDS_RECONCILE = "DIFF_NEEDS_A_RECONCILE"
REFUSAL_DIFF_NOTHING_COMPARED = "DIFF_NOTHING_COMPARED"

#: refusal code → the ONE next move. English (the chat system prompt's language) and
#: imperative, naming the exact field or tool, because the failure it closes was a block the
#: model could not act on.
REFUSAL_HINTS: dict[str, str] = {
    REFUSAL_CHECK_MISSING: (
        "This rule carries no structured threshold. If the user stated a number for it, set "
        "that rule's `business_rules[].check` ({column_role, op, value, unit}) via "
        "apply_requirement_change — the composer builds the condition from it. If no number "
        "was stated, ask_user for it."
    ),
    REFUSAL_CHECK_INVALID: (
        "This rule's `check` is off-schema and was ignored. `column_role` must be one of the "
        "enum, `op` one of gt/gte/lt/lte/eq/ne, and `value` a plain number (not a string, "
        "not a boolean)."
    ),
    REFUSAL_ROLE_HAS_NO_READING: (
        "`column_role: date` carries no numeric reading, so no condition can be derived from "
        "it. Restate the rule against an amount or a count, or ask_user which column and "
        "comparison is meant."
    ),
    REFUSAL_ROLE_COLUMN_ABSENT: (
        "No column at this step carries that role. Use only the columns listed in `columns`: "
        "restate the rule against one of them, or ask_user which column is meant."
    ),
    REFUSAL_ROLE_COLUMN_SIDE_AMBIGUOUS: (
        "After the reconcile the role's column exists on BOTH sides (`columns` lists the "
        "`_left`/`_right` pair), so a threshold on 'the' column is ambiguous. ask_user which "
        "source the rule is about, then restate the rule against that one column."
    ),
    REFUSAL_DIFF_OP_NOT_A_TOLERANCE: (
        "A reconciliation can only express 'the difference is ABOVE x' (its tolerance), so "
        "only op gt/gte has a reading for `column_role: amount_diff`. Restate the threshold "
        "that way, or ask_user."
    ),
    REFUSAL_DIFF_AMBIGUOUS: (
        "Two rules state DIFFERENT difference thresholds and one reconciliation has one "
        "tolerance. Keep a single amount_diff threshold, or ask_user which one applies."
    ),
    REFUSAL_DIFF_NEEDS_RECONCILE: (
        "`column_role: amount_diff` measures the difference between two reconciled sources, "
        "but this check step is not downstream of a reconcile step."
    ),
    REFUSAL_DIFF_NOTHING_COMPARED: (
        "The reconcile upstream compares no amount column, so this threshold would apply to "
        "nothing: the two sources spell the amount differently. Pair them with a `transform` "
        "`rename` on one source so both carry the same name (edit_skill_operations), or "
        "ask_user which two columns hold the amount."
    ),
}

__all__ = [
    "REFUSAL_CHECK_INVALID", "REFUSAL_CHECK_MISSING", "REFUSAL_DIFF_AMBIGUOUS",
    "REFUSAL_DIFF_NEEDS_RECONCILE", "REFUSAL_DIFF_NOTHING_COMPARED",
    "REFUSAL_DIFF_OP_NOT_A_TOLERANCE", "REFUSAL_HINTS", "REFUSAL_ROLE_COLUMN_ABSENT",
    "REFUSAL_ROLE_HAS_NO_READING", "REFUSAL_ROLE_COLUMN_SIDE_AMBIGUOUS",
]
