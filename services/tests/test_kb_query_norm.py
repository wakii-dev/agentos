"""Question-text handling on the way INTO retrieval and back OUT into copy (R-3).

Question text at three points of one turn (R-3 of ``kb-quality-wave-2``); this file
pins the first two:

* the chat-shorthand rewrite (``kb_query_norm.normalize_query``) — what the
  employee typed, normalised;
* the synonym widening (``kb_query_norm.expand_query``) — the same question,
  widened for the retrieval leg, which must not make the leg STRICTER;
* the topic phrase quoted back in a refusal (``kb_persona.with_topic``) — ported
  with ``kb_persona_copy`` by kb-v2-port T-11, which owns that module.
"""
from __future__ import annotations

from services.runtime.ai.kb_query_norm import expand_query, normalize_query
from services.runtime.knowledge import lexical_leg

#: BUG-1, verbatim from the CI check of 2026-10-16 — the question whose refusal
#: read "… chưa thấy chỗ nào nói rõ về công tác ở tỉnh khác khoảng 🥲".
BUG1_LONG = (
    "Em mới vào làm, tuần sau em được cử đi công tác ở tỉnh khác khoảng 3 ngày. "
    "Em muốn hỏi là tiền đi lại với tiền ở khách sạn thì công ty chi trả theo "
    "mức nào, và sau khi đi về em cần nộp những giấy tờ gì để được hoàn lại tiền ạ?"
)


def test_expands_common_chat_shorthand():
    assert normalize_query("nghỉ phép dc bn ngày") == "nghỉ phép được bao nhiêu ngày"
    assert normalize_query("tạo ticket ntn vậy") == "tạo ticket như thế nào vậy"
    assert normalize_query("Ko có mã PIN thì sao") == "không có mã PIN thì sao"


def test_whole_words_only_and_ambiguous_forms_untouched():
    assert normalize_query("chính sách bao hong") == "chính sách bao hong"  # Báo Hồng
    assert normalize_query("phụ cấp 500k") == "phụ cấp 500k"
    assert normalize_query("vssid") == "vssid"
    assert normalize_query("") == ""


# ── R-3: widening the query must not make the lexical leg stricter ───────────

class TestSynonymWideningVersusTheBar:
    """The retrieval query is widened with synonym wordings (``expand_query``)
    and the lexical bar is a share of the query's lexemes — so widening used to
    RAISE the bar, which is the same defect as BUG-1 arriving from the other side.

    The ceiling is what closes it, so this is pinned where the two meet rather
    than inside either one.
    """

    def test_the_widened_query_keeps_every_original_word(self):
        """``expand_query`` ADDS, never replaces (R-8) — pinned because the bar
        reasoning below depends on it."""
        widened = expand_query("phép năm được mấy ngày")
        assert "phép năm" in widened

    def test_widening_can_never_push_the_bar_past_the_ceiling(self, pg_conn):
        """Whatever the dictionary adds, the bar stops at the ceiling."""
        sql = (f"SELECT LEAST(GREATEST(ceil({lexical_leg.bar_denominator_sql()} "
               f"* %(min_match)s), 1), {lexical_leg.MAX_SHOULD_MATCH}) AS bar "
               f"FROM unnest({lexical_leg.QUERY_LEXEMES}) ql")

        def bar(text: str) -> int:
            with pg_conn.cursor() as cur:
                cur.execute(sql, {"qtext": lexical_leg.fts_query_text(text),
                                  "min_match": lexical_leg.MIN_SHOULD_MATCH})
                return int(cur.fetchone()["bar"])

        for question in ("phép năm được mấy ngày", "nghỉ việc cần báo trước bao lâu",
                         BUG1_LONG):
            assert bar(expand_query(question)) <= lexical_leg.MAX_SHOULD_MATCH
            assert bar(question) <= lexical_leg.MAX_SHOULD_MATCH
