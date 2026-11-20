"""Pack generator text (R2 finding, factory T-2): every workflow is described differently.

The generator used to give every workflow the same placeholder description, so the
generated intent example taken from its first sentence (``intent.examples``) was the
same text for every workflow. Descriptions now come from the template's use-case
columns (named in ``_pack_from_template_config.json``), else the workflow's own name +
steps; two equal descriptions fail the build. No DB, no network, no model.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import pack_from_template as cli  # noqa: E402

DRAFTS = sorted(cli.DRAFT_DIR.glob("[!_]*.json"))


def _workflows() -> list[dict]:
    return [wf for path in DRAFTS
            for wf in json.loads(path.read_text(encoding="utf-8"))["workflows"]]


def test_no_two_generated_workflows_share_a_description():
    workflows = _workflows()
    # Wave L OQ-WLhr-2: HR-05 is a kb_chat answer, no workflow; + INC-21.1, + SR-22.3 (#2077)
    # + wf_ams_access_grant (#2167 R-6: the per-system grant child of SR-10.1)
    # - wf_ams_inc_19_1 (#2219: INC-19.1 left the W3 draft for a hand-written W2 fragment)
    # - wf_ams_inc_13_1 (#2293: INC-13.1 left the W3 draft for a hand-written W2 fragment)
    # - wf_ams_inc_06_1 (#2025: INC-06.1 left the W4 draft for a hand-written W2 fragment)
    assert len(workflows) == 67
    descriptions = [wf["description"] for wf in workflows]
    assert len(set(descriptions)) == len(descriptions)
    assert not [d for d in descriptions if "Tenant theo template" in d]


def test_no_two_generated_workflows_share_their_description_intent_example():
    """The text the router actually learns from a description (its first sentence) is
    distinct per workflow — the property the shared placeholder broke."""
    from services.runtime.intent.examples import workflow_example_texts

    sentences = []
    for wf in _workflows():
        with_desc = workflow_example_texts(wf["name"], wf["description"])["workflow"]
        name_only = set(workflow_example_texts(wf["name"])["workflow"])
        sentences.append(tuple(t for t in with_desc if t not in name_only))
    assert all(len(s) == 1 for s in sentences)
    assert len(set(sentences)) == len(sentences)


def test_description_comes_from_the_use_case_columns_then_the_steps():
    text = {"summary": ["Lỗi hoàn tất đơn", "- Thiếu phiếu: - COD - Thẻ"],
            "details": [("Từ khoá", "phiếu thu; COD"), ("Kết quả", "None")]}
    rows = [{"skill": "Đọc ticket"}, {"skill": "Gắn nhãn"}]
    assert build.describe_workflow("Quy trình A", rows, text, "Lịch hằng ngày") == (
        "Lỗi hoàn tất đơn – Thiếu phiếu: COD, Thẻ. Từ khoá: phiếu thu; COD. "
        "Kích hoạt: Lịch hằng ngày.")
    # no use-case row, or one that only repeats the name ⇒ the name + its own steps
    assert build.describe_workflow("Quy trình A", rows, None) == \
        "Quy trình A: Đọc ticket, Gắn nhãn."
    assert build.describe_workflow("Quy trình A", rows, {"summary": ["quy trình A", ""],
                                                         "details": []}) == \
        "Quy trình A: Đọc ticket, Gắn nhãn."


def test_two_workflows_with_the_same_description_fail_the_build():
    packs = {"p1": {"workflows": [{"id": "wf_a", "description": "Cùng một câu."}]},
             "p2": {"workflows": [{"id": "wf_b", "description": "Cùng một câu."}]}}
    with pytest.raises(build.BuildError, match="wf_a and wf_b"):
        build._check_distinct_descriptions(packs)
