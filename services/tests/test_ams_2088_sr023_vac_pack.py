"""#2088 SR-02.3 VAC (VADS): the e-invoice check of a vaccine order, wf_ams_sr_02_3_vac 1.2.0.

Kiểm tra xuất hoá đơn điện tử đơn tiêm chủng: đọc đơn (vac-order-check-read) rồi hoá đơn của cùng mã
(lc-rsa-order-invoice-read) bằng SSO Monitor. Chính thức / nháp / chưa có ⇒ W1-02 PL Vaccine, comment theo câu
mẫu AMS + ảnh; không thấy đơn ⇒ W1-04 câu mẫu 4; hệ thống không trả hoá đơn (404 = chưa có HĐ, 500, …; đọc mềm
1.1.0) ⇒ W1-02 nhờ team kiểm hoá đơn trên RSA, không ảnh; lỗi đăng nhập / không xác định ⇒ dừng trung tính.

Red when reverted: each mutant below breaks exactly the golden cases of its rule.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1, W2 = PACKS / "ams-w1-ticket-coordination.json", PACKS / "ams-w2-order-payment-investigation.json"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_sr_02_3_vac.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_sr_02_3_vac.jsonl"
FIX = ROOT / "tools/mcp_mock/fixtures"
WF, TENANT, UC = "wf_ams_sr_02_3_vac", "long_chau", "SR-02.3-VAC"


def _load(path):
    return json.loads(Path(path).read_text("utf-8"))


def _wf(pack=None, wid=WF):
    return next(w for w in (pack or _load(W2))["workflows"] if w["id"] == wid)


def _steps(pack=None):
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _table(pack, name):
    return next(t for t in pack["tables"] if t["name"] == name)


def _score(path, tmp, pack=None):
    definitions = compile_workflows(pack or _load(W2), TENANT)
    with _platform_evidence_filenames():
        return run_golden(path, Path(tmp), definitions, tenant=TENANT)[:2]


def _failing(pack):
    with TemporaryDirectory() as tmp:
        _, scores = _score(GOLDEN, tmp, pack)
    return sorted(c["id"] for c in scores["cases"] if not c["strict"])


def _mutant(step_id, as_, old, new):
    pack = _load(W2)
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == step_id)
    d = next(d for d in step["params"]["derivations"] if d["as"] == as_)
    assert old in d["expr"], (as_, old)
    d["expr"] = d["expr"].replace(old, new)
    return pack


def test_the_finished_workflow_is_the_fragment_scoped_to_long_chau():
    pack = _load(W2)
    assert _wf(pack) == _load(FRAGMENT)["workflow"] and _wf(pack)["version"] == "1.3.1"
    assert pack["deployment"]["workflow_tenants"][WF] == ["long_chau"]
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert WF in _load(PACKS / "authoring/ams-w2-order-payment-investigation.json")["include_workflows"]


def test_both_reads_are_the_monitor_sso_and_read_only():
    d = _wf()["definition"]
    assert d["mcp_server_strategies"]["vac-order-check-read"] == "item_actor_sso"
    assert d["mcp_server_strategies"]["lc-rsa-order-invoice-read"] == "item_actor_sso"
    s = _steps()
    assert s["s02a_get_order_invoice"]["for_each"]["actor_from"] == "${invoice.monitor_email}"
    assert s["s02a_get_order_invoice"]["skill_ref"] == {
        "skill_id": "mcp_lc_rsa_order_invoice_read_get_order_invoice", "version": "1.1.0"}  # the soft read / đọc mềm
    skills = {x["skill_ref"]["skill_id"] for x in s.values()}
    assert not any(re.search(r"jira_(add_comment|update|transition)", k) for k in skills)  # UC never writes Jira


def test_one_conclusion_hand_off_to_w102_and_one_reply_to_w104():
    s = _steps()
    hand = [x for x in s.values() if x["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [h["params"]["target_workflow"] for h in hand] == ["wf_ams_w1_02", "wf_ams_w1_04"]
    w102 = s["s03e_handoff"]["params"]
    assert w102["single_card"] and w102["item_key"] == "${issue_key}:conclusion"
    assert all(isinstance(v, str) and v.startswith("${") or v is True for v in w102["handoff_inputs"].values())
    assert "{assignee}" in json.dumps(s["s03d_ticket_text"], ensure_ascii=False)  # W1-02 tags the assignee


def test_conclusion_rows_are_five_vads_rows_and_no_other_row_changed():
    rows = _table(_load(W2), "ams_w2_conclusions")["rows"]
    base_rows = [r for r in rows if r["use_case"] == UC]
    assert {r["conclusion"]: (r["pl"], r["team"]) for r in base_rows} == {
        "invoice_issued": ("Vaccine", "rsa_vaccine"), "invoice_draft": ("Vaccine", "rsa_vaccine"),
        "invoice_none": ("Vaccine", "rsa_vaccine"), "invoice_unread": ("Vaccine", "rsa_vaccine"),
        "order_not_found": ("", "")}
    # 1.64.0 (#2088): the unread row is invoice_none's twin, no key collides / dòng mới = bản sao invoice_none, không trùng khoá
    unread, none = (next(r for r in base_rows if r["conclusion"] == c) for c in ("invoice_unread", "invoice_none"))
    assert unread == {**none, "conclusion": "invoice_unread"}
    keys = [(r["use_case"], r["project"], r["conclusion"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert _table(_load(W2), "ams_w2_conclusions")["version"] == "1.67.0"
    overlay = next(t for t in _load(PACKS / "authoring/ams-w2-order-payment-investigation.json")["pack"]["tables"]
                   if t["name"] == "ams_w2_conclusions")
    assert overlay["version"] == "1.67.0" and unread in overlay["rows"]


def test_nothing_shown_reads_a_buyer_field_the_search_code_or_technical_words():
    text = json.dumps(_wf()["definition"]["steps"], ensure_ascii=False)
    # Only these invoice fields are read / Chỉ đọc các trường hoá đơn này (không người mua, không mã tra cứu)
    read = set(re.findall(r"s02a_get_order_invoice\.items\.0\.(\w+)", text))
    assert read == {"invoiceDate", "form", "orderCode", "invoiceType", "numBill", "status", "symBill", "typeBill",
                    "tool_error"}  # tool_error = the soft read's reason, never shown / lý do đọc mềm, không hiển thị
    # Every expected comment / reply of the golden is plain AMS wording / Câu comment không chữ kỹ thuật
    for row in GOLDEN.read_text("utf-8").splitlines()[1:]:
        exp = json.loads(row)["expect"]["decisions"]
        for k, v in exp.items():
            if k.endswith(("team_comment", "reply_body")):
                assert not re.search(r"(?i)dear|run_|invoiceType|numBill|RSA_INVOICE|lc-rsa|aegis|\bs0\d", v), v
                assert "[]" not in v and "  " not in v


def test_the_reply_and_the_transfer_sentences_are_the_ams_templates():
    td = json.dumps(_steps()["s03d_ticket_text"], ensure_ascii=False)
    assert "Nhờ {assignee} hỗ trợ yêu cầu này giúp AMS ạ." in td
    assert "Nhờ team dự án của {assignee} kiểm tra và xử lý giúp AMS case này ạ." in td
    # 1.2.0: the invoice the system did not return ⇒ the team checks it on RSA / HĐ hệ thống không trả ⇒ team kiểm trên RSA
    assert "Nhờ {assignee} kiểm tra hoá đơn của đơn trên RSA và hỗ trợ yêu cầu này giúp AMS ạ." in td
    assert "Nhờ team dự án của {assignee} kiểm tra hoá đơn của đơn trên RSA và xử lý giúp AMS case này ạ." in td
    assert ("check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống. Nếu vẫn tiếp tục có nhu "
            "cầu kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ upload lại hình ảnh đính kèm cho chính xác ạ.") in td


def test_the_golden_passes_strict_and_its_broken_twin_fails_on_exactly_the_verdict():
    with TemporaryDirectory() as tmp:
        rc, scores = _score(GOLDEN, Path(tmp) / "ok")
        assert rc == 0 and scores["metrics"]["decision_strict"] == 1.0, scores
        rc, scores = _score(GOLDEN.with_name("wf_ams_sr_02_3_vac_broken.jsonl"), Path(tmp) / "bad")
        assert rc == 1
        assert [f["path"] for f in scores["cases"][0]["failed_fields"]] == ["outputs.s03a_detect.decisions.0.check_id"]


def test_every_verdict_has_a_golden_case():
    kinds = {json.loads(line)["kind"] for line in GOLDEN.read_text("utf-8").splitlines()[1:]}
    assert {"invoice_issued", "invoice_draft", "invoice_none", "invoice_unread", "invoice_signin", "invoice_unclear",
            "order_not_found", "lookup_error", "no_monitor", "missing_info"} <= kinds


@pytest.mark.parametrize("as_,old,new,broken", [
    # an unreturned invoice read as an answer ⇒ 404 / 500 not handed over / HĐ không trả coi như có câu trả lời
    ("read_ok", " and cell_text(col['tool_error']) == ''", "", {"vac_invoice_404_asks_the_team_to_check_on_rsa", "vac_invoice_500_asks_the_team_to_check_on_rsa"}),
    # sign-in refusal sent to the team / lỗi đăng nhập bị chuyển team
    ("signin", "in ['auth', 'sso_required', 'sso_relogin']", "in []", {"vac_invoice_signin_refused_is_a_neutral_stop"}),
    # official without a number ⇒ unclear case concludes / chính thức không cần số
    ("kind", "col['type_code'] == '1' and cell_text(col['num']) != ''", "col['type_code'] == '1'", {"vac_invoice_type_1_without_number_is_not_concluded"}),
    # answer for another order accepted / nhận câu trả lời của đơn khác
    ("same_order", "cell_text(col['inv_order'])[:23] == cell_text(col['order_code'])", "True", {"vac_invoice_for_another_order_is_not_concluded"}),
    # type 4 not read as «no invoice» / loại 4 không coi là chưa có
    ("kind", "'none' if col['type_code'] == '4'", "'none' if col['type_code'] == 'x4'", {"vac_invoice_not_issued_type_4"}),
])
def test_each_rule_is_red_when_reverted(as_, old, new, broken):
    assert broken <= set(_failing(_mutant("s02b_invoice_facts", as_, old, new)))


def test_the_hard_read_holds_the_hand_off_of_the_invoice_the_system_did_not_return():
    """Red when reverted to 1.0.0: the failed read is a system fault, the run's hand-off is held.
    Quay về 1.0.0: lỗi đọc là lỗi hệ thống, bàn giao bị giữ ⇒ ca 404 / 500 đỏ."""
    pack = _load(W2)
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s02a_get_order_invoice")
    step["skill_ref"]["version"] = "1.0.0"
    assert {"vac_invoice_404_asks_the_team_to_check_on_rsa",
            "vac_invoice_500_asks_the_team_to_check_on_rsa"} <= set(_failing(pack))


def test_the_incident_ticket_gets_the_incident_template():
    pack = _mutant("s03d_ticket_text", "ask_line", "(?i)incident", "(?i)nothing-matches")
    assert {"vac_invoice_official_incident_ticket", "vac_invoice_404_incident_asks_the_project_team"} <= set(_failing(pack))


def test_the_mock_fixtures_only_gained_the_sr023_codes():
    inv = _load(FIX / "lc-rsa-order-invoice-read.json")["tools"][0]
    order = _load(FIX / "vac-order-check-read.json")["tools"][0]
    new = {f"58002999990000000000{n}" for n in range(231, 239)}
    assert new <= set(inv["fixture_overrides"]) and new <= set(order["fixture_overrides"])
    assert "x-agentos-absent-on" not in json.dumps(inv["output_schema"])  # the shared contract is unchanged
    for code in new:
        assert set(order["fixture_overrides"][code]) == set(order["fixture_overrides"]["58002999990000000000200"])
        assert copy.deepcopy(order["fixture_overrides"][code]) | {"orderCode": "58002999990000000000200"} == \
            order["fixture_overrides"]["58002999990000000000200"]


def test_w1_routes_the_use_case_and_only_the_vads_exam_lane_takes_it():
    w1 = _load(W1)
    route = [r for r in _table(w1, "ams_use_case_routes")["rows"] if r["use_case"] == UC]
    assert route == [{"use_case": UC, "workflow_id": WF, "needs_confirmation": 0, "concludes": True}]
    req = [{k: v for k, v in r.items() if k != "use_case"} for r in _table(w1, "ams_required_fields")["rows"]]
    rows = _table(w1, "ams_required_fields")["rows"]
    mine = [{k: v for k, v in r.items() if k != "use_case"} for r in rows if r["use_case"] == UC]
    from services.tests.test_ams_2087_sr022_vac_required import _expected_rows22
    # #3069: SR-02.1 VAC reads many codes; SR-02.3 keeps the one-code grammar (labelled, fallback, description) of SR-02.2 minus its added first-code row
    one_code = [{k: v for k, v in r.items() if k != "use_case"} for r in _expected_rows22(rows) if not r["pattern"].startswith("(?s)\\A")]
    assert mine == one_code and len(mine) == 3 and req
    w101 = _wf(w1, "wf_ams_w1_01")
    st = {s["id"]: s for s in w101["definition"]["steps"]}
    assert WF in st["s07c_exam_action"]["params"]["allowed_targets"]
    assert WF not in st["s07c_action"]["params"]["allowed_targets"]
    assert f"!= '{WF}'" in st["s07c_action"]["guard"] and f"== '{WF}'" in st["s07c_exam_action"]["guard"]
    assert w101["version"] == _load(PACKS / "authoring/ams-w1-ticket-coordination.json")["workflows"]["wf_ams_w1_01"]["version"] == "1.163.1"
