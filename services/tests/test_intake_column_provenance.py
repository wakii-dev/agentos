"""Regression coverage for cross-skill picker column provenance."""
from __future__ import annotations

# TD-0190: this module could not even be COLLECTED — it imported
# ``routes_teams_drafts._compute_skill_input_columns``, which no longer exists: the helper was
# extracted into ``teams_draft_read_helpers`` and made public (leading underscore dropped) while
# the test kept the old path. Because the failure was at IMPORT time it surfaced as a single
# `error` line at the end of a pytest run, so the whole column-provenance area silently had NO
# test coverage instead of a loud red.
from services.api.teams_draft_read_helpers import compute_skill_input_columns
from services.runtime.ai.intake_column_provenance import skill_input_columns


def _pipeline():
    specs = [
        {
            "skill_id": "upload",
            "name": "An Nguon",
            "skill_type": "form_upload",
            "operations": [],
        },
        {
            "skill_id": "aggregate",
            "name": "An Khanh",
            "skill_type": "transform",
            "operations": [{
                "kind": "aggregate",
                "params": {
                    "group_by": ["MAP"],
                    "aggregations": [{
                        "field": "DueDebitAmount",
                        "func": "sum",
                        "as": "sum_DueDebitAmount",
                    }],
                },
            }],
        },
        {
            "skill_id": "derive",
            "name": "An Cuong",
            "skill_type": "transform",
            "operations": [{
                "kind": "derive_column",
                "params": {
                    "derivations": [{
                        "as": "Variance",
                        "expr": "sum_DueDebitAmount - ExpectedAmount",
                    }],
                },
            }],
        },
        {
            "skill_id": "report",
            "name": "An Bao Cao",
            "skill_type": "report",
            "operations": [{
                "kind": "report",
                "params": {"columns": ["MAP", "Variance"]},
            }],
        },
    ]
    graph = {
        # Deliberately not topologically ordered: the helper must follow edges.
        "nodes": [
            {"id": "report"},
            {"id": "derive"},
            {"id": "upload"},
            {"id": "aggregate"},
        ],
        "edges": [
            {"source": "upload", "target": "aggregate"},
            {"source": "aggregate", "target": "derive"},
            {"source": "derive", "target": "report"},
        ],
    }
    return specs, graph


def test_threads_aggregate_and_derive_columns_with_original_provenance():
    specs, graph = _pipeline()

    result = skill_input_columns(
        specs,
        graph,
        known_sample_columns=["MAP", "DueDebitAmount", "ExpectedAmount"],
    )

    derive_by_column = {item["column"]: item for item in result["derive"]}
    assert derive_by_column["sum_DueDebitAmount"] == {
        "column": "sum_DueDebitAmount",
        "producing_skill_id": "aggregate",
        "producing_skill_name": "An Khanh",
        "op_kind": "aggregate",
    }

    report_by_column = {item["column"]: item for item in result["report"]}
    assert report_by_column["sum_DueDebitAmount"]["producing_skill_id"] == "aggregate"
    assert report_by_column["Variance"] == {
        "column": "Variance",
        "producing_skill_id": "derive",
        "producing_skill_name": "An Cuong",
        "op_kind": "derive_column",
    }


def test_provenance_output_is_deterministic_for_unsorted_graph_nodes():
    specs, graph = _pipeline()

    first = skill_input_columns(specs, graph, known_sample_columns=["MAP", "DueDebitAmount"])
    second = skill_input_columns(specs, graph, known_sample_columns=["MAP", "DueDebitAmount"])

    assert first == second
    assert list(first) == ["upload", "aggregate", "derive", "report"]


def test_team_detail_helper_threads_new_and_legacy_sample_shapes():
    specs, graph = _pipeline()
    base = {"skill_specs": specs, "current_graph": graph}

    new_shape = compute_skill_input_columns({
        **base,
        "intake_spec": {
            "sample_columns": {
                "intake:FRT": {
                    "files": [{"columns": ["MAP", "DueDebitAmount", "ExpectedAmount"]}],
                },
            },
        },
    })
    legacy_shape = compute_skill_input_columns({
        **base,
        "intake_spec": {
            "sample_columns": {
                "intake:FRT": {"columns": ["MAP", "DueDebitAmount", "ExpectedAmount"]},
            },
        },
    })

    assert new_shape == legacy_shape
    assert any(
        item["column"] == "sum_DueDebitAmount"
        and item["producing_skill_id"] == "aggregate"
        for item in new_shape["derive"]
    )
