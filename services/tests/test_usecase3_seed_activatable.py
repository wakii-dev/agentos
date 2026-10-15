"""One-click smoke test — usecase 3 (FX reconciliation) as an activatable team.

Mirrors usecase-1's ``test_seeded_definition_runs_one_click_from_embedded_records``:
the seedable definition carries its demo data as embedded JSON ``fetch_data_records``
(both source feeds + the exposure table), so running it with EMPTY inputs and NO
harness-injected snapshots must rehydrate those records at run time
(``records_to_frame``) and reproduce the golden — exactly what a UI "Chạy" with no
upload does.

The definition is compiled with the SAME ``build_workflow_definition`` the live
activate path uses, then the embedded snapshots are injected via the SAME
``inject_fetch_snapshots`` the central seed (``builtin_usecase_teams``) uses — so the
bytes exercised here are byte-identical to what the live seed persists.

Fully deterministic: NO LLM, NO live web, NO user, NO Anthropic key.
"""

from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase3_team import (
    USECASE3_SKILL_SPECS,
    USECASE3_DOMAIN,
    USECASE3_FETCH_SNAPSHOTS,
    USECASE3_GRAPH,
    USECASE3_WORKFLOW_ID,
    USECASE3_WORKFLOW_NAME,
)
from services.runtime.ai.builtin_usecase_teams import inject_fetch_snapshots
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.tests.fixtures.usecases._harness import run_team
from services.tests.fixtures.usecases.usecase3_fx_reconciliation import GOLDEN


def _build_definition() -> dict:
    """Compile the usecase-3 team and embed the demo fetch snapshots — the EXACT
    bytes the central seed (``builtin_usecase_teams``) persists for this team."""
    definition = build_workflow_definition(
        USECASE3_GRAPH,
        USECASE3_SKILL_SPECS,
        workflow_id=USECASE3_WORKFLOW_ID,
        name=USECASE3_WORKFLOW_NAME,
        domain=USECASE3_DOMAIN,
    )
    return inject_fetch_snapshots(definition, USECASE3_FETCH_SNAPSHOTS)


def test_definition_binds_every_spec_to_an_ai_generated_step() -> None:
    """Every skill_spec must compile to an ``ai_generated`` step (no silent no-op)."""
    definition = _build_definition()
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(USECASE3_SKILL_SPECS), (
        f"expected {len(USECASE3_SKILL_SPECS)} ai_generated steps (one per worker), "
        f"got {len(ai_steps)} — a spec did not bind to its node (silent noop)"
    )


def test_seeded_definition_runs_one_click_from_embedded_records() -> None:
    """The ONE-CLICK proof: the seeded definition carries its demo data as embedded
    JSON ``fetch_data_records``; running it with EMPTY inputs and NO harness-injected
    snapshots must rehydrate those records at run time and reproduce the golden —
    exactly what a UI "Chạy" with no upload does."""
    definition = _build_definition()
    # The definition is persisted as JSON, so the embedded snapshots must be
    # JSON-serializable records (NOT DataFrames) AND actually present.
    blob = json.dumps(definition)
    assert "fetch_data_records" in blob, "seed did not embed fetch snapshots"

    # Run with NO inputs and NO harness fetch_snapshots — the records embedded in the
    # definition are the ONLY data source. This exercises the live rehydration path.
    outputs = run_team(definition, {})
    GOLDEN.assert_fn(outputs)
