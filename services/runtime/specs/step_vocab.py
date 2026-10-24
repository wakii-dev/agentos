"""Canonical DSL vocabulary — the TOTAL map from a designer/builder step *kind*
to the runnable *executable step type* the engines dispatch on (MR-N / P2-2).

Two distinct vocabularies meet here:

  * **Designer kinds** — the palette of node kinds the Workflow Builder + the
    LLM team-composer emit on a graph node (``node.type`` or ``node.data.stepType``).
    The closed set is ``builder_dsl.STEP_KINDS`` (read from
    ``templates/_schema/workflow-dsl.v1.json``), PLUS the two governance/approval
    designer kinds the builder uses that are NOT in that data-flow enum
    (``governance_gate`` / ``human``) and the always-routable ``noop``.

  * **Executable step types** — the closed set the two execution engines (the
    in-process Executor and the Temporal ``RunWorkflow`` body) branch on:
    ``EXECUTABLE_STEP_TYPES`` below. EVERY designer kind MUST map onto exactly one
    of these, deterministically, at ACTIVATE time — never at runtime.

The mapping is a SAFETY contract: a designer node that is a GATE or an APPROVAL
must NEVER be misrouted to ``ai_generated`` (which would run an interpreter spec
and SKIP the policy / human-in-the-loop enforcement). ``map_designer_kind`` is a
TOTAL function over every ``STEP_KINDS`` member plus the extra designer kinds —
an unknown kind falls back to the spec-presence default (``ai_generated`` when a
node carries a generated ``skill_spec``, else ``noop``), so the function never
raises and an unrecognised future kind degrades to "runs the spec or no-ops",
never to a silently-skipped gate.

This runs purely at activate-time (``build_workflow_definition``); it adds NO
runtime behaviour and is NOT in any deterministic workflow body, so it needs no
``workflow.patched`` gate.
"""

from __future__ import annotations

# The closed set of executable step *types* the engines dispatch on. Both the
# in-process Executor and the Temporal ``RunWorkflow`` body branch on exactly
# these — ``build_workflow_definition`` must emit ONLY members of this set.
EXECUTABLE_STEP_TYPES: frozenset[str] = frozenset(
    {"ai_generated", "governance_gate", "approval", "noop", "activity", "handoff"}
)
# ``handoff`` (ADR-0093, Proposed — B signs): start a published workflow of the same
# tenant as a detached child run (``activities/handoff.py``). Never produced by
# ``map_designer_kind``; compiled from an ``action`` skill's ``workflow_call`` op
# (``activities/handoff_compile.py``) or authored as pack data.

# Designer kinds that carry an executable skill_spec → run through the interpreter
# (the ``ai_generated`` branch) when a spec is present, else they are honest noops.
# ``notify`` is NOT here: it performs I/O (it sends), so it is an activity-backed kind
# registered in ``ai.activity_graph.ACTIVITY_BY_SKILL_TYPE`` (→ ``notify_send``) and
# compiles to an ``activity`` step with or without a spec (spec
# teach-recorded-workflow-e2e D-12; closes TD-0662, where a spec-less notify — the
# composer's ``notify_0`` — compiled to ``noop`` and nothing was ever sent).
_SPEC_BACKED_KINDS: frozenset[str] = frozenset(
    {
        "fetch",
        "transform",
        "reconcile",
        "mapping",
        "detect",
        "report",
        "narrative",
        "action",
        "sentinel",
        "evaluator",
    }
)

# Designer kinds that are human-in-the-loop approvals → the ``approval`` branch.
_APPROVAL_KINDS: frozenset[str] = frozenset({"approval", "human"})

# Designer kinds that are policy gates → the ``governance_gate`` branch.
_GATE_KINDS: frozenset[str] = frozenset({"rules", "governance_gate"})


def map_designer_kind(kind: str | None, *, has_spec: bool) -> str:
    """Map a designer/builder node ``kind`` to its executable step type.

    TOTAL over every ``builder_dsl.STEP_KINDS`` member plus the extra designer
    kinds (``governance_gate`` / ``human`` / ``noop``). Returns a member of
    ``EXECUTABLE_STEP_TYPES``.

    Routing rules (SAFETY-ordered — a gate/approval is classified BEFORE the
    spec-presence default so a gate node carrying an incidental spec can NEVER be
    misrouted to ``ai_generated`` and skip enforcement):

      * activity-backed kinds (``dataset_source`` / ``dataset_sink`` / ``notify`` —
        ``activity_graph.ACTIVITY_BY_SKILL_TYPE``)     → ``activity`` (spec or not)
      * gate kinds (``rules`` / ``governance_gate``)      → ``governance_gate``
      * approval kinds (``approval`` / ``human``)         → ``approval``
      * spec-backed data kinds (fetch/transform/…)        → ``ai_generated`` when
                                                            ``has_spec`` else ``noop``
      * explicit ``noop``                                 → ``noop``
      * anything else (unknown future kind)               → spec-presence default
                                                            (``ai_generated`` if
                                                            ``has_spec`` else ``noop``)
    """
    k = (kind or "").strip()
    from services.runtime.ai.activity_graph import ACTIVITY_BY_SKILL_TYPE
    if k in ACTIVITY_BY_SKILL_TYPE:
        return "activity"
    # SAFETY first: a gate/approval designer kind is routed by KIND, never by
    # spec-presence — so it always carries its policy/role/guard semantics.
    if k in _GATE_KINDS:
        return "governance_gate"
    if k in _APPROVAL_KINDS:
        return "approval"
    if k in _SPEC_BACKED_KINDS:
        return "ai_generated" if has_spec else "noop"
    if k == "noop":
        return "noop"
    # Unknown / untyped future kind: degrade to the spec-presence default — run
    # the spec if one exists, else an honest noop. NEVER a silently-skipped gate.
    return "ai_generated" if has_spec else "noop"


__all__ = ["EXECUTABLE_STEP_TYPES", "map_designer_kind"]
