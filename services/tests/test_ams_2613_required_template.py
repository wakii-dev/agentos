"""T-3 of spec ams-sr-data-export (#2613, R-3): the two intake skills a «xuất data» ticket needs.

* ``ams_ticket_required_check@1.3.0`` — + ``source = template_attachment``: the field is present
  when the ticket has at least one template file attached (xlsx / xls / csv or PNG / JPEG, by
  file-name extension or mime type). Every other source gives the 1.2.0 output, so the version is
  a minor bump and 1.2.0 stays shipped for the usages that pin it.
* ``ams_use_case_detect@1.1.0`` — + extracted field ``export_rule`` (verbatim, empty when absent).

Run through the SAME binder + interpreter a workflow uses (no DB, no model: the extract op runs
in trial mode). Synthetic, PII-free tickets only.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.specs.interpreter import Interpreter
from services.runtime.workforce_seed import load_pack
from services.runtime.workforce_seed.skill_library import validate_library_entries

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
LIB = PACKS / "library-ams-intake.json"
CHECK, DETECT = "ams_ticket_required_check", "ams_use_case_detect"

#: The four rows R-3 asks of each «xuất data» use case (T-5 ships them in ams_required_fields;
#: the patterns here are synthetic, folded like the table's).
EXPORT = [
    {"use_case": "UC-XUAT", "field": "export_purpose", "label": "mục đích xuất dữ liệu",
     "pattern": "muc\\s*dich", "source": "text"},
    {"use_case": "UC-XUAT", "field": "export_period", "label": "thời gian cần xuất",
     "pattern": "thoi\\s*gian|tu\\s*ngay", "source": "text"},
    {"use_case": "UC-XUAT", "field": "export_rule", "label": "rule lấy data",
     "pattern": "rule|dieu\\s*kien", "source": "text"},
    {"use_case": "UC-XUAT", "field": "export_template", "label": "template file hoặc ảnh",
     "pattern": "", "source": "template_attachment"},
]
XLSX = {"filename": "mau.xlsx",
        "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
FULL_TEXT = "Mục đích: báo cáo. Thời gian: tháng 10. Điều kiện: đơn đã huỷ."


def _lib() -> list[dict]:
    return json.loads(LIB.read_text("utf-8"))["skills"]


def _entry(skill_id: str, version: str) -> dict:
    return next(e for e in _lib() if e["skill_id"] == skill_id and e["version"] == version)


def _run(version: str, rows: list[dict]) -> list[dict]:
    spec = bind_usage(_entry(CHECK, version), {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame(rows)}, extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["rows_derived"].to_dict("records")


def _ticket(attachments=None, description: str = FULL_TEXT, **row) -> dict:
    base = {"use_case": "UC-XUAT", "required": EXPORT, "summary": "Xin xuất data",
            "description": description, "comments": None, "attachments": attachments,
            "provided": None, "agent_comment_times": []}
    return {**base, **row}


# ── the pack ships both versions ────────────────────────────────────────────────


def test_pack_loads_and_ships_the_new_and_the_pinned_versions():
    pack = load_pack(str(LIB))  # the ONE pack loader (schema + library checks)
    assert pack["pack_version"] == "1.13.0"  # #2938: ask_text@1.2.0; #2830: ams_reply_opinion; #2841: 1.11.0; #2681: route@1.3.0; #2618: route@1.2.2 (1.8.0 = #2688)
    pairs = {(e["skill_id"], e["version"])
             for e in validate_library_entries(json.loads(LIB.read_text("utf-8")))}
    # new versions + the ones W1-01 / W2 / fragments still pin (moved in T-5, not here)
    assert {(CHECK, "1.3.0"), (CHECK, "1.2.0"), (DETECT, "1.1.0"), (DETECT, "1.0.0")} <= pairs
    for sid, ver in [(CHECK, "1.3.0"), (DETECT, "1.1.0")]:
        e = _entry(sid, ver)
        assert (e["status"], e["credential"], e["delegation_level"], e["parameters"]) == \
            ("published", "none", "L0", [])


def test_old_versions_listed_first_so_the_first_match_readers_stay_on_them():
    """``_ams_required_check.required_check`` and #2333 tests read the FIRST entry of the id."""
    ids = [(e["skill_id"], e["version"]) for e in _lib()]
    assert ids.index((CHECK, "1.2.0")) < ids.index((CHECK, "1.3.0"))
    assert ids.index((DETECT, "1.0.0")) < ids.index((DETECT, "1.1.0"))


# ── ams_ticket_required_check@1.3.0: source template_attachment ─────────────────


@pytest.mark.parametrize("attachment", [
    XLSX,
    {"filename": "mau.XLS", "mime_type": ""},
    {"filename": "mau.csv", "mime_type": "text/csv"},
    {"filename": "khong-duoi", "mime_type": "text/csv"},
    {"filename": "chup.png", "mime_type": "image/png"},
    {"filename": "chup.JPG", "mime_type": ""},
    {"filename": "chup.jpeg", "mime_type": "image/jpeg"},
    {"filename": "x", "mime_type": "application/vnd.ms-excel"},
])
def test_a_template_file_or_image_counts(attachment):
    out = _run("1.3.0", [_ticket(attachments=[{"filename": "a.pdf",
                                               "mime_type": "application/pdf"}, attachment])])[0]
    assert (out["has_template"], out["complete"], out["missing_list"], out["invalid_sources"]) == \
        (1, 1, [], [])


@pytest.mark.parametrize("attachments", [
    None, [],
    [{"filename": "a.pdf", "mime_type": "application/pdf"}],
    [{"filename": "a.docx", "mime_type":
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}],
    [{"filename": "a.heic", "mime_type": "image/heic"}],
    [{"filename": "a.mp4", "mime_type": "video/mp4"}],
    [{"filename": "mau.xlsx.pdf", "mime_type": "application/pdf"}],
])
def test_no_template_file_is_missing(attachments):
    out = _run("1.3.0", [_ticket(attachments=attachments)])[0]
    assert (out["has_template"], out["complete"]) == (0, 0)
    assert out["missing_list"] == ["template file hoặc ảnh"]


def test_rule_and_template_missing_are_both_reported_in_one_sentence():
    """R-3: all four checked in one pass; ③ + ④ missing ⇒ ONE sentence naming both."""
    out = _run("1.3.0", [_ticket(description="Mục đích: báo cáo. Thời gian: tháng 10.")])[0]
    assert out["missing_list"] == ["rule lấy data", "template file hoặc ảnh"]
    assert out["missing_sentence"] == ("Requester chưa cung cấp đủ thông tin trên ticket, còn "
                                       "thiếu: rule lấy data, template file hoặc ảnh.")


def test_a_template_given_by_the_run_counts_like_any_provided_field():
    out = _run("1.3.0", [_ticket(provided={"export_template": "minio://b/mau.xlsx"})])[0]
    assert (out["has_template"], out["complete"]) == (0, 1)


def test_the_pinned_1_2_0_does_not_know_the_new_source():
    """Why 1.3.0 is a new version: 1.2.0 flags template_attachment as an unknown source."""
    out = _run("1.2.0", [_ticket(attachments=[XLSX])])[0]
    assert out["invalid_sources"] == ["export_template"]
    assert out["missing_list"] == ["template file hoặc ảnh"]


def _shipped_case(skill_id: str, version: str) -> dict:
    case = case_for({"skill_id": skill_id, "version": version})
    assert case is not None, f"{skill_id}@{version} has no shipped contract case"
    return case


def test_every_other_source_gives_the_1_2_0_output():
    """Same input ⇒ same columns + values as 1.2.0, only has_template added (minor bump)."""
    rows = _shipped_case(CHECK, "1.2.0")["inputs"]["rows"] + [
        _ticket(required=[{**r, "use_case": "UC-XUAT"} for r in EXPORT[:3]],
                attachments=[XLSX], comments=[{"body": "Điều kiện: đơn huỷ"}]),
        _ticket(required=[{"use_case": "UC-XUAT", "field": "x", "label": "lạ", "pattern": "",
                           "source": "khac"}]),
    ]
    old, new = _run("1.2.0", copy.deepcopy(rows)), _run("1.3.0", copy.deepcopy(rows))
    for o, n in zip(old, new, strict=True):
        n = dict(n)
        assert n.pop("has_template") in (0, 1)
        assert json.dumps(o, default=str, sort_keys=True) == \
            json.dumps(n, default=str, sort_keys=True)


def test_1_3_0_passes_the_1_2_0_contract_case():
    case = {**_shipped_case(CHECK, "1.2.0"), "version": "1.3.0"}
    assert case_trial(_entry(CHECK, "1.3.0"), case)


def test_1_3_0_contract_case_with_a_template_row():
    entry = _entry(CHECK, "1.3.0")
    case = {"skill_id": CHECK, "version": "1.3.0", "params": {},
            "inputs": {"rows": [_ticket(attachments=[XLSX]), _ticket(attachments=None)]},
            "expect": {"rows_derived": [
                {"has_rules": 1, "has_template": 1, "complete": 1, "missing_list": []},
                {"has_rules": 1, "has_template": 0, "complete": 0,
                 "missing_list": ["template file hoặc ảnh"]}]},
            "refuse": [{"params": {"derivations": []},
                        "match": "not inputs declared by the definition"}]}
    assert case_trial(entry, case)


# ── ams_use_case_detect@1.1.0: + export_rule ────────────────────────────────────


def _fields(version: str) -> list[dict]:
    return _entry(DETECT, version)["spec"]["operations"][0]["params"]["fields"]


def test_detect_adds_export_rule_after_export_period_and_nothing_else():
    old, new = _fields("1.0.0"), _fields("1.1.0")
    names = [f["name"] for f in new]
    assert names.count("export_rule") == 1
    assert names.index("export_rule") == names.index("export_period") + 1
    rule = new[names.index("export_rule")]
    assert rule["type"] == "string" and "nguyên văn" in rule["instruction"]
    assert [f for f in new if f["name"] != "export_rule"] == old
    a, b = copy.deepcopy(_entry(DETECT, "1.0.0")), copy.deepcopy(_entry(DETECT, "1.1.0"))
    for e in (a, b):
        e.pop("version")
        e["spec"]["operations"][0]["params"].pop("fields")
    assert a == b  # same mission / inputs / outputs / acceptance: only the field list grew


def test_detect_1_1_0_passes_the_1_0_0_contract_case():
    case = {**_shipped_case(DETECT, "1.0.0"), "version": "1.1.0"}
    assert case_trial(_entry(DETECT, "1.1.0"), case)
