"""#2321 — wf_ams_inc_02_1 1.2.0 against docs/ams-e2e-flow-standard.md (spec ams-inc-02-1-aegis
draft 4, R-9..R-12, AD-6..AD-10, AD-13; owner duyệt 2026-11-21).

* §3 quy ước 1 — every system read (s04a … s07b) is a one-item ``for_each`` acting as the ticket's
  Monitor (``actor_from``), the five servers are ``item_actor_sso`` for THIS workflow only, the ticket
  stays on the owner's Jira credential (AD-7). A Monitor without a session parks the run
  (``awaiting_login``): pinned here on the real ``step_for_each.run_items`` — the golden harness does
  not model sessions. The product page read (s04b) stays the shipped SOFT read (its 404 = no product):
  its 401 becomes a ``lookup_error`` note for the Monitor, pinned on the pack's own expressions.
* Ticket-level conclusion table (data, AD-8): the pack's ``s07c_facts.state`` + ``s08a_detect`` rules
  run through the real ``column_derive`` op / the rule condition mask; each rule is red when removed.
* §4.2 / §5.2 — the W1-02 card (PL of ``ams_w4_conclusions`` unless AMS typed one, never the
  conclusion code; #2386, #2999) and
  the W1-02 «không lỗi» → W1-04 card (greeting only to the requester, keep_status) on the resolved hand-offs of the golden.

Offline, no DB. Red when reverted: each test names what it pins.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime import step_for_each as fe
from services.runtime.executor import _resolve_value
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.session_resume import is_awaiting_login_failure
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w4_inc022_doubles import inc021_doubles

PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_1"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
MONITOR = "monitor.mau01@mock.example"
AS_MONITOR = ("ict-order-read", "ict-payment-read", "ict-product-read", "ict-product-search",
              "ict-promotion-read")
READS = ("s04a_get_products_by_skus", "s04b_get_product_variant", "s05_get_product_promotions",
         "s06a_get_promotion_by_code", "s06b_get_promotion_rules_by_code", "s07a_get_order",
         "s07b_get_payment")
HARD = tuple(s for s in READS if s != "s04b_get_product_variant")
GREET = "Dear anh/chị [~{}],"  # #3043: the ticket creator's username, as INC-02.2 greets
REQUESTER = ("config_ok", "need_media", "need_input", "input_unresolved")


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or load_pack(PACK_ID))["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _derive(step_id: str, row: dict, params: dict | None = None) -> dict:
    """The step's own derivations on ONE input row (the real column_derive op)."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = params or _steps()[step_id]["params"]
    out = asyncio.run(derive_column.execute(params, pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _fires(rules: list[dict], fact: dict) -> list[str]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def _records(value):
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


# ── identity (§3 quy ước 1) ──────────────────────────────────────────────────────────────

def test_every_system_read_acts_as_the_tickets_monitor():
    pack = load_pack(PACK_ID)
    assert _wf(pack)["definition"]["mcp_server_strategies"] == {
        **{k: "item_actor_sso" for k in AS_MONITOR}, "jira-requester-read": "skill_owner_secret",
        "jira-files": "skill_owner_secret"}  # #3204: the ticket's pictures are read as the process owner
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # the pack defaults stay: INC-02.3 / INC-09.1 / INC-18.1 do not inherit the override
    assert {k: servers[k]["token_strategy"] for k in AS_MONITOR} == {k: "user" for k in AS_MONITOR}
    steps = _steps(pack)
    assert steps["s00a_jira_get_issue"]["skill_ref"] == {
        "skill_id": "mcp_jira_requester_read_jira_get_issue", "version": "1.1.0"}  # soft ⇒ unreadable
    gate = steps["s00b_media_check"]
    assert gate["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    for sid in READS:
        each = steps[sid]["for_each"]
        assert each["over"] == "${s00c_inputs_extract.rows_derived.0.lookup_items}", sid
        assert each["actor_from"] == "${it.monitor_email}" and each["as"] == "it", sid
        assert (each["max_items"], each["on_item_error"]) == (1, "continue"), sid
        assert steps[sid]["guard"].startswith("s00c_inputs_extract.rows_derived.0.lookup and"), sid


def test_the_lookup_item_carries_the_monitor_and_no_monitor_means_no_read():
    base = {"ref": "00905860", "promo": "KM-MOCK-01", "log_code": "", "summary": "", "description": "",
            "monitor": MONITOR, "has_media": True, "ticket_read": True,
            "comments": None, "excluded_indexes": None}   # #3350: the gate now takes the ticket's comments
    got = _derive("s00c_inputs_extract", base)
    assert got["lookup"] and got["lookup_items"][0]["monitor_email"] == MONITOR
    assert got["lookup_items"][0]["sku"] == "00905860"
    for change in ({"monitor": ""}, {"has_media": False}, {"ticket_read": False},
                   {"ref": "", "promo": ""}):
        assert _derive("s00c_inputs_extract", {**base, **change})["lookup_items"] == [], change


def test_the_w1_01_hand_off_names_feed_the_gate_and_the_text_is_read_when_nothing_is_typed():
    """§2.4: W1-01 s07c_action hands ``sku`` / ``order_code``; typed values win; with nothing typed
    the SKU, the promotion code and the order / transaction code come from the ticket text."""
    wf = _wf()
    names = {i["name"] for i in wf["definition"]["inputs"]}
    assert {"sku", "order_code", "product_ref", "order_or_payment_code"} <= names
    row = _steps()["s00c_inputs_extract"]["inputs"]["rows"][0]
    assert (row["ref"], row["log_code"]) == ("${product_ref || sku || ''}",
                                             "${order_or_payment_code || order_code || ''}")
    base = {"ref": "", "promo": "", "log_code": "", "monitor": MONITOR, "has_media": True,
            "ticket_read": True, "summary": "Lỗi giỏ hàng (mẫu)", "comments": None, "excluded_indexes": None}
    got = _derive("s00c_inputs_extract", {**base, "description":
                  "Không add được km-mock-01 cho SKU 00905860, giao dịch TXN-MOCK-0202 (mẫu)."})
    assert (got["sku"], got["promotion_code"], got["txn_code_extracted"]) == (
        "00905860", "KM-MOCK-01", "TXN-MOCK-0202")
    link = _derive("s00c_inputs_extract", {**base, "description": "Link https://fptshop.com.vn/"
                   "may-tinh-xach-tay/mock-a?sku=00905860 lỗi, đơn ICT-MOCK-0800 (mẫu)."})
    assert link["link_slug"] == "may-tinh-xach-tay/mock-a" and not link["need_lookup"]
    assert link["order_code_extracted"] == "ICT-MOCK-0800"
    typed = _derive("s00c_inputs_extract", {**base, "ref": "99000002", "description": "SKU 00905860"})
    assert typed["sku"] == "99000002"  # the typed / handed value wins over the text
    dot = _derive("s00c_inputs_extract", {**base, "description": "Link: https://fptshop.com.vn/"
                  "may-tinh-xach-tay/mock-a."})
    assert dot["link_slug"] == "may-tinh-xach-tay/mock-a"  # trailing punctuation is not the slug
    for shape in ("[https://fptshop.com.vn/may-tinh-xach-tay/mock-a|https://fptshop.com.vn/x|smart-link]",
                  "“https://fptshop.com.vn/may-tinh-xach-tay/mock-a”", "https://fptshop.com.vn/may-tinh-xach-tay/mock-a!"):
        got_shape = _derive("s00c_inputs_extract", {**base, "description": "Link " + shape})
        assert got_shape["link_slug"] == "may-tinh-xach-tay/mock-a", shape  # Jira wiki link, quotes
    dated = _derive("s00c_inputs_extract", {**base, "description": "Ngày 20261119, SKU: 00905860"})
    assert dated["sku"] == "00905860"  # a number after «SKU» beats a bare 8-digit date
    lower = _derive("s00c_inputs_extract", {**base, "description": "", "log_code": "txn-mock-0202"})
    assert (lower["txn_code_extracted"], lower["order_code_extracted"]) == ("TXN-MOCK-0202", "")
    long = _derive("s00c_inputs_extract", {**base, "description": "x" * 10001 + " SKU 00905860"})
    assert long["text_too_long"] and long["sku"] == ""  # an oversized ticket is not scanned


ON_GOLDEN = GOLDEN.parent.parent / "workflow_golden_switch_on" / f"{WF}_display.jsonl"


def _golden_runs(tmp_path):
    """Every case of the shipped golden (display switch OFF), then the display golden on the pack with the
    switch ON (#3204, owner 2026-12-15) — the cases that conclude web_display_mismatch."""
    import copy

    on = copy.deepcopy(load_pack(PACK_ID))
    _steps(on)["s00b_media_check"]["inputs"]["rows"][0]["display_conclusion_on"] = True
    for golden, pack, out in ((GOLDEN, load_pack(PACK_ID), tmp_path / "off"), (ON_GOLDEN, on, tmp_path / "on")):
        yield from _golden_runs_of(golden, pack, out)


def _golden_runs_of(golden, pack, out):
    with inc021_doubles() as kw:  # #3204: the claim extract + the checkout pictures
        code, _scores, engine = run_golden(golden, out, compile_workflows(pack, "fptshop"),
                                           tenant="fptshop", **kw)
    assert code == 0
    cases = {json.loads(x)["trigger"]["inputs"]["issue_key"]: json.loads(x)
             for x in golden.read_text("utf-8").splitlines()[1:]}
    for state in engine._state.values():
        if state["compiled"].canonical.split(".")[0] != WF:
            continue
        vars_ = state["vars"]
        yield vars_, {s["id"]: s for s in state["compiled"].definition["steps"]}, \
            cases[vars_["issue_key"]]


def test_each_read_item_names_the_tickets_monitor(tmp_path):
    """``_item_actor_sub`` the platform stamps on each read item = the ticket's Monitor."""
    seen = 0
    for vars_, steps, _case in _golden_runs(tmp_path):
        facts = _records(vars_["s00c_inputs_extract"]["rows_derived"])[0]
        if not facts["lookup"]:
            assert facts["lookup_items"] == []
            continue
        for sid in READS:
            if vars_.get(sid, {}).get("skipped"):
                continue
            items = fe.resolve_items(steps[sid], vars_, _resolve_value)
            assert len(items) == 1, sid
            assert fe.child_step(steps[sid], 0, items[0])["inputs"].get("_item_actor_sub") == MONITOR
            seen += 1
    assert seen > 40


@pytest.mark.parametrize("sid", HARD)
def test_a_monitor_without_a_session_parks_the_run_not_the_item(sid):
    """The gateway's 401 for the Monitor = ``AwaitingLoginError``; ``on_item_error: continue``
    must let it through so the run waits for THAT Monitor (#2244), a plain refusal stays an
    item error (⇒ ``lookup_error``)."""
    compiled = compile_workflows(load_pack(PACK_ID), "fptshop")
    definition = next(c.definition for k, c in compiled.items() if k.startswith(WF))
    step = next(s for s in definition["steps"] if s["id"] == sid)
    item = {"key": "ticket", "monitor_email": MONITOR, "sku": "00905860", "slug": None,
            "promotion_code": "KM-MOCK-01", "order_code": "ICT-MOCK-0800", "txn_code": "TXN-MOCK-0202"}
    vars_ = {"s00c_inputs_extract": {"rows_derived": [{"lookup_items": [item]}]}}
    dialled: list[str] = []

    async def child(c: dict, scope: dict):
        dialled.append(c["inputs"].get("_item_actor_sub"))
        raise AwaitingLoginError("Monitor cần đăng nhập lại")

    with pytest.raises(AwaitingLoginError) as exc:
        asyncio.run(fe.run_items(step, vars_, _resolve_value, child,
                                 propagate=is_awaiting_login_failure))
    assert is_awaiting_login_failure(exc.value) and dialled == [MONITOR]
    assert sid not in vars_

    async def refused(c: dict, scope: dict):
        raise RuntimeError("upstream 403")

    out, _ = asyncio.run(fe.run_items(step, vars_, _resolve_value, refused,
                                      propagate=is_awaiting_login_failure))
    assert (out["failed"], out["items"]) == (1, [None])


def test_the_product_page_read_is_soft_and_its_401_is_a_note_for_the_monitor():
    """AD-6: no hard getProductVariant (its 404 = no product only in the soft read) ⇒ 1.0.0 kept;
    a degraded item (tool_error auth) is a lookup_error with the session sentence, not 'no product'."""
    assert _steps()["s04b_get_product_variant"]["skill_ref"]["version"] == "1.0.0"
    got = _derive("s07c_facts", _facts_row(r_variant=[{"index": 0, "status": "succeeded"}],
                                           i_variant=[{"degraded": True, "tool_error": "auth"}]))
    assert got["state"] == "lookup_error"
    assert got["error_lines"] == ["Phiên đăng nhập công ty của Monitor chưa sẵn sàng khi đọc trang "
                                  "sản phẩm trên Web/App FPTShop."]


# ── ticket-level conclusion table (AD-8): the pack's own expressions ────────────────────

def _facts_row(**over) -> dict:
    row = {k: None for k in _steps()["s07c_facts"]["inputs"]["rows"][0]}
    row.update({"ticket_read": True, "has_media": True, "has_monitor": True, "has_any_input": True,
                "has_product": True, "has_order_code": False, "has_txn_code": False,
                "pay_status_error": [3], "pay_status_ok": [], "order_status_error": ["5"],
                "order_status_ok": [], "promo_from_date": "2026-10-31T17:00:00Z",
                "need_lookup": True, "as_of": "2026-11-19", "has_promo": True,
                "sku_in": "00905860", "target_promo": "KM-MOCK-01", "variant_code": "UPC-1",
                "web_promo_item": "00905860",
                "web_promo_code": "KM-MOCK-01", "promo_code_portal": "KM-MOCK-01", "promo_status": 1,
                "promo_to_date": "2026-11-30T16:59:59Z", "promo_item_excludes": [],
                "promo_outputs": [], "promo_excludes": []})
    row.update(over)
    return row


@pytest.mark.parametrize(("over", "state"), [
    ({"ticket_read": False, "has_media": False, "has_monitor": False}, "ticket_unreadable"),
    ({"has_media": False, "has_monitor": False}, "need_media"),
    ({"has_any_input": False, "has_monitor": False}, "need_input"),
    ({"has_monitor": False}, "no_monitor"),
    ({"r_promo": [{"index": 0, "status": "failed", "reason": "not_permitted",
                   "code": "upstream_forbidden"}]}, "lookup_error"),
    ({}, "checked"),
])
def test_the_gate_state_is_read_top_down(over, state):
    assert _derive("s07c_facts", _facts_row(**over))["state"] == state


@pytest.mark.parametrize(("report", "line"), [
    ({"status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"},
     "Monitor chưa có quyền đọc cấu hình CTKM trên Portal Promotion."),
    ({"status": "failed", "reason": "http", "error": "McpCallError: x báo lỗi: call failed, "
      "status: 504, response: {}"},
     "Lỗi hệ thống khi đọc cấu hình CTKM trên Portal Promotion (HTTP 504)."),
    ({"status": "failed", "reason": "timeout"},
     "Lỗi hệ thống khi đọc cấu hình CTKM trên Portal Promotion (timeout)."),
])
def test_each_lookup_error_is_one_sentence_naming_the_source(report, line):
    got = _derive("s07c_facts", _facts_row(r_promo=[{"index": 0, **report}]))
    assert got["error_lines"] == [line]


@pytest.mark.parametrize(("over", "ok", "known"), [
    ({"promo_to_date": "2026-12-31T16:59:59Z", "as_of": "2026-12-01"}, True, True),
    ({"promo_to_date": "2026-11-30T16:59:59Z", "as_of": "2026-12-01"}, False, True),
    # 17:00Z = 00:00 next day in Vietnam: still valid on 2026-12-01 (VN time, OQ-8 (2))
    ({"promo_to_date": "2026-11-30T17:00:00Z", "as_of": "2026-12-01"}, True, True),
    ({"promo_from_date": "2026-12-05T17:00:00Z", "promo_to_date": "2026-12-31T16:59:59Z",
      "as_of": "2026-12-01"}, False, True),  # not started (and not expired)
    # a missing / unreadable date is «không đối chiếu»: neither ok nor a mismatch by itself
    ({"promo_to_date": None, "as_of": "2026-12-01"}, True, False),
    ({"promo_from_date": "", "as_of": "2026-12-01"}, True, False),
    ({"promo_status": 0}, True, True),  # status is not compared (its meaning is unknown)
    ({"promo_from_date": "2026-11-18T17:00:00Z", "as_of": "2026-11-19"}, True, True),  # first day
    ({"promo_item_excludes": ["00905860"]}, False, True),  # the ticket's SKU is excluded
])
def test_the_promotion_validity_is_read_in_vietnam_time_and_unknown_dates_are_not_compared(
        over, ok, known):
    got = _derive("s07c_facts", _facts_row(**over))
    assert (got["promo_condition_ok"], got["dates_known"]) == (ok, known)
    if not known:
        assert "Chưa đối chiếu được thời gian hiệu lực" in got["detail"]


@pytest.mark.parametrize(("over", "error", "unchecked", "missing"), [
    ({"has_txn_code": True, "txn_code": "T-1", "txn_code_seen": "T-1", "payment_status": 3},
     True, False, False),
    # a status in no known set (#2387): never «đúng cấu hình» for the payment part
    ({"has_txn_code": True, "txn_code": "T-1", "txn_code_seen": "T-1", "payment_status": 1},
     False, True, False),
    ({"has_order_code": True, "order_code": "O-1", "order_code_seen": "O-1", "order_status": 4},
     False, True, False),
    ({"has_order_code": True, "order_code": "O-1", "order_code_seen": "O-1", "order_status": "5"},
     True, False, False),
    # RSA / the gateway answered {} for the typed code ⇒ ask the requester (OQ-8 (3))
    ({"has_order_code": True, "order_code": "O-1", "order_code_seen": None}, False, False, True),
    ({"has_txn_code": True, "txn_code": "T-1", "txn_code_seen": ""}, False, False, True),
    ({"has_txn_code": True, "txn_code": "T-1", "txn_code_seen": "T-1", "payment_status": "3"},
     True, False, False),  # «3» from the wire vs 3 in the data: compared as text
    ({}, False, False, False),
])
def test_the_payment_part_is_fail_safe(over, error, unchecked, missing):
    got = _derive("s07c_facts", _facts_row(**over))
    assert (got["payment_error_found"], got["payment_unchecked"], got["input_missing"]) == (
        error, unchecked, missing)
    if unchecked:
        assert got["status_label"].endswith("chưa đối chiếu được trạng thái thanh toán")
        assert "Chưa đối chiếu được trạng thái thanh toán." in got["detail"]
    if missing:
        assert got["missing_lines"] and "Không tìm thấy" in got["missing_lines"][0]


def test_the_sku_of_a_link_without_sku_comes_from_the_product_page_and_must_match_the_shown_promo():
    """G8 pass 2: «${a || b}» does not fall through on '' — the SKU is derived in the step."""
    skus = [{"code": "99000003", "isDefaultSku": False}, {"code": "99000004", "isDefaultSku": True}]
    got = _derive("s07c_facts", _facts_row(sku_in="", variant_skus=skus, web_promo_item="00905860"))
    assert got["target_sku"] == "99000004" and not got["promo_loaded_on_web"]
    assert "không hiển thị trên Web/App cho SKU 99000004" in got["detail"]
    first = _derive("s07c_facts", _facts_row(sku_in="", variant_skus=[{"code": "99000003"}]))
    assert first["target_sku"] == "99000003"
    typed = _derive("s07c_facts", _facts_row(variant_skus=skus, web_promo_item="00905860"))
    assert typed["target_sku"] == "00905860" and typed["promo_loaded_on_web"]


def test_each_failed_promotion_condition_is_named_and_a_missing_promotion_claims_nothing_more():
    late = _derive("s07c_facts", _facts_row(promo_to_date="2026-11-10T16:59:59Z"))
    assert "CTKM hết hiệu lực từ 2026-11-10 (ngày đối chiếu 2026-11-19)." in late["detail"]
    early = _derive("s07c_facts", _facts_row(promo_from_date="2026-11-25T17:00:00Z"))
    assert "CTKM bắt đầu từ 2026-11-26." in early["detail"] and not early["promo_condition_ok"]
    out = _derive("s07c_facts", _facts_row(promo_item_excludes=["00905860"]))
    assert "SKU 00905860 nằm trong danh sách loại trừ của CTKM." in out["detail"]
    missing = _derive("s07c_facts", _facts_row(promo_code_portal=None))
    assert missing["detail"].endswith("CTKM KM-MOCK-01 không có trên Portal Promotion.")
    no_promo = _derive("s07c_facts", _facts_row(has_promo=False, target_promo="", has_order_code=True,
                                                order_code="O-1", order_code_seen="O-1", order_status=4))
    assert no_promo["status_label"] == ("Sản phẩm có trên Web/App FPTShop, chưa đối chiếu được trạng "
                                        "thái thanh toán")


def test_fields_that_need_the_order_are_named_not_compared_and_a_missing_item_code_is_not_ok():
    """R-4: channel, hours, input items, payment / instalment, excluded CTKM, outputs need the order ⇒
    one «Chưa đối chiếu …» sentence; a Web/App answer without itemCode never proves the SKU."""
    ok = _derive("s07c_facts", _facts_row())
    assert ok["status_label"] == "Đúng cấu hình" and not ok["sku_unchecked"]
    assert "Chưa đối chiếu (cần thông tin đơn hàng): kênh, khung giờ" in ok["detail"]
    blind = _derive("s07c_facts", _facts_row(web_promo_item=None))
    assert blind["sku_unchecked"] and blind["status_label"] == (
        "Đúng cấu hình, chưa đối chiếu được SKU hiển thị")
    assert "Chưa đối chiếu được SKU hiển thị (Web/App không trả mã SKU)." in blind["detail"]
    nosku = _derive("s07c_facts", _facts_row(sku_in="", web_promo_item=None, has_product=False))
    assert not nosku["sku_unchecked"]


def _sample_facts() -> dict[str, dict]:
    biz = {"state": "checked", "input_missing": False, "has_promo": True, "promo_found": True,
           "promo_loaded_on_web": True, "promo_condition_ok": True,
           "positive_payment_error": False, "payment_unverified": False,
           "display_mismatch": False, "claim_read_failed": False}  # #3204
    return {
        **{s: {**biz, "state": s} for s in ("ticket_unreadable", "need_media", "need_input",
                                              "no_monitor", "lookup_error")},
        "payment_error_logged": {**biz, "positive_payment_error": True},
        "input_unresolved": {**biz, "input_missing": True},
        "promo_not_found": {**biz, "promo_found": False},
        "promo_not_loaded_on_web": {**biz, "promo_loaded_on_web": False},
        "promo_condition_mismatch": {**biz, "promo_condition_ok": False},
        "web_display_mismatch": {**biz, "display_mismatch": True},
        "config_ok": biz,
    }


def test_each_fact_fires_exactly_one_rule_and_each_rule_is_red_when_removed():
    rules = _steps()["s08a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules][:5] == ["ticket_unreadable", "need_media", "need_input",
                                            "no_monitor", "lookup_error"]
    for want, fact in _sample_facts().items():
        assert _fires(rules, fact) == [want], want
        without = [r for r in rules if r["id"] != want]
        assert want not in _fires(without, fact), want
    assert _fires(rules, {**_sample_facts()["config_ok"], "has_promo": False}) == ["config_ok"]
    # R-1: a promotion code alone is enough — no product given is never «product not found»
    promo_only = _derive("s07c_facts", _facts_row(has_product=False, sku_in=None, variant_code=None))
    assert promo_only["product_found"] is True and promo_only["state"] == "checked"
    assert not promo_only["input_missing"]


# ── sentences + cards (§4.2, §5.2) ─────────────────────────────────────────────────────

@pytest.mark.parametrize("check_id", REQUESTER + ("lookup_error",))
def test_the_w1_04_sentences_greet_only_the_requester(check_id):
    got = _derive("s08d_ticket_note", {"check_id": check_id, "reason": "r", "detail": "SKU 1",
                                       "status_label": "Đúng cấu hình", "sku": "1", "has_promo": True,
                                       "missing_lines": ["Không tìm thấy đơn O-1 trên RSA ICT."],
                                       "error_lines": ["Lỗi hệ thống khi đọc x (HTTP 504)."],
                                       "evidence_ref": "", "project_key": "FADS", "pl_in": "",
                                       "conclusions_cfg": [], "summary": "", "description": "",
                                       "epic_rules": [], "reporter": "Nhân viên Mẫu 01",
                                       "reporter_name": "nv.mau01", "payment_unverified": False, "other_read_failed": False,
                                       "unverified_text": "", "link_kind": "",
                                       "display_label": "", "display_detail": "", "display_mismatch": False, "display_has_image": False, "display_seen": False, "display_flag": False, "claim_read_failed": False, "lookup_failed": False})
    assert got["reply_greeting"] == (GREET.format("nv.mau01") if check_id in REQUESTER else "")
    assert got["reply_result"] and got["reply_cause"] and got["reply_action"]
    text = " ".join(str(got[k]) for k in ("reply_result", "reply_cause", "reply_action"))
    assert "1. Confirm" not in text and "|" not in text
    assert ("Monitor" in got["reply_action"]) == (check_id == "lookup_error")


@pytest.mark.parametrize("reporter_name, reporter, greeting", [
    ("nv.mau01", "Nhân viên Mẫu 01", "Dear anh/chị [~nv.mau01],"),
    ("", "Nhân viên Mẫu 01", "Dear anh/chị Nhân viên Mẫu 01,"),
    ("a] [~x", "[~x]\nNV", "Dear anh/chị (x] NV,"),
    (None, None, "Dear anh/chị,"),
])
def test_the_greeting_tags_the_ticket_creator_or_stays_generic(reporter_name, reporter, greeting):
    """#3043: never the literal «[~reporter]»; only a plain username becomes a mention."""
    got = _derive("s08d_ticket_note", {"check_id": "config_ok", "reason": "r", "detail": "SKU 1",
                                       "status_label": "Đúng cấu hình", "sku": "1",
                                       "has_promo": True, "missing_lines": [], "error_lines": [],
                                       "evidence_ref": "", "project_key": "FADS", "pl_in": "",
                                       "conclusions_cfg": [], "summary": "", "description": "",
                                       "epic_rules": [], "reporter": reporter,
                                       "reporter_name": reporter_name, "payment_unverified": False, "other_read_failed": False,
                                       "unverified_text": "", "link_kind": "",
                                       "display_label": "", "display_detail": "", "display_mismatch": False, "display_has_image": False, "display_seen": False, "display_flag": False, "claim_read_failed": False, "lookup_failed": False})
    assert got["reply_greeting"] == greeting
    assert got["reporter"] is None and got["reporter_name"] is None


def _target_inputs(target: str) -> set[str]:
    w1 = load_pack("ams-w1-ticket-coordination")
    return {i["name"] for i in next(w for w in w1["workflows"] if w["id"] == target)
            ["definition"]["inputs"]}


def test_the_hand_off_cards_follow_the_standard(tmp_path):
    steps = _steps()
    w102, ask = steps["s08e_handoff"]["params"], steps["s08f_handoff"]["params"]
    # a rerun with another answer REPLACES the pending card (handoff_single_card keeps a card whose
    # business keys did not change): two error conclusions share the PL ⇒ the note must be a key
    assert w102["business_keys"] == ["assignee_team", "pl", "monitor", "ticket_note", "epic"]
    assert ask["business_keys"] == ["reply_result", "reply_cause", "reply_action", "reply_greeting",
                                    "pl", "epic", "monitor"]
    assert (ask["item_key"], ask["single_card"]) == ("${issue_key}:conclusion", True)
    assert (w102["item_key"], w102["single_card"]) == ("${issue_key}:conclusion", True)
    # from the conclusion table, never the conclusion code (#2386, #2999)
    assert w102["handoff_inputs"]["pl"] == "${s08d_ticket_note.rows_derived.0.handoff_pl}"
    assert set(w102["handoff_inputs"]) <= _target_inputs("wf_ams_w1_02")
    # #3037: no fault / asking back goes through W1-02's «không lỗi» lane, which keeps the status
    assert (ask["handoff_inputs"]["pl_classify_only"], ask["handoff_inputs"]["reply_only"]) == (True,
                                                                                                True)
    assert "reply_to_testing" not in ask["handoff_inputs"]
    assert ask["handoff_inputs"]["pl"] == "${s08d_ticket_note.rows_derived.0.handoff_pl}"
    assert set(ask["handoff_inputs"]) <= _target_inputs("wf_ams_w1_02")
    cards = {"s08e_handoff": 0, "s08f_handoff": 0}
    for vars_, steps_c, case in _golden_runs(tmp_path):
        decision = vars_["s08a_detect"]["decisions"][0]["check_id"]
        for sid in ("s08e_handoff", "s08f_handoff"):
            if sid not in vars_ or vars_[sid].get("skipped") or not vars_[sid].get("target_workflow"):
                continue
            sent = _resolve_value(steps_c[sid]["inputs"], vars_)["inputs"]
            if sid == "s08e_handoff":
                assert sent["pl"] == (case["trigger"]["inputs"].get("pl") or "ICT2.1"), case["id"]
                assert sent["pl"] != decision and sent["monitor"] == "monitor.mau01", case["id"]
                assert sent["assignee_team"] == "" and sent["evidence_ref"], case["id"]
                cards[sid] += 1
            else:
                assert sent["monitor"] == "monitor.mau01", case["id"]
                ticket = vars_["s00a_jira_get_issue"]
                greet = (GREET.format(ticket["reporter_name"]) if ticket["reporter_name"]
                         else f"Dear anh/chị {ticket['reporter']},")  # #3043: no username
                assert sent["reply_greeting"] == (greet if decision in REQUESTER else ""), case["id"]
                cards[sid] += 1
    assert cards["s08e_handoff"] >= 5 and cards["s08f_handoff"] >= 9


# ── W1 data (R-13 / AD-14, owner chọn (a) 2026-11-21) ──────────────────────────────────

def test_w1_carries_the_fields_row_the_keywords_and_the_allowed_target_with_the_publish():
    """FADS · INC-02.1 in ams_use_case_fields (monitor_only: PL chosen later on the W1-02 card), the five
    FADS keyword rows of AD-14 and the allowed target land WITH the publish (T-9): a hand-off reaches only a
    PUBLISHED workflow, and INC-02.1 is published now (AD-5). The routing itself is pinned in
    test_ams_2321_inc021_w1_routing.py."""
    w1 = load_pack("ams-w1-ticket-coordination")
    tables = {t["name"]: t for t in w1["tables"]}
    rows = [r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == "INC-02.1"]
    assert rows == [{"project": "FADS", "use_case": "INC-02.1", "pl": "", "epic": "",
                     "assignee": "", "monitor_only": True, "monitor_ams_required": False,
                     "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}]  # #2841 ack_comment, #2798 required_in_use_case
    assert tuple(map(int, tables["ams_use_case_fields"]["version"].split("."))) >= (1, 23, 0)
    assert {"use_case": "INC-02.1", "workflow_id": WF, "needs_confirmation": 0, "concludes": False} in \
        tables["ams_use_case_routes"]["rows"]
    assert len([r for r in tables["ams_use_case_keywords"]["rows"] if r["use_case"] == "INC-02.1"]) == 5
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    action = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")
    assert WF in action["params"]["allowed_targets"] and _wf()["status"] == "published"
