"""Hand-authored golden requirement cases for the end-to-end fidelity suite.

Each :class:`GoldenCase` is a realistic, human-authored requirement that exercises
the capture->execute->verify->activate loop on the skill-fidelity architecture
(spec ``docs/specs/worker-fidelity-capture-execute-verify.html``). Cases come in two
flavours, both run through the SAME interpreter + acceptance machinery:

- ``analysis`` cases — a requirement ``analysis`` dict (as ``job_analyzer`` would
  emit, carrying ``detailed_operations[]``) fed through
  ``generate_skill_specs(analysis, mock=True)``. These prove CAPTURE: the
  deterministic assembler turns a requirement into a validated, executable spec.
- ``spec`` cases — a hand-authored ``skill_spec`` dict for shapes the single-input
  mock assembler cannot express yet (true two-source reconcile, detect with a
  threshold, rename+cast+derive pipeline, a declared output schema). These prove
  EXECUTE+VERIFY across the full 6-kind vocabulary.

Every case carries its own fixtures (``inputs``), the ``expected`` acceptance
outcomes, and an ``assert_output`` callable so the suite can assert the produced
table is *correct*, not merely structurally valid. A separate ``dirty_guard``
(where present) carries an input crafted to VIOLATE the contract so the suite can
prove a dirty input is NOT silently passed (the false-green the architecture
forbids).

All identifiers are English; Vietnamese appears only in mission/summary strings
(i18n-facing copy), matching the workspace rule.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import pandas as pd

from services.runtime.ai.spec_generator import compute_spec_hash
from services.runtime.operations import ReportArtifact


def _stamped(spec: dict) -> dict:
    """Stamp a hand-authored spec with its real deterministic content hash, so it
    is self-consistent (``code_hash == compute_spec_hash(spec)``) exactly like a
    generated spec — the suite verifies that invariant for every case."""
    spec["code_hash"] = compute_spec_hash(spec)
    return spec

# ── Types ────────────────────────────────────────────────────────────────────


@dataclass
class DirtyGuard:
    """An input engineered to violate the spec's contract.

    ``expect_status`` is the HONEST status the trial must return for this dirty
    input (``"fail"`` when an acceptance criterion is violated, ``"error"`` when
    the operation itself fail-closes). If a golden spec ever returns ``"pass"``
    here, that is a silent-green regression and the suite fails loudly.
    """

    inputs: dict[str, Any]
    expect_status: str  # "fail" | "error"
    reason: str = ""
    # Optional spec override: when the dirty condition is a DIFFERENT spec param
    # (e.g. reconcile on_mismatch=fail vs flag), the guard runs this spec instead
    # of the case's primary spec.
    spec_override: dict | None = None


@dataclass
class GoldenCase:
    case_id: str
    kind: str  # "analysis" | "spec"
    # CAPTURE source: exactly one of `analysis` (+ optional team_proposal) or `spec`.
    analysis: dict | None = None
    team_proposal: dict | None = None
    spec: dict | None = None
    # EXECUTE/VERIFY:
    inputs: dict[str, Any] = field(default_factory=dict)
    # For an ``analysis`` case whose synthesized fixtures would NOT be dirty enough
    # to make the contract load-bearing (the assembler emits an op the
    # sample-data generator does not seed dirt for — e.g. a transform-level dedupe
    # or a non-CANCELLED drop predicate), supply explicit dirty input frames keyed
    # by the (known) generated input name. ``None`` -> synthesize via
    # ``generate_spec_fixtures`` (default).
    analysis_inputs: dict[str, Any] | None = None
    # Expected acceptance outcomes per criterion id: True met / False violated /
    # None advisory. The trial status is derived (pass unless any value is False).
    expected_acceptance: dict[str, bool | None] = field(default_factory=dict)
    expected_status: str = "pass"
    # Asserts the produced primary output table is correct (value-level).
    assert_output: Callable[[Any], None] = lambda out: None
    # Graph node id used when building the activate-path workflow. Defaults to the
    # eventual skill_id (set lazily by the suite once the spec is known).
    node_id: str | None = None
    # A dirty input that MUST NOT silently pass.
    dirty_guard: DirtyGuard | None = None


# ── Output assertion helpers ─────────────────────────────────────────────────


def _frame(out: Any) -> pd.DataFrame:
    if isinstance(out, pd.DataFrame):
        return out
    frame = getattr(out, "frame", None)
    if isinstance(frame, pd.DataFrame):
        return frame
    raise AssertionError(f"expected a table-bearing output, got {type(out).__name__}")


__all__ = [
    "GoldenCase",
    "DirtyGuard",
    "ReportArtifact",
    "compute_spec_hash",
    "_stamped",
    "_frame",
]
