"""The ONE chat ``run_result`` builder (spec chat-run-result-tables T-2, R-1/2/3/7/8/10/11).

``services/runtime/run_result_chat.py``: the tables in a chat card are the run page's
tables (``run_result_tables.result_tables`` on the pinned definition, first 20 rows),
capped for chat without ever cutting a cell; the card works with or without the
``run_summaries`` row; a definition without ``result_steps`` gets no ``results`` key.
Pure tests (synthetic step rows, a duck-typed store) — no PostgreSQL, no model. Each
test is red when its rule is removed.
"""
from __future__ import annotations

import json

import pytest

from services.runtime import run_result_chat, run_summary
from services.runtime.ai.chat_card_run_result import (
    CHAT_CELL_MAX_CHARS, CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_ROWS,
    CHAT_RESULTS_MAX_BYTES, TOO_LARGE,
)
from services.runtime.ai.chat_card_schema import chat_card_schema
from services.runtime.ai.chat_run_followup import compose
from services.runtime.run_result_chat import chat_results, result_card_for
from services.runtime.run_result_tables import result_tables

RUN_ID = "run_rrc_1"
REASON = "Đơn đã thu đủ: 2/2 mã thanh toán đã thu, tổng 1.250.000đ."
DEFINITION = {
    "steps": [{"id": "s_detect", "title": "Kết luận"}, {"id": "s_totals", "title": "Tổng"},
              {"id": "s_rows", "title": "Từng mã"}, {"id": "s_extra", "title": "Đối chiếu"}],
    "result_steps": [
        {"step": "s_detect", "columns": ["check_id", "reason", "paid_total"],
         "labels": {"check_id": "Kết quả kiểm", "paid_total": "Tổng đã thu"},
         "value_labels": {"check_id": {"paid": "Đã thu đủ"}},
         "headline": "reason", "key_columns": ["paid_total"]},
        "s_totals", "s_rows", "s_extra"],
}
ROWS_25 = [{"code": f"PAY-{i:03d}", "amount": 1000 * i} for i in range(25)]


def _steps(rows: list[dict] = ROWS_25, extra: list[dict] | None = None) -> list[dict]:
    return [
        {"step_id": "s_detect", "status": "succeeded",
         "outputs_json": {"verdict": [{"check_id": "paid", "reason": REASON,
                                       "paid_total": 1250000, "severity": "info"}]}},
        {"step_id": "s_totals", "status": "succeeded",
         "outputs_json": {"totals": [{"Tổng": 1250000, "Số mã": 2}]}},
        {"step_id": "s_rows", "status": "succeeded", "outputs_json": {"rows": rows}},
        {"step_id": "s_extra", "status": "succeeded",
         "outputs_json": {"out": extra or [{"k": "a", "_match": "match"}]}},
    ]


class _Store:
    """The four reads the builder uses (``list_steps`` / ``list_artifacts``)."""

    def __init__(self, steps: list[dict]):
        self.steps, self.step_reads = steps, 0

    def list_steps(self, run_id):
        self.step_reads += 1
        return self.steps

    def list_artifacts(self, run_id):
        return [{"id": 7, "path": "tenants/x/out.xlsx", "name": "ket-qua.xlsx"}]


def _run(status: str = "degraded") -> dict:
    return {"run_id": RUN_ID, "workflow_id": "wf_rrc", "status": status}


def _value(door: str, outcome: str) -> float:
    return run_result_chat.CHAT_RUN_RESULTS.labels(door=door, outcome=outcome)._value.get()


@pytest.fixture(autouse=True)
def _no_summary_row(monkeypatch):
    """The summary hook runs in parallel: by default its row is not written yet."""
    monkeypatch.setattr(run_summary, "load", lambda run_id, store=None: None)


# ── R-2 / R-3: the run page's numbers, verbatim ─────────────────────────────────

def test_chat_tables_are_the_run_page_tables_first_twenty_rows():
    page = result_tables(_steps(), DEFINITION)                        # GET …/summary
    chat = chat_results(result_tables(_steps(), DEFINITION, max_rows=CHAT_RESULT_MAX_ROWS))
    assert [t["step_id"] for t in chat] == [t["step_id"] for t in page]
    for mine, theirs in zip(chat, page):
        assert mine["columns"] == theirs["columns"]
        assert mine["rows"] == theirs["rows"][:CHAT_RESULT_MAX_ROWS]
        assert mine["row_count"] == theirs["row_count"]
    rows = chat[2]
    assert len(rows["rows"]) == 20 and rows["row_count"] == 25 and rows["truncated"]


def test_the_conclusion_cell_is_the_reason_verbatim_and_labels_ride_along():
    card = result_card_for(_run(), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION)
    first = card["results"][0]
    headline = first["rows"][0][first["columns"].index(first["headline_column"])]
    assert headline == REASON                                          # byte for byte
    assert first["rows"][0][first["columns"].index("check_id")] == "paid"   # raw value
    assert first["value_labels"] == {"check_id": {"paid": "Đã thu đủ"}}
    assert first["column_labels"][:3] == ["Kết quả kiểm", None, "Tổng đã thu"]
    assert first["key_columns"] == ["paid_total"]


def test_every_built_card_validates_against_the_published_schema():
    jsonschema = pytest.importorskip("jsonschema")
    card = result_card_for(_run(), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION)
    jsonschema.validate(instance=card, schema=chat_card_schema())


# ── R-7: chat caps — a table is sent "too large", a cell is never cut ───────────

def test_a_cell_over_the_cap_turns_that_table_too_large_and_keeps_the_others():
    ok = [{"code": "x" * CHAT_CELL_MAX_CHARS}]
    assert chat_results(result_tables(_steps(rows=ok), DEFINITION))[2]["status"] \
        == "succeeded"                                                # 500 chars fit
    long = [{"code": "x" * (CHAT_CELL_MAX_CHARS + 1)}, {"code": "short"}]
    out = chat_results(result_tables(_steps(rows=long), DEFINITION))
    assert out[2]["status"] == TOO_LARGE
    assert (out[2]["columns"], out[2]["rows"], out[2]["row_count"]) == ([], [], 2)
    assert [t["status"] for t in (out[0], out[1], out[3])] == ["succeeded"] * 3
    assert out[0] == result_tables(_steps(rows=long), DEFINITION)[0]  # untouched
    assert not any("x" * 10 in json.dumps(t) for t in out)            # nothing cut + sent


def test_too_many_columns_turn_the_table_too_large():
    wide = [{f"c{i}": i for i in range(CHAT_RESULT_MAX_COLUMNS + 1)}]
    out = chat_results(result_tables(_steps(rows=wide), DEFINITION))
    assert out[2]["status"] == TOO_LARGE and out[1]["status"] == "succeeded"


def test_over_sixteen_kib_drops_tables_from_the_last_backwards():
    big = [{"k": f"r{i}", "note": "y" * 400} for i in range(20)]      # ~8.5 KiB a table
    out = chat_results(result_tables(_steps(rows=big, extra=big), DEFINITION))
    assert len(json.dumps(out, ensure_ascii=False).encode()) <= CHAT_RESULTS_MAX_BYTES
    assert out[3]["status"] == TOO_LARGE                              # the last one first
    assert out[2]["status"] == "succeeded" and out[0]["status"] == "succeeded"


def test_a_too_large_table_keeps_its_labels_aligned_and_no_headline():
    long = [{"check_id": "z" * (CHAT_CELL_MAX_CHARS + 1), "reason": "r", "paid_total": 1}]
    steps = _steps()
    steps[0] = {"step_id": "s_detect", "status": "succeeded", "outputs_json": {"v": long}}
    first = chat_results(result_tables(steps, DEFINITION))[0]
    assert first["status"] == TOO_LARGE and first["column_labels"] == []
    assert "headline_column" not in first and "key_columns" not in first


def test_the_too_large_outcome_is_counted():
    before = _value("teach_chat", "too_large")
    long = [{"code": "x" * (CHAT_CELL_MAX_CHARS + 1)}]
    result_card_for(_run(), store=_Store(_steps(rows=long)), door="teach_chat",
                    definition=DEFINITION)
    assert _value("teach_chat", "too_large") == before + 1


# ── R-1 / R-8: when a card has tables, and when it is exactly as before ─────────

def test_no_result_steps_means_no_results_key_and_the_old_card():
    definition = {"steps": DEFINITION["steps"]}
    before = _value("cowork_chat", "none")
    card = result_card_for(_run("succeeded"), store=_Store(_steps()), door="cowork_chat",
                           definition=definition)
    assert "results" not in card
    bare = run_summary.run_result_card({
        "run_id": RUN_ID, "numbers": run_summary.compute_numbers(_steps(), definition),
        "narrative": None, "narrative_status": "none",
        "artifacts": [{"artifact_id": 7, "name": "ket-qua.xlsx"}]})
    assert card == bare
    assert _value("cowork_chat", "none") == before + 1


@pytest.mark.parametrize("status", ["failed", "cancelled", "running", "awaiting_approval"])
def test_a_run_without_a_result_gets_no_card(status):
    before = _value("kb_chat", "none")
    assert result_card_for(_run(status), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION) is None
    # an ENDED run without a result is a "none"; a run still going (a relay whose window
    # closed first — the run-end hook writes the result later) is not counted at all
    ended = status in ("failed", "cancelled")
    assert _value("kb_chat", "none") == before + (1 if ended else 0)


def test_without_the_summary_row_the_numbers_are_the_bare_deterministic_ones():
    card = result_card_for(_run(), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION)
    assert card["numbers"] == run_summary.compute_numbers(_steps(), DEFINITION)
    assert card["artifacts"] == [{"artifact_id": 7, "name": "ket-qua.xlsx"}]
    assert card["narrative_status"] == "none" and len(card["results"]) == 4


def test_a_stored_summary_wins_for_the_numbers(monkeypatch):
    stored = {"run_id": RUN_ID, "numbers": {"counts": {"matched": 9}}, "narrative": None,
              "narrative_status": "none", "artifacts": []}
    monkeypatch.setattr(run_summary, "load", lambda run_id, store=None: stored)
    card = result_card_for(_run(), store=_Store(_steps()), door="teach_chat",
                           definition=DEFINITION)
    assert card["numbers"] == {"counts": {"matched": 9}} and "results" in card
    given = result_card_for(_run(), store=_Store(_steps()), door="teach_chat",
                            definition=DEFINITION, summary={**stored, "numbers": {
                                "counts": {"matched": 1}}})
    assert given["numbers"] == {"counts": {"matched": 1}}


def test_without_a_definition_the_pinned_one_is_loaded(monkeypatch):
    from services.runtime.workflow_versions import runtime_load

    seen = []

    def _pinned(store, workflow_id, *, run_id=None):
        seen.append((workflow_id, run_id))
        return DEFINITION, "pinned"

    monkeypatch.setattr(runtime_load, "definition_for_activity", _pinned)
    card = result_card_for(_run(), store=_Store(_steps()), door="cowork_chat")
    assert seen == [("wf_rrc", RUN_ID)] and len(card["results"]) == 4


def test_tables_that_cannot_be_built_cost_only_the_tables(monkeypatch):
    def _boom(*_a, **_kw):
        raise RuntimeError("spill unreadable")

    monkeypatch.setattr(run_result_chat, "result_tables", _boom)
    before = _value("kb_chat", "error")
    card = result_card_for(_run(), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION)
    assert card["card"] == "run_result" and "results" not in card
    assert _value("kb_chat", "error") == before + 1


def test_attached_is_counted_and_an_unknown_door_is_refused():
    before = _value("kb_chat", "attached")
    result_card_for(_run(), store=_Store(_steps()), door="kb_chat", definition=DEFINITION)
    assert _value("kb_chat", "attached") == before + 1
    with pytest.raises(ValueError):
        result_card_for(_run(), store=_Store(_steps()), door="email", definition=DEFINITION)


# ── R-10: kb-chat compose places the card, the guard can take it away ───────────

def _compose(result_card, refusal=None):
    return compose(run=_run(), steps=_steps(), definition=DEFINITION, name="Kiểm thu",
                   guard=lambda _text: refusal, result_card=result_card)


def test_compose_puts_the_result_card_after_run_status_and_keeps_the_text():
    card = result_card_for(_run(), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION)
    with_card, without = _compose(card), _compose(None)
    assert [c["card"] for c in with_card.cards][:2] == ["run_status", "run_result"]
    assert with_card.text == without.text                             # AD-3
    assert [c["card"] for c in without.cards] == [c["card"] for c in with_card.cards
                                                  if c["card"] != "run_result"]


def test_a_guard_refusal_drops_the_result_card():
    card = result_card_for(_run(), store=_Store(_steps()), door="kb_chat",
                           definition=DEFINITION)
    held = _compose(card, refusal="HELD")
    assert held.held and "run_result" not in [c["card"] for c in held.cards]


def test_the_builder_never_calls_a_model():
    source = open(run_result_chat.__file__, encoding="utf-8").read()
    assert "LLMService" not in source and "ai.gateway" not in source
