"""S1c-data — step ``inputs`` / ``for_each`` / pack ``tables`` checked offline (lint +
the loader's own rules), on the pilot packs (handoff W1 G-1, W3 P-1).

The shipped pilot packs bind no ``source: skill`` input, so on the real engine every
rule / lookup / draft step fails "unresolved input_ref": lint now says so. The same packs
with the bindings (``test_s1c_data_support.bound_pilot``) lint clean, and every way a
binding can be wrong is a named finding.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from services.tests.test_s1c_data_support import bound_pilot  # noqa: E402

W1 = "ams-w1-ticket-coordination"
W3 = "ams-w3-finance-reconciliation"
W3_BOUND = ("wf_ams_inc_01_1", "wf_ams_inc_13_1")


@pytest.fixture(scope="module")
def ctx():
    from _pack_lint_context import build_context

    return build_context(library_paths=[], rai_checklist=None)


def _lint(pack, ctx, check=None):
    from pack_lint import lint_pack

    return [f for f in lint_pack(pack, ctx) if check is None or f.check == check]


def _assignees(pack: dict) -> dict:
    return next(t for t in pack["tables"] if t["name"] == "ams_assignee_by_pl")


def _shipped(pack_id):
    from services.runtime.workforce_seed import load_pack

    return load_pack(pack_id)


def test_the_shipped_pilots_are_bound_so_no_unbound_input_is_left(ctx):
    """S1d folded the bindings into the generator / authoring overlays: the FINISHED W1
    and W3 packs (``--finish``) carry every required skill input."""
    for pack_id in (W1, W3):
        assert _lint(_shipped(pack_id), ctx, "data_flow") == [], pack_id


def test_the_bound_pilots_have_no_data_flow_or_table_finding(ctx):
    for pack in (bound_pilot(W1), bound_pilot(W3, W3_BOUND)):
        found = _lint(pack, ctx)
        assert [f for f in found if f.check in ("data_flow", "tables", "schema", "loader")] \
            == [], found


def _w1_step(pack, wf_id, step_id):
    wf = next(w for w in pack["workflows"] if w["id"] == wf_id)
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


@pytest.mark.parametrize(("step", "inputs", "match"), [
    ("s02_transform", {"rows": "${s01_mapping.rows_mapped}", "bogus": 1},
     "input 'bogus' is not declared"),
    ("s02_transform", {"rows": "${s01_mapping.nope}"}, "'nope' is not an output"),
    ("s02_transform", {"rows": "${s04_narrative.text}"}, "does not run before it"),
    ("s02_transform", {"rows": "${nowhere}"}, "names no workflow input, step or table"),
    ("s02_transform", {"rows": "${table.missing}"}, "table 'missing' is not in"),
    ("s02_transform", {"rows": "${item.x}"}, "only in a for_each step"),
    ("s02_transform", {"rows": "${issue_key}"}, "table expected, the binding yields a string"),
    ("s04_narrative", {"context": "${s02_transform.rows_derived}"}, "object expected"),
    ("s02_transform", {"derivations": []}, "is a parameter of column_derive"),
    ("s02_transform", {}, "required input(s) ['rows']"),
])
def test_every_wrong_binding_is_a_named_finding(ctx, step, inputs, match):
    pack = bound_pilot(W1)
    _w1_step(pack, "wf_ams_w1_02", step)["inputs"] = inputs
    messages = [f.message for f in _lint(pack, ctx, "data_flow")]
    assert any(match in m for m in messages), messages


def test_an_mcp_usage_takes_params_not_inputs(ctx):
    pack = bound_pilot(W1)
    _w1_step(pack, "wf_ams_w1_04", "s01_jira_get_issue")["inputs"] = {"issue_key": "AMS-1"}
    assert any("through params, not inputs" in f.message for f in _lint(pack, ctx))


def test_for_each_shape_and_source_are_checked(ctx):
    pack = bound_pilot(W1)
    step = _w1_step(pack, "wf_ams_w1_03", "s02a_jira_add_comment")
    step["for_each"] = {"over": "${s01_jira_search.total}"}
    assert any("yields a number, not a list" in f.message
               for f in _lint(pack, ctx, "data_flow"))
    step["for_each"] = {"over": "${s01_jira_search.issues}", "as": "s01_jira_search"}
    assert any("shadows" in f.message for f in _lint(pack, ctx, "data_flow"))


# ── pack tables ──────────────────────────────────────────────────────────────


def test_a_person_in_a_table_is_refused(ctx):
    pack = bound_pilot(W1)
    _assignees(pack)["rows"][0]["assignee_role"] = "Nguyễn Văn An"
    assert any("looks like a person" in f.message for f in _lint(pack, ctx, "tables"))
    for contact in ("nv.mau@example.com", "0912345678", "012345678901"):
        _assignees(pack)["rows"][0]["assignee_role"] = f"Dev phụ trách {contact}"
        assert _lint(pack, ctx, "tables"), contact


def test_the_pilot_masterdata_is_roles_only():
    from services.runtime.workforce_seed.pack_tables import table_problems

    assert table_problems(bound_pilot(W1)) == []


@pytest.mark.parametrize(("mutate", "match"), [
    (lambda t: t.update(name="Bad-Name"), "name must match"),
    (lambda t: t.update(version="1"), "version must be"),
    (lambda t: t["rows"][0].pop("pl"), "exactly the columns"),
    (lambda t: t["rows"][0].update(pl=3), "is not a string"),
    (lambda t: t.update(rows=t["rows"] * 30), "≤ 500"),
])
def test_table_shape_problems(mutate, match):
    from services.runtime.workforce_seed.pack_tables import table_problems

    pack = bound_pilot(W1)
    mutate(_assignees(pack))
    assert any(match in p for p in table_problems(pack)), table_problems(pack)


def test_bind_tables_replaces_only_whole_table_refs():
    from services.runtime.workforce_seed.data_flow import bind_tables, table_refs

    value = {"reference": "${table.t}", "note": "see ${table.t}", "rows": ["${table.u}"]}
    assert table_refs(value) == ["t", "u"]
    bound = bind_tables(value, {"t": [{"a": "1"}], "u": [{"b": "2"}]})
    assert bound == {"reference": [{"a": "1"}], "note": "see ${table.t}",
                     "rows": [[{"b": "2"}]]}


def test_the_contract_schema_accepts_the_bound_pilot_and_rejects_a_bad_for_each():
    import json

    import jsonschema

    schema = json.loads((ROOT / "contracts/schemas/worker-pack.schema.json").read_text("utf-8"))
    jsonschema.validate(bound_pilot(W1), schema)
    bad = copy.deepcopy(bound_pilot(W1))
    _w1_step(bad, "wf_ams_w1_03", "s02a_jira_add_comment")["for_each"]["over"] = "issues"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)
