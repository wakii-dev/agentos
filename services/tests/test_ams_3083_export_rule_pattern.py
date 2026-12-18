"""The "rule lấy data" (``export_rule``) of SR-06.1 / 07.1 / 08.1 is read by a pattern first
(spec ams-w1-stable-rule-detect R-6..R-8, #3083).

The pattern lives in ``ams_required_fields`` (W1) and is matched the way
``ams_ticket_required_check`` matches every text row: ``regex_match`` on the folded ticket
text. A ticket the pattern misses still counts when the extraction found a rule (R-7).

The golden set below is synthetic (no PII). It measures the pattern alone: every ticket
that writes a rule with a lead phrase is caught, and no ticket without one is.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_text import _fold_text, _regex_match

PACK = (Path(__file__).resolve().parents[2]
        / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
USE_CASES = ("SR-06.1", "SR-07.1", "SR-08.1")


def _rows():
    pack = json.loads(PACK.read_text("utf-8"))
    table = next(t for t in pack["tables"] if t["name"] == "ams_required_fields")
    return [r for r in table["rows"] if r["field"] == "export_rule"]


def _caught(text: str) -> bool:
    pattern = _rows()[0]["pattern"]
    return _regex_match(_fold_text(text), pattern)


# (ticket text, has a written rule)
GOLDEN = [
    ("Mục đích: báo cáo\nRule: lấy đơn đã hoàn tất, bỏ đơn huỷ", True),
    ("Rule lấy data: các đơn có mã KM ABC", True),
    ("- Điều kiện: đơn từ 01/11 đến 30/11, trạng thái Đã giao", True),
    ("Điều kiện lấy dữ liệu: shop thuộc miền Bắc", True),
    ("1. Tiêu chí: khách có ít nhất 2 đơn", True),
    ("Cách tính: doanh thu = tổng tiền - giảm giá", True),
    ("Lọc theo: kênh Ecom", True),
    ("Nhờ anh chị lọc theo kênh Nhà thuốc giúp em", True),
    ("Lấy theo: ngày tạo đơn", True),
    ("* RULE : chỉ lấy đơn online", True),
    ("Nhờ xuất data đơn hàng tháng 11 cho phòng tài chính", False),
    ("Toàn bộ các kênh Nhà thuốc, Tiêm chủng, Ecom", False),
    ("Thời gian cần xuất: 01/11 - 30/11\nMục đích: đối soát", False),
    ("Template đính kèm, cột: Mã đơn, Ngày tạo, Tổng tiền", False),
    ("Điều kiện:", False),               # a lead phrase with nothing after it
    ("Các điều kiện em gửi sau", False),  # no colon, no content
]


def test_every_data_export_use_case_has_the_same_rule_pattern():
    rows = _rows()
    assert sorted(r["use_case"] for r in rows) == sorted(USE_CASES)
    assert len({r["pattern"] for r in rows}) == 1 and rows[0]["pattern"] != ""
    # #3259: column_rule = this pattern OR a per-column condition; the ask shows how to write it
    assert all(r["source"] == "column_rule" and r["ask"].startswith("thiếu rule lấy data") for r in rows)
    assert "(?P<value>" not in rows[0]["pattern"]  # presence only, like the AI value


@pytest.mark.parametrize("text, want", GOLDEN)
def test_the_pattern_reads_a_written_rule(text, want):
    assert _caught(text) is want


def test_golden_counts():
    """R-8: caught / missed / false catches of the pattern on the golden set."""
    caught = sum(1 for t, w in GOLDEN if w and _caught(t))
    missed = sum(1 for t, w in GOLDEN if w and not _caught(t))
    false_catch = sum(1 for t, w in GOLDEN if not w and _caught(t))
    assert (caught, missed, false_catch) == (10, 0, 0)


def test_required_check_counts_a_pattern_or_the_extracted_value():
    """R-7: the shared check keeps «pattern matched OR provided» for a text row."""
    lib = json.loads((PACK.parent / "library-ams-intake.json").read_text("utf-8"))
    skill = next(s for s in lib["skills"]
                 if s["skill_id"] == "ams_ticket_required_check" and s["version"] == "1.4.0")
    derive = next(o for o in skill["spec"]["operations"] if o["id"] == "derive")
    present = next(d["expr"] for d in derive["params"]["derivations"] if d["as"] == "present")
    assert "in col['provided_fields']" in present
    assert "regex_match(col['key'], cell_text(map_value('pattern', r)))" in present


def test_w1_01_and_w7_read_the_rule_with_the_remembering_detect():
    pack = json.loads(PACK.read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s02_detect")
    assert step["skill_ref"] == {"skill_id": "ams_use_case_detect", "version": "1.2.0"}
    lib = json.loads((PACK.parent / "library-ams-intake.json").read_text("utf-8"))
    skill = next(s for s in lib["skills"]
                 if s["skill_id"] == "ams_use_case_detect" and s["version"] == "1.2.0")
    ops = [o for o in skill["spec"]["operations"] if o["kind"] == "extract"]
    assert ops and all(o["params"]["memo"] is True for o in ops)
