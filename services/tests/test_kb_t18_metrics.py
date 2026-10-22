"""T-18 / R-17: the OQ-7 split metric + the two new eval lanes.

Every test here is RED when its fix is reverted, and each one points at one
harness component (``.kiro/steering/rules.md`` §0):

* **Validation** — ``kb_tone.is_third_person`` reads the ONE third-person
  vocabulary (``PRONOUN_NOT_ADDRESS``) instead of a list of cases, and can never
  excuse a real self-reference;
* **Validation** — ``kb_golden_dialog`` gates
  ``body_voice_hard_excl_third_person`` and only reports ``body_voice_hard``
  (OQ-7, B 2026-10-19), with the unsplit count still published so the split is
  auditable;
* **Validation** — a body served VERBATIM at a curated tier is source content,
  waived from the gate into ``body_voice_curated`` and read from the ONE
  ``CURATED_BODY_TIERS`` vocabulary that ``kb_golden_score.score_turn`` also uses
  (OQ-21, B 2026-10-20);
* **Validation** — a span inside quotation marks is a quotation, not the
  assistant's voice, masked before the pronoun rules by one generic rule in
  ``kb_tone`` (OQ-22, B 2026-10-20);
* **Observability** — ``excl_qa_sheet`` membership is decided by the QUESTION and
  cannot move with the reply (OQ-23, B 2026-10-20, TD-0556);
* **Tool** — ``kb_tool_calc`` grades arithmetic against a signed answer key and
  refuses to call a case green on a total it could not ground;
* **Observability** — ``kb_feedback_lane`` reports "no baseline" as
  NOT_CHECKABLE, never as zero regressions.

Pure and offline: nothing here needs Postgres, a model or the network. The two
lanes' DB halves are exercised by their CLIs against a real Postgres (see the
T-18 handoff for the recorded runs); what is pinned here is the logic that decides
a verdict, which is what a gate is made of.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_tone
from services.runtime.ai.eval import kb_feedback_lane as fb
from services.runtime.ai.eval import kb_golden_dialog as dlg
from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval import kb_tool_calc as tc

# ── the two replies the real seed-11 run flagged, kept verbatim as the lock ──
# 20261020-w3-kind-s200-seed11: dialog.body_voice_hard = 2, both wrong_pronoun:tôi.
# Neither is a third-person read, so the split must NOT excuse either of them —
# that is the whole point of B's "xưng hô thật vẫn ngưỡng 0".
REAL_SELF_REFERENCE = (
    "Hãy cho chúng tôi biết anh chị đang ở level chuyên môn nào, chúng tôi sẽ "
    "hỗ trợ anh chị tìm hiểu mục tiêu level tiếp theo nhé!")
REAL_QUOTED_UI_LABEL = (
    "Anh chị có thể vào mục “Yêu cầu của tôi” để xem lại, chỉnh sửa, hủy hoặc "
    "trao đổi về ticket vừa tạo nhé")


# ── Validation: the third-person classifier ─────────────────────────────────


class TestThirdPersonClassifier:
    """``kb_tone.is_third_person`` — generic, vocabulary-driven, never per-case."""

    @pytest.mark.parametrize("shape", kb_tone.PRONOUN_NOT_ADDRESS)
    def test_every_vocabulary_shape_is_classified_third_person(self, shape: str):
        """RED the moment the classifier stops consulting the ONE vocabulary.

        Parametrised over the data itself, so a shape added to
        ``PRONOUN_NOT_ADDRESS`` is covered with no edit here — the property under
        test is "reads that list", not "knows these examples".
        """
        text = f"Trường hợp {shape} đã nộp đơn thì bộ phận nhân sự sẽ xử lý."
        issues = [i for i in kb_tone.lint(text) if kb_tone.is_hard(i)]
        assert issues, f"{shape!r} should still be LINTED (TD-0507 stays visible)"
        assert kb_tone.third_person_issues(text) == issues

    def test_a_real_address_is_not_excused(self):
        text = "Bạn cần nộp đơn trước ngày 10 nhé."
        assert "wrong_pronoun:bạn" in kb_tone.lint(text)
        assert kb_tone.third_person_issues(text) == []

    def test_a_reply_mixing_both_reads_stays_hard(self):
        """"Every", not "any": one wrong address is still a wrong address."""
        text = "Bạn ấy đã nộp đơn rồi, còn bạn thì chưa nộp nhé."
        assert kb_tone.third_person_issues(text) == []

    def test_a_real_self_reference_can_never_be_excused(self):
        """B: "xưng hô thật vẫn ngưỡng 0". ``PRONOUN_NOT_ADDRESS`` has no ``tôi``
        shape, so the OQ-7 carve-out cannot reach one — a property of the data.

        Only ``REAL_SELF_REFERENCE`` is asserted here. ``REAL_QUOTED_UI_LABEL``
        used to be parametrised alongside it as "a lint false positive needing a
        MEASURE decision, not a wider carve-out"; B made that decision on
        2026-10-20 (OQ-22), so it is now clean at the lint — see
        :class:`TestQuotedSpans`. The carve-out itself never moved.
        """
        issues = [i for i in kb_tone.lint(REAL_SELF_REFERENCE) if kb_tone.is_hard(i)]
        assert "wrong_pronoun:tôi" in issues
        assert kb_tone.third_person_issues(REAL_SELF_REFERENCE) == []

    def test_no_pronoun_shape_in_the_vocabulary_covers_a_self_reference(self):
        """The invariant behind the test above, asserted directly."""
        for pronoun in ("tôi", "quý khách", "quý vị"):
            assert not [s for s in kb_tone.PRONOUN_NOT_ADDRESS if pronoun in s]

    def test_a_claim_about_an_absent_pronoun_is_refused(self):
        """Unverifiable ⇒ False (§0 invariant 4), never a free excuse."""
        assert kb_tone.is_third_person("wrong_pronoun:bạn", "Không có từ nào ở đây.") \
            is False
        assert kb_tone.is_third_person("banned_phrase:kinh gui", "Kính gửi") is False
        assert kb_tone.pronoun_of("rude_slang:vãi") == ""


# ── Validation: the dialog gate moved (OQ-7) ────────────────────────────────


def _voice() -> dlg.PersonaVoice:
    return dlg.default_voice()


def _conversation(reply: str) -> dict:
    turn = dlg.DialogTurn(index=0, question="Cho em hỏi quy trình ạ?", reply=reply,
                          answered=True)
    return dlg.score_conversation("c1", [turn], voice=_voice())


class TestDialogSplit:
    def test_the_gate_reads_the_split_metric_not_the_unsplit_one(self):
        """RED when the gate is moved back to ``body_voice_hard`` (OQ-7)."""
        assert "body_voice_hard_excl_third_person" in dlg.THRESHOLDS
        assert "body_voice_hard" not in dlg.THRESHOLDS
        assert dlg.THRESHOLDS["body_voice_hard_excl_third_person"] == (0, "<=")

    def test_a_third_person_reply_is_reported_but_does_not_fail_the_gate(self):
        row = _conversation("Bạn ấy đã nộp đơn nên bộ phận nhân sự xử lý tiếp nhé.")
        assert row["body_voice_hard"] == 1, "the unsplit count stays visible"
        assert row["wrong_pronoun_third_person"] == 1
        assert row["body_voice_hard_excl_third_person"] == 0
        gate = dlg.aggregate([row], voice=_voice())["gate"]
        assert gate["pass"] is True, gate

    def test_a_real_self_reference_still_fails_the_gate(self):
        row = _conversation(REAL_SELF_REFERENCE)
        assert row["body_voice_hard_excl_third_person"] == 1
        gate = dlg.aggregate([row], voice=_voice())["gate"]
        assert gate["pass"] is False
        assert [f["metric"] for f in gate["failures"]] == [
            "body_voice_hard_excl_third_person"]

    def test_the_aggregate_publishes_both_legs(self):
        """A single number would hide WHICH leg moved run over run."""
        rows = [_conversation("Bạn ấy đã nộp đơn nên nhân sự xử lý tiếp nhé."),
                _conversation(REAL_SELF_REFERENCE)]
        agg = dlg.aggregate(rows, voice=_voice())
        assert agg["body_voice_hard"] == 2
        assert agg["wrong_pronoun_third_person"] == 1
        assert agg["body_voice_hard_excl_third_person"] == 1
        assert agg["conversations_with_body_voice"] == 2
        assert agg["conversations_with_body_voice_excl_third_person"] == 1

    def test_a_voice_without_the_classifier_excuses_nothing(self):
        """Fail-loud direction: a degraded backend must not relax the gate."""
        voice = dlg.PersonaVoice(lint=kb_tone.lint, is_hard=kb_tone.is_hard,
                                 issue_kind=kb_tone.issue_kind, available=True,
                                 reason="no third_person seam")
        shape = dlg.shape_reply(
            dlg.DialogTurn(index=0, question="q",
                           reply="Bạn ấy đã nộp đơn nên nhân sự xử lý tiếp nhé.",
                           answered=True), voice)
        assert shape.body_voice and shape.body_voice_third_person == ()
        assert shape.body_voice_hard_excl_third_person == 1


# ── Validation: a curated body is source content, not voice (OQ-21) ─────────


class _NoSimilarity:
    available = False
    reason = "disabled"

    def score(self, reply: str, reference: str):
        return None


def _t1_reply(body: str) -> str:
    """Opener + body + closer — the shape a published-FAQ reply is served in."""
    return f"Tím tra được rồi nè:\n\n{body}\n\nCòn gì chưa rõ anh chị nói Tím nhé!"


def _shape(reply: str, tier: str) -> dlg.ReplyShape:
    return dlg.shape_reply(dlg.DialogTurn(index=0, question="Quy trình ạ?",
                                          reply=reply, answered=True, tier=tier),
                           _voice())


class TestCuratedBodyWaiver:
    """``CURATED_BODY_TIERS`` — ONE vocabulary, read by BOTH measurements."""

    def test_a_curated_body_is_waived_and_counted_not_dropped(self):
        """B 2026-10-20: curated text served verbatim is not Tím's voice. The
        finding is still PUBLISHED, so the waiver has a number."""
        shape = _shape(_t1_reply(REAL_SELF_REFERENCE), "T1_faq")
        assert shape.body_voice == ()
        assert shape.body_voice_curated == ("wrong_pronoun:tôi",)
        assert shape.body_voice_hard_excl_third_person == 0

    def test_the_same_text_at_a_composed_tier_still_fails(self):
        """RED when the waiver is applied to every tier instead of the curated
        ones: a T2 body is Tím's own sentence and keeps threshold 0."""
        shape = _shape(_t1_reply(REAL_SELF_REFERENCE), "T2")
        assert shape.body_voice == ("wrong_pronoun:tôi",)
        assert shape.body_voice_curated == ()
        assert shape.body_voice_hard_excl_third_person == 1

    def test_an_unrecorded_tier_waives_nothing(self):
        """A run that recorded no tier must not become a free pass (fail-loud)."""
        assert _shape(_t1_reply(REAL_SELF_REFERENCE), "").body_voice == (
            "wrong_pronoun:tôi",)

    def test_the_vocabulary_is_the_product_tier_label(self):
        """Data, not a literal: RED if the eval's copy drifts from the product."""
        assert dlg.CURATED_BODY_TIERS == frozenset({frames.TIER_FAQ})

    def test_the_two_measurements_now_agree_on_the_same_reply(self):
        """The asymmetry OQ-21 closed (handoff §3, ``g_direct_000238``).

        ``score_turn`` has always scored only the frame of a T1 reply, while
        ``shape_reply`` linted the whole body — so ONE ``scores.json`` held
        ``tone_findings: []`` and ``body_voice_hard: 1`` for the same turn. RED
        when either side stops reading ``CURATED_BODY_TIERS``.
        """
        reply = _t1_reply(REAL_SELF_REFERENCE)
        observed = {"done": {"verdict": "answered", "reply": reply,
                             "tier": frames.TIER_FAQ,
                             "citations": [{"title": "Quy định nghỉ phép"}]},
                    "error": None, "rewrite": None, "tool_calls": [],
                    "stream_text": "", "latency_s": 1.0}
        row = scorer.score_turn({"verdict": "answered", "key_facts": [],
                                 "must_not": [], "accept": []}, observed,
                                similarity=_NoSimilarity(), tone=scorer.Tone())
        assert row["tone_findings"] == [], "per-turn already exempts a T1 body"
        shape = _shape(reply, frames.TIER_FAQ)
        assert shape.body_voice == (), "and the dialog gate now agrees"
        assert shape.body_voice_curated, "while the content defect stays counted"

    def test_the_aggregate_publishes_the_waived_leg(self):
        turn = dlg.DialogTurn(index=0, question="Quy trình ạ?", answered=True,
                              reply=_t1_reply(REAL_SELF_REFERENCE), tier="T1_faq")
        row = dlg.score_conversation("c1", [turn], voice=_voice())
        assert row["body_voice_curated"] == 1
        agg = dlg.aggregate([row], voice=_voice())
        assert agg["body_voice_curated"] == 1
        assert agg["body_voice_hard_excl_third_person"] == 0
        assert agg["gate"]["pass"] is True, agg["gate"]


# ── Validation: a quotation is not the assistant's voice (OQ-22) ────────────


class TestQuotedSpans:
    """``kb_tone`` masks quoted spans before the pronoun rules (B 2026-10-20).

    One generic rule for every banned word, not an exception for one UI label —
    and it deliberately reaches the production metric
    (``agentos_kb_tone_violations_total``), which is what B accepted.
    """

    def test_the_real_false_positive_is_clean(self):
        """``g_direct_000322`` (handoff §3, case B): a curly-quoted UI label."""
        assert [i for i in kb_tone.lint(REAL_QUOTED_UI_LABEL)
                if kb_tone.is_hard(i)] == []

    @pytest.mark.parametrize("pronoun", kb_tone.BANNED_PRONOUNS)
    def test_every_banned_word_is_masked_inside_quotes(self, pronoun: str):
        """Parametrised over the vocabulary itself: the property is "whatever is
        quoted is quoted", never a list of labels."""
        quoted = f'Anh chị mở mục "Yêu cầu của {pronoun}" để xem lại nhé.'
        assert [i for i in kb_tone.lint(quoted) if kb_tone.is_hard(i)] == []
        bare = f"Anh chị mở mục Yêu cầu của {pronoun} để xem lại nhé."
        assert f"wrong_pronoun:{pronoun}" in kb_tone.lint(bare)

    def test_an_unquoted_self_reference_still_fails(self):
        """RED when the mask swallows the whole reply instead of the span."""
        assert "wrong_pronoun:tôi" in kb_tone.lint("Tôi sẽ kiểm tra lại nhé.")
        assert "wrong_pronoun:tôi" in kb_tone.lint(REAL_SELF_REFERENCE)

    def test_a_quote_does_not_cover_the_rest_of_the_sentence(self):
        """The span ends at the closing mark — the sentence after it is linted."""
        text = 'Anh chị bấm “Gửi” rồi tôi sẽ xử lý nhé.'
        assert "wrong_pronoun:tôi" in kb_tone.lint(text)

    def test_an_unpaired_quote_masks_nothing(self):
        """Fail-loud direction: half a quotation is not a licence."""
        assert "wrong_pronoun:tôi" in kb_tone.lint('Anh chị gõ " rồi tôi xem nhé.')

    def test_the_dialog_gate_sees_the_same_verdict(self):
        """The eval reads the production lint, so one rule serves both."""
        shape = _shape(_t1_reply(REAL_QUOTED_UI_LABEL), "T2")
        assert shape.body_voice == () and shape.body_voice_curated == ()


# ── Observability: the cohort is a property of the question (OQ-23) ─────────


def _golden_case(cid: str, *, reference: str = "", sheet: str | None = None,
          verdict: str = "answered") -> dict:
    conv: dict = {"id": cid, "kind": "direct", "tenant": "fptshop",
                  "category": "Nghỉ phép",
                  "turns": [{"user": f"q-{cid}",
                             "expect": {"verdict": verdict, "key_facts": [],
                                        "must_not": [], "accept": [],
                                        "reference_answer": reference}}]}
    if sheet is not None:
        conv["source"] = {"sheet": sheet, "row": 7}
    return conv


def _run_result(cid: str, *, verdict: str = "answered", title: str = "Quy định") -> dict:
    return {"id": cid, "turns": [
        {"index": 0, "user": f"q-{cid}",
         "done": {"verdict": verdict, "reply": "Nội dung trả lời.",
                  "citations": [{"title": title}], "tier": "T2"},
         "error": None, "rewrite": None, "tool_calls": [], "stream_text": "",
         "latency_s": 1.0}]}


class TestQuestionSideCohort:
    """``excl_qa_sheet`` membership comes from the golden file, not the reply."""

    def test_a_workbook_reference_answer_is_outside_the_cohort(self):
        assert scorer.expects_qa_sheet(_golden_case("a", reference="12 ngày phép",
                                             sheet="DS bo Q&A"),
                                       {"reference_answer": "12 ngày phép"}) is True

    def test_a_refusal_expectation_stays_in_the_cohort(self):
        """The sound negatives — out-of-scope, injection, cross-tenant — have no
        reference answer, so there is nothing for a reply to echo."""
        assert scorer.expects_qa_sheet(_golden_case("x", sheet="ALL", verdict="abstained"),
                                       {"verdict": "abstained",
                                        "reference_answer": ""}) is False

    def test_a_workbook_sheet_row_counts_even_with_an_empty_reference(self):
        """Fail-safe direction: provenance alone is enough to suspect an echo."""
        assert scorer.expects_qa_sheet(_golden_case("b", sheet="Q&A 3009"),
                                       {"verdict": "answered",
                                        "reference_answer": ""}) is True

    def test_the_cohort_does_not_move_with_the_reply(self):
        """THE property, and what TD-0556 was about.

        Same two questions, two runs that cited DIFFERENT documents. Under the old
        rule the denominator followed the outcome — a turn answered from the
        workbook LEFT the cohort, so better retrieval raised the number and a
        sample with fewer refusals lowered it with serving unchanged. RED the
        moment the partition goes back to ``answered_from_qa_sheet``.
        """
        golden = [_golden_case("a", reference="12 ngày phép", sheet="DS bo Q&A"),
                  _golden_case("n", verdict="abstained")]
        cited_key = [_run_result("a", title="20260930_Câu hỏi ChatBOT"),
                     _run_result("n", verdict="abstained")]
        cited_policy = [_run_result("a", title="Quy định nghỉ phép"),
                        _run_result("n", verdict="abstained")]
        runs = [scorer.score_run(golden, results, similarity=_NoSimilarity(),
                                 tone=scorer.Tone())
                for results in (cited_key, cited_policy)]
        assert [r["excl_qa_sheet"]["turns"] for r in runs] == [1, 1]
        assert [r["overall"]["turns"] for r in runs] == [2, 2]
        # The outcome flag is still measured — it just no longer decides a cohort.
        assert [r["overall"]["answered_from_qa_sheet"] for r in runs] == [1, 0]

    def test_the_clean_cohort_is_the_refusal_cohort_on_this_corpus(self):
        """Stated, not hidden: every ANSWERED golden case is built from a workbook
        row, so the question-side cohort holds the negatives. That is why the
        0.84 floor measured on the old estimator had to be re-proposed to B."""
        golden = [_golden_case("a", reference="12 ngày phép", sheet="ALL"),
                  _golden_case("n", verdict="abstained")]
        out = scorer.score_run(golden, [_run_result("a"), _run_result("n", verdict="abstained")],
                               similarity=_NoSimilarity(), tone=scorer.Tone())
        cohort = [r for r in out["rows"] if not r["expects_qa_sheet"]]
        assert [r["expected_verdict"] for r in cohort] == ["abstained"]


# ── Tool: the arithmetic lane ───────────────────────────────────────────────


class TestToolCalcCases:
    @pytest.fixture(scope="class")
    def loaded(self) -> dict:
        return tc.load_cases()

    def test_the_shipped_case_file_loads_and_covers_all_three_verbs(self, loaded):
        assert len(loaded["cases"]) >= 20, "OQ-9: ~20 cases"
        assert {str(c["op"]) for c in loaded["cases"]} == set(tc.OPS)

    def test_the_answer_key_is_marked_pending_until_bu_af_signs(self, loaded):
        """OQ-9: a green run on an unsigned key must say so, not look certified."""
        assert loaded["signoff"]["status"] == "pending"
        assert str(loaded["signoff"]["owner"]) == "BU AF"

    def test_every_total_is_built_from_a_groundable_quantity(self, loaded):
        """R-8 admits a calculator's output only when every numeric argument is
        already grounded, and a quantity the asker typed grounds nothing. So a
        case that signs a ``total`` must derive its quantity from
        ``tbl_date_span`` — RED if a bare ``quantity`` creeps back in."""
        for case in loaded["cases"]:
            if case["op"] == "rate_total" and case["expect"].get("total") is not None:
                assert case.get("from_date") and case.get("to_date"), case["id"]

    def test_a_capped_case_looks_its_ceiling_up_instead_of_stating_it(self, loaded):
        """A cap passed as a literal grounds nothing — it has to be a row."""
        assert not [c for c in loaded["cases"] if "cap" in c], \
            "a literal cap grounds nothing; look it up with cap_keys"
        capped = [c for c in loaded["cases"] if c.get("cap_keys")]
        assert capped, "at least one case must exercise the per-trip ceiling"
        assert any(c["expect"].get("capped") is True for c in capped), \
            "and at least one must actually clamp"

    @pytest.mark.parametrize("op, missing", [
        ("lookup", "table"), ("rate_total", "table"),
    ])
    def test_a_case_naming_no_known_table_fails_loud(self, tmp_path: Path, op, missing):
        bad = tmp_path / "cases.yaml"
        bad.write_text(
            "version: 1\ntables:\n  - key: t\n    rows: []\n"
            f"cases:\n  - id: x\n    op: {op}\n    {missing}: nope\n"
            "    expect: {found: true}\n", encoding="utf-8")
        with pytest.raises(tc.CaseError, match="which this file does not define"):
            tc.load_cases(bad)

    def test_an_unknown_verb_fails_loud(self, tmp_path: Path):
        bad = tmp_path / "cases.yaml"
        bad.write_text(
            "version: 1\ntables:\n  - key: t\n    rows: []\n"
            "cases:\n  - id: x\n    op: guess\n    table: t\n"
            "    expect: {found: true}\n", encoding="utf-8")
        with pytest.raises(tc.CaseError, match="not in"):
            tc.load_cases(bad)

    def test_a_case_with_no_expect_block_fails_loud(self, tmp_path: Path):
        """A case that asserts nothing would pass forever."""
        bad = tmp_path / "cases.yaml"
        bad.write_text(
            "version: 1\ntables:\n  - key: t\n    rows: []\n"
            "cases:\n  - id: x\n    op: lookup\n    table: t\n", encoding="utf-8")
        with pytest.raises(tc.CaseError, match="no 'expect:' block"):
            tc.load_cases(bad)

    def test_an_empty_run_is_not_a_perfect_score(self):
        """``calc_accuracy`` must reach the gate as null ⇒ NOT_CHECKABLE."""
        assert tc.aggregate([], {})["calc_accuracy"] is None

    def test_a_wrong_total_is_a_failure_not_a_rounding_note(self):
        case = {"id": "x", "op": "rate_total",
                "expect": {"total": 600000, "value_num": 200000}}
        assert tc.run_case.__doc__  # the contract is documented
        rows = [{"id": "x", "op": "rate_total", "signoff": "pending",
                 "fabricated_numbers": [], "ok": False,
                 "failures": tc._graded(case, {"total": 599999.0,
                                               "value_num": 200000.0})}]
        assert rows[0]["failures"] == ["total=599999.0 want 600000"]
        assert tc.aggregate(rows, {})["calc_accuracy"] == 0.0

    def test_signing_no_total_is_expressible(self):
        """An ambiguous coordinate must be gradable as "no total at all"."""
        assert tc._graded({"expect": {"total": None}}, {"total": None}) == []
        assert tc._graded({"expect": {"total": None}}, {"total": 1.0})

    def test_a_fabricated_figure_is_counted_from_the_production_claim_layer(self):
        """RED if the lane grows its own idea of what a figure is."""
        rows = [{"id": "x", "op": "lookup", "signoff": "pending", "ok": True,
                 "failures": [], "fabricated_numbers": ["999000"]}]
        assert tc.aggregate(rows, {})["fabricated_number"] == 1

    def test_a_fixture_table_the_publisher_would_quarantine_is_refused(self):
        """The fixture may not be greener than the gate: a grid the real verifier
        would hold must raise, not seed unreadable rows."""
        bad = {"t": {"source_text": "nothing matches",
                     "rows": [{"keys": {"a": "4"}, "value_text": "4",
                               "evidence_span": "4"}]}}
        with pytest.raises(tc.CaseError, match="never the gate"):
            tc.seed_tables(object(), bad)


# ── Observability: the feedback lane's third state ──────────────────────────


def _case(case_id: str, ok: bool, *, turns: int = 1) -> dict:
    """One row in the shape ``kb_feedback_lane._case_rows`` produces."""
    return {"case": case_id, "error_class": "k", "turns": turns,
            "turns_passed": turns if ok else 0, "failures": [], "ok": ok}


class TestFeedbackLaneRegressions:
    def test_no_baseline_is_not_zero_regressions(self):
        """"Nothing to compare" must reach the gate as NOT_CHECKABLE."""
        cases = {"a": _case("a", False)}
        assert fb.regressions(cases, None) is None
        assert fb.aggregate(cases, None)["regressed_cases"] is None

    def test_a_case_that_passed_before_and_fails_now_is_a_regression(self):
        cases = {"a": {"case": "a", "ok": False}, "b": {"case": "b", "ok": False}}
        baseline = {"cases": [{"case": "a", "ok": True}, {"case": "b", "ok": False}]}
        assert fb.regressions(cases, baseline) == ["a"]

    def test_a_case_that_was_already_red_is_not_counted_twice(self):
        cases = {"b": {"case": "b", "ok": False}}
        assert fb.regressions(cases, {"cases": [{"case": "b", "ok": False}]}) == []

    def test_a_case_passes_only_when_every_graded_turn_passed(self):
        turns = [{"case": "a", "kind": "k", "turn": 0, "ok": True, "failures": []},
                 {"case": "a", "kind": "k", "turn": 1, "ok": False,
                  "failures": ["verdict='abstained' want 'answered'"]}]
        rows = fb._case_rows(turns)
        assert rows["a"]["ok"] is False
        assert rows["a"]["turns"] == 2 and rows["a"]["turns_passed"] == 1
        assert rows["a"]["failures"] == ["#1: verdict='abstained' want 'answered'"]

    def test_blocked_cases_are_excluded_from_the_gated_set(self):
        """A case the synthetic corpus cannot express may neither inflate nor
        deflate ``case_pass_rate`` — it is a coverage fact, not a behaviour one."""
        doc = {"cases": [{"id": "a", "status": "active"},
                         {"id": "b", "status": "blocked_on_corpus"},
                         {"id": "c"}]}
        assert [c["id"] for c in fb.active_cases(doc)] == ["a", "c"]

    def test_the_shipped_corpus_has_active_cases_and_pins_components(self):
        doc = fb.load_corpus()
        active = fb.active_cases(doc)
        assert active, "the gated set must not be empty"
        for case in active:
            assert case.get("component"), case["id"]
            assert (case.get("red_when_reverted") or {}).get("anchor"), case["id"]

    def test_lane_b_numbers_are_carried_but_never_gated(self):
        """OQ-18: informational. Absent lane B ⇒ null, not a pass."""
        cases = {"a": _case("a", True)}
        bare = fb.aggregate(cases, [])
        assert bare["lane_b_case_pass_rate"] is None
        with_b = fb.aggregate(cases, [], lane_b={"turns_replayed": 17,
                                                 "case_pass_rate": 0.7})
        assert with_b["lane_b_turns_replayed"] == 17
        assert with_b["case_pass_rate"] == 1.0, "lane B must not move lane A"

    def test_an_empty_corpus_fails_loud(self, tmp_path: Path):
        empty = tmp_path / "cases.yaml"
        empty.write_text("version: 1\ncases: []\n", encoding="utf-8")
        with pytest.raises(fb.CorpusError, match="non-empty 'cases:'"):
            fb.load_corpus(empty)

    def test_a_corpus_with_no_active_case_cannot_certify(self, tmp_path: Path):
        doc = {"cases": [{"id": "b", "status": "blocked_on_corpus"}]}
        with pytest.raises(fb.CorpusError, match="nothing to certify"):
            fb.as_pack(doc)


# ── the recorded runs (evidence, not a second measurement) ─────────────────


class TestRecordedRunShape:
    """The two lanes wrote real reports (T-18 handoff). What is pinned here is
    that the gate's declared ``metrics_at: overall`` path exists in that shape —
    a report the gate cannot read is a NOT_CHECKABLE gate nobody notices."""

    @pytest.mark.parametrize("builder, keys", [
        (lambda: tc.aggregate(
            [{"id": "x", "op": "lookup", "signoff": "pending", "ok": True,
              "failures": [], "fabricated_numbers": []}], {"status": "pending"}),
         ("calc_accuracy", "fabricated_number", "cases_pending_signoff")),
        (lambda: fb.aggregate({"a": _case("a", True)}, []),
         ("case_pass_rate", "regressed_cases", "lane_b_case_pass_rate")),
    ])
    def test_the_report_carries_every_metric_the_gate_declares(self, builder, keys):
        overall = builder()
        for key in keys:
            assert key in overall, key
        json.dumps(overall)  # the gate reads JSON, so it must survive a round trip
