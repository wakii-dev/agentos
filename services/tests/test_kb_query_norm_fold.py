"""Dictionary matching that tolerates how employees TYPE (#2784, HR feedback 4.4).

HR: the chatbot does not understand abbreviations, questions typed without
diacritics, or synonyms ("lap top" vs MTXT). Three causes, each pinned here:

A. a dictionary term matched only its exact diacritics — the synonym "nghỉ việc" never
   fired on "nghi viec";
B. the seed had no laptop entry at all — "laptop" and "lap top" are now both members
   of one synonym group (the gap inside a term stays mandatory: "cadem" ≠ "ca đêm");
C. the KB turn normalised its question WITHOUT the tenant, so the terms HR adds on the
   Dictionary tab (tenant rows) never reached the question FAQ / vector / cache use.

The folding is ONE-directional on purpose: typing fewer marks than the term matches it,
typing different marks never does ("túi" is not the term "tui", "mã" is not "má").
Only SYNONYMS fold (they ADD search words); an abbreviation REWRITES the question, so it
matches only as written. The T1 FAQ gate reads the FAQ's stored wording as stored.

No database: the dictionary is swapped for a table per test.
"""
from __future__ import annotations

import unicodedata
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_query_norm
from services.runtime.ai.kb_query_norm import (
    KIND_ABBREVIATION, KIND_SYNONYM, SHORTHAND, SYNONYMS, expand_query, normalize_query)


@pytest.fixture()
def dictionary(monkeypatch):
    """Swap the dictionary for ``{tenant: {kind: {term: expansion}}}`` (``None`` = shared)."""
    tables: dict[str | None, dict[str, dict[str, str]]] = {
        None: {KIND_ABBREVIATION: dict(SHORTHAND), KIND_SYNONYM: dict(SYNONYMS)}}

    def entries(tenant_id=None):
        shared = tables[None]
        own = tables.get(tenant_id, {}) if tenant_id else {}
        return {kind: {**shared.get(kind, {}), **own.get(kind, {})}
                for kind in (KIND_ABBREVIATION, KIND_SYNONYM)}

    monkeypatch.setattr(kb_query_norm, "shorthand_entries", entries)
    kb_query_norm.invalidate_cache()
    yield tables
    kb_query_norm.invalidate_cache()


# ═══ A — fewer diacritics than the term ═════════════════════════════════════


def test_a_synonym_fires_on_a_question_typed_without_diacritics(dictionary):
    """RED on ``origin/ci``: ``expand_query("nghi viec …")`` returned the text unchanged."""
    assert "thôi việc" in expand_query("nghi viec can bao truoc bao lau")
    assert "nghỉ phép hằng năm" in expand_query("phep nam duoc may ngay")


def test_an_abbreviation_never_rewrites_a_folded_spelling(dictionary):
    """An abbreviation REWRITES the question, so — one word or several — it matches only
    as written (case aside). Folding is for synonyms, which only ADD search words."""
    assert normalize_query("phep nam bao nhieu ngay") == "phep nam bao nhieu ngay"
    assert normalize_query("lich buoi toi") == "lich buoi toi"
    assert normalize_query("lich buối tối") == "lich buổi tối"           # as written
    assert normalize_query("lich Buối  Tối") == "lich buổi tối"          # case, spacing


def test_the_gap_inside_a_term_is_never_optional(dictionary):
    """"cadem" is one word, not the term "ca đêm" (nor "cadem" the term "ca dem")."""
    dictionary["t"] = {KIND_SYNONYM: {"ca đêm": "ca tối"},
                       KIND_ABBREVIATION: {"ca dem": "ca đêm"}}
    assert expand_query("lịch cadem", tenant_id="t") == "lịch cadem"
    assert normalize_query("lịch cadem", tenant_id="t") == "lịch cadem"
    assert "ca tối" in expand_query("lịch ca dem", tenant_id="t")      # synonym folds
    assert normalize_query("lịch ca  dem", tenant_id="t") == "lịch ca đêm"


def test_nothing_matched_returns_the_callers_string_unchanged(dictionary):
    """No rewrite → the caller's own string, not its NFC form."""
    typed = unicodedata.normalize("NFD", "nghỉ phép năm nay")
    assert normalize_query(typed) == typed
    assert normalize_query(typed) != unicodedata.normalize("NFC", typed)


def test_different_diacritics_never_match(dictionary):
    """One direction only: the typed word must AGREE with the term where it has marks."""
    assert normalize_query("cái túi xách") == "cái túi xách"          # term "tui" → "tôi"
    assert normalize_query("Tui nghỉ phép") == "tôi nghỉ phép"
    assert expand_query("nghĩ việc gì") == "nghĩ việc gì"            # not "nghỉ việc"


def test_a_one_word_abbreviation_never_claims_its_bare_spelling(dictionary):
    """An abbreviation REWRITES the question, so a one-word house term matches only as
    written: a tenant "đt" (đào tạo) must not rewrite "dt" (điện thoại), "bé" must not
    rewrite the English "BE", "sếp" must not rewrite "Sep" (tháng 9)."""
    dictionary["t"] = {KIND_ABBREVIATION: {"đt": "đào tạo", "bé": "em bé", "sếp": "quản lý"}}
    assert normalize_query("lịch dt", tenant_id="t") == "lịch dt"
    assert normalize_query("BE team", tenant_id="t") == "BE team"
    assert normalize_query("Sep 2026", tenant_id="t") == "Sep 2026"
    assert normalize_query("lịch ĐT", tenant_id="t") == "lịch đào tạo"     # case aside
    assert normalize_query("hỏi sếp", tenant_id="t") == "hỏi quản lý"


def test_an_unaccented_word_two_terms_could_mean_is_left_alone(dictionary):
    """The ambiguity guard: "nghi om" is a less-marked spelling of BOTH "nghỉ ốm"
    (sick leave) and "nghĩ ốm" — two folding multi-word terms — so nothing is applied."""
    dictionary["t"] = {KIND_ABBREVIATION: {"nghỉ ốm": "nghỉ ốm đau", "nghĩ ốm": "nghĩ là ốm"},
                       KIND_SYNONYM: {"nghỉ ốm": "ốm đau", "nghĩ ốm": "tưởng ốm"}}
    assert normalize_query("nghi om 3 ngày", tenant_id="t") == "nghi om 3 ngày"
    assert normalize_query("nghỉ om 3 ngày", tenant_id="t") == "nghỉ om 3 ngày"   # not as written
    assert expand_query("nghi om 3 ngày", tenant_id="t") == "nghi om 3 ngày"
    assert normalize_query("nghỉ ốm 3 ngày", tenant_id="t") == "nghỉ ốm đau 3 ngày"
    assert "ốm đau" in expand_query("nghỉ om 3 ngày", tenant_id="t")   # ỉ fixes which one


def test_a_decomposed_question_is_matched_like_a_composed_one(dictionary):
    typed = unicodedata.normalize("NFD", "nghỉ phép dc bn ngày")
    assert normalize_query(typed) == "nghỉ phép được bao nhiêu ngày"


# ═══ B — the laptop wording ═════════════════════════════════════════════════


@pytest.mark.parametrize("typed", ["lap top", "laptop", "LAPTOP", "Lap  top"])
def test_every_way_to_type_laptop_reaches_the_policy_wording(dictionary, typed):
    """RED on ``origin/ci``: no laptop entry, and "lap top" ≠ "laptop"."""
    widened = expand_query(f"cấp {typed} cho nhân viên mới")
    assert "máy tính xách tay" in widened and "mtxt" in widened


def test_mtxt_and_the_unaccented_wording_search_laptop_too(dictionary):
    assert normalize_query("chính sách MTXT") == "chính sách máy tính xách tay"
    assert "laptop" in expand_query(normalize_query("chính sách MTXT"))
    assert "laptop" in expand_query("chinh sach may tinh xach tay")


def test_a_wording_already_in_the_question_is_not_added_again(dictionary):
    widened = expand_query("laptop hay máy tính xách tay")
    assert widened.count("laptop") == 1 and "lap top" not in widened


@pytest.mark.parametrize("typed", ["may tinh xach tay", "MÁY TÍNH XÁCH TAY",
                                   "máy tính xách tay cấp"])   # what "mtxt cấp" becomes
def test_one_spelling_of_a_member_is_added_not_both(dictionary, typed):
    """"lap top" next to "laptop" would put "lap" (every unaccented "lập") into the OR
    lexical leg and burn a MAX_SYNONYM_TERMS slot."""
    tail = expand_query(typed)[len(typed):]
    assert "laptop" in tail and "lap top" not in tail


def test_a_decomposed_query_keeps_the_retrieval_widening(dictionary):
    """``retrieve.lexical_expansion_for`` keeps the tail only when the widened text
    STARTS WITH the query it was given — the caller's own string, NFD or not."""
    from services.runtime.knowledge.retrieve import lexical_expansion_for

    query = unicodedata.normalize("NFD", "nghỉ việc cần báo trước bao lâu")
    assert expand_query(query).startswith(query)
    assert "thôi việc" in lexical_expansion_for(query, tenant_id="fptshop")


def test_whole_words_only_is_kept(dictionary):
    assert normalize_query("vssid") == "vssid"
    assert normalize_query("bnhieu") == "bao nhiêu"         # its own term
    assert expand_query("laptopxyz") == "laptopxyz"


# ═══ C — the tenant's own dictionary reaches the turn ═══════════════════════


def test_the_kb_turn_question_uses_the_tenant_dictionary(dictionary):
    """RED on ``origin/ci``: ``KbTurn`` / ``kb_formulations`` / ``kb_followup_topic``
    normalised without the tenant, so an HR-added term never applied."""
    from services.runtime.ai import kb_formulations
    from services.runtime.ai.kb_answer_frames import KbTurn

    dictionary["fptshop"] = {KIND_ABBREVIATION: {"xkd": "xuất kho đi"}}
    turn = KbTurn(conn=None, tenant_id="fptshop", user_sub="u", conversation_id="c",
                  question="hỏi về xkd", clean_question="hỏi về xkd", groups=[], roles=[],
                  turn_id="t1", locale="vi", red=None, started=0.0)
    assert turn.search_question == "hỏi về xuất kho đi"
    assert kb_formulations.asked_question(turn) == "hỏi về xuất kho đi"

    kb_formulations.adopt(turn, "quy trình xkd là gì")
    assert turn.search_question == "quy trình xuất kho đi là gì"

    other = SimpleNamespace(tenant_id="long_chau", clean_question="hỏi về xkd")
    assert kb_formulations.asked_question(other) == "hỏi về xkd"   # not another tenant's


def test_a_replayed_follow_up_uses_the_tenant_dictionary(dictionary, monkeypatch):
    from services.runtime.ai import kb_followup_topic

    dictionary["fptshop"] = {KIND_ABBREVIATION: {"xkd": "xuất kho đi"}}
    monkeypatch.setattr(kb_followup_topic, "_rows", lambda turn: [])
    monkeypatch.setattr(kb_followup_topic, "pinned_question",
                        lambda rows, question: "quy trình xkd là gì")
    turn = SimpleNamespace(tenant_id="fptshop", clean_question="còn xkd thì sao",
                           turn_id="t2", standalone_question="", search_question="")
    kb_followup_topic.pinned(turn)
    assert turn.search_question == "quy trình xuất kho đi là gì"


def test_a_tenant_term_never_reaches_another_tenant(dictionary):
    """The compiled matcher is cached; tenant B's term must not leak into tenant A's
    normalisation however the two are interleaved (red if the cache is keyed on
    anything less than the term set it was compiled from)."""
    dictionary["tenant_b"] = {KIND_ABBREVIATION: {"xkd": "xuất kho đi"},
                              KIND_SYNONYM: {"xuất kho": "xk hàng"}}
    assert normalize_query("hỏi xkd", tenant_id="tenant_b") == "hỏi xuất kho đi"
    assert normalize_query("hỏi xkd", tenant_id="tenant_a") == "hỏi xkd"
    assert expand_query("xuất kho", tenant_id="tenant_a") == "xuất kho"
    assert "xk hàng" in expand_query("xuất kho", tenant_id="tenant_b")
    assert normalize_query("hỏi xkd", tenant_id="tenant_a") == "hỏi xkd"
    assert normalize_query("hỏi xkd") == "hỏi xkd"


class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, *a, **k):
        return None

    def fetchall(self):
        return self._rows


def test_the_t1_overlap_gate_reads_the_faq_as_stored(dictionary, monkeypatch):
    """T1 serves a FAQ VERBATIM with no verifier behind it. Expanding the FAQ side too
    turns "BHXH" and "BHYT" into "bảo hiểm …" and lifts a BHXH FAQ over the overlap bar
    for a BHYT question (4/7 = 0.57 ≥ 0.35) — a wrong answer served verbatim. The FAQ
    side is read as stored (2/6 = 0.33): no T1, T2 answers with a verifier."""
    from services.runtime.ai import kb_answer_router as router

    monkeypatch.setattr(router.tenant_scope, "visible_tenants", lambda conn, t: [t])
    row = {"id": 1, "question": "BHXH đóng mấy %?", "matched_text": "", "sim": 0.95,
           "answer": "8% lương đóng BHXH."}
    conn = SimpleNamespace(cursor=lambda: _Cursor([row]))
    asked = normalize_query("BHYT đóng mấy %?", tenant_id="fptshop")
    assert asked == "bảo hiểm y tế đóng mấy %?"
    hit = router.find_faq(conn, "fptshop", [0.1, 0.2], groups=[], roles=[],
                          question_text=asked)
    assert hit is None
    assert not hasattr(router, "_as_asked")


def test_t1_near_exact_reads_the_faq_as_stored(dictionary, monkeypatch):
    """The verbatim (no-LLM) bar compares the asked question with the FAQ's STORED
    wording — never a dictionary-expanded copy of it."""
    from services.runtime.ai import kb_answer_stages as stages

    seen: list[tuple[str, str]] = []

    class _Stop(Exception):
        pass

    def near_exact(question, faq_question):
        seen.append((question, faq_question))
        raise _Stop

    faq = SimpleNamespace(id=1, answer="a", matched_question="bảo hiểm y tế đóng mấy %",
                          matched_text="", question="BHXH đóng mấy %?")
    monkeypatch.setattr(stages.faq_grounding, "faq_for_turn", lambda *a, **k: faq)
    monkeypatch.setattr(stages.faq_evidence, "is_near_exact", near_exact)
    monkeypatch.setattr(stages.closure, "retrieval_scope_ids", lambda *a, **k: None)
    monkeypatch.setattr(stages.formulations_mod, "resolved_question",
                        lambda turn: "bảo hiểm y tế đóng mấy %")
    monkeypatch.setattr(stages.trace_mod, "trace_of",
                        lambda turn: SimpleNamespace(scope=None, faq={},
                                                     note_faq=lambda *a, **k: None))
    turn = SimpleNamespace(tenant_id="fptshop", standalone_question="", turn_id="t3")
    with pytest.raises(_Stop):
        stages.t1_faq(turn, [0.0], requested=None, visible=[])
    assert seen == [("bảo hiểm y tế đóng mấy %", "BHXH đóng mấy %?")]
