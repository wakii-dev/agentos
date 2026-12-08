"""R-33 (Q6) / R-7 — the ask-back gate: never ask back without real choices.

Spec ``docs/specs/kb-harness-wave-4.html`` R-33 asks whether to raise
:data:`~services.runtime.ai.kb_clarify.MIN_REAL_OPTIONS` from 2 to 3.

**Verdict (measured, T-1(b), Stage 0 baseline):** of the 16 real
``clarify_asked`` turns persisted on CI, **13 (81 %) carry EXACTLY 2 real
options** — raising the threshold to 3 would strip the ask-back from the absolute
majority of turns and push them into ``composer_no_answer``. Per OQ-4 that is a
TRADE-OFF, not an improvement, so the constant is **held at 2** and the flip is
deferred to B. These tests therefore PIN ``MIN_REAL_OPTIONS == 2`` and the
behaviour that depends on it: a 2-option turn still asks back, a 1-option turn
never does, and the R-4 escape ("none of these") is not counted as a choice.

Every test here is a pure function of hit dicts / option lists — no DB, no model,
no turn — so they run in the fast per-file lane and are red when the gate is
loosened. ``test_never_asks_back_without_options`` is the exit-gate case named in
the spec (R-33 verification row).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_branch as branch
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai.kb_clarify import ClarifyOption


# --- helpers ---------------------------------------------------------------

def _opt(section_id: int, label: str = "case") -> ClarifyOption:
    """A real (non-escape) choice."""
    return ClarifyOption(section_id, label, "Quy chế X")


def _hit(
    section_id: int,
    *,
    score: float,
    text: str,
    path: str,
    title: str = "Quy chế phụ cấp",
    document_id: int = 1,
    chunk_id: int | None = None,
) -> dict:
    return {
        "section_id": section_id,
        "chunk_id": chunk_id if chunk_id is not None else section_id,
        "score": score,
        "section_path": path,
        "text": text,
        "title": title,
        "document_id": document_id,
    }


# A two-case ambiguity inside one scope (the canonical ``detect`` shape):
# same topic ("phụ cấp trực"), score-tied, each heading carries a word the other
# lacks ("chính thức" vs "cộng tác viên"), neither word is in the question.
_Q = "phụ cấp trực cuối tuần bao nhiêu"
_HITS_TWO_CASES = [
    _hit(
        10,
        score=0.90,
        path="Điều 4",
        text="Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức là 300.000đ/ca.",
    ),
    _hit(
        11,
        score=0.88,
        path="Điều 5",
        text="Điều 5. Phụ cấp trực cuối tuần cho cộng tác viên là 150.000đ/ca.",
    ),
]


# --- R-33: the threshold is 2, held by measurement -------------------------

def test_min_real_options_is_two_held_by_measurement():
    """R-33 verdict: constant stays at 2 (13/16 clarify turns have exactly 2).

    If someone flips it to 3 without B's decision, this red test is the stop.
    """
    assert clarify.MIN_REAL_OPTIONS == 2


def test_two_real_options_still_ask_back():
    """A turn with EXACTLY 2 real choices is still allowed to ask back.

    This is the 81 % set from T-1(b); at MIN_REAL_OPTIONS=2 it keeps its
    ask-back, at 3 it would lose it (the OQ-4 trade-off this verdict rejects).
    """
    options = [_opt(1), _opt(2)]
    assert clarify.may_ask(options) is True
    assert len(clarify.real_options(options)) == 2


def test_three_real_options_ask_back_under_both_thresholds():
    """R-33 verification: a turn with 3 real choices asks back either way."""
    options = [_opt(1), _opt(2), _opt(3)]
    assert clarify.may_ask(options) is True


# --- R-7: never ask back without real choices (exit-gate case) -------------

def test_never_asks_back_without_options():
    """R-7 / R-33 exit gate — the gate is False with nothing real to choose.

    The wave-2 defect (9 of 23 ``clarify_asked`` turns went out with
    ``clarify_options = []``): "which one do you mean?" and no buttons. The gate
    must reject an empty list AND a one-item list (one option is the same defect
    wearing a button).
    """
    assert clarify.may_ask(None) is False
    assert clarify.may_ask([]) is False
    assert clarify.may_ask([_opt(1)]) is False  # one choice is not a choice


def test_escape_option_does_not_count_as_a_real_choice():
    """The R-4 escape ("none of these") is a way out, not a case.

    A single real case + the escape is still a one-case turn — counting the
    escape would let it masquerade as a two-option ask-back.
    """
    one_case_plus_escape = [_opt(1), clarify.escape_option()]
    assert clarify.real_options(one_case_plus_escape) == (one_case_plus_escape[0],)
    assert clarify.may_ask(one_case_plus_escape) is False


def test_real_options_strips_only_the_escape():
    """``real_options`` removes the escape and keeps every genuine choice."""
    options = [_opt(1), _opt(2), clarify.escape_option()]
    kept = clarify.real_options(options)
    assert len(kept) == 2
    assert all(not clarify.is_escape(o.section_id) for o in kept)


# --- detect(): the gate wired to the real option builder -------------------

def test_detect_two_cases_yields_two_real_options_plus_escape():
    """The canonical 2-case ambiguity produces 2 real choices + 1 escape, and
    the gate opens — the exact 81 % T-1(b) population at threshold 2."""
    options = clarify.detect(_HITS_TWO_CASES, question=_Q)
    real = clarify.real_options(options)
    assert len(real) == 2
    assert any(clarify.is_escape(o.section_id) for o in options)  # R-4 escape present
    assert clarify.may_ask(options) is True


def test_detect_single_section_does_not_ask_back():
    """One labelled section is below MIN_SECTIONS — no ambiguity, no ask-back."""
    hits = [_HITS_TWO_CASES[0]]
    options = clarify.detect(hits, question=_Q)
    assert options == ()
    assert clarify.may_ask(options) is False


def test_detect_question_names_the_case_answers_instead():
    """When the question already contains a distinguishing word the turn answers
    (empty option list), so the gate stays shut — the ambiguity is resolved."""
    options = clarify.detect(_HITS_TWO_CASES, question="phụ cấp trực cộng tác viên")
    assert options == ()
    assert clarify.may_ask(options) is False


# --- #2839: an explicit first-turn question is not a choice of cases ---------
#
# The 12 turn-1 pools of the multi-turn golden (group A) that got ``T1_clarify``
# on CI 2026-12-08, replayed read-only in the api pod (retrieve → admit →
# annotate_sections → scope → with_siblings). Synthetic golden documents
# (GMT-*), verbatim; no real figures, no PII. Two rules close them
# (:func:`kb_branch.competing`): C8 — across documents a case's TITLE must
# carry a topic word (the dossier policy GMT-HS-01 cross-references every
# benefit); C9 — a candidate whose topic coverage is a strict subset of
# another's is not a rival (it lacks the specifier: "Khối Orion", "thử việc").

#: The 5 synthetic multi-turn golden documents (GMT-*), by document id: title.
_GMT_DOCS = {
    409: '[GOLDEN MT] Chế độ khi sinh con theo giới tính',
    410: '[GOLDEN MT] Nghỉ phép năm theo thâm niên',
    411: '[GOLDEN MT] Phụ cấp đi lại theo đơn vị',
    412: '[GOLDEN MT] Hồ sơ và thời hạn đề nghị chế độ',
    413: '[GOLDEN MT] Công tác phí theo cấp bậc',
}
#: section id -> (document id, section path suffix, chunk id, text), verbatim.
_GMT_SECTIONS = {
    3673: (409, 'Điều 1', 5038, (
        '## Điều 1. Nhân viên nữ sinh con\n'
        '1. Nhân viên nữ sinh con được nghỉ thai sản 6 tháng.\n'
        '2. Hết thời gian nghỉ thai sản, nhân viên nữ được nghỉ thêm 12 ngày dưỡng sức '
        'hưởng nguyên lương.\n'
        '3. Công ty hỗ trợ nhân viên nữ 3.200.000 đồng cho mỗi lần sinh.\n'
        '4. Trường hợp sinh đôi trở lên, tính từ con thứ hai, mỗi con được nghỉ thêm 1 tháng.'
    )),
    3678: (409, 'Điều 2', 5039, (
        '## Điều 2. Nhân viên nam có vợ sinh con\n'
        '1. Vợ sinh thường: nhân viên nam được nghỉ 6 ngày làm việc hưởng nguyên lương.\n'
        '2. Vợ sinh phẫu thuật: nhân viên nam được nghỉ 9 ngày làm việc hưởng nguyên lương.\n'
        '3. Vợ sinh đôi: nhân viên nam được nghỉ 11 ngày làm việc hưởng nguyên lương.\n'
        '4. Các ngày nghỉ trên phải sử dụng trong vòng 45 ngày kể từ ngày vợ sinh.\n'
        '5. Công ty hỗ trợ nhân viên nam 800.000 đồng cho mỗi lần vợ sinh.\n'
        '\n'
        'Hồ sơ và thời hạn nộp hồ sơ xem văn bản GMT-HS-01.'
    )),
    3685: (410, 'Điều 1', 5041, (
        '## Điều 1. Số ngày phép năm theo thâm niên\n'
        '\n'
        '| Thâm niên | Số ngày phép năm |\n'
        '|---|---|\n'
        '| Dưới 5 năm | 13 ngày |\n'
        '| Từ đủ 5 năm đến dưới 10 năm | 15 ngày |\n'
        '| Từ đủ 10 năm đến dưới 15 năm | 17 ngày |\n'
        '| Từ đủ 15 năm trở lên | 19 ngày |'
    )),
    3686: (410, 'Điều 2', 5042, (
        '## Điều 2. Trường hợp riêng\n'
        '1. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm so với '
        'bảng tại Điều 1.\n'
        '2. Nhân viên đang thử việc không có phép năm.\n'
        '3. Nhân viên bán thời gian được hưởng một nửa số ngày phép theo bảng tại Điều 1.'
    )),
    3690: (410, 'Điều 3', 5043, (
        '## Điều 3. Phép chưa sử dụng\n'
        '1. Phép năm chưa sử dụng được chuyển sang năm sau tối đa 5 ngày.\n'
        '2. Số ngày phép chuyển sang phải sử dụng hết trước ngày 31/3 của năm sau.\n'
        '\n'
        'Cách đăng ký nghỉ phép xem văn bản GMT-HS-01.'
    )),
    3693: (411, '', 5044, (
        '# [GOLDEN MT] Phụ cấp đi lại theo đơn vị\n'
        '\n'
        'Mã hiệu: GMT-DL-01\n'
        '\n'
        'Văn bản tổng hợp dùng cho bộ kiểm thử hội thoại nhiều lượt. Các khối trong văn '
        'bản là đơn vị giả lập; mọi con số là số giả lập.'
    )),
    3694: (411, 'Điều 1', 5045, (
        '## Điều 1. Mức phụ cấp đi lại\n'
        '\n'
        '| Đơn vị | Mức tháng | Mức theo ngày công |\n'
        '|---|---|---|\n'
        '| Khối Orion (cửa hàng) | 780.000 đồng/tháng | 30.000 đồng/ngày công |\n'
        '| Khối Vega (văn phòng) | 520.000 đồng/tháng | 20.000 đồng/ngày công |\n'
        '| Khối Lyra (bảo hành) | 650.000 đồng/tháng | 25.000 đồng/ngày công |\n'
        '| Khối Draco (kho vận) | 1.040.000 đồng/tháng | 40.000 đồng/ngày công |'
    )),
    3695: (411, 'Điều 2', 5046, (
        '## Điều 2. Cách tính\n'
        '1. Nhân viên có đủ 26 ngày công trong tháng được hưởng mức tháng.\n'
        '2. Nhân viên có dưới 26 ngày công trong tháng được hưởng mức theo ngày công '
        'nhân với số ngày công thực tế.\n'
        '3. Phụ cấp đi lại được trả cùng kỳ lương tháng.\n'
        '\n'
        'Cách khiếu nại sai sót xem văn bản GMT-HS-01.'
    )),
    3700: (412, 'Mục 1', 5048, (
        '## Mục 1. Chế độ sinh con của nhân viên nữ\n'
        '\n'
        '1. Nhân viên nữ báo quản lý trực tiếp trước ít nhất 30 ngày so với ngày dự kiến '
        'nghỉ thai sản.\n'
        '2. Hồ sơ gồm: đơn đề nghị theo mẫu HS-01, bản sao giấy chứng sinh của con, giấy ra viện.\n'
        '3. Hồ sơ nộp trong 20 ngày làm việc kể từ ngày đi làm lại.'
    )),
    3701: (412, 'Mục 2', 5049, (
        '## Mục 2. Chế độ khi vợ sinh của nhân viên nam\n'
        '\n'
        '1. Hồ sơ gồm: đơn đề nghị theo mẫu HS-02 và bản sao giấy chứng sinh của con.\n'
        '2. Hồ sơ nộp trong 10 ngày làm việc kể từ ngày kết thúc kỳ nghỉ.'
    )),
    3702: (412, 'Mục 3', 5050, (
        '## Mục 3. Nghỉ phép năm\n'
        '\n'
        '1. Nhân viên đăng ký nghỉ phép trên cổng nhân sự trước ít nhất 3 ngày làm việc.\n'
        '2. Nghỉ từ 5 ngày liên tục trở lên phải đăng ký trước 15 ngày.'
    )),
    3703: (412, 'Mục 4', 5051, (
        '## Mục 4. Công tác phí\n'
        '\n'
        '1. Hồ sơ quyết toán gồm: quyết định cử đi công tác, hóa đơn lưu trú, vé đi lại.\n'
        '2. Quyết toán trong 7 ngày làm việc sau khi kết thúc chuyến công tác.\n'
        '3. Nhân viên được tạm ứng tối đa 70% dự toán chuyến công tác.'
    )),
    3704: (412, 'Mục 5', 5052, (
        '## Mục 5. Phụ cấp đi lại\n'
        '\n'
        '1. Phụ cấp đi lại được tính tự động theo bảng chấm công.\n'
        '2. Khiếu nại sai sót gửi trước ngày 5 của tháng kế tiếp.'
    )),
    3706: (413, 'Điều 1', 5054, (
        '## Điều 1. Phụ cấp lưu trú mỗi ngày công tác\n'
        '\n'
        '| Cấp bậc | Phụ cấp lưu trú |\n'
        '|---|---|\n'
        '| Nhân viên | 230.000 đồng/ngày |\n'
        '| Trưởng nhóm | 310.000 đồng/ngày |\n'
        '| Trưởng phòng | 420.000 đồng/ngày |\n'
        '| Giám đốc khối | 560.000 đồng/ngày |'
    )),
    3707: (413, 'Điều 2', 5055, (
        '## Điều 2. Tiền phòng tối đa mỗi đêm\n'
        '\n'
        '| Cấp bậc | Tiền phòng tối đa |\n'
        '|---|---|\n'
        '| Nhân viên | 700.000 đồng/đêm |\n'
        '| Trưởng nhóm | 850.000 đồng/đêm |\n'
        '| Trưởng phòng | 1.100.000 đồng/đêm |\n'
        '| Giám đốc khối | 1.600.000 đồng/đêm |'
    )),
    3708: (413, 'Điều 3', 5056, (
        '## Điều 3. Trường hợp riêng\n'
        '1. Công tác tại huyện đảo: phụ cấp lưu trú được cộng thêm 30%.\n'
        '2. Đi lại bằng máy bay: hạng phổ thông cho mọi cấp bậc; giám đốc khối được đi '
        'hạng thương gia với chặng bay trên 3 giờ.\n'
        '\n'
        'Hồ sơ quyết toán và tạm ứng xem văn bản GMT-HS-01.'
    )),
}
#: chain -> (turn-1 question, the pool the ask-back saw: (section id, RRF score)).
_POOLS_2839 = {
    'switch_unit_01': ('Phụ cấp đi lại của Khối Orion là bao nhiêu một tháng?',
        [(3694, 0.032018), (3695, 0.032002), (3704, 0.032266), (3708, 0.030310), (3693, 0.031514)]),
    'switch_subject_03': ('Nhân viên nam có vợ sinh phẫu thuật được nghỉ mấy ngày?',
        [(3678, 0.032787), (3701, 0.031498), (3673, 0.031514)]),
    'switch_subject_06': ('Nhân viên đang thử việc có được nghỉ phép năm không?',
        [(3686, 0.031099), (3702, 0.031025)]),
    'switch_unit_03': ('Nhân viên Khối Orion làm 7 năm được bao nhiêu ngày phép năm?',
        [(3685, 0.031281), (3686, 0.031545), (3702, 0.030769)]),
    'switch_unit_05': ('Nhân viên Khối Draco làm được 2 năm thì có mấy ngày phép năm?',
        [(3686, 0.032018), (3685, 0.031754), (3702, 0.030303)]),
    'followup_dossier_03': ('Phụ cấp lưu trú của trưởng nhóm khi đi công tác là bao nhiêu?',
        [(3706, 0.032787), (3708, 0.032258), (3707, 0.030536), (3694, 0.030798), (3703, 0.030798)]),
    'followup_dossier_05': ('Phụ cấp đi lại của Khối Orion bao nhiêu một tháng?',
        [(3694, 0.032018), (3695, 0.032002), (3704, 0.032266), (3708, 0.030310), (3693, 0.031281)]),
    'calc_prior_04': ('Nhân viên nữ sinh con được công ty hỗ trợ bao nhiêu?',
        [(3673, 0.032787), (3678, 0.031281), (3700, 0.030769)]),
    'calc_prior_05': ('Nhân viên có thâm niên 4 năm được bao nhiêu ngày phép?',
        [(3686, 0.032266), (3685, 0.032266), (3690, 0.030777)]),
    'unrelated_new_02': ('Khối Draco được phụ cấp đi lại bao nhiêu một tháng?',
        [(3694, 0.032018), (3695, 0.031746), (3704, 0.032018), (3708, 0.030536)]),
    'unrelated_new_03': ('Phụ cấp lưu trú của giám đốc khối khi đi công tác là bao nhiêu?',
        [(3708, 0.032258), (3706, 0.032787), (3707, 0.030331), (3694, 0.031258), (3703, 0.031025)]),
    'ambiguous_03': ('Phụ cấp lưu trú của trưởng phòng là bao nhiêu?',
        [(3706, 0.032787), (3708, 0.032002), (3694, 0.031498), (3707, 0.031754)]),
}


#: The one turn that keeps asking: Điều 1 and Điều 3 "Trường hợp riêng" both
#: carry every topic word of "giám đốc khối" — a genuine special-case section.
_STILL_ASKS = {"unrelated_new_03": [3706, 3708]}


def _pool_2839(chain: str) -> tuple[str, list[dict]]:
    question, pool = _POOLS_2839[chain]
    hits = []
    for section_id, score in pool:
        doc, suffix, chunk_id, text = _GMT_SECTIONS[section_id]
        title = _GMT_DOCS[doc]
        hits.append({
            "section_id": section_id, "document_id": doc, "chunk_id": chunk_id,
            "score": score, "title": title, "text": text,
            "section_path": f"{title} › {suffix}" if suffix else title,
        })
    return question, hits


def _asked(chain: str) -> list[int]:
    question, hits = _pool_2839(chain)
    decision = clarify.decide(hits, question=question)
    if not clarify.may_ask(decision.options):
        return []
    return [o.section_id for o in clarify.real_options(decision.options)]


@pytest.mark.parametrize("chain", sorted(set(_POOLS_2839) - set(_STILL_ASKS)))
def test_explicit_first_turn_question_does_not_ask_back(chain):
    """11 of the 12 real pools answer from the evidence instead of asking back."""
    assert _asked(chain) == []


def test_a_genuine_special_case_section_still_asks_back():
    """Gate only when certain: two cases that BOTH carry every topic word stay a
    choice — C8/C9 only drop the third, off-coverage candidate (Điều 2)."""
    for chain, options in _STILL_ASKS.items():
        assert _asked(chain) == options


def test_every_real_pool_asked_back_without_conditions_8_and_9(monkeypatch):
    """Proof the fixtures are the failing case: with C8/C9 neutralised every one
    of the 12 pools asks back, exactly as CI did on 2026-12-08."""
    monkeypatch.setattr(clarify, "competing_cases", lambda found, *, question: (found, {}))
    assert all(len(_asked(chain)) >= 2 for chain in _POOLS_2839)


def _competing(chain: str) -> tuple[branch.Branches | None, dict[str, int]]:
    question, hits = _pool_2839(chain)
    found = branch.branches(hits, question=question)
    assert found is not None  # the pool reaches the ask-back candidates
    return branch.competing(found, question=question)


def test_c8_a_document_whose_title_is_off_topic_is_not_a_case():
    """"Khối Draco làm 2 năm … phép năm": the leave rule and the dossier section
    cover incomparable term sets (C9 cannot decide), but the dossier title
    "Hồ sơ và thời hạn đề nghị chế độ" carries no topic word."""
    kept, dropped = _competing("switch_unit_05")
    assert kept is None
    assert dropped["title"] == 1


def test_c8_title_match_is_marks_aware():
    """"nghỉ" (leave) typed with marks must not match the dossier title's "nghị"
    (both fold to ``nghi``) — the folded match alone would keep that document."""
    kept, dropped = _competing("switch_subject_06")
    assert kept is None and dropped["title"] == 1
    _, hits = _pool_2839("switch_subject_06")
    plain = "nhan vien dang thu viec co duoc nghi phep nam khong"
    _, dropped = branch.competing(branch.branches(hits, question=plain), question=plain)
    assert dropped["title"] == 0  # typed without marks, folded matching stands


def test_c9_a_rival_with_subset_coverage_is_not_a_case():
    """One document, so C8 does not apply: "Trường hợp riêng" lacks "trưởng
    nhóm"'s "nhóm", which the rate table carries with every other topic word."""
    kept, dropped = _competing("followup_dossier_03")
    assert kept is None
    assert dropped == {"title": 0, "subset": 1}


def test_two_cases_with_equal_coverage_keep_competing():
    """C9 drops only a STRICT subset: the canonical two-case pool is untouched."""
    found = branch.branches(_HITS_TWO_CASES, question=_Q)
    kept, dropped = branch.competing(found, question=_Q)
    assert kept is not None and len(kept.candidates) == 2
    assert dropped == {"title": 0, "subset": 0}


#: Two policies whose TITLES do not name the topic, each holding one case of it.
#: Synthetic (no real figures). Gate only on evidence: neither C8 (no title is an
#: anchor) nor C9 (a word missing ACROSS documents may be incidental) may drop one.
_OFF_TITLE_CASES = [
    {"section_id": 91, "document_id": 901, "chunk_id": 9101, "score": 0.0328,
     "title": "Quy chế lương 2026", "section_path": "Quy chế lương 2026 › Điều 4",
     "text": "## Điều 4. Phụ cấp ăn trưa nhân viên văn phòng\n"
             "Phụ cấp ăn trưa 730.000 đồng mỗi tháng."},
    {"section_id": 92, "document_id": 902, "chunk_id": 9201, "score": 0.0320,
     "title": "Chính sách nhân sự khối cửa hàng",
     "section_path": "Chính sách nhân sự khối cửa hàng › Điều 7",
     "text": "## Điều 7. Phụ cấp ăn trưa nhân viên cửa hàng\n"
             "Phụ cấp ăn trưa 35.000 đồng mỗi ngày."},
]


@pytest.mark.parametrize("question", [
    "Phụ cấp ăn trưa bao nhiêu?",            # C8: no title anchors the topic
    "Phụ cấp ăn trưa bao nhiêu một tháng?",  # C9: "tháng" missing across documents
])
def test_cases_in_off_topic_titles_still_ask_back(question):
    """Two documents, one case each, neither title naming "phụ cấp ăn trưa":
    no evidence that either is a mere cross-reference, so the turn still asks."""
    assert [o.section_id for o in clarify.real_options(
        clarify.detect(_OFF_TITLE_CASES, question=question))] == [91, 92]
