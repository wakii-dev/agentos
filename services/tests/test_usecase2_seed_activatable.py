"""One-click smoke test — usecase 2 (Dataset quality audit) as a seedable team.

Mirrors ``test_usecase1_seed_activatable.py``'s one-click proof: the usecase-2 team
compiles to a runnable ``WorkflowDefinition`` whose source ``fetch`` ops carry their
demo data as embedded JSON ``fetch_data_records``; running it with EMPTY inputs and
NO harness-injected snapshots must rehydrate those records at run time
(``records_to_frame``) and reproduce the golden — exactly what a UI "Chạy" with no
upload does.

The definition is built the SAME way the live seed builds it
(``build_workflow_definition`` + ``inject_fetch_snapshots``), so the bytes this test
runs are the bytes the live system persists and triggers. Fully deterministic: NO
LLM, NO live web, NO user, NO Anthropic key.
"""

from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase2_team import (
    USECASE2_SKILL_SPECS,
    USECASE2_DOMAIN,
    USECASE2_FETCH_SNAPSHOTS,
    USECASE2_GRAPH,
    USECASE2_WORKFLOW_ID,
    USECASE2_WORKFLOW_NAME,
)
from services.runtime.ai.builtin_usecase_teams import inject_fetch_snapshots
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.tests.fixtures.usecases._harness import run_team
from services.tests.fixtures.usecases.usecase2_quality_audit import GOLDEN


def _build_usecase2_definition() -> dict:
    """Compile the usecase-2 team into a runnable definition and embed its fetch
    snapshots — the SAME two steps the central seed wires for every usecase."""
    definition = build_workflow_definition(
        USECASE2_GRAPH,
        USECASE2_SKILL_SPECS,
        workflow_id=USECASE2_WORKFLOW_ID,
        name=USECASE2_WORKFLOW_NAME,
        domain=USECASE2_DOMAIN,
    )
    return inject_fetch_snapshots(definition, USECASE2_FETCH_SNAPSHOTS)


def test_seeded_definition_binds_every_worker_to_a_step() -> None:
    """Every skill_spec compiled to an ``ai_generated`` step (no silent no-op)."""
    definition = _build_usecase2_definition()
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(USECASE2_SKILL_SPECS), (
        f"expected {len(USECASE2_SKILL_SPECS)} ai_generated steps (one per worker), "
        f"got {len(ai_steps)} — a spec did not bind to its graph node (silent noop)"
    )


def test_seeded_definition_runs_one_click_from_embedded_records() -> None:
    """The ONE-CLICK proof (Phase 3 / the run the user hit): the seeded definition
    carries its demo data as embedded JSON ``fetch_data_records``; running it with
    EMPTY inputs and NO harness-injected snapshots must rehydrate those records at
    run time (``records_to_frame``) and reproduce the golden — exactly what a UI
    "Chạy" with no upload does. This is what a user-input source node could NOT do
    (its source node would read a missing ``raw_extract`` input → ``transform got
    NoneType``)."""
    definition = _build_usecase2_definition()
    # The definition is persisted as JSON, so the embedded snapshots must be
    # JSON-serializable records (NOT DataFrames) AND actually present.
    blob = json.dumps(definition)
    assert "fetch_data_records" in blob, "seed did not embed fetch snapshots"

    # Run with NO inputs and NO harness fetch_snapshots — the records embedded in the
    # definition are the ONLY data source. This exercises the live rehydration path.
    outputs = run_team(definition, {})
    GOLDEN.assert_fn(outputs)
