"""#3008: deterministic W7 description templates and the partial-period request."""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2613_w7_flow import (
    PACKS,
    WFS,
    _derive,
    _pack,
    _steps,
    _w1,
    comment,
    outcome,
    run,
)

COLUMNS = [
    "Mã sản phẩm",
    "Tên sản phẩm",
    "Mã đơn hàng RSA",
    "Ngày cập nhật doanh thu",
    "Doanh số thực",
]
# The spec supplies the five column names. Reconstruct the surrounding Jira markup.
COLUMN_LIST = "\n".join(f"- {column}" for column in COLUMNS)
DESCRIPTION = f"Suất mua đặc quyền\nCác chỉ số cần xuất như sau:\n{COLUMN_LIST}"


def _template(v: dict) -> dict:
    return v["ib_template"]["rows_derived"][0]


@pytest.mark.parametrize("wf_id", WFS)
def test_the_context_columns_reach_the_approval_card_and_mail(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2602", sheets={}, description=DESCRIPTION)

    template = _template(v)
    assert template["description_columns"] == COLUMNS
    assert (template["template_source"], template["template_read"]) == ("description", 1)
    assert template["attachments"] == []
    # #3133 R-32: the template table lists the columns; no «Template lấy từ mô tả ticket» line
    assert "Template lấy từ mô tả ticket" not in v["ib_mail_send"]["inputs"]["mail"]["approval_summary"]
    body = v["ib_mail"]["rows_derived"][0]["mail_body_html"]
    assert "Template lấy từ mô tả ticket" not in body
    assert all(f"<th>{c}</th>" in body for c in COLUMNS)


def test_jira_header_uses_the_column_names_for_pii_and_keeps_notes():
    v = run(sheets={}, description="||Họ tên: người mua||Doanh thu||\n|Dữ liệu|100|")

    assert _template(v)["description_fields"] == [
        {"column": "Họ tên", "note": "người mua"},
        {"column": "Doanh thu", "note": ""},
    ]
    assert _template(v)["has_pii"] == 1
    assert "confirm của BOD" in v["ib_decide"]["rows_derived"][0]["reply_text"]


def test_numbered_list_has_to_follow_the_lead_in_and_ends_at_the_first_non_item():
    v = run(
        sheets={},
        description="Thông tin gồm:\n1. Mã sản phẩm: SKU\n2) Doanh thu\n"
        "Nguồn dữ liệu\n- Bản tổng hợp",
    )

    assert _template(v)["description_fields"] == [
        {"column": "Mã sản phẩm", "note": "SKU"},
        {"column": "Doanh thu", "note": ""},
    ]


@pytest.mark.parametrize("description", [
    f"Bối cảnh\n{COLUMN_LIST}",
    f"Các cột gồm:\n\n{COLUMN_LIST}",
    "Các cột gồm:\n- Mã sản phẩm",
    "||Mã sản phẩm||",
])
def test_description_without_a_two_column_template_stays_unreadable(description):
    v = run(sheets={}, description=description)

    assert _template(v)["description_columns"] == []
    assert outcome(v) == "template-unreadable"


@pytest.mark.parametrize(("sheets", "images", "source"), [
    ({"file.csv": ["Mã cửa hàng"]}, {"image.png": "Mã sản phẩm | Doanh số"}, "sheet"),
    ({}, {"image.png": "Mã sản phẩm | Doanh số"}, "description"),  # #3312 R-1: an image is no template
    ({}, {"confirm.png": "Re: xuất data — Đồng ý, A."}, "description"),
])
def test_template_source_priority(sheets, images, source):
    v = run(sheets=sheets, images=images, description=DESCRIPTION)

    assert _template(v)["template_source"] == source


@pytest.mark.parametrize("text", ["đến hết 25/10", "26/10 (data đến hết 25/10)"])
def test_end_date_without_a_start_asks_once(text):
    v = run(reporter="NV-MOCK-2602", sheets={}, description=f"{DESCRIPTION}\n{text}")

    facts = v["ib_facts"]["rows_derived"][0]
    assert (facts["period_end"], facts["period_start_missing"]) == ("25/10", 1)
    assert _template(v)["description_columns"] == COLUMNS
    assert outcome(v) == "period-start-missing"
    assert v["ib_w104"] == {"handed": True}
    assert v["ib_mail_send"] == {"skipped": True}
    assert v["ib_decide"]["rows_derived"][0]["reply_text"] == (
        "Nhờ anh/chị [~NV-MOCK-2602] làm rõ thời gian bắt đầu cần xuất dữ liệu cho yêu cầu này."
    )


def test_explicit_start_date_keeps_the_existing_route_to_approval():
    v = run(reporter="NV-MOCK-2602", description="Từ 01/10 đến hết 25/10")

    assert v["ib_facts"]["rows_derived"][0]["period_end"] == "25/10"
    assert outcome(v) == "card"


def test_reporter_can_supply_the_start_date_in_a_comment():
    reporter = "NV-MOCK-2602"
    v = run(
        reporter=reporter,
        description="Đến hết 25/10",
        comments=[comment(reporter, "Ngày bắt đầu: 01/10")],
    )

    assert v["ib_facts"]["rows_derived"][0]["period_start_missing"] == 0
    assert outcome(v) == "card"



def _w1_values():
    workflow = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in workflow["definition"]["steps"] if s["id"] == "s03r_required_values")


def _shared_words():
    return next(t for t in _w1()["tables"] if t["name"] == "ams_data_export_template_words")


def test_w1_owns_the_only_template_keywords_and_both_flows_use_the_same_parser():
    shared = _shared_words()
    w1_authoring = json.loads(
        (PACKS / "authoring" / "ams-w1-ticket-coordination.json").read_text("utf-8")
    )
    assert shared["version"] == "1.1.0"  # #3259: + kind column-rule-word
    assert shared in w1_authoring["pack"]["tables"]
    assert {r["kind"] for r in shared["rows"]} == {"template-lead-keyword", "template-lead-marker",
                                                  "column-rule-word"}
    assert all(t["name"] != shared["name"] for t in _pack()["tables"])
    words = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_words")
    assert words["version"] == "1.2.0"
    assert not {r["kind"] for r in words["rows"]} & {r["kind"] for r in shared["rows"]}

    w1 = _w1_values()
    assert w1["inputs"]["rows"][0]["template_words"] == "${table.ams_data_export_template_words}"
    w1_parse = {
        d["as"]: d["expr"] for d in w1["params"]["derivations"] if d["as"] != "parse_description"
    }
    for wf in WFS:
        w7 = _steps(wf)["ib_template"]
        assert w7["inputs"]["rows"][0]["template_words"] == w1["inputs"]["rows"][0]["template_words"]
        for d in w7["params"]["derivations"]:
            if d["as"].startswith(("description_", "lead_")) and d["as"] != "description_line":
                assert w1_parse[d["as"]] == d["expr"]


@pytest.mark.parametrize("use_case", ["SR-06.1", "SR-07.1", "SR-08.1"])
@pytest.mark.parametrize(("description", "columns"), [
    (DESCRIPTION, COLUMNS),
    ("||Mã sản phẩm: SKU||Doanh số thực||", ["Mã sản phẩm", "Doanh số thực"]),
    (f"Bối cảnh\n{COLUMN_LIST}", []),
])
def test_w1_counts_only_recognized_description_templates(use_case, description, columns):
    required = next(t for t in _w1()["tables"] if t["name"] == "ams_required_fields")
    rules = [r for r in required["rows"] if r["use_case"] == use_case]
    initial_present = [int(r["field"] != "export_template") for r in rules]
    got = _derive(_w1_values(), {
        "use_case": use_case,
        "rules": rules,
        "initial_present": initial_present,
        "description": description,
        "template_words": _shared_words()["rows"],
        "ticket_raw": description,
        "text": description,
        "provided": {},
        "comments": [],
    })

    assert got["description_columns"] == columns
    assert got["missing_text"] == ("" if columns else  # #3259 label
                                   "template (danh sách cột hoặc file mẫu)")
