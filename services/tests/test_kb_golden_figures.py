"""#2863 — the golden scorer re-judges the code-built calculation block via ``done.calc_runs``.

Pure (no DB, no model). Red-when-reverted map:

* ``test_the_proven_total_is_not_fabricated`` — revert the block split / calc_runs
  admission and ``2`` + ``6400000`` (mt_calc_prior_04 t2, number word "hai lần")
  are counted again;
* ``test_a_tampered_total_is_still_fabricated`` / ``…_without_calc_runs…`` /
  ``…_span_not_in_the_snippet…`` — admit the block without re-proving and a
  hand-edited total passes (fail-open);
* ``test_prose_after_the_block_is_still_prose`` — treat everything after the header
  as block and a sentence after it is whitelisted by the run;
* ``test_the_done_frame_carries_the_proven_runs_end_to_end`` — producer
  (:func:`kb_answer_calc.calc_runs` + ``done_payload``) ⇄ consumer
  (:func:`figure_check`) traced on one value;
* ``test_done_frame_shape_is_one_contract`` — DONE_FIELDS ⇄ OpenAPI
  ``KbChatDoneFrame`` ⇄ FE ``KbDone`` ⇄ transport ``collect_turn``.

Fixtures are synthetic and PII-free.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval.kb_golden_figures import figure_check, split_reply
from services.runtime.ai.kb_number_grounding import CALC_BLOCK_HEADER

from ._kb_calc_display import calc_display_on  # noqa: F401 - fixture, collected by name

pytestmark = pytest.mark.usefixtures("calc_display_on")

SNIPPET = ("…sản, nhân viên nữ được nghỉ thêm 12 ngày dưỡng sức hưởng nguyên lương. "
           "3. Công ty hỗ trợ nhân viên nữ 3.200.000 đồng cho mỗi lần sinh. 4. Trường hợp "
           "sinh đôi trở lên, tính từ con thứ hai, mỗi con được nghỉ thêm 1…")
CITATIONS = [{"chunk_id": 5038, "snippet": SNIPPET}]
QUESTION = "nếu sinh hai lần thì tổng cộng được bao nhiêu?"
PROSE = ("Công ty hỗ trợ nhân viên nữ 3.200.000 đồng cho mỗi lần sinh. 💜\n"
         "Lưu ý thêm: Trường hợp sinh đôi trở lên, tính từ con thứ hai, mỗi con được "
         "nghỉ thêm 1 tháng.")


def _reply(total: str = "6400000") -> str:
    return (f"{PROSE}\n\n{CALC_BLOCK_HEADER}\n• 3200000 × 2 = {total} đồng  "
            "[3200000 (từ văn bản); 2 (do anh chị nêu)]")


def _runs(total: float = 6400000, span: str = "3.200.000 đồng cho mỗi lần sinh"):
    return [{"expr": {"op": "*", "args": [{"ref": "p1"}, {"ref": "q1"}]},
             "operands": {
                 "p1": {"value": 3200000, "source": "passage", "chunk_id": 5038,
                        "span": span},
                 "q1": {"value": 2, "source": "question", "chunk_id": None,
                        "span": "sinh hai lần"}},
             "total": total}]


def test_the_proven_total_is_not_fabricated():
    assert figure_check(_reply(), CITATIONS)[0] == ("2", "6400000")  # the #2863 repro
    figures, stated = figure_check(_reply(), CITATIONS, _runs(), question=QUESTION)
    assert figures == () and stated == 4


def test_a_tampered_total_is_still_fabricated():
    figures, _ = figure_check(_reply("6500000"), CITATIONS, _runs(6500000),
                              question=QUESTION)
    assert figures == ("2", "6500000")
    figures, _ = figure_check(_reply("6500000"), CITATIONS, _runs(), question=QUESTION)
    assert "6500000" in figures


def test_a_block_without_calc_runs_or_question_stays_fabricated():
    assert figure_check(_reply(), CITATIONS, [], question=QUESTION)[0] == ("2", "6400000")
    assert figure_check(_reply(), CITATIONS, _runs(), question="")[0] == ("2", "6400000")


def test_an_operand_span_not_in_the_snippet_stays_fabricated():
    figures, _ = figure_check(_reply(), CITATIONS, _runs(span="3.200.000 đồng mỗi tháng"),
                              question=QUESTION)
    assert figures == ("2", "6400000")


def test_prose_after_the_block_is_still_prose():
    reply = _reply() + "\n\nTổng cộng anh chị nhận 6.400.000 đồng nhé."
    prose, block = split_reply(reply)
    assert block.startswith(CALC_BLOCK_HEADER) and "Tổng cộng" in prose
    assert figure_check(reply, CITATIONS, _runs(), question=QUESTION)[0] == ("6400000",)


def test_score_turn_reads_calc_runs_from_the_done_frame():
    done = {"reply": _reply(), "verdict": "answered", "tier": "T2",
            "citations": CITATIONS, "calc_runs": _runs()}
    row = scorer.score_turn({"verdict": "answered"}, {"done": done},
                            similarity=scorer.Similarity(enabled=False),
                            tone=scorer.Tone(), question=QUESTION)
    assert row["fabricated_numbers"] == [] and row["tool_grounded"] is True
    done.pop("calc_runs")
    row = scorer.score_turn({"verdict": "answered"}, {"done": done},
                            similarity=scorer.Similarity(enabled=False),
                            tone=scorer.Tone(), question=QUESTION)
    assert row["fabricated_numbers"] == ["2", "6400000"]


def test_the_done_frame_carries_the_proven_runs_end_to_end(monkeypatch):
    """One value across the seam: the real progressive emitter builds the block,
    ``calc_runs`` + ``done_payload`` put the run on the wire, the scorer re-proves it."""
    import json

    from services.api._kb_chat_contract import done_payload
    from services.runtime.ai import kb_answer_calc as calc_mod
    from services.runtime.ai import kb_answer_progressive as progressive
    from services.tests.test_kb_answer_calc import (ANSWER, ASKED, HITS, RULE, _emit,
                                                    _plan, _turn)

    monkeypatch.setattr(progressive, "check_output",
                        lambda *a, **k: type("V", (), {"action": "allow"})())
    monkeypatch.setattr(progressive.condition_audit, "augment", lambda *a, **k: None)
    monkeypatch.setattr(progressive.store, "owner_contact_for", lambda *a, **k: "")
    turn = _turn(plan=_plan())
    _frames, outcome = _emit(turn, ANSWER)
    assert CALC_BLOCK_HEADER in outcome.reply
    wire = json.loads(json.dumps(done_payload({"calc_runs": calc_mod.calc_runs(turn)})))
    runs = wire["calc_runs"]
    assert runs and runs[0]["total"] == 13
    assert set(runs[0]["operands"]["q1"]) == {"value", "source", "chunk_id", "span"}
    citations = [{"chunk_id": HITS[0]["chunk_id"], "snippet": RULE}]
    assert figure_check(outcome.reply, citations, runs, question=ASKED)[0] == ()
    assert figure_check(outcome.reply, citations, [], question=ASKED)[0] != ()


def test_calc_runs_without_a_redactor_drops_question_spans():
    from types import SimpleNamespace

    from services.runtime.ai import kb_answer_calc as calc_mod
    from services.runtime.ai import kb_number_grounding as grounding
    from services.tests.test_kb_answer_calc import _plan

    turn = SimpleNamespace()
    setattr(turn, grounding.TURN_ATTR, _plan())
    runs = calc_mod.calc_runs(turn)
    assert runs and runs[0]["operands"]["q1"]["span"] == ""
    assert calc_mod.calc_runs(SimpleNamespace()) == []


def test_done_frame_shape_is_one_contract():
    from services.api._kb_chat_contract import DONE_DEFAULTS, DONE_FIELDS, done_payload
    from services.runtime.ai.eval.kb_golden_transport import collect_turn

    assert "calc_runs" in DONE_FIELDS and DONE_DEFAULTS["calc_runs"] == ()
    assert done_payload({})["calc_runs"] == ()
    root = Path(__file__).resolve().parents[2]
    spec = yaml.safe_load((root / "contracts/openapi/agentos-core.yaml").read_text("utf-8"))
    frame = spec["components"]["schemas"]["KbChatDoneFrame"]
    assert set(frame["required"]) == set(DONE_FIELDS) == set(frame["properties"])
    fe = (root / "services/ui-v2/src/lib/kbTypes.ts").read_text("utf-8")
    assert "  calc_runs?: unknown[];" in fe.split("export interface KbDone {", 1)[1]
    observed = collect_turn([("done", {"reply": "x", "calc_runs": _runs()})])
    assert observed["done"]["calc_runs"] == _runs()


def test_calc_runs_ship_only_the_operands_the_expression_uses():
    """G8 pass 13 (data minimisation): an unused model-written operand — never proven,
    never needed by the re-check — does not reach the wire; the run still re-proves."""
    from types import SimpleNamespace

    from services.runtime.ai import kb_answer_calc as calc_mod
    from services.runtime.ai import kb_number_grounding as grounding
    from services.runtime.ai.kb_table_planner import TablePlan, ToolRun
    from services.runtime.tools import kb_table_tools as kt
    from services.tests.test_kb_answer_calc import ASKED, OPERANDS, RULE, STEP

    extra = {**OPERANDS, "x9": {"value": 12, "source": "passage", "chunk_id": 41,
                                "span": "12 ngày phép"}}
    args = {"expr": STEP, "operands": extra}
    plan = TablePlan(reason="done", results=(
        ToolRun(tool="kb_calc", arguments=args, result=kt.kb_calc(**args)),),
        evidence={41: RULE}, asked=ASKED, calc_attempted=True)
    turn = SimpleNamespace(red=None)
    setattr(turn, grounding.TURN_ATTR, plan)
    runs = calc_mod.calc_runs(turn)
    assert runs and "x9" not in runs[0]["operands"]
    assert set(runs[0]["operands"]) == set(OPERANDS)


# ── #2869: figures are judged against the cited PASSAGE, not only its snippet window ──

FIXTURE_DIR = (Path(__file__).parent / "fixtures" / "kb_multiturn_context")
BIRTH = "[GOLDEN MT] Chế độ khi sinh con theo giới tính"
# The window the run saved for chunk 5039 (Điều 2) — it ends before "11 ngày" / "45 ngày".
WINDOW = ("Điều 2. Nhân viên nam có vợ sinh con 1. Vợ sinh thường: nhân viên nam được "
          "nghỉ 6 ngày làm việc hưởng nguyên lương. 2. Vợ sinh phẫu thuật: nhân viên nam "
          "được nghỉ 9 ngày làm việc hưởng nguyên lương. 3. Vợ sinh đôi:…")
WINDOW_CITE = [{"chunk_id": 5039, "title": BIRTH, "snippet": WINDOW}]
OUT_OF_WINDOW = "Vợ sinh đôi: nghỉ 11 ngày làm việc, dùng trong vòng 45 ngày kể từ ngày vợ sinh."


def _corpus():
    from services.runtime.ai.eval import kb_golden_passages as passages

    return passages.load_passages(FIXTURE_DIR / "conversations.jsonl")


def test_a_figure_beyond_the_window_but_in_the_cited_passage_is_not_fabricated():
    """Red when :func:`kb_golden_passages.expand` is not applied: ``11`` and ``45`` are
    in Điều 2 (what chunk 5039 is) but past the 215-char window, so the window-only
    check calls the correct answer fabricated."""
    from services.runtime.ai.eval import kb_golden_passages as passages

    assert figure_check(OUT_OF_WINDOW, WINDOW_CITE)[0] == ("11", "45")
    cited = passages.expand(WINDOW_CITE, _corpus())
    assert "11 ngày" in cited[0]["passage"]
    assert figure_check(OUT_OF_WINDOW, cited) == ((), 2)


def test_a_figure_in_no_cited_passage_is_still_fabricated():
    """The widening is the cited section only: 12 (Điều 1) and 3.200.000 (Điều 1) are
    in the SAME document but not in the passage this citation is, and 99 is nowhere."""
    from services.runtime.ai.eval import kb_golden_passages as passages

    cited = passages.expand(WINDOW_CITE, _corpus())
    bad, stated = figure_check("Nghỉ 12 ngày, hỗ trợ 3.200.000 đồng, tối đa 99 ngày.", cited)
    assert bad == ("12", "3200000", "99") and stated == 3


def test_an_unresolvable_citation_keeps_the_snippet_as_its_only_evidence():
    """Unknown title, or a snippet that is in no section ⇒ no ``passage`` ⇒ the old,
    stricter check (a false flag is visible; a false pass is not)."""
    from services.runtime.ai.eval import kb_golden_passages as passages

    other_title = [{**WINDOW_CITE[0], "title": "[GOLDEN MT] không có"}]
    edited = [{**WINDOW_CITE[0], "snippet": "Vợ sinh thường được nghỉ 600 ngày."}]
    for cites in (other_title, edited):
        out = passages.expand(cites, _corpus())
        assert "passage" not in out[0]
        assert figure_check(OUT_OF_WINDOW, out)[0] == ("11", "45")


def test_no_corpus_changes_nothing():
    from services.runtime.ai.eval import kb_golden_passages as passages

    assert passages.expand(WINDOW_CITE, None) == WINDOW_CITE
    assert passages.load_passages(Path("/nonexistent/conversations.jsonl")) is None


def test_a_list_ordinal_in_the_cited_section_is_not_a_grounded_figure():
    """Red when the passage is stored collapsed (newlines lost): ``strip_list_ordinals``
    only strips line-leading ordinals, so "4." of Điều 2's list would ground a bare 4."""
    from services.runtime.ai.eval import kb_golden_passages as passages

    cited = passages.expand(WINDOW_CITE, _corpus())
    assert "\n" in cited[0]["passage"]
    assert figure_check("Vợ sinh đôi được nghỉ 4 ngày.", cited) == (("4",), 1)


def test_a_section_wider_than_one_chunk_is_not_resolved(tmp_path):
    from services.runtime.ai.eval import kb_golden_passages as passages

    body = "## Điều 1. Dài\n" + " ".join(f"câu số {i} nghỉ {i} ngày." for i in range(200))
    (tmp_path / "d.md").write_text(body, encoding="utf-8")
    (tmp_path / "documents.yaml").write_text(
        "documents:\n  - {title: T, file: d.md}\n", encoding="utf-8")
    corpus = passages.load_passages(tmp_path / "c.jsonl")
    cite = [{"title": "T", "section_label": "Điều 1", "snippet": "câu số 3 nghỉ 3 ngày."}]
    assert "passage" not in passages.expand(cite, corpus)[0]


def test_section_label_must_match_and_a_bad_corpus_fails_loud(tmp_path):
    import pytest

    from services.runtime.ai.eval import kb_golden_passages as passages

    wrong = [{**WINDOW_CITE[0], "section_label": "Điều 1"}]  # snippet is Điều 2's
    assert "passage" not in passages.expand(wrong, _corpus())[0]
    (tmp_path / "documents.yaml").write_text(
        "documents:\n  - {title: T, file: a.md}\n  - {title: T, file: a.md}\n",
        encoding="utf-8")
    (tmp_path / "a.md").write_text("## Điều 1\nx", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        passages.load_passages(tmp_path / "c.jsonl")
