"""R6-I — k-answer CONSENSUS over the analyzer's structured facts (golden round 6, §13.3
variance group V: the same requirement extracted different facts run to run at
temperature 0; the composer is deterministic, so every extraction variant became a
different team).

Red when removed:
* the analyzer asks ``k`` answers (concurrently, one ``ai_invocations`` call each, tagged
  ``consensus_sample``) and composes only the majority — a minority variant never reaches
  the draft, whatever its position among the answers;
* facts are compared by STRUCTURE, not wording: differently named sources / differently
  spanned quotes that say the same thing agree;
* a split rule is never guessed: it is held for the person (R-9 ``rule_questions``); a split
  source asks back; a failed answer is left out, all failed ⇒ ``LLM_UNAVAILABLE``;
* ``k`` = documented default, overridable per tenant (``tenant_config``), ``1`` = off.
"""
from __future__ import annotations

import itertools
import json
import threading
import time

import pytest

import services.runtime.ai._analysis_consensus as cons
import services.runtime.ai.job_analyzer as ja
from services.runtime.ai._analysis_grounding import ground_analysis
from services.runtime.ai.llm_service import LLMUnavailableError

TEXT = ("Hằng tháng em tải file doanh thu từ cổng bán hàng.\n"
        "Bỏ các dòng có Trạng thái là Hủy.\n"
        "Xuất file kết quả cho em.")
RULE = {"type": "filter", "columns": ["Trạng thái"], "operator": "ne", "values": ["Hủy"]}


def _answer(*, src_name="Doanh thu", second=("output", None), rule=RULE, quote_fetch=None,
            iterate=None, notify=None, extra_ops=()) -> dict:
    device = {"name": src_name, "type": "file", "role": "input",
              "access_method": "device_recording", "description": "Tải doanh thu"}
    if iterate:
        device["iterate"] = iterate
    role, access = second
    other = {"name": "Kết quả", "type": "file", "role": role, "description": "File"}
    if access:
        other["access_method"] = access
    ops = [{"kind": "fetch", "description": "tải",
            "quote": quote_fetch or "em tải file doanh thu từ cổng bán hàng"},
           {"kind": "transform", "description": "bỏ hủy",
            "quote": "Bỏ các dòng có Trạng thái là Hủy", **({"rule": rule} if rule else {})},
           *extra_ops,
           {"kind": "report", "description": "xuất", "quote": "Xuất file kết quả cho em"}]
    out = {"domain_detected": "finance", "confidence": 0.8, "summary": "Doanh thu",
           "data_sources": [device, other], "business_rules": [], "decision_points": [],
           "human_gates": [], "detailed_operations": ops}
    if notify is not None:
        out["notify"] = notify
    return out


def _facts(analysis: dict) -> tuple:
    """What the composer reads, name-free (the test's own projection)."""
    return (tuple((d.get("role"), d.get("access_method"), bool(d.get("iterate")))
                  for d in analysis.get("data_sources") or []),
            tuple((o["kind"], bool(o.get("rule")), bool(o.get("open_question")))
                  for o in analysis.get("detailed_operations") or []),
            (analysis.get("notify") or {}).get("requested"),
            tuple((analysis.get("notify") or {}).get("recipients") or ()))


# ── the vote ────────────────────────────────────────────────────────────────

GOOD = _answer()
VARIANTS = [
    _answer(src_name="File doanh thu"),                       # same facts, other wording
    _answer(second=("input", "upload"), rule=None),            # the minority: 2 facts differ
    _answer(quote_fetch="tải file doanh thu từ cổng bán hàng"),  # same sentence, other span
]


def test_majority_facts_survive_whatever_the_order_of_the_answers():
    seen, facts = set(), set()
    for order in itertools.permutations(VARIANTS):
        out, stats = cons.consensus(list(order), TEXT)
        seen.add(json.dumps(out, sort_keys=True, ensure_ascii=False))
        facts.add(_facts(out))
        assert stats["valid"] == 3
    assert facts == {_facts(GOOD)}
    assert len(seen) == 1                    # the SAME analysis (wording too) for every order


def test_a_minority_variant_never_reaches_the_analysis():
    out, stats = cons.consensus([VARIANTS[1], VARIANTS[0], VARIANTS[1] | {}], TEXT)
    assert _facts(out) == _facts(VARIANTS[1])        # here the "minority" IS the majority
    out, _ = cons.consensus([VARIANTS[1], GOOD, VARIANTS[0]], TEXT)
    assert out["data_sources"][1]["role"] == "output"
    assert out["detailed_operations"][1]["rule"] == RULE   # replaced from the majority
    assert stats["valid"] == 3


def test_a_unanimous_run_returns_a_real_answer_verbatim():
    out, stats = cons.consensus([GOOD, GOOD, GOOD], TEXT)
    # review-patch PA: the vote counts ride along (``VOTES_KEY``) until grounding files them.
    votes = out.pop(cons.VOTES_KEY)
    assert out == GOOD and stats["dropped"] == stats["asked"] == 0
    assert votes["valid"] == 3 and "representative" not in votes


def test_an_op_only_one_answer_has_is_dropped_and_order_is_kept():
    extra = {"kind": "aggregate", "description": "tổng", "quote": "Xuất file kết quả cho em",
             "rule": {"type": "aggregate", "columns": ["Doanh thu"]}}
    out, stats = cons.consensus([_answer(extra_ops=[extra]), GOOD, GOOD], TEXT)
    assert [o["kind"] for o in out["detailed_operations"]] == ["fetch", "transform", "report"]
    assert stats["dropped"] >= 1


def test_per_item_list_follows_the_majority():
    it = {"key": "chi_nhanh", "values": [{"value": "HN"}, {"value": "DN"}]}
    out, _ = cons.consensus([_answer(iterate=it), _answer(), _answer(iterate=it)], TEXT)
    assert out["data_sources"][0]["iterate"] == it
    out, _ = cons.consensus([_answer(iterate=it), _answer(), _answer()], TEXT)
    assert "iterate" not in out["data_sources"][0]


def test_a_split_rule_is_held_for_the_person_never_guessed():
    other = {**RULE, "values": ["Nháp"]}
    out, stats = cons.consensus([_answer(), _answer(rule=other)], TEXT)   # 1:1 — a tie
    op = out["detailed_operations"][1]
    assert op["open_question"] and stats["asked"] == 1
    grounded, _ = ground_analysis(out, TEXT)
    assert [q["kind"] for q in grounded["rule_questions"]] == ["transform"]
    out, _ = cons.consensus([_answer(), _answer(rule=other), _answer(rule={**RULE,
                            "values": ["Lỗi"]})], TEXT)                  # 1:1:1 — a tie too
    assert out["detailed_operations"][1]["open_question"]


def test_a_rule_op_only_half_the_answers_have_is_asked_not_dropped():
    no_rule_op = _answer()
    no_rule_op["detailed_operations"] = [o for o in no_rule_op["detailed_operations"]
                                         if o["kind"] != "transform"]
    out, stats = cons.consensus([_answer(), no_rule_op], TEXT)            # 1:1 presence tie
    kinds = [(o["kind"], bool(o.get("open_question"))) for o in out["detailed_operations"]]
    assert kinds == [("fetch", False), ("transform", True), ("report", False)]
    assert stats["asked"] == 1


def test_a_split_source_asks_back():
    out, stats = cons.consensus([_answer(second=("input", "upload")), _answer()], TEXT)
    assert [d["role"] for d in out["data_sources"]] == ["input"]
    assert len(out["clarification_needed"]) == 1 and stats["asked"] >= 1


def test_notify_request_and_recipients_follow_the_majority():
    ask = {"requested": True, "recipients": ["a@corp.test", "b@corp.test"], "quote": "gửi"}
    out, _ = cons.consensus([_answer(notify=ask), _answer(notify={**ask, "recipients":
                            ["a@corp.test"]}), _answer()], TEXT)
    assert out["notify"]["requested"] is True and out["notify"]["recipients"] == ["a@corp.test"]
    out, _ = cons.consensus([_answer(notify=ask), _answer(), _answer()], TEXT)
    assert out["notify"] == {"requested": False, "recipients": []}


# ── the analyzer ────────────────────────────────────────────────────────────

def _run(monkeypatch, answers, *, k=3, delays=None):
    calls: list[int | None] = []
    lock = threading.Lock()

    def fake(_llm, _system, _user, _tenant):
        i = cons.CURRENT_SAMPLE.get()
        with lock:
            calls.append(i)
        if delays:
            time.sleep(delays[i or 0])
        answer = answers[i or 0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(cons, "DEFAULT_SAMPLES", k)
    monkeypatch.setattr(ja, "_call_llm", fake)
    return ja.analyze_requirement(TEXT, llm=object(), mock=False), calls


def test_analyzer_asks_k_answers_and_composes_the_majority(monkeypatch):
    # The minority answer finishes FIRST — completion order never decides.
    result, calls = _run(monkeypatch, [VARIANTS[1], GOOD, VARIANTS[0]], delays=[0, .05, .1])
    assert set(calls) == {0, 1, 2}          # (the rule-less answer also got its one repair)
    analysis = result["data"]["analysis"]
    assert analysis["data_sources"][1]["role"] == "output"
    assert analysis["detailed_operations"][1]["grounded"] is True
    assert any(e.startswith("analysis_consensus: 3/3") for e in result["security_events"])


def test_every_answer_is_its_own_tagged_gateway_call(monkeypatch):
    metas: list[dict] = []

    class FakeLLM:
        def complete_with_tool(self, **kw):
            metas.append(dict(kw["metadata"]))
            assert kw["temperature"] == ja.ANALYSIS_TEMPERATURE

            class R:
                tool_input = GOOD
            return R()

    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(cons, "DEFAULT_SAMPLES", 3)
    result = ja.analyze_requirement(TEXT, llm=FakeLLM(), mock=False)
    assert result["ok"] is True
    assert sorted(m["consensus_sample"] for m in metas) == [0, 1, 2]


def test_a_failed_answer_is_left_out_all_failed_is_unavailable(monkeypatch):
    down = LLMUnavailableError("down")
    result, _ = _run(monkeypatch, [down, GOOD, VARIANTS[0]])
    assert result["ok"] is True
    assert any(e.startswith("analysis_consensus: 2/3") for e in result["security_events"])
    result, _ = _run(monkeypatch, [down, down, down])
    assert result["ok"] is False and result["error"] == "LLM_UNAVAILABLE"


def test_samples_default_and_tenant_override():
    from services.runtime.store import Store
    from services.runtime.tenant_config_store import set_value

    assert cons.DEFAULT_SAMPLES == 3 and cons.samples_for("") == 3
    store = Store()
    for raw, want in (("1", 1), ("5", 5), ("9", 3), ("abc", 3), ("0", 3)):
        set_value(store, "fptshop", cons.TENANT_KEY, raw)
        assert cons.samples_for("fptshop", store) == want, raw


@pytest.mark.parametrize("k", [1, 3])
def test_identical_answers_give_the_same_analysis_for_any_k(monkeypatch, k):
    result, calls = _run(monkeypatch, [GOOD, GOOD, GOOD], k=k)
    assert len(calls) == k
    ops = result["data"]["analysis"]["detailed_operations"]
    assert [o["kind"] for o in ops] == ["fetch", "transform", "report"]
