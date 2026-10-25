"""Page read per sheet row — the run's downstream half in-process (spec
cowork-sheet-row-enrich R-6/R-7/R-8/R-9; H4 frame, H6 collect, H7 copy, H10 diff).

The definition a real proposal compiles is run piece by piece through the SAME code the
worker uses: ``map_items.expand_one`` (the input-fed map, 4 rows of the run file),
``activities.device_download.resolve_device_recording_fetch_data`` + the interpreter for
each row's body skill (a captured page = a SYNTHETIC stage-1B fixture), one row whose
machine job failed (``map_step.collect`` → a failure part), the merge skill, the report
skill writing the copy (``update_by_key``), and ``map_items.terminal_status``.

Red when removed:
* ``device_download``'s ``page_reader`` / ``_map_row`` wiring — the HTML is refused as
  "not a table" (``test_device_download_reads_a_captured_page_into_its_row``);
* the report's diff sink + summary (``RowUpdateReport``) — no ``diff`` / ``summary``;
* the ``update_by_key`` template on the compiled report — the copy is not written by row.
"""
from __future__ import annotations

import asyncio
import io
from pathlib import Path

import pytest

from services.tests.test_page_read_plan import (  # noqa: F401 — fixtures
    KEY, LINKS, _env, files, propose, session, workbook,
)

_FIX = Path(__file__).resolve().parent / "fixtures" / "page_readers"
#: Row link → its captured page (the stage-1B fixtures' expectations).
PAGES = {LINKS[0]: "reel.html", LINKS[1]: "post_feed.html", LINKS[2]: "post_restricted.html"}
DEAD = "https://www.facebook.com/pagename/posts/999"


@pytest.fixture
def pages(monkeypatch, files):
    """Serve each row's captured page by its device object key (``…/<row>/page.html``)."""
    from services.runtime.specs import artifact_data

    real = artifact_data.resolve_artifact_bytes

    def fake(store, key, **kw):
        if key.startswith("edge/"):
            return (_FIX / key.split("/")[1]).read_bytes(), "text/html"
        return real(store, key, **kw)

    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", fake)
    files[KEY] = workbook(links=(*LINKS, DEAD))
    return files


def _run(spec: dict, inputs: dict, extra: dict | None = None) -> dict:
    from services.runtime.specs.interpreter import Interpreter

    return asyncio.run(Interpreter().run_skill_spec(spec, inputs, extra=extra or {})).outputs


def _steps(p) -> tuple[dict, dict, dict]:
    from services.api._teams_contract import _contract_issues_for_session
    from services.api.app import get_store

    _issues, definition = _contract_issues_for_session(session(p), "fptshop",
                                                      source_store=get_store())
    steps = definition["steps"]
    map_step = next(s for s in steps if s.get("kind") == "map")
    merge = next(s for s in steps if s.get("depends_on") == [map_step["id"]])
    report = next(s for s in steps if s.get("depends_on") == [merge["id"]])
    return map_step, merge, report


def _rows() -> list[dict]:
    from services.runtime.sheet_profile import link_rows

    data = workbook(links=(*LINKS, DEAD))
    return [{"row_key": r["row_key"], "label": f"Dòng {r['row_key'][1:]}",
             "values": {"url": r["url"]}, "url": r["url"]}
            for r in link_rows(data, "x.xlsx", "Link")]


def test_device_download_reads_a_captured_page_into_its_row(pages):
    from services.runtime.activities.device_download import resolve_device_recording_fetch_data

    map_step, _merge, _report = _steps(propose())
    body = map_step["map"]["body"]["skill"]["config"]["skill_spec"]
    out = resolve_device_recording_fetch_data(
        body, None, run_id="run_1", task_id="t", store=None,
        inputs={"_device_object_key": "edge/reel.html/page.html",
                "_map_row": {"row_key": "r2", "values": {"url": LINKS[0]}}})
    (frame,) = out["fetch_data"].values()
    row = frame.iloc[0]
    assert (row["__row_key"], row["__url"], row["__read_status"]) == ("r2", LINKS[0], "ok")
    assert (int(row["reactions"]), int(row["comments"]), int(row["shares"])) == (2346, 4, 19)


def test_the_run_writes_the_copy_by_row_with_diff_summary_and_partial_status(pages):
    from openpyxl import load_workbook

    from services.runtime import map_items, map_step as map_mod
    from services.runtime.activities.device_download import resolve_device_recording_fetch_data
    from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

    p = propose()
    map_step, merge, report = _steps(p)
    held = session(p)["page_read_plan"]
    children, items = map_items.expand_one(
        map_step, {"rows": _rows(), "login_policy": "shared"}, tenant_id="fptshop",
        workflow_id="wf_t")
    collect_step = children[-1]
    skills = [c for c in children if c.get("type") == "ai_generated"]
    assert [i["row_key"] for i in items] == ["r2", "r3", "r4", "r5"]
    vars_: dict = {}
    body_out = map_step["map"]["body"]["skill"]["config"]["skill_spec"]["outputs"][0]["name"]
    for skill, item in zip(skills, items):
        if item["url"] == DEAD:  # the machine job of this row expired (collect mode)
            vars_[skill["id"]] = {map_mod.FAILED_KEY: True, "reason": "edge_job_expired"}
            continue
        spec = skill["config"]["skill_spec"]
        inputs = {**skill["inputs"], "_device_object_key": f"edge/{PAGES[item['url']]}/page.html"}
        fetch = resolve_device_recording_fetch_data(spec, None, run_id="run_1", task_id="t",
                                                    inputs=inputs, store=None)
        # what the worker hands the next step: the outputs as JSON (Temporal converter)
        vars_[skill["id"]] = jsonsafe_outputs(_run(spec, {}, extra=fetch))
    collected = map_mod.collect(collect_step, vars_)
    assert [part["ok"] for part in collected["parts"]] == [True, True, True, False]

    merge_spec = merge["config"]["skill_spec"]
    merged = _run(merge_spec, {merge_spec["inputs"][0]["name"]: collected[body_out]})
    frame = next(iter(merged.values()))
    report_spec = report["config"]["skill_spec"]
    out = _run(report_spec, {report_spec["inputs"][0]["name"]: frame},
               extra={"template_files": {held["run_input"]: pages[KEY]}, "tenant_id": "fptshop"})
    artifact = next(iter(out.values())).public_dict()
    assert artifact["summary"] == {"ok": 2, "partial": 1, "failed": 1, "total": 4}
    diff = {(d["row_key"], d["field"]): d for d in artifact["diff"]}
    assert (diff[("r2", "reactions")]["old"], diff[("r2", "reactions")]["new"]) == (100, 2346)
    assert diff[("r3", "shares")]["approx"] is True
    assert diff[("r4", "comments")]["new"] is None
    assert diff[("r5", "reactions")]["new"] is None

    (delivery,) = [d for d in next(iter(out.values())).deliveries if d.content]
    ws = load_workbook(io.BytesIO(delivery.content)).active
    header = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(header)}
    cell = lambda r, h: ws.cell(row=r, column=col[h]).value  # noqa: E731
    assert [cell(2, h) for h in ("Lượt reaction", "Lượt comment", "Lượt chia sẻ")] == [2346, 4, 19]
    assert [cell(3, h) for h in ("Lượt reaction", "Lượt comment", "Lượt chia sẻ")] == [
        37485, 391, 1300]
    assert ws.cell(row=3, column=col["Lượt chia sẻ"]).number_format.startswith("[>=1000000]")
    assert [cell(4, h) for h in ("Lượt reaction", "Lượt comment", "Lượt chia sẻ")] == [
        4718, 30, 171]  # comments restricted on the page ⇒ the old value stays
    assert [cell(5, h) for h in ("Lượt reaction", "Lượt comment", "Lượt chia sẻ")] == [
        400, 40, 4]  # the failed row keeps every old number
    assert header[-1] == "Ghi chú cập nhật"
    assert str(cell(2, "Ghi chú cập nhật")).startswith("✅")
    assert str(cell(4, "Ghi chú cập nhật")).startswith("⚠")
    assert str(cell(5, "Ghi chú cập nhật")).startswith("❌")
    assert ws.cell(row=2, column=col["Link"]).hyperlink.target == LINKS[0]  # links kept

    status, _outputs, error = map_items.terminal_status(
        ("succeeded", {collect_step["id"]: collected}, None), [collect_step])
    assert status == "partially_failed" and error.startswith("1/4")


def test_a_report_without_a_row_keyed_template_keeps_the_plain_artifact():
    import pandas as pd

    from services.runtime.operations.base import ReportArtifact
    from services.runtime.operations.report import RowUpdateReport, row_summary

    spec = {"skill_id": "r", "name": "r", "skill_type": "report", "mission": "m",
            "inputs": [{"name": "t", "type": "table", "source": "skill"}],
            "outputs": [{"name": "f", "type": "table"}],
            "operations": [{"id": "f", "kind": "report", "input_ref": "t", "params": {
                "deliverables": [{"channel": "download", "format": "csv",
                                  "filename": "x.csv"}]}}],
            "acceptance_criteria": [], "code_gen": {"escape_hatch": False,
                                                    "custom_python": None}, "version": 1}
    artifact = _run(spec, {"t": pd.DataFrame({"a": [1]})})["f"]
    assert type(artifact) is ReportArtifact and not isinstance(artifact, RowUpdateReport)
    assert row_summary(pd.DataFrame({"a": [1, 2]})) == {"ok": 2, "partial": 0, "failed": 0,
                                                       "total": 2}
