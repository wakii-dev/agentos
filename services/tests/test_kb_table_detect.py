"""R-31 / T-12 — the deterministic table detector and the planner wiring.

Pure logic where it can be (signal (b) and the hint-prefix derivation need no DB);
``available_table`` / ``should_plan`` / ``wire_table_plan`` are driven with a
monkeypatched ``served_rows`` and a stub planner so the WIRING contract is proven
without a live model — the detector's job is to decide WHETHER to call ``plan()``,
and the load-bearing fact is the ``setattr(turn, TURN_ATTR, plan)`` that lets the
composer's verifier read a real plan.

    bash tmp/pgtest.sh services/tests/test_kb_table_detect.py -q -p no:cacheprovider
"""
from __future__ import annotations

import types

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_table_detect as detect


# ══════════════════════════════════════════════════════════════════════════════
# Signal (b): "the question asks a figure" — STRUCTURAL, no business-word list
# ══════════════════════════════════════════════════════════════════════════════


class TestSignalBIsStructural:

    def test_a_digit_in_the_question_is_a_figure_signal(self):
        assert detect.question_asks_a_figure("cấp 4 đi 35 ngày nhóm 3")

    def test_a_quantity_interrogative_is_a_figure_signal(self):
        assert detect.question_asks_a_figure("đi công tác thì tổng bao nhiêu")
        assert detect.question_asks_a_figure("mỗi ngày được bao nhiêu tiền")

    def test_a_plain_lookup_question_without_a_figure_does_not_trip(self):
        assert not detect.question_asks_a_figure("hồ sơ cần những gì")
        assert not detect.question_asks_a_figure("chứng chỉ có được công nhận không")

    def test_no_business_topic_word_is_hardcoded(self):
        """§6: the signal must be grammar/structure, not a topic list. The module
        source carries no business-topic keyword like the banned 'công tác phí'."""
        import inspect

        src = inspect.getsource(detect).lower()
        assert "công tác phí" not in src and "cong tac phi" not in src
        assert "hồ sơ" not in src and "chứng chỉ" not in src


# ══════════════════════════════════════════════════════════════════════════════
# Signal (a): a published table in scope — read through served_rows (D-6)
# ══════════════════════════════════════════════════════════════════════════════


def _patch_served(monkeypatch, rows):
    from services.runtime.knowledge import table_verify

    monkeypatch.setattr(table_verify, "served_rows",
                        lambda *a, **k: list(rows))


class TestSignalAReadsServedRows:

    def test_no_served_rows_means_no_table(self, monkeypatch):
        _patch_served(monkeypatch, [])
        assert detect.available_table(object(), "t1", scope_ids=[1], hits=[]) is None

    def test_a_table_of_a_retrieved_document_is_preferred(self, monkeypatch):
        _patch_served(monkeypatch, [
            {"table_key": "tbl-999-p1-0"}, {"table_key": "tbl-326-p5-2"}])
        hint = detect.available_table(
            object(), "t1", scope_ids=[1], hits=[{"document_id": 326}])
        assert hint == "tbl-326-p5-2"

    def test_the_first_visible_table_is_used_when_none_match_a_doc(self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-999-p1-0"}])
        hint = detect.available_table(
            object(), "t1", scope_ids=[1], hits=[{"document_id": 326}])
        assert hint == "tbl-999-p1-0"

    def test_a_served_rows_fault_degrades_to_no_table(self, monkeypatch):
        from services.runtime.knowledge import table_verify

        def _boom(*a, **k):
            raise RuntimeError("db down")

        monkeypatch.setattr(table_verify, "served_rows", _boom)
        assert detect.available_table(object(), "t1", scope_ids=None, hits=[]) is None


# ══════════════════════════════════════════════════════════════════════════════
# should_plan: BOTH sides, side (b) first (free) so no table query on a non-figure
# ══════════════════════════════════════════════════════════════════════════════


class TestShouldPlanNeedsBothSides:

    def test_no_figure_question_never_queries_availability(self, monkeypatch):
        called = {"n": 0}

        from services.runtime.knowledge import table_verify

        def _spy(*a, **k):
            called["n"] += 1
            return [{"table_key": "tbl-1-p1-0"}]

        monkeypatch.setattr(table_verify, "served_rows", _spy)
        assert detect.should_plan(object(), "t1", question="hồ sơ cần gì",
                                  scope_ids=[1], hits=[]) is None
        assert called["n"] == 0            # (b) short-circuits before the query

    def test_figure_plus_table_returns_the_hint(self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-1-p1-0"}])
        assert detect.should_plan(object(), "t1", question="35 ngày tổng bao nhiêu",
                                 scope_ids=[1], hits=[]) == "tbl-1-p1-0"

    def test_figure_but_no_table_returns_none(self, monkeypatch):
        _patch_served(monkeypatch, [])
        assert detect.should_plan(object(), "t1", question="35 ngày tổng bao nhiêu",
                                 scope_ids=[1], hits=[]) is None


# ══════════════════════════════════════════════════════════════════════════════
# wire_table_plan: the setattr BEFORE composer verify is the whole point
# ══════════════════════════════════════════════════════════════════════════════


def _turn(**over):
    from services.runtime.ai.chat_turn_redaction import TurnRedaction
    from services.runtime.ai.gateway import capture_spec_policy

    base = dict(search_question="35 ngày nhóm 3 tổng bao nhiêu", conn=object(),
                tenant_id="t1", turn_id="kbt_1", conversation_id="kbc_1",
                red=TurnRedaction(capture_spec_policy(), "t1"))
    base.update(over)
    return types.SimpleNamespace(**base)


class TestWiring:

    def test_mock_mode_never_plans(self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-1-p1-0"}])
        turn = _turn()
        assert detect.wire_table_plan(turn, [], scope_ids=[1], mock=True) is None
        assert not hasattr(turn, grounding.TURN_ATTR)

    def test_no_detector_fire_sets_no_attribute(self, monkeypatch):
        _patch_served(monkeypatch, [])          # no table ⇒ no plan
        turn = _turn()
        assert detect.wire_table_plan(turn, [], scope_ids=[1], mock=False) is None
        assert getattr(turn, grounding.TURN_ATTR, None) is None

    def test_a_fired_detector_records_the_plan_on_the_turn(self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-326-p5-2"}])
        from services.runtime.ai import kb_table_planner

        sentinel = types.SimpleNamespace(reason="done", results=())
        seen = {}

        def _fake_plan(question, **kw):
            seen.update(question=question, **kw)
            return sentinel

        monkeypatch.setattr(kb_table_planner, "plan", _fake_plan)
        turn = _turn()
        out = detect.wire_table_plan(turn, [{"document_id": 326}],
                                     scope_ids=[7], mock=False)
        assert out is sentinel
        # The one door the composer's verifier reads (ADR-0074 §Decision 3).
        assert getattr(turn, grounding.TURN_ATTR) is sentinel
        assert grounding.from_turn(turn) == ()          # empty plan ⇒ grounds nothing
        assert seen["table_hint"] == "tbl-326-p5-2"
        assert seen["scope_ids"] == [7] and seen["tenant_id"] == "t1"
        # #2859: the turn's metadata travels, or the M1 dataset gate refuses the call.
        assert seen["metadata"]["dataset_kind"] == "synthetic"
        assert seen["metadata"]["turn_id"] == "kbt_1"

    def test_a_planner_fault_degrades_and_sets_no_attribute(self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-1-p1-0"}])
        from services.runtime.ai import kb_table_planner

        def _boom(*a, **k):
            raise RuntimeError("model down")

        monkeypatch.setattr(kb_table_planner, "plan", _boom)
        turn = _turn()
        assert detect.wire_table_plan(turn, [], scope_ids=[1], mock=False) is None
        assert getattr(turn, grounding.TURN_ATTR, None) is None


class TestRedaction:
    """§4.6 (T-22): the planner prompt is the user's words, so it is redacted with the
    turn's map; red when ``wire_table_plan`` passes the raw question again."""

    def test_the_planner_sees_the_redacted_question_and_can_restore_arguments(
            self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-326-p5-2"}])
        from services.runtime.ai import kb_table_planner

        seen = {}

        def _fake_plan(question, **kw):
            seen.update(question=question, **kw)
            return types.SimpleNamespace(reason="done", results=())

        monkeypatch.setattr(kb_table_planner, "plan", _fake_plan)
        phone = "0912345678"
        turn = _turn(search_question=f"35 ngày nhóm 3 tổng bao nhiêu, gọi {phone}")
        detect.wire_table_plan(turn, [{"document_id": 326}], scope_ids=[7], mock=False)

        assert phone not in seen["question"], "the raw phone number reached the model"
        assert seen["unredact"]({"q": seen["question"]})["q"].endswith(phone)

    def test_no_turn_redaction_means_no_model_call(self, monkeypatch):
        _patch_served(monkeypatch, [{"table_key": "tbl-1-p1-0"}])
        from services.runtime.ai import kb_table_planner

        called = []
        monkeypatch.setattr(kb_table_planner, "plan", lambda *a, **k: called.append(1))
        turn = types.SimpleNamespace(search_question="35 ngày nhóm 3 tổng bao nhiêu",
                                     conn=object(), tenant_id="t1", turn_id="kbt_2")
        assert detect.wire_table_plan(turn, [], scope_ids=[1], mock=False) is None
        assert not called


# ══════════════════════════════════════════════════════════════════════════════
# #2835: side (a) also fires on an ADMITTED numeric passage (no kb_table needed)
# ══════════════════════════════════════════════════════════════════════════════

_MD_RULE = ("## Nghỉ phép năm\n"
            "Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày "
            "cho mỗi 5 năm làm việc liên tục.")


class TestSideAFromNumericPassages:
    """RED when side (a) is reverted to "served table only": a markdown policy has
    no kb_table, so its figures never reached a calculator (RC #2835 L1)."""

    def test_a_markdown_doc_without_kb_table_still_plans(self, monkeypatch):
        _patch_served(monkeypatch, [])                     # no kb_table at all
        from services.runtime.ai import kb_table_planner

        seen = {}

        def _fake_plan(question, **kw):
            seen.update(question=question, **kw)
            return types.SimpleNamespace(reason="done", results=())

        monkeypatch.setattr(kb_table_planner, "plan", _fake_plan)
        turn = _turn(search_question="Tôi làm 7 năm thì được mấy ngày phép?")
        hits = [{"chunk_id": 41, "document_id": 9, "text": _MD_RULE}]
        assert detect.wire_table_plan(turn, hits, scope_ids=[1], mock=False) is not None
        assert seen["table_hint"] == ""
        menu = {m["op_id"]: m for m in seen["operands"]}
        assert menu["q1"]["value"] == 7 and menu["q1"]["source"] == "question"
        values = sorted(m["value"] for m in seen["operands"] if m["source"] == "passage")
        assert values == [1, 5, 12], "digits, the second '5' and the word 'một' are offered"
        assert seen["evidence"] == {41: _MD_RULE}
        assert seen["asked"] == "Tôi làm 7 năm thì được mấy ngày phép?"

    def test_no_table_and_no_numeric_passage_never_plans(self, monkeypatch):
        _patch_served(monkeypatch, [])
        assert detect.should_plan(object(), "t1", question="35 ngày tổng bao nhiêu",
                                  scope_ids=[1], hits=[{"text": "Hồ sơ gồm đơn."}]) is None

    def test_a_question_without_a_quantity_makes_no_plan_and_no_model_call(
            self, monkeypatch):
        from services.runtime.ai.llm_service import LLMService

        calls = []
        monkeypatch.setattr(LLMService, "complete", lambda *a, **k: calls.append(k))
        _patch_served(monkeypatch, [])
        turn = _turn(search_question="quy định nghỉ phép áp dụng cho ai")
        hits = [{"chunk_id": 41, "document_id": 9, "text": _MD_RULE}]
        assert detect.wire_table_plan(turn, hits, scope_ids=[1], mock=False) is None
        assert calls == [] and getattr(turn, grounding.TURN_ATTR, None) is None

    def test_a_list_ordinal_and_an_article_number_are_not_offered(self):
        text = "Điều 3. Phụ cấp\n2. Mức hỗ trợ là 500.000 đồng."
        values = [m["value"] for m in detect.operand_menu("", [{"chunk_id": 1, "text": text}])]
        assert values == [500000]

    def test_a_fragment_of_a_decimal_a_date_or_a_time_is_not_offered(self):
        """ "1,5" states neither 1 nor 5; "01/07/2026" states no 1, 7 or 2026. RED when
        the fragment rule is reverted: the menu would offer figures the text never
        states, each with a span that "proves" it."""
        text = "Hệ số 1,5 áp dụng từ 01/07/2026, lúc 8:30. Mức chuẩn là 40 điểm, tối đa 2.000 điểm."
        values = [m["value"] for m in detect.operand_menu("", [{"chunk_id": 1, "text": text}])]
        assert values == [40, 2000]

    def test_a_figure_the_redaction_hides_is_not_offered(self):
        from services.runtime.ai.chat_turn_redaction import TurnRedaction
        from services.runtime.ai.gateway import capture_spec_policy

        red = TurnRedaction(capture_spec_policy(), "t1")
        text = "Liên hệ 0912345678. Mức hỗ trợ là 500.000 đồng."
        menu = detect.operand_menu("", [{"chunk_id": 1, "text": text}],
                                   redact=red.redact_text)
        assert all("0912345678" not in m["shown"] for m in menu)
        assert 912345678 not in [m["value"] for m in menu]
