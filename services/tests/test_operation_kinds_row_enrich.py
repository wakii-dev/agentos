"""Operation-kind catalog accepts the cowork-sheet-row-enrich shapes (H4 + H7).

Boundary check (rules §8.5): the producer side is ``report_delivery/capabilities.py``
(``template.mode = update_by_key`` → ``template_update.update_cells_by_key``) and
``specs/artifact_data.load_download_frame(page_reader=…)``; the gate in front of both is
``services/runtime/specs/schemas/operation_kinds.schema.json``. A skill spec the runtime
can execute but the catalog refuses never reaches the runtime — so each shape is pinned
here against the REAL validator (structural layer only: these tests are about the
catalog, not about which skill type may host the op).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.report_delivery.capabilities import normalize_deliverables
from services.runtime.specs.validator import validate_skill_spec

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"

UPDATE_BY_KEY = {
    "input": "links_upload", "mode": "update_by_key", "sheet": "Sheet1",
    "key": {"header": None, "from": "__row_key", "kind": "sheet_row"},
    "set": [{"header": "Lượt chia sẻ", "from": "shares", "approx_from": "shares__approx",
             "reason_from": "shares__reason", "label": "Chia sẻ"},
            {"header": "Bình luận", "from": "comments"}],
    "stamp": {"header": "Cập nhật lúc"},
    "note": {"header": "Ghi chú", "create": True},
}


def _spec_with(op: dict) -> dict:
    spec = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    spec["operations"] = [op]
    return spec


def _schema_errors(op: dict) -> list[str]:
    result = validate_skill_spec(_spec_with(op))
    return [f"{e.path}: {e.message}" for e in result.errors if e.code == "schema"]


def _report(template: dict) -> dict:
    return {"id": "op_report", "kind": "report", "input_ref": "cqt_files",
            "params": {"deliverables": [{"channel": "download", "format": "xlsx",
                                         "filename": "links.xlsx", "template": template}]}}


def _fetch(**params) -> dict:
    return {"id": "op_fetch", "kind": "fetch",
            "params": {"source": "recording", "recording_id": "rec_1", **params}}


# ── report deliverable template ───────────────────────────────────────────────

@pytest.mark.parametrize("template", [
    UPDATE_BY_KEY,
    # minimal update_by_key: no sheet (first sheet), no stamp / note / optional set keys
    {"input": "links_upload", "mode": "update_by_key",
     "key": {"from": "__row_key", "kind": "sheet_row"},
     "set": [{"header": "Lượt chia sẻ", "from": "shares"}]},
    {"input": "links_upload", "mode": "update_by_key",
     "key": {"from": "__row_key", "kind": "sheet_row"},
     "set": [{"header": "Lượt chia sẻ", "from": "shares"}],
     "note": {"header": "Ghi chú"}},
    # O1b (R-15): a text column (video title) rides with ``kind: text``
    {"input": "links_upload", "mode": "update_by_key",
     "key": {"from": "__row_key", "kind": "sheet_row"},
     "set": [{"header": "Tiêu đề", "from": "title", "kind": "text"},
             {"header": "Lượt thích", "from": "likes", "kind": "number"}]},
], ids=["full", "minimal", "note-no-create", "text-kind"])
def test_an_update_by_key_template_validates(template):
    assert _schema_errors(_report(template)) == []
    # …and the runtime normaliser accepts the same document (both sides of the gate).
    (request,) = normalize_deliverables(_report(template)["params"])
    assert request.template["mode"] == "update_by_key"


@pytest.mark.parametrize("template", [
    {"input": "tang_ca_upload", "sheet": "Biểu mẫu"},
    {"input": "tang_ca_upload", "sheet": "Biểu mẫu", "sheet_pattern": "T*"},
    {"input": "tang_ca_upload", "sheet": "Biểu mẫu", "mode": "fill"},
], ids=["historic", "historic-pattern", "explicit-fill"])
def test_a_fill_template_still_validates(template):
    assert _schema_errors(_report(template)) == []


@pytest.mark.parametrize("mutate", [
    lambda t: t.pop("key"),
    lambda t: t.pop("set"),
    lambda t: t.update(set=[]),
    lambda t: t.update(mode="append"),
    lambda t: t.update(key={"from": "__row_key", "kind": "header"}),
    lambda t: t["set"][0].update(extra=1),
    lambda t: t.update(stamp={}),
    lambda t: t["note"].update(create="yes"),
    lambda t: t.pop("input"),
    lambda t: t["set"][0].update(kind="date"),
], ids=["no-key", "no-set", "empty-set", "bad-mode", "bad-key-kind", "set-extra",
        "stamp-no-header", "note-create-not-bool", "no-input", "set-bad-kind"])
def test_a_malformed_update_by_key_template_is_refused(mutate):
    template = copy.deepcopy(UPDATE_BY_KEY)
    mutate(template)
    assert _schema_errors(_report(template))


@pytest.mark.parametrize("template", [
    {"input": "tang_ca_upload", "sheet": "Biểu mẫu",
     "key": {"from": "__row_key", "kind": "sheet_row"}},  # H7 members ride only with update_by_key
    {"input": "tang_ca_upload", "sheet": "Biểu mẫu", "mode": "fill",
     "set": [{"header": "A", "from": "a"}]},
], ids=["fill-with-key", "fill-with-set"])
def test_a_fill_template_with_h7_members_is_refused(template):
    assert _schema_errors(_report(template))


def test_an_xlsx_fill_template_without_sheet_is_refused():
    """An xlsx ``fill`` needs its ``sheet``. Since 25cead7e (HR-16, a docx ``marker`` template
    has no sheet) the schema's template object no longer requires ``sheet`` — it cannot see
    the sibling ``format`` — so the refusal is pinned where it now lives: the deliverable
    normaliser every report run goes through (``report_delivery/capabilities._template``)."""
    with pytest.raises(ValueError, match="'sheet'"):
        normalize_deliverables(_report({"input": "tang_ca_upload"})["params"])


# ── fetch page_reader ─────────────────────────────────────────────────────────

def test_a_fetch_with_a_page_reader_validates():
    assert _schema_errors(_fetch(access_method="device_recording",
                                 page_reader="facebook-public-post")) == []
    assert _schema_errors(_fetch()) == []  # unchanged without it


@pytest.mark.parametrize("value", ["A", "Facebook", "x", "a_b", "a" * 65, "", 3])
def test_a_page_reader_outside_the_profile_id_pattern_is_refused(value):
    assert _schema_errors(_fetch(page_reader=value))
