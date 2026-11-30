"""Offline replay of the SR-23.3 order rule through the real steps (#2556): line step, order guard, required gate,
W1 value step and W2 ticket facts. Test helper only: it reads the steps from the packs and adds nothing of its own."""
from __future__ import annotations

import json
from copy import deepcopy

from services.tests import test_ams_2077_sr223_routing as routing
from services.tests import test_ams_2085_sr233_pack as pack
from services.tests import test_ams_2554_sr233_order_lookup as base
from services.tests._ams_required_check import required_check

N, X, V = "31438106119179359339316", "31438106119179359339317", "12345678901234567890123"
REST = base.REST
UC = "SR-23.3"


def evidence_rows(use_case: str = UC) -> list[dict]:
    return [r for r in pack._table("ams_line_evidence")["rows"] if r["use_case"] == use_case]


def whole(first: str) -> str:
    return f"{first}\n{REST}"


def steps(stage: str) -> dict:
    """W1 = the W1-01 steps; W2 = the SR-23.3 steps under the W1 names."""
    if stage == "W1":
        return routing._steps()
    s = pack._steps()
    return {**s, "s03l_line_values": s["s00l_line_values"], "s03g_order_guard": s["s00g_order_guard"],
            "s03r_required": s["s00r_required"]}


def flow(text: str, comments=(), *, stage: str = "W1", evidence=None, guard=None, provided_ref=None, use_case: str = UC) -> dict:
    """evidence=None -> the pack rows; [] -> no rows (= the behaviour before #2556); guard=None -> the pack step."""
    st = steps(stage)
    rows = [r for r in pack._table("ams_required_fields")["rows"] if r["use_case"] == use_case]
    row = dict(use_case=use_case, required=rows, provided={}, description=text, summary="",
               comments=[{"body": c, "author": "requester", "created": "2026-11-26T00:00:00Z"} for c in comments],
               attachments=[], agent_comment_times=[])
    (pre,) = base._derive(st["s03l_line_values"], [dict(reporter="requester", reporter_name="", supplied="", excluded_indexes="", **row)])
    ev = evidence_rows(use_case) if evidence is None else evidence
    g = guard if guard is not None else st["s03g_order_guard"]
    (out,) = base._derive(g, [dict(use_case=use_case, line_text=pre["line_text"], line_rules=pre["line_rules"],
                                   line_matches=pre["line_matches"], order_code_in=pre["order_code"], evidence=ev)])
    ref = provided_ref or st["s03r_required"]["inputs"]["rows"][0]["provided"]["order_code"]
    code = out["order_code"] if "order_guard" in ref else pre["order_code"]     # what the gate binding reads
    (gate,) = required_check([dict(row, required=pre["required"], provided={"order_code": code})])
    r = dict(rules=gate["rules"], initial_present=gate["present"], text=gate["text"], ticket_raw=gate["ticket_raw"],
             provided=gate["provided"])
    (w1,) = base._derive(routing._steps()["s03r_required_values"], [r])
    s00b = pack._steps()["s00b_ticket_facts"]
    pats = {k: s00b["inputs"]["rows"][0][k] for k in ("number_date", "date_label")}
    (w2,) = base._derive(s00b, [dict(r, key=gate["key"], incoming_so="", monitor_email_raw="monitor@mock.example",
                                     ticket_error="", **pats)])
    bits = "".join(map(str, gate["present"]))
    return dict(gate=bits, w1="".join(map(str, w1["present"])), w1_code=w1["values"].get("order_code", ""),
                w2="".join(map(str, w2["present"])), w2_code=w2["code"], ready=w2["ready"])


def verdict(res: dict) -> tuple[str, str]:
    """(bits, order code) once the gate, the W1 values and the W2 facts agree; raises when they do not."""
    assert res["gate"] == res["w1"] == res["w2"], res
    assert res["w1_code"] == res["w2_code"], res
    return res["gate"], res["w1_code"]


def with_guard_exprs(stage: str, **replace: str) -> dict:
    """A copy of the guard step with the named derivation expressions replaced (mutants)."""
    g = deepcopy(steps(stage)["s03g_order_guard"])
    for d in g["params"]["derivations"]:
        if d["as"] in replace:
            d["expr"] = replace[d["as"]]
    return g
