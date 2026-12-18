"""#2086 SR-02.1 VAC (VADS): the ticket gate. The order code and the «Mô tả» of a real VADS ticket are read by DATA rows of
``ams_required_fields[SR-02.1-VAC]`` through the two shared line-value steps (W1 ``s03l_line_values`` = SR-23.3 W2
``s00l_line_values``), the shared check ``ams_ticket_required_check@1.2.0`` and the three consumers (gate, W1 value step, W2 facts).

Red when reverted: dropping the generic ``values`` expression (a later non-matching rule overwrites an earlier match / a fallback
rule cannot be told from a labelled one) breaks the vectors; dropping the ``tier`` projection puts the fallback row into the gate.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.tests._ams_required_check import required_check
from services.tests._vac_tickets import A, B, VECTORS, wiki
from services.tests._pack_step_params import effective_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1, W2 = PACKS / "ams-w1-ticket-coordination.json", PACKS / "ams-w2-order-payment-investigation.json"
VAC = "SR-02.1-VAC"
#: the shared expressions BEFORE #2086 (10801aa3): the equivalence baseline and the red-when-reverted mutant
OLD_VALUES = "dict([[r['field'], col['line_matches'][i][0] if len(col['line_matches'][i]) == 1 else ''] for i, r in enumerate(col['line_rules'])])"
OLD_REQUIRED = ("[dict([[k, r[k]] for k in r] + [['pattern', ''], ['line_pattern', r['pattern']]]) if r in col['line_rules'] else r "
                "for r in (col['required'] or []) if r['use_case'] == col['use_case']]")


def _load(path):
    return json.loads(path.read_text("utf-8"))


def _w1_steps():
    wf = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")
    return {s["id"]: s for s in effective_steps(wf["definition"]["steps"])}


def _table(name):
    return next(t for t in _load(W1)["tables"] if t["name"] == name)


def _derive(step, rows, params=None):
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    return asyncio.run(derive_column.execute(params or step["params"], pd.DataFrame(rows), OpContext(expr=ExprEngine()))).to_dict("records")


def _mutant(step, **exprs):
    params = json.loads(json.dumps(step["params"]))
    for d in params["derivations"]:
        d["expr"] = exprs.get(d["as"], d["expr"])
    return params


def gate_facts(tickets, use_case=VAC, mutant=None, required=None):
    """Run the W1 line step, common completeness check and final value step."""
    steps = _w1_steps()
    required = _table("ams_required_fields")["rows"] if required is None else required
    rows = [dict(use_case=use_case, required=required, summary=t.get("summary", ""), description=t.get("description", ""),
                 comments=t.get("comments", []), reporter="sangpt19", reporter_name="", supplied="", excluded_indexes="") for t in tickets]
    pre = _derive(steps["s03l_line_values"], rows, mutant)
    gate = required_check([dict(use_case=use_case, required=p["required"], provided={"order_code": p["order_code"]}, description=r["description"],
                                summary=r["summary"], comments=r["comments"], attachments=[], agent_comment_times=[]) for p, r in zip(pre, rows, strict=True)])
    evidence = _table("ams_line_evidence")["rows"]
    guard = _derive(steps["s03g_order_guard"], [dict(evidence=evidence, line_matches=p["line_matches"], line_rules=p["line_rules"],
                                                     line_text=p["line_text"], order_code_in=p["order_code"], use_case=p["use_case"]) for p in pre])
    vals = _derive(steps["s03r_required_values"], [dict(rules=g["rules"], initial_present=g["present"], provided=g["provided"], text=g["text"],
                                                        ticket_raw=g["ticket_raw"], guard_list=q["order_list"])
                                                   for g, q in zip(gate, guard, strict=True)])
    return pre, vals


def run_gate(tickets, use_case=VAC, mutant=None, required=None):
    pre, vals = gate_facts(tickets, use_case, mutant, required)
    return [(p["order_code"], v["present"], v["values"]) for p, v in zip(pre, vals, strict=True)]


def _wrong(got):
    return [name for (name, _t, code, desc), (c, present, values) in zip(VECTORS, got, strict=True)
            if c != code or values.get("order_code", "") != code or present[0] != (1 if code else 0) or (desc is not None and present[1] != desc)]


def test_every_real_shaped_vaccine_ticket_yields_its_code_and_its_description_bit():
    multiple = {
        "no_so_row_two_codes_in_description", "so_row_plus_other_code_in_description",
        "so_cell_two_codes_comma", "so_cell_two_codes_jira_break", "km_code_plus_two_orders",
        "old_template_two_codes_newline",
    }
    _, facts = gate_facts([ticket for _, ticket, _, _ in VECTORS])
    for (name, _, code, desc), fact in zip(VECTORS, facts, strict=True):
        if name in multiple:
            assert fact["order_codes"] == [A, B] and fact["values"]["order_code"] == A, name
        else:
            assert fact["order_codes"] is None and fact["values"]["order_code"] == code, name
        assert fact["present"][0] == int(bool(code) or name in multiple), name
        assert desc is None or fact["present"][1] == desc, name


def _label_and_fallback_rules():
    """SR-02.2 VAC still uses the original labelled and fallback grammar from #2086."""
    return [r for r in _table("ams_required_fields")["rows"]
            if r["use_case"] == "SR-02.2-VAC" and not r["pattern"].startswith("(?s)\\A")]


def test_the_old_expressions_get_vaccine_tickets_wrong_so_the_generic_ones_are_what_these_vectors_pin():
    steps = _w1_steps()
    tickets = [t for _n, t, _c, _d in VECTORS]
    old_values = _wrong(run_gate(tickets, use_case="SR-02.2-VAC", required=_label_and_fallback_rules(),
                                 mutant=_mutant(steps["s03l_line_values"], values=OLD_VALUES)))
    assert "so_row_plus_other_code_in_description" in old_values, old_values  # the empty fallback rule overwrites the labelled match
    old_required = _wrong(run_gate(tickets, use_case="SR-02.2-VAC", required=_label_and_fallback_rules(),
                                   mutant=_mutant(steps["s03l_line_values"], required=OLD_REQUIRED)))
    assert {"no_code_at_all", "only_tk_code", "so_cell_two_codes_comma"} <= set(old_required), old_required  # the fallback row is a third rule: a ticket with no usable code is read as complete


def test_the_fallback_row_never_reaches_the_gate_only_the_labelled_row_and_the_description_do():
    steps = _w1_steps()
    rules = _label_and_fallback_rules()
    (pre,) = _derive(steps["s03l_line_values"], [dict(use_case="SR-02.2-VAC", required=rules, summary="", description=wiki("58032873381795656441390"),
                                                       comments=[], reporter="sangpt19", reporter_name="", supplied="", excluded_indexes="")])
    assert [(r["field"], r["tier"]) for r in pre["required"]] == [("order_code", ""), ("description", "")]
    assert [(r["field"], r["tier"]) for r in rules] == [
        ("order_code", ""), ("order_code", "fallback"), ("description", "")]
    leaked = _derive(steps["s03l_line_values"], [dict(use_case="SR-02.2-VAC", required=rules, summary="", description="x", comments=[],
                                                       reporter="a", reporter_name="", supplied="", excluded_indexes="")],
                     _mutant(steps["s03l_line_values"], required=OLD_REQUIRED))
    assert len(leaked[0]["required"]) == 3  # without the tier projection the fallback row would be a third rule


def test_a_later_non_matching_rule_no_longer_overwrites_an_earlier_match():
    steps = _w1_steps()
    rules = [dict(use_case="X", field="f", label="l", pattern="(?P<line_value>a1)", source="text", ask="", tier=""),
             dict(use_case="X", field="f", label="l", pattern="(?P<line_value>zz)", source="text", ask="", tier="")]
    row = dict(use_case="X", required=rules, summary="a1", description="", comments=[], reporter="r", reporter_name="", supplied="", excluded_indexes="")
    assert _derive(steps["s03l_line_values"], [row])[0]["values"] == {"f": "a1"}
    assert _derive(steps["s03l_line_values"], [row], _mutant(steps["s03l_line_values"], values=OLD_VALUES))[0]["values"] == {"f": ""}


def test_every_row_of_the_table_has_the_tier_column_and_every_pattern_fits_the_expression_limit():
    t = _table("ams_required_fields")
    assert [c["name"] for c in t["columns"]][-3:] == ["max_values", "ask_over", "tier"]
    assert all(set(r) == {c["name"] for c in t["columns"]} for r in t["rows"])
    # #2848: the one `optional` row is INC-11.1 · ticket_code (W1-01 does not ask for it); every other row stays untiered
    assert [(r["use_case"], r["field"]) for r in t["rows"] if r["tier"] == "optional"] == [("INC-11.1", "ticket_code")]
    # #2919: the one `any_of` group is SR-09.1 · system (link OR attached image)
    assert [(r["use_case"], r["field"]) for r in t["rows"] if r["tier"] == "any_of"] == [("SR-09.1", "system")] * 2
    assert {r["tier"] for r in t["rows"] if r["use_case"] not in (VAC, "SR-02.2-VAC", "SR-02.3-VAC") and r["tier"] not in ("optional", "any_of")} == {""}  # #2087: SR-02.2-VAC carries the same tiers
    assert all(len(r["pattern"]) <= 200 for r in t["rows"] if r["use_case"] == VAC)
    assert {r["source"] for r in t["rows"]} <= {"text", "image_attachment", "media_attachment", "template_attachment"}


def _corpus():
    from services.tests.test_ams_2554_sr233_order_lookup import ORDER_RULE_CASES

    out = [dict(summary="", description=text, comments=comments) for text, comments, *_ in ORDER_RULE_CASES.values()]
    return out + [t for _n, t, _c, _d in VECTORS]


@pytest.mark.parametrize("use_case", sorted({r["use_case"] for r in _table("ams_required_fields")["rows"] if r["use_case"] not in (VAC, "SR-02.2-VAC", "SR-02.3-VAC")}))
def test_the_generic_expressions_equal_the_old_ones_on_every_existing_use_case(use_case):
    steps = _w1_steps()
    old = _mutant(steps["s03l_line_values"], values=OLD_VALUES, required=OLD_REQUIRED)
    rows = [dict(use_case=use_case, required=_table("ams_required_fields")["rows"], summary=t.get("summary", ""), description=t.get("description", ""),
                 comments=t.get("comments", []), reporter="requester", reporter_name="", supplied=s, excluded_indexes="")
            for t in _corpus() for s in ("", "58000000000000000000123")]
    new_out, old_out = _derive(steps["s03l_line_values"], rows), _derive(steps["s03l_line_values"], rows, old)
    for a, b in zip(new_out, old_out, strict=True):
        assert (a["values"], a["order_code"], a["required"]) == (b["values"], b["order_code"], b["required"])


def test_w1_and_the_sr233_w2_copies_of_the_line_value_step_stay_identical():
    w2 = next(w for w in _load(W2)["workflows"] if w["id"] == "wf_ams_sr_23_3")
    vac = next(w for w in _load(W2)["workflows"] if w["id"] == "wf_ams_sr_02_1_vac")
    w1_params = _w1_steps()["s03l_line_values"]["params"]
    for wf in (w2, vac):
        assert next(s for s in wf["definition"]["steps"] if s["id"] == "s00l_line_values")["params"] == w1_params
