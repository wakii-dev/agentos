"""MR-G / P1-3 — build_workflow_definition ALWAYS topo-orders its ``steps``.

The Temporal prod engine runs steps in plain array order (``for step in
wf_def["steps"]``, workflow.py:390) and ignores ``depends_on`` for ordering — so a
fan-in step listed BEFORE its producers reads empty upstream vars (the divergence
characterized in test_temporal_dag_order_divergence.py). This proves the single
chokepoint, ``build_workflow_definition``, never PRODUCES such an order: it
topologically sorts the steps so every step appears AFTER all of its ``depends_on``.

Contract under test:
  1. An out-of-order fan-in graph (consumer node listed before its producers) is
     re-emitted with every step after its dependencies.
  2. A cyclic graph raises ValueError (defense-in-depth; activate maps → GRAPH_INVALID)
     and does NOT silently drop an edge.
  3. An already-topo-ordered (shipped-template-shaped) graph is UNCHANGED.
  4. The worker concurrency config is read from Settings (Hazard-4).
"""
from __future__ import annotations

import pytest

from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.dsl import parse_workflow


def _spec(agent_id: str, *, inputs=None, outputs=None) -> dict:
    """A minimal, schema-valid agent_spec (mirrors test_spec_workflow fixtures)."""
    return {
        "agent_id": agent_id,
        "name": agent_id.replace("_", " ").title(),
        "archetype": "transform",
        "inputs": inputs if inputs is not None else [],
        "outputs": outputs if outputs is not None else [{"name": f"{agent_id}_out", "type": "table"}],
        "operations": [],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "t", "confidence": 0.5},
        "version": 1,
        "code_hash": "sha256:" + "0" * 64,
    }


def _assert_topologically_ordered(steps: list[dict]) -> None:
    """Every step must appear AFTER all of its depends_on in the array."""
    seen: set[str] = set()
    for step in steps:
        for dep in step.get("depends_on") or []:
            assert dep in seen, (
                f"step {step['id']!r} depends_on {dep!r} which appears LATER in the "
                f"array (or is missing) — not a topological linearization: "
                f"{[s['id'] for s in steps]}"
            )
        seen.add(step["id"])


class TestTopoOrdering:
    def test_out_of_order_fanin_is_reordered_topologically(self):
        # NON-topological node order: the fan-in consumer ``merge`` is listed FIRST,
        # before its two producers — exactly the shape the Temporal linear loop
        # mis-executes. build_workflow_definition must re-emit it in topo order.
        graph = {
            "nodes": [
                {"id": "merge", "data": {"label": "Merge"}},
                {"id": "fetch_a", "data": {"label": "Fetch A"}},
                {"id": "fetch_b", "data": {"label": "Fetch B"}},
            ],
            "edges": [
                {"source": "fetch_a", "target": "merge"},
                {"source": "fetch_b", "target": "merge"},
            ],
        }
        specs = [_spec("merge"), _spec("fetch_a"), _spec("fetch_b")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_topo", name="W")

        ids = [s["id"] for s in defn["steps"]]
        # merge must now be LAST (after both producers).
        assert ids[-1] == "merge", ids
        assert set(ids[:2]) == {"fetch_a", "fetch_b"}, ids
        _assert_topologically_ordered(defn["steps"])
        # The merge step still carries BOTH producer dependencies (no edge dropped).
        merge = next(s for s in defn["steps"] if s["id"] == "merge")
        assert set(merge["depends_on"]) == {"fetch_a", "fetch_b"}
        parse_workflow(defn)  # still a valid runnable definition

    def test_deep_chain_out_of_order_is_linearized(self):
        # Reverse-ordered linear chain c <- b <- a: nodes listed [c, b, a], edges
        # a->b->c. Topo order must be a, b, c.
        graph = {
            "nodes": [{"id": "c"}, {"id": "b"}, {"id": "a"}],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "b", "target": "c"},
            ],
        }
        specs = [_spec("a"), _spec("b"), _spec("c")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_chain", name="W")
        ids = [s["id"] for s in defn["steps"]]
        assert ids == ["a", "b", "c"], ids
        _assert_topologically_ordered(defn["steps"])
        parse_workflow(defn)

    def test_diamond_fanout_fanin_out_of_order(self):
        # Diamond: root -> {left, right} -> sink. Nodes deliberately scrambled.
        graph = {
            "nodes": [{"id": "sink"}, {"id": "left"}, {"id": "root"}, {"id": "right"}],
            "edges": [
                {"source": "root", "target": "left"},
                {"source": "root", "target": "right"},
                {"source": "left", "target": "sink"},
                {"source": "right", "target": "sink"},
            ],
        }
        specs = [_spec(n) for n in ("root", "left", "right", "sink")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_diamond", name="W")
        ids = [s["id"] for s in defn["steps"]]
        assert ids[0] == "root", ids
        assert ids[-1] == "sink", ids
        _assert_topologically_ordered(defn["steps"])
        parse_workflow(defn)


class TestAlreadyOrderedUnchanged:
    def test_already_topo_ordered_graph_is_unchanged(self):
        # Shipped-template shape: producers first, consumer last (already valid topo
        # order). The topo-sort must NOT reorder it — output order == input order.
        graph = {
            "nodes": [
                {"id": "fetch_a"},
                {"id": "fetch_b"},
                {"id": "merge"},
            ],
            "edges": [
                {"source": "fetch_a", "target": "merge"},
                {"source": "fetch_b", "target": "merge"},
            ],
        }
        specs = [_spec("fetch_a"), _spec("fetch_b"), _spec("merge")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_ok", name="W")
        ids = [s["id"] for s in defn["steps"]]
        assert ids == ["fetch_a", "fetch_b", "merge"], ids
        _assert_topologically_ordered(defn["steps"])
        parse_workflow(defn)

    def test_independent_roots_keep_stable_relative_order(self):
        # Three independent (no-dep) nodes must keep their original relative order —
        # a stable sort, no gratuitous reshuffle.
        graph = {"nodes": [{"id": "x"}, {"id": "y"}, {"id": "z"}], "edges": []}
        specs = [_spec("x"), _spec("y"), _spec("z")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_roots", name="W")
        assert [s["id"] for s in defn["steps"]] == ["x", "y", "z"]

    def test_linear_chain_in_order_unchanged(self):
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "b", "target": "c"},
            ],
        }
        specs = [_spec("a"), _spec("b"), _spec("c")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_lin", name="W")
        assert [s["id"] for s in defn["steps"]] == ["a", "b", "c"]


class TestCycleRejected:
    def test_cyclic_graph_raises_valueerror_no_silent_drop(self):
        # A 2-node cycle a<->b. build_workflow_definition must RAISE (not silently
        # drop an edge to break the cycle). activate_flow maps this ValueError to
        # GRAPH_INVALID. (validate_graph also rejects cycles upstream; this proves
        # the chokepoint's own defense-in-depth.)
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "b", "target": "a"},
            ],
        }
        specs = [_spec("a"), _spec("b")]
        with pytest.raises(ValueError, match="cycle"):
            build_workflow_definition(graph, specs, workflow_id="wf_cycle", name="W")

    def test_three_node_cycle_raises(self):
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "b", "target": "c"},
                {"source": "c", "target": "a"},
            ],
        }
        specs = [_spec("a"), _spec("b"), _spec("c")]
        with pytest.raises(ValueError, match="cycle"):
            build_workflow_definition(graph, specs, workflow_id="wf_cycle3", name="W")

    def test_cycle_surfaces_as_graph_invalid_through_activate(self):
        # End-to-end: the ValueError from the chokepoint is mapped to GRAPH_INVALID
        # by activate_workflow (the ValueError branch around activate_flow:256-259).
        # We bypass validate_graph's own cycle check by stubbing it to pass, so the
        # cycle reaches build_workflow_definition (proving the defense-in-depth path).
        from unittest.mock import patch

        from services.runtime.ai import activate_flow

        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "b", "target": "a"},
            ],
        }
        specs = [_spec("a"), _spec("b")]

        class _FakeSessionStore:
            def get(self, _sid):
                return {"analysis": {"domain_detected": "finance"}, "agent_specs": specs}

        with patch.object(activate_flow, "parse_schedule",
                          return_value={"ok": True, "cron": "0 9 * * *", "timezone": "Asia/Ho_Chi_Minh"}), \
             patch("services.runtime.ai.directive_engine.validate_graph", return_value=[]), \
             patch("services.runtime.specs.dag_validator.validate_spec_dag",
                   return_value={"ok": True, "errors": []}), \
             patch("services.api.teams_session_store.get_teams_session_store",
                   return_value=_FakeSessionStore()):
            result = activate_flow.activate_workflow(
                session_id="sess_cycle",
                current_graph=graph,
                schedule_nl="every day at 9am",
                department_scope=[],
                notify_on=[],
                supervisor="an_quang",
                workflow_name="Cyclic WF",
                tenant_id="fptshop",
                store=object(),  # never reached — the cycle fails before any store I/O
            )
        assert result["ok"] is False
        assert result["error"].startswith("GRAPH_INVALID"), result


class TestWorkerConcurrencyConfig:
    def test_defaults_from_settings(self, monkeypatch):
        # Clear any env override so the Settings/_Fallback default is returned.
        for var in (
            "AGENTOPS_WORKER_MAX_CONCURRENT_ACTIVITIES",
            "AGENTOPS_WORKER_MAX_CONCURRENT_WORKFLOW_TASKS",
            "AGENTOPS_WORKER_FETCH_QUEUE_ENABLED",
            "AGENTOPS_WORKER_FETCH_TASK_QUEUE",
            "AGENTOPS_WORKER_FETCH_MAX_CONCURRENT_ACTIVITIES",
        ):
            monkeypatch.delenv(var, raising=False)
        from services.api import config

        assert config.get_worker_max_concurrent_activities() == 20
        assert config.get_worker_max_concurrent_workflow_tasks() == 50
        assert config.get_worker_fetch_queue_enabled() is False
        assert config.get_worker_fetch_task_queue() == "agentops-fetch"
        assert config.get_worker_fetch_max_concurrent_activities() == 10

    def test_env_override_is_read_dynamically(self, monkeypatch):
        from services.api import config

        monkeypatch.setenv("AGENTOPS_WORKER_MAX_CONCURRENT_ACTIVITIES", "7")
        monkeypatch.setenv("AGENTOPS_WORKER_MAX_CONCURRENT_WORKFLOW_TASKS", "13")
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_QUEUE_ENABLED", "true")
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_TASK_QUEUE", "my-fetch-q")
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_MAX_CONCURRENT_ACTIVITIES", "3")

        assert config.get_worker_max_concurrent_activities() == 7
        assert config.get_worker_max_concurrent_workflow_tasks() == 13
        assert config.get_worker_fetch_queue_enabled() is True
        assert config.get_worker_fetch_task_queue() == "my-fetch-q"
        assert config.get_worker_fetch_max_concurrent_activities() == 3

    def test_invalid_int_env_falls_back_to_default(self, monkeypatch):
        from services.api import config

        monkeypatch.setenv("AGENTOPS_WORKER_MAX_CONCURRENT_ACTIVITIES", "not-an-int")
        assert config.get_worker_max_concurrent_activities() == 20
