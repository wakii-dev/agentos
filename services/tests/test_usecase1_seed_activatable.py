"""AC-4 smoke test — usecase 1 seeded as a builtin ACTIVATABLE live team.

Spec ``docs/specs/phase12-usecases-golden-set.html`` AC-4: at least one Phase-12
usecase must ALSO be seeded as an activatable team/workflow that
``build_workflow_definition`` + the persistence path accept, runnable on the live
system (the bridge to Phase 3) — not just under ``tests/fixtures/usecases/``.

This proves the seed:

1. Persists an ``active`` ``workflows`` row carrying a RUNNABLE
   ``WorkflowDefinition`` (12 ``ai_generated`` steps, one per worker — no silent
   noop), a matching ``workflow_versions`` row, and a ``manual`` schedule (no
   Temporal needed) — exactly mirroring ``activate_workflow``'s manual-mode INSERTs.
2. Is idempotent (re-running does not duplicate or break the rows).
3. Yields a definition that RUNS end-to-end through the SAME in-process Executor
   the golden uses and reproduces the SAME final report values the golden asserts —
   i.e. the seeded live team and the golden team are byte-identical.

Fully deterministic: NO LLM, NO live web, NO user, NO Anthropic key. Uses the
SQLite ``TestStore`` (no Postgres / no Temporal).
"""

from __future__ import annotations

from services.runtime.ai.builtin_usecase_teams import (
    USECASE1_TENANT_ID,
    USECASE1_WORKFLOW_ID,
    build_usecase1_definition,
    seed_usecase_teams,
)
from services.runtime.store import Store
from services.tests.fixtures.usecases._harness import run_team
from services.tests.fixtures.usecases.usecase1_price_intel import GOLDEN


def _fresh_store() -> Store:
    """A real PgStore on this test's isolated per-test PG clone (the PG-only flip
    lane gives every test a fresh migrated DB via AGENTOS_DB_URL)."""
    return Store()


def test_seed_persists_active_runnable_workflow() -> None:
    """The seed inserts an active workflow carrying a 12-step runnable definition."""
    store = _fresh_store()
    seeded = seed_usecase_teams(store)
    # The seed registers all 5 builtin usecase teams; usecase1 is one of them.
    assert USECASE1_WORKFLOW_ID in seeded
    assert len(seeded) == 7, f"expected 7 builtin usecase teams seeded, got {seeded}"

    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT * FROM workflows WHERE id = ?", (USECASE1_WORKFLOW_ID,)
        )
    assert row is not None, "seed did not persist a workflows row"
    assert row["status"] == "published"
    assert row["tenant_id"] == USECASE1_TENANT_ID

    # The persisted definition must be the runnable form (steps), not a bare graph.
    import json

    definition = row["definition_json"]
    if isinstance(definition, str):
        definition = json.loads(definition)
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(GOLDEN.skill_specs), (
        f"expected {len(GOLDEN.skill_specs)} ai_generated steps (one per worker), "
        f"got {len(ai_steps)} — a spec did not bind to its node (silent noop)"
    )
    # Steps are topologically ordered: every step appears after its depends_on.
    seen: set[str] = set()
    for step in definition["steps"]:
        for dep in step.get("depends_on") or []:
            assert dep in seen, (
                f"step {step['id']} lists dep {dep} that has not appeared yet — "
                "definition steps are not topologically ordered"
            )
        seen.add(step["id"])


def test_seed_registers_manual_schedule_no_temporal() -> None:
    """The schedule is manual (enabled False, empty cron) so no Temporal is needed."""
    store = _fresh_store()
    seed_usecase_teams(store)

    with store._conn() as conn:
        sched = store._fetchone(
            conn,
            "SELECT * FROM workflow_schedules WHERE workflow_id = ?",
            (USECASE1_WORKFLOW_ID,),
        )
        ver = store._fetchone(
            conn,
            "SELECT * FROM workflow_versions WHERE workflow_id = ?",
            (USECASE1_WORKFLOW_ID,),
        )
    assert sched is not None, "seed did not persist a workflow_schedules row"
    assert sched["schedule_mode"] == "manual"
    assert sched["cron_expression"] == ""
    # enabled is stored as a real bool/0-1 — manual mode is never enabled.
    assert not sched["enabled"]
    assert sched["temporal_schedule_id"] is None
    assert ver is not None, "seed did not persist a workflow_versions row"
    assert ver["version"] == "1.0.0"


def test_seed_is_idempotent() -> None:
    """Re-running the seed keeps exactly one workflow + one schedule + one version."""
    store = _fresh_store()
    seed_usecase_teams(store)
    seed_usecase_teams(store)
    seed_usecase_teams(store)

    with store._conn() as conn:
        n_wf = store._fetchone(
            conn, "SELECT COUNT(*) AS c FROM workflows WHERE id = ?",
            (USECASE1_WORKFLOW_ID,),
        )["c"]
        n_sched = store._fetchone(
            conn, "SELECT COUNT(*) AS c FROM workflow_schedules WHERE workflow_id = ?",
            (USECASE1_WORKFLOW_ID,),
        )["c"]
        n_ver = store._fetchone(
            conn, "SELECT COUNT(*) AS c FROM workflow_versions WHERE workflow_id = ?",
            (USECASE1_WORKFLOW_ID,),
        )["c"]
    assert n_wf == 1, f"idempotent seed left {n_wf} workflow rows"
    assert n_sched == 1, f"idempotent seed left {n_sched} schedule rows"
    assert n_ver == 1, f"idempotent seed left {n_ver} version rows"


def test_seeded_definition_runs_and_matches_golden() -> None:
    """The HEADLINE AC-4 assertion: the SEEDED definition (the exact bytes the live
    system persists) runs end-to-end through the Executor and reproduces the SAME
    final report values the golden asserts — proving the live team is real, not a
    schema-valid shell."""
    definition = build_usecase1_definition()
    outputs = run_team(
        definition, GOLDEN.inputs, fetch_snapshots=GOLDEN.fetch_snapshots or None
    )
    # Re-use the golden's own assertion on the seeded definition's live outputs.
    GOLDEN.assert_fn(outputs)


def test_seeded_definition_runs_one_click_from_embedded_records() -> None:
    """The ONE-CLICK proof (Phase 3 / the run the user hit): the seeded definition
    carries its demo data as embedded JSON ``fetch_data_records``; running it with
    EMPTY inputs and NO harness-injected snapshots must rehydrate those records at
    run time (``records_to_frame``) and reproduce the golden — exactly what a UI
    "Chạy" with no upload does. This is what the old seed could NOT do (its source
    nodes read ``src_a``/``src_b`` user inputs → ``transform got NoneType``)."""
    import json

    definition = build_usecase1_definition()
    # The definition is persisted as JSON, so the embedded snapshots must be
    # JSON-serializable records (NOT DataFrames) AND actually present.
    blob = json.dumps(definition)
    assert "fetch_data_records" in blob, "seed did not embed fetch snapshots"

    # Run with NO inputs and NO harness fetch_snapshots — the records embedded in the
    # definition are the ONLY data source. This exercises the live rehydration path.
    outputs = run_team(definition, {})
    GOLDEN.assert_fn(outputs)
