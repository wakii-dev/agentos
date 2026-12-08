"""#2395 (INC-21.1 Pha 2, D-L6 + D-L5 + the s00c half of D-L1) — INC-21.1 1.6.0.

* D-L6 (khuôn #2349 INC-08.1): the three RSA ICT reads of INC-21.1 run as the ticket's Monitor
  (``ict-boom-read`` is ``item_actor_sso`` in this workflow only; the pack-level server stays
  ``user``); no Monitor ⇒ degraded with «Ticket chưa có Monitor», 0 reads, 0 hand-off, not
  need_info;
  the hand-off to W1-02 names the Monitor.
* D-L5: ``getShopStock`` answers 200 without a record for the warehouse ⇒ «Hệ thống không có bản ghi tồn
  cho kho <kho>» (was «không (chưa có)»); a read error stays ``lookup_failed``.
* D-L1 (s00c half): a leading 5-digit title token (with or without brackets) is the shop. Parity:
  the W1 row INC-21.1 «Mã shop» (worker A adds it to W1; hard-coded here) says «có shop» ⟺ s00c
  extracts one, on the same ticket samples, through the real W1 skill and the real s00c.

Offline (no DB): the shipped pack, the real ``derive_column`` op, the platform ``child_step`` stamp,
the shared guard evaluator. Red when reverted: each test.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.step_for_each import child_step
from services.tests.test_s3_w2_inc211 import _decide, _derive, _fields, _step, _wf, USED

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_inc_21_1.jsonl"
MON = "monitor.mau21@mock.example"
C = "s00c_ticket_fields"
HAS = f"{C}.rows_derived.0.has_monitor"
READS = ("s01_get_boom_status", "s02_get_product_by_sku", "s03a_get_shop_stock")
AFTER = ("s03b_sku_list", "s03c_sku_rows", "s03d_sku_facts", "s05a_detect", "s05b_conclusion",
         "s05c_conclusion_order", "s05d_sku_lines", "s05e_evidence", "s05f_ticket_text",
         "s05g_result", "s05h_handoff")


def _pack(name: str = "ams-w2-order-payment-investigation.json", sub: str = "") -> dict:
    return json.loads((PACKS / sub / name).read_text("utf-8"))


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def _row(monitor, text="Shop 99901 boom giá SKU 99000101 99000102", **kw) -> dict:
    return _fields(text, monitor_email=monitor, **kw)


# ── D-L6 ────────────────────────────────────────────────────────────────────────


def test_every_rsa_ict_read_runs_as_the_monitor_and_only_in_inc_21_1():
    assert _wf()["version"] == "1.13.1"  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406: 1.11.0 (lỗi tra theo loại); #2515: 1.10.0 (PL Data chỉ phân loại, pl_classify_only); #2513: 1.9.0 (một comment, tra cả mã máy cũ); #2501: 1.7.1 (mã sai dạng luôn đọc từ dòng nhãn); #2498 / #2496: 1.7.0 (mã sai dạng, ghi chú cho team); #2472: 1.6.7 (ticket_note gọn)
    strat = {"ict-boom-read": "item_actor_sso"}
    assert _wf()["definition"]["mcp_server_strategies"] == strat
    drafts = _pack(sub="drafts")
    assert next(w for w in drafts["workflows"] if w["id"] == "wf_ams_inc_21_1")[
        "definition"]["mcp_server_strategies"] == strat
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    assert servers["ict-boom-read"]["token_strategy"] == "user"  # pack level unchanged
    others = {w["id"] for w in _pack()["workflows"] if w["id"] != "wf_ams_inc_21_1"
              and (w["definition"].get("mcp_server_strategies") or {}).get("ict-boom-read")}
    assert others == set()
    for sid in READS:
        step = _step(sid)
        each = step["for_each"]
        assert each["over"] == f"${{{C}.rows_derived.0.lookup}}", sid
        assert each["actor_from"] == "${%s.monitor_email}" % each["as"], sid
        assert "${%s.sku}" % each["as"] in step["params"].values(), sid
        assert "${code}" not in step["params"].values(), sid


def test_the_lookup_carries_the_ticket_monitor_in_run_skus_order_and_is_empty_without_one():
    assert _step(C)["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    got = _row(MON)
    assert (got["monitor_email"], got["has_monitor"], got["ready"]) == (MON, 1, 1)
    assert got["lookup"] == [{"sku": s, "monitor_email": MON} for s in got["run_skus"]]
    assert [x["sku"] for x in got["lookup"]] == ["99000101", "99000102"]
    for blank in ("", None):
        none = _row(blank)
        assert (none["has_monitor"], none["ready"], none["lookup"], none["run_skus"]) == (
            0, 0, [], []), blank
        assert none["skus"] == ["99000101", "99000102"]  # the codes are still read
        assert none["missing"] == []  # the Monitor is no missing field: no need_info


def test_each_read_is_stamped_with_the_monitor_as_the_acting_person():
    got = _row(MON)
    for sid in READS:
        step = {**_step(sid), "inputs": {"step_id": sid}}
        for i, item in enumerate(got["lookup"]):
            assert child_step(step, i, item)["inputs"]["_item_actor_sub"] == MON, sid


def _guard(step_id: str, vars_: dict):
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(_step(step_id)["guard"], vars_)


def _vars(has_monitor: int, conclusion: str = "x") -> dict:
    return {C: {"rows_derived": [{"has_monitor": has_monitor, "ready": 1}]},
            "s05c_conclusion_order": {"rows_sorted": [{"conclusion": conclusion,
                                                       "check_id": "boom_shown"}]}}


def test_no_monitor_skips_every_step_after_the_reads_and_says_why_once():
    for sid in AFTER:
        assert HAS + " == 1" in _step(sid)["guard"], sid
        assert _guard(sid, _vars(0)) is False, sid
    assert _guard("s05h_handoff", _vars(1)) is not False  # a Monitor + a conclusion ⇒ hands over
    assert _guard("s05h_handoff", _vars(1, "")) is False  # still no conclusion ⇒ no hand-off
    fold = _step("s03b_sku_list")["degrade_when_skipped"]["cases"][0]
    assert fold["when"] == HAS + " != 1"
    assert fold["reason"].startswith("Ticket chưa có Monitor — INC-21.1 tra RSA ICT bằng phiên "
                                     "đăng nhập của Monitor")
    # s05h stays quiet without a Monitor (one reason: s03b's)
    assert _step("s05h_handoff")["degrade_when_skipped"]["unless"] == HAS + " != 1"
    golden = _cases()["no_monitor_degrades"]
    d = golden["expect"]["decisions"]
    assert d["run.status"] == "degraded" and d["run.error"].startswith("Ticket chưa có Monitor")
    assert (d["calls.ict-boom-read.getBoomStatus"], d["calls.ict-boom-read.getShopStock"],
            d["calls.ict-boom-read.getProductBySku"], d["writes"]) == (0, 0, 0, 0)
    assert d["steps.s05h_handoff.status"] == "skipped"
    assert d["steps.s05a_detect.status"] == "skipped"  # not a need_info conclusion
    (rec,) = golden["mock"]["records"]["jira-requester-read"]
    assert "monitor_email" not in rec["outputs"]["jira_get_issue"]


def test_every_other_golden_ticket_has_a_monitor():
    for cid, case in _cases().items():
        if cid == "no_monitor_degrades":
            continue
        for rec in case["mock"]["records"]["jira-requester-read"]:
            assert rec["outputs"]["jira_get_issue"]["monitor_email"] == MON, cid


def test_the_hand_off_names_the_monitor_by_a_path_never_an_expression():
    params = _step("s05h_handoff")["params"]
    value = params["handoff_inputs"]["monitor"]
    assert value == "${s00a_jira_get_issue.monitor_name?}"
    assert re.fullmatch(r"\$\{[A-Za-z0-9_.?]+\}", value)  # a path (lesson #2371), no expression
    assert "monitor" in params["business_keys"]
    w1 = _pack("ams-w1-ticket-coordination.json")
    declared = {i["name"] for w in w1["workflows"] if w["id"] == "wf_ams_w1_02"
                for i in w["definition"]["inputs"]}
    assert "monitor" in declared
    assert _cases()["boom_shown_guides_the_user"]["mock"]["records"]["jira-requester-read"][0][
        "outputs"]["jira_get_issue"]["monitor_name"] == "monitor.mau21"


# ── D-L5 ────────────────────────────────────────────────────────────────────────


def _facts(**over) -> dict:
    row = {**USED, "shop": "99901", **over}
    return _derive(_step("s03d_sku_facts")["params"], row)


def test_stock_with_no_record_for_the_warehouse_says_so_instead_of_chua_co():
    for stock in ({"inventories": []}, {"inventories": [{"whsCode": "99901999", "onHand": 3}]}):
        got = _facts(stock=stock, pim={**USED["pim"], "industryCode": "02"})
        assert got["stock_ok"] == 0 and got["lookup_ok"] == 1, stock
        assert got["stock_text"] == "Hệ thống không có bản ghi tồn cho kho 99901010", stock
        assert "chưa có" not in got["stock_text"]
    zero = _facts(stock={"inventories": [{"whsCode": "99901060", "onHand": 0, "qtyAvailable": 0}]})
    assert zero["stock_text"].startswith("không (")  # a record with 0 stays «không (0)»
    ok = _facts()
    assert ok["stock_text"].startswith("có (")


def test_a_stock_read_error_stays_lookup_failed_and_the_branches_do_not_change():
    got = _facts(stock=None, lookup_error="tồn kho: lỗi đọc")
    assert got["lookup_ok"] == 0
    rules = _step("s05a_detect")["params"]["rules"]
    empty = _facts(stock={"inventories": []}, boom={"totalCount": 0, "items": []})
    assert _decide(rules, [got, empty]) == ["lookup_failed", "no_stock"]


# ── D-L1 (s00c half) ────────────────────────────────────────────────────────────

def _w1_row(field: str) -> dict:
    """The REAL INC-21.1 row of W1 ams_required_fields (one source — no copy of the pattern)."""
    w1 = _pack("ams-w1-ticket-coordination.json")
    table = next(t for t in w1["tables"] if t["name"] == "ams_required_fields")
    return next(r for r in table["rows"] if r["use_case"] == "INC-21.1" and r["field"] == field)


W1_SHOP_ROW = _w1_row("shop")
SAMPLES = [  # (summary, description, a shop is there)
    ("Không in được boom", "||Mã shop||31438||\n||SKU||99000101||", True),
    ("Không in được boom", "|h3. +_*Mã shop*_+|30807|", True),
    ("[31221] Không in được boom", "", True),
    ("31221 Không in được boom", "", True),
    ("Không in được boom", "Chỉ có SKU 99000101", False),
    ("Lỗi màn In Bom", "", False),
    ("Không in được boom 99000101", "", False),
    ("Không in được boom ở 31221 shop nào đó", "", False),
]


def _w1_has(row: dict, summary: str, description: str) -> bool:
    """The real W1 skill (library ams_ticket_required_check) on ONE required row: is it there?"""
    from services.tests._ams_required_check import required_check

    ticket = {"use_case": "INC-21.1", "required": [row], "summary": summary,
              "description": description, "comments": [], "attachments": [], "provided": {},
              "agent_comment_times": []}
    return row["label"] not in required_check([ticket])[0]["missing_list"]


def _w1_has_shop(summary: str, description: str) -> bool:
    return _w1_has(W1_SHOP_ROW, summary, description)


@pytest.mark.parametrize(("summary", "description", "has_shop"), SAMPLES)
def test_w1_says_a_shop_is_there_exactly_when_s00c_extracts_one(summary, description, has_shop):
    s00c_shop = _fields(summary, description=description)["shop"]
    assert bool(s00c_shop) is has_shop, (summary, s00c_shop)
    assert _w1_has_shop(summary, description) is has_shop, summary


def test_the_leading_title_token_is_the_shop_with_or_without_brackets():
    for text, shop in (("31221 Không in được boom", "31221"), ("  [31221] x", "31221"),
                       ("[31221]Không in được", "31221"), ("31221\nSKU 99000101", "31221")):
        assert _fields(text)["shop"] == shop, text
    for text in ("312210 Không in", "3122 Không in", "In 31221 sản phẩm", "31221Không in"):
        assert _fields(text)["shop"] == "", text
    # the label forms (#2074 / #2107) keep winning over a leading token
    assert _fields("30807 x", description="||Shop|31438|")["shop"] == "30807"  # title first


# ── AMS Q1 (2026-11-21): «Loại in bom» is required ─────────────────────────────

W1_PRINT_TYPE_ROW = _w1_row("print_type")
PRINT_TYPE = "loại in bom (boom giá thường / hotsale / cấu hình)"


@pytest.mark.parametrize(("summary", "named"), [
    ("Không in được boom giá", True), ("Shop không in được boom hotsale", True),
    ("Không in được bom cấu hình", True), ("Không in được boom", False),
    ("In bom bị trắng", False)])
def test_w1_says_a_print_type_is_named_exactly_when_s00c_names_one(summary, named):
    got = _fields(summary)
    assert (got["groups_named"] == 1) is named, summary
    assert (PRINT_TYPE not in got["missing"]) is named, summary
    assert _w1_has(W1_PRINT_TYPE_ROW, summary, "") is named, summary


def test_an_unnamed_print_type_asks_the_requester_instead_of_judging_every_group():
    got = _fields("Shop 99901 SKU 99000101 không in được boom")
    assert (got["missing"], got["ready"], got["run_skus"], got["lookup"]) == (
        [PRINT_TYPE], 0, [], [])
    named = _fields("Shop 99901 SKU 99000101 boom hotsale")
    assert (named["missing"], named["groups_wanted"], named["ready"]) == (
        [], ["BoomGia_Hotsale"], 1)
    typed = _fields("Shop 99901 SKU 99000101 in lỗi", groups_typed=["BoomGia"])
    assert (typed["missing"], typed["ready"]) == ([PRINT_TYPE], 0)


# ── AMS Q2 / Q3 (2026-11-21): requester replies of the non-PL branches ────────────

NON_PL = ("need_info", "boom_shown", "no_stock", "no_hotsale_promotion", "no_masterdata")


def _rows() -> list[dict]:
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    return [r for r in table["rows"] if r["use_case"] == "INC-21.1"]


def test_every_non_pl_branch_has_requester_replies_and_pl_rows_are_untouched():
    rows = {r["conclusion"]: r for r in _rows()}
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.54.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395)
    for cid in NON_PL:
        r = rows[cid]
        assert r["requester_reply_result"] and r["requester_reply_cause"], cid
        # #2515: PL Data is only a classification (pl_classify_only) — no team is handed the ticket
        assert (r["pl"], r["pl_classify_only"], r["team"]) == ("Data", True, ""), cid
        assert r["epic"] == "", cid  # the epic lives in W1 ams_use_case_fields (one source)
        for tech in ("run_id", "API", "UTC", "aegis", "RSA", "PIM", "POS"):
            assert tech not in r["requester_reply_result"] + r["requester_reply_cause"], (cid, tech)
    assert "log CR" in rows["no_masterdata"]["requester_reply_cause"]
    assert "định nghĩa in boom" in rows["no_masterdata"]["requester_reply_cause"]
    assert "«Thường»" in rows["boom_shown"]["requester_reply_cause"]
    for cid in ("not_in_boom_data", "price_not_positive", "print_config_suspect"):
        assert not rows[cid]["requester_reply_result"], cid  # PL rows keep no reply
        assert rows[cid]["pl_classify_only"] is False, cid  # #2515: the hand-over rows
    assert {(rows[c]["pl"], rows[c]["team"]) for c in ("not_in_boom_data", "price_not_positive",
                                                       "print_config_suspect")} == {
        ("Data", ""), ("ICT1", "be_rsa")}


def test_the_replies_reach_the_hand_off_as_paths_per_sku():
    lines = {d["as"]: d["expr"] for d in _step("s05d_sku_lines")["params"]["derivations"]}
    for col in ("reply_result_line", "reply_cause_line"):
        assert "'SKU ' + cell_text(col['sku'])" in lines[col]
    sorted_rows = [{**r, "sku": "99000101", "check_id": r["conclusion"]} for r in _rows()
                   if r["conclusion"] in NON_PL]
    got = {r["check_id"]: _derive({"column_formats": {}, "derivations": [
        {"as": c, "expr": lines[c]} for c in ("reply_result_line", "reply_cause_line")]}, r)
        for r in sorted_rows}
    for cid in NON_PL:
        assert got[cid]["reply_result_line"].startswith("SKU 99000101: "), cid
        assert got[cid]["reply_cause_line"].startswith("SKU 99000101: "), cid
    lookup_failed = {**sorted_rows[0], "check_id": "lookup_failed"}
    assert _derive({"column_formats": {}, "derivations": [
        {"as": "x", "expr": lines["reply_result_line"]}]}, lookup_failed)["x"] == ""
    note = {d["as"]: d["expr"] for d in _step("s05f_ticket_text")["params"]["derivations"]}
    assert "reply_result" in note and "reply_cause" in note
    params = _step("s05h_handoff")["params"]
    for key in ("reply_result", "reply_cause"):
        value = params["handoff_inputs"][key]
        assert value == "${s05f_ticket_text.rows_derived.0.%s}" % key
        assert re.fullmatch(r"\$\{[A-Za-z0-9_.?]+\}", value) and key in params["business_keys"]
    w1 = _pack("ams-w1-ticket-coordination.json")
    declared = {i["name"] for w in w1["workflows"] if w["id"] == "wf_ams_w1_02"
                for i in w["definition"]["inputs"]}
    assert {"reply_result", "reply_cause", "monitor"} <= declared
