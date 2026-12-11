"""#2077 — spec ams-sr-22-3-aegis R-1 / AD-6 / AD-7 (OQ-4): W1 routes a TADS e-invoice ticket
to SR-22.3 (``wf_ams_sr_22_3``) without taking FADS tickets (SR-02.1; FADS HĐĐT is SR-23.3 since #2085).

AD-7 is generic DATA + one expression: ``ams_use_case_keywords.project`` ("" = every project,
the old behaviour); W1-01 ``s07a_project_key.kw_hit_rules`` counts a rule only when its project
is blank or equals the ticket's ``project_key``. No use-case code anywhere.

Offline, no DB: the pack's own ``s07a_project_key`` runs through the real ``column_derive``
operation (``operations.derive_column`` + ``ExprEngine``), as the engine does.

Red when the project filter is reverted: every routing test below (with the filter gone the
same e-invoice words score SR-02.1 and SR-22.3 alike on every project).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_steps

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
W1_01, SR223, SR021 = "wf_ams_w1_01", "wf_ams_sr_22_3", "wf_ams_sr_02_1"
EINVOICE = "[RSA] Nhờ kiểm tra log cấp phát hoá đơn điện tử cho đơn 99001000000000000000001"


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _table(name: str, pack: dict | None = None) -> dict:
    return next(t for t in (pack or _pack())["tables"] if t["name"] == name)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    wf = next(w for w in (pack or _pack())["workflows"] if w["id"] == W1_01)
    return {s["id"]: s for s in effective_steps(wf["definition"]["steps"])}


def _derived(key: str, text: str, rules: list[dict] | None = None,
             step: dict | None = None, **ticket_fields) -> dict:
    """``s07a_project_key`` on one synthetic ticket — the pack's derivations, real op."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = step or _steps()["s07a_project_key"]
    rules = _table("ams_use_case_keywords")["rows"] if rules is None else rules
    row = {"key": key, "text": text, "use_case_code": "", "target_user": "",
           "comments": None, "attachments": None, "kw_rules": rules,
           "form_labels": _table("ams_form_labels")["rows"], **ticket_fields}
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _route(key: str, text: str, **kw) -> str:
    return _derived(key, text, **kw)["use_case"]


def _unfiltered_step() -> dict:
    """``s07a_project_key`` with the AD-7 project filter removed (the pre-#2077 expression)."""
    step = json.loads(json.dumps(_steps()["s07a_project_key"]))
    d = next(d for d in step["params"]["derivations"] if d["as"] == "kw_hit_rules")
    d["expr"] = ("[r for r in (col['kw_rules'] or []) if len(r['all_of'] or []) > 0 and "
                 "len([t for t in r['all_of'] if not regex_match(col['text'], t)]) == 0]")
    return step


# ── AD-7: the generic project filter ─────────────────────────────────────────

def test_keyword_table_declares_project_and_every_row_carries_it():
    from services.runtime.workforce_seed.pack_tables import table_problems

    pack = _pack()
    assert table_problems(pack) == []
    table = _table("ams_use_case_keywords", pack)
    assert {"name": "project", "type": "string"} in table["columns"]
    assert all(isinstance(r.get("project"), str) for r in table["rows"])
    assert tuple(map(int, table["version"].split("."))) >= (1, 3, 0)


def test_kw_hit_rules_reads_the_project_derived_before_it():
    names = [d["as"] for d in _steps()["s07a_project_key"]["params"]["derivations"]]
    assert names.index("project_key") < names.index("kw_hit_rules")
    expr = next(d["expr"] for d in _steps()["s07a_project_key"]["params"]["derivations"]
                if d["as"] == "kw_hit_rules")
    assert "col['project_key']" in expr and "'project' in r" in expr


#: synthetic TADS ticket texts; unfiltered, FADS rows score on each of them (the OQ-4 problem)
TADS_TEXTS = [
    # unfiltered: SR-23.3's FADS rows score 0.25 (problem row 0.05 since #2085 review P2-7) < SR-22.3
    "Đơn 99001000000000000000005 chưa có hoá đơn điện tử",
    # unfiltered: SR-23.1's FADS time row (1.81, #2552) outweighs SR-22.3. #2132: «log thao tác» on TADS is
    # SR-22.1's row now — a ticket that asks HĐĐT AND log thao tác ties SR-22.1 / SR-22.3
    # (test_ams_2132_sr221_pack), so it is not in this list
    "Nhờ xem thời gian tạo và hoàn tất của đơn, hoá đơn điện tử",
]
FADS_TEXTS = [
    "Đơn 99001000000000000000006 chưa có hoá đơn điện tử",  # unfiltered: tie ⇒ no route
]


@pytest.mark.parametrize("text", TADS_TEXTS)
def test_tads_einvoice_ticket_routes_to_sr_22_3(text):
    assert _route("TADS-1", text) == "SR-22.3"
    hit = {r["use_case"] for r in _derived("TADS-1", text)["kw_hit_rules"]}
    unscoped = {r["use_case"] for r in _derived("TADS-1", text, step=_unfiltered_step())["kw_hit_rules"]}
    assert hit == {"SR-22.3"}
    assert unscoped - hit  # red when reverted: unscoped, FADS rules score on a TADS ticket (OQ-4)


def test_unscoped_fads_rules_take_a_tads_ticket_from_sr_22_3():
    assert _route("TADS-1", TADS_TEXTS[1], step=_unfiltered_step()) != "SR-22.3"  # the OQ-4 problem


@pytest.mark.parametrize("text", [
    EINVOICE,
    "Khách không xuất hóa đơn được, nhờ xem thông tin xuất hoá đơn của đơn hàng",
    "NV nào sửa tên đơn vị mua trên HĐĐT của đơn 99001000000000000000002?",
    "User nào thêm MST công ty vào HĐ của đơn 99001000000000000000007",
])
def test_template_keywords_route_a_tads_ticket_to_sr_22_3(text):
    assert _route("TADS-1", text) == "SR-22.3"


@pytest.mark.parametrize("text,owner", [(FADS_TEXTS[0], "SR-23.3"),  # #2085: FADS HĐĐT → SR-23.3
    ("Nhờ kiểm tra đơn hàng: hoá đơn điện tử và log thao tác của đơn 99001000000000000003", "SR-23.1")])  # #2126
def test_fads_ticket_with_the_same_text_stays_on_fads_use_cases(text, owner):
    col = _derived("FADS-7", text)
    assert col["use_case"] == owner
    assert "SR-22.3" not in {r["use_case"] for r in col["kw_hit_rules"]}
    # red when reverted: unscoped, SR-22.3's TADS rules score on FADS too
    assert "SR-22.3" in {r["use_case"] for r in
                        _derived("FADS-7", text, step=_unfiltered_step())["kw_hit_rules"]}


def test_another_project_counts_neither_scoped_use_case():
    col = _derived("VADS-3", EINVOICE)
    hit = {r["use_case"] for r in col["kw_hit_rules"]}
    assert not hit & {"SR-23.3", "SR-22.3"}  # #2085: the FADS e-invoice rows are SR-23.3's
    assert col["use_case"] not in ("SR-23.3", "SR-22.3")
    unfiltered = {r["use_case"] for r in
                  _derived("VADS-3", EINVOICE, step=_unfiltered_step())["kw_hit_rules"]}
    assert {"SR-23.3", "SR-22.3"} <= unfiltered  # red when reverted


def test_a_blank_project_rule_still_counts_on_every_project():
    """Regression: "" (and a row without the key) = every project, as before #2077."""
    rules = [{"use_case": "X-1", "all_of": ["(?i)mẫu\\ chung"], "weight": 1, "project": ""},
             {"use_case": "X-2", "all_of": ["(?i)riêng\\ một"], "weight": 1},
             {"use_case": "X-3", "all_of": ["(?i)mẫu\\ chung"], "weight": 5, "project": "QADS"}]
    for key in ("TADS-1", "FADS-1", "VADS-1"):
        assert _route(key, "câu mẫu chung", rules=rules) == "X-1", key
        assert _route(key, "riêng một việc", rules=rules) == "X-2", key
    assert _route("QADS-1", "câu mẫu chung", rules=rules) == "X-3"


def test_existing_tads_routes_are_unchanged_by_the_filter():
    """Every rule with a blank project scores exactly as before on a TADS ticket."""
    blank = [r for r in _table("ams_use_case_keywords")["rows"] if r["project"] == ""]
    for text in ("Đơn huỷ chưa hoàn tiền 99001000000000000004",
                 "Thanh toán online nhưng chưa đẩy đơn về shop"):
        assert _route("TADS-1", text, rules=blank) == \
            _route("TADS-1", text, rules=blank, step=_unfiltered_step())


# ── data rows (R-1, AD-6) ─────────────────────────────────────────────────────

def test_einvoice_rows_are_scoped_sr_23_1_fads_sr_22_3_tads():
    rows = _table("ams_use_case_keywords")["rows"]
    # #2126 (T-2): the three FADS rows that named SR-02.1 now name SR-23.1; SR-02.1 (project VADS in the AMS sheet) has none
    assert {r["project"] for r in rows if r["use_case"] == "SR-23.1"} == {"FADS"}
    assert not [r for r in rows if r["use_case"] == "SR-02.1"]
    sr223 = [r for r in rows if r["use_case"] == "SR-22.3"]
    assert sr223 and {r["project"] for r in sr223} == {"TADS"}
    assert {r["weight"] for r in sr223} <= {1, 0.25}
    assert all(all(p.startswith("(?i)") for p in r["all_of"]) for r in sr223)


def test_route_fields_and_dispatch_carry_sr_22_3():
    pack = _pack()
    routes = _table("ams_use_case_routes", pack)
    assert {"use_case": "SR-22.3", "workflow_id": SR223, "needs_confirmation": 0, "concludes": True} in routes["rows"]
    assert tuple(map(int, routes["version"].split("."))) >= (1, 3, 0)
    fields = _table("ams_use_case_fields", pack)
    assert {"project": "TADS", "use_case": "SR-22.3", "pl": "", "epic": "", "assignee": "",
            "monitor_only": True, "monitor_ams_required": False,
            "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False} in fields["rows"]  # + ack_comment (#2841), required_in_use_case (#2798)
    assert tuple(map(int, fields["version"].split("."))) >= (1, 5, 0)
    allowed = _steps(pack)["s07c_action"]["params"]["allowed_targets"]
    assert SR223 in allowed and SR021 in allowed and len(allowed) == len(set(allowed))


def test_w1_01_version_bumped_with_its_tables():
    wf = next(w for w in _pack()["workflows"] if w["id"] == W1_01)
    assert tuple(map(int, wf["version"].split("."))) >= (1, 32, 0)
