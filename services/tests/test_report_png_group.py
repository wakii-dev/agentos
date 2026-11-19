"""Grouped image deliverable + library ``table_evidence_image@1.2.0`` (#2297): one png per value
of ``split_by``, per-group title / header row / file name, ``max_groups`` over-cap flag.

Real renders (reportlab + pymupdf); the PDF each image was rasterized from is read back as text.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pymupdf
import pytest

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.report_delivery import renderers
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.skills.versioning import infer_bump
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.validator import validate_skill_spec

PACK = Path(report.__file__).parents[1] / "workforce_seed" / "packs" / "library-report.json"
FRAME = pd.DataFrame([
    {"Đơn": "ORD-1", "Mã": "MOCK-A1"}, {"Đơn": "ORD-2", "Mã": "MOCK-B1"},
    {"Đơn": "ORD-1", "Mã": "MOCK-A2"}, {"Đơn": "ORD-3", "Mã": "MOCK-C1"},
])
HEADER = [{"order": "ORD-3", "note": "ghi chú C"}, {"order": "ORD-1", "note": "ghi chú A"},
          {"order": "ORD-2", "note": "ghi chú B"}]
INFO = [{"label": "Ghi chú", "from": "note"}]


def _params(**deliverable) -> dict:
    return {"deliverables": [{"channel": "download", "format": "png", "title": "Sổ {Đơn}",
                              "source_note": "Nguồn mẫu", **deliverable}]}


def _run(params: dict, frame: pd.DataFrame = FRAME, header=HEADER):
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {"header": header}})
    return asyncio.run(report.execute(params, frame, ctx))


def _grouped(**extra) -> dict:
    return {**_params(filename="e-{Đơn}.png", split_by="Đơn", **extra), "header_table": "header"}


@pytest.fixture
def source_pdfs(monkeypatch):
    captured: list[bytes] = []
    real = renderers._pdf_bytes

    def spy(*args, **kwargs):
        captured.append(real(*args, **kwargs))
        return captured[-1]

    monkeypatch.setattr(renderers, "_pdf_bytes", spy)
    return captured


def _text(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        return " ".join(" ".join(page.get_text().split()) for page in document)


def test_one_image_per_group_in_first_appearance_order_with_safe_stable_names(source_pdfs):
    artifact = _run(_grouped(info=INFO, header_key="order"))
    assert [d.filename for d in artifact.deliveries] == ["e-ORD-1.png", "e-ORD-2.png", "e-ORD-3.png"]
    assert all(d.content.startswith(b"\x89PNG") for d in artifact.deliveries)
    assert artifact.split == {"group_by": "Đơn", "groups": 3, "max_groups": None,
                              "over_cap": False, "values": ["ORD-1", "ORD-2", "ORD-3"]}
    assert artifact.public_dict()["split"]["groups"] == 3


def test_each_image_has_its_own_rows_title_and_header_row(source_pdfs):
    _run(_grouped(info=INFO, header_key="order"))
    first, second, third = (_text(p) for p in source_pdfs)
    assert "Sổ ORD-1" in first and "MOCK-A1" in first and "MOCK-A2" in first
    assert "ghi chú A" in first and "MOCK-B1" not in first and "ghi chú B" not in first
    assert "Sổ ORD-2" in second and "ghi chú B" in second and "MOCK-A1" not in second
    assert "Sổ ORD-3" in third and "ghi chú C" in third


def test_single_group_equals_the_ungrouped_image():
    one = FRAME[FRAME["Đơn"] == "ORD-1"].reset_index(drop=True)
    plain = _run(_params(filename="e-ORD-1.png", title="Sổ ORD-1"), one).deliveries
    grouped = _run(_grouped(title="Sổ ORD-1"), one, header=[HEADER[1]]).deliveries
    assert len(plain) == len(grouped) == 1
    assert plain[0].content == grouped[0].content


@pytest.mark.parametrize("unset", [{}, {"max_groups": 5}])
def test_unset_group_params_leave_the_single_image_untouched(unset):
    base = _run(_params(filename="e.png", title="T"))
    other = _run(_params(filename="e.png", title="T", **unset))
    assert [d.content for d in base.deliveries] == [d.content for d in other.deliveries]
    assert base.split is None and "split" not in base.public_dict()
    assert len(base.deliveries) == 1


def test_over_the_cap_renders_nothing_and_says_so(source_pdfs):
    artifact = _run(_grouped(max_groups=2, info=INFO, header_key="order"))
    assert artifact.deliveries == () and source_pdfs == []
    assert artifact.split["over_cap"] is True
    assert (artifact.split["groups"], artifact.split["max_groups"]) == (3, 2)
    assert artifact.public_dict()["split"]["over_cap"] is True
    at_cap = _run(_grouped(max_groups=3, info=INFO, header_key="order"))
    assert len(at_cap.deliveries) == 3 and at_cap.split["over_cap"] is False


def test_header_row_of_a_group_must_exist_exactly_once():
    missing = [h for h in HEADER if h["order"] != "ORD-2"]
    with pytest.raises(OperationError, match="ORD-2"):
        _run(_grouped(info=INFO, header_key="order"), header=missing)
    with pytest.raises(OperationError, match="2 rows"):
        _run(_grouped(info=INFO, header_key="order"), header=[*HEADER, HEADER[0]])
    with pytest.raises(OperationError, match="no column"):
        _run(_grouped(info=INFO, header_key="nope"))


def test_bad_group_options_fail_loud():
    for bad in ({"max_groups": 0}, {"max_groups": "5"}, {"max_groups": True}, {"max_groups": 501}):
        with pytest.raises(OperationError, match="max_groups"):
            _run(_grouped(**bad))
    with pytest.raises(OperationError, match="requires 'split_by'"):
        _run({**_params(filename="e.png", header_key="order"), "header_table": "header"})
    with pytest.raises(OperationError, match="split_by"):  # filename has no {column}
        _run(_params(filename="e.png", split_by="Đơn"))
    with pytest.raises(OperationError, match="absent"):
        _run(_params(filename="e-{x}.png", split_by="x"))


def test_file_names_are_sanitised_and_clashes_fail_loud():
    frame = pd.DataFrame({"g": ["../a b", "x y", "p/q", "r/q"], "v": [1, 2, 3, 4]})
    names = [d.filename for d in _run(_params(filename="e-{g}.png", split_by="g"),
                                      frame.iloc[:2]).deliveries]
    assert names == ["e-a_b.png", "e-x_y.png"]  # separators / `..` never reach the name
    with pytest.raises(OperationError, match="same file name"):  # both reduce to "q"
        _run(_params(filename="e-{g}.png", split_by="g"), frame.iloc[2:])
    empty = pd.DataFrame({"g": [None, "a"], "v": [1, 2]})
    with pytest.raises(OperationError, match="empty value"):
        _run(_params(filename="e-{g}.png", split_by="g"), empty)


# ── library skill table_evidence_image@1.2.0 ────────────────────────────────

def _version(version: str) -> dict:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    return next(s for s in pack["skills"]
                if s["skill_id"] == "table_evidence_image" and s["version"] == version)


def test_1_2_0_is_a_minor_of_1_1_0_with_the_same_key_and_only_optional_inputs():
    old, new = _version("1.1.0"), _version("1.2.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    contract = lambda e: {i["name"]: i["required"] for i in e["spec"]["inputs"]}  # noqa: E731
    assert contract(new) == {**contract(old), "group_by": False, "max_groups": False,
                             "header_key": False}
    assert new["spec"]["provenance"] == old["spec"]["provenance"]


def test_1_2_0_contract_case_runs_through_the_real_binder_and_interpreter():
    entry = _version("1.2.0")
    case = case_for(entry)
    assert case["params"]["group_by"] == "order_code"
    assert case_trial(entry, case)
    over = copy.deepcopy(case)
    over["params"]["max_groups"] = 1
    over["expect"]["report"]["deliverables"] = []
    assert case_trial(entry, over)  # over cap: no file, not a failure
    bad = copy.deepcopy(case)
    bad["inputs"]["header"] = bad["inputs"]["header"][:1]  # ORD-2 has no header row
    with pytest.raises(Exception, match="ORD-2"):
        case_trial(entry, bad)


def test_1_2_0_without_the_group_params_binds_the_1_1_0_image():
    params = {"columns": ["Mã"], "column_map": [{"as": "Mã", "from": "code"}]}
    old = bind_usage(_version("1.1.0"), params)["operations"][0]["params"]
    new = bind_usage(_version("1.2.0"), params)["operations"][0]["params"]
    extra = {"split_by", "max_groups", "header_key"}
    assert {k: v for k, v in new["deliverables"][0].items() if k not in extra} == old["deliverables"][0]
    assert {k: v for k, v in new.items() if k != "deliverables"} == \
        {k: v for k, v in old.items() if k != "deliverables"}
    assert validate_skill_spec(bind_usage(_version("1.2.0"), params)).ok
