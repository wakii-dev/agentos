"""#2578 (dẫn #2302, spec ams-inc-12-1-aegis AD-23 Phương án C):
W1-01 routing keywords for INC-12.1 / INC-12.3 and unrouted INC-12.2 / INC-12.4 split.
All test fixtures are anonymized (no real order codes, no PII).
"""
from __future__ import annotations

import asyncio
import json
import random
import re
from pathlib import Path

import pandas as pd

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.expr_text import _fold_text
from services.runtime.text_utils import strip_accents_vi
from services.runtime.workforce_seed.pack_tables import MAX_CELL_CHARS, table_problems
from services.tests.test_s1_w1_pack import _pack, _step, _table, _w1_01_route, effective_step

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
INC12_UCS = ("INC-12.1", "INC-12.2", "INC-12.3", "INC-12.4")


def _score_row(text: str, rules: list, *, project: str = "FADS", attachments: list | None = None) -> tuple[str, dict[str, float]]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    step = effective_step(next(st for st in wf["steps"] if st["id"] == "s07a_project_key"))
    row = {
        "key": f"{project}-1",
        "text": text,
        "use_case_code": "",
        "target_user": "",
        "comments": None,
        "attachments": attachments,
        "kw_rules": rules,
    }
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    r = out.iloc[0]
    return r["use_case"] or "", dict(r["kw_scores"] or [])


def test_2578_pack_structure_versions_and_regex_bounds():
    pack = _pack()
    kw_table = next(t for t in pack["tables"] if t["name"] == "ams_use_case_keywords")
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    auth = json.loads((ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))

    assert kw_table["version"] == "1.52.0"
    assert wf["version"] == "1.172.1" and wf["status"] == "published"  # #2583: W1-01 1.100.6 (spec ams-w1-01-keyword-fix nháp 6: ams_use_case_keywords 1.38.1 — siết từ khoá; overlay chỉ nâng version); #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    assert auth["workflows"]["wf_ams_w1_01"]["version"] == "1.172.1"  # #2583: W1-01 1.100.6 (spec ams-w1-01-keyword-fix nháp 6: ams_use_case_keywords 1.38.1 — siết từ khoá; overlay chỉ nâng version); #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    assert auth["workflows"]["wf_ams_w1_01"]["status"] == "published"

    rows = kw_table["rows"]
    by_uc = {uc: [r for r in rows if r["use_case"] == uc] for uc in INC12_UCS}
    # #2583 (spec ams-w1-01-keyword-fix): +4 online-sign INC-12.3, +3 INC-12.4 (online
    # thu hộ route to shop UC per OQ-12). The spec's combined-guard rows exceeded
    # MAX_CELL_CHARS=500, so each doubly-guarded w2 row was split into two w1 rows
    # (one guard each, none_of duplicated; winners verified identical) →
    # 6 INC-12.1 + 8 INC-12.3 + 4 INC-12.2 + 4 INC-12.4 = 22 rows.
    # #2583 OQ-9 (xoá, owner 07/12): the two «nộp tiền ngân hàng» w1 rows of
    # INC-12.2/12.4 are gone — nộp-tiền tickets no longer route to INC-12.x.
    assert (len(by_uc["INC-12.1"]), len(by_uc["INC-12.3"])) == (6, 8)
    assert (len(by_uc["INC-12.2"]), len(by_uc["INC-12.4"])) == (4, 4)
    assert all(r["project"] == "FADS" for r in by_uc["INC-12.2"] + by_uc["INC-12.4"])
    assert all(r["weight"] == 1 for r in by_uc["INC-12.2"])
    assert all(r["weight"] == 2 for r in by_uc["INC-12.4"])
    assert max(r["weight"] for r in by_uc["INC-12.1"]) == 1
    assert max(r["weight"] for r in by_uc["INC-12.3"]) == 2

    # Every pattern <= 200 chars (expr_text._MAX_REGEX_PATTERN) & every cell <= 500 (pack_tables.MAX_CELL_CHARS)
    assert table_problems(kw_table) == []
    for uc in INC12_UCS:
        for r in by_uc[uc]:
            assert len("\n".join(r["all_of"])) <= MAX_CELL_CHARS
            assert len("\n".join(r["none_of"])) <= MAX_CELL_CHARS
            for pat in r["all_of"] + r["none_of"]:
                re.compile(pat)
                folded = _fold_pattern(pat)
                re.compile(folded)
                assert len(pat) <= 200 and len(folded) <= 200, (uc, len(pat), pat)

    # #2579 (spec ams-inc-12-2-aegis Nháp 10) adds INC-12.2 → wf_ams_inc_12_2; Nháp 12 R-18 adds
    # INC-12.4 → the same workflow (no wf_ams_inc_12_4; test_ams_2579_inc124_branch)
    routes = {r["use_case"] for r in _table(pack, "ams_use_case_routes")}
    fields = {r["use_case"] for r in _table(pack, "ams_use_case_fields")}
    allowed = set(_step(pack, "wf_ams_w1_01", "s07c_action")["params"]["allowed_targets"])
    assert {"INC-12.2", "INC-12.4"} <= routes
    assert {"INC-12.2", "INC-12.4"} <= fields
    assert "wf_ams_inc_12_2" in allowed and "wf_ams_inc_12_4" not in allowed


def test_2578_target_inc12_3_and_sample_inc12_1_cases():
    rules = _table(_pack(), "ams_use_case_keywords")
    # 8 target INC-12.3 tickets (anonymized)
    target_12_3 = [
        "[30298] Thẻ nạp đã có tiền nhưng chưa gửi mã thẻ cho KH",
        "Shop 30298 đơn thẻ nạp / sim du lịch chưa gửi QR, nhờ kiểm tra NCC",
        "RSA Ecom đơn thẻ nạp 30298-MOCK-2578-000001 chưa update trạng thái cuối NCC",
        "3 đơn thẻ nạp 30298-MOCK-2578-000002 chưa có KQ từ NCC",
        "Shop 30298 đơn sim du lịch chưa hoàn tất. Mong muốn: hoàn tất đơn",
        "Shop 30298 đơn sim du lịch chưa tự động hoàn tất. Mong muốn: hoàn tất đơn",
        "Shop 30298 đơn sim du lịch chưa tự động hoàn tất gửi key/QR. Hoàn tất đơn",
        "[30298] ||*Shop*|30298| sim du lịch NCC trả kết quả không thành công",
    ]
    for txt in target_12_3:
        uc, sc = _score_row(txt, rules)
        # >= 2.0: #2583 — a ticket carrying BOTH 30298 and an online sign (RSA Ecom / đặt hàng
        # online) stacks the 30298 row + the parallel online-sign row (e.g. 4.0); still INC-12.3
        assert uc == "INC-12.3" and sc["INC-12.3"] >= 2.0, (txt, uc, sc)

    # 2 sample INC-12.1 + shop regular sim/esim/key
    target_12_1 = [
        "[31200] Đơn thẻ nạp tại shop Đang xử lý chưa trả kết quả từ NCC",
        "[31438] Đơn thẻ nạp Đang xử lý, NCC đã ghi nhận thành công",
        "Đơn sim du lịch tại shop 31200 chưa hoàn tất, nhờ hoàn tất đơn",
        "Đơn esim du lịch tại shop 31200 chưa hoàn tất",
        "Đơn mua key phần mềm tại shop 31200 chưa tự động hoàn tất",
    ]
    for txt in target_12_1:
        uc, sc = _score_row(txt, rules)
        assert uc == "INC-12.1" and sc["INC-12.1"] == 2.0, (txt, uc, sc)


def test_2578_key_word_boundaries_and_negatives():
    rules = _table(_pack(), "ams_use_case_keywords")
    # Valid concatenated/typo key spellings
    valid_key_cases = [
        ("Đơn hàng mua keyonlline đã thanh toán nhưng k gửi key cho KH", "INC-12.1"),
        ("Đơn hàng mua key onine shop 30298 chưa hoàn tất", "INC-12.3"),
        ("Đơn hàng keyonline 30298-MOCK-KEY-0000001 không gửi key cho KH", "INC-12.3"),
        ("Đơn hàng key-online 30298-MOCK-KEY-0000002 không tự động hoàn tất", "INC-12.3"),
        ("Đơn hàng keyonine shop 31200 chưa gửi mã key", "INC-12.1"),
        ("Don hang mua keyonlline shop 30298 chua hoan tat", "INC-12.3"),
        ("RSA ECOM_Lỗi ĐH key shop 30298 chưa hoàn tất", "INC-12.3"),
        # KEY_NEG_1 word boundary: "gửi lại keyboard" must NOT falsely block a real key online ticket
        ("Đơn hàng key online shop 30298, nhân viên đã bấm gửi lại keyboard cho khách, chưa hoàn tất", "INC-12.3"),
    ]
    for txt, exp in valid_key_cases:
        uc, sc = _score_row(txt, rules)
        assert uc == exp and sc[exp] == 2.0, (txt, uc, sc)

    # Must NEVER enter INC-12.x (keyboard, Keychron, keypad, keycap, keyword, accessory key, negative key, pay-not-in)
    not_inc12 = [
        "Đơn hàng bàn phím keyboard Logitech chưa hoàn tất, nhờ anh chị hoàn tất đơn",
        "Đơn hàng bàn phím Keychron K2 đã thanh toán nhưng chưa hoàn tất",
        "[30298] RSA Đơn hàng bàn phím Keychron K2 chưa hoàn tất",
        "Đơn hàng keypad rời và keycap PBT chưa hoàn tất",
        "Đơn hàng lỗi keyword tìm kiếm chưa cập nhật",
        "Don hang ban phim keyboard Logitech chua hoan tat",
        "Đơn hàng mua smart key Honda đã thanh toán nhưng chưa hoàn tất",
        "Đơn hàng mua key fob điều khiển từ xa chưa hoàn tất",
        "Đơn hàng mua chìa khóa xe máy smart key chưa gửi mã vận đơn",
        "Đơn hàng smartkey chưa hoàn tất",
        "Đơn hàng mua key chưa gửi keyboard cho khách",
        "Giao dịch key tiền về trên POS đang xử lý",
        "Đơn hàng key rebate trên POS đang xử lý",
        "Đơn hàng key API đối tác thanh toán chưa cập nhật",
        "Shop 30298 KH mua key online nhập sai SĐT, nhờ xin lại mã key",
        "Shop 30298 gửi lại tin nhắn mã key do sai số điện thoại",
        "Shop 30298 xuất key file excel cho đơn hàng",
        "Nhờ cấp key phần mềm nội bộ cho nhân viên mới",
        "Shop 30298 đơn gửi thiếu thẻ 7/8 mã",
        "Shop 30298 đơn thẻ nạp đã chuyển khoản nhưng tiền chưa vào đơn",
        "Shop 30298 đơn thẻ nạp đã thanh toán nhưng tiền không vào đơn",
    ]
    for txt in not_inc12:
        uc, sc = _score_row(txt, rules)
        assert uc not in INC12_UCS, (txt, uc, sc)
        assert all(k not in sc for k in INC12_UCS), (txt, sc)


def test_2578_thu_ho_spx_ghn_cod_and_exclusions():
    rules = _table(_pack(), "ams_use_case_keywords")
    # Synthetic thu ho + SPX/GHN/GHTK/VTP + no-diacritics + COD/carrier in another sentence
    thu_ho_12_2 = [
        "[99904] Phiếu thu hộ hóa đơn Payoo trạng thái Đang xử lý",
        "[99910] Thu hộ nộp tiền tài khoản ngân hàng NCC không kiểm tra được tình trạng",
        "[31438] Giao dịch thu hộ Shopee SPX đang xử lý, chưa có kết quả (Shop 31438)",
        "[31438] Shopee SPX - phiếu thu hộ đang xử lý, đã thu tiền khách",
        "[31438] Giao dịch thu hộ GHN đang xử lý, chưa trả kết quả",
        "[31438] Giao dịch thu hộ GHTK đang xử lý, chưa có kết quả",
        "[31438] Giao dịch thu hộ VTP đang xử lý, chưa có kết quả",
        "[31438] Giao dich thu ho Shopee SPX dang xu ly, chua co ket qua",
        "[31438] Giao dich thu ho GHN dang xu ly, chua tra ket qua",
        "[31438] Giao dịch thu hộ Shopee SPX (bưu tá nộp tiền giao hàng) đang xử lý chưa có kết quả",
        "[31438] Thu hộ tiền điện đang xử lý chưa trả kết quả. Lưu ý: đơn giao hàng SPX/GHN khác của khách đã hoàn tất.",
        "[31438] Thu ho tien dien dang xu ly chua tra ket qua. Luu y don giao hang SPX COD khac da hoan tat.",
        "Phiếu thu hộ tiền điện Payoo đang xử lý chưa trả kết quả. Lưu ý: khách còn có 1 đơn hàng COD khác đã giao xong.",
    ]
    for txt in thu_ho_12_2:
        uc, sc = _score_row(txt, rules)
        assert uc == "INC-12.2" and sc["INC-12.2"] == 2.0, (txt, uc, sc)

    # #2583 OQ-9 (xoá, owner 07/12 + bổ sung 08/12): pure «nộp tiền ngân hàng / VCB» tickets no
    # longer route anywhere — SR-12.1 rules carry none_of «nộp tiền», so even «mã GD NCC» hits stay
    # unrouted and AMS picks (owner: không vào SR-12.1, kết quả mong đợi = hoà/không định tuyến).
    nop_tien_stays_out = [
        "[99901] Phiếu nộp tiền ngân hàng Đang xử lý, chưa có mã GD NCC",
        "[99902] Nộp tiền VCB Đang xử lý, hệ thống đã trừ tiền nhưng chưa trả kết quả",
        "[99903] Phiếu nộp tiền ngân hàng Đang xử lý chưa đồng bộ kết quả cuối",
        "[99905] Kiểm tra nguyên nhân phiếu nộp tiền VCB không trả kết quả cuối",
        "[99906] Kiểm tra nộp tiền tài khoản ngân hàng đang treo",
        "[99907] Giao dịch nộp tiền ngân hàng Đang xử lý",
        "[99908] Phiếu nộp tiền ngân hàng đang xử lý chưa trả kết quả",
        "[99909] Nộp tiền VCB chưa trả kết quả cuối",
        "[99911] Phiếu nộp tiền ngân hàng đang treo",
    ]
    for txt in nop_tien_stays_out:
        uc, sc = _score_row(txt, rules)
        assert uc == "", (txt, uc, sc)
        assert all(k not in sc for k in INC12_UCS), (txt, sc)
        assert "SR-12.1" not in sc, (txt, sc)

    thu_ho_12_4 = [
        "RSA Ecom shop 30298 giao dịch thu hộ đã có tiền nhưng chưa chuyển trạng thái cuối",
        "RSA Ecom 30298-MOCK-2578-000010 giao dịch thu hộ đã có tiền nhưng chưa gạch nợ",
        "RSA Ecom shop 30298 giao dịch thu hộ chưa cập nhật trạng thái cuối",
        "GD thu ho shop 30298 chua cap nhat ket qua",
        "[30298] Giao dịch thu hộ Shopee SPX đang xử lý, chưa có kết quả",
        "[30298] Giao dich thu ho Shopee SPX dang xu ly, chua co ket qua",
    ]
    for txt in thu_ho_12_4:
        uc, sc = _score_row(txt, rules)
        # >= 2.0: #2583 — RSA Ecom + 30298 stacks the 30298 row + the parallel online-sign row
        assert uc == "INC-12.4" and sc["INC-12.4"] >= 2.0, (txt, uc, sc)

    # Non-FADS project must NOT match INC-12.2 / INC-12.4
    uc_tads, sc_tads = _score_row("Phiếu thu hộ tiền điện Payoo đang xử lý chưa trả kết quả", rules, project="TADS")
    assert uc_tads not in ("INC-12.2", "INC-12.4") and "INC-12.2" not in sc_tads

    # Excluded COD / MoMo / chi ho / huy phieu thu ho (for broad-keyword UC cases only assert NOT INC-12.x)
    excluded_from_inc12 = [
        "Kiểm tra các giao dịch ví MoMo thu hộ SIM FPT đang pending",
        "[30298] Hỗ trợ hủy phiếu thu hộ đã thanh toán",
        "[99912] ||*Shop*|99912| Yêu cầu hủy một phần phiếu thu hộ Payoo",
        "[31200] ||*Shop*|31200| Giao dịch chi hộ thất bại (nhắc thu hộ)",
        "Sai lệch số tiền thu hộ COD giữa hệ thống online và kho trung tâm",
        "Lỗi đồng bộ đối tác giao nhận số tiền thu hộ bằng 0 trên RSA",
        "Đơn giao hàng hình thức COD ghi nhận Phiếu thu COD và thu hộ tại kho",
        "Đơn hàng SPX thu hộ tiền COD chưa có trạng thái giao hàng",
        "Đơn hàng GHN thu hộ tiền COD chưa có trạng thái giao hàng",
        "Đơn hàng GHTK thu hộ tiền COD chưa có trạng thái giao hàng",
        "Đơn hàng GHTK thu hộ tiền giao hàng chưa có trạng thái giao hàng",
        "Đơn hàng GHN thu hộ vận đơn chưa có trạng thái",
        "Đơn hàng shipper giao đơn thu hộ chưa có kết quả",
        "Don hang SPX thu ho tien COD chua co trang thai giao hang",
        "Don hang GHN thu ho tien giao hang chua co trang thai",
    ]
    for txt in excluded_from_inc12:
        uc, sc = _score_row(txt, rules)
        assert uc not in INC12_UCS, (txt, uc, sc)


def test_2578_mixed_no_stacking_score_caps_and_ad23_regression():
    rules = _table(_pack(), "ams_use_case_keywords")
    # Mixed product + thu ho stays in INC-12.1 / INC-12.3 (weight 2), never hijacked by 12.2/12.4
    uc1, sc1 = _score_row("Đơn thẻ nạp shop 30298 Đang xử lý, khác với giao dịch thu hộ trước đó", rules)
    assert uc1 == "INC-12.3" and sc1["INC-12.3"] == 2.0 and "INC-12.4" not in sc1
    uc2, sc2 = _score_row("Đơn sim du lịch shop 31200 chưa hoàn tất, nhân viên có nhắc phiếu thu hộ", rules)
    assert uc2 == "INC-12.1" and sc2["INC-12.1"] == 2.0 and "INC-12.2" not in sc2

    # No-diacritics INC-12.1 / INC-12.3
    assert _w1_01_route("[30298] RSA sim du lich chua tu dong hoan tat", rules) == "INC-12.3"
    assert _w1_01_route("Don mua key phan mem tai shop 31200 chua gui key", rules) == "INC-12.1"
    assert _w1_01_route("Don the nap shop 30298 chua update trang thai NCC", rules) == "INC-12.3"

    # No score stacking: all product + stuck signals together still cap at exactly 2.0
    uc_cap, sc_cap = _score_row(
        "Đơn hàng thẻ nạp + topup + sim du lịch + mua key shop 30298 Đang xử lý chưa trả kết quả", rules
    )
    assert uc_cap == "INC-12.3" and sc_cap["INC-12.3"] == 2.0

    # Standalone core product without stuck signal caps at 1.0
    uc_prod, sc_prod = _score_row("Thẻ nạp shop 30298 hỏi chính sách chiết khấu", rules)
    assert uc_prod == "INC-12.3" and sc_prod["INC-12.3"] == 1.0

    # Standalone key without stuck signal gets 0.0 for INC-12.x
    uc_key, sc_key = _score_row("Đơn hàng mua key phần mềm shop 30298 hỏi thông tin", rules)
    assert uc_key not in INC12_UCS and all(k not in sc_key for k in INC12_UCS)

    # AD-23 regression: INC-03.1 beats generic "Đang xử lý" fallback (1.0) with 30298 in voucher code
    uc_reg, sc_reg = _score_row(
        "Đơn TTOL đã thanh toán online nhưng chưa đẩy đơn, trạng thái Đang xử lý chứng từ PC-30298-0001", rules
    )
    assert uc_reg == "INC-03.1" and sc_reg.get("INC-12.1") == 1.0


def test_2578_w1_01_e2e_unrouted_inc12_2_and_12_4_side_effects(tmp_path):
    """Full W1-01 E2E (scan & chat, with & without Monitor): #2579: INC-12.2 hands over to
    wf_ams_inc_12_2 when the ticket has a Monitor (without one only the W1-02 field card goes),
    never a requester comment; Nháp 12 R-18: INC-12.4 hands over to the same workflow."""
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant
    from services.tests.test_ams_w1_access_confirmation import _model

    pack = _pack()
    header = GOLDEN.read_text("utf-8").splitlines()[0]

    def _run_case(cid, key, summary, desc, monitor, expected_uc, chat=False):
        trig_inputs = {
            "ticket": {
                "key": key,
                "summary": summary,
                "status": "To Do",
                "priority": "Medium",
                "duedate": None,
                "updated": "2026-11-30T09:00:00.000+0700",
                "assignee": None,
                "reporter": "nv.mau02",
            }
        }
        if chat:
            trig_inputs["_trigger"] = {"kind": "chat"}
        # #2579: INC-12.2 (Nháp 10) and INC-12.4 (Nháp 12 R-18) are routed to wf_ams_inc_12_2
        routed = expected_uc in ("INC-12.2", "INC-12.4")
        decisions = {
            # s01a_jira_get_issue + s05r_reread_comments (runs whenever blocked > 0 in W1-01 >= 1.84.0)
            "calls.jira.jira_get_issue": 1 if routed else 2,
            "writes_before_approval": 0,
            "calls.jira-write.jira_add_comment": 0,
            "outputs.s07a_project_key.rows_derived.0.use_case": expected_uc,
            "outputs.s07b_route.rows_mapped.0.workflow_id": "wf_ams_inc_12_2" if routed else None,
            "outputs.s03_evaluator.verdict.blocked": 0 if routed else 1,
            "steps.s07c_action.status": "succeeded" if routed and monitor else "skipped",
            "steps.s07f_transition_handoff.status": "skipped",
            # #2993 R-13: AMS Monitor + empty Assignee ⇒ s07e hands W1-02 the Assignee too
            "steps.s07e_fields_handoff.status": "succeeded",
            "run.status": "succeeded" if routed and monitor else "degraded",
        }
        if not monitor:
            decisions["outputs.s07e_fields_handoff.target_workflow"] = "wf_ams_w1_02.fptshop"
        case = {
            "id": cid,
            "kind": "routing",
            "tenant": "fptshop",
            "trigger": {"type": "run", "inputs": trig_inputs},
            "as_user": "requester",
            "mock": {
                "fixtures": {},
                "records": {
                    "jira": [{
                        "key": key,
                        "outputs": {
                            "jira_get_issue": {
                                "key": key,
                                "summary": summary,
                                "issuetype": "Incident",
                                "status": "0. OPEN",  # #3260 R-15: real Jira Open status
                                "priority": "Medium",
                                "assignee": None,
                                "reporter": "nv.mau02",
                                "created": "2026-11-30T08:00:00.000+0700",
                                "updated": "2026-11-30T09:00:00.000+0700",
                                "duedate": "2026-12-07",
                                "labels": [],
                                "description": desc,
                                "comments": [],
                                "attachments": [],
                                "links": [],
                                "reporter_name": "nvmau02",
                                "monitor_name": monitor,
                                "monitor_email": "monitor.mau23@mock.example" if monitor else None,
                                "pl": [],
                            }
                        },
                    }]
                },
            },
            "approvals": (
                [{"step_id": "s06_chat_confirm" if monitor else "s06m_chat_confirm_monitor", "decision": "approved", "as_user": "approver"}]
                if chat else []
            ),
            "expect": {
                "decisions": decisions,
                "evidence": [{"conclusion": "outputs.s07a_project_key.rows_derived.0.use_case", "tools": ["jira.jira_get_issue"]}],
            },
        }
        res = run_golden_by_tenant([header, json.dumps(case, ensure_ascii=False)], tmp_path / cid, pack, model=_model)
        assert_all_strict(res)

    # Scan with monitor (INC-12.2 and INC-12.4)
    # #2583 OQ-9 (xoá): «nộp tiền ngân hàng» no longer routes — use a thu hộ text for INC-12.2
    _run_case("scan_mon_12_2", "FADS-92591", "[99906] Giao dịch thu hộ đang treo",
              "Giao dịch thu hộ đang xử lý, chưa có kết quả cuối.", monitor="70480", expected_uc="INC-12.2", chat=False)
    _run_case("scan_mon_12_4", "FADS-92592", "[30298] Giao dịch thu hộ Shopee SPX đang xử lý",
              "Giao dịch thu hộ Shopee SPX chưa có kết quả cuối.", monitor="70480", expected_uc="INC-12.4", chat=False)
    # Scan without monitor (fields_only W1-02 assigns monitor, 0 comment, 0 WF handoff)
    _run_case("scan_nomon_12_2", "FADS-92593", "[31438] Giao dịch thu hộ Shopee SPX đang xử lý",
              "Giao dịch thu hộ Shopee SPX chưa có kết quả cuối.", monitor=None, expected_uc="INC-12.2", chat=False)
    # Chat with monitor and without monitor (exercises both s06_chat_confirm and s06m_chat_confirm_monitor)
    _run_case("chat_mon_12_2", "FADS-92594", "[99906] Giao dịch thu hộ đang treo",
              "Giao dịch thu hộ đang xử lý, chưa có kết quả cuối.", monitor="70480", expected_uc="INC-12.2", chat=True)
    _run_case("chat_nomon_12_2", "FADS-92595", "[99906] Giao dịch thu hộ đang treo",
              "Giao dịch thu hộ đang xử lý, chưa có kết quả cuối.", monitor=None, expected_uc="INC-12.2", chat=True)


def _v3_10_reference_rows() -> list[dict]:
    """10-row reference from spec v3 (exceeds MAX_CELL_CHARS=500; #2583 OQ-9 applied —
    the INC-12.2/12.4 lane is «thu hộ» only, `thp`) used to verify the approved pack
    layout (#2583: 22 INC-12 rows, split layout) picks the same winner
    on boundary and seeded inputs."""
    p1 = r"(?i)thẻ\s+nạp|\btopup\b|\b(?:sim/esim|e?sim)\s+du\s+lịch"
    p2 = (r"(?i)đang\s+xử\s+lý|\bpending\b|chưa\s+(?:trả|có)\s+(?:kết\s+quả|kq\b)|"
          r"chưa(?:\s+tự\s+động)?\s+hoàn\s+tất|(?:chưa|không|\bk)\s+(?:gửi|update\b|cập\s+nhật|đồng\s+bộ)|"
          r"kết\s+quả\s+không\s+thành\s+công")
    no30 = (r"(?is)^(?!.*(?:(?<![^\W_])(?:m[ãa] ?shop|shop|c[ửu]a h[àa]ng)[ \t|*_:#.-]*30298(?![0-9])|"
            r"^\s*\[30298\]|(?<![A-Za-z0-9_-])30298[A-Za-z0-9_-]{17,27}(?![A-Za-z0-9_-])))")
    si30 = (r"(?i)(?:(?<![^\W_])(?:m[ãa] ?shop|shop|c[ửu]a h[àa]ng)[ \t|*_:#.-]*30298(?![0-9])|"
            r"^\s*\[30298\]|(?<![A-Za-z0-9_-])30298[A-Za-z0-9_-]{17,27}(?![A-Za-z0-9_-]))")
    pay = r"(?i)tiền\s+(?:chưa|không|\bk)\s+vào\s+đơn"
    ko = r"(?i)(?:đơn(?:\s+hàng)?|\bđh\b|\bmua\b|\bgd\b|giao\s+dịch)[^\n.]{0,40}\bkey(?:onl{1,2}ine|onine)?\b"
    ks = (r"(?i)(?:chưa|không|\bk)\s+(?:(?:tự\s+động\s+)?hoàn\s+tất|"
          r"gửi(?:\s+được)?\s+(?:mã|key(?:onl{1,2}ine|onine)?)\b)|đang\s+xử\s+lý|\bpending\b|"
          r"chưa\s+(?:(?:trả|có)\s+(?:kết\s+quả|kq\b)|update\b|cập\s+nhật)")
    kn1 = (r"(?i)sai\s*(?:sđt|sdt|số\s*điện\s*thoại)|(?:gửi\s+lại|xin(?:\s+lại)?)\s+(?:mã\s+)?"
           r"key(?:onl{1,2}ine|onine)?\b|gửi\s+(?:mã\s+)?key(?:onl{1,2}ine|onine)?\b\s+lại")
    kn2 = (r"(?i)xuất\s+(?:file\s+|giúp[^\n.]{0,20})?\bkey(?:onl{1,2}ine|onine)?\b|"
           r"cấp\s+(?:mã\s+)?key(?:onl{1,2}ine|onine)?\b|\bkey(?:onl{1,2}ine|onine)?\b[^\n.]{0,20}nội\s+bộ")
    kn3 = (r"(?i)\b(?:smart|car|remote)\s+key\b|"
           r"\bkey\s+(?:fob|chain|ring|holder|cover|case|api|rebate|tiền\s+về)\b|chìa\s+kh[óo]a|móc\s+kh[óo]a")
    gen = r"(?i)Đang\s+xử\s+lý|chưa\s+trả\s+kết\s+quả"
    th = (r"(?i)(?:thu\s+hộ|nộp\s+tiền\s+(?:tài\s+khoản\s+)?(?:ngân\s+hàng|\bvcb\b)|"
          r"nạp\s+tiền\s+(?:tài\s+khoản\s+)?(?:ngân\s+hàng|\bvcb\b)|giao\s+dịch\s+nộp\s+tiền|phiếu\s+nộp\s+tiền)")
    # #2583 OQ-9 (xoá, owner 07/12): the INC-12.2/12.4 all_of lane matches «thu hộ» only —
    # nộp-tiền stays solely in the INC-12.1/12.3 none_of guard below (`th`).
    thp = r"(?i)thu\s+hộ"
    ths = (r"(?i)(?:đang\s+xử\s+lý|\bpending\b|"
           r"chưa\s+(?:trả|có|đồng\s+bộ|cập\s+nhật|chuyển|lấy\s+được)\s+(?:kết\s+quả|trạng\s+thái)|"
           r"đang\s+treo|chưa\s+gạch\s+nợ|không\s+trả\s+kết\s+quả|không\s+kiểm\s+tra\s+được)")
    the = r"(?i)(?:momo[^\n.]{0,20}thu\s+hộ|thu\s+hộ\s+sim\s+fpt|chi\s+hộ|(?:hủy|huỷ)[^\n.]{0,40}phiếu\s+thu\s+hộ)"
    pb = r"(?:(?:phiếu|giao +dịch|\bgd) +thu +hộ|\bpayoo\b|h[óo][áa] +đơn|gạch +nợ|mã +(?:gd\b|giao +dịch))"
    cod_r = rf"(?is)^(?!.*{pb}).*thu\s+hộ[^\n.,;]{{0,35}}(?:\bcod\b|giao +(?:hàng|đơn)|vận +(?:chuyển|đơn)|shipper +giao)"
    cod_l = rf"(?is)^(?!.*{pb}).*(?:\bcod\b|giao +(?:hàng|đơn)|vận +(?:chuyển|đơn)|shipper +giao)[^\n.,;]{{0,35}}thu\s+hộ"
    return [
        {"use_case": "INC-12.1", "all_of": [p1, p2, no30], "none_of": [pay], "weight": 2, "project": ""},
        {"use_case": "INC-12.1", "all_of": [ko, ks, no30], "none_of": [p1, pay, kn1, kn2, kn3], "weight": 2, "project": ""},
        {"use_case": "INC-12.1", "all_of": [p1, no30], "none_of": [p2, pay], "weight": 1, "project": ""},
        {"use_case": "INC-12.1", "all_of": [gen, no30], "none_of": [p1, ko, th, pay], "weight": 1, "project": ""},
        {"use_case": "INC-12.3", "all_of": [p1, p2, si30], "none_of": [pay], "weight": 2, "project": ""},
        {"use_case": "INC-12.3", "all_of": [ko, ks, si30], "none_of": [p1, pay, kn1, kn2, kn3], "weight": 2, "project": ""},
        {"use_case": "INC-12.3", "all_of": [p1, si30], "none_of": [p2, pay], "weight": 1, "project": ""},
        {"use_case": "INC-12.3", "all_of": [gen, si30], "none_of": [p1, ko, th, pay], "weight": 1, "project": ""},
        {"use_case": "INC-12.2", "all_of": [thp, ths, no30], "none_of": [p1, ko, the, cod_r, cod_l], "weight": 2, "project": "FADS"},
        {"use_case": "INC-12.4", "all_of": [thp, ths, si30], "none_of": [p1, ko, the, cod_r, cod_l], "weight": 2, "project": "FADS"},
    ]


def _fold_pattern(pat: str) -> str:
    """Mirror ams_use_case_route@1.1.0 pattern folding (preserving \\W \\S \\D \\B \\A \\Z)."""
    out = pat
    for ch in ("W", "S", "D", "B", "A", "Z"):
        out = out.replace("\\" + ch, "\\§" + ch.lower())
    out = _fold_text(out)
    for ch in ("W", "S", "D", "B", "A", "Z"):
        out = out.replace("\\§" + ch.lower(), "\\" + ch)
    return out


def _eval_inc12_direct(text: str, project: str, compiled: list[dict]) -> dict[str, float]:
    """Direct mirror of ams_use_case_route@1.1.0 scoring (kw_plain / fold_text / _MAX_REGEX_TEXT)."""
    folded = _fold_text(text)
    # Exact runtime formula in library-ams-intake.json: upper_text(kw_text) == upper_text(text)
    plain = folded.upper() == text.upper()
    hay = folded if plain else text
    if len(hay) > 10_000:
        return {}
    scores: dict[str, float] = {}
    for row in compiled:
        if not row["all_raw"]:
            continue
        if row["project"] and row["project"] != project:
            continue
        all_re = row["all_plain"] if plain else row["all_raw"]
        none_re = row["none_plain"] if plain else row["none_raw"]
        if all(rx.search(hay) for rx in all_re) and not any(rx.search(hay) for rx in none_re):
            uc = row["use_case"]
            scores[uc] = scores.get(uc, 0.0) + float(row["weight"])
    return scores


def _compile_rules(rows: list[dict]) -> list[dict]:
    return [
        {
            "use_case": r["use_case"],
            "project": r["project"],
            "weight": r["weight"],
            "all_raw": [re.compile(p) for p in r["all_of"]],
            "none_raw": [re.compile(p) for p in r["none_of"]],
            "all_plain": [re.compile(_fold_pattern(p)) for p in r["all_of"]],
            "none_plain": [re.compile(_fold_pattern(p)) for p in r["none_of"]],
        }
        for r in rows
    ]


def _build_equivalence_corpus() -> list[tuple[str, str]]:
    """Deterministic compact corpus: explicit edge cases (NBSP, CRLF, tab, double space,
    34/35/36 COD & 39/40/41 key boundaries, multi-line PAYBILL_SIG, accented & plain)
    plus 400 fixed-seed random combinations."""
    explicit = [
        # Whitespace variants: NBSP, CRLF, tab, double spaces (incl. STUCK / THU_HO_T2 / THU_HO_STUCK)
        ("FADS", "shop 30298 thẻ\u00a0nạp\r\nđang\txử  lý"),
        ("FADS", "shop 30298 thẻ\tnạp chưa\u00a0tự\tđộng\r\nhoàn  tất"),
        ("FADS", "shop 30298 sim\u00a0du\tlịch kết\tquả\r\nkhông\u00a0thành\tcông"),
        ("FADS", "shop 31200 thu\u00a0hộ\tđang\r\nxử  lý"),
        ("FADS", "shop 30298 nộp\u00a0tiền\u00a0ngân  hàng\r\nkhông\ttrả\tkết\u00a0quả"),
        ("FADS", "shop 31200 nạp\ttiền\r\nvcb đang  treo"),
        ("FADS", "shop 31200 giao\tdịch\u00a0nộp  tiền chưa\r\ngạch\tnợ"),
        ("FADS", "shop 30298 đơn\thàng\u00a0keyonline chưa\r\ngửi\tmã"),
        ("FADS", "shop 30298 don\thang keyonlline chua  hoan\rtat"),
        # Unicode kw_plain parity (U+00B5 micro sign: upper() == folded.upper() -> kw_plain=True)
        ("FADS", "Shop 31200 don hang the nap dang xu ly \u00b5"),
        # Multi-line PAYBILL_SIG (both before and after thu ho COD — critical for (?s))
        ("FADS", "shop 31200 thu hộ COD đang xử lý\nphiếu thu hộ Payoo"),
        ("FADS", "shop 30298 mã gd 12345\r\nthu hộ shipper giao đang treo"),
        ("FADS", "shop 31200 thu hộ COD đang xử lý\r\nhóa đơn điện lực"),
        ("FADS", "shop 31200 thu ho COD dang xu ly\ngach no"),
        # Exact 34 / 35 / 36 char boundaries between thu hộ and COD / giao hàng
        ("FADS", f"shop 31200 thu hộ {'a' * 34} COD đang xử lý"),
        ("FADS", f"shop 31200 thu hộ {'a' * 35} COD đang xử lý"),
        ("FADS", f"shop 31200 thu hộ {'a' * 36} COD đang xử lý"),
        ("FADS", f"shop 31200 COD {'a' * 34} thu hộ đang xử lý"),
        ("FADS", f"shop 31200 COD {'a' * 35} thu hộ đang xử lý"),
        ("FADS", f"shop 31200 COD {'a' * 36} thu hộ đang xử lý"),
        ("FADS", f"shop 31200 thu ho {'a' * 35} van don dang xu ly"),
        ("FADS", f"shop 31200 thu ho {'a' * 36} van don dang xu ly"),
        # Exact 39 / 40 / 41 char boundaries for KEY_ORDER
        ("FADS", f"shop 30298 đơn hàng {'x' * 39} keyonline chưa hoàn tất"),
        ("FADS", f"shop 30298 đơn hàng {'x' * 40} keyonline chưa hoàn tất"),
        ("FADS", f"shop 30298 đơn hàng {'x' * 41} keyonline chưa hoàn tất"),
        # Disjointness / non-stacking for INC-12.2 / INC-12.4 (T1 + T2 + PAYBILL_SIG together)
        ("FADS", "shop 31200 thu hộ nộp tiền ngân hàng phiếu thu hộ Payoo đang xử lý"),
        ("FADS", "shop 30298 thu hộ nộp tiền ngân hàng phiếu thu hộ Payoo đang xử lý"),
        ("TADS", "shop 31200 thu hộ nộp tiền ngân hàng Payoo đang xử lý"),
        # KEY_NEG rewrites (s[đd]t, keyonl{0,2}ine, chìa/móc khóa, xuất/cấp key)
        ("FADS", "shop 30298 đơn hàng keyonlline sai sđt chưa hoàn tất"),
        ("FADS", "shop 30298 đơn hàng keyonine sai SDT chưa hoàn tất"),
        ("FADS", "shop 30298 mua keyonline móc khóa chưa gửi mã"),
        ("FADS", "shop 30298 đơn hàng xuất file keyonlline đang xử lý"),
    ]
    rng = random.Random(20261130)
    seps = [" ", "  ", "\t", "\n", "\r\n", "\u00a0", " \u00a0"]
    shops = ["[30298]", "shop 30298", "shop 31200", "30298-MOCK-2578-000001", "PC-30298-0001"]
    frags = [
        "thẻ{s}nạp", "topup", "sim{s}du{s}lịch", "đơn{s}hàng {pad40} keyonline",
        "mua {pad40} keyonlline", "đh {pad40} keyonine", "thu{s}hộ",
        "nộp{s}tiền{s}ngân{s}hàng", "nạp{s}tiền{s}vcb", "phiếu{s}nộp{s}tiền",
        "đang{s}xử{s}lý", "đang{s}treo", "pending", "chưa{s}trả{s}kết{s}quả",
        "chưa{s}hoàn{s}tất", "chưa{s}gạch{s}nợ", "không{s}kiểm{s}tra{s}được",
        "phiếu thu hộ", "Payoo", "hóa đơn", "mã gd", "COD", "giao hàng",
        "vận đơn", "shipper giao", "tiền{s}chưa{s}vào{s}đơn", "sai sđt",
        "xuất{s}file{s}keyonlline", "chìa{s}khóa", "móc{s}khóa", "chi{s}hộ",
    ]
    samples = list(explicit)
    for _ in range(400):
        proj = rng.choice(["FADS", "FADS", "FADS", "TADS"])
        k = rng.randint(3, 6)
        chosen = [rng.choice(shops)] + rng.sample(frags, k)
        parts = []
        for f in chosen:
            s = rng.choice(seps)
            pad40 = "x" * rng.choice([2, 34, 35, 36, 39, 40, 41])
            parts.append(f.format(s=s, pad40=pad40))
        txt = rng.choice(seps).join(parts)
        if rng.random() < 0.35:
            txt = strip_accents_vi(txt)
        samples.append((proj, txt))
    return samples


def test_2578_inc12rows_equivalent_to_v3_10rows_seeded_and_boundaries():
    """Verify the final pack's INC-12 rows (22, #2583 split layout + OQ-9 xoá nộp tiền) pick the
    same winner as the 10-row v3 specification on all whitespace/boundary/diacritic edge cases + 400 fixed-seed
    samples, with max score <= 2.0. The split (w2 -> two w1 rows, one guard each) can leave a
    residual <= 1.0 on a losing UC, so compare winner sets, not full score dicts."""
    pack_inc12 = [r for r in _table(_pack(), "ams_use_case_keywords") if r["use_case"] in INC12_UCS]
    ref_10 = _v3_10_reference_rows()
    c14 = _compile_rules(pack_inc12)
    c10 = _compile_rules(ref_10)

    def _winners(s: dict[str, float]) -> frozenset[str]:
        return frozenset(uc for uc, v in s.items() if v == max(s.values())) if s else frozenset()

    corpus = _build_equivalence_corpus()
    diffs = []
    for proj, txt in corpus:
        s14 = _eval_inc12_direct(txt, proj, c14)
        s10 = _eval_inc12_direct(txt, proj, c10)
        assert all(v <= 2.0 for v in s14.values()), (proj, txt, s14)
        if _winners(s14) != _winners(s10):
            diffs.append((proj, txt, s10, s14))
    assert diffs == [], f"{len(diffs)} winner diffs vs v3 10-row spec, first: {diffs[:3]}"

    # Cross-check key boundary cases (incl. NBSP/CRLF/tab, Unicode U+00B5, multi-line PAYBILL_SIG) via real engine
    for proj, txt in corpus[:17]:
        _, sc_engine = _score_row(txt, pack_inc12, project=proj)
        _, sc_ref = _score_row(txt, ref_10, project=proj)
        assert sc_engine == _eval_inc12_direct(txt, proj, c14), (proj, txt, sc_engine)
        assert _winners(sc_engine) == _winners(sc_ref), (proj, txt, sc_ref, sc_engine)


def test_2578_mutations_whitespace_and_dotall_are_caught():
    """Red/mutation proof: replacing \\s+ with space or dropping (?s) from NO_PAYBILL_SIG
    breaks equivalence against the 10-row specification."""
    pack_inc12 = [r for r in _table(_pack(), "ams_use_case_keywords") if r["use_case"] in INC12_UCS]
    c10 = _compile_rules(_v3_10_reference_rows())
    corpus = _build_equivalence_corpus()

    # Mutation 1a: replacing \s+ with literal space in THU_HO_T1 breaks NBSP / tab / CRLF / double-space
    ws_replaced = 0
    mut_ws = []
    for r in pack_inc12:
        new_all = [p.replace(r"thu\s+hộ", "thu hộ") for p in r["all_of"]]
        new_none = [p.replace(r"thu\s+hộ", "thu hộ") for p in r["none_of"]]
        ws_replaced += sum(a != b for a, b in zip(r["all_of"], new_all))
        ws_replaced += sum(a != b for a, b in zip(r["none_of"], new_none))
        mut_ws.append(dict(r, all_of=new_all, none_of=new_none))
    assert ws_replaced >= 8, f"Expected >= 8 thu\\s+hộ patterns mutated, got {ws_replaced}"
    c_ws = _compile_rules(mut_ws)
    ws_diffs = [(p, t) for p, t in corpus if _eval_inc12_direct(t, p, c_ws) != _eval_inc12_direct(t, p, c10)]
    assert len(ws_diffs) >= 1, "Expected whitespace mutation (\\s+ -> space) to cause diffs"
    # Mutation 1b: replacing all \s+ with space across all INC-12 rows also breaks thẻ nạp / nộp tiền / đang xử lý
    mut_ws_all = [
        dict(r, all_of=[p.replace(r"\s+", " ") for p in r["all_of"]],
             none_of=[p.replace(r"\s+", " ") for p in r["none_of"]])
        for r in pack_inc12
    ]
    c_ws_all = _compile_rules(mut_ws_all)
    assert any(_eval_inc12_direct(t, p, c_ws_all) != _eval_inc12_direct(t, p, c10) for p, t in corpus[:6])
    # Also confirm via real engine on NBSP input
    nbsp_txt = "shop 31200 thu\u00a0hộ đang xử lý"
    assert _score_row(nbsp_txt, pack_inc12)[1].get("INC-12.2") == 2.0
    assert _score_row(nbsp_txt, mut_ws)[1].get("INC-12.2") is None

    # Mutation 2: dropping (?s) from NO_PAYBILL_SIG breaks multi-line texts & causes score stacking (4.0)
    mut_dotall = []
    replaced = 0
    for r in pack_inc12:
        new_all = []
        for p in r["all_of"]:
            if p.startswith("(?is)^(?!.*(?:(?:phiếu|giao +dịch"):
                new_all.append("(?i)" + p[5:])
                replaced += 1
            else:
                new_all.append(p)
        mut_dotall.append(dict(r, all_of=new_all))
    # #2583: 4 rows carry NO_PAYBILL_SIG (split INC-12.2 pair [4]+[5] + INC-12.4 30298 + INC-12.4 online-sign)
    assert replaced == 4, f"Expected 4 NO_PAYBILL_SIG patterns mutated, got {replaced}"
    c_dotall = _compile_rules(mut_dotall)
    dotall_diffs = [(p, t) for p, t in corpus if _eval_inc12_direct(t, p, c_dotall) != _eval_inc12_direct(t, p, c10)]
    assert len(dotall_diffs) >= 1, "Expected dropping (?s) from NO_PAYBILL_SIG to cause diffs"
    # Also confirm via real engine: multi-line Payoo after thu hộ stacks 12.2b + 12.2c = 4.0 when (?s) is dropped
    ml_txt = "shop 31200 thu hộ đang xử lý\nphiếu thu hộ Payoo"
    assert _score_row(ml_txt, pack_inc12)[1].get("INC-12.2") == 2.0
    assert _score_row(ml_txt, mut_dotall)[1].get("INC-12.2") == 4.0
