"""Real 3-workflow chain tests (INC-02.2 1.3.0 -> W1-02 1.55.1 -> W1-04 1.13.0) via _golden_fake_engine.

Runs the shipped W4 + W1 packs on disk through `compile_workflows` + `run_golden` + `GoldenMocks`
+ `pack_lint`. Covers AD-32..AD-36, R-16..R-21, Re-Open cycles, override_comment, degraded
reply_ready=False, Run-1 -> Run-2 chains, failure safety, and pack_lint == 0.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from services.tests import _golden_fake_engine as fe
from services.tests._w4_inc022_doubles import doubles as w4_doubles
from services.tests.test_s1_w1_pack import _model as w1_model

ROOT = Path(__file__).resolve().parents[2]
W4_PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json"
W1_PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN_INC022 = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_inc_02_2.jsonl"
GOLDEN_W102 = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl"
GOLDEN_W104 = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_04.jsonl"
WF_ID = "wf_ams_inc_02_2"
JIRA_WRITES = ("jira_add_attachment", "jira_add_comment", "jira_update_issue", "jira_transition")

W1_PACK = json.loads(W1_PACK_PATH.read_text("utf-8"))
W1_COMPILED = fe.compile_workflows(W1_PACK, "fptshop")
W4_PACK = json.loads(W4_PACK_PATH.read_text("utf-8"))
W4_COMPILED = fe.compile_workflows(W4_PACK, "fptshop")


def _load_golden(path: Path, case_id: str, *, workflow_id: str | None = None) -> tuple[str, dict]:
    lines = path.read_text("utf-8").splitlines()
    hdr = json.loads(lines[0])
    if workflow_id is not None:
        hdr["golden_config"]["workflow_id"] = workflow_id
    return json.dumps(hdr, ensure_ascii=False), next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)


def _row0(step_out: dict, key: str = "rows_derived") -> dict:
    rd = (step_out or {}).get(key)
    if isinstance(rd, list):
        return rd[0] if rd else {}
    if isinstance(rd, dict):
        recs = rd.get("records") or []
        return recs[0] if recs else {}
    return {}


def _run_one(
    compiled: dict,
    header_line: str,
    case: dict,
    tmp_path: Path,
    monkeypatch,
    *,
    tag: str,
    model=None,
    bindings=None,
    fail_tool: str | None = None,
    fail_on_call: int = 1,
    reread_issue: dict | None = None,
) -> tuple[int, dict, list[tuple[str, str, dict]], dict]:
    gpath = tmp_path / f"{tag}.jsonl"
    gpath.write_text(header_line + "\n" + json.dumps(case, ensure_ascii=False) + "\n", encoding="utf-8")

    writes: list[tuple[str, str, dict]] = []
    get_count = 0
    fail_count = 0
    real_run = fe.GoldenMocks.run

    def tracked_run(self, server, tool, arguments, **kw):
        nonlocal get_count, fail_count
        if tool == fail_tool:
            fail_count += 1
            if fail_count >= fail_on_call:
                from services.runtime.tools.mcp_client_hub import McpCallError

                raise McpCallError(f"{server}.{tool} injected failure (call #{fail_count})")
        if tool == "jira_get_issue" and reread_issue is not None:
            get_count += 1
            if get_count >= 2:
                return dict(reread_issue)
        if tool in JIRA_WRITES:
            writes.append((server, tool, dict(arguments)))
        return real_run(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", tracked_run)
    extra = {}
    if model is not None:
        extra["model"] = model
    if bindings is not None:
        extra["bindings"] = bindings
    try:
        rc, scores, engine = fe.run_golden(gpath, tmp_path / f"{tag}_out", compiled, tenant="fptshop", **extra)
    finally:
        monkeypatch.setattr(fe.GoldenMocks, "run", real_run)
    state = next(iter(engine._state.values()))
    return rc, scores, writes, state["vars"]


def _run_chain_from_inc022(
    tmp_path: Path,
    monkeypatch,
    *,
    inc_case_id: str,
    tag_prefix: str = "r1",
    jira_status: str = "0. OPEN",
    jira_assignee: str | None = None,
    jira_labels: list[str] | None = None,
    jira_comments: list[dict] | None = None,
    jira_attachments: list[dict] | None = None,
    reread_override: dict | None = None,
    fail_w102_tool: str | None = None,
    fail_w104_tool: str | None = None,
    fail_w104_on_call: int = 1,
    evidence_filename_override: str | None = None,
    w102_input_override: dict | None = None,
    epic_field: bool = False,
) -> dict:
    """Execute REAL INC-02.2 1.3.0 -> REAL W1-02 -> REAL W1-04 via _golden_fake_engine."""
    h_inc, c_inc = _load_golden(GOLDEN_INC022, inc_case_id)
    c_inc["expect"]["decisions"] = {"writes": 0}
    kw_w4 = w4_doubles(monkeypatch, WF_ID)
    rc1, sc1, w1, vars1 = _run_one(
        W4_COMPILED, h_inc, c_inc, tmp_path, monkeypatch, tag=f"{tag_prefix}_{inc_case_id}_hop1", **kw_w4
    )
    assert rc1 == 0, sc1
    assert w1 == []

    check_id = vars1["s03a_detect"]["decisions"][0]["check_id"]
    sent_w102 = vars1.get("s03f_handoff") if not (vars1.get("s03f_handoff") or {}).get("skipped") else None
    asked = vars1.get("s03e_reply_handoff") if not (vars1.get("s03e_reply_handoff") or {}).get("skipped") else None
    assert not (sent_w102 and asked)

    return {
        "check_id": check_id,
        "hop1_writes": w1,
        **run_w1_hops(
            sent_w102 or asked, tmp_path, monkeypatch, tag=f"{tag_prefix}_{inc_case_id}", tag_prefix=tag_prefix,
            jira_status=jira_status, jira_assignee=jira_assignee, jira_labels=jira_labels,
            jira_comments=jira_comments, jira_attachments=jira_attachments, reread_override=reread_override,
            fail_w102_tool=fail_w102_tool, fail_w104_tool=fail_w104_tool, fail_w104_on_call=fail_w104_on_call,
            evidence_filename_override=evidence_filename_override, w102_input_override=w102_input_override,
            epic_field=epic_field,
        ),
    }


def run_w1_hops(
    sent_w102: dict | None,
    tmp_path: Path,
    monkeypatch,
    *,
    tag: str,
    tag_prefix: str,
    jira_status: str = "0. OPEN",
    jira_assignee: str | None = None,
    jira_labels: list[str] | None = None,
    jira_comments: list[dict] | None = None,
    jira_attachments: list[dict] | None = None,
    reread_override: dict | None = None,
    fail_w102_tool: str | None = None,
    fail_w104_tool: str | None = None,
    fail_w104_on_call: int = 1,
    evidence_filename_override: str | None = None,
    w102_input_override: dict | None = None,
    epic_field: bool = False,
) -> dict:
    """The W1 half of the chain: one use case hand-off to REAL W1-02, then its REAL W1-04."""
    result = {
        "hop1_handoff_w102": sent_w102,
        "hop2_writes": [],
        "hop2_vars": {},
        "hop2_handoff_w104": None,
        "hop3_writes": [],
        "hop3_vars": {},
    }

    if sent_w102:
        h_w2, c_w2 = _load_golden(
            GOLDEN_W102, "no_error_conclusion_pl_classify_only_2515", workflow_id="wf_ams_w1_02.fptshop"
        )
        hi2 = dict(sent_w102["inputs"])
        hi2["monitor"] = "70480"
        if evidence_filename_override is not None:
            hi2["evidence_filename"] = evidence_filename_override
        if w102_input_override:
            hi2.update(w102_input_override)
        c_w2["trigger"]["inputs"] = {
            **hi2,
            "_handoff": {"parent_run_id": f"run_{tag_prefix}", "parent_started_at": "2026-11-30T10:00:00+07:00"},
        }
        issue_key = hi2["issue_key"]
        base_jira = {
            "key": issue_key, "summary": f"Ticket {issue_key}", "description": "Mô tả mẫu",
            "status": jira_status, "priority": "High", "issuetype": "Incident",
            "created": "2026-11-30T09:00:00.000+0700", "updated": "2026-11-30T09:05:00.000+0700",
            "reporter": "Nguyễn Mẫu", "reporter_name": "nv.mau02",
            "monitor": "Monitor 70480", "monitor_name": "70480", "monitor_email": "monitor70480@mock.example",
            "labels": list(jira_labels or []), "attachments": list(jira_attachments or []),
            "comments": list(jira_comments or []),
        }
        if jira_assignee is not None:
            base_jira["assignee"] = jira_assignee
            base_jira["assignee_name"] = jira_assignee
        else:
            base_jira["assignee"] = None

        c_w2["mock"]["records"] = {
            "jira": [{
                "key": issue_key,
                "outputs": {
                    "jira_get_issue": base_jira,
                    "jira_get_edit_fields": {
                        "items": [
                            {"id": "customfield_10530", "allowed_values": [{"id": "31017", "value": "ICT2.1"}]},
                            {"id": "customfield_11114", "schema_type": "user"},
                            {"id": "customfield_10403", "schema_type": "date"},
                            *([{"id": "customfield_10101"}] if epic_field else []),
                        ]
                    },
                },
            }]
        }
        c_w2["approvals"] = [{"step_id": "s05c_conclusion_approval", "decision": "approved", "as_user": "approver"}]
        c_w2["expect"]["decisions"] = {"writes_before_approval": 0}
        reread_full = {**base_jira, **reread_override} if reread_override else None
        rc2, sc2, w2, vars2 = _run_one(
            W1_COMPILED, h_w2, c_w2, tmp_path, monkeypatch,
            tag=f"{tag}_hop2", model=w1_model,
            fail_tool=fail_w102_tool, reread_issue=reread_full,
        )
        if not fail_w102_tool:
            assert rc2 == 0, sc2
        result["hop2_writes"] = w2
        result["hop2_vars"] = vars2
        sent_w104_from_w102 = vars2.get("s08k_reply_handoff") if not (vars2.get("s08k_reply_handoff") or {}).get("skipped") else None
        result["hop2_handoff_w104"] = sent_w104_from_w102
    else:
        sent_w104_from_w102 = None

    w104_handoff = sent_w104_from_w102
    if w104_handoff:
        h_w4, c_w4 = _load_golden(
            GOLDEN_W104, "open_result_in_comment_three_transitions", workflow_id="wf_ams_w1_04.fptshop"
        )
        hi4 = dict(w104_handoff["inputs"])
        issue_key = hi4["issue_key"]
        c_w4["trigger"]["inputs"] = hi4
        c_w4["mock"]["records"] = {
            "jira": [{
                "key": issue_key,
                "outputs": {
                    "jira_get_issue": {
                        "key": issue_key, "summary": f"Ticket {issue_key}", "status": jira_status,
                        "monitor_name": "70480", "monitor_email": "monitor70480@mock.example",
                        "attachments": list(jira_attachments or []), "comments": list(jira_comments or []),
                    },
                },
            }]
        }
        c_w4["approvals"] = [{"step_id": "s03_approval", "decision": "approved", "as_user": "approver"}]
        c_w4["expect"]["decisions"] = {"writes_before_approval": 0}
        rc3, sc3, w3, vars3 = _run_one(
            W1_COMPILED, h_w4, c_w4, tmp_path, monkeypatch,
            tag=f"{tag}_hop3", fail_tool=fail_w104_tool, fail_on_call=fail_w104_on_call,
        )
        if not fail_w104_tool:
            assert rc3 == 0, sc3
        result["hop3_writes"] = w3
        result["hop3_vars"] = vars3

    return result


def _all_posted_comments(res: dict) -> list[dict]:
    out = []
    for _, tool, args in [*res["hop2_writes"], *res["hop3_writes"]]:
        if tool == "jira_add_comment":
            out.append({"id": f"c_{len(out)+1}", "body": args["comment_body"]})
    return out


def _all_attached_files(res: dict) -> list[dict]:
    out = []
    for _, tool, args in [*res["hop2_writes"], *res["hop3_writes"]]:
        if tool == "jira_add_attachment":
            out.append({"id": f"a_{len(out)+1}", "filename": args["filename"]})
    return out


def test_3a_spec_match_first_run_with_unrelated_comment(tmp_path, monkeypatch):
    r = _run_chain_from_inc022(
        tmp_path, monkeypatch,
        inc_case_id="inc022_ci_00907960_water_purifier_match",
        jira_status="0. OPEN", jira_assignee=None, jira_labels=["ExistingLabel"],
        jira_comments=[{"id": "c0", "body": "Requester bổ sung: đã kiểm tra lại trang web sáng nay."}],
    )
    assert r["check_id"] == "spec_match"
    tn = r["hop1_handoff_w102"]["inputs"]["ticket_note"]
    assert tn.startswith("Requester báo:") and "\nSKU: " in tn and "\nKết luận: Khớp " in tn and len(tn) <= 3900
    assert _row0(r["hop2_vars"]["s04e_comment_text"])["base_body"] == tn
    assert _row0(r["hop2_vars"]["s05cz_actor"])["posted_dup"] is False
    assert [(s, t) for s, t, _ in r["hop2_writes"]] == [
        ("jira-files-write", "jira_add_attachment"),
        ("jira-write", "jira_update_issue"),
    ]
    fields = r["hop2_writes"][1][2]["fields"]
    assert fields["assignee"] == {"name": "70480"}
    assert fields["labels"] == ["ExistingLabel", "Oshin"]
    assert fields["customfield_10530"] == [{"id": "31017"}]
    assert "customfield_10403" not in fields and "customfield_10101" not in fields
    assert "DoanNT19" not in json.dumps(fields)
    assert [(s, t) for s, t, _ in r["hop3_writes"]] == [
        ("jira-write", "jira_add_comment"),
        ("jira-write", "jira_transition"),
        ("jira-write", "jira_transition"),
        ("jira-write", "jira_transition"),
    ]
    body = r["hop3_writes"][0][2]["comment_body"]
    assert body == r["hop1_handoff_w102"]["inputs"]["reply_text"]
    assert "Nguyên nhân:" not in body and "Chi tiết trong ảnh đính kèm." in body and "mở lại ticket" in body
    assert [a["transition_id"] for _, _, a in r["hop3_writes"][1:]] == ["161", "171", "181"]


def test_3b_bare_generic_uc_note_fixed_and_hypothetical_full_copy_locks_behavior(tmp_path, monkeypatch):
    bare_uc = "Kết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên trạng thái ticket."
    r_bare = _run_chain_from_inc022(
        tmp_path, monkeypatch,
        inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="3b_bare", jira_status="0. OPEN", jira_assignee=None,
        jira_comments=[{"id": "c_bare", "body": bare_uc}],
    )
    assert _row0(r_bare["hop2_vars"]["s05cz_actor"])["posted_dup"] is False
    assert [t for _, t, _ in r_bare["hop2_writes"]] == ["jira_add_attachment", "jira_update_issue"]
    assert [t for _, t, _ in r_bare["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]

    full_copy = r_bare["hop1_handoff_w102"]["inputs"]["ticket_note"]  # #2774: the note is not on Jira any more
    r_full = _run_chain_from_inc022(
        tmp_path, monkeypatch,
        inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="3b_full", jira_status="0. OPEN", jira_assignee=None,
        jira_comments=[{"id": "c_manual_full", "body": full_copy}],
    )
    assert _row0(r_full["hop2_vars"]["s05cz_actor"])["posted_dup"] is True
    assert [t for _, t, _ in r_full["hop2_writes"]] == ["jira_update_issue"]
    assert [t for _, t, _ in r_full["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]


def test_3c_reopen_after_previous_spec_match_new_and_same_filename(tmp_path, monkeypatch):
    r1 = _run_chain_from_inc022(
        tmp_path, monkeypatch,
        inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="3c_r1", jira_status="0. OPEN", jira_assignee=None,
        evidence_filename_override="inc-02-2-evidence-run1.png",
    )
    comments_r1, files_r1 = _all_posted_comments(r1), _all_attached_files(r1)
    assert len(comments_r1) == 1 and len(files_r1) == 1

    r2_new = _run_chain_from_inc022(
        tmp_path, monkeypatch,
        inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="3c_r2new", jira_status="8. Re-Open", jira_assignee="70480",
        jira_comments=comments_r1, jira_attachments=files_r1,
        evidence_filename_override="inc-02-2-evidence-run2.png",
    )
    assert _row0(r2_new["hop2_vars"]["s05cz_actor"])["posted_dup"] is False
    assert [t for _, t, _ in r2_new["hop2_writes"]] == ["jira_add_attachment", "jira_update_issue"]
    assert "assignee" not in r2_new["hop2_writes"][1][2]["fields"]
    assert [t for _, t, _ in r2_new["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]

    r2_same = _run_chain_from_inc022(
        tmp_path, monkeypatch,
        inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="3c_r2same", jira_status="8. Re-Open", jira_assignee="70480",
        jira_comments=comments_r1, jira_attachments=files_r1,
        evidence_filename_override="inc-02-2-evidence-run1.png",
    )
    assert [t for _, t, _ in r2_same["hop2_writes"]] == ["jira_update_issue"]
    assert [t for _, t, _ in r2_same["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]


def test_3d_override_comment_empty_diff_and_hypothetical_dup(tmp_path, monkeypatch):
    r_none = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00907960_water_purifier_match", tag_prefix="3d_none"
    )
    assert _row0(r_none["hop2_vars"]["s05cz_actor"])["override_comment"] is None
    assert [t for _, t, _ in r_none["hop2_writes"]] == ["jira_add_attachment", "jira_update_issue"]

    bare_post_uc = "Kết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại và trạng thái ticket."
    r_diff = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00907960_water_purifier_match", tag_prefix="3d_diff",
        jira_comments=[{"id": "c1", "body": bare_post_uc}],
        reread_override={"assignee": "Dev Moi", "assignee_name": "dev.moi02"},
    )
    s05cz_diff = _row0(r_diff["hop2_vars"]["s05cz_actor"])
    assert s05cz_diff["drop_assignee"] is True and s05cz_diff["posted_dup"] is False
    assert s05cz_diff["override_comment"] == r_diff["hop1_handoff_w102"]["inputs"]["ticket_note"]  # #2774: no post_uc_note
    assert [t for _, t, _ in r_diff["hop2_writes"]] == ["jira_add_attachment", "jira_update_issue"]
    assert "assignee" not in r_diff["hop2_writes"][1][2]["fields"]

    full_override_copy = r_diff["hop1_handoff_w102"]["inputs"]["ticket_note"]
    r_dup = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00907960_water_purifier_match", tag_prefix="3d_dup",
        jira_comments=[{"id": "c_ov", "body": full_override_copy}],
        reread_override={"assignee": "Dev Moi", "assignee_name": "dev.moi02"},
    )
    assert _row0(r_dup["hop2_vars"]["s05cz_actor"])["posted_dup"] is True
    assert [t for _, t, _ in r_dup["hop2_writes"]] == ["jira_update_issue"]
    assert [t for _, t, _ in r_dup["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]


def test_3g_reply_ready_false_posts_safe_ticket_note_and_skips_w104(tmp_path, monkeypatch):
    for tag, cid, want_attach in [
        ("3g_normal", "inc022_ci_00907960_water_purifier_match", True),
        ("3g_empty", "inc022_ci_00905860_single_both_empty_short_reply", False),
    ]:
        r = _run_chain_from_inc022(
            tmp_path, monkeypatch, inc_case_id=cid, tag_prefix=tag,
            w102_input_override={"reply_text": "", "reply_result": "", "reply_cause": ""},
        )
        assert _row0(r["hop2_vars"]["s00_run_inputs"])["reply_ready"] is False
        assert r["hop2_handoff_w104"] is None and r["hop3_writes"] == []
        assert (r["hop2_vars"].get("s04_narrative") or {}).get("skipped", True) is True
        assert (r["hop2_vars"].get("s04k_conclusion_narrative") or {}).get("skipped", True) is True
        want_tools = (["jira_add_attachment"] if want_attach else []) + ["jira_add_comment", "jira_update_issue"]
        assert [t for _, t, _ in r["hop2_writes"]] == want_tools
        posted = next(a["comment_body"] for _, t, a in r["hop2_writes"] if t == "jira_add_comment")
        assert posted.startswith(r["hop1_handoff_w102"]["inputs"]["ticket_note"])
        assert "Kết luận không cần chuyển đội dự án:" not in posted and len(posted) <= 4200  # #2774
        for bad in ("\r", "|", "[~", "{", "}", "aegis", "3. Testing", "8. Re-Open", "xem ảnh"):
            assert bad not in posted


def test_3e_spec_mismatch_first_and_repeat_skips_both_attach_and_comment(tmp_path, monkeypatch):
    r1 = _run_chain_from_inc022(tmp_path, monkeypatch, inc_case_id="inc022_fe_missing", tag_prefix="3e_r1")
    assert r1["check_id"] == "spec_mismatch" and r1["hop2_handoff_w104"] is None and r1["hop3_writes"] == []
    assert [t for _, t, _ in r1["hop2_writes"]] == ["jira_add_attachment", "jira_add_comment", "jira_update_issue", "jira_transition", "jira_update_issue"]
    fields1 = r1["hop2_writes"][2][2]["fields"]
    assert fields1["assignee"] == {"name": "DoanNT19"} and fields1["customfield_10530"] == [{"id": "31017"}]
    # #3343: s02e no longer writes Start Date; the cluster after the transition does (the day the step runs —
    # wf_ams_w1_02.jsonl pins golden_config.system_now = 2026-10-21 08:00 +07:00), on the same ticket
    assert "customfield_10403" not in fields1 and r1["hop2_writes"][3][2]["transition_id"] == "161"
    assert r1["hop2_writes"][4][2] == {"issue_key": r1["hop2_writes"][3][2]["issue_key"],
                                      "fields": {"customfield_10403": "2026-10-21"}}

    r2 = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_fe_missing", tag_prefix="3e_r2",
        jira_status="8. Re-Open", jira_assignee="DoanNT19",
        jira_comments=_all_posted_comments(r1), jira_attachments=_all_attached_files(r1),
    )
    assert _row0(r2["hop2_vars"]["s05cz_actor"])["posted_dup"] is True
    assert [t for _, t, _ in r2["hop2_writes"]] == ["jira_update_issue", "jira_transition", "jira_update_issue"]
    assert r2["hop2_writes"][2][2]["fields"] == {"customfield_10403": "2026-10-21"}  # Re-Open → Confirm writes it too
    assert r2["hop3_writes"] == []


def test_3f_all_named_empty_first_and_reopen_repeat(tmp_path, monkeypatch):
    r1 = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00905860_single_both_empty_short_reply", tag_prefix="3f_r1"
    )
    assert r1["check_id"] == "spec_match"
    assert [t for _, t, _ in r1["hop2_writes"]] == ["jira_update_issue"]
    assert r1["hop2_writes"][0][2]["fields"]["customfield_10530"] == [{"id": "31017"}]
    assert r1["hop2_writes"][0][2]["fields"]["assignee"] == {"name": "70480"}
    assert [t for _, t, _ in r1["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]
    body1 = r1["hop3_writes"][0][2]["comment_body"]
    assert "ảnh đính kèm" not in body1 and "Nguyên nhân:" not in body1 and "mở lại ticket" in body1

    r2 = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00905860_single_both_empty_short_reply", tag_prefix="3f_r2",
        jira_status="8. Re-Open", jira_assignee="70480", jira_comments=_all_posted_comments(r1),
    )
    assert [t for _, t, _ in r2["hop2_writes"]] == ["jira_update_issue"]
    assert "assignee" not in r2["hop2_writes"][0][2]["fields"]
    assert [t for _, t, _ in r2["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"]


def test_real_run1_to_run2_chains_never_false_posted_dup(tmp_path, monkeypatch):
    r_mis = _run_chain_from_inc022(tmp_path, monkeypatch, inc_case_id="inc022_fe_missing", tag_prefix="chain_mis")
    r_unc = _run_chain_from_inc022(tmp_path, monkeypatch, inc_case_id="inc022_spec_unchecked", tag_prefix="chain_unc")
    r_unc_drop = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_spec_unchecked", tag_prefix="chain_uncdrop",
        reread_override={"assignee": "Dev Moi", "assignee_name": "dev.moi02"},
    )
    for label, prev in [("mis2match", r_mis), ("unc2match", r_unc), ("uncdrop2match", r_unc_drop)]:
        real_comments = _all_posted_comments(prev)
        assert len(real_comments) == 1, label
        nxt = _run_chain_from_inc022(
            tmp_path, monkeypatch, inc_case_id="inc022_ci_00907960_water_purifier_match",
            tag_prefix=f"next_{label}", jira_status="8. Re-Open", jira_assignee="70480",
            jira_comments=real_comments,
        )
        assert _row0(nxt["hop2_vars"]["s05cz_actor"])["posted_dup"] is False, label
        assert [t for _, t, _ in nxt["hop2_writes"]] == ["jira_add_attachment", "jira_update_issue"], label
        assert [t for _, t, _ in nxt["hop3_writes"]] == ["jira_add_comment", "jira_transition", "jira_transition", "jira_transition"], label


def test_need_input_goes_through_w102_and_still_asks_once_keep_status(tmp_path, monkeypatch):
    r = _run_chain_from_inc022(tmp_path, monkeypatch, inc_case_id="inc022_need_input_no_ref")
    assert r["check_id"] == "need_input" and r["hop1_handoff_w102"]["target_workflow"] == "wf_ams_w1_02"
    assert [t for _, t, _ in r["hop2_writes"]] == ["jira_update_issue"]
    assert r["hop2_handoff_w104"]["inputs"]["keep_status"] is True
    assert [(s, t) for s, t, _ in r["hop3_writes"]] == [("jira-write", "jira_add_comment")]


def test_attachment_failure_stops_w102_and_mid_transition_failure_leaves_comment(tmp_path, monkeypatch):
    r_att = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="fail_att", fail_w102_tool="jira_add_attachment",
    )
    assert r_att["hop2_writes"] == [] and r_att["hop2_handoff_w104"] is None and r_att["hop3_writes"] == []

    r_tr = _run_chain_from_inc022(
        tmp_path, monkeypatch, inc_case_id="inc022_ci_00907960_water_purifier_match",
        tag_prefix="fail_tr", fail_w104_tool="jira_transition", fail_w104_on_call=2,
    )
    assert [t for _, t, _ in r_tr["hop2_writes"]] == ["jira_add_attachment", "jira_update_issue"]
    assert [t for _, t, _ in r_tr["hop3_writes"]] == ["jira_add_comment", "jira_transition"]
    assert r_tr["hop3_writes"][1][2]["transition_id"] == "161"


def test_pack_lint_zero_findings_on_shipped_w4_pack():
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import pack_lint

    assert pack_lint.lint_pack(W4_PACK, pack_lint.build_context()) == []
