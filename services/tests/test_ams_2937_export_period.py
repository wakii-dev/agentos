"""#2937 (FADS-53349): W1-01 asked «thiếu thời gian cần xuất» although the ticket states it.

The SR-06.1 / SR-07.1 / SR-08.1 · ``export_period`` rows of ``ams_required_fields`` had no
``pattern``, so presence was only the LLM extraction of ``s02_detect`` (null in 3 of 14 runs on
the same text). Now the row reads the ticket text (summary + description + comments, the text
``ams_ticket_required_check`` already normalises) and the extraction stays an extra source.

Pure: runs the library skill ``ams_ticket_required_check`` on the table rows of the finished W1
pack — no DB, no model. Each positive case is red when the row's pattern is empty again.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN, _fold_text, _regex_match
from services.tests.test_library_ams_intake import CHECK, _run

W1 = (Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
      / "ams-w1-ticket-coordination.json")
USE_CASES = ("SR-06.1", "SR-07.1", "SR-08.1")
LABEL = "thời gian cần xuất"


def _rows(use_case: str) -> list[dict]:
    table = next(t for t in json.loads(W1.read_text("utf-8"))["tables"]
                 if t["name"] == "ams_required_fields")
    return [r for r in table["rows"] if r["use_case"] == use_case]


def _period_rows() -> list[dict]:
    return [r for uc in USE_CASES for r in _rows(uc) if r["field"] == "export_period"]


def _missing(use_case: str, *, summary: str = "", description: str = "", comments=None,
             provided=None, blank_period_pattern: bool = False) -> list[str]:
    required = [dict(r, pattern="") if blank_period_pattern and r["field"] == "export_period"
                else r for r in _rows(use_case)]
    row = {"use_case": use_case, "required": required, "summary": summary,
           "description": description, "comments": comments, "attachments": None,
           "agent_comment_times": [], "provided": provided or {}}
    return _run(CHECK, [row])[0]["missing_list"]


#: every spelling the owner listed + the two lines of the evidence ticket FADS-53349
PERIODS = [
    "đến hết 25/10",  # #3008: W7 asks for the start date
    "26/10 (data đến hết 25/10)",
    "từ 01/10 đến 31/10",
    "Từ 01/10/2026 đến 31/10/2026",
    "01/10/2026 - 31/10/2026",
    "01/10/2026 – 31/10/2026",
    "cần số liệu tháng 10",
    "Tháng 10/2026",
    "T10/2026",
    "Q3/2026",
    "quý 3",
    "tuần 48",
    "năm 2026",
    "Thời gian cần xuất: cả quý này",
    "Thời gian cần xuất: từ 01/10/2026 đến 31/10/2026",
]
NOT_PERIODS = [
    "Xuất data doanh thu cửa hàng",
    "Mục đích: báo cáo doanh thu",
    "Thời gian cần xuất:",
    "Thời gian cần xuất:\nMục đích: báo cáo",
]


def test_the_three_rows_carry_one_period_pattern_within_the_regex_limit():
    rows = _period_rows()
    assert [r["use_case"] for r in rows] == list(USE_CASES)
    patterns = {r["pattern"] for r in rows}
    assert len(patterns) == 1 and patterns != {""}
    assert len(patterns.pop()) <= _MAX_REGEX_PATTERN  # longer ⇒ regex_match answers false
    assert {r["label"] for r in rows} == {LABEL}
    assert {r["source"] for r in rows} == {"text"}


@pytest.mark.parametrize("use_case", USE_CASES)
@pytest.mark.parametrize("text", PERIODS)
def test_a_stated_period_is_present_without_the_extraction(use_case, text):
    assert LABEL not in _missing(use_case, description=text)
    assert LABEL in _missing(use_case, description=text, blank_period_pattern=True)  # red if reverted


@pytest.mark.parametrize("use_case", USE_CASES)
@pytest.mark.parametrize("text", NOT_PERIODS)
def test_text_without_a_period_is_still_missing(use_case, text):
    assert LABEL in _missing(use_case, description=text)


@pytest.mark.parametrize("use_case", USE_CASES)
def test_the_evidence_ticket_is_complete_on_the_period_when_the_extraction_is_null(use_case):
    got = _missing(use_case, summary="Xuất data doanh thu từ 01/10 đến 31/10",
                   description="Mục đích: báo cáo\nThời gian cần xuất: từ 01/10/2026 đến 31/10/2026",
                   provided={"export_period": None})
    assert LABEL not in got


@pytest.mark.parametrize("use_case", USE_CASES)
def test_the_summary_alone_and_a_requester_comment_count(use_case):
    assert LABEL not in _missing(use_case, summary="Xuất data từ 01/10 đến 31/10")
    assert LABEL not in _missing(use_case, comments=[{"id": "1", "author": "nv.r",
                                                      "body": "Thời gian: tháng 10/2026",
                                                      "created": "2026-12-09T10:00:00.000+0700"}])


@pytest.mark.parametrize("use_case", USE_CASES)
def test_the_extraction_stays_an_extra_source(use_case):
    assert LABEL in _missing(use_case, description="Xuất data doanh thu")
    assert LABEL not in _missing(use_case, description="Xuất data doanh thu",
                                 provided={"export_period": "tháng 10"})


def test_the_pattern_is_matched_on_the_folded_text():
    pattern = _period_rows()[0]["pattern"]
    assert _regex_match(_fold_text("Thời gian cần xuất: Quý 3"), pattern)
    assert not _regex_match(_fold_text("Mục đích: báo cáo"), pattern)
