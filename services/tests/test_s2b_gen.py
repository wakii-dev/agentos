"""Factory S2b — the two generator rules, on synthetic rows, the REAL library + REAL config.

* **materialise a ref** (``_pack_from_template_flow.ref_output`` / ``consumes`` +
  ``_pack_from_template_parts._materialise``, config ``materialise``): an MCP READ whose
  definition answers an object-store REF (``rows_ref``, ``attachments`` …) followed by a data
  part needing that kind (a ``table`` / ``document`` input) gets the reader in between, its
  input bound to the ref, the consumer's input bound to the reader — also across rows;
* **continuity** (``asks_continuity``, config ``continuity``): a comparison row whose step
  condition asks "đứt quãng / xuyên suốt" gets ``interval_continuity`` after its table source.

Generic: no team, no use case in code — the phrases and the definitions are config data.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
from _pack_from_template_source import load_config  # noqa: E402

from services.tests.test_s2a_gen import HINTS, WORKER, _doc_check_rows, _row  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
PAYROLL = "Hệ thống tiền lương (nguồn không nêu tên)"  # the template's system cell
CONTINUITY = {3: "Lệch → ghi lý do (thiếu/sai loại/sai ngày/đứt quãng)"}


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _build(rows, library, cfg=None, conditions=None):
    flow = flow_mod.Flow(team="hr", cfg=cfg or load_config(),
                         wf_conditions={rows[0]["wf"]: conditions or {}})
    _, pack, _ = build.build_pack(WORKER, rows, {r["wf"]: ["fptshop", "long_chau"] for r in rows},
                                  {}, library, "s", "Book-v1", HINTS,
                                  notify_channels=load_config()["notify_channels"], flow=flow)
    return pack["workflows"][0]["definition"]["steps"]


def _shape(steps):
    return [(s["id"], (s.get("skill_ref") or {}).get("skill_id", s["type"]), s.get("inputs"),
             s["depends_on"]) for s in steps]


def _hr02_rows():
    return [_row("WF-HR-02", 1, "form_upload", "Excel", text="Nhận file tay", who="HR làm"),
            _row("WF-HR-02", 4, "reconcile", PAYROLL, key="WF-HR-02#4")]


# ── materialise a ref ────────────────────────────────────────────────────────


def test_a_table_ref_read_gets_the_reader_before_the_comparison(library):
    steps = _build(_hr02_rows(), library)
    assert _shape(steps)[1:] == [
        ("s04a_list_payroll_rows", "mcp_payroll_list_payroll_rows", None, ["s01_form_upload"]),
        ("s04b_read_rows", "ref_table_read", {"ref": "${s04a_list_payroll_rows.rows_ref}"},
         ["s04a_list_payroll_rows"]),
        ("s04c_compare", "keyed_reconcile", {"right": "${s04b_read_rows.rows}"},
         ["s04b_read_rows"]),
    ]
    assert steps[2]["source_ref"].endswith("#4.2") and steps[2]["params"] == {
        "columns": "TODO_AUTHOR"}  # max_rows has a default: not an author TODO


def test_a_document_ref_reaches_the_next_rows_field_step_through_the_reader(library):
    steps = _build(_doc_check_rows(), library)
    assert _shape(steps)[2:4] == [
        ("s02a_read_text", "document_text_extract",
         {"attachments": "${s01b_get_ticket.attachments}"}, ["s01b_get_ticket"]),
        ("s02b_extractor", "document_ocr_fields", {"document": "${s02a_read_text.document}"},
         ["s02a_read_text"]),
    ]


def test_a_person_step_between_the_read_and_the_data_step_stops_the_ref(library):
    first, extractor = _doc_check_rows()[:2]
    rows = [first, _row("WF-HR-08", 2, "approval", "—", text="HR duyệt", who="HR xác nhận"),
            {**extractor, "tt": "4"}]
    kinds = [(s.get("skill_ref") or {}).get("skill_id", s["type"]) for s in _build(rows, library)]
    assert "document_text_extract" not in kinds


def test_a_ref_no_data_step_consumes_gets_no_reader(library):
    """A read whose ref no later data step consumes (here: nothing follows) stays alone."""
    rows = [_row("WF-HR-02", 4, "reconcile", PAYROLL, key="WF-HR-02#4")]
    kinds = [s["skill_ref"]["skill_id"] for s in _build(rows, library)]
    assert kinds == ["mcp_payroll_list_payroll_rows"]


def test_the_reader_rule_is_config_data(library):
    cfg = load_config()
    cfg.pop("materialise")
    kinds = [(s.get("skill_ref") or {}).get("skill_id") for s in _build(_hr02_rows(), library, cfg)]
    assert "ref_table_read" not in kinds and kinds[-1] == "keyed_reconcile"


# ── continuity ───────────────────────────────────────────────────────────────


def test_a_continuity_condition_gets_the_interval_part_after_the_table_source(library):
    steps = _build(_doc_check_rows(), library, conditions=CONTINUITY)
    assert _shape(steps)[4:] == [
        ("s03a_list_leave_records", "mcp_inside_list_leave_records", None, ["s02b_extractor"]),
        ("s03b_continuity", "interval_continuity",
         {"rows": "${s03a_list_leave_records.leaves}"}, ["s03a_list_leave_records"]),
        # S2c: the same condition asks "sai loại?" ⇒ the code lookup before the comparison
        ("s03c_code_map", "table_lookup", None, ["s03b_continuity"]),
        ("s03d_compare", "keyed_reconcile", None, ["s03c_code_map"]),
    ]
    assert set(steps[5]["params"]) == {"keys", "start_field", "end_field"}


def test_no_continuity_part_without_the_phrase_or_without_the_config(library):
    plain = [s["id"] for s in _build(_doc_check_rows(), library,
                                     conditions={3: "Lệch → ghi lý do (thiếu/sai ngày)"})]
    assert "s03b_continuity" not in plain and plain[-1] == "s03b_compare"
    cfg = load_config()
    cfg.pop("continuity")
    cfg.pop("code_map")  # S2c: the condition's "sai loại" would add the code lookup
    off = [s["id"] for s in _build(_doc_check_rows(), library, cfg, conditions=CONTINUITY)]
    assert off == plain


def test_the_hr_pilot_drafts_carry_both_rules():
    """The checked-in drafts are the generator's output (``--check`` keeps them fresh)."""
    import json

    def kinds(stem, wf_id):
        doc = json.loads((PACK_DIR / "drafts" / f"{stem}.json").read_text(encoding="utf-8"))
        wf = next(w for w in doc["workflows"] if w["id"] == wf_id)
        return [(s.get("skill_ref") or {}).get("skill_id", s["type"])
                for s in wf["definition"]["steps"]]

    assert kinds("hr-h4-payroll-data-control", "wf_hr_02")[3:6] == [
        "mcp_payroll_list_payroll_rows", "ref_table_read", "keyed_reconcile"]
    assert kinds("hr-h6-social-insurance", "wf_hr_08")[1:8] == [
        "mcp_ssc_get_ticket", "document_text_extract", "document_ocr_fields",
        "mcp_inside_list_leave_records", "interval_continuity", "table_lookup",  # S2c code map
        "keyed_reconcile"]
