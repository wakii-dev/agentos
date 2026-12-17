"""#3068 (spec ams-inc-21-2-aegis T-5, R-2 / R-9) — W1-01 tells INC-21.2 from INC-21.1 by the words, in data only.

INC-21.2 = «boom giá / boom hotsale in được nhưng thiếu dòng khuyến mãi» (FADS). Both use cases are about «boom»;
what separates them is the promotion: a boom ticket that NAMES a promotion (khuyến mãi / KM / CTKM, as a word) is
INC-21.2 (weight 2, ``wf_ams_inc_21_2``); the two INC-21.1 keyword rows carry the same pattern in ``none_of`` so they
stop scoring on such a ticket (no tie, no flip); a boom ticket without it stays INC-21.1 exactly as before.
«KM» is a word here, not a substring: «km/h», «50km», «Kmart», «khu vực» do not flip a ticket.

W1-01 phân biệt INC-21.2 / INC-21.1 bằng chữ, chỉ bằng dữ liệu pack: ticket boom có nhắc khuyến mãi ⇒ INC-21.2;
không nhắc ⇒ INC-21.1 như cũ. W1-01 không đổi bước nào; ``wf_ams_inc_21_2`` vào ``allowed_targets`` cùng lúc publish (AD-11, Stage 5).

Runs the pack's own ``s07a_project_key`` derivations and the real ``ams_ticket_required_check`` skill against the
real rows of the W1 pack. Texts are synthetic. Offline, no DB.
"""
from __future__ import annotations

import asyncio
import copy
import itertools
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests._ams_required_check import required_check
from services.tests._pack_step_params import effective_step
from services.tests.test_s1_w1_pack import INC21_TITLES, NOT_INC21_TITLES

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
OVERLAY = ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json"
UC, SIBLING, WF, PROJECT = "INC-21.2", "INC-21.1", "wf_ams_inc_21_2", "FADS"
BOOM = r"(?i)(^|[^a-zà-ỹ])bo{1,2}m([^a-zà-ỹ]|$)"
KM = r"(?i)khuy[ếe]n\s+m[ãa]i|(^|[^a-zà-ỹ0-9])(km|ctkm)([^a-zà-ỹ0-9/]|$)"
KEYWORD_ROW = {"use_case": UC, "all_of": [BOOM, KM], "none_of": [], "weight": 2, "project": "", "image": ""}
ROUTE_ROW = {"use_case": UC, "workflow_id": WF, "needs_confirmation": 0, "concludes": True}
FIELDS_ROW = {"project": PROJECT, "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": False,
              "monitor_ams_required": False, "ack_comment": "", "required_in_use_case": False, "labels": [],
              "final_assign_manual": False}
PROMO_LABEL = "mã CTKM (dạng KM-MMYY-NNNN)"
SKU_LABEL, MEDIA_LABEL, SHOP_LABEL = "mã sản phẩm (8 chữ số)", "ảnh/clip lỗi đính kèm", "mã shop (5 số)"
SKU = "00921650"  # an 8-digit product code, present in the samples where only the shop / promotion vary

#: boom + a promotion named ⇒ INC-21.2 (summary, description)
KM_TICKETS = [
    ("[AI TEST] Lỗi không hiện KM trên boom giá & boom giá hotsale",
     "Shop 31438, SKU 00921650: in boom giá thường và boom hotsale đều thiếu dòng khuyến mãi."),  # FADS-53212 shape
    ("Boom giá không hiện khuyến mãi", ""),
    ("Khong in duoc boom, thieu khuyen mai", ""),                      # no diacritics at all
    ("Boom hotsale thiếu CTKM", ""),
    ("In bom giá thiếu dòng KM", ""),
    ("boom giá hotsale thiếu km", ""),                                  # lower case
    ("Boom giá không có KM-1126-0810", ""),                             # a promotion code is a «KM» mention
    ("Thiếu KM/CTKM trên boom", ""),
    ("Lỗi boom", "Boom giá hotsale chưa hiện khuyến mãi trên mẫu in."),  # only the description names it
    ("Boom điện máy thiếu Trả góp 0%", "Cơ cấu CTKM KM-1026-1455 không lên boom."),
]
#: boom, no promotion ⇒ INC-21.1 as before (the FADS-42457 shape first)
PLAIN_TICKETS = [
    ("Có hotsale nhưng không in được boom hotsale", ""),                # FADS-42457 shape
    ("Không in được boom giá", "Shop 31438, SKU 00921650."),
    ("Chưa in được bom cấu hình", ""),
]
#: «KM» inside other words is not the promotion
LOOKALIKES = ["Kmart", "km/h", "50km", "khu vực HCM", "kmeans", "skm", "ctkmx", "5 km/h", "KMS"]
#: tickets without «boom»: the INC-21.2 / INC-21.1 data must not touch their routing
NEIGHBOURS = [
    "Kiểm tra giúp KM của đơn 99001000000000000002411", "Đơn COD thiếu phiếu thu trên báo cáo quỹ",
    "Khuyến mãi KM-1126-0810 không áp được cho đơn", "Hoàn tất đơn báo Thanh toán không thành công! Vui lòng thử lại",
    "Hoá đơn điện tử chưa xuất", "Không in được hoá đơn", "Mã CTKM hết hạn nhưng vẫn áp", "Shop 31438 in phiếu lỗi",
    "In bill không hiện khuyến mãi", "Xe chạy 50 km/h"]


def _w1() -> dict:
    return load_pack("ams-w1-ticket-coordination")


def _rows(name: str) -> list[dict]:
    return next(t["rows"] for t in _w1()["tables"] if t["name"] == name)


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _without_inc212(rules: list[dict]) -> list[dict]:
    """The keyword table as it was before #3068: no INC-21.2 row, INC-21.1 without its ``none_of``."""
    out = [copy.deepcopy(r) for r in rules if r["use_case"] != UC]
    for r in out:
        if r["use_case"] == SIBLING:
            r["none_of"] = []
    return out


def _route(text: str, *, rules: list[dict] | None = None, project: str = PROJECT,
           routes: list[dict] | None = None) -> dict:
    """``s07a_project_key`` of the shipped W1-01 on one ticket text / chạy bước s07a thật trên một ticket."""
    wf = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    step = effective_step(next(s for s in wf["steps"] if s["id"] == "s07a_project_key"))
    row = {"key": f"{project}-1", "text": text, "use_case_code": "", "target_user": "", "comments": None,
           "attachments": None, "kw_rules": _rows("ams_use_case_keywords") if rules is None else rules,
           "route_keys": _rows("ams_use_case_routes") if routes is None else routes,
           "issue_type": "Incident", "variants": _rows("ams_use_case_variants")}
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _scored(route: dict) -> set[str]:
    return {uc for uc, _ in route["kw_scores"]}


# ── the data rows ────────────────────────────────────────────────────────────────────────────────────────────

def test_the_w1_rows_are_exactly_the_design_rows():
    tables = {t["name"]: t for t in _w1()["tables"]}
    assert {n: tables[n]["version"] for n in ("ams_use_case_routes", "ams_use_case_keywords", "ams_use_case_fields",
                                               "ams_required_fields")} == {
        "ams_use_case_routes": "1.25.1", "ams_use_case_keywords": "1.51.1", "ams_use_case_fields": "1.61.0",
        "ams_required_fields": "1.61.0"}  # #3068 on top of ci 1.23.0 / 1.47.0 / 1.58.0 / 1.52.0
    assert [r for r in tables["ams_use_case_routes"]["rows"] if r["use_case"] == UC] == [ROUTE_ROW]
    assert [r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == UC] == [FIELDS_ROW]
    assert [r for r in tables["ams_use_case_keywords"]["rows"] if r["use_case"] == UC] == [KEYWORD_ROW]
    sibling = [r for r in tables["ams_use_case_keywords"]["rows"] if r["use_case"] == SIBLING]
    assert [(r["weight"], r["none_of"]) for r in sibling] == [(2, [KM]), (1, [KM])]  # the same pattern, both rows
    # INC-21.1 keeps its own rows, routes and fields row (only none_of moved) / INC-21.1 giữ nguyên phần còn lại
    assert [r for r in tables["ams_use_case_routes"]["rows"] if r["use_case"] == SIBLING] == [
        {"use_case": SIBLING, "needs_confirmation": 0, "workflow_id": "wf_ams_inc_21_1", "concludes": True}]
    assert next(r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == SIBLING)["epic"] == "FADS-2740"


def test_the_required_rows_share_one_source_with_inc_21_1_and_add_the_promotion_code():
    rows = _rows("ams_required_fields")
    mine = [r for r in rows if r["use_case"] == UC]
    sibling = {r["field"]: r for r in rows if r["use_case"] == SIBLING}
    assert [r["field"] for r in mine] == ["sku", "media", "shop", "promotion_code"]
    for r in mine[:3]:  # one pattern per field (#2398): copied, not re-typed
        assert {k: v for k, v in r.items() if k != "use_case"} == {k: v for k, v in sibling[r["field"]].items()
                                                                     if k != "use_case"}
    promo = mine[3]
    assert (promo["label"], promo["pattern"], promo["source"]) == (PROMO_LABEL, r"\bkm-\d{4}-\d{4}\b", "text")
    assert re.compile(promo["pattern"]).groups == 0  # the use case reads it with regex_findall: no capture group
    assert all(len(r["pattern"]) <= 200 for r in mine)  # regex_match bound
    assert [r["ask"] for r in mine[:3]] == ["thiếu mã sản phẩm (8 chữ số)", "thiếu ảnh/clip lỗi đính kèm",
                                            "Anh/chị bổ sung giúp em mã shop (5 số) đang lỗi"]


def test_w1_01_moved_one_version_and_still_does_not_hand_over_to_the_unpublished_use_case():
    w101 = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.165.0"
    assert json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_01"]["version"] == "1.165.0"
    dispatch = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    published = {w["id"] for w in load_pack("ams-w2-order-payment-investigation")["workflows"]
                 if w.get("status") == "published"}
    # the allow-list follows the publish (stage 5): never a target the tenant cannot run / chỉ thêm khi publish
    assert (WF in dispatch["allowed_targets"]) <= (WF in published)


# ── routing ──────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("summary", "description"), KM_TICKETS)
def test_a_boom_ticket_that_names_the_promotion_routes_to_inc_21_2(summary, description):
    got = _route(f"{summary} {description}")
    assert (got["use_case"], got["route_reason"]) == (UC, ""), got["kw_scores"]
    assert SIBLING not in _scored(got)  # INC-21.1 stood aside, it did not lose on points
    assert dict(got["kw_scores"])[UC] == 2


@pytest.mark.parametrize(("summary", "description"), PLAIN_TICKETS)
def test_a_boom_ticket_without_the_promotion_stays_inc_21_1(summary, description):
    got = _route(f"{summary} {description}")
    assert (got["use_case"], got["route_reason"]) == (SIBLING, "")
    assert UC not in _scored(got)


@pytest.mark.parametrize("word", LOOKALIKES)
def test_km_inside_another_word_is_not_the_promotion(word):
    for text in (f"Không in được boom giá {word}", f"{word} không in được boom giá",
                 f"Không in được boom giá tại shop {word} 31438"):
        got = _route(text)
        assert (got["use_case"], UC in _scored(got)) == (SIBLING, False), (text, got["kw_scores"])


@pytest.mark.parametrize("title", INC21_TITLES)
def test_every_inc_21_1_title_of_the_older_suites_still_routes_to_inc_21_1(title):
    assert _route(title)["use_case"] == SIBLING


@pytest.mark.parametrize("title", NOT_INC21_TITLES)
def test_the_inc_21_1_exclusions_still_hold_and_do_not_become_inc_21_2(title):
    got = _route(title)
    assert not {SIBLING, UC} & _scored(got), got["kw_scores"]


def test_the_two_use_cases_never_tie_whatever_the_wording():
    """Boom (3 wordings) × a failure phrase (or none) × a promotion word (or a look-alike or none): INC-21.1 and
    INC-21.2 never both score, a ticket naming the promotion is INC-21.2, every other ticket routes as it did
    before this change (same use case, same scores) / không bao giờ hoà điểm, ticket không nhắc KM giữ như cũ."""
    rules, before = _rows("ams_use_case_keywords"), _without_inc212(_rows("ams_use_case_keywords"))
    booms = ["boom giá", "bom hotsale", "in boom"]
    failures = ["không in được", "không hiện", ""]
    promos = ["", "khuyến mãi", "KM", "CTKM", "km/h", "Kmart"]
    seen = set()
    for boom, failure, promo in itertools.product(booms, failures, promos):
        text = f"Lỗi {failure} {boom} {promo}".strip()
        got, was = _route(text, rules=rules), _route(text, rules=before)
        assert not {SIBLING, UC} <= _scored(got), (text, got["kw_scores"])
        if promo in ("khuyến mãi", "KM", "CTKM"):
            assert got["use_case"] == UC, (text, got["kw_scores"])
            seen.add(UC)
        else:  # nothing changes for a ticket that does not name the promotion
            assert (got["use_case"], got["kw_scores"]) == (was["use_case"], was["kw_scores"]), text
            seen.add(got["use_case"])
    assert {UC, SIBLING} <= seen


def test_tickets_without_boom_route_exactly_as_before():
    rules, before = _rows("ams_use_case_keywords"), _without_inc212(_rows("ams_use_case_keywords"))
    for text in NEIGHBOURS:
        for project in ("FADS", "TADS", "VADS"):
            got, was = _route(text, rules=rules, project=project), _route(text, rules=before, project=project)
            assert (got["use_case"], got["kw_scores"]) == (was["use_case"], was["kw_scores"]), (text, project)
            assert UC not in _scored(got)


def test_without_the_data_the_branch_is_gone():
    """Red when the data is removed: no INC-21.2 row ⇒ the KM ticket is not INC-21.2; no none_of ⇒ INC-21.1 still
    wins it (3 points against 2). The branch exists only through the tables / nhánh chỉ tồn tại nhờ bảng."""
    rules = _rows("ams_use_case_keywords")
    text = "[AI TEST] Lỗi không hiện KM trên boom giá & boom giá hotsale"
    assert _route(text, rules=rules)["use_case"] == UC
    assert _route(text, rules=_without_inc212(rules))["use_case"] == SIBLING
    no_row = [r for r in rules if r["use_case"] != UC]
    assert _route(text, rules=no_row)["use_case"] != UC
    no_none_of = [{**r, "none_of": []} if r["use_case"] == SIBLING else r for r in rules]
    assert _route(text, rules=no_none_of)["use_case"] == SIBLING


def test_the_route_row_points_the_use_case_at_its_workflow():
    routes = _rows("ams_use_case_routes")
    assert {r["use_case"]: r["workflow_id"] for r in routes}[UC] == WF
    assert [r["use_case"] for r in routes].count(UC) == 1
    # the group route (a code «INC-21» on the ticket, no sub-use-case) still cannot pick between 21.1 and 21.2
    without = [r for r in routes if r["use_case"] != UC]
    assert _route("Không in được boom giá", routes=without)["use_case"] == SIBLING


# ── required data (R-2) ──────────────────────────────────────────────────────────────────────────────────────

def _check(summary: str = "", description: str = "", comments=None, rows=None, provided=None,
           attachments=True) -> dict:
    col = {"use_case": UC, "required": rows if rows is not None else _rows("ams_required_fields"),
           "summary": summary, "description": description, "comments": comments or [],
           "attachments": [{"filename": "loi.png", "mime_type": "image/png"}] if attachments else [],
           "provided": {"sku": SKU} if provided is None else provided, "agent_comment_times": []}
    return required_check([col])[0]


def _missing(**kw) -> list[str]:
    return _check(**kw)["missing_list"]


def test_a_complete_ticket_has_nothing_missing():
    assert _missing(summary="31438 Lỗi không hiện KM trên boom giá", description="Mã CTKM KM-1126-0810") == []


def test_boom_with_km_but_no_promotion_code_asks_only_for_the_code():
    """Sheet case 3 (spec §Verification): the ticket names «KM» but not which promotion ⇒ ask once, only for that."""
    got = _check(summary="31438 Lỗi không hiện KM trên boom giá", description="SKU 00921650")
    assert got["missing_list"] == [PROMO_LABEL]
    assert got["complete"] == 0
    assert _route("31438 Lỗi không hiện KM trên boom giá SKU 00921650")["use_case"] == UC  # …and it IS this use case


def test_every_field_is_asked_for_when_the_ticket_gives_none_of_them():
    got = _check(summary="Lỗi không hiện KM trên boom giá", provided={}, attachments=False)
    assert got["missing_list"] == [SKU_LABEL, MEDIA_LABEL, SHOP_LABEL, PROMO_LABEL]


@pytest.mark.parametrize("text", [
    "Mã CTKM KM-1126-0810", "km-1026-1422", "CTKM: KM-1026-1455.", "[KM-1126-0810] không lên boom",
    "Shop 31438 | KM-1126-0810 | thiếu", "hai mã KM-1126-0810, KM-1026-1455"])
def test_a_promotion_code_in_the_text_is_present(text):
    assert PROMO_LABEL not in _missing(summary="31438 Lỗi không hiện KM trên boom giá", description=text)


@pytest.mark.parametrize("text", [
    "KM-1126-081", "KM 1126 0810", "KM-11260810", "xKM-1126-0810", "KM-1126-08100", "CTKM hotsale",
    "kiểm tra khuyến mãi giúp em", "mã khuyến mãi: (chưa có)"])
def test_text_that_is_not_a_promotion_code_is_missing(text):
    assert PROMO_LABEL in _missing(summary="31438 Lỗi không hiện KM trên boom giá", description=text)


def test_a_promotion_code_in_a_comment_counts():
    got = _missing(summary="31438 Lỗi không hiện KM trên boom giá", description="SKU 00921650",
                   comments=[{"author_name": "nvmau02", "body": "Mã CTKM là KM-1126-0810"}])
    assert PROMO_LABEL not in got


def test_the_asks_neither_answer_themselves_nor_route_the_ticket():
    """#2331 / #2394: W1-01's own question must not satisfy its row and must not read as a boom ticket (an INC-21.x
    keyword) on the next scan; the loop test of test_ams_2333 runs the same rows through the real evaluator."""
    for row in (r for r in _rows("ams_required_fields") if r["use_case"] == UC):
        for text in (row["ask"], row["label"], f"{row['ask']}. {row['label']}"):
            assert not row["pattern"] or not re.search(row["pattern"], _fold(text)), (row["field"], text)
            assert _route(text)["use_case"] not in (UC, SIBLING), (row["field"], text)
    for row in (r for r in _rows("ams_required_fields") if r["use_case"] == UC and r["field"] != "promotion_code"):
        # the three copied asks name neither «boom» nor the promotion: they cannot be read as a KM ticket either
        assert not re.search(r"bo{1,2}m|\bkm\b|ctkm|khuyen mai", _fold(f"{row['ask']} {row['label']}")), row["field"]


def test_other_use_cases_keep_their_required_rows():
    rows = _rows("ams_required_fields")
    assert [r["field"] for r in rows if r["use_case"] == SIBLING] == ["sku", "media", "shop", "print_type"]
    assert [r["field"] for r in rows if r["use_case"] == "INC-26.1"] == ["customer_phone"]


# ── golden ───────────────────────────────────────────────────────────────────────────────────────────────────

def _golden() -> dict[str, dict]:
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def test_the_w1_01_golden_carries_the_three_routes():
    want = {
        "route_inc212_km_missing_on_boom_routes_to_inc_21_2": UC,
        "route_inc212_hotsale_not_printing_stays_inc_21_1": SIBLING,
        "route_inc212_km_inside_other_words_stays_inc_21_1": SIBLING,
    }
    cases = _golden()
    for cid, uc in want.items():
        c = cases[cid]
        issue = c["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
        assert c["tenant"] == "fptshop" and issue["key"].startswith("FADS-")
        assert c["expect"]["decisions"]["outputs.s07a_project_key.rows_derived.0.use_case"] == uc
        # the case's own text, routed by the shipped table, gives the use case it pins / chữ của chính ca ấy
        assert _route(f"{issue['summary']} {issue['description']}")["use_case"] == uc, cid
