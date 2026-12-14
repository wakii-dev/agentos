"""#3133 — W1-02 Epic on the W7 mail-result hand-off + W1-01 export_period spellings
(spec ams-sr-data-export R-29, R-30; AD-48, AD-49).

* R-29: the W7 hand-off passes ``epic: ""``. ``${epic || uc_epic}`` kept '' because ``||`` skips only
  None, so customfield_10101 was never written. ``s00_run_inputs`` now derives ``epic_in`` (non-empty
  run input, else the use-case row's Epic) and ``s02e_transform`` reads it.
* R-30: the SR-06.1 / 07.1 / 08.1 ``export_period`` pattern accepts a real day/month («24/12»),
  month only («tháng 8» = whole month) and month/year («8/2026») besides every form accepted before.

Offline: pack expressions through ``specs.expr_engine``; the period through the real
``ams_ticket_required_check``. Use cases are fixtures here, never in the pack. Red on origin/ci.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2937_export_period import LABEL, USE_CASES, _missing, _period_rows
from services.tests.test_ams_3047_w1_02_final_assign import _agree, _s00
from services.tests.test_ams_w1_02_conclusion_approval import _derive, _resolve, _steps, _wf

EDIT_FIELDS = ["customfield_10101", "labels", "duedate", "assignee", "customfield_10530",
               "customfield_11114", "customfield_10403"]


def _s02e_epic_binding(vars_: dict) -> str:
    return _resolve(_steps()["s02e_transform"]["inputs"]["rows"][0]["epic"], vars_)


def test_empty_epic_handoff_takes_the_use_case_row_epic():
    vars_ = _agree("TADS", "SR-08.1", epic="")
    assert _s00(vars_)["epic_in"] == "TADS-6550"
    assert _s02e_epic_binding(vars_) == "TADS-6550"


def test_empty_epic_handoff_writes_the_epic_link():
    """s02e's own epic_ok derivation on the bound epic ⇒ customfield_10101 is written."""
    from services.runtime.specs.expr_engine import evaluate

    vars_ = _agree("TADS", "SR-08.1", epic="")
    step = _steps()["s02e_transform"]
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "epic_ok")
    col = {"epic": _s02e_epic_binding(vars_), "ef": EDIT_FIELDS, "monitor_only_on": False}
    assert evaluate(expr, {"col": col}) is True
    fields_expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "fields")
    assert "['customfield_10101', (cell_text(col['epic']) if bool(col['epic_ok']) else None)]" \
        in fields_expr


def test_a_non_empty_epic_input_wins():
    vars_ = _agree("TADS", "SR-08.1", epic="TADS-7000")
    assert _s00(vars_)["epic_in"] == "TADS-7000"
    assert _s02e_epic_binding(vars_) == "TADS-7000"


def test_no_epic_anywhere_stays_empty():
    from services.tests.test_ams_w1_02_conclusion_approval import _run_vars

    vars_ = _run_vars(epic="")
    assert _s00(vars_)["epic_in"] == ""
    assert _s02e_epic_binding(vars_) == ""


#: B 2026-12-14: «24/12», «xuất data tháng 8», «xuất data 8/2026» — day/month, month only (whole month),
#: month/year; day 1–31 and month 1–12 only, so codes like «SO12/345» / «v2/2026» do not count.
NEW_PERIODS = ["24/12", "xuất data ngày 24/12", "01/12", "1/12", "Xuất data tháng 8", "THÁNG 08",
               "xuất data 8/2026", "T8/2026", "12/2026", "tháng 12/2026", "ngày 24/12/2026",
               "từ 01/11/2026 đến 30/11/2026"]


@pytest.mark.parametrize("use_case", USE_CASES)
@pytest.mark.parametrize("text", NEW_PERIODS)
def test_new_period_spellings_are_present(use_case, text):
    assert LABEL not in _missing(use_case, description=text)


@pytest.mark.parametrize("use_case", USE_CASES)
@pytest.mark.parametrize("text", ["Xuất data doanh thu cửa hàng", "Mục đích: báo cáo T-shirt",
                                  "Thời gian cần xuất:", "đơn 12 sản phẩm", "đơn SO12/345",
                                  "phiên bản v2/2026", "mã 0901/234567", "t1 sản phẩm",
                                  "tháng 13", "32/12", "24/13", "13/2026"])
def test_text_without_a_period_still_fails(use_case, text):
    assert LABEL in _missing(use_case, description=text)


def test_versions():
    import json

    from services.tests.test_ams_w1_02_conclusion_approval import W1

    pack = json.loads(W1.read_text("utf-8"))
    ver = {w["id"]: w["version"] for w in pack["workflows"]}
    assert (ver["wf_ams_w1_01"], ver["wf_ams_w1_02"]) == ("1.147.0", "1.75.0")
    assert next(t for t in pack["tables"] if t["name"] == "ams_required_fields")["version"] == "1.51.0"
    assert len(_period_rows()[0]["pattern"]) <= 200
    assert _wf()["version"] == "1.75.0"
