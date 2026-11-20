"""Pack ``ams-log-trace`` — the workflow golden, scored OFFLINE (spec ams-log-trace-worker
T-3 / R-12; R-8 gate format).

The shared fake engine (``_golden_fake_engine``) EXECUTES the finished pack: published library
definitions, the compiled MCP steps on the real ``ict-log-read`` mock contract, the pack's own
tables and the real interpreter. Pinned (red when the property is broken):
  * both golden files load, name this pack/workflow, are synthetic and only search phrases
    the mock answers (a phrase the fixture does not know would silently read "no hits");
  * every conclusion the pack can produce is a case, and the shipped ``shadow`` mode is pinned
    on every case (no approval, zero Jira write);
  * the golden passes every R-8 gate (decision 1.0, evidence 1.0, 0 unapproved write, 0 PII);
    the deliberately broken file exits non-zero;
  * evidence ``no_tools`` (a stop before any tool) is backed only by a run with NO call;
  * R-8/R-15 (#1850): an expected event inside the 600 s window matches, outside it is
    "expected but not in the log" + "log only" (⇒ claim_contradicted);
  * R-14 (#1851): after every source expired the run reuses the timeline an EARLIER case
    saved (no log call, the reply names that run), and with no earlier run it stays
    log_expired (nothing fabricated);
  * #1852: a deployment tier with no registry row concludes env_unknown, with no call
    (its own golden file, compiled for an unrecognised AGENTOS_ENVIRONMENT);
  * #1875 (B 06/11 "chỉ log quan trọng"): views-only ⇒ zero main action + ONE view summary;
    mixed ⇒ only change / key_read rows listed (the read-only POST check-bill, a catalog view
    still flagged is_user_action, is not) — red when s07a goes back to is_user_action.
  * #1878 (real CI run on an online order): Redis cache records (kind REDIS, SET / GET) are
    never "thao tác chưa định danh" — counted as non-HTTP records by the DATA table
    log_record_kinds; POST /order/search + GET /order-online are catalog views; an expected
    event whose step is in the log only on a line WITHOUT an employee code concludes
    employee_unverifiable, never claim_contradicted.
  * #1883 (real CI runs of 06/11): a failed request (kind InternalException) is visible with
    errors > 0, never a system row; an expected step with NO log line concludes
    expected_not_in_log; another employee on the step stays claim_contradicted; 38 repeated
    payment-gateway reads with method/status are one view summary, not rows.
  * #1915 / #1880 / #1881: golden cases dotnet_timestamps_*, system_outcomes_*, repeats_* pin the
    whole reply; the rules are in test_ams_log_trace_support_view.
The real run on EKS (through the ingress) is the pre-MR gate, not this file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import GoldenError, load_golden
from services.runtime.ai.eval.workflow_golden_score import score_case
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-log-read.json"
PACK_FILE = "ams-log-trace.json"
WF, TENANT = "wf_ams_log_trace", "fptshop"
ANCHOR = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
CONCLUSION = "outputs.s06_conclusion.decisions.0.check_id"
#: every conclusion s06 can produce on the CI deployment (no_log_coverage needs a tenant
#: without a registry row — pinned by the rule tests in test_ams_log_trace_pack.py;
#: env_unknown needs another deployment — ENV_UNKNOWN golden below; claim_contradicted needs a
#: log source of the same identity type as the order data — SAME_ID_TYPE golden below, #1923)
CONCLUSIONS = {"action_found", "no_action_in_log", "log_expired", "missing_anchor",
               "employee_unverifiable", "expected_not_in_log", "log_incomplete"}
ENV_UNKNOWN = f"{WF}_env_unknown"
SAME_ID_TYPE = f"{WF}_same_id_type"
SAVED_CASE = "saved_evidence_reused_after_log_expired"


def _cases(name: str) -> list[dict]:
    return load_golden(GOLDEN / f"{name}.jsonl").cases


def _role_tools() -> set[str]:
    """The ict-log-read tools the log-trace role definitions read (their allowed_targets) — a
    one-tool source of another use case (ams-inc-12-1-aegis searchPisPartnerCallLogs) is not one."""
    from services.runtime.workforce_seed import load_pack

    return {t["tool"] for e in load_pack("library-log-center")["skills"]
            for op in e["spec"]["operations"] for t in op["params"].get("allowed_targets") or []
            if t["server"] == "ict-log-read"}


def _mock_phrases() -> set[str]:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    # the search tools answer every phrase; an error tool (#1879) answers only phrases with a failure
    per_tool = [set(t["fixture_overrides"]) for t in fx["tools"]
                if "Error" not in t["name"] and t["name"] in _role_tools()]
    # the read server answers per role (search / profile / views); '|'-keys are narrower picks
    return set.intersection(*per_tool)


def test_the_pack_names_the_golden_and_both_files_load():
    wf = next(w for w in load_pack_file(PACK_FILE)["workflows"] if w["id"] == WF)
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken", ENV_UNKNOWN):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF
        assert golden.config["pack_id"] == "ams-log-trace"
        assert golden.config["synthetic"] is True
        assert golden.thresholds["decision_strict_min"] == 1.0
        # R-7 (ams-log-trace-multi-chain): the error tools are on ict-log-errors
        # #2083: ict-order-read is NOT declared — it carries the runner's own token (aegis +
        # user), so the pack_goldens lane would skip the whole golden without an SSO persona;
        # offline the fake engine answers it from its fixture, on CI the hub's refusal is the
        # degrade path the workflow reports (test_ams_log_trace_oms_steps)
        assert set(golden.config["mock_servers"]) == {"ict-log-read", "ict-log-errors",
                                                      "jira-write"}
    assert len(_cases(WF)) >= 6 and len(_cases(f"{WF}_broken")) == 1
    assert len(_cases(ENV_UNKNOWN)) == 1


@pytest.mark.parametrize("name", [WF, f"{WF}_broken", ENV_UNKNOWN])
def test_cases_search_only_phrases_the_mock_answers(name):
    known = _mock_phrases()
    for case in _cases(name):
        inputs = case["trigger"]["inputs"]
        phrase = inputs.get("order_code") or inputs.get("payment_trans_code") or ""
        if ANCHOR.match(phrase):
            assert phrase in known, (case["id"], phrase)


def test_every_conclusion_and_shadow_on_every_case():
    cases = _cases(WF)
    assert {c["expect"]["decisions"][CONCLUSION] for c in cases} == CONCLUSIONS
    kinds = {c["kind"] for c in cases}
    assert {"error_and_unknown", "log_expired", "missing_anchor", "no_action_in_log",
            "use_saved", "claim_contradicted", "only_views", "importance_filter",
            "employee_unverifiable"} <= kinds
    for case in cases:
        d = case["expect"]["decisions"]
        assert d["calls.jira-write.jira_add_comment"] == 0 and d["writes"] == 0, case["id"]
        assert d["steps.s08b_jira_add_comment.status"] == "skipped", case["id"]
    flagged = next(c for c in cases if c["kind"] == "error_and_unknown")["expect"]["decisions"]
    assert flagged["outputs.s06_conclusion.decisions.0.errors"] == 1
    assert flagged["outputs.s06_conclusion.decisions.0.unidentified"] == 1


def _run(tmp_path: Path, name: str, deploy_env: str = "ci") -> tuple[int, dict]:
    code, scores, _ = _run_engine(tmp_path, GOLDEN / f"{name}.jsonl", deploy_env)
    return code, scores


def _run_engine(tmp_path: Path, golden: Path, deploy_env: str = "ci"):
    workflows = compile_workflows(load_pack_file(PACK_FILE), TENANT, deploy_env=deploy_env)
    return run_golden(golden, tmp_path, workflows, tenant=TENANT)


def _records(value):
    return value.get("records") if isinstance(value, dict) else value


def _reply(run: dict) -> str:
    return _records(run["outputs"]["s07_reply"]["rows_derived"])[0]["reply"]


def test_the_golden_passes_every_r8_gate(tmp_path):
    code, scores = _run(tmp_path, WF)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores = _run(tmp_path, f"{WF}_broken")
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def test_saved_evidence_reply_names_the_earlier_run(tmp_path):
    """R-14: the reusing run calls no log tool, shows the saved timeline (s04s), cites the
    run it came from — a run that searched the LIVE log (s04c succeeded), never a reuse."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    runs = list(engine.runs.values())
    reuse = next(r for r in runs if _records(r["outputs"]["s01b_scope"]["decisions"])[0][
        "check_id"] == "use_saved")
    saved_from = _records(reuse["outputs"]["s04s_saved_timeline"]["rows_derived"])[0][
        "_saved_run_id"]
    origin = engine.runs[saved_from]
    assert origin["status"] == "succeeded" and "s04c_timeline" in origin["outputs"]
    assert "s04c_timeline" not in reuse["outputs"]  # the reuse is never itself re-reused
    reply = _reply(reuse)
    assert f"Dùng nhật ký đã lưu của lượt chạy {saved_from} (kết thúc " in reply
    assert origin["finished_at"] in reply and "mock-log-0001" in reply


def test_the_reuse_case_runs_after_a_case_that_saves_its_timeline():
    """The reuse case depends on run HISTORY (offline: earlier cases; on EKS: the real one,
    ``workflow_golden_run`` runs cases sequentially in file order). Pin the dependency so a
    reorder / a removed source case fails here, not as a mysterious log_expired on EKS."""
    cases = _cases(WF)
    ids = [c["id"] for c in cases]
    reuse = cases[ids.index(SAVED_CASE)]
    anchor = reuse["trigger"]["inputs"]["order_code"]
    sources = [c for c in cases[:ids.index(SAVED_CASE)]
               if c["trigger"]["inputs"].get("order_code") == anchor
               and c["expect"]["decisions"][CONCLUSION] in {"action_found", "claim_contradicted"}]
    assert sources, f"{SAVED_CASE} needs an EARLIER case of {anchor} that searched the log"


def test_only_views_concludes_no_action_and_lists_none(tmp_path):
    """#1873: every inbound line is a catalog view ⇒ no_action_in_log, the reply says only
    views were there and lists no action (it used to say "Tìm thấy thao tác" with none)."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    views = [r for r in engine.runs.values() if "s07_reply" in r["outputs"]
             and _reply(r).startswith(("Truy vết thao tác cho mốc 00000TEST00000006 ",
                                       "Truy vết thao tác cho mốc 00000TEST00000007 "))]
    assert len(views) == 2
    for run in views:
        decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
        assert (decision["check_id"], decision["main_rows"]) == ("no_action_in_log", 0)
        reply = _reply(run)
        assert "chỉ có lượt xem/tra cứu" in reply and "Tìm thấy thao tác" not in reply
        assert "Giờ Việt Nam, theo thứ tự thời gian" not in reply


def test_without_an_earlier_run_an_expired_window_stays_log_expired(tmp_path):
    """Nothing is fabricated: the reuse case ALONE (no earlier run of the anchor) is
    log_expired with no saved rows — the reuse needs real history."""
    lines = (GOLDEN / f"{WF}.jsonl").read_text(encoding="utf-8").splitlines()
    alone = tmp_path / "alone.jsonl"
    alone.write_text("\n".join([lines[0]] + [ln for ln in lines[1:]
                                             if json.loads(ln)["id"] == SAVED_CASE]) + "\n",
                     encoding="utf-8")
    code, _, engine = _run_engine(tmp_path / "out", alone)
    assert code == 1  # its golden expectation (use_saved) is NOT met
    (run,) = engine.runs.values()
    decision = _records(run["outputs"]["s01b_scope"]["decisions"])[0]
    assert (decision["check_id"], decision["saved_rows"]) == ("log_expired", 0)


def test_an_unknown_deployment_concludes_env_unknown_without_a_call(tmp_path):
    code, scores = _run(tmp_path, ENV_UNKNOWN, deploy_env="producton")
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0


def _record(calls: dict[str, int]) -> dict:
    return {"run": {"status": "succeeded", "outputs": {"s": {"x": 1}}},
            "mock": {"final": {"m": {"calls": calls}}}}


def test_no_tools_evidence_is_backed_only_by_a_run_without_calls():
    case = {"id": "c", "kind": "k", "expect": {"decisions": {"outputs.s.x": 1},
                                               "evidence": [{"conclusion": "outputs.s",
                                                             "no_tools": True}]}}
    assert score_case(case, _record({}))["evidence_ok"] == 1
    assert score_case(case, _record({"ict-log-read.searchRsaOrderLogs": 1}))["evidence_ok"] == 0


@pytest.mark.parametrize("item", [
    {"conclusion": "outputs.s"},
    {"conclusion": "outputs.s", "no_tools": False},
    {"conclusion": "outputs.s", "tools": ["a.b"], "no_tools": True},
])
def test_an_evidence_item_needs_tools_or_no_tools_never_both(tmp_path, item):
    head = {"golden_config": {"workflow_id": "w", "users": {"r": "u"},
                              "mock_servers": {"a": "http://a"}}}
    case = {"id": "c", "kind": "k", "as_user": "r", "trigger": {"type": "run", "inputs": {}},
            "expect": {"decisions": {"run.status": "x"}, "evidence": [item]}}
    path = tmp_path / "g.jsonl"
    path.write_text(json.dumps(head) + "\n" + json.dumps(case) + "\n", encoding="utf-8")
    with pytest.raises(GoldenError, match="evidence items"):
        load_golden(path)


def _reply_of(engine, anchor: str) -> tuple[dict, str]:
    run = next(r for r in engine.runs.values() if "s07_reply" in r["outputs"]
               and _reply(r).startswith(f"Truy vết thao tác cho mốc {anchor} "))
    return run, _reply(run)


def test_views_are_one_summary_and_only_important_actions_are_listed(tmp_path):
    """#1875: a view is never a line of the reply. Views-only (0007) ⇒ no action line, one
    summary with the count and who viewed; mixed (0008) ⇒ exactly continue-buying (key_read)
    and cancel (change), the 3 views — incl. the read-only POST check-bill — summarised.
    wf 2.0.0 (R-15, OQ-7): GETs are grouped at the Log Center, so continue-buying (a GET the
    catalog marks key_read) is listed from its view group — one line with no log id."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    _, reply = _reply_of(engine, "00000TEST00000007")
    assert "\n- " not in reply and reply.count("lượt xem/tra cứu: ") == 1
    # wf 2.0.0 (R-15): the rsa-ecom view is a view group of its own, it no longer borrows
    # NV000777 from an rsa-v2 line of the same trace (trace lending needs a tier-A line, #1855)
    assert "lượt xem/tra cứu: 3, gồm NV000777: 2, không có mã NV: 1;" in reply
    run, reply = _reply_of(engine, "00000TEST00000008")
    lines = [ln for ln in reply.split("\n") if ln.startswith("- ")]
    assert "Tiếp tục mua / tiếp tục thanh toán đơn" in lines[0]
    assert lines[0].endswith("· lượt xem đã gom ở Log Center (không có mã dòng)")
    assert lines[1].rsplit(" · log ", 1)[1] == "mock-log-0804"
    assert "lượt xem/tra cứu: 3, gồm NV000888: 2, NV000889: 1;" in reply
    assert "mock-log-0802" not in reply and "check-bill" not in reply
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["check_id"], decision["main_rows"], decision["view_rows"]) == \
        ("action_found", 2, 3)


def test_online_order_without_employee_code_is_unverifiable_not_contradicted(tmp_path):
    """#1878: the shape of run_8aa06112e1d44416 (rsa-ecom on CI logs no employee code). Main
    actions = only "Đặt đơn hàng online"; the 3 Redis records and the 3 views (order search,
    order-online, order detail) are counted, not listed; the expected creator cannot be checked
    against a line without an employee code ⇒ employee_unverifiable. Red when s02t drops the
    log_record_kinds rule (Redis rows listed as unidentified) or when s06 goes back to
    expected_missing alone (claim_contradicted)."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000009")
    lines = [ln for ln in reply.split("\n") if ln.startswith("- ")]
    assert lines == ["- 03/11/2026 10:00:30 · Đặt đơn hàng online · chưa có mã NV · HTTP 200 · "
                     "log mock-log-0903"]
    assert "REDIS" not in "".join(lines) and "chưa định danh (" not in reply
    # wf 2.0.0 (AD-14 C): aegis drops non-HTTP records in the query, so the REDIS GET read is in
    # no view group; the REDIS SET rows of tier A are still caught by log_record_kinds
    assert "không phải lời gọi HTTP (REDIS SET): 2" in reply
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["check_id"], decision["unidentified"], decision["system_rows"],
            decision["unverifiable_expected"], decision["contradicted_expected"]) == \
        ("employee_unverifiable", 0, 2, 1, 0)


def test_a_failed_request_is_visible_and_counted(tmp_path):
    """#1883 (run_375eba3840d946b9): the InternalException line is the only record of a failed
    request. A failed change is a listed action, a failed view is named in one sentence, both
    count in ``errors``; the caller's CoreService line and the free-text kinds (one with a status
    but no method) are not errors. Red when kind:InternalException leaves log_record_kinds."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000010")
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["errors"], decision["outbound_errors"], decision["system_rows"],
            decision["other_rows"]) == (2, 1, 0, 3)
    assert "lỗi: 2)" in reply and "không phải lời gọi HTTP" not in reply
    lines = [ln for ln in reply.split("\n") if ln.startswith("- ")]
    assert lines == ["- 03/11/2026 10:01:00 · Huỷ đơn hàng · chưa có mã NV · HTTP 400 · "
                     "❌ Đơn hàng đã thu tiền, không huỷ được · log mock-log-1002"]
    assert ("Lượt xem/tra cứu bị lỗi: GET /api/v1/deposit-cancel/approval-by-order-code · "
            "HTTP 400 · log mock-log-1003 · ❌ Không tìm thấy phiếu cọc của đơn.") in reply
    assert "OrderButtonService" not in reply and "COD Enought" not in reply


def _same_id_type_engine(tmp_path: Path):
    """The shipped sources never share the order data's identity type (#1923), so the
    like-with-like branch runs on the pack with rsa_order declared as the same type: changing
    the DATA is all it takes."""
    pack = load_pack_file(PACK_FILE)
    table = next(t for t in pack["tables"] if t["name"] == "log_source_identity")
    row = next(r for r in table["rows"] if r["log_source"] == "rsa_order")
    row.update(employee_id_type="order_employee_code", employee_id_label="mã NV")
    return run_golden(GOLDEN / f"{SAME_ID_TYPE}.jsonl", tmp_path,
                      compile_workflows(pack, TENANT), tenant=TENANT)


def test_an_expected_step_without_a_log_line_is_not_a_contradiction(tmp_path):
    """#1883 (run_5fe75e34a69c47e0, run_e639c6fcf471422c): a step with no line is not evidence
    that someone else did it. Another employee's line of the SAME identity type still is, and
    the reply says what each side recorded (#1923)."""
    code, _, engine = _same_id_type_engine(tmp_path)
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000011")
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert decision["check_id"] == "expected_not_in_log"
    assert (decision["absent_expected"], decision["contradicted_expected"],
            decision["unverifiable_expected"], decision["matched"]) == (1, 0, 0, 1)
    assert "chưa đủ căn cứ kết luận mâu thuẫn" in reply and "mâu thuẫn với log" not in reply
    run, reply = _reply_of(engine, "00000TEST00000012")
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["check_id"], decision["contradicted_expected"]) == ("claim_contradicted", 1)
    assert "ghi mã NV khác" in reply and "· mã NV NV001299" in reply
    assert ("Mỗi bên ghi: Bước 4 (Huỷ đơn hàng): dữ liệu đơn ghi mã NV trên đơn NV001200; "
            "log ghi mã NV NV001299") in reply


def test_codes_of_two_identity_types_are_never_a_contradiction(tmp_path):
    """#1923 (run_e7b7977d130b4a64): the log holds the caller's token claim inside_id, the order
    holds the code sent in the request body. The very case that concludes claim_contradicted on
    the same type concludes employee_unverifiable here, and the reply says the code types differ
    and what each side recorded. Red when s05c compares without the type, or s05a is removed."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000012")
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["check_id"], decision["contradicted_expected"], decision["unverifiable_expected"],
            decision["unlike_type_expected"]) == ("employee_unverifiable", 0, 1, 1)
    assert "hai loại mã khác nhau" in reply and "mâu thuẫn với log" not in reply
    assert "Sự kiện kỳ vọng không so được vì khác loại mã: 1" in reply
    assert ("Mỗi bên ghi: Bước 4 (Huỷ đơn hàng): dữ liệu đơn ghi mã NV trên đơn NV001200; "
            "log ghi ID Inside NV001299") in reply
    assert "· ID Inside NV001299 ·" in reply and "· NV NV001299" not in reply


def test_the_same_code_of_another_identity_type_is_not_a_match(tmp_path):
    """#1923: equal digits are not the same person when the types differ. The expected event of
    the time-window case equals the log's code, and still never counts as matched."""
    workflows = compile_workflows(load_pack_file(PACK_FILE), TENANT)
    case = GOLDEN / f"{SAME_ID_TYPE}.jsonl"
    code, scores, _ = run_golden(case, tmp_path, workflows, tenant=TENANT)
    assert code != 0  # the same cases do not hold on the shipped types
    missed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert "tw_expected_event_inside_time_window" in missed


def test_repeated_payment_gateway_reads_are_one_view_summary(tmp_path):
    """Real Log Center docs: 38 of 40 payment-gateway lines are GET payment-request/{code} (a
    repeated status read). Once they carry method/status they reach the catalog and must stay
    one summary; the two backend POSTs are system, never listed or "chưa định danh"."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000013")
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["view_rows"], decision["main_rows"], decision["unidentified"]) == (38, 1, 0)
    lines = [ln for ln in reply.split("\n") if ln.startswith("- ")]
    assert lines == ["- 03/11/2026 10:00:00 · Đặt đơn hàng online · chưa có mã NV · HTTP 200 · "
                     "log mock-log-1301"]
    assert "lượt xem/tra cứu: 38, gồm không có mã NV: 38;" in reply and "bản đồ ghi là hệ thống tự ghi nhận: 2;" in reply
    assert "payment-request" not in reply and "merchant-request" not in reply


def test_a_long_reply_ends_succeeded_in_shadow_mode(tmp_path):
    """Senior review !352: over ~3950 characters the guard of s08 stopped evaluating and the run
    parked at the approval, so it never succeeded and prior_run_table could not reuse it."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000016")
    assert len(reply) > 4000 and reply.count("\n- ") == 45
    assert run["status"] == "succeeded"


def test_a_cut_log_says_so_and_a_reused_table_keeps_the_totals(tmp_path):
    """#1899: rows beyond page_size are named in the reply + conclusion, never silently gone
    (0014: 2 of 261 read), and the per-source total stays on the saved timeline: the use_saved
    case concludes log_incomplete too, with no log call."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    run, reply = _reply_of(engine, "00000TEST00000014")
    assert "Chưa đọc hết log: nguồn rsa_order còn 259 dòng chưa đọc (đã đọc 2/261)" in reply
    assert "chỉ có lượt xem" not in reply and "Không có thao tác" not in reply
    assert {r["source_total"] for r in _records(run["outputs"]["s04c_timeline"]["rows_derived"])
            } == {"261"}
    saved = [r for r in engine.runs.values() if "s04s_saved_timeline" in r["outputs"]
             and _reply(r).startswith("Truy vết thao tác cho mốc 00000TEST00000014 ")]
    assert len(saved) == 1
    decision = _records(saved[0]["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["check_id"], decision["unread_rows"]) == ("log_incomplete", 259)


def test_the_investigators_views_are_marked_and_their_change_stays(tmp_path):
    """#1899 (self-noise on CI): SR-02.1 reads the order with the requester's token, which logs
    views on that order. The employee viewing after the investigation started is the
    investigator: ALL their views are named apart, their change stays a listed action, another
    employee's view stays an ordinary one. Red when the start time stops reaching s07a."""
    code, _, engine = _run_engine(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0
    _, reply = _reply_of(engine, "00000TEST00000015")
    assert "lượt xem/tra cứu: 3, gồm NV000777: 2 (người đang tra), NV000888: 1;" in reply
    lines = [ln for ln in reply.split("\n") if ln.startswith("- ")]
    assert [ln.rsplit(" · log ", 1)[1] for ln in lines] == ["mock-log-9504"]
    assert "NV000777" in lines[0]
