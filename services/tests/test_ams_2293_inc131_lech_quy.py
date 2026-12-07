"""#2293 (spec ams-inc-13-1-lech-quy) — INC-13.1 2.0.0 «Lệch quỹ — Compare Báo Cáo Quỹ Long Châu», offline, no DB.

* Moved from W3 (1.2.2: mail search → mock fund compare → FPT Chat → create ticket, cron 08:00) to W2 as a
  hand-written fragment; Long Châu only; reads ONLY the Jira ticket AMS logged from the D-1 mail.
* The ticket description is the mail table (5 rows); a missing / blank / malformed row or a Chi tiết lệch
  that is not a closed JSON list ⇒ ``missing_fields`` (back to the chosen Monitor); a count gap or a
  transaction missing a key ⇒ ``data_mismatch`` (still team payment); else ``ready`` (team payment · PayNT).
* One hand-off to WF-W1-02; W1-01 routes «Compare Báo Cáo Quỹ» tickets of TADS to it.

Red when reverted: each test below (the golden pins the run-level behaviour).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W3 = PACKS / "ams-w3-finance-reconciliation.json"
FRAGMENT = PACKS / "authoring" / "fragments" / "wf_ams_inc_13_1.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_inc_13_1"
STEPS = {
    "s00a_jira_get_issue": ("mcp_jira_jira_get_issue", "1.0.3"),
    "s00b_ticket_facts": ("column_derive", "1.0.1"),
    "s01a_detect": ("rule_table_decision", "1.1.0"),
    "s01b_conclusion": ("table_lookup", "1.0.0"),
    "s01c_ticket_text": ("column_derive", "1.0.1"),
    "s01d_handoff": ("workflow_handoff", "1.3.0"),
}
TX = ('\\{ "createdDate": "2026-11-14 14:49:28", "diffReason": "MISS", "fundAmound": null, '
      '"paymentAmount": 70000, "paymentMethodId": 1, "transactionId": "0c00c594-42d8-2357-0a59-3a24eb353dd1" }')


def _pack(path: Path = W2) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _derive(step_id: str, row: dict) -> dict:
    """The step's own derivations on ONE input row (the real column_derive op)."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = _steps()[step_id]["params"]
    out = asyncio.run(derive_column.execute(params, pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _facts(description: str) -> dict:
    return _derive("s00b_ticket_facts", {"description": description, "monitor": "90005", "project": "TADS",
                                         "use_case": "INC-13.1"})


def _table(n_diff: str = "1", detail: str = f"[ {TX} ]", sep: str = "|") -> str:
    rows = [("Ngày so sánh", "2026-11-14"), ("Số dòng khớp", "800310"), ("Số dòng lệch", n_diff),
            ("Chi tiết lệch", detail), ("Thời gian so sánh (UTC+7)", "2026-11-15 12:10:59")]
    return "\r\n".join(f"|{k}|{v}|" if sep == "|" else f"{k}\t{v}" for k, v in rows)


def test_moved_to_w2_as_the_fragment_long_chau_only_jira_only():
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    wf = _wf(pack)
    assert wf["version"] == "2.1.2" and wf["status"] == "published"  # 2.1.2: trả Monitor không Confirm + label + JSON cắt đủ (#2433); 2.1.1: comment bỏ «Kết luận» (#2429); 2.1.0: epic to W1-02, PL1.1 (#2416); #2367 (code in name); #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    assert json.loads(FRAGMENT.read_text("utf-8"))["workflow"] == wf  # the shipped one IS the fragment
    w3 = _pack(W3)
    assert all(w["id"] != WF for w in w3["workflows"]) and "workflow:" + WF not in w3["intent_labels"]
    assert "mail" not in {s["server_key"] for s in w3["mcp_servers"]}  # only the old INC-13.1 read mail
    assert "workflow:" + WF in pack["intent_labels"] and pack_v2.workflow_scope(pack, WF) == ["long_chau"]
    assert wf["triggers"] == [{"kind": "chat"}]  # AMS reads the D-1 mail and logs the ticket (no cron)
    steps = _steps()
    assert {sid: (s["skill_ref"]["skill_id"], s["skill_ref"]["version"]) for sid, s in steps.items()} == STEPS
    assert "mcp_server_strategies" not in wf["definition"]  # no aegis read, no Monitor SSO
    monitor = next(i for i in wf["definition"]["inputs"] if i["name"] == "monitor")
    assert monitor["required"] is True and monitor["x-agentos-options-from"]["table"] == "ams_monitors"
    body = json.dumps(wf, ensure_ascii=False)
    for old in ("search_messages", "get_daily_fund_compare", "jira_create_issue", "notify_send", "wf_ams_w1_04"):
        assert old not in body, old


def test_the_five_rows_are_read_from_the_wiki_table_and_from_outlook_tab_lines():
    for sep in ("|", "\t"):
        got = _facts("|| ||\r\n" + _table(sep=sep) if sep == "|" else _table(sep=sep))
        assert (got["compare_date"], got["n_match_text"], got["n_diff_text"], got["compare_time"]) == (
            "2026-11-14", "800310", "1", "2026-11-15 12:10:59"), sep
        assert got["n_tx"] == 1 and got["state"] == "ready", sep
        tx = got["txs"][0]
        assert (tx["transaction_id"], tx["amount"], tx["method_id"], tx["diff_reason"], tx["created"]) == (
            "0c00c594-42d8-2357-0a59-3a24eb353dd1", "70000", "1", "MISS", "2026-11-14 14:49:28")


def test_an_ams_copy_gap_is_missing_fields_and_a_mail_gap_is_data_mismatch():
    cases = {
        "missing_fields": [
            _table().replace("|Chi tiết lệch|", "|Chi tiết|"),  # row gone (label not found)
            _table(n_diff=""),  # blank
            _table(n_diff="một"),  # not a number
            _table(n_diff="2", detail=f"[ {TX}, {TX}"[:-40]),  # JSON cut mid-transaction (#2433: still back to the Monitor)
            _table(detail=f"[ {TX}"[:-1].replace('"transactionId": "0c00c594-42d8-2357-0a59-3a24eb353dd1"', '"transactionId": "x", "paymentAmount": 70')),  # cut inside a number
            _table(detail="[]"),  # no transaction
            "Mô tả tự do, không có bảng",
        ],
        "data_mismatch": [
            _table(n_diff="2"),
            _table(detail="[ " + TX.replace('"transactionId": "0c00c594-42d8-2357-0a59-3a24eb353dd1"', '"x": 1') + " ]"),
        ],
        "ready": [_table(), _table(n_diff="2", detail=f"[ {TX}, {TX} ]"),
                  _table(detail=f"[ {TX}")],  # #2433: closing ] cut but every transaction whole ⇒ ready
    }
    for state, descriptions in cases.items():
        for d in descriptions:
            assert _facts(d)["state"] == state, (state, d[:80])
    assert _facts(_table(n_diff="2"))["mismatch"] == ["Số dòng lệch ghi 2 nhưng Chi tiết lệch có 1 giao dịch"]


def test_the_rules_conclude_exactly_once_per_state():
    from services.runtime.operations._conditions_vectorised import conditions_mask

    rules = _steps()["s01a_detect"]["params"]["rules"]
    for state in ("missing_fields", "data_mismatch", "ready"):
        frame = pd.DataFrame([{"state": state}])
        fired = [r["id"] for r in rules if bool(conditions_mask(frame, r["conditions"], "all").iloc[0])]
        assert fired == [state]


def test_ready_and_data_mismatch_go_to_team_payment_and_missing_fields_back_to_the_monitor():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.51.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395); 1.25.0: + column epic (#2334); 1.24.0: + INC-06.1 rsa_shipment_mismatch / shipment_missing (#2025); #2205 SR-24.01 rows on top of ci 1.22.0 (SR-13.1 #2172, after this INC-13.1 change 1.21.0)
    assert [(r["conclusion"], r["pl"], r["team"], r["labels"], r["epic"]) for r in table["rows"]
            if r["use_case"] == "INC-13.1"] == [
        ("ready", "PL1.1", "payment", ["PayNT"], "TADS-1079"), ("data_mismatch", "PL1.1", "payment", ["PayNT"], "TADS-1079"),
        ("missing_fields", None, None, ["PayNT"], "TADS-1079")]  # #2433: + PayNT; #2416: ops TADS-67484 — PL1.1 + Epic «1.3.AMS. Lệch quỹ»
    base = {"issue_key": "TADS-1", "issue_type": "Incident", "monitor": "90005", "project": "TADS", "max_lines": 20,
            "compare_date": "2026-11-14", "compare_time": "2026-11-15 12:10:59", "n_match_text": "1",
            "n_diff_text": "1", "txs": []}
    for check_id, row, want in (
        ("ready", {"team": "payment", "labels": ["PayNT"], "pl": "PL1.1"}, (None, "payment", ["PayNT"])),
        ("data_mismatch", {"team": "payment", "labels": ["PayNT"], "pl": "PL1.1"}, (None, "payment", ["PayNT"])),
        ("missing_fields", {"team": None, "labels": []}, ("90005", None, [])),
    ):
        d = {"check_id": check_id, "missing_text": "Chi tiết lệch", "mismatch_text": "x", "n_tx": 1}
        got = _derive("s01c_ticket_text", {**base, "decisions": [d],
                                           "mapped": [{**d, "conclusion": check_id, "pl": None, **row}]})
        assert (got["handoff_assignee"], got["handoff_team"], got["handoff_labels"]) == want, check_id
        assert got["handoff_pl"] == (None if check_id == "missing_fields" else "PL1.1"), check_id  # back to the Monitor: no PL


def test_one_hand_off_to_w1_02_single_card():
    hand = _steps()["s01d_handoff"]["params"]
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["item_key"] == "${issue_key}:conclusion"
    assert hand["single_card"] is True and hand["business_keys"] == ["assignee", "assignee_team", "pl", "monitor", "confirmed"]  # #2433
    assert hand["handoff_inputs"]["monitor"] == "${monitor}"
    assert hand["handoff_inputs"]["epic"] == "${s01b_conclusion.rows_mapped.0.epic?}"  # #2416, like INC-03.x (#2383)
    assert hand["handoff_inputs"]["issue_type"] == "${s00a_jira_get_issue.issuetype || issue_type}"


def test_w1_01_routes_compare_tickets_of_tads_to_it_with_a_chosen_monitor():
    pack = _pack(W1)
    tables = {t["name"]: t for t in pack["tables"]}
    assert {"use_case": "INC-13.1", "needs_confirmation": 0, "workflow_id": WF, "concludes": True} in tables["ams_use_case_routes"]["rows"]
    kw = [r for r in tables["ams_use_case_keywords"]["rows"] if r["use_case"] == "INC-13.1"]
    assert kw == [{"use_case": "INC-13.1", "all_of": ["(?i)compare\\s+báo\\s+cáo\\s+quỹ"], "none_of": [], "weight": 3, "project": "TADS"}]  # #2413: + none_of column
    assert [(r["monitor_only"], r["monitor_ams_required"]) for r in tables["ams_use_case_fields"]["rows"]
            if r["use_case"] == "INC-13.1"] == [(True, True)]
    w101 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    action = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")
    assert WF in action["params"]["allowed_targets"]


def test_the_golden_is_green_and_its_broken_twin_is_red(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    workflows = compile_workflows(_pack(), "long_chau")
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path / "ok", workflows, tenant="long_chau")
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    code, _, _ = run_golden(GOLDEN / f"{WF}_broken.jsonl", tmp_path / "broken", workflows, tenant="long_chau")
    assert code == 1


def test_the_golden_is_red_when_the_count_check_is_dropped(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = _pack()
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s00b_ticket_facts")
    mismatch = next(d for d in step["params"]["derivations"] if d["as"] == "mismatch")
    mismatch["expr"] = "[]"
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, "long_chau"),
                                 tenant="long_chau")
    assert code == 1
    assert {"e_count_off", "f_tx_no_id"} <= {c["id"] for c in scores["cases"] if not c["strict"]}


def test_the_chat_examples_cover_the_way_operations_type_the_mail_subject():
    """#2416: «TADS-67460: mail Compare Báo Cáo Quỹ Long Châu Ngày 2026-11-22 có giao dịch lệch nhờ team kiểm tra giúp» was
    offered SR-02.1 / SR-13.1 / INC-18.1, not INC-13.1."""
    import json as _json
    frag = _json.loads((Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/authoring/fragments"
                        / "wf_ams_inc_13_1.json").read_text("utf-8"))
    examples = frag["workflow"]["intent"]["examples"]
    assert any("có giao dịch lệch nhờ team kiểm tra giúp" in e for e in examples)
    assert sum("Compare Báo Cáo Quỹ" in e for e in examples) >= 3


def test_the_comment_ends_with_the_ask_not_a_conclusion_line():
    """#2429 (vận hành TADS-67460): bỏ dòng «Kết luận: đủ 5 thông tin … ⇒ chuyển dự án (team payment, label
    PayNT) …»; câu cuối chỉ là việc nhờ đội. Đỏ khi hoàn lại: chữ «Kết luận» quay lại câu kết."""
    expr = next(d["expr"] for d in _steps()["s01c_ticket_text"]["params"]["derivations"]
                if d["as"] == "conclusion_sentence")
    assert "Kết luận" not in expr and "label" not in expr
    golden = Path(__file__).resolve().parent / "fixtures/workflow_golden/wf_ams_inc_13_1.jsonl"
    notes = {c["id"]: c["expect"]["decisions"]["outputs.s01c_ticket_text.rows_derived.0.ticket_note"]
             for c in map(json.loads, golden.read_text("utf-8").splitlines()) if "expect" in c
             and "outputs.s01c_ticket_text.rows_derived.0.ticket_note" in c["expect"]["decisions"]}
    assert notes["a_ready"].endswith("\nNhờ team Payment kiểm tra lệch quỹ.")
    assert notes["e_count_off"].endswith("Nhờ team Payment kiểm tra lệch quỹ và vì sao mail gửi AMS bị thiếu.")


def test_a_ticket_returned_to_the_monitor_keeps_its_status_and_carries_the_label():
    """#2433 (vận hành TADS-67513): ca thiếu / sai dòng trả Monitor vẫn bị kéo sang «1. Confirm» (assignee =
    Monitor làm W1-02 coi là đã giao) và thiếu label. Giờ bàn giao truyền confirmed=false (W1-02 s00
    confirmed_run) và label của dòng kết luận. Đỏ khi hoàn lại: thiếu confirmed / label rỗng."""
    hand = _steps()["s01d_handoff"]["params"]["handoff_inputs"]
    assert hand["confirmed"] == "${s01c_ticket_text.rows_derived.0.handoff_confirmed?}"
    rows = {r["conclusion"]: r for r in next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")["rows"]
            if r["use_case"] == "INC-13.1"}
    assert rows["missing_fields"]["labels"] == ["PayNT"] and rows["missing_fields"]["pl"] is None
    golden = Path(__file__).resolve().parent / "fixtures/workflow_golden/wf_ams_inc_13_1.jsonl"
    cases = {c["id"]: c["expect"]["decisions"] for c in map(json.loads, golden.read_text("utf-8").splitlines())
             if "expect" in c}
    key = "outputs.s01c_ticket_text.rows_derived.0."
    for cid in ("c_no_detail_row", "d_blank_count", "g2_cut_lost_tx"):
        assert cases[cid][key + "handoff_confirmed"] is False, cid
        assert cases[cid][key + "handoff_labels"] == ["PayNT"], cid
    assert cases["a_ready"][key + "handoff_confirmed"] is None


def test_a_cut_json_with_every_transaction_is_ready_and_a_lost_transaction_is_not():
    """#2433 (vận hành TADS-67526, OQ-1 đổi): Chi tiết lệch thiếu dấu đóng ] nhưng đọc đủ Số dòng lệch giao
    dịch, mỗi giao dịch đủ 5 trường ⇒ chuyển dự án; cắt mất giao dịch ⇒ vẫn trả Monitor."""
    golden = Path(__file__).resolve().parent / "fixtures/workflow_golden/wf_ams_inc_13_1.jsonl"
    cases = {c["id"]: c["expect"]["decisions"] for c in map(json.loads, golden.read_text("utf-8").splitlines())
             if "expect" in c}
    assert cases["g_cut_json"]["outputs.s01a_detect.decisions.0.check_id"] == "ready"
    assert cases["g2_cut_lost_tx"]["outputs.s01a_detect.decisions.0.check_id"] == "missing_fields"
