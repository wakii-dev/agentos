"""Tests for the spec-DAG validator (services/runtime/specs/dag_validator.py).

Covers: compatible pipeline passes; a schema-mismatch edge fails with a mapping
suggestion; orphan edge fails; the no-specs path is a no-op; dangling input_ref
is caught; and the activate_flow wiring returns GRAPH_INVALID (not a 500) on a
hard spec-DAG error.
"""

from __future__ import annotations

import os

import pytest

from services.runtime.specs.dag_validator import (
    ERR_DANGLING_INPUT_REF,
    ERR_ORPHAN_EDGE,
    ERR_SCHEMA_MISMATCH,
    ERR_UNTYPED_OUTPUT,
    validate_spec_dag,
)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _two_node_graph(src="a", tgt="b"):
    return {
        "nodes": [{"id": src, "data": {"label": src}}, {"id": tgt, "data": {"label": tgt}}],
        "edges": [{"source": src, "target": tgt}],
    }


def _producer_spec(skill_id="a", out_schema=None):
    return {
        "skill_id": skill_id,
        "name": "Producer",
        "skill_type": "transform",
        "inputs": [{"name": "raw", "type": "file[]", "source": "user"}],
        "outputs": [{"name": "clean", "type": "table", "schema": out_schema or {
            "txn_id": "string", "amount": "decimal(18,2)",
        }}],
        "operations": [{"id": "op_0", "kind": "transform", "input_ref": "raw", "params": {}}],
    }


def _consumer_spec(skill_id="b", required_inputs=None):
    inputs = required_inputs or [{"name": "txn_id", "type": "string", "source": "pipeline"}]
    return {
        "skill_id": skill_id,
        "name": "Consumer",
        "skill_type": "report",
        "inputs": inputs,
        "outputs": [{"name": "out", "type": "table"}],
        "operations": [{"id": "op_0", "kind": "report",
                        "input_ref": inputs[0]["name"], "params": {}}],
    }


# ── 1. Compatible pipeline passes ───────────────────────────────────────────

def test_compatible_pipeline_passes():
    graph = _two_node_graph("a", "b")
    specs = [
        _producer_spec("a", {"txn_id": "string", "amount": "decimal(18,2)"}),
        _consumer_spec("b", [{"name": "txn_id", "type": "string", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is True
    assert result["errors"] == []


def test_compatible_with_string_sink_for_decimal_producer():
    # Consumer requires a 'string' input; string is a universal sink → compatible
    # even though the producer column is a decimal.
    graph = _two_node_graph("a", "b")
    specs = [
        _producer_spec("a", {"amount": "decimal(18,2)"}),
        _consumer_spec("b", [{"name": "amount", "type": "string", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is True


# ── 2. Schema-mismatch edge fails with a mapping suggestion ─────────────────

def test_missing_column_fails_with_mapping_suggestion():
    graph = _two_node_graph("a", "b")
    specs = [
        _producer_spec("a", {"txn_id": "string"}),  # no 'amount'
        _consumer_spec("b", [{"name": "amount", "type": "decimal(18,2)", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is False
    assert any(e["code"] == ERR_SCHEMA_MISMATCH for e in result["errors"])
    assert result["suggestions"]
    assert any("mapping" in s for s in result["suggestions"])
    assert any("amount" in s for s in result["suggestions"])


def test_type_mismatch_fails_with_cast_suggestion():
    graph = _two_node_graph("a", "b")
    specs = [
        _producer_spec("a", {"amount": "string"}),
        _consumer_spec("b", [{"name": "amount", "type": "decimal(18,2)", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is False
    assert any(e["code"] == ERR_SCHEMA_MISMATCH for e in result["errors"])
    assert any("mapping" in s and "cast" in s for s in result["suggestions"])


# ── 2b. Fan-in: a consumer may source columns from different producers ──────

def _bare_producer(skill_id, schema):
    return {
        "skill_id": skill_id, "name": "P", "skill_type": "transform",
        "inputs": [{"name": "raw", "type": "file[]", "source": "user"}],
        "outputs": [{"name": f"{skill_id}_out", "type": "table", "schema": schema}],
        "operations": [{"id": "op_0", "kind": "transform", "input_ref": "raw", "params": {}}],
    }


def _fan_in_graph():
    return {
        "nodes": [{"id": "a1"}, {"id": "a2"}, {"id": "b"}],
        "edges": [{"source": "a1", "target": "b"}, {"source": "a2", "target": "b"}],
    }


def test_fan_in_union_satisfies_consumer():
    # B requires txn_id (offered by a1) AND amount (offered by a2). The union of
    # both producers covers B → no false SCHEMA_MISMATCH per edge.
    specs = [
        _bare_producer("a1", {"txn_id": "string"}),
        _bare_producer("a2", {"amount": "decimal(18,2)"}),
        _consumer_spec("b", [
            {"name": "txn_id", "type": "string", "source": "pipeline"},
            {"name": "amount", "type": "decimal(18,2)", "source": "pipeline"},
        ]),
    ]
    result = validate_spec_dag(_fan_in_graph(), specs)
    assert result["ok"] is True, result["errors"]


def test_fan_in_some_producer_provides_compatible_type():
    # a1 offers amount as 'string' (incompatible), a2 offers amount as 'decimal'
    # (compatible). The consumer can source from a2 → satisfied, no error.
    specs = [
        _bare_producer("a1", {"amount": "string"}),
        _bare_producer("a2", {"amount": "decimal(18,2)"}),
        _consumer_spec("b", [{"name": "amount", "type": "decimal(18,2)", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(_fan_in_graph(), specs)
    assert result["ok"] is True, result["errors"]


def test_fan_in_missing_from_all_producers_still_fails():
    # No producer offers 'missing' (and a1 declared a closed schema) → hard error.
    specs = [
        _bare_producer("a1", {"txn_id": "string"}),
        _bare_producer("a2", {"amount": "decimal(18,2)"}),
        _consumer_spec("b", [{"name": "missing", "type": "string", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(_fan_in_graph(), specs)
    assert result["ok"] is False
    assert any(e["code"] == ERR_SCHEMA_MISMATCH for e in result["errors"])
    assert any("missing" in e["detail"] for e in result["errors"])


def test_fan_in_type_incompatible_from_all_producers_fails():
    # Both producers offer amount as 'string' but consumer needs 'decimal' →
    # no compatible source exists → mismatch.
    specs = [
        _bare_producer("a1", {"amount": "string"}),
        _bare_producer("a2", {"amount": "string"}),
        _consumer_spec("b", [{"name": "amount", "type": "decimal(18,2)", "source": "pipeline"}]),
    ]
    result = validate_spec_dag(_fan_in_graph(), specs)
    assert result["ok"] is False
    assert any(e["code"] == ERR_SCHEMA_MISMATCH and "amount" in e["detail"]
               for e in result["errors"])


# ── 3. Orphan edge fails ────────────────────────────────────────────────────

def test_orphan_edge_target_fails():
    graph = {
        "nodes": [{"id": "a", "data": {"label": "a"}}],
        "edges": [{"source": "a", "target": "ghost"}],
    }
    specs = [_producer_spec("a")]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is False
    assert any(e["code"] == ERR_ORPHAN_EDGE for e in result["errors"])
    assert any("ghost" in e["detail"] for e in result["errors"])


def test_orphan_edge_source_fails():
    graph = {
        "nodes": [{"id": "b", "data": {"label": "b"}}],
        "edges": [{"source": "ghost", "target": "b"}],
    }
    specs = [_consumer_spec("b")]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is False
    assert any(e["code"] == ERR_ORPHAN_EDGE for e in result["errors"])


# ── 4. No-specs path is a no-op ─────────────────────────────────────────────

def test_no_specs_is_noop():
    graph = _two_node_graph("a", "b")
    assert validate_spec_dag(graph, None) == {"ok": True, "errors": [], "suggestions": []}
    assert validate_spec_dag(graph, []) == {"ok": True, "errors": [], "suggestions": []}


def test_undeclared_schema_is_noop():
    # Producer output without a per-column schema declares no contract → the edge
    # cannot be type-checked → passes (fail-open only where contract is absent).
    graph = _two_node_graph("a", "b")
    producer = {
        "skill_id": "a", "name": "P", "skill_type": "transform",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "a_out", "type": "table"}],  # no schema
        "operations": [{"id": "op_0", "kind": "transform", "input_ref": "raw", "params": {}}],
    }
    consumer = _consumer_spec("b", [{"name": "anything", "type": "string", "source": "pipeline"}])
    result = validate_spec_dag(graph, [producer, consumer])
    assert result["ok"] is True


# ── 4b. strict_outputs (Item B / R-B2): close the untyped fail-open ──────────

def _untyped_producer(skill_id="a"):
    """A spec-bearing producer whose output carries NO per-column schema."""
    return {
        "skill_id": skill_id, "name": "P", "skill_type": "transform",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "a_out", "type": "table"}],  # no schema → untyped contract
        "operations": [{"id": "op_0", "kind": "transform", "input_ref": "raw", "params": {}}],
    }


def test_strict_outputs_untyped_producer_into_consumer_is_error():
    # strict_outputs=True: a consumer fed by a spec-bearing producer that declares
    # NO per-column output schema is an untyped cross-skill contract → a hard
    # ERR_UNTYPED_OUTPUT with a concrete remediation suggestion.
    graph = _two_node_graph("a", "b")
    producer = _untyped_producer("a")
    consumer = _consumer_spec("b", [{"name": "anything", "type": "string", "source": "pipeline"}])
    result = validate_spec_dag(graph, [producer, consumer], strict_outputs=True)
    assert result["ok"] is False
    untyped = [e for e in result["errors"] if e["code"] == ERR_UNTYPED_OUTPUT]
    assert untyped, result["errors"]
    assert "'b'" in untyped[0]["detail"] and "strict_outputs is ON" in untyped[0]["detail"]
    # a remediation suggestion is attached (declare an outputs[].schema)
    assert any("outputs[].schema" in s for s in result["suggestions"]), result["suggestions"]


def test_strict_outputs_default_off_is_identical_to_failopen():
    # DEFAULT (strict_outputs omitted / False): the SAME untyped graph passes,
    # byte-identical to the historical fail-open result — backward-compat.
    graph = _two_node_graph("a", "b")
    producer = _untyped_producer("a")
    consumer = _consumer_spec("b", [{"name": "anything", "type": "string", "source": "pipeline"}])
    specs = [producer, consumer]
    off = validate_spec_dag(graph, specs)
    off_explicit = validate_spec_dag(graph, specs, strict_outputs=False)
    assert off == {"ok": True, "errors": [], "suggestions": []}
    assert off == off_explicit  # explicit-off == default == clean no-op


def test_strict_outputs_typed_producer_passes():
    # strict_outputs=True must NOT false-fail a TYPED producer: a per-column schema
    # that covers the consumer's required input passes in strict mode exactly as it
    # does in fail-open mode (the flag only fires on the absence of a schema).
    graph = _two_node_graph("a", "b")
    producer = _producer_spec("a", {"txn_id": "string", "amount": "decimal(18,2)"})
    consumer = _consumer_spec("b", [{"name": "txn_id", "type": "string", "source": "pipeline"}])
    result = validate_spec_dag(graph, [producer, consumer], strict_outputs=True)
    assert result["ok"] is True, result["errors"]
    assert not any(e["code"] == ERR_UNTYPED_OUTPUT for e in result["errors"])


def test_strict_outputs_typed_producer_still_catches_real_mismatch():
    # strict mode must NOT mask a genuine SCHEMA_MISMATCH: a typed producer missing
    # a required consumer column is still ERR_SCHEMA_MISMATCH (not downgraded to /
    # replaced by the untyped error).
    graph = _two_node_graph("a", "b")
    producer = _producer_spec("a", {"txn_id": "string"})  # no 'amount'
    consumer = _consumer_spec("b", [{"name": "amount", "type": "decimal(18,2)", "source": "pipeline"}])
    result = validate_spec_dag(graph, [producer, consumer], strict_outputs=True)
    assert result["ok"] is False
    assert any(e["code"] == ERR_SCHEMA_MISMATCH for e in result["errors"])
    assert not any(e["code"] == ERR_UNTYPED_OUTPUT for e in result["errors"])


def test_strict_outputs_no_pipeline_inputs_is_noop():
    # strict mode only bites a consumer that REQUIRES pipeline inputs. A consumer
    # whose inputs are all user-sourced has no cross-skill contract → no error even
    # when the producer is untyped.
    graph = _two_node_graph("a", "b")
    producer = _untyped_producer("a")
    consumer = _consumer_spec("b", [{"name": "manual", "type": "string", "source": "user"}])
    result = validate_spec_dag(graph, [producer, consumer], strict_outputs=True)
    assert result["ok"] is True, result["errors"]


def test_user_sourced_input_not_required_from_upstream():
    # Consumer's input is sourced from the user, not the pipeline → not required
    # to be produced by the predecessor, so no mismatch.
    graph = _two_node_graph("a", "b")
    specs = [
        _producer_spec("a", {"txn_id": "string"}),
        _consumer_spec("b", [{"name": "manual_field", "type": "string", "source": "user"}]),
    ]
    result = validate_spec_dag(graph, specs)
    assert result["ok"] is True


# ── 5. Dangling input_ref ───────────────────────────────────────────────────

def test_dangling_input_ref_fails():
    graph = {"nodes": [{"id": "a", "data": {"label": "a"}}], "edges": []}
    spec = {
        "skill_id": "a", "name": "P", "skill_type": "transform",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "a_out", "type": "table"}],
        "operations": [
            {"id": "op_0", "kind": "transform", "input_ref": "raw", "params": {}},
            {"id": "op_1", "kind": "transform", "input_ref": "does_not_exist.output", "params": {}},
        ],
    }
    result = validate_spec_dag(graph, [spec])
    assert result["ok"] is False
    assert any(e["code"] == ERR_DANGLING_INPUT_REF for e in result["errors"])


def test_op_output_ref_resolves():
    # input_ref '<op_id>.output' must resolve against the producing op id.
    graph = {"nodes": [{"id": "a", "data": {"label": "a"}}], "edges": []}
    spec = {
        "skill_id": "a", "name": "P", "skill_type": "transform",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "a_out", "type": "table"}],
        "operations": [
            {"id": "op_0", "kind": "merge", "input_ref": "raw", "params": {}},
            {"id": "op_1", "kind": "transform", "input_ref": "op_0.output", "params": {}},
        ],
    }
    result = validate_spec_dag(graph, [spec])
    assert result["ok"] is True


def test_list_input_ref_is_flattened_not_crashed():
    # A multi-source merge declares input_ref as a LIST of refs. The dangling-ref
    # check must flatten and validate each element, never try `list in set`
    # (unhashable → TypeError). All listed refs are own inputs → no dangling error.
    graph = {"nodes": [{"id": "a", "data": {"label": "a"}}], "edges": []}
    spec = {
        "skill_id": "a", "name": "P", "skill_type": "transform",
        "inputs": [{"name": "bi", "type": "table", "source": "user"},
                   {"name": "cqt", "type": "table", "source": "user"}],
        "outputs": [{"name": "a_out", "type": "table"}],
        "operations": [
            {"id": "op_0", "kind": "merge", "input_ref": ["bi", "cqt"],
             "params": {"mode": "concat"}},
        ],
    }
    result = validate_spec_dag(graph, [spec])
    assert result["ok"] is True, result["errors"]


def test_list_input_ref_with_dangling_element_is_caught():
    # One element of a list input_ref that resolves to nothing must still be flagged.
    graph = {"nodes": [{"id": "a", "data": {"label": "a"}}], "edges": []}
    spec = {
        "skill_id": "a", "name": "P", "skill_type": "transform",
        "inputs": [{"name": "bi", "type": "table", "source": "user"}],
        "outputs": [{"name": "a_out", "type": "table"}],
        "operations": [
            {"id": "op_0", "kind": "merge", "input_ref": ["bi", "ghost"],
             "params": {"mode": "concat"}},
        ],
    }
    result = validate_spec_dag(graph, [spec])
    assert result["ok"] is False
    assert any(e["code"] == ERR_DANGLING_INPUT_REF for e in result["errors"])


# ── 6. Realistic specs via the mock generator (no-spec contract path) ───────

def _mock_spec(skill_id):
    os.environ["LLM_MOCK"] = "1"
    from services.runtime.ai.spec_generator import generate_skill_specs
    analysis = {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "cqt_files", "type": "file", "description": "CQT"}],
        "business_rules": [{"id": "BR-03", "condition": "x", "action": "y", "priority": 2}],
        "summary": "x",
        "detailed_operations": [{"kind": "merge", "params_sketch": {
            "mode": "concat", "expected_parts": 2, "dedupe_key": ["txn_id"],
            "dedupe_strategy": "keep_first"}}],
    }
    proposal = {"skills": [{"id": skill_id, "name": "An Khoa", "skill_type": "transform"}]}
    out = generate_skill_specs(analysis, proposal, mock=True)
    return out["data"]["skill_specs"][0]


def test_mock_generated_specs_untyped_outputs_pass():
    # Mock specs carry untyped outputs (no per-column schema) + user-sourced
    # inputs → no cross-skill contract to violate → DAG passes.
    spec = _mock_spec("an_khoa")
    graph = {
        "nodes": [{"id": "an_khoa", "data": {"label": "An Khoa"}}],
        "edges": [],
    }
    result = validate_spec_dag(graph, [spec])
    assert result["ok"] is True


# ── 7. activate_flow wiring: hard DAG error → GRAPH_INVALID (not a 500) ──────

class _SessStore:
    def __init__(self, analysis, specs):
        self._analysis = analysis
        self._specs = specs

    def get(self, sid):
        return {"analysis": self._analysis, "skill_specs": self._specs}


def test_activate_flow_returns_graph_invalid_on_schema_mismatch(monkeypatch):
    from services.runtime.ai import activate_flow

    specs = [
        _producer_spec("a", {"txn_id": "string"}),  # no 'amount'
        _consumer_spec("b", [{"name": "amount", "type": "decimal(18,2)", "source": "pipeline"}]),
    ]
    graph = _two_node_graph("a", "b")
    analysis = {"process_name": "P", "domain_detected": "finance"}

    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _SessStore(analysis, specs),
    )

    result = activate_flow.activate_workflow(
        session_id="s1", current_graph=graph, schedule_nl="mỗi ngày 9h",
        department_scope=[], notify_on=[], supervisor="boss",
    )
    assert result["ok"] is False
    assert result["error"].startswith("GRAPH_INVALID:")
    assert "amount" in result["error"]
    assert result["data"] is None


def test_activate_flow_orphan_edge_blocked_before_build(monkeypatch):
    # An orphan-target edge: validate_graph already catches it, but assert the
    # contract holds end-to-end (no 500, GRAPH_INVALID returned).
    from services.runtime.ai import activate_flow

    specs = [_producer_spec("a")]
    graph = {
        "nodes": [{"id": "a", "data": {"label": "a"}}],
        "edges": [{"source": "a", "target": "ghost"}],
    }
    analysis = {"process_name": "P", "domain_detected": "finance"}
    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _SessStore(analysis, specs),
    )
    result = activate_flow.activate_workflow(
        session_id="s1", current_graph=graph, schedule_nl="mỗi ngày 9h",
        department_scope=[], notify_on=[], supervisor="boss",
    )
    assert result["ok"] is False
    assert result["error"].startswith("GRAPH_INVALID:")
    assert result["data"] is None


def test_activate_flow_strict_outputs_blocks_untyped_contract(monkeypatch):
    # Item B / R-B2 end-to-end: with the strict flag ON, an untyped cross-skill
    # contract (producer with no per-column schema feeding a pipeline-input
    # consumer) is rejected as GRAPH_INVALID at activate time — not a 500.
    from services.runtime.ai import activate_flow

    specs = [
        _untyped_producer("a"),
        _consumer_spec("b", [{"name": "anything", "type": "string", "source": "pipeline"}]),
    ]
    graph = _two_node_graph("a", "b")
    analysis = {"process_name": "P", "domain_detected": "finance"}
    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _SessStore(analysis, specs),
    )
    monkeypatch.setenv("AGENTOS_STRICT_OUTPUT_SCHEMA", "true")

    result = activate_flow.activate_workflow(
        session_id="s1", current_graph=graph, schedule_nl="mỗi ngày 9h",
        department_scope=[], notify_on=[], supervisor="boss",
    )
    assert result["ok"] is False
    assert result["error"].startswith("GRAPH_INVALID:")
    assert "strict_outputs is ON" in result["error"]
    assert result["data"] is None


def test_activate_flow_strict_outputs_default_off_allows_untyped(monkeypatch):
    # DEFAULT (flag unset) → the SAME untyped graph activates cleanly (fail-open
    # preserved). Uses a recording store so the write path runs without a real DB.
    from services.runtime.ai import activate_flow

    specs = [
        _untyped_producer("a"),
        _consumer_spec("b", [{"name": "anything", "type": "string", "source": "pipeline"}]),
    ]
    graph = _two_node_graph("a", "b")
    analysis = {"process_name": "P", "domain_detected": "finance"}
    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _SessStore(analysis, specs),
    )
    monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)

    class _RecStore:
        def __init__(self):
            self.calls = []

        def _now(self):
            return "2026-06-06T00:00:00+00:00"

        def _json(self, v):
            import json
            return json.dumps(v)

        def _conn(self):
            store = self

            class _Ctx:
                def __enter__(self_):
                    return object()

                def __exit__(self_, *a):
                    return False
            return _Ctx()

        def _exec(self, conn, sql, params):
            self.calls.append((sql, params))

    store = _RecStore()
    result = activate_flow.activate_workflow(
        session_id="s1", current_graph=graph, schedule_nl="mỗi ngày 9h",
        department_scope=[], notify_on=[], supervisor="boss", store=store,
    )
    assert result["ok"] is True, result.get("error")
    assert result["data"]["status"] == "active"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
