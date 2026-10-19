"""AC-4 one-click smoke test — usecase 5 as a builtin ACTIVATABLE live team.

Mirrors ``test_usecase1_seed_activatable``: proves the usecase-5 team compiles into
a runnable ``WorkflowDefinition`` that carries its demo data as embedded JSON
``fetch_data_records`` so a UI "Chạy" with NO upload runs it end-to-end and
reproduces the SAME final report values the golden asserts — i.e. the live one-click
team and the golden team are byte-identical.

The parent (``builtin_usecase_teams``) wires the central seed registry over all 5
usecases; here we build the usecase-5 definition the SAME way that seed does — via
the live ``build_workflow_definition`` + ``inject_fetch_snapshots`` — so this test
exercises the exact bytes the live system persists, without depending on the parent
having added usecase5 to its registry yet.

Fully deterministic: NO LLM, NO live web, NO user, NO Anthropic key.
"""

from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase5_team import (
    USECASE5_SKILL_SPECS,
    USECASE5_DOMAIN,
    USECASE5_FETCH_SNAPSHOTS,
    USECASE5_GRAPH,
    USECASE5_WORKFLOW_ID,
    USECASE5_WORKFLOW_NAME,
)
from services.runtime.ai.builtin_usecase_teams import inject_fetch_snapshots
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.tests.fixtures.usecases._harness import run_team
from services.tests.fixtures.usecases.usecase5_web_export import GOLDEN


def _build_usecase5_definition() -> dict:
    """Compile usecase 5 into a runnable definition with embedded fetch snapshots —
    the SAME two-step build (``build_workflow_definition`` then
    ``inject_fetch_snapshots``) the central seed uses, so the bytes here match the
    live persisted form."""
    definition = build_workflow_definition(
        USECASE5_GRAPH,
        USECASE5_SKILL_SPECS,
        workflow_id=USECASE5_WORKFLOW_ID,
        name=USECASE5_WORKFLOW_NAME,
        domain=USECASE5_DOMAIN,
    )
    return inject_fetch_snapshots(definition, USECASE5_FETCH_SNAPSHOTS)


def test_definition_has_one_ai_step_per_worker() -> None:
    """Every skill_spec must bind to an ``ai_generated`` step (no silent no-op)."""
    definition = _build_usecase5_definition()
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(USECASE5_SKILL_SPECS), (
        f"expected {len(USECASE5_SKILL_SPECS)} ai_generated steps (one per worker), "
        f"got {len(ai_steps)} — a spec did not bind to its node (silent noop)"
    )


def test_seeded_definition_runs_one_click_from_embedded_records() -> None:
    """The ONE-CLICK proof (Phase 3 / the run the user hits): the definition carries
    its demo data as embedded JSON ``fetch_data_records``; running it with EMPTY
    inputs and NO harness-injected snapshots must rehydrate those records at run time
    (``records_to_frame``) and reproduce the golden — exactly what a UI "Chạy" with
    no upload does."""
    definition = _build_usecase5_definition()
    # The definition is persisted as JSON, so the embedded snapshots must be
    # JSON-serializable records (NOT DataFrames) AND actually present.
    blob = json.dumps(definition)
    assert "fetch_data_records" in blob, "seed did not embed fetch snapshots"

    # Run with NO inputs and NO harness fetch_snapshots — the records embedded in the
    # definition are the ONLY data source. This exercises the live rehydration path.
    outputs = run_team(definition, {})
    GOLDEN.assert_fn(outputs)
