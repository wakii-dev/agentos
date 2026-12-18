"""#2084 — spec ams-sr-23-ict-order-checks R-8: W1 routes a FADS promotion ticket to SR-23.2
(``wf_ams_sr_23_2``); log-thao-tác tickets on FADS go to SR-23.1 (#2126; they were SR-02.1's — in the AMS sheet SR-02.1 is
project VADS; HĐĐT → SR-23.3, #2085), TADS HĐĐT stays SR-22.3.

Routing is DATA (``ams_use_case_keywords`` rows scoped by project, #2077 AD-7) read by W1-01
``s07a_project_key`` through the real ``column_derive`` op — the helpers of the #2077 test.
Red when the SR-23.2 rows are reverted (``_without_sr232``): the promotion texts go back to
SR-02.1 or tie.
"""
from __future__ import annotations

import re

import pytest

from services.tests.test_ams_2077_sr223_routing import _derived, _pack, _route, _steps, _table

SR232, SR021 = "wf_ams_sr_23_2", "wf_ams_sr_02_1"
PROMO_TEXTS = [
    "[RSA] Nhờ kiểm tra khuyến mãi đơn ICT-0001 giúp em",
    "Kiểm tra đơn hàng: CTKM KM123 không áp được cho đơn",  # the generic SR-02.1 phrase too
    "Đơn 3143 áp sai cơ cấu KM, nhờ xem chương trình khuyến mãi",
    "kiểm tra khuyen mai don hang",  # no diacritics
    # independent acceptance matrix (handoff/kiro-e2e/e2e-matrix-ict.md §5), written blind
    "Đơn 3143000001 của FPT Shop áp những cơ cấu khuyến mãi nào, áp lúc nào, ai thao tác?",
    "Kiểm tra giúp CTKM KM123 có áp vào đơn 3143000001 ICT không?",
]


def _without_sr232() -> list[dict]:
    rows = [r for r in _table("ams_use_case_keywords")["rows"] if r["use_case"] != "SR-23.2"]
    return rows + [{"use_case": "SR-02.1", "all_of": ["(?i)khuyến\\ mãi"], "weight": 1,
                    "project": "FADS"}]  # the pre-#2084 row


@pytest.mark.parametrize("text", PROMO_TEXTS)
def test_fads_promotion_ticket_routes_to_sr_23_2(text):
    assert _route("FADS-1", text) == "SR-23.2"
    assert _route("FADS-1", text, rules=_without_sr232()) != "SR-23.2"  # red when reverted


#: review #2084 F1 + Kiro P1-2: tickets of OTHER use cases that only mention a promotion in passing,
#: with the route they must keep ("" = the tie origin/ci already had)
PASSING_MENTIONS = {
    "Lệch trạng thái đơn RSA đơn khuyến mãi": None,
    "Khách không nhận tin nhắn khuyến mãi SMS": None,
    "In BOM sản phẩm khuyến mãi không lên": None,
    "Khách thanh toán TTOL đơn khuyến mãi chưa hoàn tất đơn": None,
    "Không in được BOM sản phẩm khuyến mãi": None,
    "Voucher đổi điểm khuyến mãi không hoàn tất đơn": None,
    "Khách không nhận voucher ORCA khuyến mãi": None,
    # #3068 (INC-21.2, owner 2026-12-14): boom + a KM word now routes to INC-21.2, so both of these moved from INC-21.1
    "Boom giá sản phẩm hotsale không in được BOM, shop đã áp mã KM": "INC-21.2",
    "In Bom: sản phẩm có CTKM nhưng không lên boom giá": "INC-21.2",
    "Đơn hàng đã được ghi nhận thanh toán bằng Phương thức đã chọn, đơn có áp CTKM": "INC-08.1",
    "Lệch trạng thái đơn RSA, đơn có mã KM giảm giá": "INC-18.1",
    "Check log thao tác user trên đơn hàng, đơn có áp CTKM": "SR-23.1",  # #2126: log thao tác → SR-23.1
    "Hoá đơn điện tử chưa xuất cho đơn có áp CTKM": "SR-23.3",  # #2085: HĐĐT moved to SR-23.3
}
PHRASES = ["CTKM KM123", "mã KM KM123", "cơ cấu KM", "chương trình khuyến mãi", "khuyến mãi"]


def _rows() -> list[dict]:
    return _table("ams_use_case_keywords")["rows"]


def _without_own() -> list[dict]:
    return [r for r in _rows() if r["use_case"] != "SR-23.2"]


def _heavy() -> list[dict]:  # the reverted form: every SR-23.2 row at weight 2
    return [dict(r, weight=2) if r["use_case"] == "SR-23.2" else r for r in _rows()]


@pytest.mark.parametrize("text", list(PASSING_MENTIONS))
def test_a_passing_promotion_mention_keeps_the_other_use_cases_route(text):
    alone = _route("FADS-5", text, rules=_without_own())
    if PASSING_MENTIONS[text]:
        assert alone == PASSING_MENTIONS[text]
    assert _route("FADS-5", text) == alone  # the SR-23.2 rows never decide it ("" = a tie)


def _literal(pattern: str) -> str | None:
    text = pattern.removeprefix("(?i)").replace("\\ ", " ")
    return None if re.search(r"[\\()\[\]|?*+{}^$.]", text) else text


def _matrix() -> list[tuple[str, str]]:
    """Every FADS use case a plain-literal keyword row routes to × every promotion phrase."""
    out = []
    for row in _without_own():
        if row["project"] not in ("", "FADS") or row["use_case"] == "SR-02.1" and "khuy" in str(row):
            continue
        words = [_literal(p) for p in row["all_of"]]
        if None in words:
            continue
        text = " ".join(words)
        if _route("FADS-6", text, rules=_without_own()) != row["use_case"]:
            continue
        out += [(f"{text}, đơn có áp {phrase}", row["use_case"]) for phrase in PHRASES]
    return out


def test_no_passing_promotion_phrase_steals_any_fads_use_case():
    matrix = _matrix()
    assert len({uc for _t, uc in matrix}) >= 8  # the matrix really spans the FADS use cases
    stolen = [(t, _route("FADS-6", t)) for t, uc in matrix if _route("FADS-6", t) != uc]
    assert stolen == []
    # red when reverted (Kiro P1-2): with the SR-23.2 rows at weight 2 the phrases take tickets
    assert [t for t, uc in matrix if _route("FADS-6", t, rules=_heavy()) != uc]


@pytest.mark.parametrize("text", [
    "Nhờ kiểm tra đơn hàng, log thao tác của user trên đơn ICT-0002",
])
def test_fads_log_tickets_route_to_sr_23_1(text):  # HĐĐT tickets: test_ams_2085_sr233_routing
    col = _derived("FADS-2", text)
    assert col["use_case"] == "SR-23.1"
    assert "SR-23.2" not in {r["use_case"] for r in col["kw_hit_rules"]}


@pytest.mark.parametrize("key", ["TADS-3", "VADS-3"])
def test_promotion_rows_score_on_fads_only(key):
    hit = {r["use_case"] for r in _derived(key, PROMO_TEXTS[0])["kw_hit_rules"]}
    assert "SR-23.2" not in hit


def test_tads_einvoice_still_routes_to_sr_22_3():
    assert _route("TADS-4", "Nhờ kiểm tra log cấp phát hoá đơn điện tử cho đơn 99001") == "SR-22.3"


def test_sr_02_1_no_longer_owns_the_promotion_keyword():
    rows = _table("ams_use_case_keywords")["rows"]
    assert not [r for r in rows if r["use_case"] == "SR-02.1"
                and any("khuy" in p for p in r["all_of"])]
    sr232 = [r for r in rows if r["use_case"] == "SR-23.2"]
    assert sr232 and {r["project"] for r in sr232} == {"FADS"}
    assert all(all(p.startswith("(?i)") for p in r["all_of"]) for r in sr232)


def test_route_fields_and_dispatch_carry_sr_23_2():
    pack = _pack()
    routes = _table("ams_use_case_routes", pack)
    assert {"use_case": "SR-23.2", "workflow_id": SR232, "needs_confirmation": 0, "concludes": True} in routes["rows"]
    fields = _table("ams_use_case_fields", pack)
    assert {"project": "FADS", "use_case": "SR-23.2", "pl": "", "epic": "", "assignee": "",
            "monitor_only": True, "monitor_ams_required": False,
            "ack_comment": "", "required_in_use_case": True, "labels": [], "final_assign_manual": False} in fields["rows"]  # + ack_comment (#2841), required_in_use_case (#2798; SR-23.2 true #3025)
    allowed = _steps(pack)["s07c_action"]["params"]["allowed_targets"]
    assert SR232 in allowed and SR021 in allowed and len(allowed) == len(set(allowed))
