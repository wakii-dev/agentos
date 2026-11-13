"""TD-0184: a malformed ``sample_columns`` must not switch the ``sheet_choice`` gate off.

"No workbook" (legitimately ``{}``) and "malformed spec" used to be the same silent ``{}``
→ the builder bound no inventory → no ``sheet_choice`` question → the run read the FIRST
sheet. Now a malformed slot-level inventory is recovered from its file entries (logged +
counted), a truly malformed spec is logged + counted, and the dry-run grounding logs every
workbook / sheet it skips. DB-free.
"""
from __future__ import annotations

import logging

from services.api import intake_sheet_metrics as metrics
from services.api._intake_column_gate import sample_sheets_by_source
from services.api._intake_dry_run_read import sample_sheet_headers
from services.runtime.ai._intake_sheet_binding import bind_source_sheets

_SHEETS = [
    {"name": "Tháng 8", "index": 0, "visible": True},
    {"name": "Tháng 9", "index": 1, "visible": True},
]


def _metric(reason: str) -> float:
    return metrics.INTAKE_SHEET_INVENTORY_DEGRADED.labels(reason=reason)._value.get()


def _spec(slot: object) -> dict:
    return {"sample_columns": {"intake:Tăng ca": slot}}


def test_malformed_slot_inventory_is_recovered_and_still_asks_sheet_choice(caplog):
    slot = {"sheets": "Tháng 8,Tháng 9",  # wrong shape at slot level
            "files": [{"filename": "tang_ca.xlsx", "columns": [], "sheets": _SHEETS}]}
    before = _metric(metrics.RECOVERED_FROM_FILE)
    with caplog.at_level(logging.WARNING, logger="agentos.api.intake_column_gate"):
        inventory = sample_sheets_by_source(_spec(slot))
    assert inventory == {"Tăng ca": _SHEETS}
    assert _metric(metrics.RECOVERED_FROM_FILE) == before + 1
    assert any("sheets is str" in r.getMessage() for r in caplog.records)

    binding = bind_source_sheets(0, {"name": "Tăng ca", "kind": "file"}, inventory["Tăng ca"])
    assert binding.unresolved is not None
    assert binding.unresolved["kind"] == "sheet_choice"
    assert binding.unresolved["options"] == ["Tháng 8", "Tháng 9"]


def test_missing_slot_inventory_is_recovered_from_the_latest_workbook_file():
    slot = {"files": [{"filename": "old.xlsx", "sheets": [_SHEETS[0]]},
                      {"filename": "new.xlsx", "sheets": _SHEETS}]}
    assert sample_sheets_by_source(_spec(slot)) == {"Tăng ca": _SHEETS}


def test_no_workbook_is_silent_and_malformed_spec_is_counted(caplog):
    before = _metric(metrics.MALFORMED_SAMPLE_COLUMNS)
    with caplog.at_level(logging.WARNING, logger="agentos.api.intake_column_gate"):
        assert sample_sheets_by_source({}) == {}
        assert sample_sheets_by_source(_spec({"files": [{"filename": "a.csv"}]})) == {}
    assert not caplog.records  # no workbook is a legitimate state, not a degrade
    assert _metric(metrics.MALFORMED_SAMPLE_COLUMNS) == before
    with caplog.at_level(logging.WARNING, logger="agentos.api.intake_column_gate"):
        assert sample_sheets_by_source({"sample_columns": ["oops"]}) == {}
    assert _metric(metrics.MALFORMED_SAMPLE_COLUMNS) == before + 1
    assert caplog.records


def test_well_formed_slot_inventory_is_used_as_is():
    slot = {"sheets": _SHEETS, "files": [{"filename": "x.xlsx", "sheets": [_SHEETS[0]]}]}
    assert sample_sheets_by_source(_spec(slot)) == {"Tăng ca": _SHEETS}


def test_dry_run_grounding_logs_an_unreadable_workbook(caplog):
    spec = {"intake": {"sources": [{"name": "Tăng ca", "sheets": ["Tháng 8"]}]}}
    before = _metric(metrics.SHEET_UNREADABLE)
    with caplog.at_level(logging.WARNING, logger="agentos.api.intake_dry_run_read"):
        assert sample_sheet_headers(spec, [("tang_ca.xlsx", b"not a workbook")]) == []
    assert _metric(metrics.SHEET_UNREADABLE) == before + 1
    assert any("tang_ca.xlsx" in r.getMessage() for r in caplog.records)
