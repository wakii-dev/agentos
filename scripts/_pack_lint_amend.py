"""``amend_recheck_guard: false`` (``approval_amendments.RECHECK_KEY``) of ``pack_lint`` (#2611).

A card that opts out does not re-check its OWN guard after the approver amended an input.
What keeps a write below it from running on a value that guard would have refused is the
write's own guard repeating the card's. This rule makes that explicit instead of luck.

Every rule is the repo's own: the dependency walk is ``mcp_policy._ancestors``; "is a write"
is ``dwf_catalog.gated_writes`` (L3/L4, the rule of ``check_approvals``); "contains the
card's guard" is ``guard_algebra.implied_by`` (the rule of ``mcp_gate._enforces``); a
``workflow_handoff`` is not a write (the child has its own cards; it is not a governed call). ROOT: BLOCK only when
certain; a step whose class or guard cannot be judged is a visible WARNING.
"""
from __future__ import annotations

from _pack_lint_checks import WARNING, Finding
from _pack_lint_workflow import mcp_targets

from services.runtime.approval_amendments import EDITABLE_KEY, RECHECK_KEY
from services.runtime.specs.guard_algebra import guard_conjuncts, implied_by
from services.runtime.tools.mcp_gate import _GOVERNED_ACTIVITIES, MCP_ACTIVITY
from services.runtime.tools.mcp_policy import _ancestors

WRITE, UNKNOWN, OTHER = "write", "unknown", "other"


def step_class(step: dict, targets: dict[str, list[tuple[str, str]]], ctx) -> str:
    """``write`` (a call the catalog gates at L3+) · ``unknown`` (a governed call whose tool
    the catalog does not know, or that names no tool) · ``other`` (a read, a hand-off —
    its child has its own cards —, data work: not a governed call or not a gated write). A write wins over an unknown target of
    the same step."""
    activity = step.get("activity")
    if activity not in _GOVERNED_ACTIVITIES:
        return OTHER
    pairs = targets.get(str(step.get("id"))) if activity == MCP_ACTIVITY else None
    if not pairs:
        return UNKNOWN
    if any(ctx.catalog.gated_writes({server: [tool]}) for server, tool in pairs):
        return WRITE
    if any(ctx.catalog_tool(server, tool) is None for server, tool in pairs):
        return UNKNOWN
    return OTHER


def check_amend_recheck(definition: dict, ctx, where: str) -> list[Finding]:
    """Refuse ``amend_recheck_guard: false`` on a card when a step that depends (transitively)
    on it is a write whose guard does not contain the card's guard."""
    steps = [s for s in definition.get("steps") or [] if isinstance(s, dict)]
    targets: dict[str, list[tuple[str, str]]] = {}
    for step, server, tool in mcp_targets(definition):
        targets.setdefault(str(step.get("id")), []).append((server, tool))
    out: list[Finding] = []
    for card in steps:
        if (card.get(RECHECK_KEY) is not False or card.get("type") != "approval"
                or not card.get(EDITABLE_KEY) or not str(card.get("guard") or "").strip()):
            continue  # no opt-out, a malformed one (check_guards says so), or no guard to repeat
        card_id, card_guard = str(card.get("id")), str(card["guard"])
        if guard_conjuncts(card_guard) is None:
            continue  # an unparseable guard is refused by check_guards
        for step in steps:
            sid = str(step.get("id"))
            if card_id not in _ancestors(steps, sid) or implied_by(card_guard, step.get("guard")):
                continue
            klass = step_class(step, targets, ctx)
            if klass == OTHER:
                continue
            at = f"{where}.step[{card_id}]"
            repeat = (f"{RECHECK_KEY}: false on {card_id}, so step {sid} (below it) runs on the "
                      f"amended values with a guard that does not contain {card_id}'s guard")
            if klass == UNKNOWN:
                out.append(Finding("guard", at, f"{repeat}; its tool is not in the catalog, "
                                   "so whether it writes is not known — check it by hand",
                                   WARNING))
            elif str(step.get("guard") or "").strip() and guard_conjuncts(step["guard"]) is None:
                out.append(Finding("guard", at, f"{repeat} (a write); that guard does not "
                                   "parse, so containment is not known", WARNING))
            else:
                out.append(Finding("guard", at, f"{repeat}, and it is a write (L3+). Add the "
                                   f"card's guard to {sid}'s guard, or drop {RECHECK_KEY}"))
    return out
