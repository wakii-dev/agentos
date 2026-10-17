"""Big-bang v2 → v3 converter (spec v3-v2-parity P-3). Synthetic fixtures only."""
from __future__ import annotations

from services.runtime.specs import expr_engine
from services.runtime.workforce_seed import v2_import as v2

MAPPING = v2.load_mapping()


def _row(**kw):
    step = {
        "id": "transform_0_derive", "type": "ai_generated", "title": "An Bảo",
        "config": {"agent_spec": {
            "agent_id": "transform_0_derive", "name": "An Bảo", "archetype": "transform",
            "mission": "Chuẩn hoá mã ca theo bảng quy đổi. Bước sau dùng kết quả.",
            "inputs": [{"name": "t", "type": "table", "source": "agent"}],
            "outputs": [{"name": "o", "type": "table"}], "version": 1,
            "operations": [{"id": "op1", "kind": "derive_column", "input_ref": "t", "params": {
                "derivations": [{"as": "ma", "expr": "{'Ca 1': 'BO_0815'}.get(col['Ca'], None)"}]}}],
        }},
    }
    row = {"id": "wf_x", "name": "Quy trình mẫu", "status": "active", "tenant_id": "fptshop",
           "domain": "hr", "updated_at": "2026-10-01",
           "definition_json": {"steps": [step], "nodes": [{"id": "transform_0_derive",
                                                            "data": {"label": "An Bảo", "title": "An Bảo"}}]}}
    row.update(kw)
    return row


def test_a_workflow_is_owned_by_the_department_worker_not_one_persona_per_step():
    out = v2.convert_row(_row(), MAPPING, set())
    assert out.status == "pack"
    assert out.pack["worker"]["display_name"] == "An Công"
    step = out.pack["workflow"]["definition"]["steps"][0]
    spec = step["config"]["skill_spec"]
    # The per-node persona is gone everywhere: step, skill, canvas node.
    assert "An Bảo" not in (step["title"], spec["name"])
    assert step["title"] == spec["name"] == "Chuẩn hoá mã ca theo bảng quy đổi"
    assert out.pack["workflow"]["definition"]["nodes"][0]["data"]["label"] == step["title"]
    assert "agent_spec" not in step["config"]
    assert spec["skill_id"] == "transform_0_derive" and spec["skill_type"] == "transform"
    assert "agent_id" not in spec and "archetype" not in spec


def test_enum_and_expression_language_are_translated():
    spec = v2.convert_row(_row(), MAPPING, set()).pack["workflow"]["definition"]["steps"][0]["config"]["skill_spec"]
    assert spec["inputs"][0]["source"] == "skill"
    expr = spec["operations"][0]["params"]["derivations"][0]["expr"]
    assert ".get(" not in expr and expr.startswith("map_value(")
    expr_engine.check_expr(expr, strict_vocabulary=True)
    assert expr_engine.evaluate(expr, {"col": {"Ca": "Ca 1"}}) == "BO_0815"


def test_test_and_archived_workflows_are_skipped_with_a_reason():
    assert v2.convert_row(_row(name="[TEST-X] thử"), MAPPING, set()).status == "skipped"
    out = v2.convert_row(_row(status="archived"), MAPPING, set())
    assert out.status == "skipped" and out.reason


def test_an_activity_v3_does_not_have_is_rejected_not_guessed():
    row = _row()
    row["definition_json"]["steps"].append({"id": "x", "type": "activity", "activity": "nope", "title": "x"})
    out = v2.convert_row(row, MAPPING, {"mcp_call"})
    assert out.status == "rejected" and "nope" in out.problems[0]


def test_unrouted_tenant_domain_is_rejected():
    out = v2.convert_row(_row(tenant_id="khac", domain="zzz"), MAPPING, set())
    assert out.status == "rejected" and "không luật nào" in out.reason


def test_duplicates_keep_the_latest():
    old, new = _row(id="a", updated_at="2026-01-01"), _row(id="b", updated_at="2026-09-01")
    kept, dropped = v2.dedupe([old, new])
    assert [r["id"] for r in kept] == ["b"] and [r["id"] for r in dropped] == ["a"]
