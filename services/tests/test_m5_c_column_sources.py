"""``column_sources`` on a result table (spec cowork-untrusted-page-content R-5, §Design G,
lát (c), Refs #2689).

The server marks a column ``"page"`` when a page reader of the result step, or of a step
in its static lineage (incl. a ``map`` whose body reads pages, P2-09), fills it — a
profile ``fields[*].name`` or ``__final_url``. Unknown ⇒ the field is absent, so a client
built before the field (Cowork 0.1.22) draws the card as before. Red when reverted:

* a page-reader table (one step, and the merged table after a ``map``) carries it,
  aligned with ``columns``;
* a table from another source, a reader outside the lineage, a broken profile ⇒ absent;
* a too-large chat table keeps it aligned (``[]``);
* the card validates on both sides with it, refuses a non-string item;
* the label strings pass the ``_FORBIDDEN`` text patterns of the pack lint (NF-2).
Synthetic data only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.ai import chat_card_run_result as rr
from services.runtime.ai import chat_card_schema as schema
from services.runtime.run_result_chat import chat_results
from services.runtime.run_result_tables import PAGE_SOURCE, result_tables
from services.runtime.specs.fetch_sources import DEVICE_ACCESS_METHOD

ROOT = Path(__file__).resolve().parents[2]
LABEL_KEY = "work.runs.result-tables.page-source"


def _reader_spec(profile: str = "sample-post") -> dict:
    return {"operations": [{"id": "read", "kind": "fetch", "params": {
        "source": "recording", "access_method": DEVICE_ACCESS_METHOD,
        "recording_id": "rec_1", "page_reader": profile}}],
        "outputs": [{"name": "page", "type": "table"}]}


def _row(step_id: str, records: list[dict]) -> dict:
    return {"step_id": step_id, "status": "succeeded", "outputs_json": {"t": records}}


PAGE_RECORD = {"__row_key": "r1", "likes": 12, "replies": 3, "__read_status": "ok",
               "__final_url": "https://posts.example.test/p/1"}


def _one_step(profile: str = "sample-post") -> dict:
    return {"steps": [{"id": "read", "title": "Đọc trang",
                       "config": {"skill_spec": _reader_spec(profile)}}],
            "result_steps": [{"step": "read", "columns": list(PAGE_RECORD)}]}


def test_page_reader_table_gets_column_sources():
    (table,) = result_tables([_row("read", [PAGE_RECORD])], _one_step())
    assert table["columns"] == list(PAGE_RECORD)
    assert table["column_sources"] == [None, PAGE_SOURCE, PAGE_SOURCE, None, PAGE_SOURCE]
    assert len(table["column_sources"]) == len(table["columns"])


def test_map_body_page_reader_merge_table_gets_column_sources():
    definition = {"steps": [
        {"id": "pages_map", "kind": "map",
         "map": {"body": {"skill": {"id": "fetch_0",
                                    "config": {"skill_spec": _reader_spec()}}}}},
        {"id": "merge", "title": "Bảng gộp", "depends_on": ["pages_map"],
         "inputs": {"pages": "${pages_map.out}"}}],
        "result_steps": [{"step": "merge", "columns": ["key", "likes", "note"]}]}
    rows = [_row("merge", [{"key": "r1", "likes": 12, "note": "ok"}])]
    (table,) = result_tables(rows, definition)
    assert table["column_sources"] == [None, PAGE_SOURCE, None]


def test_other_table_has_no_field():
    plain = {"steps": [{"id": "s1"}], "result_steps": ["s1"]}
    (table,) = result_tables([_row("s1", [{"likes": 1, "k": "a"}])], plain)
    assert "column_sources" not in table
    # A reader outside the result step's lineage does not mark it.
    apart = {"steps": [{"id": "read", "config": {"skill_spec": _reader_spec()}},
                       {"id": "s1"}], "result_steps": ["s1"]}
    (table,) = result_tables([_row("s1", [{"likes": 1}])], apart)
    assert "column_sources" not in table
    # A reader in the lineage, but no column is one of its fields ⇒ no field.
    bare = {**_one_step(), "result_steps": ["read"]}
    (table,) = result_tables([_row("read", [{"k": "a"}])], bare)
    assert table["columns"] == ["k"] and "column_sources" not in table
    # A step that did not succeed has no columns ⇒ no field.
    (table,) = result_tables([{"step_id": "read", "status": "failed"}], _one_step())
    assert "column_sources" not in table


def test_broken_or_unknown_profile_sends_no_field():
    (table,) = result_tables([_row("read", [PAGE_RECORD])], _one_step("no-such-profile"))
    assert "column_sources" not in table
    (table,) = result_tables([_row("read", [PAGE_RECORD])], _one_step("Bad Id!"))
    assert "column_sources" not in table


def test_too_large_table_has_empty_column_sources():
    (table,) = result_tables([_row("read", [{**PAGE_RECORD, "likes": "x" * 600}])],
                             _one_step(), max_rows=rr.CHAT_RESULT_MAX_ROWS)
    assert table["column_sources"]
    (chat,) = chat_results([table])
    assert chat["status"] == rr.TOO_LARGE and chat["columns"] == []
    assert chat["column_sources"] == []


def _card(results: list[dict]) -> dict:
    return {"card": "run_result", "run_id": "run_1", "numbers": {"counts": {"ok": 1}},
            "narrative": None, "narrative_status": "none", "artifacts": [],
            "results": results}


def test_card_with_column_sources_validates_on_both_sides():
    jsonschema = pytest.importorskip("jsonschema")
    (table,) = result_tables([_row("read", [PAGE_RECORD])], _one_step(),
                             max_rows=rr.CHAT_RESULT_MAX_ROWS)
    card = _card(chat_results([table]))
    assert schema.validate_card(card) == card
    jsonschema.validate(instance=card, schema=schema.chat_card_schema())
    bad = _card([{**table, "column_sources": [1, None, None, None, None]}])
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card(bad)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad, schema=schema.chat_card_schema())


def _forbidden_text_patterns() -> list[re.Pattern]:
    rules = json.loads((ROOT / "scripts/_pack_lint_user_text.json").read_text("utf-8"))
    return [re.compile(r["pattern"], re.IGNORECASE) for r in rules["forbidden"]
            if r["scope"] == "text"]


def _label_strings() -> list[str]:
    vi = json.loads((ROOT / "services/ui-v2/src/i18n/vi.json").read_text("utf-8"))
    en = json.loads((ROOT / "services/ui-v2/src/i18n/en/work.json").read_text("utf-8"))
    cowork = (ROOT / "apps/cowork/src/ui/RunResultTablesView.tsx").read_text("utf-8")
    found = re.search(r'PAGE_SOURCE_LABEL = "([^"]+)"', cowork)
    assert found, "Cowork label constant missing"
    return [vi[LABEL_KEY]["defaultMessage"], en[LABEL_KEY], found.group(1)]


def test_label_strings_pass_forbidden_patterns():
    labels = _label_strings()
    assert labels[0] == labels[2] == "từ trang web"
    hits = [(text, p.pattern) for text in labels for p in _forbidden_text_patterns()
            if p.search(text)]
    assert hits == []
