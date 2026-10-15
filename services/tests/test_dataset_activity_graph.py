"""Dataset activity skill_types compile to real runtime activity steps."""
from __future__ import annotations


def test_dataset_source_upstream_ref_compiles_to_namespaced_dataset_id():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {
        "nodes": [
            {"id": "persist", "type": "dataset_sink", "data": {
                "stepType": "dataset_sink",
                "config": {"natural_key": ["id"]},
                "_inputs": {"rows": "${prepared}", "dataset_id": "${registered.dataset_id}"},
            }},
            {"id": "read", "type": "dataset_source", "data": {
                "stepType": "dataset_source",
                "config": {
                    "dataset_ref": {"mode": "upstream", "from_step": "persist"},
                    "period": "mtd",
                },
            }},
        ],
        "edges": [{"source": "persist", "target": "read"}],
    }

    definition = build_workflow_definition(
        graph, [], workflow_id="wf-dataset", name="Dataset flow"
    )
    persist, read = definition["steps"]

    assert (persist["type"], persist["activity"]) == ("activity", "dataset_store")
    assert persist["inputs"] == {
        "rows": "${prepared}", "dataset_id": "${registered.dataset_id}"
    }
    assert (read["type"], read["activity"]) == ("activity", "dataset_read")
    assert read["inputs"] == {"dataset_id": "${persist.dataset_id}"}
    assert read["config"]["period"] == "mtd"

    graph_read = next(n for n in definition["nodes"] if n["id"] == "read")
    assert graph_read["data"]["_activity"] == "dataset_read"
    assert graph_read["data"]["_inputs"] == {"dataset_id": "${persist.dataset_id}"}


def test_dataset_source_catalog_ref_has_no_user_controlled_tenant_input():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {"nodes": [{
        "id": "read", "type": "dataset_source", "data": {
            "stepType": "dataset_source",
            "config": {
                "dataset_ref": {"mode": "catalog", "dataset_id": "tenant:p:id"},
                "period": "today",
            },
        },
    }], "edges": []}
    definition = build_workflow_definition(
        graph, [], workflow_id="wf-catalog", name="Catalog read"
    )
    step = definition["steps"][0]

    assert step["type"] == "activity"
    assert step["activity"] == "dataset_read"
    assert step["inputs"] == {}
    assert "tenant" not in step["inputs"]


def test_data_step_type_wins_over_generic_reactflow_node_type():
    from services.runtime.ai.activity_graph import bind_activity_node

    node = bind_activity_node({
        "id": "read", "type": "default",
        "data": {"stepType": "dataset_source", "config": {
            "dataset_ref": {"mode": "catalog", "dataset_id": "t:p:id"},
            "period": "today",
        }},
    })
    assert node["data"]["_activity"] == "dataset_read"


def test_dataset_source_frame_wires_to_downstream_spec_contract():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {"nodes": [
        {"id": "read", "type": "dataset_source", "data": {"stepType": "dataset_source", "config": {
            "dataset_ref": {"mode": "catalog", "dataset_id": "t:p:id"}, "period": "mtd"}}},
        {"id": "sum", "type": "transform", "data": {"stepType": "transform"}},
    ], "edges": [{"source": "read", "target": "sum"}]}
    aggregate = {"skill_id": "sum", "skill_type": "transform",
                 "inputs": [{"name": "frame", "type": "table", "source": "skill"}],
                 "outputs": [{"name": "totals", "type": "table"}],
                 "operations": [{"id": "agg", "kind": "aggregate", "input_ref": "frame",
                                  "params": {"group_by": ["merchant"], "aggregations": {"amount": "sum"}}}]}
    definition = build_workflow_definition(
        graph, [aggregate], workflow_id="wf-read-aggregate", name="Read aggregate")
    # A single-dependency consumer also receives the optional coverage-receipt
    # passthrough (_fetch_receipt, '?'-optional) so fetch/coverage evidence can flow
    # down the chain without the consumer having to declare it.
    assert definition["steps"][1]["inputs"] == {
        "frame": "${frame}", "_fetch_receipt": "${read.fetch_receipt?}"
    }


def test_dataset_sink_rows_auto_wire_from_sole_dependency_output():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {"nodes": [
        {"id": "prepare", "type": "transform", "data": {"stepType": "transform"}},
        {"id": "store", "type": "dataset_sink", "data": {
            "stepType": "dataset_sink", "config": {"portal": "portal", "natural_key": ["id"]}}},
    ], "edges": [{"source": "prepare", "target": "store"}]}
    producer = {"skill_id": "prepare", "skill_type": "transform", "inputs": [],
                "outputs": [{"name": "prepared_rows", "type": "table"}],
                "operations": [{"id": "derive", "kind": "derive_column",
                                "params": {"derivations": []}}]}
    definition = build_workflow_definition(
        graph, [producer], workflow_id="wf-store", name="Store")
    assert definition["steps"][1]["activity"] == "dataset_store"
    # The sink also receives its predecessor's fetch_receipt so it can build the
    # server-owned coverage envelope (completeness-gate wiring).
    assert definition["steps"][1]["inputs"] == {
        "rows": "${prepared_rows}", "fetch_receipt": "${prepare.fetch_receipt}"
    }


def test_dataset_sink_prefers_frame_from_activity_predecessor():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {"nodes": [
        {"id": "read", "type": "dataset_source", "data": {"stepType": "dataset_source", "config": {
            "dataset_ref": {"mode": "catalog", "dataset_id": "t:p:id"}, "period": "today"}}},
        {"id": "store", "type": "dataset_sink", "data": {"stepType": "dataset_sink", "config": {}}},
    ], "edges": [{"source": "read", "target": "store"}]}
    definition = build_workflow_definition(graph, [], workflow_id="wf", name="wf")
    # Frame preferred from the activity predecessor; its fetch_receipt is wired too.
    assert definition["steps"][1]["inputs"] == {
        "rows": "${frame}", "fetch_receipt": "${read.fetch_receipt}"
    }


def test_dataset_sink_rejects_ambiguous_multi_output_predecessor():
    import pytest
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {"nodes": [
        {"id": "producer", "type": "transform", "data": {"stepType": "transform"}},
        {"id": "store", "type": "dataset_sink", "data": {"stepType": "dataset_sink", "config": {}}},
    ], "edges": [{"source": "producer", "target": "store"}]}
    producer = {"skill_id": "producer", "inputs": [],
                "outputs": [{"name": "left"}, {"name": "right"}],
                "operations": [{"id": "op", "kind": "transform", "params": {"rules": []}}]}
    with pytest.raises(ValueError, match="cannot deterministically wire 'rows'"):
        build_workflow_definition(graph, [producer], workflow_id="wf", name="wf")
