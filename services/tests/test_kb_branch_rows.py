"""#2889 — a case named by a TABLE ROW KEY (``kb_branch_rows``).

CI 2026-12-09 (3/3): "CBQL hỗ trợ mỗi lần sinh con" was answered "Công ty hỗ trợ nhân
viên nữ 3.200.000 đồng…" from another document while the admitted pool held the row
``| CBQL | 5.000.000 đồng |``: the case rule read headings only, so the pool was not
narrowed and the subject check never ran.

The pool below has the SHAPE of that turn's admitted pool (a table document, a
by-gender document of two sections, a dossier document); the documents and figures
are synthetic. Pure functions over hit dicts — no DB, no model.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_branch_rows as rows
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai import kb_verify_subject as subject
from services.runtime.ai import kb_verify_table as table
from services.runtime.ai.kb_answer_verify import verify_answer

T_TABLE = "Mức hỗ trợ sinh con theo đối tượng"
T_GENDER = "Chế độ khi sinh con theo giới tính"
T_DOSSIER = "Hồ sơ và thời hạn đề nghị chế độ"


def _hit(chunk_id, document_id, title, path, text, score) -> dict:
    return {"chunk_id": chunk_id, "section_id": chunk_id + 1000, "document_id": document_id,
            "title": title, "section_path": f"{title} › {path}", "text": text, "score": score}


TABLE = _hit(11, 1, T_TABLE, "Điều 2", (
    "## Điều 2. Mức hỗ trợ sinh con\n"
    "Mức hỗ trợ cho mỗi lần sinh con theo chức danh như sau:\n\n"
    "| Đối tượng | Mức hỗ trợ |\n|---|---|\n"
    "| Phó phòng/ASM trở lên | 9.000.000 đồng |\n"
    "| CBQL | 4.000.000 đồng |\n"
    "| CBNV văn phòng | 1.500.000 đồng |"), 0.95)
SCOPE = _hit(10, 1, T_TABLE, "Điều 1", (
    "## Điều 1. Phạm vi\nQuy định này áp dụng cho cán bộ nhân viên chính thức."), 0.60)
FEMALE = _hit(21, 2, T_GENDER, "Điều 1", (
    "## Điều 1. Nhân viên nữ sinh con\n"
    "1. Nhân viên nữ sinh con được nghỉ thai sản 6 tháng.\n"
    "2. Công ty hỗ trợ nhân viên nữ 2.700.000 đồng cho mỗi lần sinh."), 0.90)
MALE = _hit(22, 2, T_GENDER, "Điều 2", (
    "## Điều 2. Nhân viên nam có vợ sinh con\n"
    "1. Vợ sinh thường: nhân viên nam được nghỉ 6 ngày làm việc.\n"
    "2. Công ty hỗ trợ nhân viên nam 700.000 đồng cho mỗi lần vợ sinh."), 0.85)
DOSSIER = _hit(31, 3, T_DOSSIER, "Mục 1", (
    "## Mục 1. Chế độ sinh con của nhân viên nữ\n\n"
    "1. Hồ sơ gồm: đơn đề nghị, bản sao giấy chứng sinh của con.\n"
    "2. Hồ sơ nộp trong 20 ngày làm việc kể từ ngày đi làm lại."), 0.55)
POOL = [TABLE, FEMALE, MALE, SCOPE, DOSSIER]

Q_CBQL = "CBQL hỗ trợ mỗi lần sinh con"
WRONG = ("Công ty hỗ trợ nhân viên nữ 2.700.000 đồng cho mỗi lần sinh. [c:21]\n"
         "Công ty hỗ trợ nhân viên nam 700.000 đồng cho mỗi lần vợ sinh. [c:22]")
RIGHT = "CBQL được hỗ trợ 4.000.000 đồng cho mỗi lần sinh con. [c:11]"


def _ids(hits) -> list[int]:
    return [h["chunk_id"] for h in hits]


def test_keyed_tables_read_the_first_column_as_the_row_key():
    (keyed,) = table.keyed_tables(TABLE)
    assert keyed.keys == ("Phó phòng/ASM trở lên", "CBQL", "CBNV văn phòng")
    assert keyed.header == ("Đối tượng", "Mức hỗ trợ")
    assert "mỗi lần sinh con theo chức danh" in keyed.intro
    assert table.keyed_tables(FEMALE) == []


def test_question_naming_a_row_key_drops_the_rival_document():
    """The CI pool: the by-gender document answers the same question for another
    audience and never mentions "CBQL" ⇒ dropped; the table's own document stays, and
    so does the dossier document (off the topic ⇒ neutral)."""
    case = rows.named_case(POOL, question=Q_CBQL)
    assert case is not None
    assert case.labels == ("CBQL",)
    assert (case.documents, case.rival_documents) == (frozenset({1}), frozenset({2}))
    assert _ids(rows.narrow(POOL, case)) == [11, 10, 31]
    # …and that is what the cascade's ONE case step hands the composer.
    decided = clarify.decide(POOL, question=Q_CBQL)
    assert decided.narrowed is not None and _ids(decided.narrowed) == [11, 10, 31]


def test_answer_from_another_audience_is_a_subject_mismatch():
    """The wrong answer of CI 2026-12-09 — every figure in a cited chunk, both
    sentences cited — is now refused; red when the row case is taken out of
    ``subject_offences`` (the verifier then says ``ok``)."""
    result = verify_answer(WRONG, POOL, question=Q_CBQL)
    assert (result.ok, result.reason) == (False, subject.REASON_SUBJECT_MISMATCH)
    assert len(result.offending) == 2
    assert verify_answer(RIGHT, POOL, question=Q_CBQL).ok
    both = RIGHT + "\nQuy định này áp dụng cho cán bộ nhân viên chính thức. [c:10]"
    assert verify_answer(both, POOL, question=Q_CBQL).ok  # same document ⇒ legal


@pytest.mark.parametrize("question, label", [
    # one "/"-alternative of the key, said whole
    ("Phó phòng sinh con được hỗ trợ bao nhiêu", "Phó phòng/ASM trở lên"),
    # the question arrives with abbreviations expanded (normalize_query: cbnv)
    ("cán bộ nhân viên văn phòng sinh con được hỗ trợ bao nhiêu", "CBNV văn phòng"),
    ("cbql sinh con duoc ho tro bao nhieu", "CBQL"),  # typed without marks
])
def test_key_forms_the_question_may_say(question, label):
    case = rows.named_case(POOL, question=question)
    assert case is not None and case.labels == (label,)
    assert not verify_answer(WRONG, POOL, question=question).ok


def test_row_case_beats_heading_words_of_the_same_phrase():
    """"cán bộ nhân viên văn phòng" says the row key whole; its words "nhân viên" are
    also the by-gender headings' words. Read as heading words they narrowed the pool
    to the OTHER document and dropped the row (replay of the CI pool)."""
    question = "cán bộ nhân viên văn phòng sinh con được hỗ trợ bao nhiêu"
    decided = clarify.decide(POOL, question=question)
    assert decided.narrowed is not None and _ids(decided.narrowed) == [11, 10, 31]
    answer = "CBNV văn phòng được hỗ trợ 1.500.000 đồng cho mỗi lần sinh con. [c:11]"
    assert verify_answer(answer, POOL, question=question).ok


@pytest.mark.parametrize("question", [
    "Mức hỗ trợ sinh con là bao nhiêu?",                    # names no audience
    "nhân viên nữ sinh con được hỗ trợ bao nhiêu",          # an audience no row keys
    "nhân viên văn phòng sinh con hỗ trợ bao nhiêu",        # only PART of a key: doubt
    "ASM sinh con được hỗ trợ bao nhiêu",                   # part of an alternative
    "CBQL nộp hồ sơ trong bao nhiêu ngày làm việc",         # the table is off this topic
    "CBQL",                                                 # no topic to compete on
    "",
])
def test_no_row_case_without_evidence(question):
    """Must-still-answer controls: nothing is narrowed and nothing is flagged."""
    assert rows.named_case(POOL, question=question) is None
    assert rows.narrow_named(POOL, question=question) is None
    assert rows.off_case_ids(POOL, question=question) == frozenset()


def test_female_control_still_verifies():
    question = "nhân viên nữ sinh con được hỗ trợ bao nhiêu"
    answer = "Công ty hỗ trợ nhân viên nữ 2.700.000 đồng cho mỗi lần sinh. [c:21]"
    assert verify_answer(answer, POOL, question=question).ok


def test_marked_word_never_names_a_differently_marked_key():
    """"nghỉ phép năm" must not name the row "Nam" (folding merges them)."""
    by_gender = _hit(41, 4, "Ngày nghỉ phép theo giới tính", "Điều 1", (
        "## Điều 1. Ngày nghỉ phép năm\n\n| Giới tính | Ngày nghỉ phép năm |\n|---|---|\n"
        "| Nam | 12 ngày |\n| Nữ | 13 ngày |"), 0.9)
    general = _hit(51, 5, "Nội quy lao động", "Điều 9", (
        "## Điều 9. Nghỉ phép năm\nNgười lao động được nghỉ phép năm 12 ngày."), 0.8)
    pool = [by_gender, general]
    assert rows.named_case(pool, question="nghỉ phép năm được bao nhiêu ngày") is None
    assert rows._named_form("nghỉ phép năm được bao nhiêu ngày", "Nam") == ""
    # typed without the mark it is the key — the folded matching every rule here uses
    assert rows._named_form("nam nghi phep duoc bao nhieu ngay", "Nam") == "Nam"


def test_document_mentioning_the_key_is_neutral():
    """A second document that talks about the same audience is not a rival."""
    other = _hit(61, 6, "Phúc lợi cán bộ quản lý", "Điều 3", (
        "## Điều 3. Hỗ trợ sinh con\nCBQL được hỗ trợ thêm mỗi lần sinh con một phần quà."),
        0.8)
    assert rows.named_case([TABLE, other], question=Q_CBQL) is None
    case = rows.named_case([TABLE, other, FEMALE, MALE], question=Q_CBQL)
    assert case is not None and case.rival_documents == frozenset({2})


def test_single_keyed_table_and_unlabelled_pool_decide_nothing():
    one_row = dict(TABLE, text="| Đối tượng | Mức hỗ trợ sinh con mỗi lần |\n|---|---|\n"
                               "| CBQL | 4.000.000 đồng |")
    assert rows.named_case([one_row, FEMALE, MALE], question=Q_CBQL) is None
    no_doc = dict(TABLE, document_id=None)
    assert rows.named_case([no_doc, FEMALE, MALE], question=Q_CBQL) is None


# ── review !1264 (P1): a key that is not a case of the question must not narrow ──

def _verifies(answer, pool, question) -> bool:
    return verify_answer(answer, pool, question=question).ok


def test_generic_key_of_a_table_about_something_else_does_not_narrow():
    """"Tổng" keys a row of a COST table; the question asks the total leave DAYS. The
    work rules (12 ngày) must stay and the right answer must verify."""
    budget = _hit(1, 1, "Ngân sách phúc lợi năm", "Điều 3", (
        "## Điều 3. Chi phí nghỉ phép\nChi phí nghỉ phép năm theo đơn vị:\n\n"
        "| Đơn vị | Chi phí nghỉ phép năm |\n|---|---|\n"
        "| Miền Bắc | 10 tỷ |\n| Miền Nam | 12 tỷ |\n| Tổng | 22 tỷ |"), 0.9)
    leave = _hit(3, 2, "Nội quy lao động", "Điều 9", (
        "## Điều 9. Nghỉ phép năm\nNgười lao động được nghỉ phép năm 12 ngày."), 0.8)
    question = "Tổng số ngày nghỉ phép năm là bao nhiêu"
    assert rows.named_case([budget, leave], question=question) is None
    assert clarify.decide([budget, leave], question=question).narrowed is None
    assert _verifies("Người lao động được nghỉ phép năm 12 ngày. [c:3]", [budget, leave],
                     question)


def test_row_without_a_figure_does_not_answer_a_quantity_question():
    """"Tháng 1 | Thưởng Tết" is a calendar row; "được bao nhiêu" asks an amount."""
    calendar = _hit(51, 1, "Lịch chi thưởng", "Mục 1", (
        "## Mục 1. Lịch chi thưởng\n\n| Tháng | Khoản thưởng |\n|---|---|\n"
        "| Tháng 1 | Thưởng Tết |\n| Tháng 9 | Thưởng Quốc khánh |"), 0.9)
    bonus = _hit(61, 2, "Quy chế thưởng Tết", "Điều 2", (
        "## Điều 2. Mức thưởng Tết\nThưởng Tết bằng một tháng lương."), 0.8)
    extra = _hit(62, 2, "Quy chế thưởng Tết", "Điều 3", (
        "## Điều 3. Thưởng Tết nhân viên thời vụ\nThưởng Tết bằng nửa tháng lương."), 0.7)
    question = "Thưởng Tết tháng 1 được bao nhiêu"
    pool = [calendar, bonus, extra]
    assert rows.named_case(pool, question=question) is None
    assert clarify.decide(pool, question=question).narrowed is None
    assert _verifies("Thưởng Tết bằng một tháng lương. [c:61]", pool, question)


def test_universal_document_is_not_a_rival():
    """A one-section policy for everyone (it merely does not say "Nam") stays next to
    a table keyed Nam / Nữ."""
    by_gender = _hit(71, 5, "Mức hỗ trợ sinh con theo giới tính", "Điều 1", (
        "## Điều 1. Hỗ trợ sinh con\n\n| Giới tính | Hỗ trợ sinh con |\n|---|---|\n"
        "| Nam | 700.000 đồng |\n| Nữ | 2.700.000 đồng |"), 0.9)
    union = _hit(31, 3, "Quà tặng gia đình", "Điều 5", (
        "## Điều 5. Hỗ trợ sinh con\nCông đoàn hỗ trợ 500.000 đồng mỗi lần sinh con."), 0.8)
    question = "nam sinh con được hỗ trợ bao nhiêu"
    assert rows.named_case([by_gender, union], question=question) is None
    assert clarify.decide([by_gender, union], question=question).narrowed is None
    assert _verifies("Công đoàn hỗ trợ 500.000 đồng mỗi lần sinh con. [c:31]",
                     [by_gender, union], question)
    # one section of the by-gender document alone proves no case split either
    assert rows.named_case([TABLE, FEMALE], question=Q_CBQL) is None


def test_table_must_itself_be_about_the_question():
    """Condition 2 reads the table's own paragraph, header and row — not the rest of
    the document: a phone-allowance table in a document whose OTHER section is about
    childbirth support is not a case of a childbirth question."""
    phone = _hit(81, 1, T_TABLE, "Điều 7", (
        "## Điều 7. Phụ cấp điện thoại\n\n| Đối tượng | Phụ cấp điện thoại |\n|---|---|\n"
        "| CBQL | 500.000 đồng |\n| CBNV văn phòng | 200.000 đồng |\n\n"
        "Mức hỗ trợ mỗi lần sinh con xem Điều 8."), 0.9)
    other = _hit(82, 1, T_TABLE, "Điều 8", (
        "## Điều 8. Hỗ trợ sinh con\nCông ty hỗ trợ mỗi lần sinh con theo quy chế."), 0.5)
    assert rows.named_case([phone, other, FEMALE, MALE], question=Q_CBQL) is None


def test_row_must_carry_the_asked_unit():
    """Condition 3: the row states đồng; a question asking DAYS is not answered by it."""
    assert rows.named_case(POOL, question="CBQL sinh con được hỗ trợ bao nhiêu") is not None
    assert rows.named_case(POOL, question="CBQL sinh con được hỗ trợ bao nhiêu đồng") \
        is not None
    assert rows.named_case(POOL, question="CBQL sinh con được hỗ trợ bao nhiêu ngày") is None
    row = ("CBQL", "4.000.000 đồng")
    assert rows._answers("CBQL hỗ trợ mỗi lần sinh con", row)            # asks no quantity
    assert rows._answers("CBQL được hỗ trợ bao nhiêu", row)
    assert rows._answers("CBQL được hỗ trợ mấy đồng", row)
    assert not rows._answers("CBQL được nghỉ bao nhiêu ngày", row)
    assert not rows._answers("tháng 1 được bao nhiêu", ("Tháng 1", "Thưởng Tết"))


def test_document_naming_another_key_of_the_table_is_a_rival():
    """One section is enough when it names ANOTHER row key of the same table."""
    staff = _hit(91, 9, "Phúc lợi khối văn phòng", "Điều 4", (
        "## Điều 4. Hỗ trợ sinh con\n"
        "CBNV văn phòng được hỗ trợ 1.000.000 đồng cho mỗi lần sinh con."), 0.8)
    case = rows.named_case([TABLE, staff], question=Q_CBQL)
    assert case is not None and case.rival_documents == frozenset({9})
