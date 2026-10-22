"""R-3 (AC-3.1): /runs/:id/skill-work emits the FULL planned graph + live status.

The run-page orchestration diagram must show every PLANNED node of the workflow
definition from the moment the run exists — not only nodes that already have an
``worker_invocation`` — and each node must transition pending → running →
succeeded/failed live as the run executes.

Contract (services/api/routes_runs_reports.py::get_run_skill_work):
  * nodes = UNION of every planned definition node (status=pending by default)
    overlaid with any matching worker_invocation status (matched by node id ==
    task_id, by the bound skill_spec id, or by slug(node id) == worker_id);
  * edges come from the definition's depends_on graph;
  * backward-compat: an unresolvable definition falls back to the legacy
    invocation-derived nodes (no regression).
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

# Repo root: services/tests/<this file> → parents[2].
_REPO_ROOT = Path(__file__).resolve().parents[2]
_V2_TEMPLATE = _REPO_ROOT / "templates" / "finance.tax_reconciliation.v2.json"


def _seed_workflow(store, wf_id: str, definition: dict, *, tenant_id: str) -> None:
    ts = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, published_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, definition.get("name", "WF"), "", "1.0.0", "", "finance.tax_lead", store._json(definition), "published", "finance.lead", ts, ts, ts, tenant_id),
        )


def _seed_invocation(store, run_id, *, worker_id, task_id, status, display_name=""):
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))
        store._exec(
            c,
            "INSERT INTO worker_invocations "
            "(invocation_id, worker_id, run_id, task_id, attempt, status, "
            "display_name_at_decision, started_at, finished_at) "
            "VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)",
            (f"inv_{task_id}", worker_id, run_id, task_id, status, display_name,
             store._now(), store._now() if status == "succeeded" else None),
        )


@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    store = pg_store
    token = make_dev_token("finance.lead")  # chain=fptshop
    headers = {"Authorization": f"Bearer {token}"}
    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app), headers, store


def _create_run(store, wf_id, *, chain="fptshop"):
    return store.create_run(
        workflow_id=wf_id, workflow_version="1.0.0",
        inputs={"chain": chain}, workspace="/tmp/x", initiator="finance.lead",
    )


# ── AC-3.1: full planned graph + per-node live status ───────────────────────


def test_planned_graph_shows_pending_node_with_only_one_invocation(client):
    """Definition a->b, only `a` has a (succeeded) invocation → nodes
    [a:succeeded, b:pending] + edge a->b. `b` appears as pending though it has
    no invocation yet — the core feature ask."""
    cl, headers, store = client
    wf_id = "wf_planned_ab"
    definition = {
        "id": wf_id, "name": "A then B", "version": "1.0.0",
        "steps": [
            {"id": "a", "type": "action", "title": "Step A", "capability": "fetch.cqt"},
            {"id": "b", "type": "transform", "title": "Step B",
             "capability": "transform.bi", "depends_on": ["a"]},
        ],
    }
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)
    _seed_invocation(store, run_id, worker_id="automation_cqt_browser",
                     task_id="a", status="succeeded", display_name="An Quang")

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    by_id = {n["task_id"]: n for n in body["nodes"]}
    assert set(by_id) == {"a", "b"}, "both planned nodes must be present"
    assert by_id["a"]["status"] == "succeeded"
    assert by_id["b"]["status"] == "pending", "planned-but-not-yet-run node is pending"
    # `b` carries its planned label + capability even with no invocation.
    assert by_id["b"]["display_name"] == "Step B"
    assert by_id["b"]["capability"] == "transform.bi"
    assert by_id["b"]["depends_on"] == ["a"]

    # Edge a->b from the definition's depends_on graph.
    assert {"from": "a", "to": "b", "type": "control"} in body["edges"]


def test_planned_graph_all_pending_before_any_invocation(client):
    """Before ANY invocation exists, the diagram already shows the full planned
    graph with every node pending (the skeleton-from-definition requirement)."""
    cl, headers, store = client
    wf_id = "wf_planned_skeleton"
    definition = {
        "id": wf_id, "name": "Skeleton", "version": "1.0.0",
        "steps": [
            {"id": "fetch", "type": "action", "title": "Fetch"},
            {"id": "map", "type": "transform", "title": "Map", "depends_on": ["fetch"]},
            {"id": "report", "type": "report", "title": "Report", "depends_on": ["map"]},
        ],
    }
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)  # no invocations seeded

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert {n["task_id"] for n in body["nodes"]} == {"fetch", "map", "report"}
    assert all(n["status"] == "pending" for n in body["nodes"])
    assert {"from": "fetch", "to": "map", "type": "control"} in body["edges"]
    assert {"from": "map", "to": "report", "type": "control"} in body["edges"]


def test_planned_graph_slug_tolerant_match_for_team_built_node(client):
    """Team-built flow: graph node id is hyphenated (`worker-01`) but the executor
    records the invocation under the slugged spec id (`worker_01`). The node must
    still light up via the slug-tolerant match."""
    cl, headers, store = client
    wf_id = "wf_team_slug"
    definition = {
        "id": wf_id, "name": "Team flow", "version": "1.0.0",
        "steps": [
            {"id": "worker-01", "type": "ai_generated", "title": "An Khoa",
             "config": {"skill_spec": {"skill_id": "worker_01"}}},
        ],
        "nodes": [{"id": "worker-01", "type": "fetch", "data": {"label": "An Khoa"}}],
        "edges": [],
    }
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)
    # Invocation recorded under the slugged spec id + task_id=node id.
    _seed_invocation(store, run_id, worker_id="worker_01", task_id="worker-01",
                     status="running", display_name="An Khoa")

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_id = {n["task_id"]: n for n in body["nodes"]}
    assert "worker-01" in by_id
    assert by_id["worker-01"]["status"] == "running"
    assert by_id["worker-01"]["display_name"] == "An Khoa"


def test_planned_graph_bare_graph_definition_no_steps(client):
    """A definition with NO compiled steps but a preserved node/edge graph still
    renders the planned graph (fallback path inside the definition builder)."""
    cl, headers, store = client
    wf_id = "wf_bare_graph"
    definition = {
        "id": wf_id, "name": "Bare graph",
        "nodes": [
            {"id": "n1", "type": "fetch", "data": {"label": "Node 1"}},
            {"id": "n2", "type": "transform", "data": {"label": "Node 2"}},
        ],
        "edges": [{"source": "n1", "target": "n2"}],
    }
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_id = {n["task_id"]: n for n in body["nodes"]}
    assert set(by_id) == {"n1", "n2"}
    assert by_id["n1"]["display_name"] == "Node 1"
    assert by_id["n2"]["status"] == "pending"
    assert {"from": "n1", "to": "n2", "type": "control"} in body["edges"]


# ── Backward-compat: no resolvable definition → invocation-derived nodes ─────


def test_no_resolvable_definition_falls_back_to_invocation_nodes(client):
    """No workflows row for the run's workflow_id → the endpoint falls back to
    the legacy invocation-derived nodes (no regression)."""
    cl, headers, store = client
    wf_id = "wf_not_in_table"
    # PG enforces runs.workflow_id → workflows(id), so the row must exist; seed it
    # with an EMPTY step list so the planned-graph lookup still resolves to no nodes
    # and the endpoint falls back to invocation-derived nodes (the behaviour under test).
    _seed_workflow(store, wf_id, {"id": wf_id, "name": "No steps", "version": "1.0.0",
                                  "steps": []}, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)
    _seed_invocation(store, run_id, worker_id="automation_cqt_browser",
                     task_id="t1", status="succeeded", display_name="An Quang")
    _seed_invocation(store, run_id, worker_id="transform_cqt_v1",
                     task_id="t2", status="running", display_name="An Thu")

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_task = {n["task_id"]: n for n in body["nodes"]}
    # Exactly the two invocation-derived nodes — nothing planned to add.
    assert set(by_task) == {"t1", "t2"}
    assert by_task["t1"]["status"] == "succeeded"
    assert by_task["t2"]["status"] == "running"


def test_definition_in_other_tenant_not_leaked(client):
    """The definition lookup is scoped to the RUN's chain. A workflow id that
    exists only under a DIFFERENT tenant must not be resolved for this run — the
    endpoint falls back to invocation-derived nodes (no cross-tenant read)."""
    cl, headers, store = client
    wf_id = "wf_other_tenant"
    definition = {
        "id": wf_id, "name": "Other tenant flow", "version": "1.0.0",
        "steps": [{"id": "secret_step", "type": "action", "title": "Secret"}],
    }
    # Workflow row belongs to long_chau; the run belongs to fptshop.
    _seed_workflow(store, wf_id, definition, tenant_id="long_chau")
    run_id = _create_run(store, wf_id, chain="fptshop")
    _seed_invocation(store, run_id, worker_id="automation_cqt_browser",
                     task_id="t1", status="succeeded", display_name="An Quang")

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    task_ids = {n["task_id"] for n in body["nodes"]}
    assert "secret_step" not in task_ids, "must not resolve another tenant's definition"
    assert task_ids == {"t1"}, "falls back to this run's invocation-derived node only"


# ── Real flagship template: the actual workflow the user reported ────────────


def test_flagship_v2_template_full_planned_graph_and_edges(client):
    """Loads the REAL templates/finance.tax_reconciliation.v2.json, creates a run
    with NO invocations, and asserts /runs/:id/skill-work emits all 11 planned
    nodes + the correct depends_on edge set (the fan-in to resolve_inputs).

    This is the one interaction the synthetic-definition tests never exercised:
    the curated PHASES_BY_WORKFLOW (keyed by display worker ids) vs the
    definition-derived planned nodes (keyed by step id, empty worker_id). It
    proves AC-3.1 on the flagship template the user actually reported, not just
    on synthetic fixtures."""
    cl, headers, store = client
    wf_id = "finance.tax_reconciliation.v2"
    definition = json.loads(_V2_TEMPLATE.read_text(encoding="utf-8"))
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)  # no invocations: pure planned skeleton

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # All 11 planned steps render from the moment the run exists.
    expected = {
        "fetch_cqt_sources", "fetch_einvoice_sources", "fetch_bi_source",
        "resolve_inputs", "transform_cqt", "transform_bi", "detect",
        "reconcile", "report", "governance_gate_resubmit", "resubmit_approval",
    }
    by_id = {n["task_id"]: n for n in body["nodes"]}
    assert set(by_id) == expected, "every planned node of the flagship template must be present"
    assert all(n["status"] == "pending" for n in body["nodes"]), "no invocation yet → all pending"

    # depends_on graph edges: the fan-in to resolve_inputs from the 3 fetch
    # steps, plus the downstream chain. Edges carry type=control.
    control = {(e["from"], e["to"]) for e in body["edges"] if e["type"] == "control"}
    for src in ("fetch_cqt_sources", "fetch_einvoice_sources", "fetch_bi_source"):
        assert (src, "resolve_inputs") in control, f"fan-in edge {src}->resolve_inputs missing"
    assert ("resolve_inputs", "transform_cqt") in control
    assert ("resolve_inputs", "transform_bi") in control
    assert ("transform_cqt", "detect") in control
    assert ("transform_bi", "detect") in control
    assert ("detect", "reconcile") in control
    assert ("reconcile", "report") in control
    assert ("report", "governance_gate_resubmit") in control
    assert ("governance_gate_resubmit", "resubmit_approval") in control
    # No spurious linear next-step chain across parallel branches (the
    # definition-derived path uses _build_handoff_only_edges, not _build_edges).
    assert ("fetch_cqt_sources", "fetch_einvoice_sources") not in control


def test_flagship_v2_phases_not_misgrouped_for_planned_nodes(client):
    """The curated PHASES_BY_WORKFLOW is keyed by display worker ids, but the
    planned nodes carry step-id task_ids with empty worker_id. Rather than dump
    every pending node into phase p1 (the mis-grouped sidebar), _build_phases
    returns the single honest "all" phase whose worker_ids span the nodes, so the
    FE sidebar buckets all 11 nodes into one band (matching the synthetic
    fixtures' assumption). The canvas still renders the full graph regardless."""
    cl, headers, store = client
    wf_id = "finance.tax_reconciliation.v2"
    definition = json.loads(_V2_TEMPLATE.read_text(encoding="utf-8"))
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)
    # One invocation landed (partial progress) — the still-pending nodes must
    # NOT be mis-grouped into p1 either.
    _seed_invocation(store, run_id, worker_id="transform_cqt_v1",
                     task_id="transform_cqt", status="succeeded", display_name="An Thu")

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    phases = body["phases"]
    assert [p["id"] for p in phases] == ["all"], (
        "definition-derived planned graph must use the single honest 'all' phase, "
        "not the worker-id-keyed PHASES_BY_WORKFLOW (which would mis-group pending nodes)"
    )

    # FE bucketing simulation: every node lands in a phase (none dropped). The
    # single 'all' phase is phases[0], so even empty-worker_id nodes bucket there.
    phase_ids = {p["id"] for p in phases}
    phase_by_worker = {aid: p["id"] for p in phases for aid in p["worker_ids"]}
    bucketed = 0
    for n in body["nodes"]:
        pid = phase_by_worker.get(n["worker_id"], phases[0]["id"])
        assert pid in phase_ids
        bucketed += 1
    assert bucketed == len(body["nodes"]) == 11, "all 11 nodes bucket, none dropped"


def test_node_status_falls_back_to_run_steps_when_invocations_absent():
    """Live-surfaced bug: an ``ai_generated`` run whose ``worker_invocations`` rows
    were rejected by the ``worker_invocations.worker_id`` FK (node-id is not a
    registered worker) must STILL show each node's REAL status, taken from the
    authoritative ``run_steps`` lifecycle — never a phantom ``pending`` on a run that
    actually executed (which made a SUCCEEDED run look failed in the diagram)."""
    from services.api._runs_helpers import _build_nodes_from_definition

    definition = {
        "steps": [
            {"id": "ingest_a", "type": "ai_generated"},
            {"id": "report", "type": "ai_generated", "depends_on": ["ingest_a"]},
        ]
    }
    step_rows = [
        {"step_id": "ingest_a", "step_type": "ai_generated", "status": "succeeded",
         "started_at": "2026-06-10 02:50:01", "finished_at": "2026-06-10 02:50:02",
         "outputs_json": {"rows": [{"id": 1}, {"id": 2}, {"id": 3}], "total": 3}},
        {"step_id": "report", "step_type": "ai_generated", "status": "succeeded",
         "started_at": "2026-06-10 02:50:02", "finished_at": "2026-06-10 02:50:03",
         # JSON string form (mirrors the SQLite TEXT / raw-cursor read path).
         "outputs_json": json.dumps({"report": {"name": "tax.xlsx"}})},
    ]

    # With run_steps overlaid → real status (no worker_invocations needed).
    nodes, _order, _by_worker, _edges = _build_nodes_from_definition(
        definition, [], {}, {}, step_rows=step_rows)
    by_id = {n["task_id"]: n for n in nodes}
    assert by_id["ingest_a"]["status"] == "succeeded"
    assert by_id["report"]["status"] == "succeeded"
    assert by_id["ingest_a"]["started_at"] == "2026-06-10 02:50:01"
    assert by_id["ingest_a"]["duration_ms"] is not None

    # OUTPUT fallback: with no invocation overlay, the node still surfaces the
    # REAL per-step output from run_steps.outputs_json — a non-empty human summary
    # plus a WorkerRef-shaped output_ref — so WorkerDetailPanel shows the result
    # instead of "Chưa có kết quả". (Covers both dict and JSON-string payloads.)
    assert by_id["ingest_a"]["summary"], "node must derive a summary from run_steps output"
    assert "rows: 3 dòng" in by_id["ingest_a"]["summary"]
    out_ref = by_id["ingest_a"]["output_ref"]
    assert out_ref and out_ref["type"] == "payload"
    assert "id" in out_ref["ref"], "output_ref must carry the compact step output payload"
    # JSON-string outputs_json (the SQLite/raw-cursor shape) is parsed too.
    assert by_id["report"]["output_ref"], "string outputs_json must also yield an output_ref"
    assert "tax.xlsx" in by_id["report"]["output_ref"]["ref"]

    # Without run_steps (and no invocations) the same nodes would be stuck pending —
    # proving the run_steps overlay is what fixes the phantom-pending diagram.
    nodes2 = _build_nodes_from_definition(definition, [], {}, {})[0]
    assert {n["task_id"]: n["status"] for n in nodes2} == {
        "ingest_a": "pending", "report": "pending"}


def test_node_skill_type_comes_from_skill_spec_not_ai_generated():
    """Run-DAG colouring needs the real skill_type (fetch/transform/…), not the
    compiled step type 'ai_generated'. A team step types as ai_generated but carries
    its skill_type in config.skill_spec.skill_type — the node 'kind' must surface THAT
    so the diagram colours by skill_type like teams/new (else every node is one colour)."""
    from services.api._runs_helpers import _build_nodes_from_definition

    definition = {
        "steps": [
            {"id": "ingest_a", "type": "ai_generated",
             "config": {"skill_spec": {"skill_id": "ingest_a", "skill_type": "fetch"}}},
            {"id": "recon", "type": "ai_generated", "depends_on": ["ingest_a"],
             "config": {"skill_spec": {"skill_id": "recon", "skill_type": "reconcile"}}},
        ]
    }
    nodes, _o, _b, _e = _build_nodes_from_definition(definition, [], {}, {})
    kinds = {n["task_id"]: n["kind"] for n in nodes}
    assert kinds == {"ingest_a": "fetch", "recon": "reconcile"}, kinds


def test_node_mission_and_op_count_from_skill_spec():
    """Run node must convey the worker's MISSION (its one-line job, feedback V2) +
    how many ops it will run ('N bước'). A team-built step carries both in
    config.skill_spec (mission + operations); the node dict surfaces them. A step
    WITHOUT a spec mission falls back to the graph node's ``data.desc``."""
    from services.api._runs_helpers import _build_nodes_from_definition

    definition = {
        "steps": [
            {"id": "ingest_a", "type": "ai_generated",
             "config": {"skill_spec": {
                 "skill_id": "ingest_a", "skill_type": "fetch",
                 "mission": "Tải tờ khai CQT từ cổng thuế",
                 "operations": [{"id": "op0", "kind": "fetch"}]}}},
            {"id": "recon", "type": "ai_generated", "depends_on": ["ingest_a"],
             "config": {"skill_spec": {
                 "skill_id": "recon", "skill_type": "reconcile",
                 "mission": "Đối soát doanh thu BI với tờ khai CQT",
                 "operations": [{"id": "op0", "kind": "join"},
                                {"id": "op1", "kind": "derive_column"},
                                {"id": "op2", "kind": "reconcile"}]}}},
            # No spec mission → must fall back to the graph node's data.desc.
            {"id": "plain", "type": "transform", "depends_on": ["recon"]},
        ],
        "nodes": [
            {"id": "ingest_a", "type": "fetch", "data": {"label": "An Khoa"}},
            {"id": "recon", "type": "reconcile", "data": {"label": "An Hoa"}},
            {"id": "plain", "type": "transform",
             "data": {"label": "An Tâm", "desc": "Chuẩn hoá cột dữ liệu"}},
        ],
    }
    nodes, _o, _b, _e = _build_nodes_from_definition(definition, [], {}, {})
    by_id = {n["task_id"]: n for n in nodes}
    # Mission from config.skill_spec.mission.
    assert by_id["ingest_a"]["mission"] == "Tải tờ khai CQT từ cổng thuế"
    assert by_id["recon"]["mission"] == "Đối soát doanh thu BI với tờ khai CQT"
    # planned_op_count = len(skill_spec.operations).
    assert by_id["ingest_a"]["planned_op_count"] == 1
    assert by_id["recon"]["planned_op_count"] == 3
    # Spec without a mission → fall back to the graph node's data.desc; no op list → 0.
    assert by_id["plain"]["mission"] == "Chuẩn hoá cột dữ liệu"
    assert by_id["plain"]["planned_op_count"] == 0


def test_planned_graph_node_carries_mission_and_op_count_e2e(client):
    """E2E (HTTP) boundary trace: a team-built step's mission + planned op count
    reach the /runs/:id/skill-work response node — the exact contract the FE
    'task line' + 'N bước' hint consume (``nodes[].mission`` / ``nodes[].planned_op_count``
    of GET /runs/{id}/skill-work)."""
    cl, headers, store = client
    wf_id = "wf_mission"
    definition = {
        "id": wf_id, "name": "Mission flow", "version": "1.0.0",
        "steps": [
            {"id": "recon", "type": "ai_generated", "title": "An Hoa",
             "config": {"skill_spec": {
                 "skill_id": "recon", "skill_type": "reconcile",
                 "mission": "Đối soát doanh thu BI với tờ khai CQT",
                 "operations": [{"id": "o0", "kind": "join"},
                                {"id": "o1", "kind": "reconcile"}]}}},
        ],
        "nodes": [{"id": "recon", "type": "reconcile", "data": {"label": "An Hoa"}}],
        "edges": [],
    }
    _seed_workflow(store, wf_id, definition, tenant_id="fptshop")
    run_id = _create_run(store, wf_id)

    resp = cl.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200, resp.text
    node = {n["task_id"]: n for n in resp.json()["nodes"]}["recon"]
    assert node["mission"] == "Đối soát doanh thu BI với tờ khai CQT"
    assert node["planned_op_count"] == 2
