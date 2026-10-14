"""R-09 (teams-unified-flow Lane F2) — REGISTRY-DRIVEN barrier classification PIN.

A "barrier" is a step that MUST run one-at-a-time under the parallel frontier
scheduler because it gates the steps depending on it (a governance gate or human
approval can BLOCK/terminate the run; a parallel batch ignores that signal). The
frontier's ``_is_barrier`` predicate (``workflow._run_frontier``) keys off the
module-level registry ``workflow.BARRIER_STEP_TYPES`` instead of an inline literal,
and ``spec_workflow`` mirrors it for the activate-time barrier-edge coherence check.

This pin test makes a new gate/approval-class step type that is NOT registered as a
barrier go RED — the failure mode is silent (a new gate would lose its serialization
under the frontier and run un-gated), so it must be caught mechanically.

Contract under test:
  1. The runtime registry and the activate-time mirror are IDENTICAL.
  2. Every barrier type is a real EXECUTABLE step type.
  3. Every gate/approval DESIGNER kind in ``step_vocab`` routes (via the canonical
     ``map_designer_kind``) to a type that IS in the barrier registry — so adding a
     new gate/approval designer kind whose executable type is not a barrier fails.
  4. The barrier-type set is exactly the gate/approval executable types (no data
     step type accidentally promoted to a barrier, which would needlessly serialize).
"""
from __future__ import annotations

from services.runtime.ai.spec_workflow import BARRIER_STEP_TYPES as SPEC_WORKFLOW_BARRIERS
from services.runtime.specs import step_vocab
from services.runtime.workflow import BARRIER_STEP_TYPES as RUNTIME_BARRIERS


def test_runtime_and_activate_barrier_registries_are_identical():
    # The frontier scheduler (runtime) and the activate-time coherence check
    # (spec_workflow) MUST agree on what a barrier is — a divergence would let a graph
    # pass the activate gate yet run un-serialized, or vice-versa.
    assert RUNTIME_BARRIERS == SPEC_WORKFLOW_BARRIERS, (
        f"barrier registries diverged: runtime={sorted(RUNTIME_BARRIERS)} "
        f"vs activate={sorted(SPEC_WORKFLOW_BARRIERS)}"
    )


def test_every_barrier_type_is_an_executable_step_type():
    for t in RUNTIME_BARRIERS:
        assert t in step_vocab.EXECUTABLE_STEP_TYPES, (
            f"barrier type {t!r} is not in EXECUTABLE_STEP_TYPES — the engines never "
            f"dispatch it, so it can never appear as a step"
        )


def test_every_gate_and_approval_designer_kind_routes_to_a_barrier():
    # THE pin: every gate/approval designer kind, with or without an incidental spec,
    # must compile to a barrier executable type. A new gate-type added to step_vocab
    # but NOT reflected in BARRIER_STEP_TYPES makes this go RED.
    gate_approval_kinds = set(step_vocab._GATE_KINDS) | set(step_vocab._APPROVAL_KINDS)
    assert gate_approval_kinds, "expected at least one gate/approval designer kind"
    for kind in gate_approval_kinds:
        for has_spec in (True, False):
            executable = step_vocab.map_designer_kind(kind, has_spec=has_spec)
            assert executable in RUNTIME_BARRIERS, (
                f"designer kind {kind!r} (has_spec={has_spec}) routes to executable "
                f"type {executable!r} which is NOT a registered barrier — it would run "
                f"un-serialized under the parallel frontier. Add it to "
                f"workflow.BARRIER_STEP_TYPES (and the spec_workflow mirror)."
            )


def test_barrier_set_is_exactly_the_gate_and_approval_executable_types():
    # The barrier set must equal the executable types that gate/approval designer
    # kinds map to — no MORE (a data type wrongly serialized) and no LESS (a gate
    # type that slips through). This binds the registry to the canonical routing.
    expected = {
        step_vocab.map_designer_kind(k, has_spec=True)
        for k in (set(step_vocab._GATE_KINDS) | set(step_vocab._APPROVAL_KINDS))
    }
    assert RUNTIME_BARRIERS == frozenset(expected), (
        f"barrier registry {sorted(RUNTIME_BARRIERS)} != gate/approval executable "
        f"types {sorted(expected)}"
    )


def test_data_step_types_are_not_barriers():
    # A spec-backed data kind (fetch/transform/…) must NEVER be a barrier — that would
    # needlessly serialize every data step and defeat intra-run parallelism.
    for kind in step_vocab._SPEC_BACKED_KINDS:
        executable = step_vocab.map_designer_kind(kind, has_spec=True)
        assert executable not in RUNTIME_BARRIERS, (
            f"data kind {kind!r} → {executable!r} is wrongly classified as a barrier"
        )
