"""Spec ``kb-chat-clarify-pick`` R-6, R-7 — a long table reaches the composer with the
row that answers; any reduction is reported, never silent.

The fixture has the SHAPE of the real dev passage (kb_chunk 4212, "Chính sách khám
sức khoẻ cấp nhân viên 2026"): 3759 chars, merged cells written twice, and the row
"Hạn mức khám" at character ~2259 — past the old 1600-char head cut.
"""
from __future__ import annotations

from types import SimpleNamespace

from services.runtime.ai import kb_answer_prompt as prompt
from services.runtime.ai import kb_chunk_fit as fit_mod

HEADER = "|Stt||Nội dung||Thông tin chi tiết|"
SEPARATOR = "|---|---|---|---|---|"


def _row(n: int, label: str, body: str) -> str:
    # python-docx writes a merged cell once per grid column: every cell appears twice.
    return f"|{n}|{label}|{label}|{body}|{body}|"


def _hdm_table() -> str:
    rows = [
        _row(1, "Đối tượng", "CBNV ký HĐLĐ chính thức tính đến ngày 31/08/2026. " * 3),
        _row(2, "Địa điểm khám", "Khám tập trung tại Hồ Chí Minh, Hà Nội, Đà Nẵng. " * 12),
        _row(3, "Danh mục khám", "Khám tổng quát các chuyên khoa, X-quang phổi. " * 6),
        _row(4, "Hạn mức khám", "Tối đa 700.000 đồng/người"),
        _row(5, "Thông tin xuất hóa đơn", "Người mua hàng: Tên CBNV, mã số thuế. " * 14),
    ]
    return "\n".join([HEADER, SEPARATOR, *rows])


def test_the_fixture_has_the_real_shape():
    table = _hdm_table()
    assert prompt.MAX_CHUNK_CHARS < table.index("700.000") < len(table)
    assert prompt.MAX_CHUNK_CHARS < len(table) <= prompt.MAX_TABLE_CHUNK_CHARS


def test_a_table_over_the_prose_cap_is_handed_over_whole():
    table = _hdm_table()
    fit = fit_mod.fit_chunk(table, question="hạn mức khám",
                            head_cap=prompt.MAX_CHUNK_CHARS,
                            table_cap=prompt.MAX_TABLE_CHUNK_CHARS)
    assert fit.text == table and not fit.cut
    block = prompt.build_context_block([{"chunk_id": 4212, "text": table}])
    assert "Tối đa 700.000 đồng/người" in block  # old head cut: absent


def test_prose_keeps_the_head_cut_and_reports_it():
    prose = "Điều khoản nghỉ phép năm. " * 200
    cuts: list[dict[str, int]] = []
    block = prompt.build_context_block([{"chunk_id": 7, "text": prose}], "nghỉ phép", cuts)
    assert cuts == [{"chunk_id": 7, "kept": prompt.MAX_CHUNK_CHARS, "total": len(prose)}]
    assert prose[: prompt.MAX_CHUNK_CHARS] in block
    assert prose[: prompt.MAX_CHUNK_CHARS + 30] not in block


def test_an_untouched_passage_reports_nothing():
    cuts: list[dict[str, int]] = []
    prompt.build_context_block([{"chunk_id": 1, "text": "ngắn"}, {"chunk_id": 2, "text": _hdm_table()}],
                               "hạn mức", cuts)
    assert cuts == []


def _huge_table() -> str:
    rows = [_row(i, f"Mục số {i}", f"Nội dung chung của mục {i}. " * 40) for i in range(1, 30)]
    rows.insert(17, _row(18, "Hạn mức khám", "Tối đa 700.000 đồng/người"))
    return "\n".join([HEADER, SEPARATOR, *rows])


def test_an_over_cap_table_keeps_header_and_the_rows_that_match_the_question():
    table = _huge_table()
    assert len(table) > prompt.MAX_TABLE_CHUNK_CHARS
    cuts: list[dict[str, int]] = []
    block = prompt.build_context_block([{"chunk_id": 9, "text": table}],
                                       "hạn mức khám là bao nhiêu", cuts)
    assert HEADER in block and SEPARATOR in block
    assert "Tối đa 700.000 đồng/người" in block
    assert "dòng khác của bảng không hiển thị" in block
    assert cuts and cuts[0]["chunk_id"] == 9 and cuts[0]["total"] == len(table)
    assert cuts[0]["kept"] <= prompt.MAX_TABLE_CHUNK_CHARS


def test_a_reduced_table_never_contains_a_half_row():
    table = _huge_table()
    original_rows = set(table.split("\n"))
    fit = fit_mod.fit_chunk(table, question="hạn mức khám", head_cap=1600, table_cap=4000)
    body = [line for line in fit.text.split("\n") if not line.startswith("…")]
    assert fit.cut and len(fit.text) <= 4000
    assert all(line in original_rows for line in body)  # every kept line is a whole original row


def test_rows_are_ranked_by_shared_words_then_shorter_first():
    rows = [_row(1, "Mục A", "chung " * 300), _row(2, "Hạn mức khám", "700.000"),
            _row(3, "Mục C", "chung " * 300)]
    table = "\n".join([HEADER, SEPARATOR, *rows])
    fit = fit_mod.fit_chunk(table, question="hạn mức khám", head_cap=100, table_cap=len(HEADER) + 700)
    assert "700.000" in fit.text


def test_when_no_row_fits_the_table_falls_back_to_a_plain_cut():
    table = "\n".join([HEADER, SEPARATOR, _row(1, "Mục", "x " * 3000)])
    fit = fit_mod.fit_chunk(table, question="", head_cap=100, table_cap=500)
    assert fit.cut and len(fit.text) == 500


def test_cuts_reach_the_turn_trace_only_when_something_was_reduced():
    """R-7: ``compose.cut_chunks`` is present after a reduction and absent otherwise."""
    from services.runtime.ai import kb_turn_trace as trace_mod

    outcome = SimpleNamespace(kind="answered", reason=None)
    cut = trace_mod.TurnTrace()
    prompt.build_context_block([{"chunk_id": 9, "text": _huge_table()}], "hạn mức", cut.cut_chunks)
    cut.note_compose(outcome)
    (entry,) = cut.to_dict()["compose"]["cut_chunks"]
    assert entry["chunk_id"] == 9 and entry["kept"] <= prompt.MAX_TABLE_CHUNK_CHARS < entry["total"]

    clean = trace_mod.TurnTrace()
    prompt.build_context_block([{"chunk_id": 1, "text": "ngắn"}], "x", clean.cut_chunks)
    clean.note_compose(outcome)
    assert "cut_chunks" not in clean.to_dict()["compose"]


def test_the_prose_cap_and_pool_ceiling_are_unchanged():
    assert prompt.MAX_CHUNK_CHARS == 1600
    assert prompt.MAX_CONTEXT_CHARS == prompt.MAX_CHUNK_CHARS * prompt.MAX_CONTEXT_CHUNKS
