"""``run_result.results`` — the result tables a run-end chat card carries (spec
chat-run-result-tables R-6, T-1).

Both sides of every boundary (rules G8): the hand validator ``validate_card`` (server,
before the wire) and the real ``jsonschema`` against the published
``chat_card_schema()``; plus the field-set boundary card table ⇄ OpenAPI
``RunSummaryResultTable`` and the table as ``run_result_tables.result_tables`` builds
it. Red when reverted:

* ``results`` is OPTIONAL — a card without it (every card shipped before) still
  validates, and one with it validates on both sides;
* the table item is CLOSED, its caps (8 tables · 40 columns · 20 rows) refuse more;
* the item's fields == ``RunSummaryResultTable.properties`` (one shape, two contracts);
* a table ``result_tables`` builds (with and without display metadata) is a valid item;
* the split left ONE registry: ``_CARDS[run_result]`` uses the parts of
  ``chat_card_run_result`` and the owner still loads by file path (dump-owned).
Synthetic data only.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from services.runtime.ai import chat_card_run_result as rr
from services.runtime.ai import chat_card_schema as schema
from services.runtime.run_result_tables import result_tables

ROOT = Path(__file__).resolve().parents[2]
OPENAPI = ROOT / "contracts/openapi/agentos-core.yaml"


def _table(**overrides) -> dict:
    table = {"step_id": "s1", "title": "Kết luận", "status": "succeeded",
             "columns": ["check_id", "reason", "total"],
             "rows": [["paid", "Đơn đã thu đủ", 1500000]], "row_count": 1,
             "truncated": False,
             "column_labels": ["Kết quả kiểm", None, "Tổng"],
             "column_sources": [None, "page", None],
             "value_labels": {"check_id": {"paid": "Đã thu đủ"}},
             "headline_column": "reason", "key_columns": ["total"]}
    table.update(overrides)
    return table


def _card(**overrides) -> dict:
    card = {"card": "run_result", "run_id": "run_1", "numbers": {"counts": {"ok": 1}},
            "narrative": None, "narrative_status": "none", "artifacts": [],
            "results": [_table(), _table(step_id="s2", title="Tổng", column_labels=None)]}
    del card["results"][1]["column_labels"]
    card.update(overrides)
    return card


def _both(card: dict) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    assert schema.validate_card(card) == card
    jsonschema.validate(instance=card, schema=schema.chat_card_schema())


def _refused_by_both(card: dict) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card(card)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=card, schema=schema.chat_card_schema())


def test_results_validate_on_both_sides_and_stay_optional():
    _both(_card())
    old = _card()
    del old["results"]
    _both(old)  # R-9: a card from before this change
    _both(_card(results=[]))
    _both(_card(results=[_table(status=rr.TOO_LARGE, columns=[], rows=[], row_count=900,
                                column_labels=[])]))


@pytest.mark.parametrize("mutate", [
    lambda c: c["results"][0].update(extra=1),                 # closed item
    lambda c: c["results"][0].pop("row_count"),                # required
    lambda c: c["results"][0].update(truncated="no"),
    lambda c: c["results"][0].update(row_count=-1),
    lambda c: c["results"][0].update(rows=[[0]] * (rr.CHAT_RESULT_MAX_ROWS + 1)),
    lambda c: c["results"][0].update(columns=["c"] * (rr.CHAT_RESULT_MAX_COLUMNS + 1)),
    lambda c: c["results"][0].update(key_columns=["c"] * (rr.KEY_COLUMNS_MAX + 1)),
    lambda c: c["results"][0].update(column_labels=[1, None, None]),
    lambda c: c["results"][0].update(column_sources=[1, None, None]),
    lambda c: c["results"][0].update(column_sources="page"),
    lambda c: c["results"][0].update(headline_column=None),
    lambda c: c.update(results=[_table()] * (rr.CHAT_RESULT_MAX_TABLES + 1)),
    lambda c: c.update(results={"s1": _table()}),
])
def test_a_malformed_result_table_is_refused_by_both_sides(mutate):
    card = _card()
    mutate(card)
    _refused_by_both(card)


def test_value_labels_inner_shape_is_published_for_jsonschema():
    # The hand validator does not descend into additionalProperties schemas (by design,
    # spec §3) — the builder guarantees it; the published contract still says it.
    jsonschema = pytest.importorskip("jsonschema")
    card = _card()
    card["results"][0]["value_labels"] = {"check_id": {"paid": 1}}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=card, schema=schema.chat_card_schema())


def test_card_table_fields_are_the_openapi_result_table_fields():
    """Boundary: the chat card table and ``GET /runs/{id}/summary`` results are ONE
    shape — a field added on one side only is red here."""
    doc = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    openapi = doc["components"]["schemas"]["RunSummaryResultTable"]
    card = rr.RUN_RESULT_TABLE
    assert set(card["properties"]) == set(openapi["properties"])
    assert set(card["required"]) == set(openapi["required"])
    assert openapi["additionalProperties"] is False and card["additionalProperties"] is False


def _definition(item) -> dict:
    return {"steps": [{"id": "s1", "title": "Kết luận"}, {"id": "s2"}],
            "result_steps": [item, "s2"]}


@pytest.mark.parametrize("item", [
    "s1",
    {"step": "s1", "columns": ["check_id", "reason"]},
    {"step": "s1", "columns": ["check_id", "reason", "total"],
     "labels": {"check_id": "Kết quả kiểm"},
     "value_labels": {"check_id": {"paid": "Đã thu đủ"}},
     "headline": "reason", "key_columns": ["total", "check_id"]},
])
def test_a_table_result_tables_builds_is_a_valid_card_item(item):
    rows = [{"step_id": "s1", "status": "succeeded", "outputs_json": {"t": [
        {"check_id": "paid", "reason": "Đơn đã thu đủ", "total": 1500000}]}},
        {"step_id": "s2", "status": "skipped", "outputs_json": None}]
    tables = result_tables(rows, _definition(item), max_rows=rr.CHAT_RESULT_MAX_ROWS)
    _both(_card(results=tables))


def test_the_run_result_card_uses_the_split_parts_and_one_registry():
    props = schema.card_schema(schema.CARD_RUN_RESULT)["properties"]
    assert props["numbers"] is rr.RUN_NUMBERS and props["summary"] is rr.RUN_ROW_SUMMARY
    assert props["results"] is rr.RUN_RESULTS
    assert props["results"]["items"] is rr.RUN_RESULT_TABLE
    assert "results" not in schema.card_schema(schema.CARD_RUN_RESULT)["required"]


def test_the_owner_still_dumps_by_file_path_with_the_stdlib_only():
    """``scripts/contracts/dump-owned.py`` loads the owner outside the ``services``
    package — the split must not break that (it would only show at ``make
    contracts-gen``)."""
    import importlib.util
    import sys

    path = ROOT / "services/runtime/ai/chat_card_schema.py"
    spec = importlib.util.spec_from_file_location("_test_owned_chat_card_schema", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        dumped = module.chat_card_schema()
    finally:
        sys.modules.pop(spec.name, None)
    assert json.dumps(dumped, sort_keys=True) == json.dumps(schema.chat_card_schema(),
                                                            sort_keys=True)
