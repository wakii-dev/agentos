"""Factory S2a — generator rule "comparison after a read" on synthetic rows, the REAL
library and the REAL config (no xlsx needed).

The gap (HR pilot): a ``reconcile`` row that is NOT in the leading read phase — it checks
the workflow's OWN data (an uploaded file, a read document) against ONE system — was
mapped to the system READ only, so the comparison it names silently never happened.
Rule (``_pack_from_template_flow.compares_after_read``, config ``compare.after_read_rows``):
once every part of the row is a mapped MCP READ, the comparison part
(``compare.definition``) follows the read in the same row. Generic: no team, no use case.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
from _pack_from_template_source import CATALOG, CONFIG, load_config  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
WORKER = {"code": "H9", "name": "Thử nghiệm", "tenant": "fptshop, long_chau",
          "level": "L1 – đọc", "team": "hr", "scope": ""}


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _skill(key: str) -> str:
    return json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"][key]["skill"]


def _row(wf: str, tt: int, kind: str, system: str, key: str | None = None,
         text: str | None = None, who: str = "AI/Agent") -> dict:  # naming-ignore: template "Ai làm" value (external data)
    return {"worker": "H9", "wf_name": f"Quy trình {wf}", "rw": "Đọc", "team": "hr",
            "wf": wf, "tt": str(tt), "skill": text or _skill(key), "type": kind,
            "system": system, "who": who}


def _build(rows, library, cfg=None):
    flow = flow_mod.Flow(team="hr", cfg=cfg or load_config())
    _, pack, _ = build.build_pack(WORKER, rows, {r["wf"]: ["fptshop", "long_chau"] for r in rows},
                                  {}, library, "s", "Book-v1", HINTS,
                                  notify_channels=load_config()["notify_channels"], flow=flow)
    return pack["workflows"][0]["definition"]["steps"]


def _shape(steps):
    return [(s["id"], (s.get("skill_ref") or {}).get("skill_id", s["type"]), s["source_ref"]
             .rsplit("#", 1)[1], s["depends_on"]) for s in steps]


def _doc_check_rows():
    """Read tickets → read a document → compare it with the HR system (WF-HR-08 shape)."""
    return [_row("WF-HR-08", 1, "fetch", "SSC", key="WF-HR-08#1"),
            _row("WF-HR-08", 2, "extractor", "—", text="OCR chứng từ: họ tên, ngày nghỉ"),
            _row("WF-HR-08", 3, "reconcile", "Inside", key="WF-HR-08#3")]


def test_a_comparison_row_after_the_read_phase_gets_its_comparison_part(library):
    steps = _build(_doc_check_rows(), library)
    # (S2b: the attachment ref of row 1 reaches row 2's field step through the reader)
    assert _shape(steps)[4:] == [
        ("s03a_list_leave_records", "mcp_inside_list_leave_records", "3.1", ["s02b_extractor"]),
        ("s03b_compare", "keyed_reconcile", "3.2", ["s03a_list_leave_records"]),
    ]
    assert set(steps[-1]["params"]) == {"keys", "compare_fields", "tolerance"}


def test_an_uploaded_file_compared_with_a_system_read(library):
    """WF-HR-02 shape: upload → checks → compare with the payroll read."""
    rows = [_row("WF-HR-02", 1, "form_upload", "Excel", text="Nhận file tay", who="HR làm"),
            _row("WF-HR-02", 2, "evaluator", "—", text="Kiểm tra lỗi thông tin cơ bản theo rule"),
            _row("WF-HR-02", 4, "reconcile", "Hệ thống tiền lương (nguồn không nêu tên)",
                 key="WF-HR-02#4")]
    ids = [s["id"] for s in _build(rows, library)]
    # (S2b: the payroll rows_ref is read into a table between the read and the comparison)
    assert ids == ["s01_form_upload", "s02_evaluator", "s04a_list_payroll_rows",
                   "s04b_read_rows", "s04c_compare"]


def test_a_comparison_row_inside_the_read_phase_keeps_one_comparison(library):
    """Two systems read up front and a reconcile row among them: the read-phase rule
    owns the comparison after the phase — the after-read rule adds nothing there."""
    rows = [_row("WF-HR-08", 1, "fetch", "SSC", key="WF-HR-08#1"),
            _row("WF-HR-08", 3, "reconcile", "Inside", key="WF-HR-08#3")]
    cfg = load_config()
    cfg["compare"] = {k: v for k, v in cfg["compare"].items() if k != "after_read_rows"}
    with_rule, without = _build(rows, library), _build(rows, library, cfg)
    assert with_rule == without
    assert any(s["skill_ref"]["skill_id"] in ("keyed_reconcile", "keyed_totals_reconcile")
               for s in with_rule)


def test_no_comparison_while_the_read_is_still_a_new_definition(library):
    lib = [d for d in library if d.mcp_server != "inside"]
    steps = _build(_doc_check_rows(), lib)
    # S3i-gen: the still-missing read is a person step (placeholder_rows), never a comparison
    assert steps[-1]["id"].endswith("_human_task") and steps[-1]["type"] == "approval"
    assert "keyed_reconcile" not in [(s.get("skill_ref") or {}).get("skill_id") for s in steps]


def test_a_plain_read_row_after_the_phase_gets_no_comparison(library):
    rows = [*_doc_check_rows()[:2], {**_row("WF-HR-08", 3, "fetch", "Inside", key="WF-HR-08#3")}]
    assert [s["skill_ref"]["skill_id"] for s in _build(rows, library)][-1] == \
        "mcp_inside_list_leave_records"


def test_the_rule_is_config_data(library):
    cfg = load_config()
    cfg["compare"] = {k: v for k, v in cfg["compare"].items() if k != "after_read_rows"}
    steps = _build(_doc_check_rows(), library, cfg)
    assert steps[-1]["id"] == "s03_list_leave_records"
