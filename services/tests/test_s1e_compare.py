"""digital-worker-factory S1e — TD-1971 N-way comparison + TD-1972 duplicate detection.

* Library: ``keyed_totals_reconcile`` (per-key SUMS of two sources of different grain),
  ``table_union`` (fold the pairwise results) and ``key_duplicate_count`` (rows per key,
  keys with > 1 row flagged) — each on its shipped contract case (same binder +
  interpreter a workflow uses).
* Generator: a read phase of ≥ 3 TABLE sources ⇒ N-1 totals comparisons of consecutive
  sources + N-2 unions; a read row whose condition asks "double?" ⇒ a duplicate count.
* Pilots: INC-05.1 compares RSA ↔ Báo cáo quỹ ↔ Bravo (a Bravo-only difference is now
  caught); INC-16.1 Bước 4.1 "RSA line double" is concluded (it used to match through
  the cartesian join of duplicate keys).
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import aggregate as agg_op
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.skills.contract_trial import ContractTrialError
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
from _pack_from_template_source import CONFIG, load_config  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
W3, TENANT = "ams-w3-finance-reconciliation", "long_chau"
HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
WORKER = {"code": "W9", "name": "Thử nghiệm", "tenant": "fptshop, long_chau",
          "level": "L2 – ghi", "team": "ams", "scope": ""}
NEW = (("library-reconcile", "keyed_totals_reconcile"), ("library-reconcile", "key_duplicate_count"),
       ("library-table", "table_union"))


def _entry(pack_id: str, skill_id: str) -> dict:
    return next(e for e in load_pack(pack_id)["skills"] if e["skill_id"] == skill_id)


# ── library ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("pack_id", "skill_id"), NEW)
def test_each_new_definition_passes_its_contract_case(pack_id, skill_id):
    entry = _entry(pack_id, skill_id)
    case = case_for(entry)
    assert case is not None and case_trial(entry, case)


def test_totals_compare_sums_per_key_before_comparing():
    """Two Bravo vouchers of one type equal ONE fund line total: a per-line join would
    report two rows, a totals comparison one match — and a cartesian duplicate never
    hides a difference."""
    entry = _entry("library-reconcile", "keyed_totals_reconcile")
    case = copy.deepcopy(case_for(entry))
    case["inputs"]["right"] = [{"type": "thu", "amount": 1000000}, {"type": "thu", "amount": 250000},
                               {"type": "chi", "amount": 50000}]
    case["expect"]["reconciled"] = [{"type": "chi", "_match": "match"},
                                    {"type": "thu", "_match": "match"}]
    case.pop("refuse", None)  # left: thu 1 250 000 (2 lines) · chi 50 000
    assert case_trial(entry, case)


def test_a_duplicate_count_that_misses_a_double_fails_its_case():
    entry = copy.deepcopy(_entry("library-reconcile", "key_duplicate_count"))
    entry["spec"]["operations"][2]["params"]["checks"][0]["conditions"][0]["value"] = 2
    with pytest.raises(ContractTrialError, match="duplicates"):
        case_trial(entry, case_for(_entry("library-reconcile", "key_duplicate_count")))


def test_an_empty_source_aggregates_to_no_group_and_a_frame_with_rows_still_fails_loud():
    ctx = OpContext(expr=ExprEngine())
    params = {"group_by": ["type"], "aggregations": [{"field": "amount", "func": "sum",
                                                      "as": "amount"}]}
    out = asyncio.run(agg_op.execute(params, pd.DataFrame([]), ctx))
    assert out.empty and list(out.columns) == ["type", "amount"]
    with pytest.raises(OperationError, match="absent"):
        asyncio.run(agg_op.execute(params, pd.DataFrame([{"kind": "thu", "amount": 1}]), ctx))


# ── generator ─────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _row(wf: str, tt: int, kind: str, system: str, text: str) -> dict:
    return {"worker": "W9", "wf_name": f"Quy trình {wf}", "rw": "Đọc", "team": "ams",
            "wf": wf, "tt": str(tt), "skill": text, "type": kind, "system": system,
            "who": "Agent"}  # naming-ignore: template "Ai làm" value (external data)


def _steps(rows, library, **flow_kw) -> list[dict]:
    flow = flow_mod.Flow(team="ams", cfg=load_config(), **flow_kw)
    tenants = {r["wf"]: ["long_chau"] for r in rows}
    _, pack, _ = build.build_pack(WORKER, rows, tenants, {}, library, "s", "Book-v1", HINTS,
                                  notify_channels=load_config()["notify_channels"], flow=flow)
    return pack["workflows"][0]["definition"]["steps"]


def test_plan_of_a_read_phase_by_its_number_of_table_sources():
    flow = flow_mod.Flow(team="ams", cfg=load_config())
    assert flow_mod.comparison_plan(2, flow) == [("compare", "keyed_reconcile", 0)]
    assert flow_mod.comparison_plan(4, flow) == [
        ("compare", "keyed_totals_reconcile", 0), ("compare", "keyed_totals_reconcile", 1),
        ("compare", "keyed_totals_reconcile", 2), ("union", "table_union", 0),
        ("union", "table_union", 1)]


def test_a_three_source_read_phase_compares_consecutive_pairs_and_folds_them(library):
    """INC-05.1 shape: RSA, Báo cáo quỹ and Bravo are table sources (the attachment is
    not); the unions are generated with their inputs (structure, not authored)."""
    steps = _steps(_pilot_rows("INC-05.1"), library, wf_conditions={"INC-05.1": {
        2: "Báo cáo Bravo khớp Chi tiết đơn hàng và Báo cáo quỹ?"}})
    by_id = {s["id"]: s for s in steps}
    assert [s for s in by_id if s.endswith(("_compare", "_union"))] == [
        "s02d_compare", "s02e_compare", "s02f_union"]
    assert {by_id[i]["skill_ref"]["skill_id"] for i in ("s02d_compare", "s02e_compare")} == \
        {"keyed_totals_reconcile"}
    assert by_id["s02f_union"]["inputs"] == {"first": "${s02d_compare.reconciled}",
                                             "second": "${s02e_compare.reconciled}"}


def test_a_double_condition_adds_a_duplicate_count_after_the_table_source(library):
    rows = _pilot_rows("INC-16.1")
    plain = [s["id"] for s in _steps(rows, library)]
    assert not [i for i in plain if i.endswith("_duplicates")]
    asked = _steps(rows, library, wf_conditions={"INC-16.1": {
        1: "Có line thanh toán bị double trên RSA?"}})
    ids = [s["id"] for s in asked]
    assert ids[:2] == ["s01a_get_order", "s01b_duplicates"]
    assert asked[1]["skill_ref"]["skill_id"] == "key_duplicate_count"


def _pilot_rows(code: str) -> list[dict]:
    """The pilot's template rows (type, system) with their reviewed binding text."""
    from _pack_from_template_source import CATALOG

    bindings = json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"]
    shape = {"INC-05.1": {1: ("fetch", "RSA Thuốc"), 2: ("fetch", "RSA Thuốc"),
                          3: ("mapping", "Jira"), 4: ("detect", "Jira")},
             "INC-16.1": {1: ("reconcile", "RSA Thuốc"), 2: ("reconcile", "Báo cáo quỹ"),
                          3: ("detect", "Jira")}}[code]
    return [_row(code, tt, kind, system, bindings[f"{code}#{tt}"]["skill"])
            for tt, (kind, system) in shape.items()]


# ── pilots on the shared golden engine ───────────────────────────────────────


def _golden(name: str):
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        return run_golden(GOLDEN / f"{name}.jsonl", Path(d),
                          compile_workflows(load_pack(W3), TENANT), tenant=TENANT)


def test_inc05_three_way_catches_a_bravo_only_difference():
    code, scores, _ = _golden("wf_ams_inc_05_1")
    assert code == 0
    case = next(c for c in scores["cases"] if c["id"] == "inc05_bravo_amount_differs_three_way")
    assert case["strict"] and case["kind"] == "pl_pl1"


def test_inc16_rsa_double_line_is_concluded():
    code, scores, _ = _golden("wf_ams_inc_16_1")
    assert code == 0
    case = next(c for c in scores["cases"] if c["id"] == "inc16a_rsa_double_line_pl1_payment")
    assert case["strict"]


def test_without_the_third_source_inc05_misses_the_bravo_difference(tmp_path):
    """Red-on-revert of the pilot: the old 2-way shape (RSA ↔ BCQ only) concludes Data."""
    pack = copy.deepcopy(load_pack(W3))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_05_1")
    steps = wf["definition"]["steps"]
    wf["definition"]["steps"] = [s for s in steps if s["id"] not in ("s02e_compare", "s02f_union")]
    mapping = next(s for s in wf["definition"]["steps"] if s["id"] == "s03_mapping")
    mapping["inputs"]["rows"] = "${s02d_compare.reconciled}"
    mapping["depends_on"] = ["s02d_compare"]
    code, scores, _ = run_golden(GOLDEN / "wf_ams_inc_05_1.jsonl", tmp_path,
                                 compile_workflows(pack, TENANT), tenant=TENANT)
    case = next(c for c in scores["cases"] if c["id"] == "inc05_bravo_amount_differs_three_way")
    assert code == 1 and not case["strict"]
