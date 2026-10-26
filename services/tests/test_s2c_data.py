"""Stage S2c — generic data capabilities the HR pilot packs needed (H4 / H6 debts).

* ``relative_date`` renders a PERIOD (``yyyy-MM`` / ``MM/yyyy``) with month arithmetic
  (``M-1``) — WF-HR-12's monthly schedule asks for last month's period (H6 P2); a schedule
  input whose format the resolver cannot render is refused at load (it used to fall back
  to an ISO day at fire time, silently);
* ``select`` reads a DOTTED path into an object column (``bhxh.insurance_no``) — WF-HR-12's
  template columns carry số sổ BHXH / mức lương from Inside's nested ``bhxh`` (H6 P2);
* a ``*`` segment projects a table column into a list (``${s01.rows.*.employee_id}``) on
  every resolver (``refs.walk_path``) — WF-HR-02 reads the payroll system for the
  employees OF THE FILE instead of a typed id list (H4 P2).
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.relative_date import render_date, resolve_descriptor
from services.runtime.workforce_seed import PackValidationError, pack_v2
from services.runtime.workforce_seed.loader import _validate_document

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"


def _pack(stem: str) -> dict:
    return json.loads((PACKS / f"{stem}.json").read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


# ── 2. relative_date periods + WF-HR-12's monthly schedule ───────────────────


@pytest.mark.parametrize("now, desc, want", [
    (date(2026, 10, 1), {"relative": "M-1", "format": "yyyy-MM"}, "2026-09"),
    (date(2026, 1, 31), {"relative": "M-1", "format": "yyyy-MM"}, "2025-12"),
    (date(2026, 3, 31), {"relative": "M-1", "format": "MM/yyyy"}, "02/2026"),
    (date(2026, 10, 1), {"relative": "M0", "format": "yyyy-MM"}, "2026-10"),
])
def test_a_relative_period_renders_the_month(now, desc, want):
    assert resolve_descriptor(desc, now) == want


def test_a_day_format_is_unchanged_and_an_unknown_one_still_falls_back():
    assert render_date(date(2026, 9, 5), "dd/MM/yyyy") == "05/09/2026"
    assert render_date(date(2026, 9, 5), "yyyy.MM") == "2026-09-05"  # legacy fallback


def test_the_recording_date_formats_do_not_gain_a_month_format():
    """A recorded ``date`` parameter types a DAY into a page: the period formats are the
    schedule resolver's only (FE ``paramRules.DATE_FORMATS`` mirrors the day set)."""
    from services.runtime.relative_date import _ALLOWED_FORMATS, PERIOD_FORMATS

    assert not PERIOD_FORMATS & _ALLOWED_FORMATS


def test_wf_hr_12_runs_monthly_on_last_months_period():
    wf = _wf(_pack("hr-h6-social-insurance"), "wf_hr_12")
    [schedule] = [t for t in wf["triggers"] if t["kind"] == "schedule"]
    assert schedule["inputs"] == {"period": {"relative": "M-1", "format": "yyyy-MM"}}
    pattern = next(i for i in wf["definition"]["inputs"] if i["name"] == "period")["pattern"]
    import re

    for now in (date(2026, 10, 1), date(2027, 1, 1)):
        assert re.fullmatch(pattern, resolve_descriptor(schedule["inputs"]["period"], now))
    from services.runtime.relative_date import resolve_run_inputs

    assert resolve_run_inputs(schedule["inputs"], date(2026, 10, 1)) == {"period": "2026-09"}


@pytest.mark.parametrize("value, match", [
    ({"relative": "M-1", "format": "yyyy.MM"}, "not a relative-date format"),
    ({"relative": "LAST_MONTH", "format": "yyyy-MM"}, "invalid relative-date token"),
])
def test_a_schedule_input_the_resolver_cannot_render_is_refused_at_load(value, match):
    doc = _pack("hr-h6-social-insurance")
    [schedule] = [t for t in _wf(doc, "wf_hr_12")["triggers"] if t["kind"] == "schedule"]
    schedule["inputs"]["period"] = value
    with pytest.raises((PackValidationError, pack_v2.PackShapeError), match=match):
        _validate_document(doc, "<test>")


# ── 4. dotted select paths (nested MCP fields → template columns) ────────────


def _select(df: pd.DataFrame, columns: list):
    from services.runtime.operations.transform import _select as select

    return select(df, {"type": "select", "columns": columns})


def test_select_reads_a_dotted_path_into_an_object_column():
    df = pd.DataFrame([
        {"employee_id": "NV-1", "bhxh": {"insurance_no": "BH-1", "salary_basis": 8000000}},
        {"employee_id": "NV-2", "bhxh": {"insurance_no": "BH-2"}},  # optional field absent
        {"employee_id": "NV-3", "bhxh": None},                       # empty cell
    ])
    out = _select(df, ["employee_id", {"field": "bhxh.insurance_no", "as": "Số sổ BHXH"},
                       {"field": "bhxh.salary_basis", "as": "Mức lương"}])
    assert out.to_dict(orient="records") == [
        {"employee_id": "NV-1", "Số sổ BHXH": "BH-1", "Mức lương": 8000000},
        {"employee_id": "NV-2", "Số sổ BHXH": "BH-2", "Mức lương": None},
        {"employee_id": "NV-3", "Số sổ BHXH": None, "Mức lương": None}]


def test_a_real_dotted_column_name_wins_and_a_bad_path_fails_loud():
    from services.runtime.operations.base import OperationError

    df = pd.DataFrame([{"a.b": 1, "a": {"b": 2}, "s": "text"}])
    assert _select(df, ["a.b"]).to_dict(orient="records") == [{"a.b": 1}]
    with pytest.raises(OperationError, match="absent"):
        _select(df, ["zz.y"])
    with pytest.raises(OperationError, match="not an object"):
        _select(df, ["s.x"])


def test_wf_hr_12_template_columns_carry_the_nested_bhxh_fields():
    wf = _wf(_pack("hr-h6-social-insurance"), "wf_hr_12")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s02_transform")
    fields = {c["field"]: c["as"] for c in step["params"]["columns"]}
    assert fields["bhxh.insurance_no"] == "Số sổ BHXH"
    assert fields["bhxh.salary_basis"] == "Mức lương đóng BHXH"


# ── 6. column → list (``*`` projection) on every resolver ────────────────────


ROWS = [{"employee_id": "NV-1"}, {"employee_id": ""}, {"employee_id": None},
        {"employee_id": "NV-2"}, {"employee_id": "NV-1"}]


@pytest.mark.parametrize("table", [ROWS, pd.DataFrame(ROWS),
                                   {"__kind__": "agentos.frame_envelope/v1", "records": ROWS}])
def test_star_projects_a_column_to_its_distinct_non_empty_values(table):
    from services.runtime import executor, workflow_resolve
    from services.runtime.specs import guard

    vars_ = {"s01": {"rows": table}}
    for lookup in (workflow_resolve._lookup, executor._lookup, guard._lookup):
        assert lookup("s01.rows.*.employee_id", vars_) == ["NV-1", "NV-2"], lookup


def test_nothing_to_project_is_none_so_a_required_ref_fails_loud():
    from services.runtime.executor import _resolve_value
    from services.runtime.refs import UnresolvedReferenceError, walk_path

    assert walk_path({"s": {"rows": []}}, ["s", "rows", "*", "x"]) is None
    assert walk_path({"s": {"rows": [{"x": ""}]}}, ["s", "rows", "*", "x"]) is None
    assert walk_path({"s": {"rows": "abc"}}, ["s", "rows", "*", "x"]) is None
    with pytest.raises(UnresolvedReferenceError):
        _resolve_value({"ids": "${s.rows.*.x}"}, {"s": {"rows": []}}, fail_loud=True)


def test_a_pre_patch_temporal_run_keeps_the_legacy_walk():
    from services.runtime.refs import walk_path

    assert walk_path({"s": {"rows": ROWS}}, ["s", "rows", "*", "employee_id"],
                     index_lists=False) is None


def test_data_flow_types_a_projection_as_an_array():
    from services.runtime.workforce_seed.data_flow import check_workflow

    wf = _wf(_pack("hr-h4-payroll-data-control"), "wf_hr_02")
    assert "employee_ids" not in {i["name"] for i in wf["definition"]["inputs"]}
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s04a_list_payroll_rows")
    assert step["params"]["employee_ids"] == "${s01_form_upload.rows.*.employee_id}"
    # an array-typed DATA input bound by a projection passes the install data-flow check
    steps = [{"id": "a", "type": "ai_generated",
              "config": {"skill_spec": {"outputs": [{"name": "rows", "type": "table"}]}}},
             {"id": "b", "type": "ai_generated", "depends_on": ["a"],
              "inputs": {"ids": "${a.rows.*.employee_id}"},
              "config": {"skill_spec": {"inputs": [{"name": "ids", "type": "array",
                                                    "source": "skill", "required": True}]}}}]
    assert check_workflow([], steps) == []
