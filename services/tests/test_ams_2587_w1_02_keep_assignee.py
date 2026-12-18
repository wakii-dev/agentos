"""#2587 (spec ams-w1-02-keep-assignee, Owner 2026-11-30): W1-02 1.54.0 keeps any existing
Assignee on the ``uc_unassigned`` lane (including ``no_conclusion`` #2517, OQ-1 option 2), on both
``0. OPEN`` and ``8. Re-Open`` (including prior Dev, OQ-3, and inactive users, OQ-2).

Offline, no DB, no Jira write: tests the real ``derive_column.execute``, ``frame_to_inline``,
``executor._resolve_value`` / ``_lookup``, ``workflow_resolve._lookup``, ``approval_step_policy``,
``mcp_gate``, ``pack_lint``, and the shared fake engine all the way to the exact ``jira_update_issue``
and ``jira_add_comment`` payloads (plus red-when-reverted mutation checks).
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.approval_step_policy import step_fingerprint
from services.runtime.executor import _lookup as dev_lookup
from services.runtime.executor import _resolve_value
from services.runtime.operations.base import OpContext
from services.runtime.operations.derive_column import execute as derive_execute
from services.runtime.perf.table_transport import frame_to_inline
from services.runtime.specs.expr_engine import (
    MAX_EXPRESSION_LENGTH,
    ExprEngine,
    check_expr,
)
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_egress_bindings import egress_candidates
from services.runtime.workflow_resolve import _lookup as temporal_lookup
from services.tests import _golden_fake_engine as fe
from services.tests import test_s1_w1_02_pic_evidence as engine
from services.tests import test_s1_w1_pack as w1_base

ROOT = Path(__file__).resolve().parents[2]
PACK_PATH = engine.PACK_PATH
OVERLAY_PATH = PACK_PATH.parent / "authoring" / PACK_PATH.name
GOLDEN_PATH = engine.GOLDEN / "wf_ams_w1_02.jsonl"

DEFAULT_LINE = "Chưa kiểm được, AMS xử lý tay: lượt kiểm tra tự động chưa ra kết luận cho ticket này."
NOTE_ASSIGN = "\n\nKết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên trạng thái ticket."
NOTE_KEEP = "\n\nKết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại và trạng thái ticket."
NOTE_KEEP_MON = "\n\nKết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại (AMS Monitor) và trạng thái ticket."
NOTE_MON_CHANGED = "\n\nKết luận không cần chuyển đội dự án: Monitor đã đổi lúc chờ duyệt nên giữ nguyên Assignee và trạng thái."
NOTE_BAD_PAYLOAD = "\n\nKết luận không cần chuyển đội dự án: dữ liệu đọc lại chưa rõ nên giữ nguyên Assignee và trạng thái."



def _no_jira_note(comment: str) -> bool:
    """#2774 (TADS-68366): the Jira comment carries no «Kết luận không cần chuyển đội dự án» note."""
    return bool(comment) and "Kết luận không cần chuyển đội dự án" not in comment


CASE_UC = "uc_unassigned_ams_monitor_takes_conclusion_lane"
CASE_NC = "no_conclusion_monitor_lane_2517"
CASE_PL = "conclusion_run_uses_auto_approvable_card"
NEW_GOLDENS_2587 = (
    "uc_unassigned_open_existing_assignee_kept_2587",
    "uc_unassigned_reopen_existing_assignee_kept_2587",
    "uc_unassigned_already_monitor_idempotent_2587",
    "no_conclusion_open_existing_assignee_kept_2587",
    "no_conclusion_reopen_dev_old_kept_2587",
)
EXPECTED_FINGERPRINTS = {
    "s05_approval": "1b66652bb916fa5a4acbf32d00e2ebb13c3b2a33be5051efe01870e1af2c06f6",  # #3047: pl / epic show_when
    "s05h_chat_approval": "69f6a303e84b98daff4bacbfe07eb5ba2237deabb45d2368dc92cf1e8b27b239",
    "s05t_confirm_approval": "7c319a52c9eac315a26c6f0d6e0a2e6201150ae7eac15aaffd46b95f9447d456",
    "s05a_assign_approval": "9269b2610e308f2f2113b9926ab966034c3248e0d6e9fe2fca4f3766d199a6c8",
    "s05c_conclusion_approval": "9ba1d418015bea9056ca9cc4bf695bd91ab514d5484313522f87f7f545f96fcd",  # #3047: guard not final_assign_manual
    "s05cm_conclusion_manual_approval": "a03f1f653fd8b0f827510bcfb888dc0d0794f50d8164a8d93c059a543f02395d",  # #3047  # #2704: summary + proof_note, on_reject + ask
}


def _pack() -> dict:
    return json.loads(PACK_PATH.read_text("utf-8"))


def _w1_02(pack: dict | None = None) -> dict:
    p = pack or _pack()
    return next(w for w in p["workflows"] if w["id"] == "wf_ams_w1_02")


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _w1_02(pack)["definition"]["steps"]}


def _golden_cases() -> tuple[str, list[dict]]:
    lines = GOLDEN_PATH.read_text("utf-8").splitlines()
    return lines[0], [json.loads(ln) for ln in lines[1:]]


@pytest.fixture(scope="module")
def definitions():
    return fe.compile_workflows(_pack(), engine.TENANT)


def _run_sequence(
    defs: dict,
    tmp_path: Path,
    monkeypatch,
    case_id: str,
    *,
    get_issue_seq: list[dict | Exception] | None = None,
    inputs: dict | None = None,
    expect_strict: bool = False,
    approval_step: str | None = None,
) -> tuple[list[tuple[str, dict]], dict, int]:
    """Run one W1-02 golden case on the shared fake engine, optionally scripting sequential
    ``jira_get_issue`` answers (call 1 = ``s02a``, call 2 = ``s05cx``) and returning
    ``(jira_writes, last_run_outputs, exit_code)``."""
    header, cases = _golden_cases()
    case = copy.deepcopy(next(c for c in cases if c["id"] == case_id))
    if inputs:
        merged = {**case["trigger"]["inputs"], **inputs}
        case["trigger"]["inputs"] = {k: v for k, v in merged.items() if v is not None}
    if approval_step:
        case["approvals"][0]["step_id"] = approval_step
    if not expect_strict:
        case["expect"]["decisions"] = {"human_approvals": 1}

    tmp_path.mkdir(parents=True, exist_ok=True)
    gpath = tmp_path / f"{case_id}.jsonl"
    gpath.write_text(header + "\n" + json.dumps(case, ensure_ascii=False) + "\n", "utf-8")

    writes: list[tuple[str, dict]] = []
    call_idx = {"n": 0}
    real_run = fe.GoldenMocks.run

    def wrapped_run(self, server, tool, arguments, **kw):
        if tool == "jira_get_issue" and get_issue_seq is not None:
            i = call_idx["n"]
            call_idx["n"] += 1
            ans = get_issue_seq[min(i, len(get_issue_seq) - 1)]
            if isinstance(ans, Exception):
                raise ans
            real_run(self, server, tool, arguments, **kw)  # record tool call for evidence gate
            return copy.deepcopy(ans)
        if tool in engine.W1_02_WRITES:
            writes.append((tool, copy.deepcopy(arguments)))
        return real_run(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", wrapped_run)
    rc, scores, _ = fe.run_golden(
        gpath, tmp_path / f"{case_id}_out", defs, tenant=engine.TENANT, model=w1_base._model,
    )
    return writes, scores["cases"][0], rc


def _base_issue(case_id: str = CASE_UC) -> dict:
    _, cases = _golden_cases()
    case = next(c for c in cases if c["id"] == case_id)
    return copy.deepcopy(case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"])


# ── Group 1–3: Empty (null & Aegis omitted) vs Existing (OPEN, Re-Open, already Monitor) ──


@pytest.mark.parametrize("case_id", NEW_GOLDENS_2587)
def test_new_2587_goldens_pass_strictly(definitions, tmp_path, case_id):
    header, cases = _golden_cases()
    case = next(c for c in cases if c["id"] == case_id)
    tmp_path.mkdir(parents=True, exist_ok=True)
    gpath = tmp_path / f"{case_id}.jsonl"
    gpath.write_text(header + "\n" + json.dumps(case, ensure_ascii=False) + "\n", "utf-8")
    rc, scores = engine._score(definitions, gpath, tmp_path / f"{case_id}_out")
    assert rc == 0, scores["cases"]


@pytest.mark.parametrize("omit_keys", [False, True], ids=["explicit_null", "aegis_gjson_omitted"])
@pytest.mark.parametrize("case_id", [CASE_UC, CASE_NC], ids=["uc_unassigned", "no_conclusion"])
def test_empty_assignee_assigns_monitor_for_both_null_and_aegis_omitted(
    definitions, tmp_path, monkeypatch, case_id, omit_keys,
):
    issue = _base_issue(case_id)
    if omit_keys:
        issue.pop("assignee", None)
        issue.pop("assignee_name", None)
    else:
        issue["assignee"] = None
        issue.pop("assignee_name", None)
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, case_id, get_issue_seq=[issue])
    assert rc == 0
    assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue"]
    assert engine._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "70480"}
    if case_id == CASE_NC:
        assert engine._comment(writes) == DEFAULT_LINE
    else:
        assert _no_jira_note(engine._comment(writes))  # #2774: NOTE_ASSIGN stays on AgentOS, not on Jira


@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open"])
@pytest.mark.parametrize("case_id", [CASE_UC, CASE_NC], ids=["uc_unassigned", "no_conclusion"])
def test_existing_assignee_kept_on_open_and_reopen_for_uc_and_no_conclusion(
    definitions, tmp_path, monkeypatch, status, case_id,
):
    issue = {**_base_issue(case_id), "status": status, "assignee": "Dev Old", "assignee_name": "dev_old"}
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, case_id, get_issue_seq=[issue])
    assert rc == 0
    if case_id == CASE_NC:
        assert [t for t, _ in writes] == ["jira_add_comment"]  # 0 empty PUT
        assert engine._comment(writes) == DEFAULT_LINE
    else:
        assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue"]
        assert "assignee" not in engine._sent(writes, "jira_update_issue")["fields"]
        assert _no_jira_note(engine._comment(writes))  # #2774: NOTE_KEEP stays on AgentOS, not on Jira
        assert "giao AMS (Monitor) theo dõi" not in engine._comment(writes)


# ── Group 4, 6, 8, 11: Post-approval re-read (mid-wait assignee / monitor / status change) ──


@pytest.mark.parametrize("case_id", [CASE_UC, CASE_NC], ids=["uc_unassigned", "no_conclusion"])
def test_mid_wait_assignee_assigned_drops_assignee_and_preserves_comment_rules(
    definitions, tmp_path, monkeypatch, case_id,
):
    before = _base_issue(case_id)
    after = {**before, "assignee": "Dev One", "assignee_name": "dev1"}
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, case_id, get_issue_seq=[before, after])
    assert rc == 0
    if case_id == CASE_NC:
        assert [t for t, _ in writes] == ["jira_add_comment"]  # override_fields == {} ⇒ update_items == []
        assert engine._comment(writes) == DEFAULT_LINE
    else:
        assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue"]
        assert "assignee" not in engine._sent(writes, "jira_update_issue")["fields"]
        assert _no_jira_note(engine._comment(writes))  # #2774: NOTE_KEEP stays on AgentOS, not on Jira
        assert "giao AMS (Monitor) theo dõi" not in engine._comment(writes)


def test_mid_wait_assignee_cleared_never_adds_assignee_outside_approved_card(
    definitions, tmp_path, monkeypatch,
):
    """One-way narrowing: s02a had Assignee ⇒ card planned no Assignee ⇒ s05cx cleared still writes no Assignee."""
    before = {**_base_issue(CASE_UC), "assignee": "Dev One", "assignee_name": "dev1"}
    after = {**_base_issue(CASE_UC), "assignee": None}
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, CASE_UC, get_issue_seq=[before, after])
    assert rc == 0
    assert "assignee" not in engine._sent(writes, "jira_update_issue")["fields"]


@pytest.mark.parametrize("new_mon,new_email", [("90002", "nv90002@example.com"), (None, None)],
                         ids=["M1_to_M2", "M1_to_empty"])
@pytest.mark.parametrize("case_id", [CASE_UC, CASE_NC], ids=["uc_unassigned", "no_conclusion"])
def test_mid_wait_monitor_change_drops_assignee_never_substitutes_m2(
    definitions, tmp_path, monkeypatch, case_id, new_mon, new_email,
):
    before = _base_issue(case_id)
    after = {**before}
    if new_mon is None:
        after.pop("monitor_name", None)
        after.pop("monitor_email", None)
    else:
        after["monitor_name"] = new_mon
        after["monitor_email"] = new_email
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, case_id, get_issue_seq=[before, after])
    assert rc == 0
    if case_id == CASE_NC:
        assert [t for t, _ in writes] == ["jira_add_comment"]
        assert engine._comment(writes) == DEFAULT_LINE
    else:
        assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue"]
        fields = engine._sent(writes, "jira_update_issue")["fields"]
        assert "assignee" not in fields
        assert _no_jira_note(engine._comment(writes))  # #2774: NOTE_MON_CHANGED stays on AgentOS, not on Jira


@pytest.mark.parametrize("case_id", [CASE_UC, CASE_NC], ids=["uc_unassigned", "no_conclusion"])
def test_mid_wait_status_leaves_open_drops_assignee(definitions, tmp_path, monkeypatch, case_id):
    before = _base_issue(case_id)
    after = {**before, "status": "1. Confirm"}
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, case_id, get_issue_seq=[before, after])
    assert rc == 0
    if case_id == CASE_NC:
        assert [t for t, _ in writes] == ["jira_add_comment"]
        assert engine._comment(writes) == DEFAULT_LINE
    else:
        assert "assignee" not in engine._sent(writes, "jira_update_issue")["fields"]
        assert _no_jira_note(engine._comment(writes))  # #2774: NOTE_KEEP stays on AgentOS, not on Jira


def test_mid_wait_already_monitor_uses_monitor_note(definitions, tmp_path, monkeypatch):
    before = _base_issue(CASE_UC)
    after = {**before, "assignee": "Monitor", "assignee_name": "70480"}
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, CASE_UC, get_issue_seq=[before, after])
    assert rc == 0
    assert "assignee" not in engine._sent(writes, "jira_update_issue")["fields"]
    assert _no_jira_note(engine._comment(writes))  # #2774: NOTE_KEEP_MON stays on AgentOS, not on Jira


# ── Group 5: s05cx_jira_get_issue@1.0.3 hard read failure ⇒ 0 Jira writes (ALL branches) ──


@pytest.mark.parametrize("case_id", [CASE_UC, CASE_NC, CASE_PL],
                         ids=["uc_unassigned", "no_conclusion", "pl_branch"])
def test_s05cx_reread_error_makes_zero_jira_writes_on_both_uc_and_pl(
    definitions, tmp_path, monkeypatch, case_id,
):
    before = _base_issue(case_id)
    writes, _, _ = _run_sequence(
        definitions, tmp_path, monkeypatch, case_id,
        get_issue_seq=[before, McpCallError("jira.jira_get_issue timeout (simulated)")],
    )
    assert writes == [], f"Expected 0 Jira writes when s05cx fails on {case_id}, got {writes}"


# ── Group 10 & 12: Consecutive re-runs & inactive Assignee (OQ-2) ──


def test_consecutive_reruns_assign_then_keep_dev_and_idempotent_monitor(definitions, tmp_path, monkeypatch):
    # Run 1: empty ⇒ assigns Monitor 70480
    w1, _, rc1 = _run_sequence(definitions, tmp_path / "r1", monkeypatch, CASE_UC, get_issue_seq=[_base_issue(CASE_UC)])
    assert rc1 == 0 and engine._sent(w1, "jira_update_issue")["fields"]["assignee"] == {"name": "70480"}
    # Run 2a: AMS assigned dev1 ⇒ kept
    issue_dev = {**_base_issue(CASE_UC), "assignee": "Dev 1", "assignee_name": "dev1"}
    w2a, _, rc2a = _run_sequence(definitions, tmp_path / "r2a", monkeypatch, CASE_UC, get_issue_seq=[issue_dev])
    assert rc2a == 0 and "assignee" not in engine._sent(w2a, "jira_update_issue")["fields"]
    # Run 2b: still Monitor 70480 ⇒ idempotent (no assignee key re-sent)
    issue_mon = {**_base_issue(CASE_UC), "assignee": "Monitor", "assignee_name": "70480"}
    w2b, _, rc2b = _run_sequence(definitions, tmp_path / "r2b", monkeypatch, CASE_UC, get_issue_seq=[issue_mon])
    assert rc2b == 0 and "assignee" not in engine._sent(w2b, "jira_update_issue")["fields"]
    assert _no_jira_note(engine._comment(w2b))  # #2774: NOTE_KEEP_MON stays on AgentOS, not on Jira


def test_inactive_assignee_kept_without_sending_assignee_key(definitions, tmp_path, monkeypatch):
    issue = {**_base_issue(CASE_UC), "assignee": "Inactive User", "assignee_name": "nv.nghiviec"}
    writes, _, rc = _run_sequence(definitions, tmp_path, monkeypatch, CASE_UC, get_issue_seq=[issue])
    assert rc == 0
    fields = engine._sent(writes, "jira_update_issue")["fields"]
    assert "assignee" not in fields and "duedate" in fields


# ── Group 7 & 14: Real derive_column.execute + malformed 200 (incl. NaN) + None≠NaN + dev/temporal || ──


def test_s05cz_real_derive_column_malformed_200_no_conclusion_none_and_resolver_parity():
    s05cz = _steps()["s05cz_actor"]
    ders = s05cz["params"]["derivations"]
    issue_ok = {
        "key": "K-1", "status": "0. OPEN", "summary": "s",
        "created": "2026-11-30T10:00:00.000+0700", "issuetype": "Incident",
        "monitor_name": "m1", "monitor_email": "m1@example.com",
    }
    open_cfg = [{"status": "0. OPEN"}, {"status": "8. Re-Open"}]

    cases = [
        ("empty_aegis", issue_ok, True, "m1", {"assignee": {"name": "m1"}, "duedate": "2026-12-10"}, False, False, "", 1),
        ("empty_null", {**issue_ok, "assignee": None, "assignee_name": None}, True, "m1", {"assignee": {"name": "m1"}}, False, False, "", 1),
        ("dev1", {**issue_ok, "assignee_name": "dev1"}, True, "m1", {"assignee": {"name": "m1"}, "duedate": "2026-12-10"}, False, True, "assignee_present", 1),
        ("only_assignee_0_items", {**issue_ok, "assignee_name": "dev1"}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "assignee_present", 0),
        ("already_monitor", {**issue_ok, "assignee_name": "m1"}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "assignee_present_monitor", 0),
        ("M1_to_M2", {**issue_ok, "monitor_name": "m2", "monitor_email": "m2@example.com"}, True, "m1", {"assignee": {"name": "m1"}, "duedate": "2026-12-10"}, False, True, "monitor_changed", 1),
        ("M1_to_null", {**issue_ok, "monitor_name": None}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "monitor_changed", 0),
        ("M1_to_absent", {k: v for k, v in issue_ok.items() if k != "monitor_name"}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "monitor_changed", 0),
        ("left_open", {**issue_ok, "status": "1. Confirm"}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "status_changed", 0),
        ("wrong_key", {**issue_ok, "key": "K-2"}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("status_absent", {k: v for k, v in issue_ok.items() if k != "status"}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("assignee_dict", {**issue_ok, "assignee": {"name": "x"}}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("assignee_empty_str", {**issue_ok, "assignee": ""}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("assignee_list", {**issue_ok, "assignee": []}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("assignee_nan", {**issue_ok, "assignee": float("nan")}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("monitor_int", {**issue_ok, "monitor_name": 5}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("summary_int", {**issue_ok, "summary": 5}, True, "m1", {"assignee": {"name": "m1"}}, False, True, "reread_invalid_payload", 0),
        ("PL_dev1_no_drop", {**issue_ok, "assignee_name": "dev1"}, False, "VanX", {"assignee": {"name": "VanX"}}, False, False, "", 1),
        ("PL_weird_200_unchanged", {"key": "K-1"}, False, "VanX", {"assignee": {"name": "VanX"}}, False, False, "", 1),
        ("nc_empty", issue_ok, True, "m1", {"assignee": {"name": "m1"}}, True, False, "", 1),
        ("nc_dev1_0_items", {**issue_ok, "assignee_name": "dev1"}, True, "m1", {"assignee": {"name": "m1"}}, True, True, "assignee_present", 0),
        ("nc_M1_to_M2", {**issue_ok, "monitor_name": "m2", "monitor_email": "m2@example.com"}, True, "m1", {"assignee": {"name": "m1"}}, True, True, "monitor_changed", 0),
        ("nc_bad_key", {**issue_ok, "key": "WRONG"}, True, "m1", {"assignee": {"name": "m1"}}, True, True, "reread_invalid_payload", 0),
    ]

    for name, issue, from_uc, planned, fields, no_conc, exp_drop, exp_why, exp_items in cases:
        row = {
            "key": "K-1", "chosen": "m1", "chosen_email": "m1@example.com", "card_monitor": "m1",
            "now_monitor": issue.get("monitor_name") if isinstance(issue.get("monitor_name"), str) else "",
            "now_email": issue.get("monitor_email") if isinstance(issue.get("monitor_email"), str) else "",
            "due": None, "problem": None, "now_issue": issue, "open_cfg": open_cfg,
            "from_uc_fallback": from_uc, "planned_assignee": planned,
            "planned_fields": fields, "base_body": "BODY", "no_conclusion": no_conc,
        }
        out = asyncio.run(derive_execute({"derivations": ders}, pd.DataFrame([row]), OpContext(expr=ExprEngine())))
        inline = frame_to_inline(out)
        rec_inline = inline[0] if isinstance(inline, list) else inline["records"][0]
        for rec in (out.to_dict(orient="records")[0], rec_inline):
            assert rec["drop_assignee"] is exp_drop, (name, rec["drop_assignee"])
            assert rec["drop_assignee_reason"] == exp_why, (name, rec["drop_assignee_reason"])
            assert rec["dropped_keys"] == (["assignee"] if exp_drop else []), name
            if not exp_drop:
                assert rec["override_fields"] is None, name
                assert rec["override_comment"] is None, name
            if no_conc:
                assert rec["override_comment"] is None, name
            vars_ = {
                "s05cz_actor": {"rows_derived": [rec]},
                "s02e_transform": {"rows_derived": [{"fields": fields}]},
                "s04e_comment_text": {"rows_derived": [{"comment_body": DEFAULT_LINE if no_conc else "ORIG"}]},
                "s04c_actor": {"rows_derived": [{"key": "K-1", "monitor_email": "card@example.com"}]},
            }
            for expr_str, path in [
                ("${s05cz_actor.rows_derived.0.override_fields || s02e_transform.rows_derived.0.fields}",
                 "s05cz_actor.rows_derived.0.override_fields || s02e_transform.rows_derived.0.fields"),
                ("${s05cz_actor.rows_derived.0.override_comment || s04e_comment_text.rows_derived.0.comment_body}",
                 "s05cz_actor.rows_derived.0.override_comment || s04e_comment_text.rows_derived.0.comment_body"),
                ("${s05cz_actor.rows_derived.0.update_items || s04c_actor.rows_derived}",
                 "s05cz_actor.rows_derived.0.update_items || s04c_actor.rows_derived"),
            ]:
                v_dev = _resolve_value(expr_str, vars_, fail_loud=True)
                assert v_dev == dev_lookup(path, vars_) == temporal_lookup(path, vars_), (name, path)
            items = _resolve_value("${s05cz_actor.rows_derived.0.update_items || s04c_actor.rows_derived}", vars_, fail_loud=True)
            assert len(items) == exp_items, (name, items)
            if name == "nc_bad_key" or (exp_why == "reread_invalid_payload" and not no_conc):
                c_res = _resolve_value("${s05cz_actor.rows_derived.0.override_comment || s04e_comment_text.rows_derived.0.comment_body}", vars_, fail_loud=True)
                assert c_res == (DEFAULT_LINE if no_conc else "BODY")  # #2774: no NOTE_BAD_PAYLOAD on Jira


def test_s02e_full_derivations_cover_all_branches():
    pack = _pack()
    s02e = _steps(pack)["s02e_transform"]
    tables = {t["name"]: t["rows"] for t in pack["tables"]}
    base_issue = {
        "key": "FADS-52605", "status": "0. OPEN", "summary": "Ticket mau",
        "created": "2026-11-30T09:00:00.000+0700", "issuetype": "Incident",
        "monitor_name": "70480", "monitor_email": "nv70480@example.com",
    }
    edit_fields = [
        {"id": "duedate", "schema_type": "date"}, {"id": "assignee", "schema_type": "user"},
        {"id": "labels", "schema_type": "array"}, {"id": "customfield_10403", "schema_type": "date"},
        {"id": "customfield_10530", "schema_type": "array", "allowed_values": [{"id": "31017", "value": "ICT2.1"}]},
        {"id": "customfield_11114", "schema_type": "user"},
    ]

    def run_s02e(issue, **ov):
        row = {
            "issue_key_in": "FADS-52605", "s02a_issue": issue, "assignee": "", "assignee_team": "",
            "chain_map": tables["ams_pl_chain"], "created": "2026-11-30T09:00:00.000+0700",
            "duedate_override": "", "edit_fields": edit_fields, "labels": None, "ticket_labels": [],
            "tracking_cfg": tables["ams_ticket_tracking_labels"], "monitor": "", "pl": "",
            "priority": "High", "project_key": "FADS", "team_assignee": "", "ticket_note": "",
            "epic": "", "pl_all": "", "monitor_only": False, "fields_only_run": False,
            "pl_rows": [], "pl_dropped": [], "uc_unassigned": True, "ticket_monitor": "70480",
            "conclusion_lane": True, "status_open": True, "run_started": "2026-11-30T09:05:00+07:00",
            "will_confirm": True, "confirmed_run": False, "pl_classify": False,
            "no_conclusion": False, "nc_reason": "", "issue_type_to": "",
            "issue_type_now": "Incident", "reply_result": None, "reply_cause": None, **ov,
        }
        return asyncio.run(derive_execute(s02e["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))).to_dict(orient="records")[0]

    # PL overrides existing Assignee
    r_pl = run_s02e({**base_issue, "assignee_name": "dev_old"}, uc_unassigned=False, pl="ICT2.1", pl_all="ICT2.1", pl_rows=[{"assignee": "DoanNT19"}], confirmed_run=True)
    assert r_pl["assignee_final"] == "DoanNT19" and r_pl["assignee_from_uc_fallback"] is False
    # Explicit assignee wins even with pl_classify
    r_exp = run_s02e({**base_issue, "assignee_name": "dev_old"}, uc_unassigned=True, pl_classify=True, assignee="u99999")
    assert r_exp["assignee_final"] == "u99999" and r_exp["assignee_from_uc_fallback"] is False
    # monitor_only wins
    r_mon = run_s02e({**base_issue, "assignee_name": "dev_old"}, uc_unassigned=False, monitor_only=True, monitor="70480")
    assert r_mon["assignee_final"] == "70480" and r_mon["assignee_from_uc_fallback"] is False
    # malformed s02a (wrong key / bad assignee) fails closed
    for bad in ({**base_issue, "key": "WRONG"}, {**base_issue, "assignee": {"name": "x"}}, {**base_issue, "assignee": ""}):
        r_bad = run_s02e(bad)
        assert r_bad["assignee_final"] == "" and r_bad["assignee_from_uc_fallback"] is False and "assignee" not in r_bad["fields"]
    # no_conclusion keeps nc_reason on card note when keeping Assignee
    r_nc = run_s02e({**base_issue, "status": "8. Re-Open", "assignee_name": "dev_old"}, no_conclusion=True, nc_reason="Lý do dừng mẫu.")
    assert r_nc["fields"] == {} and "giữ nguyên Assignee hiện tại" in r_nc["uc_unassigned_note"] and "Lý do dừng mẫu." in r_nc["uc_unassigned_note"]


# ── Group 9, 13, 15: Fingerprints, preview settled_false, byte-for-byte vs origin/ci, pack invariants ──


def test_governance_invariants_fingerprints_preview_and_pack_lint():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    pack = _pack()
    defn = _w1_02(pack)["definition"]
    steps = _steps(pack)

    # All 5 approval step fingerprints match origin/ci 1.53.0
    got_fps = {s["id"]: step_fingerprint(defn, s["id"]) for s in defn["steps"] if s.get("type") == "approval"}
    assert got_fps == EXPECTED_FINGERPRINTS
    assert steps["s05cx_jira_get_issue"]["skill_ref"] == {"skill_id": "mcp_jira_jira_get_issue", "version": "1.0.3"}
    assert defn["mcp_server_strategies"] == {"jira-files-write": "item_actor_pat", "jira-write": "item_actor_pat"}
    assert _w1_02(pack)["version"] == json.loads(OVERLAY_PATH.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]["version"] == "2.7.0"  # #3343: W1-02 2.4.0; #3287: W1-02 2.3.1; #3246: W1-02 2.3.0; #2934: W1-02 1.65.0

    # All 94 expressions (#3343: −1 s02e start_write; #3246: +2 s02e monitor_stale/monitor_effective, +2 s05cz monitor_stale_now/drop_monitor; #2589: +2 s04e, +2 s05cz; #2746: +1 s02e skip_chain_on) pass check_expr(strict_vocabulary=True) and stay <= 4000 chars
    total = 0
    for sid in ("s02e_transform", "s04e_comment_text", "s05cz_actor"):
        for d in steps[sid]["params"]["derivations"]:
            assert len(d["expr"]) <= MAX_EXPRESSION_LENGTH, (sid, d["as"])
            check_expr(d["expr"], strict_vocabulary=True)
            total += 1
    assert total == 94

    # pack_lint clean
    assert lint_pack(pack, build_context()) == []

    # Pre-approval preview: empty fields hides s06kc via settled_false (guard unchanged)
    compiled = fe.compile_workflows(pack, engine.TENANT)[f"wf_ams_w1_02.{engine.TENANT}"].definition["steps"]
    vars_empty = {
        "issue_key": "TADS-9293",
        "s00_run_inputs": {"rows_derived": [{"reply_ready": False}]},
        "s02h_ticket_state": {"rows_derived": [{"conclusion_lane": True}]},
        "s02e_transform": {"rows_derived": [{"fields": {}}]},
        "s04c_actor": {"rows_derived": [{"key": "TADS-9293", "monitor_email": "nv70480@example.com"}]},
        "s04d_evidence_items": {"rows_derived": [{"evidence_items": []}]},
        "s04e_comment_text": {"rows_derived": [{"comment_body": DEFAULT_LINE}]},
        "reply_only": False, "evidence_ref": None, "evidence_files": None,
    }
    cands = egress_candidates(compiled, "s05c_conclusion_approval", vars_empty, _resolve_value, drop_settled=True)
    cand_steps = [c["step_id"].split("[", 1)[0] for c in cands]
    assert "s06kb_jira_add_comment" in cand_steps and "s06kc_jira_update_issue" not in cand_steps


def test_non_uc_lanes_and_all_77_goldens_writes_are_strict_and_isolated(definitions, tmp_path, monkeypatch):
    """All 77 goldens in wf_ams_w1_02.jsonl pass strictly, and non-uc lanes (PL, explicit
    assignee, monitor_only, assign_only, chat_decided, reject, reply_ready) produce exact
    expected Jira writes with s05cz_actor.drop_assignee == False."""
    rc, scores = engine._score(definitions, GOLDEN_PATH, tmp_path / "all77")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0

    # PL conclusion on a ticket that already has another Assignee MUST still assign the PL person
    issue_pl_with_dev = {**_base_issue(CASE_PL), "assignee": "Dev Old", "assignee_name": "dev_old"}
    w_pl, _, rc_pl = _run_sequence(definitions, tmp_path / "pl_dev", monkeypatch, CASE_PL,
                                   get_issue_seq=[issue_pl_with_dev])
    assert rc_pl == 0
    assert [t for t, _ in w_pl] == ["jira_add_comment", "jira_update_issue", "jira_transition"]
    assert engine._sent(w_pl, "jira_update_issue")["fields"]["assignee"] == {"name": "TrungTM7"}

    # Explicit assignee overrides existing Assignee (routes through s05_approval because no PL/team)
    w_exp, _, rc_exp = _run_sequence(
        definitions, tmp_path / "explicit", monkeypatch, CASE_UC,
        inputs={"assignee": "u99999"}, get_issue_seq=[issue_pl_with_dev],
        approval_step="s05_approval",
    )
    assert rc_exp == 0
    assert engine._sent(w_exp, "jira_update_issue")["fields"]["assignee"] == {"name": "u99999"}


# ── Red-when-reverted mutation checks ──


def test_reverting_each_part_of_the_fix_breaks_protection(tmp_path, monkeypatch):
    # 1. Reverting s02e_transform.uc_monitor_ok to ignore s02a_assignee_empty re-introduces overwrite
    p1 = _pack()
    for d in _steps(p1)["s02e_transform"]["params"]["derivations"]:
        if d["as"] == "uc_monitor_ok":
            d["expr"] = "bool(map_value('uc_unassigned', col, False)) and bool(map_value('conclusion_lane', col, False)) and bool(map_value('status_open', col, False))"
    defs1 = fe.compile_workflows(p1, engine.TENANT)
    issue_dev = {**_base_issue(CASE_UC), "assignee": "Dev", "assignee_name": "dev1"}
    w1, _, _ = _run_sequence(defs1, tmp_path / "mut1", monkeypatch, CASE_UC, get_issue_seq=[issue_dev])
    # Even if s05cz catches it, s02e itself wrongly planned assignee:
    s02e_mut = _steps(p1)["s02e_transform"]
    row = {
        "issue_key_in": "TADS-9293", "s02a_issue": issue_dev, "assignee": "", "assignee_team": "",
        "chain_map": [], "created": "2026-10-20T09:15:00.000+0700", "duedate_override": "",
        "edit_fields": [{"id": "assignee", "schema_type": "user"}], "labels": None, "ticket_labels": [],
        "tracking_cfg": [], "monitor": "", "pl": "", "priority": "High", "project_key": "TADS",
        "team_assignee": "", "ticket_note": "", "epic": "", "pl_all": "", "monitor_only": False,
        "fields_only_run": False, "pl_rows": [], "pl_dropped": [], "uc_unassigned": True,
        "ticket_monitor": "70480", "conclusion_lane": True, "status_open": True,
        "run_started": "2026-10-20T09:20:00+07:00", "will_confirm": True, "confirmed_run": False,
        "pl_classify": False, "no_conclusion": False, "nc_reason": "", "issue_type_to": "",
        "issue_type_now": "Incident", "reply_result": None, "reply_cause": None,
    }
    r1 = asyncio.run(derive_execute(s02e_mut["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))).to_dict(orient="records")[0]
    assert r1["fields"].get("assignee") == {"name": "70480"}  # proves s02e fix is needed!
    assert "assignee" not in engine._sent(w1, "jira_update_issue")["fields"]  # and s05cz is defense-in-depth!

    # 2. Reverting s05cz_actor.drop_assignee to False breaks mid-wait protection
    p2 = _pack()
    for d in _steps(p2)["s05cz_actor"]["params"]["derivations"]:
        if d["as"] == "drop_assignee":
            d["expr"] = "False"
    defs2 = fe.compile_workflows(p2, engine.TENANT)
    w2, _, _ = _run_sequence(defs2, tmp_path / "mut2", monkeypatch, CASE_UC, get_issue_seq=[_base_issue(CASE_UC), issue_dev])
    assert engine._sent(w2, "jira_update_issue")["fields"].get("assignee") == {"name": "70480"}

    # 3. Reverting s06kc.for_each.over back to rows_derived causes empty PUT on no_conclusion mid-wait drop
    p3 = _pack()
    _steps(p3)["s06kc_jira_update_issue"]["for_each"]["over"] = "${s05cz_actor.rows_derived || s04c_actor.rows_derived}"
    defs3 = fe.compile_workflows(p3, engine.TENANT)
    w3, _, _ = _run_sequence(defs3, tmp_path / "mut3", monkeypatch, CASE_NC, get_issue_seq=[_base_issue(CASE_NC), issue_dev])
    assert [t for t, _ in w3] == ["jira_add_comment", "jira_update_issue"]
    assert engine._sent(w3, "jira_update_issue")["fields"] == {}
