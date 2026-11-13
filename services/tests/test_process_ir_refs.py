"""Skill references in teacher text (spec teach-compose-v2 T-29 — D-26, D-36).

``process_ir/refs.py`` is the ONE resolver the topic router (T-34) and the wiring grammar
(T-20) share. These tests pin the three ways to name a skill (letter, folded name, id), the
letter-group rule, the data-value exclusions, ambiguity (never guessed) and purity (no
gateway, no chat store). Pure — no DB, no model.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from services.runtime.ai.process_ir import refs
from services.runtime.ai.process_ir.assemble import upgrade_ir

REFS_FILE = Path(refs.__file__)


def _ir(n_extra: int = 0) -> dict:
    """A 5-skill IR (A…E) plus ``n_extra`` unnamed clean steps (F, G, …)."""
    ir = {
        "ir_version": "2.1",
        "sources": [{"id": "src_don", "letter": "A", "name": "Đọc file đơn hàng"},
                    {"id": "src_ngan_hang", "letter": "B", "name": "Sao kê ngân hàng"}],
        "steps": [{"id": "stp_loc_loi", "letter": "C", "name": "Lọc đơn lỗi", "kind": "clean",
                   "inputs": ["src_don"]},
                  {"id": "stp_doi_soat", "letter": "D", "name": "Đối soát",
                   "kind": "reconcile", "inputs": ["stp_loc_loi", "src_ngan_hang"]}],
        "outputs": [{"id": "out_bao_cao", "letter": "E", "name": "Xuất báo cáo Bảng A",
                     "input": "stp_doi_soat"}],
    }
    prev = "stp_doi_soat"
    for i in range(n_extra):
        sid = f"stp_extra_{i}"
        ir["steps"].append({"id": sid, "kind": "clean", "inputs": [prev]})
        prev = sid
    return upgrade_ir(ir) if n_extra else ir


IR = _ir()


def _ids(text: str, ir: dict = IR) -> tuple[str, ...]:
    return refs.resolve(text, ir).element_ids


# ── letters ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("sửa lại C", ("stp_loc_loi",)),
        ("C sai rồi", ("stp_loc_loi",)),
        ("bước D thiếu cột", ("stp_doi_soat",)),
        ("A → C", ("src_don", "stp_loc_loi")),
        ("A->C", ("src_don", "stp_loc_loi")),
        ("C => D", ("stp_loc_loi", "stp_doi_soat")),
        ("khi có C và B thì D", ("stp_loc_loi", "src_ngan_hang", "stp_doi_soat")),
        ("bước c chưa đúng", ("stp_loc_loi",)),        # cue word ⇒ lower-case letter
        ("kỹ năng d", ("stp_doi_soat",)),
        ("ky nang d", ("stp_doi_soat",)),               # folded cue
        ("c chưa đúng", ()),                            # bare lower-case: not a reference
        ("Z chạy trước", ()),                           # no skill Z
        ("cột Mã đơn bị trùng", ()),                    # no reference at all
    ],
)
def test_letter_references(text, expected):
    assert _ids(text) == expected


@pytest.mark.parametrize(
    "text",
    ['giữ đơn loại = "A"', "lọc hạng 'B'", "Trạng thái «C»", "nhóm = D", "hạng ≥ E",
     'chỉ lấy "B"'],
)
def test_a_letter_written_as_a_data_value_is_not_a_reference(text):
    assert _ids(text) == ()


def test_consecutive_letters_are_a_group_with_one_span():
    res = refs.resolve("AB rồi C", IR)
    assert res.element_ids == ("src_don", "src_ngan_hang", "stp_loc_loi")
    assert res.groups == (("src_don", "src_ngan_hang"), ("stp_loc_loi",))
    a, b, _ = res.refs
    assert (a.start, a.end) == (b.start, b.end) == (0, 2) and a.group == b.group


@pytest.mark.parametrize("token", ["AC", "CA", "OK", "CK", "VAT", "BD", "ABZ"])
def test_non_consecutive_or_unknown_capitals_are_not_a_group(token):
    """Finance abbreviations (CK = chuyển khoản, VAT, OK) never read as skills (AD-C5B-2)."""
    assert _ids(f"{token} chạy trước") == ()


def test_a_multi_letter_skill_letter_wins_over_the_group_reading():
    big = _ir(n_extra=24)  # 5 + 24 = 29 skills ⇒ letters A … AC
    letters = {e.letter: e.element_id for e in refs.skill_entries(big)}
    assert "AB" in letters
    assert _ids("sửa AB", big) == (letters["AB"],)


# ── names and ids ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Lọc đơn lỗi chưa bỏ đơn huỷ", ("stp_loc_loi",)),
        ("lọc đơn lỗi", ("stp_loc_loi",)),
        ("LOC DON LOI sai", ("stp_loc_loi",)),             # case + accents folded
        ("phần đối soát lệch", ("stp_doi_soat",)),
        ("đối-soát lệch", ("stp_doi_soat",)),               # punctuation folds to space
        ("lọc đơn", ()),                                    # partial name: not a reference
        ("stp_doi_soat sai", ("stp_doi_soat",)),            # element id
        ("STP_DOI_SOAT sai", ()),                           # ids are case-sensitive
    ],
)
def test_name_and_id_references(text, expected):
    assert _ids(text) == expected


def test_a_letter_inside_a_matched_name_is_part_of_the_name():
    res = refs.resolve("Xuất báo cáo Bảng A thiếu cột", IR)
    assert [(r.element_id, r.by) for r in res.refs] == [("out_bao_cao", refs.RefBy.NAME)]


def test_two_skills_with_the_same_name_are_ambiguous_never_guessed():
    ir = _ir()
    ir["steps"][0]["name"] = "Đối soát"
    res = refs.resolve("đối soát sai", ir)
    assert res.refs == ()
    assert len(res.ambiguous) == 1
    assert set(res.ambiguous[0].candidates) == {"stp_loc_loi", "stp_doi_soat"}


def test_a_letter_held_by_two_elements_is_ambiguous():
    ir = _ir()
    ir["steps"][1]["letter"] = "C"  # corrupt IR: two C
    res = refs.resolve("sửa C", ir)
    assert res.refs == () and set(res.ambiguous[0].candidates) == {"stp_loc_loi",
                                                                   "stp_doi_soat"}


def test_references_come_in_text_order_with_original_spans():
    text = "Đối soát lấy từ C và stp_loc_loi"
    res = refs.resolve(text, IR)
    assert [r.by for r in res.refs] == [refs.RefBy.NAME, refs.RefBy.LETTER, refs.RefBy.ID]
    assert [text[r.start:r.end] for r in res.refs] == ["Đối soát", "C", "stp_loc_loi"]
    assert res.element_ids == ("stp_doi_soat", "stp_loc_loi")


def test_only_skill_sections_are_referenceable():
    ir = _ir()
    ir["approvals"] = [{"id": "apr_duyet", "name": "Duyệt chênh lệch",
                        "before_step": "stp_doi_soat"}]
    ir["params"] = [{"id": "prm_ky", "name": "Kỳ đối chiếu"}]
    assert _ids("apr_duyet hoặc Duyệt chênh lệch hoặc prm_ky", ir) == ()


def test_an_element_without_letter_is_named_by_name_or_id_only():
    ir = _ir()
    del ir["steps"][0]["letter"]
    assert _ids("sửa C", ir) == ()
    assert _ids("sửa lọc đơn lỗi", ir) == ("stp_loc_loi",)


# ── wiring operands ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("C", ("stp_loc_loi",)),
        (" AB ", ("src_don", "src_ngan_hang")),
        ("Đối soát", ("stp_doi_soat",)),
        ("stp_doi_soat", ("stp_doi_soat",)),
        ("C và D", ()),          # two operands — the grammar splits first
        ("bảng C", ()),          # names a skill only in part of the operand
        ("Z", ()),
        ("", ()),
    ],
)
def test_resolve_token_covers_the_whole_operand(token, expected):
    assert refs.resolve_token(token, IR) == expected


def test_resolve_token_refuses_an_ambiguous_operand():
    ir = _ir()
    ir["steps"][0]["name"] = "Đối soát"
    assert refs.resolve_token("Đối soát", ir) == ()


def test_letters_of_and_entries_follow_proposal_order():
    assert [e.letter for e in refs.skill_entries(IR)] == ["A", "B", "C", "D", "E"]
    assert refs.letters_of(["stp_doi_soat", "src_don"], IR) == ("D", "A")
    with pytest.raises(KeyError):
        refs.letters_of(["nope"], IR)


def test_resolution_is_deterministic():
    text = "AB rồi C; khi có C và B thì Đối soát"
    assert refs.resolve(text, IR) == refs.resolve(text, IR)


# ── purity (exit gate: refs.py does not import the gateway) ─────────────────


def test_refs_imports_no_gateway_no_chat_store_no_io():
    tree = ast.parse(REFS_FILE.read_text("utf-8"))
    imported = {(n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    banned = ("llm", "gateway", "teams_chat_store", "psycopg", "requests", "httpx")
    assert not [m for m in imported if any(b in m for b in banned)], imported
    assert len(REFS_FILE.read_text("utf-8").splitlines()) <= 500
