"""Lane-found (T-11, ``teach_recorded``): a draft with a ``map`` node could not be proposed.

``/teach/{id}/propose`` persists the composed draft through ``mutate_draft``, whose
``assert_membership_coherent`` requires every EXECUTABLE graph node to have a skill spec.
The ``map`` node (spec teach-recorded-workflow-e2e R-7 / D-7) is DSL structure — a
topology-only node that wraps its body skill and never carries a spec of its own — so it
must be classified like the governance nodes, not as an op. Before the fix every draft
with a list step failed propose with 422 (surfaced as "Phân tích đã đổi trong lúc dựng
đội"), on the kind lane and for every teach session using ``iterate``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.api.teams_draft_mutations import assert_membership_coherent
from services.runtime.ai.skill_identity import is_non_op_node
from services.runtime.ai.team_compose import compose_team_from_analysis

FIXTURES = Path(__file__).parent / "fixtures" / "teach_recorded"


@pytest.mark.parametrize("path", [FIXTURES / "compose_analysis.json",
                                  FIXTURES / "generic_warehouse" / "compose_analysis.json"],
                         ids=["einvoice", "warehouse"])
def test_a_composed_map_draft_is_membership_coherent(path):
    result = compose_team_from_analysis(json.loads(path.read_text(encoding="utf-8")),
                                        name="Quy trình thử")
    assert result["ok"], result
    data = result["data"]
    assert any(n["type"] == "map" for n in data["current_graph"]["nodes"])
    # The exact gate propose runs before persisting the draft — must not raise.
    assert_membership_coherent(data["current_graph"], data["skill_specs"],
                               {"skills": data["skills"]})


def test_the_map_node_is_topology_only_and_its_body_stays_executable():
    assert is_non_op_node({"id": "fetch_0_map", "type": "map", "data": {"body": "fetch_0"}})
    assert not is_non_op_node({"id": "fetch_0", "type": "fetch", "data": {}})
