"""The golden BUILDER: boundary cuts, labels from corpus evidence (R-34, T-27).

What makes these tests worth their runtime is that each one pins a defect that
shipped. The generator had two, both measured on the frozen ``baseline_v1``
corpus (3076 conversations / 1634 follow-up turns) before this slice:

* **the anchor was cut at a budget of 7 whitespace tokens.** Whitespace separates
  *syllables* in Vietnamese, so the budget lands inside a lexical word: 1337 of
  1634 follow-ups (81.8 %) ended exactly at the budget, and on the 378 corpus
  rows the old rule broke the boundary invariant **234 times** — ``nội`` ←
  *nội quy*, ``thử`` ← *thử việc*, ``quá`` ← *quá trình đóng BHXH*, ``Bảo`` ←
  *Bảo hiểm Y tế*. 11 of the 19 multiturn turns that failed the two 2026-10-20
  release runs were asked in such a sentence (TD-0557);
* **the label came from the template:** all 1634 follow-ups expected
  ``answered``, with nothing checking a corpus row answers the question as asked
  (TD-0566).

:func:`test_no_anchor_is_cut_inside_a_word` is the red-when-reverted test for the
first: swap :func:`~services.runtime.ai.eval.kb_golden_followup.follow_up_anchor`
back for ``kb_golden_text.topic_phrase`` and it reports 234 violations. The same
file also pins TD-0540 — the pack gives the ingestor a real source file, so a
declared grid reaches ``kb_table`` instead of being flattened to prose.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import kb_golden_build as build_mod
from services.runtime.ai.eval import kb_golden_followup as fu
from services.runtime.ai.eval import kb_golden_text as gt
from services.runtime.ai.eval.kb_golden_sheets import QaItem, load_corpus

#: The frozen corpus of ADR-0075 AD-7. Immutable, and the row source every
#: rebuild starts from, so these tests read it rather than the live corpus.
BASELINE = Path("data/knowledge-base/golden/baseline_v1/conversations.jsonl")

#: Violations the OLD 7-token rule commits on those rows — the number that makes
#: :func:`test_no_anchor_is_cut_inside_a_word` a measurement and not an opinion.
OLD_RULE_VIOLATIONS = 234


def _rows() -> list[QaItem]:
    if not BASELINE.is_file():            # gitignored: real HR text, never tracked
        pytest.skip(f"{BASELINE} not present (data/ is gitignored)")
    return load_corpus(BASELINE)


def _boundary_violation(anchor: str, question: str) -> str | None:
    """Why ``anchor`` is not a boundary-legal quote of ``question``, else ``None``.

    The invariant, stated without reference to any implementation: an anchor is a
    CONTIGUOUS quote of the question's first clause, and the word following it
    there is absent, a grammatical break word, or a one-letter particle. Anything
    else means the quote stopped in the middle of a word run — which is what
    turned *nội quy lao động* into *nội*.
    """
    clause = fu.CLAUSE_END.split(gt.question_body(question), maxsplit=1)[0]
    start = clause.lower().find(anchor.lower())
    if start < 0:
        return "not a contiguous quote of the first clause"
    rest = clause[start + len(anchor):].split()
    if not rest:
        return None
    role, token = fu.word_kind(rest[0])
    if role == fu.BREAK or len(token) <= 1:
        return None
    return f"stops before {rest[0]!r} ({role})"


# ── the boundary rule (TD-0557) ──────────────────────────────────────────────


def test_no_anchor_is_cut_inside_a_word() -> None:
    """RED WHEN REVERTED: the old 7-token rule breaks this on 234 of 378 rows."""
    rows = _rows()
    bad = [(row.question, anchor, why)
           for row in rows
           if (anchor := fu.follow_up_anchor(row.question))
           and (why := _boundary_violation(anchor, row.question))]
    assert not bad, f"{len(bad)} of {len(rows)} anchors are not boundary-legal: {bad[:3]}"

    # The same measurement on the rule being replaced, so the number above cannot
    # quietly become "0 of 0" if the generator stops producing anchors at all.
    old = [row for row in rows
           if (phrase := gt.topic_phrase(row.question))
           and _boundary_violation(phrase, row.question)]
    assert len(old) == OLD_RULE_VIOLATIONS, (
        f"the old rule now violates the invariant {len(old)}x, not "
        f"{OLD_RULE_VIOLATIONS} — re-measure before changing this number")


@pytest.mark.parametrize("question, ends_with", [
    # The real corpus sentences behind four of TD-0557's examples. Under the
    # token budget each lost its last syllable: nội ← nội quy, thử ← thử việc,
    # quá ← quá trình đóng BHXH, Bảo ← Bảo hiểm Y tế.
    ("Các hành vi bị cấm theo nội quy lao động công ty gồm những gì?",
     "nội quy lao động công ty"),
    ("Tôi muốn xin nghỉ việc trong thời gian thử việc thì cần báo trước bao lâu?",
     "thời gian thử việc"),
    ("Làm thế nào để theo dõi quá trình đóng BHXH?", "quá trình đóng BHXH"),
    ("FPT Care có dùng cùng với Bảo hiểm Y tế Nhà nước được không?",
     "Bảo hiểm Y tế"),
])
def test_a_compound_word_is_never_split_in_half(question: str,
                                                ends_with: str) -> None:
    """Each of these lost its last syllable under the token budget (TD-0557)."""
    anchor = fu.follow_up_anchor(question)
    assert anchor.endswith(ends_with), f"{anchor!r} does not end on {ends_with!r}"
    assert _boundary_violation(anchor, question) is None


def test_an_anchor_that_threw_the_topic_away_is_not_asked() -> None:
    """A cut that keeps only a category word names no topic — measured, not judged.

    "Chế độ 1/6 hoặc Trung thu các con được gì" is matched by 2 of the 192
    ``fptshop`` rows; ``chế độ`` on its own by 20. The corpus is what says the
    cut threw the subject away (TD-0557's second class).
    """
    rows = [r for r in _rows() if r.tenant == "fptshop"]
    assert fu.follow_up_anchor("") == ""
    assert not fu.names_a_topic(
        "chế độ", "Chế độ 1/6 hoặc Trung thu các con được gì", rows)
    # … while a narrow topic from the same corpus is a case
    narrow = "Các hành vi bị cấm theo nội quy lao động công ty gồm những gì?"
    assert fu.names_a_topic(fu.follow_up_anchor(narrow), narrow, rows)


def test_a_corpus_of_near_duplicates_is_not_read_as_a_defect() -> None:
    """Being matched by 7 of 40 near-duplicate rows says nothing about the topic.

    An ABSOLUTE share bar rejected every row of such a corpus, which is what a
    builder fixture looks like; the bar is therefore relative to the question.
    """
    rows = [QaItem(tenant="fptshop", category="Nghỉ phép", sheet="S", row=n + 2,
                   question=f"Nhân viên thử việc được nghỉ phép bao nhiêu ngày? "
                            f"(trường hợp {n})",
                   answer="1 ngày phép mỗi tháng làm việc.")
            for n in range(40)]
    anchor = fu.follow_up_anchor(rows[0].question)
    assert fu.names_a_topic(anchor, rows[0].question, rows)


def test_the_anchor_is_the_shortest_quote_that_still_names_the_topic() -> None:
    """A follow-up tests ellipsis resolution, so it may not repeat the question."""
    question = "Hồ sơ thanh toán chi phí khám sức khỏe định kỳ cho cán bộ nhân viên gồm những gì?"
    anchor = fu.follow_up_anchor(question)
    candidates = fu.anchor_candidates(
        fu.CLAUSE_END.split(gt.question_body(question), maxsplit=1)[0])
    assert anchor in candidates
    shorter = [c for c in candidates if len(c) < len(anchor)]
    terms = fu.topic_terms(question)
    assert all(not fu.on_topic(c, terms) for c in shorter), (
        f"{anchor!r} is not the shortest on-topic candidate; {shorter} also pass")


def test_glue_punctuation_does_not_hide_a_word_from_the_topic_check() -> None:
    """``định danh/số CCCD``: the row tokenises as ``danh/so`` (measured: 9 turns).

    Without :func:`~services.runtime.ai.eval.kb_golden_followup.spaced` the word
    ``danh`` looked absent from the very sentence containing it, and nine
    follow-ups whose topic the corpus plainly holds were labelled a content gap.
    """
    row = QaItem(tenant="fptshop", category="Chung", sheet="S", row=2,
                 question="Tôi muốn xem số định danh/số CCCD của người phụ thuộc?",
                 answer="Xem trên ứng dụng.")
    anchor = fu.follow_up_anchor(row.question)
    assert "định danh" in anchor
    assert fu.corpus_evidence(anchor, row, [row]) is row


# ── labels from corpus evidence (TD-0566) ────────────────────────────────────


def test_an_anchor_no_corpus_row_is_on_gets_no_evidence() -> None:
    """The gate of ADR-0075 §2: no row on the topic ⇒ the caller must not say
    ``answered``."""
    asked = QaItem(tenant="fptshop", category="Chung", sheet="S", row=2,
                   question="Quy trình cấp lại thẻ nhân viên gồm những bước nào?",
                   answer="Liên hệ hành chính.")
    unrelated = QaItem(tenant="fptshop", category="Chung", sheet="S", row=3,
                       question="Mức phụ cấp điện thoại hàng tháng là bao nhiêu?",
                       answer="300.000 đồng.")
    assert fu.corpus_evidence("cấp lại thẻ nhân viên", asked, [unrelated]) is asked
    # the SAME anchor with the quoted row removed from the corpus has no evidence
    assert fu.corpus_evidence("cấp lại thẻ nhân viên", unrelated, [unrelated]) is None


def test_the_quoted_row_wins_over_a_homograph_match() -> None:
    """``mật khẩu`` and ``sổ hộ khẩu`` both fold to ``khau`` (TD-0556 class).

    Choosing the "best overlap" row re-pointed 171 follow-ups at documents about
    something else, so the row the text was quoted from is the evidence.
    """
    quoted = QaItem(tenant="fptshop", category="Chung", sheet="S", row=2,
                    question="Sổ hộ khẩu có cần công chứng không?",
                    answer="Không cần.")
    homograph = QaItem(tenant="fptshop", category="Chung", sheet="S", row=3,
                       question="Quên mật khẩu Inside thì làm sao?",
                       answer="Tạo ticket.")
    assert fu.corpus_evidence("sổ hộ khẩu", quoted, [homograph, quoted]) is quoted


def test_a_built_corpus_never_expects_answered_without_evidence() -> None:
    """The post-condition :func:`kb_golden_followup.assert_evidence_recorded`
    enforces, checked on a corpus small enough to read."""
    rows = [
        QaItem(tenant="fptshop", category="Phép", sheet="S", row=r,
               question=q, answer=a)
        for r, (q, a) in enumerate([
            ("Nghỉ phép năm được bao nhiêu ngày?", "12 ngày mỗi năm."),
            ("Thủ tục đăng ký nghỉ phép năm gồm những gì?", "Tạo đơn trên Inside."),
            ("Ngày phép còn lại được chuyển sang năm sau không?", "Không."),
        ], start=2)
    ]
    conversations = build_mod.build(rows, build_mod.BuildConfig(
        multiturn_chains=6, paraphrase_variants=1, cross_tenant=0,
        out_of_scope=0, injection=0, tone=0, target=0))
    follow_ups = [turn["expect"] for conv in conversations
                  for turn in conv["turns"] if turn["expect"].get("anchor")]
    assert follow_ups, "the fixture produced no follow-up to check"
    for expect in follow_ups:
        if expect["verdict"] == build_mod.ANSWERED:
            assert expect.get("evidence"), f"answered with no evidence: {expect}"
        else:
            assert expect.get("label") == fu.CONTENT_GAP, expect


def test_the_post_condition_rejects_a_template_label() -> None:
    """Fail-loud, not a comment: an answered anchor with no evidence raises."""
    with pytest.raises(AssertionError, match="no corpus evidence"):
        fu.assert_evidence_recorded([{
            "id": "g_multi_000000",
            "turns": [{"expect": {"verdict": build_mod.ANSWERED,
                                  "anchor": "nghỉ phép năm"}}],
        }])


def test_every_multiturn_conversation_records_its_source_row() -> None:
    """TD-0566(c): provenance at conversation level, not inferred from the answer."""
    rows = [
        QaItem(tenant="fptshop", category="Phép", sheet="DS bo Q&A", row=r,
               question=q, answer="Trả lời mẫu cho câu hỏi này.")
        for r, q in enumerate([
            "Nghỉ phép năm được bao nhiêu ngày?",
            "Thủ tục đăng ký nghỉ phép năm gồm những gì?",
        ], start=2)
    ]
    conversations = build_mod.build(rows, build_mod.BuildConfig(
        multiturn_chains=4, paraphrase_variants=1, cross_tenant=0,
        out_of_scope=0, injection=0, tone=0, target=0))
    chains = [c for c in conversations if c["kind"] == "multiturn"]
    assert chains
    for conv in chains:
        assert conv["source"]["sheet"] == "DS bo Q&A"
        assert isinstance(conv["source"]["row"], int)


# ── rebuilding from a corpus (ADR-0075 §3) ───────────────────────────────────


def test_a_rebuild_from_the_frozen_corpus_is_reproducible() -> None:
    """Two builds of the same rows are byte-identical, so a diff is attributable."""
    rows = _rows()
    cfg = build_mod.BuildConfig()
    first = build_mod.build(rows, cfg)
    second = build_mod.build(rows, build_mod.BuildConfig())
    assert [json.dumps(c, ensure_ascii=False, sort_keys=True) for c in first] == \
           [json.dumps(c, ensure_ascii=False, sort_keys=True) for c in second]


def test_a_direct_conversation_without_provenance_fails_the_rebuild(
        tmp_path: Path) -> None:
    """Fail-loud: dropping rows silently would shrink the corpus (make it easier)."""
    broken = tmp_path / "conversations.jsonl"
    broken.write_text(json.dumps({
        "id": "g_direct_000000", "kind": "direct", "tenant": "fptshop",
        "category": "Chung", "turns": [{"user": "Câu hỏi?", "expect": {}}],
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot rebuild"):
        load_corpus(broken)


def test_the_frozen_baseline_still_has_the_sha256_recorded_in_the_handoff() -> None:
    """AD-7: ``baseline_v1`` is immutable — it is the no-regression evidence."""
    import hashlib

    if not BASELINE.is_file():
        pytest.skip(f"{BASELINE} not present (data/ is gitignored)")
    digest = hashlib.sha256(BASELINE.read_bytes()).hexdigest()
    assert digest == (
        "8bbd56c7cbb2f7110322451825ff1c4fafe427e8660a085e0fb876b7b69823c5"), (
        "baseline_v1 changed — it is frozen by ADR-0075 AD-7 and is what proves "
        "the rebuilt corpus did not make the eval easier")


# ── the source file a table document needs (TD-0540) ─────────────────────────


def test_a_markdown_table_becomes_a_real_grid_in_the_source_file() -> None:
    """The pack had no file, so ``kb_table`` was empty in the whole golden lane."""
    from services.runtime.ai.eval.kb_golden_synth_parse import source_file
    from services.runtime.knowledge import table_ingest

    markdown = (
        "Quyết định số QD-BETA-RATE-09 của Khối Beta.\n\n"
        "Điều 1. Bảng định mức hỗ trợ đi lại\n\n"
        "| Chặng đi lại | Định mức một lượt | Ghi chú |\n|---|---|---|\n"
        "| Nội thành | 120.000 | Khối Beta |\n"
        "| Liên tỉnh | 360.000 | Cần CBQL xác nhận |\n")
    kwargs = source_file("fs_beta_rate_table", "Bảng định mức", markdown)
    assert kwargs["object_key"].endswith(".pdf")
    tables = table_ingest.read_tables(kwargs["source_bytes"], kwargs["object_key"])
    assert len(tables) == 1, "the drawn grid is not read back as one table"
    assert tables[0].verdict.grid_source == "raw_grid"
    # Vietnamese survives the render: a corrupted key (`H·ng m·c`) would be a
    # worse corpus defect than the missing table this closes.
    assert tables[0].header.labels[0] == ("Chặng đi lại", "Định mức một lượt",
                                          "Ghi chú")
    assert {row.value_text for row in tables[0].rows} >= {"120.000", "360.000"}


def test_the_source_file_is_byte_stable() -> None:
    """A re-seed must not move a document hash (the pack is deterministic)."""
    from services.runtime.ai.eval.kb_golden_synth_parse import source_file

    markdown = "| A | B |\n|---|---|\n| 1 | 2 |\n"
    assert (source_file("k", "t", markdown)["source_bytes"]
            == source_file("k", "t", markdown)["source_bytes"])


def test_a_document_without_a_table_is_ingested_exactly_as_before() -> None:
    """No table ⇒ no kwargs ⇒ the 13 other fixture documents are untouched."""
    from services.runtime.ai.eval.kb_golden_synth_parse import source_file

    assert source_file("k", "t", "Điều 1. Chỉ có văn xuôi, không có bảng.") == {}


def test_the_pack_has_a_document_whose_grid_reaches_kb_table() -> None:
    """TD-0540 needs a CONSUMER: without one, ``kb_table`` stays empty and R-31
    cannot measure ``tool_grounded`` at all."""
    from services.runtime.ai.eval.kb_golden_synth_pack import load_pack
    from services.runtime.ai.eval.kb_golden_synth_parse import markdown_grid

    with_grid = [d.key for d in load_pack().documents if markdown_grid(d.markdown)]
    assert with_grid, "no fixture document carries a table grid"
