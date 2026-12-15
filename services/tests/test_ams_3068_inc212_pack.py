"""#3068 (spec ams-inc-21-2-aegis, Stage 2 / T-4) — wf_ams_inc_21_2 «boom hiện nhưng thiếu dòng khuyến mãi» (FADS).

Hành vi được chấm bằng golden ``wf_ams_inc_21_2.jsonl`` (``test_s3_w2_golden.py`` chạy mọi golden của pack W2).
File này ghim những gì golden không tách riêng được / phần dữ liệu quanh golden. Red khi gỡ từng phần:

* R-1 / AD-1: workflow là fragment viết tay, pack hoàn chỉnh mang đúng fragment; chỉ chạy cho fptshop.
* R-5: chiến lược token THEO WORKFLOW — ``ict-boom-read`` + ``ict-promotion-read`` = ``item_actor_sso`` (phiên SSO của Monitor)
  chỉ ở workflow này; chiến lược mặc định của pack (``user``) không đổi; không Monitor ⇒ 0 lời gọi, ``degraded``.
* R-6 / AD-4: không PII, không ``updateBy`` (mã nhân viên) trong ghi chú / ảnh / thẻ; một lần bàn giao sang WF-W1-02.
* R-4 / AD-6 / AD-13: brute force — mọi tổ hợp cờ khớp ĐÚNG MỘT luật (0 khớp 0 luật, 0 khớp 2 luật), phủ cả ba giá trị
  ``boom_kind`` (on_boom / not_on_boom / unknown; unknown chỉ khớp luật 10 ``unexplained``).
* AD-13: luật 7 ``promo_kind_not_on_boom`` cần ``not_on_boom``; bảng khởi tạo ``ams_boom_promo_outputs`` không có dòng
  ``on_boom = false`` nên golden JSONL không với tới — test chạy golden trên bản pack có thêm MỘT dòng bảng thử.
* Chữ người dùng: câu phản hồi requester + bảng kết luận không có chữ kỹ thuật.

Offline: pack đã ship, toán tử thật (``derive_column``, ``detect``), runner golden thật (engine giả của B-golden). Không DB.
"""
from __future__ import annotations

import asyncio
import copy
import itertools
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.tests._golden_fake_engine import PACKS, ROOT, compile_workflows, load_pack_file, run_golden

WF = "wf_ams_inc_21_2"
PACK_FILE = "ams-w2-order-payment-investigation.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden" / f"{WF}.jsonl"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_inc_21_2.json"
MON = "monitor.mau21@mock.example"
SERVERS = ("ict-boom-read", "ict-promotion-read")
#: bốn bước đọc ICT + công cụ + vòng lặp (R-3): (server, tool, bước, số mục tối đa, khoá của mục)
READS = {
    "s01_get_boom_status": ("ict-boom-read", "getBoomStatus", 10, "item", "sku"),
    "s02_get_product_by_sku": ("ict-boom-read", "getProductBySku", 10, "item", "sku"),
    "s03_get_promotion_by_code": ("ict-promotion-read", "getPromotionByCode", 5, "promo", "promo_code"),
    "s04_get_promotion_rules_by_code": ("ict-promotion-read", "getPromotionRulesByCode", 5, "promo", "promo_code"),
}
STEPS = ("s00a_jira_get_issue", "s00r_required_agent_comments", "s00r_required", "s00b_media_check", "s00c_ticket_fields",
         "s01_get_boom_status", "s02_get_product_by_sku", "s03_get_promotion_by_code", "s04_get_promotion_rules_by_code",
         "s05a_dates", "s05b_dates_vn", "s05c_gather", "s05d_pair_rows", "s05e_pair_facts", "s06a_detect",
         "s06b_conclusion", "s06c_conclusion_order", "s07a_pair_lines", "s07b_evidence", "s07c_ticket_text",
         "s07d_result", "s07e_handoff")
#: bảng kết luận → PL / đội (spec §Design): (độ ưu tiên, PL, chỉ phân loại)
CONCLUSIONS = {"unexplained": (1, "Data", False), "excluded_by_hotsale": (2, "Data", False),
               "need_info": (3, "Data", True), "promo_not_found": (4, "Data", True),
               "promo_not_in_effect": (5, "Data", True), "shop_not_applied": (6, "Data", True),
               "sku_not_in_promo": (7, "Data", True), "promo_kind_not_on_boom": (8, "Data", True),
               "boom_data_stale": (9, "Data", True), "boom_missing": (10, "", False)}
RULES = {"lookup_failed", *CONCLUSIONS}
#: các cột mà bảng luật s06a đọc
FLAGS = ("lookup_ok", "need_info", "boom_ok", "promo_found", "in_effect", "shop_ok", "sku_scope", "scope_out",
         "boom_kind", "excluded_by_hotsale", "boom_stale")
#: dòng bảng thử: loại KM «BH 1 đổi 1» KHÔNG lên boom (AD-13 / T-9: dòng thật chỉ có sau khi kiểm response thật)
TRIAL_ROW = {"source": "output", "field": "qualifierCode", "test": "text", "kind": "bh_1_doi_1",
             "on_boom": False, "label": "bảo hành 1 đổi 1 (dòng thử)", "verified_against": None}


# ------------------------------------------------------------------------------------------------ helpers
def _pack() -> dict:
    return load_pack_file(PACK_FILE)


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _step(sid: str) -> dict:
    return _steps()[sid]


def _table(name: str, pack: dict | None = None) -> dict:
    return next(t for t in (pack or _pack())["tables"] if t["name"] == name)


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def _derive_many(params: dict, rows: list[dict]) -> list[dict]:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(params, pd.DataFrame(rows), OpContext(expr=ExprEngine())))
    return out.to_dict("records")


def _decide(rules: list, rows: list[dict]) -> list[str]:
    """``rule_table_decision`` (toán tử thư viện, ``check_form: conditions``): mã kết luận của từng dòng; nhiều luật cùng
    khớp ⇒ nối bằng ';', không luật nào khớp ⇒ ''."""
    from services.runtime.operations import detect
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    frame = pd.DataFrame([{**r, "_row": i} for i, r in enumerate(rows)])
    out = asyncio.run(detect.execute({"emit": "exceptions", "checks": rules, "check_form": "conditions"}, frame,
                                     OpContext(expr=ExprEngine())))
    got = {int(r["_row"]): r["check_id"] for r in out.to_dict("records")}
    return [got.get(i, "") for i in range(len(rows))]


def _expected(f: dict) -> str:
    """Bảng quyết định của spec (§Design, AD-6, AD-13) viết lại độc lập với bảng luật của workflow."""
    if not f["lookup_ok"]:
        return "lookup_failed"
    if f["need_info"]:
        return "need_info"
    if not f["boom_ok"]:
        return "boom_missing"
    if not f["promo_found"]:
        return "promo_not_found"
    if not f["in_effect"]:
        return "promo_not_in_effect"
    if not f["shop_ok"]:
        return "shop_not_applied"
    if f["sku_scope"] in ("excluded", "not_listed"):
        return "sku_not_in_promo"
    if f["sku_scope"] == "unknown":
        return "unexplained"
    if f["boom_kind"] == "not_on_boom":
        return "promo_kind_not_on_boom"
    if f["boom_kind"] == "unknown":
        return "unexplained"
    if f["excluded_by_hotsale"]:
        return "excluded_by_hotsale"
    if f["boom_stale"]:
        return "boom_data_stale"
    return "unexplained"


def _golden_with_cases(tmp_path: Path, ids: list[str], expect: dict[str, dict] | None = None) -> Path:
    """Golden nhỏ gồm vài ca của golden đã ship (cùng cấu hình); ``expect`` thay phần kỳ vọng của ca tương ứng."""
    lines = GOLDEN.read_text("utf-8").splitlines()
    cases = {c["id"]: c for c in map(json.loads, lines[1:])}
    out = [lines[0]]
    for cid in ids:
        case = copy.deepcopy(cases[cid])
        if expect and cid in expect:
            case["expect"] = expect[cid]
        out.append(json.dumps(case, ensure_ascii=False))
    path = tmp_path / "subset.jsonl"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def _run(golden: Path, out: Path, pack: dict) -> tuple[int, dict]:
    code, scores, _ = run_golden(golden, out, compile_workflows(pack, "fptshop"), tenant="fptshop")
    return code, scores


# ------------------------------------------------------------------------------------------------ R-1: pack
def test_the_finished_workflow_is_the_fragment_and_runs_for_fptshop_only():
    from services.runtime.workforce_seed import pack_v2
    from services.tests._dwf_finish_support import finished_text

    pack = _pack()
    fragment = json.loads(FRAGMENT.read_text("utf-8"))
    finished = json.loads(finished_text(PACK_FILE[:-5]))
    assert _wf(finished) == fragment["workflow"] == _wf(pack)  # không sửa tay bản sinh
    assert (_wf(pack)["version"], _wf(pack)["status"]) == ("1.0.1", "published")
    assert pack_v2.workflow_scope(pack, WF) == ["fptshop"]
    assert tuple(s["id"] for s in _wf(pack)["definition"]["steps"]) == STEPS
    assert _wf(pack)["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert set(_wf(pack)["data_classes"]) == {"sales_data", "shop_master_data", "ticket_content", "ticket_attachment"}


def test_the_golden_and_the_broken_golden_load_and_name_this_workflow():
    """Cùng phép kiểm ``test_s3_w2_golden.test_every_workflow_names_its_golden_and_the_files_load`` nhưng chỉ cho workflow này
    (phép kiểm chung dừng ở workflow đỏ có sẵn đứng trước)."""
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN.with_name(f"{name}.jsonl"))
        assert golden.config["workflow_id"] == WF
        assert golden.config["synthetic"] is True
        assert golden.config["pack_id"] == "ams-w2-order-payment-investigation"
        assert {"ict-boom-read", "ict-promotion-read", "jira-requester-read"} <= set(golden.config["mock_servers"])
    assert len(load_golden(GOLDEN.with_name(f"{WF}_broken.jsonl")).cases) == 1
    assert len(load_golden(GOLDEN).cases) == len(_cases()) >= 90


def test_the_conclusion_rows_are_the_spec_table_and_hand_over_by_pl_only():
    """10 dòng INC-21.2 · FADS: độ ưu tiên, PL Data (boom_missing: không PL), nhánh phản hồi requester chỉ phân loại."""
    rows = {r["conclusion"]: r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == "INC-21.2"}
    assert {c: (r["priority"], r["pl"], r["pl_classify_only"]) for c, r in rows.items()} == CONCLUSIONS
    assert all((r["project"], r["team"], r["assignee"], r["epic"], r["labels"]) == ("FADS", "", "", "", [])
               for r in rows.values())
    for cid, (_p, _pl, classify_only) in CONCLUSIONS.items():  # nhánh phản hồi requester có câu; nhánh giao Data / boom_missing không
        has_reply = bool(rows[cid]["requester_reply_result"] and rows[cid]["requester_reply_cause"])
        assert has_reply is classify_only, cid
    # AMS 11/12 (OQ-3): đúng câu cho loại KM không lên boom
    assert rows["promo_kind_not_on_boom"]["requester_reply_cause"] == "Loại KM này không lên boom theo quy định hiện hành."


def test_the_rule_table_has_exactly_the_spec_rules():
    rules = _step("s06a_detect")["params"]["rules"]
    assert {r["id"] for r in rules} == RULES
    assert [r["id"] for r in rules].count("unexplained") == 3  # sku_scope unknown · boom_kind unknown · mọi điều kiện đạt


# ------------------------------------------------------------------------------------------------ R-5: token
def test_boom_and_promotion_reads_run_as_the_monitor_only_in_this_workflow():
    pack = _pack()
    assert _wf(pack)["definition"]["mcp_server_strategies"] == dict.fromkeys(SERVERS, "item_actor_sso")
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    for key in SERVERS:  # chiến lược mặc định của pack không đổi: UC khác không bị ảnh hưởng
        assert servers[key]["token_strategy"] == "user", key
    users = {key: {w["id"] for w in pack["workflows"]
                   if (w["definition"].get("mcp_server_strategies") or {}).get(key) == "item_actor_sso"}
             for key in SERVERS}
    assert users == {"ict-boom-read": {"wf_ams_inc_21_1", WF}, "ict-promotion-read": {"wf_ams_sr_23_2", WF}}


def test_the_reads_are_the_four_aegis_tools_and_the_ticket_and_nothing_else():
    pack = _pack()
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # allow_tools của server là CHUNG (INC-21.1 dùng getShopStock): workflow này chỉ được gọi bốn công cụ dưới đây
    assert {t for s, t, *_ in READS.values() if s == "ict-promotion-read"} <= set(servers["ict-promotion-read"]["allow_tools"])
    assert {t for s, t, *_ in READS.values() if s == "ict-boom-read"} <= set(servers["ict-boom-read"]["allow_tools"])
    for key in SERVERS:
        assert (servers[key]["transport"], servers[key]["delegation_level"]) == ("aegis", "L0"), key
    mcp = {s["skill_ref"]["skill_id"] for s in _steps().values() if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert mcp == {"mcp_jira_requester_read_jira_get_issue", "mcp_ict_boom_read_get_boom_status",
                   "mcp_ict_boom_read_get_product_by_sku", "mcp_ict_promotion_read_get_promotion_by_code",
                   "mcp_ict_promotion_read_get_promotion_rules_by_code"}
    assert not [s for s in _steps().values() if s["skill_ref"]["skill_id"] in ("workflow_handoff",)
                and s["id"] != "s07e_handoff"]
    for sid, (_srv, _tool, cap, as_, key) in READS.items():
        step = _step(sid)
        each = step["for_each"]
        assert (each["as"], each["max_items"], each["on_item_error"]) == (as_, cap, "continue"), sid
        assert each["actor_from"] == "${%s.monitor_email}" % as_, sid  # đọc bằng phiên của Monitor, không phải người chạy
        assert "${%s.%s}" % (as_, key) in step["params"].values(), sid
        assert each["over"].startswith("${s00c_ticket_fields.rows_derived.0.") and step["guard"] == (
            "s00c_ticket_fields.rows_derived.0.ready == 1"), sid


@pytest.mark.parametrize(("sid", "item"), [
    ("s01_get_boom_status", {"sku": "99000131", "monitor_email": MON}),
    ("s02_get_product_by_sku", {"sku": "99000131", "monitor_email": MON}),
    ("s03_get_promotion_by_code", {"promo_code": "KM-9901-0001", "monitor_email": MON}),
    ("s04_get_promotion_rules_by_code", {"promo_code": "KM-9901-0001", "monitor_email": MON})])
def test_each_read_is_stamped_with_the_monitor_as_the_acting_person(sid, item):
    from services.runtime.step_for_each import child_step

    step = {**_step(sid), "inputs": {"step_id": sid}}
    assert child_step(step, 0, item)["inputs"]["_item_actor_sub"] == MON


def _fields(summary: str, description: str = "", monitor: str | None = MON, media: bool = True, **typed) -> dict:
    """Kết quả s00c THẬT: ghép đúng các ràng buộc của pack (bảng bắt buộc của W1 = một nguồn → s00r → s00b → s00c)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.workforce_seed.data_flow import bind_tables
    from services.tests._ams_required_check import required_check

    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    rows = next(t for t in w1["tables"] if t["name"] == "ams_required_fields")["rows"]
    ticket = {"summary": summary, "description": description, "comments": [],
              "attachments": [{"filename": "boom.png", "mime_type": "image/png"}] if media else []}
    if monitor:
        ticket["monitor_email"] = monitor
    vars_ = {"s00a_jira_get_issue": ticket, "s00r_required_agent_comments": {"rows": []}, **typed}
    steps = _steps()
    req = _resolve_value(bind_tables(steps["s00r_required"]["inputs"], {"ams_required_fields": rows}), vars_,
                         fail_loud=True)["rows"][0]
    vars_["s00r_required"] = {"rows_derived": [required_check([req])[0]]}
    media_row = _resolve_value(steps["s00b_media_check"]["inputs"], vars_, fail_loud=True)["rows"][0]
    vars_["s00b_media_check"] = {"rows_derived": _derive_many(steps["s00b_media_check"]["params"], [media_row])}
    step = steps["s00c_ticket_fields"]
    return _derive_many(step["params"], [_resolve_value(step["inputs"], vars_, fail_loud=True)["rows"][0]])[0]


def test_the_lookup_lists_carry_the_ticket_monitor_and_are_empty_without_one():
    """s00c: có Monitor ⇒ danh sách SKU / mã KM mang email Monitor; không có ⇒ ready = 0, danh sách rỗng (0 lời gọi)."""
    assert _step("s00c_ticket_fields")["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    text = ("Shop 99911 in boom giá thiếu khuyến mãi", "SKU 99000131, 99000137. Mã KM KM-9901-0001, KM-9905-0002.")
    got, none = _fields(*text), _fields(*text, monitor=None)
    assert (got["has_monitor"], got["ready"], got["missing"]) == (1, 1, [])
    assert got["lookup"] == [{"sku": "99000131", "monitor_email": MON}, {"sku": "99000137", "monitor_email": MON}]
    assert got["promo_lookup"] == [{"promo_code": "KM-9901-0001", "monitor_email": MON},
                                   {"promo_code": "KM-9905-0002", "monitor_email": MON}]
    assert (none["has_monitor"], none["ready"], none["lookup"], none["promo_lookup"]) == (0, 0, [], [])
    assert none["missing"] == []  # thiếu Monitor không phải trường thiếu của requester: không hỏi lại requester
    assert none["skus"] == ["99000131", "99000137"]  # mã vẫn được đọc


@pytest.mark.parametrize(("summary", "description", "media", "missing"), [
    ("In boom giá thiếu khuyến mãi", "SKU 99000131. Mã KM KM-9901-0001.", True, "mã shop"),
    ("Shop 99911 in boom giá thiếu khuyến mãi", "Mã KM KM-9901-0001.", True, "mã sản phẩm (SKU)"),
    ("Shop 99911 in boom giá thiếu khuyến mãi", "SKU 99000131. Mã KM KM-9901-0001.", False, "ảnh/clip màn hình boom"),
    ("Shop 99911 in boom giá thiếu khuyến mãi", "SKU 99000131.", True, "mã chương trình khuyến mãi (dạng KM-0000-0000)"),
])
def test_a_missing_required_field_is_named_and_nothing_is_read(summary, description, media, missing):
    """R-2: thiếu một trong bốn trường ⇒ need_info nêu đúng trường, 0 lời gọi ICT."""
    got = _fields(summary, description, media=media)
    assert (got["missing"], got["ready"], got["lookup"], got["promo_lookup"]) == ([missing], 0, [], [])


def test_the_ten_sku_and_five_code_limits_ask_back_instead_of_cutting():
    ten = ", ".join(f"990002{n:02d}" for n in range(1, 11))
    assert _fields("Shop 99911 boom giá", f"SKU {ten}. Mã KM KM-9901-0001.")["ready"] == 1
    assert _fields("Shop 99911 boom giá", f"SKU {ten}, 99000211. Mã KM KM-9901-0001.")["missing"] == [
        "quá 10 mã sản phẩm một lượt (ticket có 11 mã)"]
    five = ", ".join(f"KM-9901-000{n}" for n in range(1, 6))
    assert _fields("Shop 99911 boom giá", f"SKU 99000131. Mã KM {five}.")["ready"] == 1
    assert _fields("Shop 99911 boom giá", f"SKU 99000131. Mã KM {five}, KM-9901-0006.")["missing"] == [
        "quá 5 mã khuyến mãi một lượt (ticket có 6 mã)"]
    twice = _fields("Shop 99911 boom giá", "SKU 99000131. Mã KM KM-9901-0001, km-9901-0001, KM-9901-0001.")
    assert twice["promos"] == ["KM-9901-0001"]  # mã lặp bỏ trùng, không phân biệt hoa thường


def test_no_monitor_stops_every_step_after_the_ticket_read_and_says_why_once():
    from services.runtime.specs.guard import eval_guard_tristate

    has = "s00c_ticket_fields.rows_derived.0.has_monitor"
    for sid in STEPS[STEPS.index("s05a_dates"):]:
        assert has + " == 1" in _step(sid)["guard"], sid
        vars_ = {"s00c_ticket_fields": {"rows_derived": [{"has_monitor": 0, "ready": 0}]},
                 "s06c_conclusion_order": {"rows_sorted": [{"conclusion": "x", "check_id": "unexplained"}]}}
        assert eval_guard_tristate(_step(sid)["guard"], vars_) is False, sid
    fold = _step("s05c_gather")["degrade_when_skipped"]["cases"][0]
    assert fold["when"] == has + " != 1" and fold["reason"].startswith("Ticket chưa có Monitor")
    d = _cases()["x01_no_monitor_degrades"]["expect"]["decisions"]
    assert d["run.status"] == "degraded" and d["run.error"].startswith("Ticket chưa có Monitor")
    assert [d["calls." + t] for t in ("ict-boom-read.getBoomStatus", "ict-boom-read.getProductBySku",
                                       "ict-promotion-read.getPromotionByCode",
                                       "ict-promotion-read.getPromotionRulesByCode")] == [0, 0, 0, 0]
    assert d["writes"] == 0 and d["steps.s07e_handoff.status"] == "skipped"


def test_every_other_golden_ticket_has_a_monitor():
    for cid, case in _cases().items():
        out = case["mock"]["records"]["jira-requester-read"][0]["outputs"]["jira_get_issue"]
        assert ("monitor_email" in out) is (cid != "x01_no_monitor_degrades"), cid


# ------------------------------------------------------------------------------------------------ R-6: hand-over, PII
def test_one_hand_over_to_w1_02_with_declared_inputs_and_a_single_card():
    hand = _step("s07e_handoff")
    params = hand["params"]
    assert hand["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.3.0"}
    assert (params["allowed_targets"], params["target_workflow"]) == (["wf_ams_w1_02"], "wf_ams_w1_02")
    assert params["single_card"] is True and params["item_key"] == "${issue_key}:conclusion"
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    declared = {i["name"] for w in w1["workflows"] if w["id"] == "wf_ams_w1_02" for i in w["definition"]["inputs"]}
    assert set(params["handoff_inputs"]) <= declared
    assert set(params["business_keys"]) <= set(params["handoff_inputs"])
    for key, value in params["handoff_inputs"].items():  # bài học #2371: ô này chỉ nhận đường dẫn, không biểu thức
        assert re.fullmatch(r"\$\{[A-Za-z0-9_.?]+\}", value), (key, value)
    assert [sid for sid, s in _steps().items() if s["skill_ref"]["skill_id"].startswith("jira_")] == []  # chỉ đọc


#: dữ liệu nhân viên / khách hàng không được xuất hiện ở chữ người dùng thấy
PII_WORDS = ("updateBy", "updater", "NV-MOCK", "customer", "phone", "sđt", "số điện thoại", "email", "@mock.example")


def test_the_workflow_never_reads_the_staff_code_or_customer_data():
    """AD-4: ``updateBy`` (mã nhân viên cập nhật cơ cấu) không được đọc ở bất cứ bước nào, không xuất hiện ở ảnh / thẻ."""
    definition = _wf()["definition"]
    # đầu vào «handoff_only» (customer_phone…) do W1-01 chuyển chung cho mọi UC, workflow này không đọc: chỉ xét các bước + thẻ
    body = json.dumps({"steps": definition["steps"], "result_steps": definition["result_steps"]}, ensure_ascii=False)
    for word in ("updateBy", "updater", "customer_phone", "customerPhone", "customer_name", "customerName"):
        assert word not in body, word  # «phone_imei» (mẫu regex loại số điện thoại / IMEI khỏi mã SKU) không phải dữ liệu khách
    columns = {c for card in definition["result_steps"] for c in card["columns"]}
    evidence = _step("s07b_evidence")["params"]
    columns |= {m["from"] for m in evidence["column_map"]} | set(evidence["columns"])
    assert not [c for c in columns if re.search(r"updateBy|updater|staff|employee|phone|customer|email", c, re.I)], columns
    from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_TABLES

    assert len(definition["result_steps"]) <= CHAT_RESULT_MAX_TABLES  # R-8: thẻ kết quả trong trần của chat
    assert all(len(card["columns"]) <= CHAT_RESULT_MAX_COLUMNS for card in definition["result_steps"])


def test_the_mock_data_does_carry_a_staff_code_so_the_golden_check_means_something():
    rules = json.loads((ROOT / "tools/mcp_mock/fixtures/ict-promotion-read.json").read_text("utf-8"))
    assert "NV-MOCK-9" in json.dumps(rules, ensure_ascii=False)


def test_no_golden_note_reply_or_evidence_carries_a_staff_code_or_customer_data():
    for cid, case in _cases().items():
        d = case["expect"]["decisions"]
        text = json.dumps({k: v for k, v in d.items() if k.startswith("outputs.s07")}, ensure_ascii=False)
        assert not [w for w in PII_WORDS if w.lower() in text.lower()], (cid, [w for w in PII_WORDS if w.lower() in text.lower()])
    assert "updateBy" not in GOLDEN.read_text("utf-8")  # kể cả tên trường


# ------------------------------------------------------------------------------------------------ chữ người dùng
#: nội bộ quy trình / hệ thống không được lên comment cho requester
INTERNAL = ("Bước", "s0", "ams_", "wf_", "INC-21", "check_id", "rows_", "None", "{", "}", "[", "]", "__", "  ", "..", " .",
            "run_id", "UTC", "aegis", "getBoom", "getPromotion", "getProduct", "lookup_", "itemInput", "promotionExclude",
            "hotSale", "boom_", "promo_", "shop_not", "sku_not", "need_info", "unexplained", "excluded_by", "ByOrder", "ByProduct",
            "Dear", "null", "true", "false")


def _requester_texts() -> list[tuple[str, str]]:
    """(nơi, chữ) mà requester đọc: câu ở bảng kết luận + ``reply_text`` của từng ca golden."""
    out = []
    for r in _table("ams_w2_conclusions")["rows"]:
        if r["use_case"] == "INC-21.2":
            out += [(f"table:{r['conclusion']}:result", r["requester_reply_result"]),
                    (f"table:{r['conclusion']}:cause", r["requester_reply_cause"])]
    for cid, case in _cases().items():
        for key, value in case["expect"]["decisions"].items():
            if key.endswith(("s07c_ticket_text.rows_derived.0.reply_text",)) and value:
                out.append((f"golden:{cid}", value))
    return [x for x in out if x[1]]


def test_the_text_the_requester_reads_has_no_technical_word():
    texts = _requester_texts()
    assert len(texts) > 40, len(texts)
    for where, text in texts:
        assert not [w for w in INTERNAL if w in text], (where, [w for w in INTERNAL if w in text], text)
        assert text[0].isupper() or text[0].islower() and where.endswith(":result"), (where, text)


def test_the_hand_over_note_names_no_step_table_or_field():
    """``ticket_note`` đi cho PL Data: được nêu mã KM / SKU / shop, nhưng không tên bước, bảng, cột, mã kết luận."""
    bad = ("Bước", "s0", "ams_", "wf_", "check_id", "rows_", "None", "__", "run_id", "getBoom", "getPromotion", "lookup_",
           "itemInput", "promotionExclude", "hotSale", "boom_missing", "promo_not_", "shop_not", "sku_not", "need_info",
           "boom_data_stale", "excluded_by_hotsale", "unexplained", "{", "}")
    for cid, case in _cases().items():
        note = case["expect"]["decisions"].get("outputs.s07c_ticket_text.rows_derived.0.ticket_note")
        if note:
            assert not [w for w in bad if w in note], (cid, [w for w in bad if w in note])


# ------------------------------------------------------------------------------------------------ R-4: brute force
def _flag_grid() -> list[dict]:
    rows = []
    for b in itertools.product((0, 1), repeat=6):
        for scope, kind, hot, stale in itertools.product(("listed", "excluded", "not_listed", "unknown"),
                                                         ("on_boom", "not_on_boom", "unknown"), (0, 1), (0, 1)):
            rows.append(dict(zip(("lookup_ok", "need_info", "boom_ok", "promo_found", "in_effect", "shop_ok"), b),
                             sku_scope=scope, scope_out=1 if scope in ("excluded", "not_listed") else 0,
                             boom_kind=kind, excluded_by_hotsale=hot, boom_stale=stale))
    return rows


def test_every_flag_combination_matches_exactly_one_rule_and_as_the_spec_says():
    """Mọi tổ hợp cờ (3072: 6 cờ nhị phân × 4 phạm vi SKU × 3 giá trị boom_kind × 2 × 2): 0 khớp 0 luật, 0 khớp 2 luật."""
    rules = _step("s06a_detect")["params"]["rules"]
    rows = _flag_grid()
    got = _decide(rules, [{f: r[f] for f in FLAGS} for r in rows])
    assert len(rows) == 3072
    assert not [(r, g) for r, g in zip(rows, got) if not g or ";" in g][:3]
    assert got == [_expected(r) for r in rows]
    assert set(got) == RULES
    for row, concl in zip(rows, got):  # AD-6: unknown chỉ có thể khớp luật 10 (hoặc đã dừng ở luật 1-6)
        if row["boom_kind"] == "unknown":
            assert concl not in ("promo_kind_not_on_boom", "excluded_by_hotsale", "boom_data_stale"), (row, concl)
        if row["boom_kind"] == "not_on_boom" and concl == "promo_kind_not_on_boom":
            assert row["sku_scope"] == "listed"  # AD-13: luật 7 đòi SKU nằm trong cơ cấu


def _raw_pairs() -> list[dict]:
    """Đầu vào thật của s05e (một dòng mỗi SKU × mã KM) trên lưới dữ liệu thô — boom, PIM, cơ cấu, quy tắc, lỗi tra."""
    from_to = lambda a, b: {"fromDate": a, "toDate": b}  # noqa: E731
    live = from_to("2026-12-01T00:00:00+07:00", "2026-12-31T23:59:59+07:00")
    ended = from_to("2026-12-01T00:00:00+07:00", "2026-12-06T23:59:59+07:00")
    booms = [{"totalCount": 0, "items": []}, _boom(["BoomCauHinh"]), _boom(["BoomGia", "BoomCauHinh"]),
             _boom(["BoomGia", "BoomGia_Hotsale", "BoomCauHinh"], hotsale="KM-9910-0001")]
    pims = [{"skuCode": "99000131"}, {}]
    promos = [{}, {"code": "KM-9901-0001", **live}, {"code": "KM-9901-0001", **ended},
              {"code": "KM-9901-0001", **live, "shopConditions": [{"shopCode": "99912"}]},
              {"code": "KM-9901-0001", **live, "itemInputs": [{"itemCode": "99000149"}]},
              {"code": "KM-9901-0001", **live, "itemInputExcludes": ["99000131"]},
              {"code": "KM-9901-0001", **live, "itemInputs": [{"categoryCode": "C1"}]},
              {"code": "KM-9901-0001", **live, "installmentConditions": [{"tenures": [6]}]}]
    rulesets = [{"outputs": [], "promotionExcludes": []},
                {"outputs": [{"discount": 300000}], "promotionExcludes": []},
                {"outputs": [{"couponCode": "PMH1"}], "promotionExcludes": []},
                {"outputs": [{"qualifierCode": "3", "quantity": 1}], "promotionExcludes": []},          # BH 1 đổi 1: loại chưa ánh xạ
                {"outputs": [{"discount": 0, "couponCode": "", "giftCode": None}], "promotionExcludes": []},
                {"outputs": [{"discount": 300000}, {"qualifierCode": "3", "quantity": 1}], "promotionExcludes": []},
                {"outputs": [{"discount": 300000}], "promotionExcludes": [{"code": "KM-9910-0001"}]},
                {"outputs": [{"qualifierCode": "3", "quantity": 1}], "promotionExcludes": [{"code": "KM-9910-0001"}]},
                {"outputs": [{"discount": 300000}], "creationTime": "2026-12-06T13:30:00Z"},           # sau lần cập nhật boom
                {"outputs": [{"discount": 300000}], "creationTime": "2026-11-25T02:00:00Z"},
                {"outputs": [{"qualifierCode": "3", "quantity": 1}], "creationTime": "2026-12-06T13:30:00Z"}]
    rows = []
    for boom, pim, promo, rules, err in itertools.product(booms, pims, promos, rulesets, ("", "RSA In Bom: 503")):
        rows.append({"sku": "99000131", "promo_code": "KM-9901-0001", "boom": boom, "pim": pim, "promo": promo,
                     "rules": rules, "lookup_error": err})
    return rows


def _boom(groups: list[str], hotsale: str = "") -> dict:
    item = {"templates": [{"groupCode": g} for g in groups], "lastModificationTime": "2026-12-06T13:05:00Z"}
    if hotsale:
        item["hotSalePromotionCode"] = hotsale
    return {"totalCount": 1, "items": [item]}


def _s05e_input(row: dict, kinds: list[dict], **over) -> dict:
    dates = {"2026-12-01T00:00:00+07:00": "2026-12-01 00:00:00", "2026-12-31T23:59:59+07:00": "2026-12-31 23:59:59",
             "2026-12-06T23:59:59+07:00": "2026-12-06 23:59:59", "2026-12-06T13:05:00Z": "2026-12-06 20:05:00",
             "2026-12-06T13:30:00Z": "2026-12-06 20:30:00", "2026-11-25T02:00:00Z": "2026-11-25 09:00:00"}
    return {"use_case": "INC-21.2", "project": "FADS", "shop": "99911", "ready": 1, "missing_text": "",
            "groups_wanted": ["BoomGia", "BoomGia_Hotsale"], "groups_named": 0, "date_a": dates, "day_only": {},
            "cv": "2026-12-07 10:00:00", "ct": "03:00", "vn_off": 7, "created_text": "07/12/2026 10:00 giờ VN",
            "kinds": kinds, **row, **over}


def _facts(kinds: list[dict]) -> list[dict]:
    return _derive_many(_step("s05e_pair_facts")["params"], [_s05e_input(r, kinds) for r in _raw_pairs()])


def test_every_real_fact_row_matches_exactly_one_rule_with_the_three_boom_kinds():
    """Brute force trên cái s05e THẬT dẫn ra (không phải cờ viết tay): bảng loại KM đã ship + một dòng thử on_boom = false
    để cả ba giá trị boom_kind xuất hiện; mỗi dòng đúng một luật và đúng như bảng spec."""
    rules = _step("s06a_detect")["params"]["rules"]
    shipped = _table("ams_boom_promo_outputs")["rows"]
    assert all(r["on_boom"] is True for r in shipped)  # AD-13: bảng khởi tạo không có dòng on_boom = false
    facts = _facts(shipped + [TRIAL_ROW])
    assert len(facts) == 1408  # 4 boom × 2 PIM × 8 cơ cấu × 11 bộ quy tắc × (không lỗi | lỗi tra)
    got = _decide(rules, [{f: r[f] for f in FLAGS} for r in facts])
    assert not [(r["sku"], g) for r, g in zip(facts, got) if not g or ";" in g][:3]
    assert got == [_expected(r) for r, _ in zip(facts, got)]
    assert {r["boom_kind"] for r in facts if r["promo_found"]} == {"on_boom", "not_on_boom", "unknown"}
    assert set(got) == RULES
    for r, concl in zip(facts, got):
        if r["boom_kind"] == "unknown":
            assert concl not in ("promo_kind_not_on_boom", "excluded_by_hotsale", "boom_data_stale"), (r, concl)
    # chỉ bảng đã ship (không dòng thử): không dòng nào ra not_on_boom ⇒ luật 7 chưa với tới (đúng AD-13)
    shipped_only = _facts(shipped)
    assert "not_on_boom" not in {r["boom_kind"] for r in shipped_only}
    assert "promo_kind_not_on_boom" not in set(_decide(rules, [{f: r[f] for f in FLAGS} for r in shipped_only]))


def test_the_kind_comes_from_the_table_so_a_new_row_changes_the_kind_without_touching_the_workflow():
    """Một dòng bảng on_boom = false đổi «BH 1 đổi 1» từ unknown sang not_on_boom; giá gạch + BH hỗn hợp vẫn on_boom."""
    shipped = _table("ams_boom_promo_outputs")["rows"]
    rows = [r for r in _raw_pairs() if r["promo"].get("code") and not r["lookup_error"] and r["boom"]["totalCount"]
            and r["pim"] and not r["promo"].get("installmentConditions") and not r["rules"].get("promotionExcludes")
            and r["rules"].get("creationTime") != "2026-12-06T13:30:00Z"]
    by_outputs = {}
    for kinds, tag in ((shipped, "shipped"), (shipped + [TRIAL_ROW], "trial")):
        for r, f in zip(rows, _derive_many(_step("s05e_pair_facts")["params"], [_s05e_input(r, kinds) for r in rows])):
            by_outputs.setdefault(json.dumps(r["rules"]["outputs"]), {})[tag] = f["boom_kind"]
    assert by_outputs[json.dumps([{"qualifierCode": "3", "quantity": 1}])] == {"shipped": "unknown", "trial": "not_on_boom"}
    assert by_outputs[json.dumps([{"discount": 300000}])] == {"shipped": "on_boom", "trial": "on_boom"}
    assert by_outputs[json.dumps([{"discount": 300000}, {"qualifierCode": "3", "quantity": 1}])] == {
        "shipped": "on_boom", "trial": "on_boom"}
    assert by_outputs[json.dumps([])] == {"shipped": "unknown", "trial": "unknown"}
    assert by_outputs[json.dumps([{"discount": 0, "couponCode": "", "giftCode": None}])] == {
        "shipped": "unknown", "trial": "unknown"}


# ------------------------------------------------------------------------------------------------ AD-13: luật 7
TRIAL_CASES = ["f5_warranty_swap_kind_unknown_goes_to_data", "g7_excluded_but_kind_unknown_goes_to_data",
               "l2_hotsale_month_and_warranty_swap", "f1_price_discount_is_on_boom"]


def _trial_pack() -> dict:
    pack = _pack()
    _table("ams_boom_promo_outputs", pack)["rows"].append(copy.deepcopy(TRIAL_ROW))  # chỉ trong bộ nhớ, trước khi biên dịch
    return pack


def _trial_expect() -> dict[str, dict]:
    cases = _cases()
    out = {}
    for cid in TRIAL_CASES:
        decisions = {k: v for k, v in cases[cid]["expect"]["decisions"].items()
                     if k.startswith(("run.", "writes", "human", "calls.", "steps.s07e", "outputs.s07e"))}
        out[cid] = {"decisions": decisions, "evidence": cases[cid]["expect"]["evidence"]}
    d5 = out["f5_warranty_swap_kind_unknown_goes_to_data"]["decisions"]
    d5 |= {"outputs.s05e_pair_facts.rows_derived.0.boom_kind": "not_on_boom",
           "outputs.s06a_detect.decisions.0.check_id": "promo_kind_not_on_boom",
           "outputs.s06c_conclusion_order.rows_sorted.0.check_id": "promo_kind_not_on_boom",
           "outputs.s06c_conclusion_order.rows_sorted.0.pl": "Data",
           "outputs.s06c_conclusion_order.rows_sorted.0.priority": 8.0,
           "outputs.s07c_ticket_text.rows_derived.0.pl_classify_only": True,
           "outputs.s07c_ticket_text.rows_derived.0.reply_only": True}
    # AD-6 + thứ tự luật: «BH 1 đổi 1» không lên boom đứng TRƯỚC luật loại trừ hotsale (luật 7 < luật 8)
    out["g7_excluded_but_kind_unknown_goes_to_data"]["decisions"] |= {
        "outputs.s06a_detect.decisions.0.check_id": "promo_kind_not_on_boom",
        "outputs.s06c_conclusion_order.rows_sorted.0.check_id": "promo_kind_not_on_boom"}
    # 3 mã trên một SKU: chỉ mã BH 1 đổi 1 đổi kết luận; ticket vẫn theo dòng ưu tiên cao nhất (unexplained = 1)
    d2 = out["l2_hotsale_month_and_warranty_swap"]["decisions"]
    d2 |= {"outputs.s06a_detect.decisions.0.check_id": "unexplained", "outputs.s06a_detect.decisions.1.check_id": "unexplained",
           "outputs.s06a_detect.decisions.2.check_id": "promo_kind_not_on_boom",
           "outputs.s06c_conclusion_order.rows_sorted.0.check_id": "unexplained"}
    # giá gạch vẫn on_boom: ca f1 không đổi
    out["f1_price_discount_is_on_boom"]["decisions"] |= {
        "outputs.s06a_detect.decisions.0.check_id": "boom_data_stale",
        "outputs.s05e_pair_facts.rows_derived.0.boom_kind": "on_boom"}
    return out


def test_a_trial_row_not_on_boom_concludes_promo_kind_not_on_boom_through_the_real_workflow(tmp_path):
    golden = _golden_with_cases(tmp_path, TRIAL_CASES, _trial_expect())
    code, scores = _run(golden, tmp_path / "trial", _trial_pack())
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0 and scores["metrics"]["unapproved_writes"] == 0


def test_without_the_trial_row_the_same_cases_do_not_reach_rule_7(tmp_path):
    """Đỏ khi gỡ dòng bảng thử: chính các kỳ vọng trên, chạy trên pack đã ship, không đạt (AD-6: unknown ⇒ unexplained)."""
    golden = _golden_with_cases(tmp_path, TRIAL_CASES, _trial_expect())
    code, scores = _run(golden, tmp_path / "shipped", _pack())
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} == set(TRIAL_CASES) - {"f1_price_discount_is_on_boom"}


def test_the_trial_row_conclusion_replies_with_the_ams_sentence_and_hands_over_by_pl_only(tmp_path):
    from services.runtime.ai.eval import workflow_golden_score as sc

    golden = _golden_with_cases(tmp_path, TRIAL_CASES[:1])
    _run(golden, tmp_path / "t", _trial_pack())
    view = sc.build_view(sc.load_results(tmp_path / "t")[TRIAL_CASES[0]])
    value = lambda p: sc.resolve_view(view, p)[1]  # noqa: E731
    reply = value("outputs.s07c_ticket_text.rows_derived.0.reply_text")
    assert "Loại KM này không lên boom theo quy định hiện hành." in reply
    assert (value("outputs.s07c_ticket_text.rows_derived.0.handoff_pl"), value("outputs.s07e_handoff.target_workflow")) == (
        "Data", "wf_ams_w1_02")
    assert not [w for w in INTERNAL if w in reply], reply


# ------------------------------------------------------------------------------------------------ golden: phủ + đỏ khi bỏ luật
GOLDEN_KINDS = {"need_info", "boom_missing", "promo_not_found", "promo_not_in_effect", "shop_not_applied", "sku_not_in_promo",
                "excluded_by_hotsale", "boom_data_stale", "unexplained", "lookup_failed", "degraded"}


def _golden_facts() -> list[tuple[str, dict]]:
    out = []
    for case in _cases().values():
        d = case["expect"]["decisions"]
        for n in range(12):
            key = f"outputs.s05e_pair_facts.rows_derived.{n}."
            if key + "boom_kind" not in d:
                break
            out.append((d[f"outputs.s06a_detect.decisions.{n}.check_id"], {f: d[key + f] for f in FLAGS}))
    return out


def test_the_golden_covers_every_conclusion_but_rule_7_and_the_edge_cases():
    cases = _cases()
    assert len(cases) >= 90
    assert {c["kind"] for c in cases.values()} >= GOLDEN_KINDS  # mỗi kết luận (trừ luật 7: xem test dòng bảng thử) ít nhất một ca
    assert {c["kind"] for c in cases.values()} - GOLDEN_KINDS <= {"promo_kind_not_on_boom"}
    ids = set(cases)
    for edge in ("x01_no_monitor_degrades", "x02_no_image_asks_requester", "x06_eleven_skus_asks_requester",
                 "x07_six_codes_asks_requester", "x08_ten_skus_five_codes_is_the_limit",
                 "k3_pim_403_on_one_sku_other_concludes", "k7_every_sku_boom_error",
                 "k6_monitor_without_promotion_permission_403", "j4_repeated_code_is_read_once"):
        assert edge in ids, edge
    for cid, case in cases.items():
        d = case["expect"]["decisions"]
        assert d["writes"] == 0 and d["writes_before_approval"] == 0 and d["human_approvals"] == 0, cid  # chỉ đọc


def test_the_edge_limits_ask_back_with_zero_ict_calls_and_the_limit_itself_runs():
    cases = _cases()
    none = ["ict-boom-read.getBoomStatus", "ict-boom-read.getProductBySku", "ict-promotion-read.getPromotionByCode",
            "ict-promotion-read.getPromotionRulesByCode"]
    for cid in ("x02_no_image_asks_requester", "x03_no_promo_code_asks_requester", "x04_no_shop_asks_requester",
                "x05_no_sku_asks_requester", "x06_eleven_skus_asks_requester", "x07_six_codes_asks_requester"):
        d = cases[cid]["expect"]["decisions"]
        assert d["outputs.s06c_conclusion_order.rows_sorted.0.check_id"] == "need_info", cid
        assert all(d["calls." + t] == 0 for t in none), cid
        assert d["outputs.s00c_ticket_fields.rows_derived.0.ready"] == 0, cid
    assert "quá 10 mã sản phẩm" in cases["x06_eleven_skus_asks_requester"]["expect"]["decisions"][
        "outputs.s00c_ticket_fields.rows_derived.0.missing_text"]
    assert "quá 5 mã khuyến mãi" in cases["x07_six_codes_asks_requester"]["expect"]["decisions"][
        "outputs.s00c_ticket_fields.rows_derived.0.missing_text"]
    limit = cases["x08_ten_skus_five_codes_is_the_limit"]["expect"]["decisions"]  # đúng 10 SKU: vẫn chạy, mỗi SKU gọi một lần
    assert (limit["calls.ict-boom-read.getBoomStatus"], limit["calls.ict-boom-read.getProductBySku"]) == (10, 10)
    repeated = cases["j4_repeated_code_is_read_once"]["expect"]["decisions"]  # mã lặp bỏ trùng: mỗi tool mã chỉ gọi 2 lần
    assert (repeated["calls.ict-promotion-read.getPromotionByCode"],
            repeated["calls.ict-promotion-read.getPromotionRulesByCode"]) == (2, 2)


def test_lookup_errors_keep_the_other_rows_and_every_failed_row_degrades_without_a_hand_over():
    cases = _cases()
    one = cases["k3_pim_403_on_one_sku_other_concludes"]["expect"]["decisions"]
    assert (one["outputs.s06a_detect.decisions.0.check_id"], one["outputs.s06a_detect.decisions.1.check_id"]) == (
        "lookup_failed", "unexplained")
    assert one["run.status"] == "succeeded" and one["steps.s07e_handoff.status"] == "succeeded"
    assert "tài khoản chạy chưa có quyền xem dữ liệu này" in one["outputs.s07c_ticket_text.rows_derived.0.ticket_note"]
    for cid in ("k5_rules_tool_503_every_row_failed", "k6_monitor_without_promotion_permission_403",
                "k7_every_sku_boom_error", "k8_every_code_failed"):
        d = cases[cid]["expect"]["decisions"]
        assert d["run.status"] == "degraded" and d["steps.s07e_handoff.status"] == "skipped", cid
        assert d["outputs.s06c_conclusion_order.rows_sorted.0.check_id"] == "lookup_failed", cid
        assert d["run.error"].startswith("Chưa tra được cặp SKU × mã khuyến mãi nào"), cid
    # 403 Promotion (Monitor chưa có quyền, INC-02.1 E2E 30/11): lý do nói rõ thiếu quyền, không ra kết luận nghiệp vụ
    denied = cases["k6_monitor_without_promotion_permission_403"]["expect"]["decisions"]
    assert denied["run.error"].count("tài khoản chạy chưa có quyền xem dữ liệu này") == 2
    assert not {"promo_not_found", "unexplained"} & {denied["outputs.s06a_detect.decisions.0.check_id"]}
    # lỗi hệ thống (503) của một lời gọi: platform giữ bàn giao (SystemFaultHeld), lượt báo lỗi — không kết luận trên dữ liệu thiếu
    for cid in ("k1_boom_error_on_one_sku_other_concludes", "k2_pim_503_on_one_sku_other_concludes",
                "k4_promotion_503_on_one_code_other_concludes"):
        d = cases[cid]["expect"]["decisions"]
        assert d["run.status"] == "failed" and "SystemFaultHeld" in d["run.error"], cid


def test_the_golden_facts_conclude_as_pinned_and_each_rule_is_needed():
    rules = _step("s06a_detect")["params"]["rules"]
    facts = _golden_facts()
    assert len(facts) > 90
    assert _decide(rules, [f for _c, f in facts]) == [c for c, _f in facts]
    for rid in dict.fromkeys(r["id"] for r in rules):
        if rid == "promo_kind_not_on_boom":
            continue  # luật 7: không có dòng golden (AD-13), được chấm ở test dòng bảng thử
        fewer = [r for r in rules if r["id"] != rid]
        assert _decide(fewer, [f for _c, f in facts]) != [c for c, _f in facts], rid


def _without_rule(rid: str):
    def mutate(pack: dict) -> None:
        step = _steps(pack)["s06a_detect"]
        step["params"]["rules"] = [r for r in step["params"]["rules"] if r["id"] != rid]
    return mutate


def _unknown_counts_as_on_boom(pack: dict) -> None:
    """Đảo AD-6: kind chưa ánh xạ coi là on_boom (⇒ KM lạ bị báo «loại này đã lên boom»)."""
    for d in _steps(pack)["s05e_pair_facts"]["params"]["derivations"]:
        if d["as"] == "boom_kind":
            d["expr"] = "'on_boom' if col['kind_on'] == 1 or len(col['out_hits']) == 0 else 'not_on_boom'"


@pytest.mark.parametrize(("mutate", "red"), [
    (_without_rule("excluded_by_hotsale"), {"g1_hotsale_excluded_by_order", "g6_hotsale_in_second_exclude_row"}),
    (_without_rule("promo_not_in_effect"), {"c01_ended_yesterday", "c02_not_started"}),
    (_unknown_counts_as_on_boom, {"f5_warranty_swap_kind_unknown_goes_to_data", "f6_no_outputs_kind_unknown"}),
], ids=["no-hotsale-rule", "no-effect-rule", "unknown-kind-as-on-boom"])
def test_the_golden_is_red_when_a_rule_or_the_unknown_kind_guard_is_reverted(tmp_path, mutate, red):
    pack = _pack()
    mutate(pack)
    ids = sorted(red | {"i1_everything_ok"})
    code, scores = _run(_golden_with_cases(tmp_path, ids), tmp_path / "red", pack)
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} == red


def test_the_broken_golden_exits_non_zero(tmp_path):
    code, scores = _run(GOLDEN.with_name(f"{WF}_broken.jsonl"), tmp_path / "broken", _pack())
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ------------------------------------------------------------------------------------------------ #3214: ngày «không có dữ liệu» của ICT
def test_ict_no_data_date_is_not_a_moment_and_the_case_is_red_without_the_filter(tmp_path):
    """ICT trả creationTime ``0001-01-01T00:00:00`` cho mã KM không tồn tại. Khi SKU cũng không có trên boom, đó là mốc
    duy nhất của ``s05a_dates``; nếu vào danh sách thì ``s05b_dates_vn`` dừng (mọi giá trị của cột đều không đọc được).
    Ca b4 (SKU không có boom + mã không tồn tại) phải đạt trên pack đã ship và đỏ khi bỏ bộ lọc ở ``texts``."""
    cid = "b4_sku_not_in_boom_and_code_not_found"
    code, scores = _run(_golden_with_cases(tmp_path, [cid]), tmp_path / "shipped", _pack())
    assert code == 0 and scores["cases"][0]["strict"], scores["cases"]
    pack = copy.deepcopy(_pack())
    texts = next(d for d in _steps(pack)["s05a_dates"]["params"]["derivations"] if d["as"] == "texts")
    mutated = texts["expr"].split(" and not regex_match(")[0] + "]"
    assert mutated != texts["expr"]
    texts["expr"] = mutated
    code, scores = _run(_golden_with_cases(tmp_path, [cid]), tmp_path / "unfiltered", pack)
    assert code == 1 and not scores["cases"][0]["strict"]
