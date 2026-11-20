"""Pack ``ams-log-trace`` wf 2.0.0 — multi-chain, table-driven, selective (spec
ams-log-trace-multi-chain T-2 / T-3 / T-11 / T-12), run OFFLINE on the shared fake engine with the
real mock contracts (``tools/mcp_mock/fixtures/{ict,lc,vac}-log-{read,errors}.json``).

Pinned (red when the property is broken):
  * R-5: no step id, column or expression of the workflow names a log source — sources are DATA
    (``log_index_registry``); a new registry row is read with no workflow change;
  * R-14 / R-15 (HEAVY-0001, 5 000 lines in 2 h): the window is cut in density slices, every
    write + failed line is read, the 4 962 views come back as 5 groups (two pages), nothing unread;
  * R-16 (HEAVY-TIMEOUT-0001): the merged slice times out, its halves are read ⇒ nothing lost; a
    search that always fails is bisected twice and the run says log_incomplete with the ranges;
  * R-3 / R-8 / AD-5 (OQ-1): tenant long_chau reads only lc-log-*; the shipped data has no LC
    source for CI ⇒ log_source_unavailable with no call; a missing LC key ⇒ log_source_unavailable
    naming chain + source + reason; a chain not enabled for the tenant is refused; every Log Center
    usage degrades, so readiness never asks a tenant for another chain's key;
  * R-12: the window runs from the order's creation (exact second); without it the reply says the
    window is estimated; R-17: over max_detail_rows the write lines are grouped, failed ones never;
  * R-18: the reply opens with one numbers line and lists the journal by session;
  * AD-13: the slice params are the limits table's values (op params are install-time constants).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_log_trace.jsonl"
PACK = "ams-log-trace.json"
SOURCES = ("rsa_order", "rsa_ecom", "einvoice", "payment_gateway", "lc_rsa_order", "lc_oms",
           "lc_payment_gateway", "vac_rsa_order")


def _records(value):
    return value.get("records") if isinstance(value, dict) else value


def _pack(*, ci_rows_for: tuple[str, ...] = (), **limits) -> dict:
    """The shipped pack, optionally with CI registry rows for other chains (the data change that
    turns a chain on) and other limits."""
    pack = load_pack_file(PACK)
    tables = {t["name"]: t for t in pack["tables"]}
    reg = tables["log_index_registry"]["rows"]
    reg += [{**r, "env": env} for r in list(reg) if r["tenant_chain"] in ci_rows_for
            for env in ("ci", "development")]
    tables["log_trace_limits"]["rows"][0].update(limits)
    return pack


def _run(tmp_path: Path, cases: list[dict], *, tenant: str = "fptshop", pack: dict | None = None,
         monkeypatch=None, failing: dict | None = None):
    """Run ``cases`` (each: id, inputs, optional mock modes) as a golden file on the fake engine;
    ``failing`` = {server: reason} makes every call to that server a refused call."""
    head = json.loads(GOLDEN.read_text(encoding="utf-8").splitlines()[0])
    head["golden_config"]["mock_servers"].update({
        k: f"http://mcp-mock-{k}.agentos.svc.cluster.local:8000"
        for k in ("lc-log-read", "lc-log-errors", "vac-log-read", "vac-log-errors")})
    lines = [json.dumps(head, ensure_ascii=False)]
    for case in cases:
        body = {"id": case["id"], "kind": "multi_chain", "as_user": "requester",
                "trigger": {"type": "run", "inputs": {"ticket_key": "FADS-9001", **case["inputs"]}},
                "expect": {"decisions": {"run.status": "succeeded"},
                           "evidence": [{"conclusion": "outputs.s06_conclusion.decisions",
                                         "no_tools": True}]}}
        if case.get("modes"):
            body["mock"] = {"fixtures": case["modes"]}
        lines.append(json.dumps(body, ensure_ascii=False))
    tmp_path.mkdir(parents=True, exist_ok=True)
    golden = tmp_path / "g.jsonl"
    golden.write_text("\n".join(lines) + "\n", encoding="utf-8")
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests import _golden_fake_engine as fake

    real, called = fake.GoldenMocks.run, set()

    def run(self, server, tool, arguments, **kw):  # every server a run dials (the mock resets)
        called.add(server)
        if server in (failing or {}):
            raise McpCallError(f"{server} refused", reason=failing[server])
        return real(self, server, tool, arguments, **kw)

    fake.GoldenMocks.run = run
    try:
        workflows = compile_workflows(pack or load_pack_file(PACK), tenant)
        _code, _scores, engine = run_golden(golden, tmp_path / "out", workflows, tenant=tenant)
    finally:
        fake.GoldenMocks.run = real
    engine.called = called
    return {c["id"]: r for c, r in zip(cases, engine.runs.values())}, engine


def _out(run: dict, step: str, field: str, index: int | None = 0):
    rows = _records(run["outputs"][step][field])
    return rows if index is None else rows[index]


def _reply(run: dict) -> str:
    return _out(run, "s07_reply", "rows_derived")["reply"]


HEAVY = {"order_code": "HEAVY-0001", "as_of": "2026-11-10",
         "order_created_at": "2026-11-10T08:00:00+07:00"}
HEAVY_TIMEOUT = {"order_code": "HEAVY-TIMEOUT-0001", "as_of": "2026-11-10",
                 "order_created_at": "2026-11-10T12:00:00+07:00"}


# ── R-5: sources are data ─────────────────────────────────────────────────────


def test_no_step_column_or_expression_names_a_log_source():
    """R-5: grep of the workflow definition — a source name may only be DATA in a table."""
    wf = load_pack_file(PACK)["workflows"][0]
    text = json.dumps(wf, ensure_ascii=False)
    found = sorted({s for s in SOURCES if re.search(rf"(?<![A-Za-z0-9]){s}(?![A-Za-z0-9])", text)})
    assert found == []
    services = {r["service"] for t in load_pack_file(PACK)["tables"]
                if t["name"] == "log_index_registry" for r in t["rows"]}
    assert set(SOURCES) == services


def test_a_new_registry_row_is_a_new_source_without_a_workflow_change(tmp_path):
    """R-5: one more row (a fake source reusing the rsa-ecom tools, a pair already in
    allowed_targets) and the run reads it; no step was added."""
    pack = load_pack_file(PACK)
    reg = next(t for t in pack["tables"] if t["name"] == "log_index_registry")["rows"]
    row = next(r for r in reg if r["service"] == "rsa_ecom" and r["env"] == "ci")
    reg.append({**row, "service": "demo_source"})
    steps_before = [s["id"] for s in pack["workflows"][0]["definition"]["steps"]]
    runs, _ = _run(tmp_path, [{"id": "c", "inputs": {"order_code": "00000TEST00000004",
                                                   "as_of": "2026-11-04",
                                                   "window_from": "2026-11-03",
                                                   "window_to": "2026-11-03"}}], pack=pack)
    run = runs["c"]
    assert [s["id"] for s in pack["workflows"][0]["definition"]["steps"]] == steps_before
    sources = {r["log_source"] for r in _out(run, "s04c_timeline", "rows_derived", None)}
    assert {"rsa_ecom", "demo_source"} <= sources


# ── R-14 / R-15 / R-12 / R-18 on the heavy order ─────────────────────────────


def test_a_heavy_order_reads_every_write_and_failure_and_groups_the_views(tmp_path):
    runs, engine = _run(tmp_path, [{"id": "heavy", "inputs": HEAVY}])
    run = runs["heavy"]
    assert run["status"] == "succeeded"
    scope = _out(run, "s01b_scope", "decisions")
    # R-12: from the order's creation − 5′, to the end of the ticket day + 30′, to the second
    assert (scope["win_from_arg"], scope["win_to_arg"]) == ("2026-11-10T07:55:00+07:00",
                                                            "2026-11-11T00:29:59+07:00")
    slices = _out(run, "s02s_slices", "slices", None)
    assert 1 < len(slices) <= 40  # R-14: cut by density, never one call for the whole window
    assert all(s["expected"] <= 300 or s["dense"] for s in slices)
    timeline = _out(run, "s04c_timeline", "rows_derived", None)
    detail = {r["id"] for r in timeline if r["id"]}
    assert len(detail) == 32  # every write + failed line, once (slices may repeat a line)
    groups = [r for r in timeline if not r["id"]]
    assert len(groups) == 5 and sum(r["group_count"] for r in groups) == 4962  # 2 pages (R-15)
    decision = _out(run, "s06_conclusion", "decisions")
    # OQ-7: continue-buying is a key_read GET ⇒ listed from its group (×1900), not a view
    assert decision["unread_rows"] == 0 and decision["view_rows"] == 4962 - 1900
    reply = _reply(run)
    assert reply.split("\n", 1)[0].endswith(
        "— số liệu: 5000 dòng log, 32 thao tác ghi, 2 lỗi, 3062 lượt xem đã gom:")  # R-18
    assert "Tiếp tục mua / tiếp tục thanh toán đơn ×1900" in reply
    assert "\nPhiên 1 · " in reply  # the journal by session (AD-17)
    # through the bound steps; + the OMS order read of an FPTShop order (#2083, SR-23.1)
    assert engine.called == {"ict-log-read", "ict-log-errors", "ict-order-read"}


def test_over_max_detail_rows_writes_are_grouped_failures_never(tmp_path):
    """R-17 / AD-16: a limit of 10 detail rows ⇒ the 30 successful writes are grouped by
    (action, employee, HTTP) with first/last time; the two HTTP 500 lines stay one line each."""
    runs, _ = _run(tmp_path, [{"id": "heavy", "inputs": HEAVY}], pack=_pack(max_detail_rows=10))
    run = runs["heavy"]
    grouped = _records(run["outputs"]["s04g_grouped"]["summary"])
    failed = [r for r in grouped if str(r["grp_status"]) == "500"]
    assert len(failed) == 2 and all(r["group_count"] == 1 for r in failed)
    writes = [r for r in grouped if r["keep_key"] == ""]
    assert writes and sum(r["group_count"] for r in writes) == 30
    assert "các dòng ghi cùng thao tác, cùng mã NV, cùng HTTP được gom" in _reply(run)
    assert len(_out(run, "s04c_timeline", "rows_derived", None)) > len(grouped)  # table: full


# ── R-16: no partial result is taken as complete ─────────────────────────────


def test_a_timed_out_slice_is_bisected_and_read(tmp_path):
    runs, _ = _run(tmp_path, [{"id": "t", "inputs": HEAVY_TIMEOUT}])
    run = runs["t"]
    first = run["outputs"]["s02_search"]
    assert first["count"] == 1 and first["items"][0]["tool_error"]  # 05:00–05:10 timed out
    halves = run["outputs"]["s02y1_search"]
    assert halves["count"] == 2 and all("tool_error" not in i for i in halves["items"])
    assert _out(run, "s02f_found", "rows_derived")["final_failed"] == []
    assert {r["id"] for r in _out(run, "s04c_timeline", "rows_derived", None) if r["id"]} == {
        f"mock-log-ht000{i}" for i in range(1, 8)}
    decision = _out(run, "s06_conclusion", "decisions")
    assert (decision["check_id"], decision["unread_rows"]) == ("action_found", 0)


def test_a_slice_that_keeps_failing_concludes_log_incomplete_with_its_ranges(tmp_path):
    modes = {"ict-log-read": {"ict-log-read.searchRsaOrderLogs": "__timeout__"}}
    runs, _ = _run(tmp_path, [{"id": "t", "inputs": HEAVY_TIMEOUT, "modes": modes}])
    run = runs["t"]
    assert run["outputs"]["s02y2_search"]["count"] == 4  # two fixed bisect rounds (AD-15)
    found = _out(run, "s02f_found", "rows_derived")
    assert found["unread_slices"] == 4
    decision = _out(run, "s06_conclusion", "decisions")
    assert decision["check_id"] == "log_incomplete"
    reply = _reply(run)
    assert "Log Center vẫn lỗi sau khi chia đôi lát, chưa đọc được: nguồn rsa_order " \
           "10/11/2026 12:00:00 → 12:02:30" in reply
    assert "Không có thao tác" not in reply


# ── chains: R-3 / R-8 / AD-5 / OQ-1 ──────────────────────────────────────────

LC = {"order_code": "LC-TEST-0001", "as_of": "2026-11-11", "window_from": "2026-11-11",
      "window_to": "2026-11-11"}


def test_long_chau_reads_only_its_own_log_center(tmp_path):
    runs, engine = _run(tmp_path, [{"id": "lc", "inputs": LC}], tenant="long_chau",
                        pack=_pack(ci_rows_for=("long_chau",)))
    run = runs["lc"]
    assert run["status"] == "succeeded"
    called = engine.called
    assert called <= {"lc-log-read", "lc-log-errors"} and "lc-log-read" in called
    sources = {r["log_source"] for r in _out(run, "s04c_timeline", "rows_derived", None)}
    assert sources == {"lc_rsa_order", "lc_oms", "lc_payment_gateway"}
    assert _out(run, "s06_conclusion", "decisions")["errors"] == 3  # PUT cancel 500 per source


def test_the_shipped_data_has_no_long_chau_source_for_ci_and_says_so(tmp_path):
    """OQ-5 / R-8: no LC row for the CI tier ⇒ log_source_unavailable, no call, never 'no log'."""
    runs, engine = _run(tmp_path, [{"id": "lc", "inputs": LC}], tenant="long_chau")
    run = runs["lc"]
    assert _out(run, "s01b_scope", "decisions")["check_id"] == "no_source"
    assert _out(run, "s06_conclusion", "decisions")["check_id"] == "log_source_unavailable"
    assert "(chuỗi long_chau)" in _reply(run)
    assert engine.called == set()


def test_a_missing_key_names_the_chain_the_source_and_the_reason(tmp_path, monkeypatch):
    runs, _ = _run(tmp_path, [{"id": "lc", "inputs": LC}], tenant="long_chau",
                   pack=_pack(ci_rows_for=("long_chau",)), monkeypatch=monkeypatch,
                   failing={"lc-log-read": "auth"})
    run = runs["lc"]
    assert run["status"] == "degraded"  # every read degraded, the run still ends (R-8)
    decision = _out(run, "s06_conclusion", "decisions")
    assert decision["check_id"] == "log_source_unavailable"
    reply = _reply(run)
    assert ("chuỗi long_chau, nguồn lc_oms: thiếu hoặc sai khoá Log Center của chuỗi") in reply


def test_vaccine_runs_in_long_chau_and_is_refused_in_fptshop(tmp_path):
    vac = {**LC, "order_code": "VAC-TEST-0001", "log_chain": "vaccine"}
    runs, engine = _run(tmp_path, [{"id": "vac", "inputs": vac}], tenant="long_chau",
                        pack=_pack(ci_rows_for=("vaccine",)))
    called = engine.called
    assert called <= {"vac-log-read", "vac-log-errors"} and "vac-log-read" in called
    assert {r["log_source"] for r in _out(runs["vac"], "s04c_timeline", "rows_derived", None)} \
        == {"vac_rsa_order"}
    runs, engine = _run(tmp_path / "f", [{"id": "vac", "inputs": vac}], tenant="fptshop",
                        pack=_pack(ci_rows_for=("vaccine",)))
    assert _out(runs["vac"], "s01b_scope", "decisions")["check_id"] == "chain_off"
    assert _out(runs["vac"], "s06_conclusion", "decisions")["check_id"] == \
        "log_source_unavailable"
    assert engine.called == set()


def test_every_log_center_usage_degrades_so_no_tenant_needs_another_chains_key():
    """AD-5: a usage that degrades does not block publish or a run on a missing owner key
    (tools/mcp_soft_read, mcp_credentials_resolve.missing_credentials); fptshop is never asked
    for an LC key. A missing key at run time ⇒ that source is unavailable (test above)."""
    from services.runtime.tools.mcp_soft_read import degrades

    for tenant in ("fptshop", "long_chau"):
        (compiled,) = compile_workflows(load_pack_file(PACK), tenant).values()
        logs = [s for s in compiled.definition["steps"] if s.get("activity") == "mcp_call"
                and "-log-" in json.dumps(s["inputs"].get("allowed_targets"))]
        assert len(logs) == 7, [s["id"] for s in logs]
        assert all(degrades(s["inputs"]) for s in logs), tenant


# ── R-12 + AD-13 as data ─────────────────────────────────────────────────────


def test_without_order_creation_the_window_is_estimated_and_said_so():
    from services.tests.test_ams_log_trace_pack import _scope

    got = _scope("00000TEST00000001", "2026-11-04", "", "")
    assert got["window_mode"] == "estimate" and "khoảng tra ước lượng" in got["window_note"]
    assert _scope("00000TEST00000001", "2026-11-04", "2026-11-03", "2026-11-03")[
        "window_note"] == ""


def test_the_slice_params_are_the_limits_table_values():
    pack = load_pack_file(PACK)
    limits = next(t for t in pack["tables"] if t["name"] == "log_trace_limits")["rows"][0]
    steps = {s["id"]: s for s in pack["workflows"][0]["definition"]["steps"]}
    params = steps["s02s_slices"]["params"]
    assert (params["target"], params["max_slices"]) == (limits["slice_target_hits"],
                                                        limits["max_slices"])
    assert params["interval_seconds"] == 300 and steps["s02p_profile"]["params"][
        "interval"] == "5m"  # one cell = one profile bucket
    assert copy.deepcopy(params["partition_by"]) == ["source"]
