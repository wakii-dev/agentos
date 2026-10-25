"""Stage 4 of ``cowork-sheet-row-enrich`` — the server half of R-6 (pacing + own window,
one read per link, the consecutive-failure breaker) and TD-1907 (a row whose page read
failed is a failed row). R-9 (retry of the failed rows) is in
``test_row_enrich_stage4_retry.py``.

REAL: Postgres (recording, run row — the ``seeded`` fixture of
``test_map_rows_from_input``), ``sheet_profile``, the page-reader profiles, the map
compile / expansion / frontier / collect code. Doubles: the object-store read, the
machine (``_Host`` raises like a failed edge job).

| Test | Red when… |
|---|---|
| the reader's ``fetch`` block becomes the job payload's ``tab`` / ``pace`` | ``_device_child`` drops ``options`` / ``job_payload`` strips them |
| a malformed ``fetch`` block fails loud at load | the validator accepts junk |
| rows of one link dispatch ONE machine job, every row keeps its own frame | ``dedupe_rows`` removed (3 jobs) |
| K consecutive failed rows pause the rest (``paused_after_failures``) | the breaker check in ``collect_child`` removed |
| breaker 0 = off; the run-start seam takes ``AGENTOS_MAP_BREAKER_CONSECUTIVE`` | default not wired |
| a job that succeeded with a failed read is a failed part (TD-1907) | ``collect`` ignores ``__read_status`` |
| ``_map_only_rows`` dispatches only the listed rows | ``only_rows`` removed |
| the recovery card names the pause and offers the retry chip | old card |
"""
from __future__ import annotations

import asyncio
import copy
import json

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime import map_items, map_step
from services.runtime import page_readers
from services.runtime import workflow_param_sets_store as store_mod
from services.tests.test_map_rows_from_input import (  # noqa: F401 — fixtures
    INPUT, KEY, LINKS, TENANT, WF, _expand, _frontier, _input_defn, _xlsx, seeded,
    sheet_profile,
)
from services.tests.test_teach_rec_map_compile import BODY_ID, MAP_ID, MERGE_ID


def _with_reader(defn: dict, reader: str = "sample-post") -> dict:
    """The body reads its page with ``reader`` (what ``stamp_page_reader`` compiles)."""
    out = copy.deepcopy(defn)
    step = next(s for s in out["steps"] if s["id"] == MAP_ID)
    op = step["map"]["body"]["skill"]["config"]["skill_spec"]["operations"][0]
    op.setdefault("params", {})["page_reader"] = reader
    return out


def _rows(urls: list[str]) -> list[dict]:
    return [{"row_key": f"r{i + 2}", "label": f"Dòng {i + 2}", "values": {"url": u}, "url": u}
            for i, u in enumerate(urls)]


def _steps(urls: list[str], *, breaker: int = 0, defn: dict | None = None,
           login: str = "shared", dedupe: bool = True) -> list[dict]:
    rows = _rows(urls)
    rows = map_items.dedupe_rows(rows) if dedupe else rows
    steps, _ = map_step.expand_steps(
        copy.deepcopy((defn or _input_defn())["steps"]),
        {MAP_ID: {"param_set_id": None, "rows": rows, "login_policy": login}},
        tenant_id=TENANT, workflow_id=WF, breaker=breaker)
    return steps


class _Machine:
    """``_run_frontier`` host: ``fail`` device children raise like a failed edge job;
    ``unread`` skill children return an H4 frame whose page read failed."""

    def __init__(self, fail=(), unread=()) -> None:
        self.fail, self.unread, self.calls = set(fail), set(unread), []

    async def _execute_step(self, step, vars_, outputs, **_kw):
        sid = step["id"]
        self.calls.append(sid)
        if sid in self.fail:
            raise ApplicationError("Bước chạy trên máy thất bại: step_1_timeout",
                                   type="EdgeJobFailed", non_retryable=True)
        if step.get("activity") == "edge_dispatch":
            result = {"object_key": f"edge/{sid}.html"}
        elif step.get("map_of"):
            row = step["inputs"]["_map_row"]
            status = "failed" if sid in self.unread else "ok"
            result = {"ton_kho": [{"__row_key": row["row_key"], "__url": row["values"]["url"],
                                   "__read_status": status,
                                   "__read_reason": "login_wall" if status == "failed"
                                   else "",
                                   "__object_key": step["inputs"]["_device_object_key"]}]}
        else:
            result = {"ran": True}
        vars_[sid] = outputs[sid] = result
        return "continue"


def _map_jobs(steps: list[dict]) -> list[dict]:
    """The machine children of the map (the fixture team also has a one-shot download)."""
    return [s for s in steps if s.get("map_of") == MAP_ID and s.get("activity") == "edge_dispatch"]


def _devices(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith(f"{BODY_ID}__device[")]


# ── 1. pacing + own window travel from the reader profile to the job payload ──

def test_shipped_reader_profiles_carry_their_fetch_options():
    fb = page_readers.load_profile("facebook-public-post")
    assert page_readers.job_options(fb) == {
        "tab": "dedicated", "pace": {"min_interval_ms": 2000, "jitter_ms": 2000}}
    sample = page_readers.load_profile("sample-post")
    assert page_readers.job_options(sample) == {
        "tab": "dedicated", "pace": {"min_interval_ms": 100, "jitter_ms": 100}}
    assert page_readers.job_options({k: v for k, v in sample.items() if k != "fetch"}) == {}
    off = {**sample, "fetch": {"dedicated_window": False, "min_interval_ms": 0,
                               "jitter_ms": 0}}
    assert page_readers.job_options(off) == {}


def test_the_job_payload_carries_tab_and_pace_from_the_reader(monkeypatch):
    from services.runtime.activities.edge_dispatch_kinds import job_payload
    from services.runtime.devices import artifacts

    monkeypatch.setattr(artifacts, "presign_put", lambda key, **_kw: {"object_key": key})
    steps = {s["id"]: s for s in _steps(LINKS, defn=_with_reader(_input_defn()))}
    device = steps[f"{BODY_ID}__device[0]"]
    assert device["inputs"]["tab"] == "dedicated"
    assert device["inputs"]["pace"] == {"min_interval_ms": 100, "jitter_ms": 100}
    payload, _key = job_payload(device["inputs"], kind="replay_web", level=2,
                                tenant_id=TENANT, run_id="run_1", step_id=device["id"])
    assert payload["tab"] == "dedicated"
    assert payload["pace"] == {"min_interval_ms": 100, "jitter_ms": 100}
    # a body without a reader profile: today's payload, no tab / pace
    plain = {s["id"]: s for s in _steps(LINKS)}[f"{BODY_ID}__device[0]"]
    assert "tab" not in plain["inputs"] and "pace" not in plain["inputs"]


def test_an_unknown_reader_profile_fails_the_expansion_by_name():
    with pytest.raises(map_step.MapStepError) as caught:
        _steps(LINKS, defn=_with_reader(_input_defn(), "no-such-reader"))
    assert caught.value.code == "map_reader_unknown"


@pytest.fixture
def profile_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(page_readers, "_PROFILES_DIR", tmp_path)
    page_readers._load.cache_clear()
    yield tmp_path
    page_readers._load.cache_clear()


@pytest.mark.parametrize("fetch", [
    "fast", {"dedicated_window": True}, {"dedicated_window": "yes", "min_interval_ms": 0,
                                          "jitter_ms": 0},
    {"dedicated_window": True, "min_interval_ms": -1, "jitter_ms": 0},
    {"dedicated_window": True, "min_interval_ms": True, "jitter_ms": 0},
    {"dedicated_window": True, "min_interval_ms": 0, "jitter_ms": 60_001},
    {"dedicated_window": True, "min_interval_ms": 0, "jitter_ms": 0, "retries": 3},
])
def test_a_malformed_fetch_block_fails_loud_at_load(profile_dir, fetch):
    from pathlib import Path

    shipped = Path(page_readers.__file__).resolve().parent / "profiles" / "sample-post.json"
    profile = json.loads(shipped.read_text("utf-8"))
    profile["fetch"] = fetch
    (profile_dir / "sample-post.json").write_text(json.dumps(profile), "utf-8")
    with pytest.raises(ValueError, match="fetch"):
        page_readers.load_profile("sample-post")


# ── 2. one read per link ──────────────────────────────────────────────────────

DUPES = [LINKS[0], LINKS[1], LINKS[0] + "#comments", "https://PAGES.example.com/b/"]


def test_rows_of_one_link_dispatch_one_job_and_each_keeps_its_own_frame():
    import pandas as pd

    from services.runtime.operations import merge as merge_op
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.report import row_summary
    from services.runtime.specs.interpreter import _coerce_table_inputs

    steps = _steps(DUPES)
    by_id = {s["id"]: s for s in steps}
    assert [s["id"] for s in _map_jobs(steps)] == [
        f"{BODY_ID}__device[0]", f"{BODY_ID}__device[1]"]
    assert by_id[f"{BODY_ID}[2]"]["depends_on"] == [f"{BODY_ID}__device[0]"]
    assert by_id[f"{BODY_ID}[3]"]["depends_on"] == [f"{BODY_ID}__device[1]"]
    assert by_id[f"{BODY_ID}[3]"]["inputs"]["_map_row"] == {
        "row_key": "r5", "values": {"url": DUPES[3]}}

    machine = _Machine()
    vars_, _ = _frontier(steps, machine)
    assert len(_devices(machine.calls)) == 2               # 4 rows, 2 distinct links
    out = vars_[MAP_ID]
    assert [p["row_key"] for p in out["parts"]] == ["r2", "r3", "r4", "r5"]
    assert all(p["ok"] for p in out["parts"])
    frames = [f[0] for f in out["ton_kho"]]
    assert [f["__row_key"] for f in frames] == ["r2", "r3", "r4", "r5"]
    assert frames[2]["__object_key"] == frames[0]["__object_key"]   # the same page read
    spec = {"inputs": [{"name": "ton_kho", "type": "file[]"}]}
    merged = asyncio.run(merge_op.execute(
        {"mode": "concat", "expected_parts": 4, "on_missing_part": "fail"},
        _coerce_table_inputs(spec, {"ton_kho": out["ton_kho"]})["ton_kho"],
        OpContext(expr=None)))
    assert isinstance(merged, pd.DataFrame)
    assert row_summary(merged) == {"ok": 4, "partial": 0, "failed": 0, "total": 4}


def test_a_failed_shared_job_fails_every_row_of_that_link():
    machine = _Machine(fail={f"{BODY_ID}__device[0]"})
    vars_, _ = _frontier(_steps(DUPES), machine)
    parts = vars_[MAP_ID]["parts"]
    assert [p["ok"] for p in parts] == [False, True, False, True]
    assert parts[2]["reason"] == "step_1_timeout"


def test_rows_with_their_own_sign_in_are_never_merged():
    steps = _steps(DUPES, login="fresh")
    assert len(_map_jobs(steps)) == 4


def test_link_identity_drops_fragment_trailing_slash_and_host_case_only():
    same = map_items.link_identity
    assert same("https://A.example.com/p/1/#x") == same("https://a.example.com/p/1")
    assert same("https://a.example.com/p/1?id=2") != same("https://a.example.com/p/1?id=3")
    assert same("https://a.example.com/P/1") != same("https://a.example.com/p/1")


def test_run_start_reads_duplicate_links_once(seeded):
    seeded["book"]["bytes"] = _xlsx(DUPES)
    steps = _expand(seeded)["steps"]
    devices = _map_jobs(steps)
    assert [d["inputs"]["dynamic_params"]["url"] for d in devices] == LINKS[:2]
    collect = next(s for s in steps if s["id"] == MAP_ID)
    assert collect["map_collect"]["total"] == 4                 # rows, not jobs
    assert [it["device_step_id"] for it in collect["map_collect"]["items"]] == [
        f"{BODY_ID}__device[0]", f"{BODY_ID}__device[1]", f"{BODY_ID}__device[0]",
        f"{BODY_ID}__device[1]"]


# ── 3. the breaker ────────────────────────────────────────────────────────────

FIVE = [f"https://pages.example.com/{c}" for c in "abcde"]


def test_k_consecutive_failed_rows_pause_the_rest():
    machine = _Machine(fail={f"{BODY_ID}__device[1]"}, unread={f"{BODY_ID}[2]"})
    steps = _steps(FIVE, breaker=2)
    vars_, outputs = _frontier(steps, machine)
    # row 1: job failed · row 2: job ok, page unread ⇒ 2 consecutive ⇒ rows 3, 4 paused
    assert _devices(machine.calls) == [f"{BODY_ID}__device[{i}]" for i in range(3)]
    parts = vars_[MAP_ID]["parts"]
    assert [p["ok"] for p in parts] == [True, False, False, False, False]
    assert [p.get("reason") for p in parts] == [
        None, "step_1_timeout", "login_wall", "paused_after_failures", "paused_after_failures"]
    assert vars_[MAP_ID]["ton_kho"][3] == [{
        "__row_key": "r5", "__url": FIVE[3], "__read_status": "failed",
        "__read_reason": "paused_after_failures"}]
    assert MERGE_ID in machine.calls                          # the run goes on to the copy
    status, _out, error = map_items.terminal_status(
        ("succeeded", outputs, None), [s for s in steps if s["id"] == MAP_ID])
    assert status == "partially_failed" and error.startswith("4/5")


def test_the_breaker_counts_consecutive_rows_only():
    machine = _Machine(fail={f"{BODY_ID}__device[0]", f"{BODY_ID}__device[2]"})
    vars_, _ = _frontier(_steps(FIVE, breaker=2), machine)
    assert len(_devices(machine.calls)) == 5                  # never two failures in a row
    assert [p["ok"] for p in vars_[MAP_ID]["parts"]] == [False, True, False, True, True]


def test_all_rows_failing_ends_the_run_failed():
    machine = _Machine(fail={f"{BODY_ID}__device[0]", f"{BODY_ID}__device[1]"})
    steps = _steps(FIVE, breaker=2)
    _vars, outputs = _frontier(steps, machine)
    assert len(_devices(machine.calls)) == 2
    status, _out, error = map_items.terminal_status(
        ("succeeded", outputs, None), [s for s in steps if s["id"] == MAP_ID])
    assert status == "failed" and error.startswith("Không dòng nào")


def test_breaker_zero_is_off_and_fail_mode_is_never_armed():
    machine = _Machine(fail={f"{BODY_ID}__device[{i}]" for i in range(4)})
    vars_, _ = _frontier(_steps(FIVE, breaker=0), machine)
    assert len(_devices(machine.calls)) == 5
    assert not any(map_items.BREAKER_KEY in s for s in _steps(FIVE, breaker=0))
    fail_mode = _steps(FIVE, breaker=3, defn=_input_defn(on_item_error=None))
    assert not any(map_items.BREAKER_KEY in s for s in fail_mode)


def test_an_armed_device_child_waits_for_the_row_before_it():
    steps = {s["id"]: s for s in _steps(FIVE, breaker=2)}
    first, third = steps[f"{BODY_ID}__device[0]"], steps[f"{BODY_ID}__device[2]"]
    assert map_items.BREAKER_KEY not in first
    assert third["depends_on"] == [f"{BODY_ID}__device[1]", f"{BODY_ID}[1]"]
    assert third[map_items.BREAKER_KEY] == {"after": 2, "prior": [f"{BODY_ID}[0]",
                                                                 f"{BODY_ID}[1]"]}


def test_the_run_start_seam_takes_the_configured_breaker(seeded, monkeypatch):
    from services.api.config_tunables import get_map_breaker_consecutive

    seeded["book"]["bytes"] = _xlsx(FIVE)
    monkeypatch.delenv("AGENTOS_MAP_BREAKER_CONSECUTIVE", raising=False)
    assert get_map_breaker_consecutive() == 3
    steps = {s["id"]: s for s in _expand(seeded)["steps"]}
    assert steps[f"{BODY_ID}__device[3]"][map_items.BREAKER_KEY]["after"] == 3
    monkeypatch.setenv("AGENTOS_MAP_BREAKER_CONSECUTIVE", "0")
    assert not any(map_items.BREAKER_KEY in s for s in _expand(seeded)["steps"])
    for junk in ("-2", "many"):
        monkeypatch.setenv("AGENTOS_MAP_BREAKER_CONSECUTIVE", junk)
        assert get_map_breaker_consecutive() == 3


# ── 4. TD-1907 — a read that failed is a failed row ───────────────────────────

def test_a_job_that_succeeded_with_an_unread_page_is_a_failed_part():
    machine = _Machine(unread={f"{BODY_ID}[0]", f"{BODY_ID}[1]", f"{BODY_ID}[2]"})
    steps = _steps(LINKS)
    vars_, outputs = _frontier(steps, machine)
    parts = vars_[MAP_ID]["parts"]
    assert [p["ok"] for p in parts] == [False, False, False]
    assert {p["reason"] for p in parts} == {"login_wall"}
    assert vars_[MAP_ID]["ton_kho"][0][0]["__url"] == LINKS[0]   # its own frame kept
    status, _out, error = map_items.terminal_status(
        ("succeeded", outputs, None), [s for s in steps if s["id"] == MAP_ID])
    assert (status, error) == ("failed", "Không dòng nào làm được (3/3 dòng lỗi).")


def test_read_failure_reads_records_and_frame_envelopes_only():
    rec = [{"__read_status": "failed", "__read_reason": "post_not_in_page"}]
    assert map_step.read_failure({"t": rec}) == "post_not_in_page"
    assert map_step.read_failure({"t": {"__kind__": "x", "columns": [], "records": rec}}) \
        == "post_not_in_page"
    assert map_step.read_failure({"t": [{"__read_status": "partial"}]}) is None
    assert map_step.read_failure({"t": {"__kind__": "agentos.table_ref/v1"}}) is None
    assert map_step.read_failure(None) is None


# ── 5. only some rows (the retry's subset) ────────────────────────────────────

def _only(seeded, wanted) -> None:
    store = seeded["store"]
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET inputs_json = ? WHERE run_id = ?",
                    (store._json({INPUT: KEY, map_items.ONLY_ROWS_INPUT: wanted}),
                     "run_links_1"))


def test_only_the_listed_rows_are_dispatched(seeded):
    _only(seeded, {MAP_ID: ["r3"]})
    steps = _expand(seeded)["steps"]
    devices = _map_jobs(steps)
    assert [d["inputs"]["map_item"]["row_key"] for d in devices] == ["r3"]
    assert [d["inputs"]["dynamic_params"]["url"] for d in devices] == [LINKS[1]]
    merge = next(s for s in steps if s["id"] == MERGE_ID)
    assert merge["config"]["skill_spec"]["operations"][0]["params"]["expected_parts"] == 1


@pytest.mark.parametrize("wanted, code", [
    ({MAP_ID: ["r9"]}, "map_only_rows_unknown"),
    ({MAP_ID: "r3"}, "map_only_rows_invalid"),
    (["r3"], "map_only_rows_invalid"),
    ({MAP_ID: []}, "map_rows_empty"),
])
def test_a_bad_row_list_fails_the_run_by_name(seeded, wanted, code):
    _only(seeded, wanted)
    with pytest.raises(ApplicationError) as caught:
        _expand(seeded)
    assert caught.value.details[0] == code


def test_a_list_for_another_map_leaves_this_one_whole(seeded):
    _only(seeded, {"another_map": ["r2"]})
    assert len(_devices([s["id"] for s in _expand(seeded)["steps"]])) == 3


def test_input_rows_is_the_only_reader_of_the_subset():
    """``only_rows`` keeps file order whatever order the list names."""
    rows = _rows(LINKS)
    got = map_items.only_rows(rows, {map_items.ONLY_ROWS_INPUT: {MAP_ID: ["r4", "r2"]}}, MAP_ID)
    assert [r["row_key"] for r in got] == ["r2", "r4"]
    assert map_items.only_rows(rows, {}, MAP_ID) is rows
    assert store_mod.input_rows.__doc__ and "only_rows" in store_mod.input_rows.__doc__


# ── 6. the run-end card ───────────────────────────────────────────────────────

def test_the_recovery_card_names_the_pause_and_offers_the_retry_chip(monkeypatch):
    from services.runtime.intent import sheet_run_end

    monkeypatch.delenv("AGENTOS_MAP_BREAKER_CONSECUTIVE", raising=False)
    rows = [{"__row_key": "r2", "__read_status": "ok"},
            {"__row_key": "r3", "__read_status": "failed", "__read_reason": "login_wall"},
            {"__row_key": "r4", "__read_status": "failed",
             "__read_reason": "paused_after_failures"}]
    card = sheet_run_end.recovery_card(
        run_id="run_0123456789abcdef", phase="partially_failed",
        summary={"ok": 1, "partial": 0, "failed": 2, "total": 3}, rows=rows)
    assert card["title"] == ("Em tạm dừng sau 3 dòng lỗi liên tiếp — trang có thể đang chặn "
                             "hoặc cần đăng nhập")
    assert card["actions"][0] == {"id": "sheet_read:retry:run_0123456789abcdef",
                                  "label": "Thử lại các dòng lỗi", "kind": "retry_failed"}
    assert [a["kind"] for a in card["actions"]] == ["retry_failed", "dismiss"]
    clean = sheet_run_end.recovery_card(
        run_id="run_1", phase="failed", summary={"ok": 0, "partial": 0, "failed": 0,
                                                 "total": 0}, rows=[])
    assert [a["kind"] for a in clean["actions"]] == ["dismiss"]   # nothing to retry


def test_the_retry_label_round_trips_and_is_never_a_proposal():
    from services.runtime.intent import labels, sheet_page_read

    label = sheet_page_read.retry_label("run_0123456789abcdef")
    assert labels.kind_of(label) == "sheet_page_read"
    assert sheet_page_read.retry_run_of(label) == "run_0123456789abcdef"
    assert sheet_page_read.retry_run_of("sheet_read:prp_0123456789abcdef") is None
    assert sheet_page_read.retry_run_of(None) is None
    with pytest.raises(Exception):
        sheet_page_read.retry_label("bad id!")
