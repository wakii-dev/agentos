"""T-14 / T-5 — KB scope resolver (ADR-0054) + answer verifier (ADR-0050).

Pure-function lane: the protocol and the verifier are decidable without a DB, so
they are tested directly. The PG-backed behaviour (visible-scope SQL, cascade,
routes) lives in ``test_kb_answer_cascade.py`` / ``test_kb_routes.py``.

Covered here:
  * explicit alias match — diacritic/case-insensitive, word-boundary, multi-word
  * single-scope candidates ⇒ resolved; >1 differing ⇒ needs_scope with ONLY the
    scopes the asker can see; >1 co-applicable ⇒ resolved with scope=None
  * NO precedence between scopes: a "more specific" scope never wins automatically
  * R-30 basis precedence: named in the question > chosen this turn > kept on the
    conversation > account; an invisible chosen id is refused (fail-closed) while
    an invisible kept id is dropped
  * T-19/R-26 account scope: exactly one mapped department ⇒ basis ``account``;
    zero / several / unmapped ⇒ no basis (ask-back protocol runs)
  * R-31 clarify rule (``kb_clarify``): section grouping, tie ratio, heading terms
  * verifier: missing marker, unknown citation, ungrounded number, valid answer,
    leftover redaction sentinel, marker stripping
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_clarify as kc
from services.runtime.ai import kb_scope as ks
from services.runtime.ai.kb_answer_verify import (
    REASON_LEFTOVER_SENTINEL,
    REASON_NO_MARKER,
    REASON_UNGROUNDED_CLAIM,
    REASON_UNKNOWN_CITATION,
    parse_markers,
    strip_markers,
    verify_answer,
)

TENANT = "long_chau"

FRT = ks.ScopeRow(1, None, None, "Toàn FRT", ("FRT", "toàn tập đoàn"))
LC_ALL = ks.ScopeRow(10, TENANT, None, "Long Châu", ("LC",))
PHARMACY = ks.ScopeRow(11, TENANT, "pharmacy", "Long Châu · Nhà thuốc",
                       ("nhà thuốc", "pharmacy"), ("LC-NT", "LC-NT-2"))
VACCINE = ks.ScopeRow(12, TENANT, "vaccine", "Long Châu · Vaccine",
                      ("vaccine", "tiêm chủng"), ("LC-VX",))
OTHER_TENANT = ks.ScopeRow(20, "fptshop", "ict", "FPTShop · ICT", ("ICT",))

VISIBLE = [FRT, LC_ALL, PHARMACY, VACCINE]


def _hit(document_id: int, scope_ids: list[int]) -> dict:
    return {"document_id": document_id, "scope_ids": scope_ids, "chunk_id": document_id}


# ── folding + explicit mention ───────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "expected"), [
    ("Nhà thuốc", "nha thuoc"),
    ("TIÊM CHỦNG", "tiem chung"),
    ("Đơn  vị", "don vi"),
])
def test_fold_strips_diacritics_and_case(raw, expected):
    assert ks.fold(raw) == expected


def test_explicit_alias_matches_without_diacritics():
    named = ks.match_explicit_scopes("quy trinh nha thuoc the nao?", VISIBLE)
    assert [s.id for s in named] == [PHARMACY.id]


def test_explicit_alias_respects_word_boundary():
    # "ICT" inside "district" must NOT count as naming the ICT scope.
    assert ks.match_explicit_scopes("district office policy", [OTHER_TENANT]) == ()


def test_two_named_scopes_are_ambiguous_not_ranked():
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="nhà thuốc và vaccine khác nhau gì?",
        visible=VISIBLE,
    )
    assert requested.scope is None
    assert [s.id for s in requested.ambiguous] == [PHARMACY.id, VACCINE.id]


def test_single_named_scope_is_honoured():
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="nghỉ phép ở Vaccine?", visible=VISIBLE)
    assert requested.scope is VACCINE
    assert requested.basis == ks.BASIS_EXPLICIT


# ── basis precedence (R-30) ──────────────────────────────────────────────────


def test_explicit_mention_overrides_chosen_scope():
    """R-30 (B 2026-10-09): naming a unit IN the question is the user's newest and
    most specific statement, so it beats the chip they set earlier — which is what
    lets "còn Vaccine?" switch the thread."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="nghỉ phép ở vaccine?", visible=VISIBLE,
        chosen_scope_id=PHARMACY.id,
    )
    assert requested.scope is VACCINE
    assert requested.basis == ks.BASIS_EXPLICIT


def test_chosen_scope_beats_the_kept_conversation_scope():
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="nghỉ phép mấy ngày?", visible=VISIBLE,
        chosen_scope_id=VACCINE.id, kept_scope_id=PHARMACY.id,
    )
    assert requested.scope is VACCINE and requested.basis == ks.BASIS_CHOSEN


def test_kept_conversation_scope_is_inherited_without_the_client_resending():
    """R-30: the server keeps the scope, so a follow-up carries nothing."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="còn cuối tuần thì sao?", visible=VISIBLE,
        kept_scope_id=VACCINE.id,
    )
    assert requested.scope is VACCINE and requested.basis == ks.BASIS_KEPT


def test_kept_scope_beats_the_account_scope():
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-VX",)), question="nghỉ phép mấy ngày?",
        visible=VISIBLE, kept_scope_id=PHARMACY.id,
    )
    assert requested.scope is PHARMACY and requested.basis == ks.BASIS_KEPT


def test_kept_scope_that_is_no_longer_visible_is_dropped_not_an_error():
    """The user did not ask for it this turn (the scope was archived meanwhile), so
    the turn falls through to the weaker bases instead of failing."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="nghỉ phép mấy ngày?", visible=VISIBLE,
        kept_scope_id=OTHER_TENANT.id,
    )
    assert requested.scope is None and requested.basis == ""


def test_chosen_scope_outside_tenant_is_refused():
    with pytest.raises(ks.UnknownScopeError):
        ks.resolve_requested_scope(
            ks.AskerScope(TENANT), question="x", visible=VISIBLE,
            chosen_scope_id=OTHER_TENANT.id,
        )


def test_invisible_chosen_scope_is_refused_even_when_the_question_names_one():
    """Fail-closed: a forged id is rejected before precedence is applied, so it
    can never be laundered by also naming a scope."""
    with pytest.raises(ks.UnknownScopeError):
        ks.resolve_requested_scope(
            ks.AskerScope(TENANT), question="nghỉ phép ở vaccine?", visible=VISIBLE,
            chosen_scope_id=OTHER_TENANT.id,
        )


def test_chosen_scope_with_no_candidates_is_no_evidence():
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="x", visible=VISIBLE, chosen_scope_id=VACCINE.id)
    resolution = ks.resolve_from_candidates([], requested=requested, visible=VISIBLE)
    assert resolution.status == ks.STATUS_NO_EVIDENCE


def test_kept_scope_with_no_candidates_still_refuses():
    """R-30: an inherited scope goes through the SAME candidate grouping, so it can
    never manufacture an answer out of an empty retrieval."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT), question="x", visible=VISIBLE, kept_scope_id=VACCINE.id)
    assert requested.basis == ks.BASIS_KEPT
    resolution = ks.resolve_from_candidates([], requested=requested, visible=VISIBLE)
    assert resolution.status == ks.STATUS_NO_EVIDENCE


# ── candidate grouping ───────────────────────────────────────────────────────


def test_single_candidate_scope_resolves():
    resolution = ks.resolve_from_candidates(
        [_hit(100, [VACCINE.id]), _hit(101, [VACCINE.id])],
        requested=ks.RequestedScope(), visible=VISIBLE,
    )
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.scope is VACCINE
    assert resolution.basis == ks.BASIS_SINGLE_CANDIDATE


def test_two_scopes_with_different_documents_need_scope():
    resolution = ks.resolve_from_candidates(
        [_hit(100, [PHARMACY.id]), _hit(101, [VACCINE.id])],
        requested=ks.RequestedScope(), visible=VISIBLE,
    )
    assert resolution.status == ks.STATUS_NEEDS_SCOPE
    assert resolution.scope is None
    assert [s.id for s in resolution.options] == [PHARMACY.id, VACCINE.id]


def test_no_precedence_general_scope_does_not_lose_to_specific():
    """A tenant-wide and a BU document both answering ⇒ ask, never prefer."""
    resolution = ks.resolve_from_candidates(
        [_hit(100, [LC_ALL.id]), _hit(101, [VACCINE.id])],
        requested=ks.RequestedScope(), visible=VISIBLE,
    )
    assert resolution.status == ks.STATUS_NEEDS_SCOPE
    assert [s.id for s in resolution.options] == [LC_ALL.id, VACCINE.id]


def test_co_applicable_scopes_resolve_without_electing_one():
    """One document applicable to two scopes: the answer cannot differ, so it is
    answered with scope=None and BOTH labels surfaced (no silent election)."""
    resolution = ks.resolve_from_candidates(
        [_hit(100, [PHARMACY.id, VACCINE.id])],
        requested=ks.RequestedScope(), visible=VISIBLE,
    )
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.scope is None
    assert resolution.basis == ks.BASIS_CO_APPLICABLE
    assert [s.id for s in resolution.options] == [PHARMACY.id, VACCINE.id]


def test_options_exclude_scopes_the_asker_cannot_see():
    """A candidate carrying an invisible scope must not leak it into the options."""
    resolution = ks.resolve_from_candidates(
        [_hit(100, [PHARMACY.id]), _hit(101, [VACCINE.id, OTHER_TENANT.id])],
        requested=ks.RequestedScope(), visible=VISIBLE,
    )
    assert resolution.status == ks.STATUS_NEEDS_SCOPE
    assert OTHER_TENANT.id not in [s.id for s in resolution.options]


def test_candidates_with_only_invisible_scopes_are_no_evidence():
    resolution = ks.resolve_from_candidates(
        [_hit(100, [OTHER_TENANT.id])], requested=ks.RequestedScope(), visible=VISIBLE)
    assert resolution.status == ks.STATUS_NO_EVIDENCE


def test_unlabelled_candidates_are_no_evidence():
    resolution = ks.resolve_from_candidates(
        [_hit(100, [])], requested=ks.RequestedScope(), visible=VISIBLE)
    assert resolution.status == ks.STATUS_NO_EVIDENCE


# ── department mapping / account scope (T-19, R-26) ──────────────────────────


def test_department_codes_map_to_scopes_case_insensitively():
    assert ks.scope_ids_for_departments(VISIBLE, ["lc-vx"]) == [VACCINE.id]
    assert ks.scope_ids_for_departments(VISIBLE, ["LC-NT", "LC-VX"]) == [
        PHARMACY.id, VACCINE.id]
    assert ks.scope_ids_for_departments(VISIBLE, []) == []


def test_account_with_exactly_one_business_unit_becomes_the_basis():
    """R-26: one mapped department is an identity FACT, so it answers a general
    question instead of asking back."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-VX",)), question="nghỉ phép mấy ngày?",
        visible=VISIBLE,
    )
    assert requested.scope is VACCINE
    assert requested.basis == ks.BASIS_ACCOUNT
    assert ks.account_scope(VISIBLE, ("LC-VX",)) is VACCINE


def test_account_with_two_business_units_has_no_basis():
    """Electing one of the asker's units WOULD be a guess ⇒ ask back."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-NT", "LC-VX")), question="nghỉ phép mấy ngày?",
        visible=VISIBLE,
    )
    assert requested.scope is None and requested.basis == ""
    assert ks.account_scope(VISIBLE, ("LC-NT", "LC-VX")) is None


@pytest.mark.parametrize("departments", [(), ("LC-UNKNOWN",), ("",)])
def test_account_without_a_mapped_department_has_no_basis(departments):
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, departments), question="nghỉ phép mấy ngày?",
        visible=VISIBLE,
    )
    assert requested.scope is None and requested.basis == ""
    assert ks.account_scope(VISIBLE, departments) is None


def test_named_scope_beats_the_account_scope():
    """ADR-0054 §2: "câu hỏi nêu tên ngành khác (a) thắng phạm vi tài khoản (b)"."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-VX",)), question="quy trình nhà thuốc thế nào?",
        visible=VISIBLE,
    )
    assert requested.scope is PHARMACY and requested.basis == ks.BASIS_EXPLICIT


def test_account_scope_ignores_a_unit_outside_the_visible_catalog():
    """Fail-closed: a department mapped only to another tenant's scope is not a
    basis (the row is not in ``visible``)."""
    assert ks.account_scope([OTHER_TENANT], ["ICT-DEPT"]) is None


def test_asker_scope_requires_tenant():
    with pytest.raises(ValueError):
        ks.AskerScope("")


# ── R-31 clarify rule (deterministic, conservative) ──────────────────────────


def _chunk(chunk_id: int, section_id: int, *, score: float, path: str,
           text: str, title: str = "Nội quy lao động") -> dict:
    return {"chunk_id": chunk_id, "document_id": 7, "section_id": section_id,
            "score": score, "section_path": path, "text": text, "title": title}


OFFICIAL = _chunk(1, 100, score=0.016, path="Điều 5. Nghỉ phép nhân viên chính thức",
                  text="Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm.")
PROBATION = _chunk(2, 200, score=0.0155, path="Điều 9. Nghỉ phép thử việc",
                   text="Nhân viên thử việc được nghỉ 6 ngày phép mỗi năm.")


def test_two_differing_sections_with_tied_scores_ask_back():
    options = kc.detect([OFFICIAL, PROBATION], question="nghỉ phép mấy ngày?")
    assert [o.section_id for o in options] == [100, 200, kc.ESCAPE_SECTION_ID]
    # R-3 (kb-clarify-intent-first): the label is the CASE, not the heading.
    assert [o.label for o in options[:2]] == ["nhân viên chính thức", "thử việc"]
    assert options[0].document_title == "Nội quy lao động"
    assert options[0].as_option() == {
        "section_id": 100, "label": "nhân viên chính thức",
        "document_title": "Nội quy lao động",
    }


def test_question_naming_the_case_does_not_ask_back():
    """"thử việc" is a discriminating heading term ⇒ the user already chose."""
    assert kc.detect([OFFICIAL, PROBATION],
                     question="nhân viên thử việc nghỉ phép mấy ngày?") == ()


def test_a_clear_winner_is_not_an_ambiguity():
    weaker = dict(PROBATION, score=0.005)
    assert kc.detect([OFFICIAL, weaker], question="nghỉ phép mấy ngày?") == ()


def test_single_section_answers_normally():
    assert kc.detect([OFFICIAL], question="nghỉ phép mấy ngày?") == ()


def test_headings_differing_only_by_number_never_ask_back():
    """The conservatism that keeps the existing E2E answering: "Điều 5" vs
    "Điều 6" carry no case information once structure words + digits are dropped."""
    a = _chunk(1, 100, score=0.016, path="Điều 5. Nghỉ phép hằng năm",
               text="Nhân viên được nghỉ 12 ngày phép mỗi năm.")
    b = _chunk(2, 200, score=0.016, path="Điều 6. Nghỉ phép hằng năm",
               text="Phép năm được cộng dồn tối đa 3 ngày.")
    assert kc.detect([a, b], question="nghỉ phép mấy ngày?") == ()


def test_identical_content_in_two_sections_never_asks_back():
    same = dict(PROBATION, text=OFFICIAL["text"])
    assert kc.detect([OFFICIAL, same], question="nghỉ phép mấy ngày?") == ()


def test_an_unlabelled_preamble_is_never_offered_as_a_case():
    """A flat preamble (``section_path == ""``) is evidence but not a choice — a
    button needs a label, and "the document's intro" is not a case."""
    preamble = _chunk(9, 300, score=0.016, path="", text="Nội quy QĐ-2026-900.")
    options = kc.detect([OFFICIAL, PROBATION, preamble], question="nghỉ phép mấy ngày?")
    assert [o.section_id for o in options] == [100, 200, kc.ESCAPE_SECTION_ID]


def test_the_human_heading_becomes_the_label_when_it_opens_the_section():
    """Real ingest keeps the ladder in ``section_path`` ("Điều 4") and the readable
    heading as the first line of the body — the label must be the readable one."""
    hit = _chunk(1, 100, score=0.016, path="Điều 4",
                 text="Điều 4. Phụ cấp cho nhân sự chính thức\nNhân sự chính thức 300.000 đồng.")
    rival = _chunk(2, 200, score=0.016, path="Điều 8",
                   text="Điều 8. Phụ cấp cho cộng tác viên\nCộng tác viên 150.000 đồng.")
    options = kc.detect([hit, rival], question="phụ cấp bao nhiêu?")
    assert [o.label for o in options[:2]] == ["nhân sự chính thức", "cộng tác viên"]


def test_label_keeps_a_case_word_that_folds_like_a_structure_word():
    """"thử" (probation) folds to "thu" exactly like the ordinal "thứ" — stripping
    by the folded form cut "Nghỉ phép thử việc" down to "việc"."""
    options = kc.detect([OFFICIAL, PROBATION], question="nghỉ phép mấy ngày?")
    assert options[1].label == "thử việc"


def test_hits_without_a_section_id_never_ask_back():
    legacy = {k: v for k, v in PROBATION.items() if k != "section_id"}
    assert kc.detect([OFFICIAL, legacy], question="nghỉ phép mấy ngày?") == ()


def test_options_are_capped():
    cases = ["chinh thuc", "cong tac vien", "thu viec", "thoi vu", "kiem nhiem",
             "hoc viec"]
    hits = [
        _chunk(i, 100 + i, score=0.016, path=f"Điều {i}. Trường hợp {case}",
               text=f"Mức phụ cấp riêng của trường hợp {case}.")
        for i, case in enumerate(cases)
    ]
    options = kc.detect(hits, question="phụ cấp bao nhiêu?")
    # R-4 (kb-clarify-intent-first): ≤ MAX_OPTIONS real cases + the escape button last.
    real = [o for o in options if o.section_id != kc.ESCAPE_SECTION_ID]
    assert len(real) == kc.MAX_OPTIONS == 4
    assert options[-1].section_id == kc.ESCAPE_SECTION_ID


def test_restrict_keeps_only_the_picked_section():
    assert [h["chunk_id"] for h in kc.restrict([OFFICIAL, PROBATION], 200)] == [2]


def test_restrict_on_an_unknown_section_returns_nothing():
    """A forged ``section_id`` matches nothing ⇒ the turn refuses for lack of
    evidence; retrieval already applied the ACL, so nothing widens."""
    assert kc.restrict([OFFICIAL, PROBATION], 999) == []
    assert kc.restrict([OFFICIAL], "abc") == []


@pytest.mark.parametrize(("count", "stop"), [(0, False), (4, False), (5, True), (9, True)])
def test_ask_back_budget(count, stop):
    assert kc.exhausted(count) is stop
    assert kc.MAX_CLARIFY == 5


def test_options_rehydrate_from_persisted_rows():
    rows = [{"section_id": 100, "label": "Điều 5", "document_title": "Nội quy"},
            {"label": "thiếu id"}, "rác"]
    options = kc.options_from_rows(rows)
    assert [o.section_id for o in options] == [100]


# ── verifier ─────────────────────────────────────────────────────────────────

HITS = [
    {"chunk_id": 1, "document_id": 7,
     "text": "Điều 5. Nhân viên được nghỉ 12 ngày phép mỗi năm."},
    {"chunk_id": 2, "document_id": 7,
     "text": "Điều 6. Mức khoán công tác phí là 450.000 đồng mỗi ngày."},
]


def test_verifier_accepts_grounded_answer():
    result = verify_answer("Bạn được nghỉ 12 ngày phép mỗi năm [c:1].", HITS)
    assert result.ok and result.cited_ids == (1,)


def test_verifier_rejects_answer_without_marker():
    assert verify_answer("Bạn được nghỉ 12 ngày.", HITS).reason == REASON_NO_MARKER


def test_verifier_rejects_citation_outside_retrieved_set():
    result = verify_answer("Nghỉ 12 ngày [c:99].", HITS)
    assert not result.ok and result.reason == REASON_UNKNOWN_CITATION
    assert result.detail == ("99",)


def test_verifier_rejects_number_absent_from_cited_chunk():
    result = verify_answer("Bạn được nghỉ 15 ngày phép [c:1].", HITS)
    assert not result.ok and result.reason == REASON_UNGROUNDED_CLAIM
    assert "15" in result.detail


def test_verifier_rejects_number_that_lives_in_an_uncited_chunk():
    """Citing chunk 1 cannot launder a figure that only exists in chunk 2."""
    result = verify_answer("Công tác phí 450.000 đồng [c:1].", HITS)
    assert not result.ok and result.reason == REASON_UNGROUNDED_CLAIM


def test_verifier_normalises_grouped_thousands():
    result = verify_answer("Mức khoán là 450.000 đồng mỗi ngày [c:2].", HITS)
    assert result.ok


def test_verifier_rejects_leftover_redaction_sentinel():
    result = verify_answer("Liên hệ «NAME_1» để biết thêm [c:1].", HITS)
    assert not result.ok and result.reason == REASON_LEFTOVER_SENTINEL


def test_markers_are_parsed_and_stripped():
    text = "Nghỉ 12 ngày [c:1] và phí 450.000 đồng [c: 2]."
    assert parse_markers(text) == [1, 2]
    assert strip_markers(text) == "Nghỉ 12 ngày và phí 450.000 đồng."


# ── intent short-circuit gate (golden 2026-10-09) ────────────────────────────
def test_policy_question_near_an_action_seed_is_not_short_circuited():
    from services.runtime.ai.kb_answer_router import INTENT_POLICY, decide_intent

    d = decide_intent({"action:leave_request": 0.86, "policy_question": 0.85})
    assert d.intent == INTENT_POLICY


def test_clear_smalltalk_still_short_circuits():
    from services.runtime.ai.kb_answer_router import decide_intent

    d = decide_intent({"smalltalk": 0.95, "policy_question": 0.84})
    assert d.intent == "smalltalk" and d.path == "knn"


def test_short_circuit_needs_a_margin_over_policy():
    from services.runtime.ai.kb_answer_router import INTENT_POLICY, decide_intent

    assert decide_intent({"smalltalk": 0.90, "policy_question": 0.895}).intent == INTENT_POLICY


# ── T1 precision guard (golden 2026-10-09) ───────────────────────────────────
def test_faq_runner_up_too_close_with_a_different_answer_is_rejected():
    from services.runtime.ai.kb_answer_router import faq_hit_is_unambiguous

    rows = [{"sim": 0.901, "question": "Không nhận được lương thì làm gì?", "answer": "Liên hệ C&B."},
            {"sim": 0.896, "question": "Xác nhận thu nhập thế nào?", "answer": "Tạo ticket SSC."}]
    assert not faq_hit_is_unambiguous("Không nhận được lương thì làm gì?", rows)


def test_faq_with_no_word_overlap_is_rejected():
    from services.runtime.ai.kb_answer_router import faq_hit_is_unambiguous

    rows = [{"sim": 0.95, "question": "Thắc mắc bảng lương liên hệ ai?", "answer": "C&B"}]
    assert not faq_hit_is_unambiguous("Tuyển thay thế nhân sự văn phòng liên hệ ai?", rows)


def test_clear_faq_hit_is_served():
    from services.runtime.ai.kb_answer_router import faq_hit_is_unambiguous

    rows = [{"sim": 0.95, "question": "Thẻ BHYT giấy còn dùng được không?", "answer": "Dùng VssID."},
            {"sim": 0.90, "question": "Đăng ký VssID", "answer": "Tải app."}]
    assert faq_hit_is_unambiguous("thẻ bhyt giấy có còn dùng không", rows)


def test_unit_name_from_label_and_code_is_an_explicit_mention():
    """Incident 2026-10-09: 'Còn Điện máy thì sao?' matched no scope."""
    from services.runtime.ai.kb_scope import ScopeRow, match_explicit_scopes

    scopes = [ScopeRow(2, "fptshop", "ict", "FPTShop · ICT", ("ict",)),
              ScopeRow(3, "fptshop", "dien_may", "FPTShop · Điện máy", ("dien_may",))]
    assert [s.id for s in match_explicit_scopes("Còn Điện máy thì sao?", scopes)] == [3]
    assert [s.id for s in match_explicit_scopes("ben dien may the nao", scopes)] == [3]
    # the shared tenant prefix alone is NOT a mention of either unit
    assert match_explicit_scopes("FPTShop có chính sách này không?", scopes) == ()
