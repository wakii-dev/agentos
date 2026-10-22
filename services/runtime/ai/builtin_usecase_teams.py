"""Builtin, activatable usecase teams — the AC-4 bridge from golden set to live.

AC-4 (spec ``docs/specs/phase12-usecases-golden-set.html``) requires at least one
Phase-12 usecase to ALSO be seeded as an activatable live team — a runnable
``WorkflowDefinition`` persisted into ``workflows`` / ``workflow_versions`` /
``workflow_schedules`` so it appears in ``/workflows`` and is triggerable via
``POST /runs`` on the live system (not just under ``tests/``).

This module is the build/seed BEHAVIOUR; the canonical team DATA (the
``(SKILL_SPECS, GRAPH)`` pair + constants) lives in the sibling
``builtin_usecase1_team`` module (split out purely to keep each file under the
500-LOC guardrail). Both are re-exported here so callers have one import surface.

Determinism contract: every skill is a hand-authored ``skill_spec``; ``fetch``
reads a fixture/recorded snapshot, never a live portal. NO LLM, NO RNG, NO
wall-clock. The seed persists through the injected ``store`` (PgStore) at boot.
"""

from __future__ import annotations

import logging
from uuid import uuid4

from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql

from .builtin_usecase1_team import (
    ANOMALY_RATIO,
    USD_TO_VND,
    USECASE1_SKILL_SPECS,
    USECASE1_DOMAIN,
    USECASE1_FETCH_SNAPSHOTS,
    USECASE1_GRAPH,
    USECASE1_OWNER_ROLE,
    USECASE1_TENANT_ID,
    USECASE1_WORKFLOW_ID,
    USECASE1_WORKFLOW_NAME,
)
from .builtin_usecase2_team import (
    USECASE2_SKILL_SPECS, USECASE2_DOMAIN, USECASE2_FETCH_SNAPSHOTS, USECASE2_GRAPH,
    USECASE2_OWNER_ROLE, USECASE2_TENANT_ID, USECASE2_WORKFLOW_ID, USECASE2_WORKFLOW_NAME,
)
from .builtin_usecase3_team import (
    USECASE3_SKILL_SPECS, USECASE3_DB_BULK_INSERT_RESULTS_STEP, USECASE3_DOMAIN, USECASE3_FETCH_SNAPSHOTS, USECASE3_GRAPH,
    USECASE3_OWNER_ROLE, USECASE3_TENANT_ID, USECASE3_WORKFLOW_ID, USECASE3_WORKFLOW_NAME,
)
from .builtin_usecase4_team import (
    USECASE4_SKILL_SPECS, USECASE4_DOMAIN, USECASE4_FETCH_SNAPSHOTS, USECASE4_GRAPH,
    USECASE4_OWNER_ROLE, USECASE4_TENANT_ID, USECASE4_WORKFLOW_ID, USECASE4_WORKFLOW_NAME,
)
from .builtin_usecase5_team import (
    USECASE5_SKILL_SPECS, USECASE5_DOMAIN, USECASE5_FETCH_SNAPSHOTS, USECASE5_GRAPH,
    USECASE5_OWNER_ROLE, USECASE5_TENANT_ID, USECASE5_WORKFLOW_ID, USECASE5_WORKFLOW_NAME,
)
from .builtin_usecase6_team import (
    USECASE6_SKILL_SPECS, USECASE6_DOMAIN, USECASE6_FETCH_SNAPSHOTS, USECASE6_GRAPH,
    USECASE6_OWNER_ROLE, USECASE6_TENANT_ID, USECASE6_WORKFLOW_ID, USECASE6_WORKFLOW_NAME,
)
from .builtin_usecase7_team import (
    USECASE7_SKILL_SPECS, USECASE7_DOMAIN, USECASE7_FETCH_SNAPSHOTS, USECASE7_GRAPH,
    USECASE7_OWNER_ROLE, USECASE7_TENANT_ID, USECASE7_WORKFLOW_ID, USECASE7_WORKFLOW_NAME,
)

logger = logging.getLogger("agentos.ai.builtin_usecase_teams")


def build_team_definition(
    graph: dict, skill_specs: list, *, workflow_id: str, name: str, domain: str,
    fetch_snapshots: dict, extra_steps: list | None = None,
) -> dict:
    """Compile a usecase team into a runnable ``WorkflowDefinition`` + embed its demo
    fetch snapshots (so a one-click run with empty inputs feeds every fetch op).

    Uses the SAME ``build_workflow_definition`` the live activate path uses, so the
    seeded definition is byte-identical to one produced by ``activate_workflow``;
    then ``inject_fetch_snapshots`` embeds the JSON records the golden also injects
    in-process. Optional ``extra_steps`` (e.g., db_insert audit steps) are appended
    after build. Pure (no I/O); raises ``ValueError`` on a structurally broken graph
    (never expected for these hand-authored, golden-verified teams).
    """
    from .spec_workflow import build_workflow_definition

    definition = build_workflow_definition(
        graph, skill_specs, workflow_id=workflow_id, name=name, domain=domain,
    )
    definition = inject_fetch_snapshots(definition, fetch_snapshots)
    if extra_steps:
        definition["steps"].extend(extra_steps)
    return definition


def build_usecase1_definition() -> dict:
    """Back-compat wrapper (the usecase-1 seed smoke test imports this by name)."""
    return build_team_definition(
        USECASE1_GRAPH, USECASE1_SKILL_SPECS, workflow_id=USECASE1_WORKFLOW_ID,
        name=USECASE1_WORKFLOW_NAME, domain=USECASE1_DOMAIN,
        fetch_snapshots=USECASE1_FETCH_SNAPSHOTS,
    )


def inject_fetch_snapshots(definition: dict, snapshots: dict) -> dict:
    """Embed JSON-records ``fetch`` snapshots into a compiled definition's steps so
    a one-click run (no upload) feeds its ``fetch`` ops deterministically.

    ``snapshots`` maps ``step_id`` (== graph node id) → ``{op_id: list[dict]}`` —
    JSON records, NOT DataFrames (a persisted definition is JSON). For each matching
    step we set ``config.fetch["fetch_data_records"]``. At run time the shared
    ``execute_skill_spec_step`` rehydrates these into the DataFrame the fetch op
    reads (``records_to_frame``) — the SAME construction the golden test uses — so
    the live one-click run and the in-process golden converge byte-for-byte.

    Mutates and returns ``definition`` (the seed builds it fresh per call). A
    snapshot whose ``step_id`` is absent from the definition raises (a mistyped
    binding would otherwise silently leave a fetch op data-less → ``FetchNotAvailable``
    at run time), so we fail loud at seed time instead of shipping a broken team.
    """
    steps_by_id = {s.get("id"): s for s in definition.get("steps", [])}
    for step_id, op_records in snapshots.items():
        step = steps_by_id.get(step_id)
        if step is None:
            raise ValueError(
                f"inject_fetch_snapshots: no step {step_id!r} in definition "
                f"(snapshot binding would be dropped)")
        cfg = dict(step.get("config") or {})
        fetch_cfg = dict(cfg.get("fetch") or {})
        fetch_cfg["fetch_data_records"] = {
            **(fetch_cfg.get("fetch_data_records") or {}), **op_records}
        cfg["fetch"] = fetch_cfg
        step["config"] = cfg
    return definition


# ── The registry of builtin activatable usecase teams (Phase-3) ──────────────
# One descriptor per usecase; the seed loops over this so adding a usecase is a
# one-line append. Every team is fptshop-owned, manual-schedule, fixture-embedded
# (one-click runnable). The (graph, skill_specs, fetch_snapshots) come from each
# team's runtime module (the single source of truth the golden test re-exports).
_USECASE_TEAMS = [
    {"workflow_id": USECASE1_WORKFLOW_ID, "name": USECASE1_WORKFLOW_NAME,
     "domain": USECASE1_DOMAIN, "owner_role": USECASE1_OWNER_ROLE,
     "tenant_id": USECASE1_TENANT_ID, "graph": USECASE1_GRAPH,
     "skill_specs": USECASE1_SKILL_SPECS, "fetch_snapshots": USECASE1_FETCH_SNAPSHOTS,
     "description": "AC-4 builtin: the Phase-12 retail price-intelligence golden team."},
    {"workflow_id": USECASE2_WORKFLOW_ID, "name": USECASE2_WORKFLOW_NAME,
     "domain": USECASE2_DOMAIN, "owner_role": USECASE2_OWNER_ROLE,
     "tenant_id": USECASE2_TENANT_ID, "graph": USECASE2_GRAPH,
     "skill_specs": USECASE2_SKILL_SPECS, "fetch_snapshots": USECASE2_FETCH_SNAPSHOTS,
     "description": "Phase-3 builtin: dataset quality-audit golden team."},
    {"workflow_id": USECASE3_WORKFLOW_ID, "name": USECASE3_WORKFLOW_NAME,
     "domain": USECASE3_DOMAIN, "owner_role": USECASE3_OWNER_ROLE,
     "tenant_id": USECASE3_TENANT_ID, "graph": USECASE3_GRAPH,
     "skill_specs": USECASE3_SKILL_SPECS, "fetch_snapshots": USECASE3_FETCH_SNAPSHOTS,
     "extra_steps": [USECASE3_DB_BULK_INSERT_RESULTS_STEP],
     "description": "Phase-3 builtin: FX-rate reconciliation golden team."},
    {"workflow_id": USECASE4_WORKFLOW_ID, "name": USECASE4_WORKFLOW_NAME,
     "domain": USECASE4_DOMAIN, "owner_role": USECASE4_OWNER_ROLE,
     "tenant_id": USECASE4_TENANT_ID, "graph": USECASE4_GRAPH,
     "skill_specs": USECASE4_SKILL_SPECS, "fetch_snapshots": USECASE4_FETCH_SNAPSHOTS,
     "description": "Phase-3 builtin: inventory/stock-audit golden team."},
    {"workflow_id": USECASE5_WORKFLOW_ID, "name": USECASE5_WORKFLOW_NAME,
     "domain": USECASE5_DOMAIN, "owner_role": USECASE5_OWNER_ROLE,
     "tenant_id": USECASE5_TENANT_ID, "graph": USECASE5_GRAPH,
     "skill_specs": USECASE5_SKILL_SPECS, "fetch_snapshots": USECASE5_FETCH_SNAPSHOTS,
     "description": "Phase-3 builtin: web-export competitor-watch golden team."},
    {"workflow_id": USECASE6_WORKFLOW_ID, "name": USECASE6_WORKFLOW_NAME,
     "domain": USECASE6_DOMAIN, "owner_role": USECASE6_OWNER_ROLE,
     "tenant_id": USECASE6_TENANT_ID, "graph": USECASE6_GRAPH,
     "skill_specs": USECASE6_SKILL_SPECS, "fetch_snapshots": USECASE6_FETCH_SNAPSHOTS,
     "description": "Browser-download demo: fetch via taught recording → clean → price → report."},
    {"workflow_id": USECASE7_WORKFLOW_ID, "name": USECASE7_WORKFLOW_NAME,
     "domain": USECASE7_DOMAIN, "owner_role": USECASE7_OWNER_ROLE,
     "tenant_id": USECASE7_TENANT_ID, "graph": USECASE7_GRAPH,
     "skill_specs": USECASE7_SKILL_SPECS, "fetch_snapshots": USECASE7_FETCH_SNAPSHOTS,
     "description": "LIVE API-fetch demo: source=api → real Frankfurter FX call → report."},
]


def _upsert_team(conn, store, team: dict, definition: dict, ts) -> None:
    """Upsert one team's workflow + version + schedule rows (idempotent).

    Mirrors ``activate_workflow``'s manual-mode INSERTs. ``enabled`` is bound as a
    real Python ``bool`` (the recurring int-into-Postgres-BOOLEAN gap), and
    ``definition_json`` / ``default_inputs`` go through ``store._json``.
    """
    wid = team["workflow_id"]
    cols = ("id, name, description, version, domain, owner_role, definition_json, "
            "status, created_by, created_at, updated_at, published_at, tenant_id")
    vals = (wid, team["name"], team["description"], "1.0.0", team["domain"],
            team["owner_role"], store._json(definition), ts, ts, ts, team["tenant_id"])
    store._exec(
        conn,
        f"INSERT INTO workflows ({cols}) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'published', 'seed', ?, ?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET "
        "definition_json = EXCLUDED.definition_json, name = EXCLUDED.name, "
        "domain = EXCLUDED.domain, owner_role = EXCLUDED.owner_role, "
        "status = 'published', tenant_id = EXCLUDED.tenant_id, "
        "updated_at = EXCLUDED.updated_at",
        vals,
    )

    # Fresh version + schedule rows each seed (deduped by clearing prior seed rows).
    store._exec(conn, "DELETE FROM workflow_versions WHERE workflow_id = ?", (wid,))
    # TD-1207: version + schedule inherit the workflow's tenant (never '').
    inherit = inherited_tenant_sql("workflows", "id")
    store._exec(
        conn,
        "INSERT INTO workflow_versions (id, workflow_id, version, definition_json, "
        f"published_by, published_at, tenant_id) VALUES (?, ?, ?, ?, ?, ?, {inherit})",
        (f"wfv_{uuid4().hex[:12]}", wid, "1.0.0", store._json(definition), "seed", ts,
         *inherited_tenant_params(None, wid)),
    )
    store._exec(conn, "DELETE FROM workflow_schedules WHERE workflow_id = ?", (wid,))
    store._exec(
        conn,
        "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, timezone, "
        "enabled, schedule_mode, default_inputs, created_by, created_at, tenant_id) "
        f"VALUES (?, ?, ?, ?, ?, 'manual', ?, ?, ?, {inherit})",
        (f"wfs_{uuid4().hex[:12]}", wid, "", "Asia/Ho_Chi_Minh",
         False,  # enabled — a real bool; manual mode never fires a schedule.
         store._json({"department_scope": [], "notify_on": []}), "seed", ts,
         *inherited_tenant_params(None, wid)),
    )


def seed_usecase_teams(store) -> list[str]:
    """Seed ALL builtin activatable usecase teams into the workflow tables (AC-4 +
    Phase-3): one ``active``/manual ``workflows`` row + version + schedule per team,
    each carrying a runnable fixture-embedded ``WorkflowDefinition`` (one-click via
    ``POST /runs`` with empty inputs). Idempotent: re-running re-syncs every
    ``definition_json`` so a spec/graph/data change ships on the next boot.

    Goes through the injected ``store`` (PgStore) at boot. Returns the seeded
    workflow ids. A team that compiles to a stepless definition is refused (a
    silent no-op workflow).
    """
    ts = store._now()
    seeded: list[str] = []
    with store._conn() as conn:
        for team in _USECASE_TEAMS:
            definition = build_team_definition(
                team["graph"], team["skill_specs"], workflow_id=team["workflow_id"],
                name=team["name"], domain=team["domain"],
                fetch_snapshots=team["fetch_snapshots"],
                extra_steps=team.get("extra_steps"),
            )
            if not definition.get("steps"):
                logger.error(
                    "seed_usecase_teams: %s compiled to a stepless definition — "
                    "skipping (would be a silent no-op workflow)", team["workflow_id"])
                continue
            _upsert_team(conn, store, team, definition, ts)
            seeded.append(team["workflow_id"])
            logger.info(
                "Seeded builtin usecase team %s (active, manual schedule, %d steps)",
                team["workflow_id"], len(definition["steps"]))
    return seeded


__all__ = [
    "USD_TO_VND",
    "ANOMALY_RATIO",
    "USECASE1_SKILL_SPECS",
    "USECASE1_GRAPH",
    "USECASE1_WORKFLOW_ID",
    "USECASE1_WORKFLOW_NAME",
    "USECASE1_DOMAIN",
    "USECASE1_TENANT_ID",
    "USECASE1_OWNER_ROLE",
    "build_usecase1_definition",
    "seed_usecase_teams",
]
