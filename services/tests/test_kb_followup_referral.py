"""#2883 + #2894 — a thread's document that refers a part of its subject to another one.

#2883 (golden ``mt_followup_dossier_02`` t1, ci 3/3): R-4 anchoring dropped the
document the anchored policy points to ("Hồ sơ và thời hạn nộp hồ sơ xem văn bản
GMT-HS-01"), so the reply was the pointer line alone.

#2894 (regressions of #2883 on ci dev-c19c065bd229, reproduced 3×): widening on ANY
referral (1) asked "Chế độ khi sinh con / Hồ sơ…" in ``mt_followup_dossier_01`` t1,
(2) asked "Hồ sơ… / Phụ cấp đi lại…" in ``mt_followup_dossier_05`` t1 3/3, (5a)
answered nothing in ``mt_calc_prior_01`` t1 ("…còn lại bao nhiêu ngày phép năm?")
because the annex's leave-registration rule joined the pool. Fix: widen only when
the anchored text DELEGATES the asked part (a phrase of the question said only in
the referral sentence), and the case step never weighs a referred document.

The hits are built from the real golden documents
(``fixtures/kb_multiturn_context/documents``), one per section as ingested, with the
questions the rewrite produced on ci. Pure unit tests, no PG.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from services.runtime.ai import kb_answer_evidence as evidence
from services.runtime.ai import kb_branch_family as family
from services.runtime.ai import kb_evidence_admit as admit
from services.runtime.ai import kb_followup_referral as referral
from services.runtime.ai import kb_followup_topic as followup
from services.runtime.ai import kb_scope as ks

DOCS = Path(__file__).parent / "fixtures" / "kb_multiturn_context" / "documents"
SC, PN, DL, HS = 409, 410, 411, 412
_FILES = {SC: ("birth-leave-by-gender.md", "GMT-SC-01"),
          PN: ("annual-leave-by-seniority.md", "GMT-PN-01"),
          DL: ("commute-allowance-by-unit.md", "GMT-DL-01"),
          HS: ("claim-dossier-and-deadlines.md", "GMT-HS-01")}


def _sections(document_id: int) -> dict[str, dict]:
    """``{"Điều 2": hit, …}`` — one hit per ``##`` section of a golden document."""
    name, code = _FILES[document_id]
    raw = (DOCS / name).read_text(encoding="utf-8")
    title = raw.splitlines()[0].lstrip("# ").strip()
    out = {}
    for n, block in enumerate(re.split(r"\n(?=## )", raw)[1:], start=1):
        head = block.splitlines()[0].lstrip("# ").strip()
        label = head.split(".")[0]
        out[label] = {"chunk_id": document_id * 100 + n, "section_id": document_id * 100 + n,
                      "document_id": document_id, "doc_code": code, "title": title,
                      "section_path": f"{title} › {head}", "text": block.strip(),
                      "score": 0.03, "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8}
    return out


def _pool(*picks: tuple[int, str, float]) -> list[dict]:
    return [{**_sections(doc)[label], "score": score} for doc, label, score in picks]


ANCHOR_SC = followup.Anchor(frozenset({SC}))
Q_DOSSIER_02 = "Thủ tục hồ sơ để nhân viên nam được nghỉ khi vợ sinh con gồm những gì?"
Q_DOSSIER_01 = "Hồ sơ để nhân viên nữ nghỉ thai sản cần những gì?"
Q_DOSSIER_05 = "nếu bị tính sai thì khiếu nại trước khi nào?"
Q_CALC_PRIOR_01 = "Nếu nhân viên làm 7 năm đã nghỉ 4 ngày rồi thì còn lại bao nhiêu ngày phép năm?"


# ── #2883 kept: the asked part is delegated ──────────────────────────────────


def test_the_document_the_thread_refers_the_asked_part_to_is_kept():
    """#2883 red when reverted: only GMT-SC-01 survives, the reply is the pointer."""
    pool = _pool((SC, "Điều 2", 0.0328), (HS, "Mục 2", 0.0320), (PN, "Điều 1", 0.0310))

    kept = followup.restrict_to(pool, ANCHOR_SC, Q_DOSSIER_02)

    assert [h["document_id"] for h in kept] == [SC, HS]
    assert kept[1][referral.REFERRED_KEY] is True and referral.REFERRED_KEY not in kept[0]


def test_dossier_02_t1_through_the_admission_door():
    class _Turn:
        turn_id = "kbt_test"
        search_question = clean_question = Q_DOSSIER_02
        standalone_question = ""
        _kb_history_rows = [
            {"role": "user", "content": "Nhân viên nam có vợ sinh con được nghỉ mấy ngày?",
             "verdict": None, "citations": None, "standalone_question": None},
            {"role": "assistant", "verdict": "answered", "content": "…",
             "citations": [{"document_id": SC}], "standalone_question": ""},
            {"role": "user", "content": "thủ tục hồ sơ gồm những gì?", "verdict": None,
             "citations": None, "standalone_question": None}]

    pool = _pool((SC, "Điều 2", 0.0328), (HS, "Mục 2", 0.0320), (PN, "Điều 1", 0.0310))

    got = admit.candidates(_Turn(), pool)

    assert {h["document_id"] for h in got.hits} == {SC, HS}


@pytest.mark.parametrize("anchor, question, pool", [
    (SC, Q_DOSSIER_01, ((SC, "Điều 1"), (SC, "Điều 2"), (HS, "Mục 1"))),
    (DL, Q_DOSSIER_05, ((DL, "Điều 2"), (DL, "Điều 1"), (HS, "Mục 5"))),
    (PN, "Đăng ký nghỉ phép năm thế nào?", ((PN, "Điều 1"), (PN, "Điều 3"), (HS, "Mục 3"))),
])
def test_a_delegated_part_widens(anchor, question, pool):
    hits = _pool(*((d, s, 0.03) for d, s in pool))

    assert referral.referred_documents(hits, followup.Anchor(frozenset({anchor})),
                                       question) == frozenset({HS})


# ── #2894 (5a): a referral the question does not touch never widens ──────────


def test_calc_prior_01_t1_keeps_the_leave_policy_alone():
    """Red when every referral widens (#2883): the annex's registration rule
    ("Cách đăng ký nghỉ phép xem văn bản GMT-HS-01") joined a leave-balance question
    and the composer declined 3/3."""
    pool = _pool((PN, "Điều 1", 0.0330), (PN, "Điều 2", 0.0320), (PN, "Điều 3", 0.0315),
                 (HS, "Mục 3", 0.0300))

    kept = followup.restrict_to(pool, followup.Anchor(frozenset({PN})), Q_CALC_PRIOR_01)

    assert {h["document_id"] for h in kept} == {PN}


def test_no_question_never_widens():
    pool = _pool((SC, "Điều 2", 0.03), (HS, "Mục 2", 0.03))

    assert referral.referred_documents(pool, ANCHOR_SC) == frozenset()


# ── #2894 (1)(2): a referred document is never a competing case ──────────────


class _CaseTurn:
    def __init__(self, question: str) -> None:
        self.search_question = question


@pytest.fixture
def _no_sibling_lookup(monkeypatch):
    monkeypatch.setattr(family, "with_siblings", lambda turn, hits, **_: list(hits))


@pytest.mark.parametrize("anchor, question, picks", [
    (DL, Q_DOSSIER_05, ((HS, "Mục 5", 0.0330), (DL, "Điều 2", 0.0325), (DL, "Điều 1", 0.0300))),
    (SC, Q_DOSSIER_01, ((SC, "Điều 1", 0.0330), (HS, "Mục 1", 0.0328), (SC, "Điều 2", 0.0300))),
])
def test_the_case_step_does_not_ask_between_a_policy_and_its_annex(
        _no_sibling_lookup, anchor, question, picks):
    """Red when ``branch_step`` weighs referred hits: the ask-back of ci 3/3 (dossier_05)
    and 1/3 (dossier_01). The referred evidence is handed back with the kept pool."""
    kept = followup.restrict_to(_pool(*picks), followup.Anchor(frozenset({anchor})), question)
    assert any(h.get(referral.REFERRED_KEY) for h in kept)

    hits, decision = family.branch_step(_CaseTurn(question), kept, requested=None,
                                        resolution=None)

    assert not decision.options
    assert HS in {h["document_id"] for h in hits}


# ── code matching (review !1262) ─────────────────────────────────────────────


def _two(own_text: str, code: str) -> list[dict]:
    return [{"document_id": SC, "doc_code": "GMT-SC-01", "text": own_text, "score": 0.03},
            {"document_id": HS, "doc_code": code, "text": "x", "score": 0.03}]


@pytest.mark.parametrize("text, code", [
    ("Hồ sơ nộp xem văn bản GMT-HS-01.", "HS-01"),
    ("Hồ sơ nộp xem QĐ-15/2024 của Tổng giám đốc.", "QĐ-15"),
    ("Hồ sơ nộp xem Luật 45/2019/QH14.", "QH14"),
    ("Hồ sơ nộp xem QĐ-15.2024 của Tổng giám đốc.", "QĐ-15"),
    ("Hồ sơ nộp xem văn bản HSCT.", "HSCT"),
    ("Hồ sơ nộp xem mẫu 01.", "01"),
])
def test_only_a_whole_identifier_code_counts(text, code):
    assert referral.referred_documents(_two(text, code), ANCHOR_SC,
                                       "hồ sơ nộp ở đâu?") == frozenset()


def test_a_code_ending_a_sentence_still_counts():
    assert referral.referred_documents(_two("Hồ sơ nộp xem Luật 45/2019/QH14.", "45/2019/QH14"),
                                       ANCHOR_SC, "hồ sơ nộp ở đâu?") == frozenset({HS})


def test_the_anchored_documents_own_code_never_widens():
    pool = _two("Mã hiệu: GMT-SC-01. Hồ sơ nộp tại phòng nhân sự.", "GMT-SC-01")

    assert referral.referred_documents(pool, ANCHOR_SC, "hồ sơ nộp ở đâu?") == frozenset()


def test_the_anchored_passages_stay_first():
    pool = _pool((HS, "Mục 2", 0.05), (SC, "Điều 2", 0.04))

    kept = followup.restrict_to(pool, ANCHOR_SC, Q_DOSSIER_02)

    assert [h["document_id"] for h in kept] == [SC, HS]


# ── review !1265: the same rule at the scope step, the sibling lookup, the split ──


def test_a_pdf_wrapped_referral_line_still_delegates():
    """A single line break inside running text is a space."""
    text = "Điều 2. Nghỉ 6 ngày làm việc.\nHồ sơ và thời hạn nộp hồ sơ\nxem văn bản GMT-HS-01."
    assert referral.referred_documents(_two(text, "GMT-HS-01"), ANCHOR_SC,
                                       "hồ sơ gồm những gì?") == frozenset({HS})


def test_another_section_mentioning_the_phrase_does_not_cancel_the_referral():
    """Judged on the referral's own passage: Điều 1 (another case) may say "hồ sơ"."""
    pool = [{"document_id": SC, "doc_code": "GMT-SC-01", "score": 0.03,
             "text": "Điều 1. Nhân viên nữ nộp hồ sơ tại phòng nhân sự."},
            {"document_id": SC, "doc_code": "GMT-SC-01", "score": 0.03,
             "text": "Điều 2. Nghỉ 6 ngày. Hồ sơ và thời hạn nộp hồ sơ xem văn bản GMT-HS-01."},
            {"document_id": HS, "doc_code": "GMT-HS-01", "score": 0.03, "text": "x"}]
    assert referral.referred_documents(pool, ANCHOR_SC, Q_DOSSIER_02) == frozenset({HS})


def test_the_referral_section_covering_the_phrase_itself_does_not_widen():
    text = "Điều 2. Nộp hồ sơ cho phòng nhân sự. Mẫu hồ sơ xem văn bản GMT-HS-01."
    assert referral.referred_documents(_two(text, "GMT-HS-01"), ANCHOR_SC,
                                       Q_DOSSIER_02) == frozenset()


FS_ALL = ks.ScopeRow(1, "fptshop", None, "FPTShop · Toàn công ty", ("FPTShop",))
FS_ICT = ks.ScopeRow(2, "fptshop", "ict", "FPTShop · ICT", ("ict",), (), 1)
FS_DM = ks.ScopeRow(3, "fptshop", "dien_may", "FPTShop · Điện máy", ("dien_may",), (), 1)


def _scoped(anchor_scope: int, referred_scope: int) -> list[dict]:
    pool = [{**h, "scope_ids": [anchor_scope if h["document_id"] == SC else referred_scope]}
            for h in _pool((SC, "Điều 2", 0.0328), (HS, "Mục 2", 0.0320))]
    return followup.restrict_to(pool, ANCHOR_SC, Q_DOSSIER_02)


@pytest.mark.parametrize("anchor_scope, referred_scope", [
    (FS_ICT.id, FS_DM.id),   # sibling scope: would ask "which unit?"
    (FS_ICT.id, FS_ALL.id),  # ancestor scope: the cut would leave the annex ALONE
])
def test_a_referred_document_neither_elects_nor_survives_alone_in_the_scope_step(
        anchor_scope, referred_scope):
    resolution, hits = evidence.resolve_scope(
        _scoped(anchor_scope, referred_scope), requested=ks.RequestedScope(),
        visible=[FS_ALL, FS_ICT, FS_DM])

    assert resolution.status == ks.STATUS_RESOLVED and resolution.scope.id == anchor_scope
    assert [h["document_id"] for h in hits] == [SC, HS]


def test_a_family_titled_annex_is_not_pulled_back_as_an_untagged_sibling(monkeypatch):
    """The sibling lookup runs for real (only its SQL is faked): the annex shares the
    anchored title's family run, so without excluding it, it would return untagged as
    a rival case beside its tagged copy."""
    seed, annex = "Phụ cấp ca gãy - Nhân viên thu ngân", "Phụ cấp ca gãy - Quy trình chi trả"
    question = "hồ sơ đề nghị phụ cấp ca gãy gồm những gì?"
    pool = [
        {"chunk_id": 11, "section_id": 11, "document_id": 1, "doc_code": "QD-CG-01",
         "title": seed, "section_path": f"{seed} › Điều 2", "score": 0.033,
         "text": "Điều 2. Phụ cấp ca gãy 47.000 đồng mỗi ca. "
                 "Hồ sơ đề nghị xem văn bản QD-CG-09."},
        {"chunk_id": 21, "section_id": 21, "document_id": 2, "doc_code": "QD-CG-09",
         "title": annex, "section_path": f"{annex} › Mục 1", "score": 0.032,
         "text": "Mục 1. Hồ sơ đề nghị phụ cấp ca gãy gồm bảng chấm công ca gãy."}]
    kept = followup.restrict_to(pool, followup.Anchor(frozenset({1})), question)
    assert [h.get(referral.REFERRED_KEY, False) for h in kept] == [False, True]

    def fake_query(turn, sql, params):
        if "exclude" in params:  # the family-titles query
            return [] if 2 in params["exclude"] else [{"document_id": 2, "title": annex}]
        return [{**pool[1], "scope_ids": [], "effective_from": None, "effective_to": None}]

    monkeypatch.setattr(family, "_query", fake_query)
    monkeypatch.setattr(family, "_binds", lambda turn, scope_ids: {})
    monkeypatch.setattr(family.closure, "retrieval_scope_ids", lambda turn, requested: None)
    monkeypatch.setattr(family.scope_mod, "restrict_to_containing_scope",
                        lambda hits, resolution: list(hits))

    hits, decision = family.branch_step(_CaseTurn(question), kept, requested=None,
                                        resolution=None)

    assert not decision.options
    ids = [h["chunk_id"] for h in hits]
    assert len(ids) == len(set(ids))
    assert all(h.get(referral.REFERRED_KEY) for h in hits if h["document_id"] == 2)
