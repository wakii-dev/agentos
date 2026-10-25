"""H6 — a map fed by a COLUMN of the run's input workbook, a configurable row ceiling,
``on_item_error = "collect"`` and the ``partially_failed`` run status (spec
``cowork-sheet-row-enrich`` H6, OQ-2 / OQ-6; ADR-0090 amendment 2026-10-25).

Generic fixture (a sheet of page links); no production name is use-case specific.

| Test | Red when… |
|---|---|
| ``over.input`` compiles into the stored map (login ``shared`` by default) | ``_map_config`` drops ``over.input`` / keeps ``fresh`` |
| a malformed ``over`` / ``on_item_error`` is refused | junk compiles silently |
| a param-set map compiles exactly as before | the H6 change leaks into param-set maps |
| run start reads the link column of the uploaded workbook | rows still come only from a param set |
| an empty column is ``map_rows_empty`` | an empty fan-out "succeeds" |
| more links than ``AGENTOS_MAP_MAX_ROWS`` is ``map_rows_over_limit`` (+ the limit) | no ceiling / the old hard 50 |
| a non-http(s) link is one failed row in collect mode, a refusal in fail mode | it reaches a machine |
| a failed child is collected as a one-row failure table, the merge concatenates it | the run fails / the merge sees ``None`` |
| run status succeeded / partially_failed / failed by parts | ``terminal_status`` removed |
"""
from __future__ import annotations

import asyncio
import copy
import io

import pytest
from temporalio.exceptions import ApplicationError, CancelledError

from services.runtime import map_items, map_step
from services.runtime import workflow_param_sets_store as store_mod
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.tests._de_support import OWNER, TENANT, seed_recording
from services.tests.test_teach_rec_map_compile import BODY_ID, MAP_ID, MERGE_ID, _team

WF = "wf_page_links"
INPUT = "links_file"
COLUMN = "Link"
KEY = f"tenants/{TENANT}/uploads/links.xlsx"
SCHEMA = {"schema_version": 2, "params": [
    {"key": "url", "label": "Link", "type": "text", "required": True, "mode": "iterate",
     "bind": {"step_seq": 1, "field": "url"}}]}
LINKS = ["https://pages.example.com/a", "https://pages.example.com/b",
         "https://pages.example.com/c"]


def _input_defn(*, on_item_error: str | None = "collect", **over_extra) -> dict:
    graph, specs = _team()
    node = next(n for n in graph["nodes"] if n["id"] == MAP_ID)
    node["data"]["over"] = {"input": INPUT, "column": COLUMN, "key": "sheet_row", **over_extra}
    if on_item_error:
        node["data"]["on_item_error"] = on_item_error
    defn = build_workflow_definition(graph, specs, workflow_id=WF, name="Đọc trang theo dòng")
    defn["id"] = WF
    return defn


def _xlsx(links: list[str], *, header: str = COLUMN) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Tên", header])
    for i, url in enumerate(links, start=2):
        ws.cell(row=i, column=1, value=f"Trang {i}")
        cell = ws.cell(row=i, column=2, value="xem")
        cell.hyperlink = url  # the TARGET, not the text, is the link (H5)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def sheet_profile():
    """The real H5 reader (``sheet_profile.link_rows``) — no stand-in."""
    from services.runtime import sheet_profile as real

    return real


@pytest.fixture
def seeded(pg_store, monkeypatch, sheet_profile):
    """A workflow with an input-fed map, its recording, a run whose input is the file."""
    from services.runtime.specs import artifact_data

    defn = _input_defn()
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
               "created_by, definition_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (WF, "Đọc trang", "ops", "draft", TENANT, OWNER, OWNER, pg_store._json(defn), now,
             now))
        seed_recording(pg_store, c, recording_id="rec_wh_stock", tenant_id=TENANT,
                       param_config=SCHEMA)
        pg_store._exec(
            c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
               "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
            ("run_links_1", TENANT, WF, "running", f"user:{OWNER}",
             pg_store._json({INPUT: KEY}), now))
    book = {"bytes": _xlsx(LINKS)}

    def read(_store, key):
        assert key == KEY
        return book["bytes"], None

    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", read)
    published: list[tuple] = []
    monkeypatch.setattr(map_step, "publish_map_item",
                        lambda **kw: published.append((kw["item"], kw["status"])))
    return {"store": pg_store, "defn": defn, "book": book, "published": published}


def _expand(seeded, defn=None):
    return store_mod.expand_maps_for_run(seeded["store"], defn or seeded["defn"],
                                         run_id="run_links_1")


# ── compile ──────────────────────────────────────────────────────────────────

def test_over_input_compiles_into_the_stored_map_with_shared_login_and_collect():
    step = next(s for s in _input_defn()["steps"] if s["id"] == MAP_ID)
    cfg = step["map"]
    assert cfg["over"] == {"input": INPUT, "column": COLUMN, "key": "sheet_row"}
    assert cfg["on_item_error"] == "collect" and cfg["login_policy"] == "shared"
    # A capture-producing body is still a replay_web device step without ``expect``:
    # the existing gate admits it unchanged.
    assert cfg["body"]["device"]["inputs"]["kind"] == "replay_web"


@pytest.mark.parametrize("data, msg", [
    ({"on_item_error": "skip"}, "on_item_error"),
    ({"over": {"input": INPUT, "column": ""}}, "over.input"),
    ({"over": {"input": INPUT, "column": COLUMN, "key": "row_number"}}, "over.key"),
    ({"over": {"input": INPUT, "column": COLUMN, "param_set_id": "wps_00000000aa"}}, "both"),
    ({"over": {"input": INPUT, "column": COLUMN}, "login_policy": "sometimes"},
     "login_policy"),
])
def test_a_malformed_item_config_is_refused(data, msg):
    with pytest.raises(map_step.MapStepError, match=msg):
        map_items.compile_item_config(MAP_ID, data)


def test_a_param_set_map_compiles_exactly_as_before():
    graph, specs = _team()
    cfg = next(s for s in build_workflow_definition(graph, specs, workflow_id=WF, name="x")
               ["steps"] if s["id"] == MAP_ID)["map"]
    assert cfg["over"] == {"param_set_id": None} and cfg["on_item_error"] == "fail"
    assert "login_policy" not in cfg


# ── expand (run start) ───────────────────────────────────────────────────────

def test_run_start_reads_the_link_column_of_the_uploaded_workbook(seeded):
    steps = {s["id"]: s for s in _expand(seeded)["steps"]}
    devices = [steps[f"{BODY_ID}__device[{i}]"] for i in range(3)]
    assert [d["inputs"]["dynamic_params"]["url"] for d in devices] == LINKS
    assert [d["inputs"]["map_item"]["row_key"] for d in devices] == ["r2", "r3", "r4"]
    # login_policy shared ⇒ the person's own profile, not one isolated profile per row
    assert all(d["inputs"]["profile"]["mode"] == "default" for d in devices)
    skill = steps[f"{BODY_ID}[1]"]
    assert skill["inputs"]["_map_row"] == {"row_key": "r3", "values": {"url": LINKS[1]}}
    assert devices[0]["map_item_error"] == skill["map_item_error"] == "collect"
    assert skill["map_item_source"] == f"{BODY_ID}__device[1]"
    collect = steps[MAP_ID]
    assert collect["kind"] == "map_collect"
    assert collect["map_collect"]["on_item_error"] == "collect"
    assert [it["url"] for it in collect["map_collect"]["items"]] == LINKS
    merge = steps[MERGE_ID]["config"]["skill_spec"]["operations"][0]["params"]
    assert merge["expected_parts"] == 3
    assert [s for _, s in seeded["published"]] == ["pending"] * 3


def test_an_empty_link_column_fails_the_run_by_name(seeded):
    seeded["book"]["bytes"] = _xlsx([])
    with pytest.raises(ApplicationError) as caught:
        _expand(seeded)
    assert caught.value.type == "MAP_EXPANSION_FAILED" and caught.value.non_retryable
    assert caught.value.details[0] == "map_rows_empty"


def test_more_links_than_the_ceiling_fails_loud_with_the_limit(seeded, monkeypatch):
    monkeypatch.setenv("AGENTOS_MAP_MAX_ROWS", "2")
    with pytest.raises(ApplicationError) as caught:
        _expand(seeded)
    assert caught.value.details[0] == "map_rows_over_limit"
    assert "vượt giới hạn 2 dòng" in str(caught.value)
    assert seeded["published"] == []                 # nothing reached a machine


def test_the_default_ceiling_is_500_and_the_param_set_put_follows_it(monkeypatch):
    from services.api.config_tunables import get_map_max_rows
    from services.api.routes_workflow_param_sets import ParamSetPutBody

    monkeypatch.delenv("AGENTOS_MAP_MAX_ROWS", raising=False)
    assert get_map_max_rows() == 500 == map_step.DEFAULT_MAX_ROWS
    monkeypatch.setenv("AGENTOS_MAP_MAX_ROWS", "0")
    assert get_map_max_rows() == 1                   # ≥ 1, never an empty fan-out
    limit = ParamSetPutBody.model_fields["rows"].metadata
    assert any(getattr(m, "max_length", None) == 500 for m in limit)


def test_a_bad_link_is_one_failed_row_in_collect_mode(seeded):
    seeded["book"]["bytes"] = _xlsx([LINKS[0], "ftp://pages.example.com/x", LINKS[2]])
    steps = {s["id"]: s for s in _expand(seeded)["steps"]}
    assert f"{BODY_ID}__device[1]" not in steps and f"{BODY_ID}[1]" not in steps
    collect = steps[MAP_ID]
    assert collect["depends_on"] == [f"{BODY_ID}[0]", f"{BODY_ID}[2]"]
    assert collect["map_collect"]["items"][1]["error"] == "invalid_url"
    assert [s for _, s in seeded["published"]] == ["pending", "failed", "pending"]


def test_a_bad_link_fails_the_expansion_in_fail_mode(seeded):
    seeded["book"]["bytes"] = _xlsx([LINKS[0], "not a link"])
    with pytest.raises(ApplicationError) as caught:
        _expand(seeded, _input_defn(on_item_error=None))
    assert caught.value.details[0] == "invalid_url"


def test_a_run_without_the_file_fails_by_name(seeded):
    store = seeded["store"]
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET inputs_json = ? WHERE run_id = ?",
                    (store._json({}), "run_links_1"))
    with pytest.raises(ApplicationError) as caught:
        _expand(seeded)
    assert caught.value.details[0] == "map_input_missing"


# ── collect mode (workflow body) ─────────────────────────────────────────────

class _Host:
    """``_run_frontier`` host: device child ``fail`` raises like a failed edge job."""

    def __init__(self, fail: set[str]) -> None:
        self.fail, self.calls = fail, []

    async def _execute_step(self, step, vars_, outputs, **_kw):
        sid = step["id"]
        self.calls.append(sid)
        if sid in self.fail:
            raise ApplicationError("Bước chạy trên máy thất bại: step_2_capture_too_large",
                                   type="EdgeJobFailed", non_retryable=True)
        if step.get("activity") == "edge_dispatch":
            result = {"object_key": f"edge/{sid}.html"}
        elif step.get("map_of"):
            result = {"ton_kho": [{"__row_key": step["inputs"]["_map_row"]["row_key"],
                                   "__read_status": "ok"}]}
        else:
            result = {"ran": True}
        vars_[sid] = outputs[sid] = result
        return "continue"


def _frontier(steps: list[dict], host) -> tuple[dict, dict]:
    from services.runtime.workflow_frontier import FrontierSchedulerMixin

    class H(FrontierSchedulerMixin):
        _execute_step = host._execute_step

    vars_: dict = {}
    outputs: dict = {}
    assert asyncio.run(H()._run_frontier(
        steps, vars_, outputs, run_id="run_links", inputs={}, guard=None,
        fail_loud_refs=True, route_fetch=False, fetch_task_queue="")) == "done"
    return vars_, outputs


def _expanded(on_item_error: str | None = "collect") -> list[dict]:
    rows = [{"row_key": f"r{i + 2}", "label": f"Dòng {i + 2}", "values": {"url": u}, "url": u}
            for i, u in enumerate(LINKS)]
    steps, _ = map_step.expand_steps(
        copy.deepcopy(_input_defn(on_item_error=on_item_error)["steps"]),
        {MAP_ID: {"param_set_id": None, "rows": rows, "login_policy": "shared"}},
        tenant_id=TENANT, workflow_id=WF)
    return steps


def test_a_failed_child_is_collected_as_a_one_row_failure_table():
    import pandas as pd

    from services.runtime.operations import merge as merge_op
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.interpreter import _coerce_table_inputs

    host = _Host(fail={f"{BODY_ID}__device[1]"})
    vars_, outputs = _frontier(_expanded(), host)
    assert f"{BODY_ID}[1]" not in host.calls          # nothing to read: skill child skipped
    assert MERGE_ID in host.calls                      # the run went on
    out = vars_[MAP_ID]
    assert [p["ok"] for p in out["parts"]] == [True, False, True]
    assert out["parts"][1]["reason"] == "step_2_capture_too_large"
    assert out["ton_kho"][1] == [{"__row_key": "r3", "__url": LINKS[1],
                                  "__read_status": "failed",
                                  "__read_reason": "step_2_capture_too_large"}]
    # The merge built for the map concatenates the failure row like any part.
    spec = {"inputs": [{"name": "ton_kho", "type": "file[]"}]}
    frames = _coerce_table_inputs(spec, {"ton_kho": out["ton_kho"]})["ton_kho"]
    merged = asyncio.run(merge_op.execute(
        {"mode": "concat", "expected_parts": 3, "on_missing_part": "fail"}, frames,
        OpContext(expr=None)))
    assert isinstance(merged, pd.DataFrame) and list(merged["__row_key"]) == ["r2", "r3", "r4"]
    assert list(merged["__read_status"]) == ["ok", "failed", "ok"]


def test_fail_mode_still_fails_the_run_on_a_failed_child():
    with pytest.raises(ApplicationError, match="capture_too_large"):
        _frontier(_expanded(on_item_error=None), _Host(fail={f"{BODY_ID}__device[0]"}))


def test_a_cancel_and_a_missing_login_are_never_one_rows_failure():
    from temporalio.exceptions import ActivityError, RetryState

    step = {"id": "x[0]", "map_item_error": "collect"}

    def raising(exc):
        async def execute(*_a, **_k):
            raise exc
        return execute

    cancelled = ActivityError("cancelled", scheduled_event_id=1, started_event_id=2,
                              identity="w", activity_type="edge_dispatch", activity_id="1",
                              retry_state=RetryState.NON_RETRYABLE_FAILURE)
    cancelled.__cause__ = CancelledError("run cancelled")
    login = ApplicationError("cần đăng nhập", type="AwaitingLoginError")
    for exc in (cancelled, login):
        with pytest.raises(type(exc)):
            asyncio.run(map_step.run_map_item(raising(exc), step, {}, {}))


def test_a_non_collect_step_is_dispatched_unwrapped():
    sentinel = object()
    assert map_step.run_map_item(lambda *a, **k: sentinel, {"id": "s"}, {}, {}) is sentinel


def test_failure_reason_prefers_a_detail_code_then_the_message_tail_then_the_type():
    denied = ApplicationError("Máy từ chối", "origin_not_allowed", type="EdgeJobDenied")
    expired = ApplicationError("Bước chạy trên máy đã quá hạn chờ: máy không báo kết quả.",
                               type="EdgeJobExpired")
    assert map_items.failure_reason(denied) == "origin_not_allowed"
    assert map_items.failure_reason(expired) == "edge_job_expired"
    assert map_items.failure_reason(RuntimeError("x")) == "item_failed"


def test_a_page_that_never_opened_is_its_rows_reason_and_counts_for_the_breaker():
    """R-20: the host reports ``error = step_<n>_page_unreachable``; ``_edge_outcome``
    raises it as the failed job's message tail; the row's reason is that code, it
    reads as "không mở được trang …", and the row counts as a failure for the breaker."""
    from services.runtime.activities._edge_outcome import raise_for
    from services.runtime.report_delivery.template_update import reason_text

    with pytest.raises(ApplicationError) as caught:
        raise_for({"status": "failed", "error": "step_1_page_unreachable"}, None,
                  linked_devices=1)
    reason = map_items.failure_reason(caught.value)
    assert reason == "step_1_page_unreachable"
    assert reason_text(reason) == "không mở được trang (mạng/VPN chặn hoặc trang không phản hồi)"
    assert map_items.row_failure({map_items.FAILED_KEY: True, "reason": reason}) == reason


# ── terminal run status ──────────────────────────────────────────────────────

def _status(parts_ok: list[bool], *, decided: str = "succeeded", mode: str = "collect"):
    steps = [{"id": MAP_ID, "kind": "map_collect", "map_collect": {"on_item_error": mode}}]
    outputs = {MAP_ID: {"parts": [{"ok": ok} for ok in parts_ok]}}
    return map_items.terminal_status((decided, outputs, None), steps)


@pytest.mark.parametrize("parts, status", [
    ([True, True, True], "succeeded"),
    ([True, False, True], "partially_failed"),
    ([False, False], "failed"),
])
def test_the_run_status_follows_the_parts(parts, status):
    got, _, error = _status(parts)
    assert got == status
    assert (error is None) == (status == "succeeded")


def test_a_fail_mode_map_and_a_degraded_run_keep_their_status():
    assert _status([True, False], mode="fail")[0] == "succeeded"
    got, _, error = map_items.terminal_status(
        ("degraded", {MAP_ID: {"parts": [{"ok": True}, {"ok": False}]}}, "bước X bị bỏ qua"),
        [{"id": MAP_ID, "kind": "map_collect", "map_collect": {"on_item_error": "collect"}}])
    assert got == "degraded" and error.startswith("bước X bị bỏ qua · 1/2 dòng")


def test_the_workflow_writes_the_counted_status():
    """The terminal ``set_run_status`` args go through ``map_items.terminal_status``."""
    from pathlib import Path

    src = Path(map_step.__file__).with_name("workflow.py").read_text(encoding="utf-8")
    assert "*map_terminal_status(terminal_run_status(" in src
