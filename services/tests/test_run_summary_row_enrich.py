"""Spec cowork-sheet-row-enrich Stage 2c: the end-of-run summary of a row-by-row run.

A run that ends AFTER the chat relay (150 s) is read back by Cowork from
``GET /runs/{id}/summary``. That summary must carry what the chat would have shown:
``diff`` (bounded) + ``summary{ok, partial, failed, total}`` from the report step's
outputs (H1 ``RowUpdateReport.public_dict()``), and a ``partially_failed`` run must get
a summary at all. Real migrated PostgreSQL (``pg_store``), real ``Store`` step writes.
Each test is red when its rule is removed:

* ``partially_failed`` is a summary status (finalize, worker hook, route backfill);
* ``diff`` / ``summary`` come from the report step outputs, bounded by sheet row;
* a run with no row-by-row report has neither key (the reconcile summary is unchanged);
* the route answers the contract ``RunSummary`` (diff/summary included) and the pushed
  chat card carries them too.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest

TENANT = "fptshop"
OWNER = "finance.lead"
WF = "wf_sum_rows"
SESSION = "ts_sum_rows"
DEFINITION = {"steps": [{"id": "pages_map", "type": "map"},
                        {"id": "report_output", "type": "ai_generated",
                         "depends_on": ["pages_map"]}]}


def _cell(row: int, field: str = "Lượt thích", new: int | None = 19) -> dict:
    return {"row_key": f"r{row}", "label": f"Dòng {row}", "field": field, "old": 10,
            "new": new, "approx": False, "note": "✅ Đã cập nhật" if new is not None else "❌"}


DIFF = [_cell(2), _cell(2, "Lượt chia sẻ", 4), _cell(3, new=None)]
ROW_SUMMARY = {"ok": 1, "partial": 0, "failed": 1, "total": 2}


def _report_outputs(diff: list[dict] | None = DIFF, summary: dict | None = ROW_SUMMARY
                    ) -> dict:
    """The persisted output of the report step (``RowUpdateReport.public_dict()``)."""
    return {"report": {"format": "xlsx", "filename": "ban-sao.xlsx", "columns": ["Link"],
                       "row_count": 2, "frame": None, "text": None,
                       "diff": diff, "summary": summary}}


def _seed(store, *, run_id: str, status: str, outputs: dict[str, dict],
          session: str | None = None, wf: str = WF, definition: dict = DEFINITION) -> str:
    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, activated_by_session, created_at, "
                       "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
                    (wf, "Cập nhật chỉ số", "finance", "published", TENANT, OWNER, OWNER,
                     store._json(definition), session, now, now))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                       "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id, TENANT, wf, status, OWNER, store._json({}), now))
    for step_id, out in outputs.items():
        sid = store.step_started(run_id, step_id, "ai_generated")
        store.step_finished(sid, "succeeded", outputs=out)
    return run_id


ROW_RUN = {"pages_map": {"out": [{"__row_key": "r2", "__read_status": "ok"},
                                 {"__row_key": "r3", "__read_status": "failed",
                                  "__read_reason": "login_wall"}]},
           "report_output": _report_outputs()}


@pytest.mark.parametrize("status", ["succeeded", "partially_failed"])
def test_a_row_by_row_run_summary_carries_diff_and_row_counts(pg_store, status):
    from services.runtime.run_summary import finalize, load

    run_id = _seed(pg_store, run_id=f"run_rows_{status}", status=status, outputs=ROW_RUN)
    summary = finalize(run_id, store=pg_store, narrate=False)
    assert summary is not None, f"a {status} run must have a summary"
    assert summary["diff"] == DIFF
    assert summary["summary"] == ROW_SUMMARY
    assert summary["numbers"] == {"counts": {"result_rows": 2}}
    assert load(run_id, store=pg_store) == summary


def test_a_run_without_a_row_report_has_neither_key(pg_store):
    from services.runtime.run_summary import finalize

    outputs = {"report_output": {"report": {"format": "xlsx", "row_count": 4, "frame": None}}}
    run_id = _seed(pg_store, run_id="run_rows_plain", status="succeeded", outputs=outputs)
    summary = finalize(run_id, store=pg_store, narrate=False)
    assert summary["numbers"] == {"counts": {"result_rows": 4}}
    assert "diff" not in summary and "summary" not in summary


def test_the_diff_is_bounded_by_sheet_row_not_by_cell():
    from services.runtime.run_summary import DIFF_MAX_ROWS, bounded_diff, row_details

    cells = [_cell(r, f) for r in range(2, 2 + DIFF_MAX_ROWS + 50)
             for f in ("Lượt thích", "Lượt chia sẻ")]
    kept = bounded_diff(cells)
    assert len({c["row_key"] for c in kept}) == DIFF_MAX_ROWS
    assert len(kept) == 2 * DIFF_MAX_ROWS            # every cell of a kept row stays
    assert kept == cells[:2 * DIFF_MAX_ROWS]          # in order, the first rows
    steps = [{"status": "succeeded", "outputs_json": _report_outputs(cells, ROW_SUMMARY)}]
    assert row_details(steps)["diff"] == kept


@pytest.mark.parametrize("status,summarised", [("partially_failed", True), ("failed", False)])
def test_worker_hook_summarises_a_partially_failed_run(status, summarised):
    from services.runtime import worker

    calls: list[str] = []

    async def base(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async def go():
        await worker._with_run_summary(base)("run_h", status)
        await asyncio.gather(*list(worker._SUMMARY_FUTURES))

    with patch.object(worker, "_finalize_run_summary", calls.append):
        asyncio.run(go())
    assert calls == (["run_h"] if summarised else [])


def test_route_backfills_a_partially_failed_run_in_the_contract_shape(pg_store):
    import jsonschema
    import yaml
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_run_summary
    from services.api.auth import make_dev_token

    run_id = _seed(pg_store, run_id="run_rows_route", status="partially_failed",
                   outputs=ROW_RUN)
    app = FastAPI()
    app.include_router(routes_run_summary.router)
    with patch("services.api.app._store", pg_store):
        resp = TestClient(app).get(f"/runs/{run_id}/summary", headers={
            "Authorization": f"Bearer {make_dev_token(OWNER)}"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["diff"] == DIFF and body["summary"] == ROW_SUMMARY
    spec = yaml.safe_load((Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))
    jsonschema.validate(body, {**defs["RunSummary"], "$defs": defs})


def test_the_pushed_chat_card_carries_diff_and_row_counts(pg_store):
    from services.api.teams_chat_store import TeamsChatStore
    from services.runtime.ai.chat_card_schema import validate_card
    from services.runtime.run_summary import finalize

    run_id = _seed(pg_store, run_id="run_rows_card", status="partially_failed",
                   outputs=ROW_RUN, session=SESSION)
    chat = TeamsChatStore(pg_store.dsn)
    with patch("services.api.teams_chat_store.get_teams_chat_store", return_value=chat):
        finalize(run_id, store=pg_store, narrate=False)
    (message,) = chat.list_messages(SESSION, TENANT)
    card = validate_card(message["tool_calls"][0]["card"])
    assert card["diff"] == DIFF and card["summary"] == ROW_SUMMARY
    assert "results" not in card                     # no result_steps ⇒ card as before


def test_the_pushed_chat_card_carries_the_declared_result_tables(pg_store):
    """Spec chat-run-result-tables R-1 (teach chat): ``_push_chat_card`` builds the card
    through ``run_result_chat.result_card_for`` — the run page's tables (pinned/live
    definition of the run), first 20 rows."""
    from services.api.teams_chat_store import TeamsChatStore
    from services.runtime.ai.chat_card_schema import validate_card
    from services.runtime.run_result_tables import load_results
    from services.runtime.run_summary import finalize

    rows = [{"k": f"r{i}", "v": i} for i in range(25)]
    definition = {**DEFINITION, "result_steps": [{"step": "report_output",
                                                  "columns": ["k", "v"]}]}
    run_id = _seed(pg_store, run_id="run_rows_tables", status="succeeded",
                   outputs={"report_output": {"table": rows}}, session=SESSION,
                   wf="wf_sum_tables", definition=definition)
    chat = TeamsChatStore(pg_store.dsn)
    with patch("services.api.teams_chat_store.get_teams_chat_store", return_value=chat):
        finalize(run_id, store=pg_store, narrate=False)
    (message,) = chat.list_messages(SESSION, TENANT)
    (table,) = validate_card(message["tool_calls"][0]["card"])["results"]
    (page,) = load_results(run_id, run=pg_store.get_run(run_id), store=pg_store)
    assert table["rows"] == page["rows"][:20] and len(table["rows"]) == 20
    assert table["row_count"] == page["row_count"] == 25 and table["truncated"]


# ── R-9 after the relay: the summary carries the error_recovery card (stage 4b) ──────

PAGE_WF = "wf_sum_pages"
#: The shape ``map_items`` reads: a map whose body fetch op names a reader profile.
PAGE_DEFINITION = {"steps": [
    {"id": "pages_map", "kind": "map", "map": {"body": {"skill": {"config": {"skill_spec": {
        "operations": [{"kind": "fetch", "params": {"page_reader": "sample-post"}}]}}}}}},
    {"id": "report_output", "type": "ai_generated", "depends_on": ["pages_map"]}]}


def _page_run(store, run_id: str, status: str, outputs: dict = ROW_RUN) -> str:
    return _seed(store, run_id=run_id, status=status, outputs=outputs, wf=PAGE_WF,
                 definition=PAGE_DEFINITION)


def test_a_partially_failed_page_read_summary_offers_the_retry_card(pg_store):
    from services.runtime.ai.chat_card_schema import validate_card
    from services.runtime.intent.sheet_page_read import retry_label
    from services.runtime.intent.sheet_run_end import end_cards
    from services.runtime.run_summary import finalize, load

    run_id = _page_run(pg_store, "run_pages_partial", "partially_failed")
    summary = finalize(run_id, store=pg_store, narrate=False)
    recovery = validate_card(summary["recovery"])
    assert recovery["card"] == "error_recovery" and recovery["run_id"] == run_id
    assert recovery["failed_rows"] == 1
    retry = recovery["actions"][0]
    assert retry == {"id": retry_label(run_id), "label": "Thử lại các dòng lỗi",
                     "kind": "retry_failed"}
    # The SAME card the chat run-end draws for a run that ends inside the relay.
    _text, cards = end_cards(run_id=run_id, phase="partially_failed", base_card=None,
                             steps=pg_store.list_steps(run_id))
    assert cards == [summary["recovery"]]
    assert load(run_id, store=pg_store) == summary


def test_no_retry_action_when_no_row_failed(pg_store):
    from services.runtime.run_summary import finalize, load

    outputs = {**ROW_RUN, "report_output": _report_outputs(
        summary={"ok": 2, "partial": 0, "failed": 0, "total": 2})}
    outputs["pages_map"] = {"out": [{"__row_key": "r2", "__read_status": "ok"}]}
    run_id = _page_run(pg_store, "run_pages_partial_nofail", "partially_failed", outputs)
    finalize(run_id, store=pg_store, narrate=False)
    kinds = [a["kind"] for a in load(run_id, store=pg_store)["recovery"]["actions"]]
    assert kinds == ["dismiss"]


def test_a_succeeded_page_read_run_has_no_recovery(pg_store):
    from services.runtime.run_summary import finalize

    run_id = _page_run(pg_store, "run_pages_ok", "succeeded")
    summary = finalize(run_id, store=pg_store, narrate=False)
    assert summary["summary"] == ROW_SUMMARY and "recovery" not in summary


def test_a_partially_failed_run_that_reads_no_pages_has_no_recovery(pg_store):
    from services.runtime.run_summary import finalize

    run_id = _seed(pg_store, run_id="run_rows_no_reader", status="partially_failed",
                   outputs=ROW_RUN)
    summary = finalize(run_id, store=pg_store, narrate=False)
    assert summary["summary"] == ROW_SUMMARY and "recovery" not in summary


def test_reads_pages_finds_a_reader_op_at_any_step_depth():
    from services.runtime.intent.sheet_run_end import reads_pages

    assert reads_pages(PAGE_DEFINITION)
    assert not reads_pages(DEFINITION)
    assert not reads_pages(None)
    assert not reads_pages({"steps": [{"params": {"page_reader": ""}}]})


def test_the_route_serves_the_recovery_in_the_contract_shape(pg_store):
    import jsonschema
    import yaml
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_run_summary
    from services.api.auth import make_dev_token

    run_id = _page_run(pg_store, "run_pages_route", "partially_failed")
    app = FastAPI()
    app.include_router(routes_run_summary.router)
    with patch("services.api.app._store", pg_store):
        resp = TestClient(app).get(f"/runs/{run_id}/summary", headers={
            "Authorization": f"Bearer {make_dev_token(OWNER)}"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["recovery"]["actions"][0]["kind"] == "retry_failed"
    spec = yaml.safe_load((Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))
    jsonschema.validate(body, {**defs["RunSummary"], "$defs": defs})


def test_run_summary_recovery_mirrors_the_error_recovery_card_contract():
    """``RunSummary.recovery`` and ``chat-card.schema.json``'s ``error_recovery`` branch
    are one shape: a field added to one side only is a failing test."""
    import yaml

    root = Path(__file__).resolve().parents[2] / "contracts"
    schemas = yaml.safe_load((root / "openapi/agentos-core.yaml").read_text())[
        "components"]["schemas"]
    card = next(b for b in json.loads((root / "schemas/chat-card.schema.json").read_text())[
        "oneOf"] if b["properties"]["card"].get("enum") == ["error_recovery"])
    mine = dict(schemas["RunSummaryRecovery"])
    action = dict(schemas["RunSummaryRecoveryAction"])
    for node in (mine, action):
        node.pop("description", None)
    mine["properties"] = {**mine["properties"],
                          "actions": {**mine["properties"]["actions"], "items": action}}

    def norm(node):
        if isinstance(node, dict):
            return {k: norm(v) for k, v in node.items()}
        if isinstance(node, list):
            return sorted(node, key=str)
        return node

    assert norm(mine) == norm(card)


# ── H11 §7: a text field's ``new`` is a string (cowork-sheet-row-enrich o1b) ──────────

def _text_cell_card(new) -> dict:
    return {"card": "run_result", "run_id": "run_txt", "numbers": {"counts": {"ok": 1}},
            "narrative": None, "narrative_status": "none", "artifacts": [],
            "diff": [{"row_key": "r2", "label": "Video 1", "field": "Tiêu đề", "old": None,
                      "new": new, "approx": False, "note": "✅ Đã cập nhật"}]}


def test_a_text_new_value_passes_the_card_validator_and_the_published_schema():
    import jsonschema

    from services.runtime.ai.chat_card_schema import CardSchemaError, validate_card

    root = Path(__file__).resolve().parents[2] / "contracts"
    published = json.loads((root / "schemas/chat-card.schema.json").read_text())
    for new in ("Tiêu đề video #xuhuong", 1300, None):
        card = _text_cell_card(new)
        assert validate_card(card)["diff"][0]["new"] == new
        jsonschema.validate(card, published)
    for bad in (True, {"t": "x"}, ["x"]):
        with pytest.raises(CardSchemaError):
            validate_card(_text_cell_card(bad))


def test_run_summary_diff_row_mirrors_the_run_result_diff_item_contract():
    """``RunSummaryDiffRow`` (OpenAPI) and ``run_result.diff[]`` (chat card) are one shape —
    the summary route and the pushed card carry the same rows (H7/H11 §7)."""
    import yaml

    root = Path(__file__).resolve().parents[2] / "contracts"
    row = dict(yaml.safe_load((root / "openapi/agentos-core.yaml").read_text())[
        "components"]["schemas"]["RunSummaryDiffRow"])
    row.pop("description", None)
    card = next(b for b in json.loads((root / "schemas/chat-card.schema.json").read_text())[
        "oneOf"] if b["properties"]["card"].get("enum") == ["run_result"])
    item = card["properties"]["diff"]["items"]

    def norm(node):
        if isinstance(node, dict):
            return {k: norm(v) for k, v in node.items()}
        if isinstance(node, list):
            return sorted((norm(v) for v in node), key=str)
        return node

    assert norm(row) == norm(item)
    assert sorted(item["properties"]["new"]["type"]) == ["null", "number", "string"]
