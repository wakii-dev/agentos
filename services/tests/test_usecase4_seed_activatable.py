"""AC-4 smoke test — usecase 4 seeded as a builtin ACTIVATABLE live team.

Spec ``docs/specs/phase12-usecases-golden-set.html`` AC-4: a Phase-12 usecase must
ALSO be runnable as an activatable team/workflow that ``build_workflow_definition``
+ the one-click rehydration path accept — not just under ``tests/fixtures/usecases/``.

This proves, for usecase 4, that the SEEDED definition (the exact bytes the live
system persists) runs end-to-end through the SAME in-process Executor the golden
uses and reproduces the SAME final audit values the golden asserts — i.e. the
seeded live team and the golden team are byte-identical, and a one-click run with
EMPTY inputs and NO harness-injected snapshots rehydrates the embedded records at
run time (``records_to_frame``) and reproduces the golden.

Fully deterministic: NO LLM, NO live web, NO user, NO Anthropic key. Uses the
SQLite ``TestStore`` via the harness (no Postgres / no Temporal).
"""

from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase4_team import (
    USECASE4_SKILL_SPECS,
    USECASE4_DOMAIN,
    USECASE4_FETCH_SNAPSHOTS,
    USECASE4_GRAPH,
    USECASE4_WORKFLOW_ID,
    USECASE4_WORKFLOW_NAME,
)
from services.runtime.ai.builtin_usecase_teams import inject_fetch_snapshots
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.tests.fixtures.usecases._harness import run_team
from services.tests.fixtures.usecases.usecase4_inventory_audit import GOLDEN


def _build_usecase4_definition() -> dict:
    """Compile the usecase-4 team into a runnable definition and embed the demo
    fetch snapshots — mirroring the central seed's ``build_usecase1_definition``."""
    definition = build_workflow_definition(
        USECASE4_GRAPH,
        USECASE4_SKILL_SPECS,
        workflow_id=USECASE4_WORKFLOW_ID,
        name=USECASE4_WORKFLOW_NAME,
        domain=USECASE4_DOMAIN,
    )
    return inject_fetch_snapshots(definition, USECASE4_FETCH_SNAPSHOTS)


def test_seeded_definition_binds_one_step_per_worker() -> None:
    """Every skill_spec binds to its graph node as an ``ai_generated`` step (no
    silent orphan / no-op)."""
    definition = _build_usecase4_definition()
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(USECASE4_SKILL_SPECS), (
        f"expected {len(USECASE4_SKILL_SPECS)} ai_generated steps (one per worker), "
        f"got {len(ai_steps)} — a spec did not bind to its node (silent noop)"
    )


def test_seeded_definition_runs_one_click_from_embedded_records() -> None:
    """The ONE-CLICK proof (Phase 3 / the run the user hit): the seeded definition
    carries its demo data as embedded JSON ``fetch_data_records``; running it with
    EMPTY inputs and NO harness-injected snapshots must rehydrate those records at
    run time (``records_to_frame``) and reproduce the golden — exactly what a UI
    "Chạy" with no upload does. This is what a user-input source could NOT do (its
    source nodes read ``src_a``/``src_b`` → ``transform got NoneType``)."""
    definition = _build_usecase4_definition()
    # The definition is persisted as JSON, so the embedded snapshots must be
    # JSON-serializable records (NOT DataFrames) AND actually present.
    blob = json.dumps(definition)
    assert "fetch_data_records" in blob, "seed did not embed fetch snapshots"

    # Run with NO inputs and NO harness fetch_snapshots — the records embedded in the
    # definition are the ONLY data source. This exercises the live rehydration path.
    outputs = run_team(definition, {})
    GOLDEN.assert_fn(outputs)
