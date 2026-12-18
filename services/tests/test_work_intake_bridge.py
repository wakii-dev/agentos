"""Spec work-intake T-12 — ``bridge.render_brief`` (deterministic, ≤12 000 characters).

Rendered from the 10 locked-prototype examples; the output is checked against the
``TeachBrief`` component of ``contracts/openapi/agentos-core.yaml`` (the boundary the
Portal reads) and for the rules: same input ⇒ same text, links host + path only, only
active input files are samples, a cut is visible.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from services.runtime.ai.work_intake import question_bank as qb
from services.runtime.work_intake import bridge, six_ro
from services.runtime.work_intake import examples as wi_examples

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = wi_examples.load()["examples"]
_OPENAPI = yaml.safe_load((ROOT / "contracts" / "openapi" / "agentos-core.yaml").read_text(
    encoding="utf-8"))
TEACH_BRIEF = Draft202012Validator(_OPENAPI["components"]["schemas"]["TeachBrief"])


def _files(example):
    return [{**f, "attachment_id": f"wia_{i:016x}", "status": "active"}
            for i, f in enumerate(example["files"])]


def _render(example, *, askback=None, files=None, story=None, code="OS-0042"):
    story = example["story"] if story is None else story
    files = _files(example) if files is None else files
    form = six_ro.project(title=example["title"], mode=example["mode"], story=story,
                          askback=askback, files=files)
    return bridge.render_brief(code=code, title=example["title"], mode=example["mode"],
                               story=story, askback=askback, six_ro_form=form, files=files)


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: f"ex{e['index']}")
def test_every_example_renders_a_contract_brief(example):
    brief = _render(example)
    TEACH_BRIEF.validate(brief)
    assert brief["name"] == f"OS-0042 · {example['title']}"
    text = brief["description"]
    assert text.startswith(f"Phiếu OS-0042: {example['title']}\nNơi làm: ")
    for i, step in enumerate(example["story"]["steps"], 1):
        assert f"\nBước {i} [" in text
        for k, action in enumerate(step["actions"], 1):
            assert f"  {i}.{k} {action}" in text
    assert [s["file_name"] for s in brief["samples"]] == [
        f["file_name"] for f in example["files"] if f["role"] == "input"]
    assert _render(example) == brief  # deterministic


def test_the_brief_names_the_workplace_with_its_chain():
    ex = EXAMPLES[0]
    kw = dict(code="OS-1", title="t", story=ex["story"], askback=None, files=[],
              six_ro_form=six_ro.project(title="t", mode="office", story=ex["story"],
                                         askback=None, files=[]))
    for mode, name, hub, want in (("lab", "Long Châu", False, "Lab Long Châu"),
                                  ("office", "FPTShop", True, "Khối văn phòng FPTShop"),
                                  ("office", "FPTShop", False, "Khối văn phòng")):
        brief = bridge.render_brief(mode=mode, workplace_chain_name=name, hub=hub, **kw)
        assert f"\nNơi làm: {want}\n" in brief["description"]


def test_the_first_example_reads_like_the_ticket():
    ex = EXAMPLES[0]
    questions = qb.build(mode="office", story=ex["story"], files=ex["files"])
    askback = {"questions": questions, "missing_file_notes": {"s2": "Thiếu file Bravo tháng 12", "s1": ""},
               "answers": [{"question_id": "bank.unknown", "choice": "Dừng lại hỏi tôi"}]}
    text = _render(ex, askback=askback)["description"]
    assert ("Bước 1 [Hệ thống nội bộ · Report FRT · Báo cáo quỹ] — link: "
            "report.frt.vn/report/stockPrice/fafFundReport") in text
    assert "  Đầu vào: BaoCaoQuy_mau.csv, Bravo_TK111_mau.xlsx" in text
    assert "  Kết quả: 3 file chênh lệch; file CL_Thu_ky_truoc.xlsx" in text
    assert "1 lần mỗi tuần, mỗi lần 180 phút ≈ 12 giờ mỗi tháng" in text
    assert "## Cách chạy\nTự động theo lịch: Sáng thứ Hai hằng tuần" in text
    assert ("- Gặp trường hợp chưa từng kể (thiếu số liệu, sai mẫu) thì Oshin số làm gì? "
            "→ Dừng lại hỏi tôi") in text
    assert "## File còn thiếu\n- Bước 1\n- Bước 2: Thiếu file Bravo tháng 12" in text
    assert "- Người quyết định cuối cùng: Trưởng nhóm kế toán đối soát" in text
    assert "Thực trạng hiện nay" not in text  # the step list is rendered once


def test_links_show_host_and_path_only():
    ex = EXAMPLES[0]
    story = {**ex["story"], "steps": [{**ex["story"]["steps"][0],
                                       "access_link": "https://report.frt.vn/r?token=s3cret"}]}
    text = _render(ex, story=story)["description"]
    assert "s3cret" not in text and "link: report.frt.vn/r" in text


def test_only_active_input_files_are_samples():
    ex = EXAMPLES[0]
    files = _files(ex)
    files[0]["status"] = "removed"
    files.append({"attachment_id": "wia_00000000000000aa", "file_name": "ca_phieu.pdf",
                  "role": "input", "step_key": None, "status": "active"})
    brief = _render(ex, files=files)
    assert [(s["file_name"], s["step_key"]) for s in brief["samples"]] == [
        ("Bravo_TK111_mau.xlsx", "s3"), ("ca_phieu.pdf", None)]
    assert "Tệp của cả phiếu: ca_phieu.pdf" in brief["description"]
    assert "BaoCaoQuy_mau.csv" not in brief["description"].split("## Các bước")[1]


def test_an_over_long_brief_is_cut_visibly_within_the_cap():
    ex = EXAMPLES[0]
    steps = [{"key": f"s{i}", "where": "excel_file", "actions": [f"thao tác {i} " + "x" * 280] * 20}
             for i in range(6)]
    brief = _render(ex, story={**ex["story"], "steps": steps})
    TEACH_BRIEF.validate(brief)
    assert len(brief["description"]) <= bridge.MAX_DESCRIPTION
    assert brief["description"].endswith("… (đã cắt bớt; xem đủ ở phiếu OS-0042)")


def test_name_is_capped_and_a_missing_code_falls_back_to_the_title():
    ex = EXAMPLES[0]
    long = {**ex, "title": "T" * 300}
    assert len(_render(long)["name"]) == bridge.MAX_NAME
    assert _render(ex, code=None)["name"] == ex["title"]
