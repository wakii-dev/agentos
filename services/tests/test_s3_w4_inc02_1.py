"""INC-02.1 on Web/App FPTShop promotions + Portal Promotion + order/payment reads through aegis
(spec ams-inc-02-1-aegis R-1..R-8, AD-1..AD-5)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_1"
TENANT = "fptshop"
CONCLUSIONS = {
    "payment_error_logged",
    "input_unresolved",
    "promo_not_found",
    "promo_not_loaded_on_web",
    "promo_condition_mismatch",
    "config_ok",
}


def _lines(name: str) -> list[dict]:
    return [json.loads(x) for x in (GOLDEN / name).read_text(encoding="utf-8").splitlines() if x]


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in _lines(f"{WF}.jsonl")[1:]}


def _steps(pack: dict) -> dict[str, dict]:
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run_golden(tmp_path, mutate=None):
    pack = copy.deepcopy(load_pack(PACK_ID))
    if mutate:
        mutate(_steps(pack))
    code, scores, engine = run_golden(
        GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, TENANT), tenant=TENANT
    )
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}, engine


def test_the_golden_covers_all_conclusions_and_no_media_with_zero_writes():
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    config = _lines(f"{WF}.jsonl")[0]["golden_config"]
    assert config["workflow_id"] == f"{WF}.{TENANT}" and config["synthetic"] is True
    assert set(config["mock_servers"]) == {
        "ict-order-read",
        "ict-payment-read",
        "ict-product-read",
        "ict-product-search",
        "ict-promotion-read",
        "jira-requester-read",
    }
    cases = _cases()
    assert len(cases) == 11
    seen = {
        c["expect"]["decisions"]["outputs.s08a_detect.decisions"][0]["check_id"]
        for c in cases.values()
        if "outputs.s08a_detect.decisions" in c["expect"]["decisions"]
    }
    assert seen == CONCLUSIONS
    assert {c["kind"] for c in cases.values()} == CONCLUSIONS | {"no_media", "missing_inputs"}
    assert all(c["expect"]["decisions"]["writes"] == 0 for c in cases.values())


def test_broken_golden_fails(tmp_path):
    code, _scores, _engine = run_golden(
        GOLDEN / f"{WF}_broken.jsonl",
        tmp_path,
        compile_workflows(load_pack(PACK_ID), TENANT),
        tenant=TENANT,
    )
    assert code == 1


def test_no_legacy_mock_steps_and_no_approval_step():
    steps = _steps(load_pack(PACK_ID))
    text = json.dumps(list(steps.values()))
    assert "fptshop-web" not in text and "mcp_promotion_get_promotion" not in text
    assert "s02_approval" not in steps
    assert "s08c_evidence" in steps and steps["s08c_evidence"]["skill_ref"]["skill_id"] == "table_evidence_image"


def test_removing_media_guard_breaks_no_media_case(tmp_path):
    def _drop_guard(steps: dict[str, dict]) -> None:
        steps["s04a_get_products_by_skus"]["guard"] = "s00c_inputs_extract.rows_derived.0.need_lookup"

    code, failed, _ = _run_golden(tmp_path, _drop_guard)
    assert code == 1 and "inc021_no_media_degraded" in failed


def test_removing_handoff_guard_breaks_config_ok_case(tmp_path):
    def _drop_handoff_guard(steps: dict[str, dict]) -> None:
        steps["s08e_handoff"]["guard"] = "s00b_media_check.rows_derived.0.has_media"

    code, failed, _ = _run_golden(tmp_path, _drop_handoff_guard)
    assert code == 1 and "inc021_config_ok_sku" in failed


def test_removing_reply_handoff_guard_breaks_error_case(tmp_path):
    def _drop_reply_guard(steps: dict[str, dict]) -> None:
        steps["s08f_handoff"]["guard"] = "s00b_media_check.rows_derived.0.has_media"

    code, failed, _ = _run_golden(tmp_path, _drop_reply_guard)
    assert code == 1 and "inc021_promo_not_loaded_on_web" in failed


def test_sso_relogin_on_variant_degrades_instead_of_input_unresolved():
    steps = _steps(load_pack(PACK_ID))
    facts = steps["s07c_facts"]
    assert facts["inputs"]["rows"][0]["variant_error"] == "${s04b_get_product_variant.tool_error?}"
    detect = steps["s08a_detect"]
    assert "not s07c_facts.rows_derived.0.lookup_blocked" in detect["guard"]
    assert any("lookup_blocked" in c["when"] for c in detect["degrade_when_skipped"]["cases"])
