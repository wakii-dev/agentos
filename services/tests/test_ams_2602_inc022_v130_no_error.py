"""Real column_derive / ExprEngine tests for wf_ams_inc_02_2 1.3.0 (#2602, spec ams-inc-02-2-aegis).

Runs REAL `derive_column.execute` + `ExprEngine` + `pd.DataFrame` (including `None` / `NaN`
passing through pandas) against the shipped packs on disk:
  - `services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json`
  - `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json`
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.activities.handoff_single_card import same_business
from services.runtime.executor import _resolve_value
from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.guard import eval_guard_strict
from services.runtime.tools.mcp_egress_bindings import egress_candidates
from services.runtime.triggers.targets import check_declared_inputs
from services.runtime.workflow import _resolve
from services.tests._golden_fake_engine import compile_workflows

ROOT = Path(__file__).resolve().parents[2]
W4_PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json"
W4_AUTH_PATH = ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w4-channel-integration-check.json"
W1_PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
ASSETS = ROOT / "services/runtime/report_delivery/assets"
WF_ID = "wf_ams_inc_02_2"

W4_PACK = json.loads(W4_PACK_PATH.read_text("utf-8"))
W4_AUTH = json.loads(W4_AUTH_PATH.read_text("utf-8"))
W1_PACK = json.loads(W1_PACK_PATH.read_text("utf-8"))

W4_WF = next(w for w in W4_PACK["workflows"] if w["id"] == WF_ID)
STEPS = {s["id"]: s for s in W4_WF["definition"]["steps"]}
CONCL_TABLE = next(t for t in W4_PACK["tables"] if t["name"] == "ams_w4_conclusions")
CONCL = CONCL_TABLE["rows"]

W102_DEF = next(w["definition"] for w in W1_PACK["workflows"] if w["id"] == "wf_ams_w1_02")
W104_DEF = next(w["definition"] for w in W1_PACK["workflows"] if w["id"] == "wf_ams_w1_04")
W102_STEPS = {s["id"]: s for s in W102_DEF["steps"]}
W104_STEPS = {s["id"]: s for s in W104_DEF["steps"]}
W1_TABLES = {t["name"]: t["rows"] for t in W1_PACK["tables"]}


def _eval_guard(expr: str, vars_: dict) -> bool:
    return eval_guard_strict(expr, vars_, raise_with=RuntimeError)


def _exec_derive(params: dict, row: dict) -> dict:
    """Execute REAL derive_column.execute via pandas DataFrame + ExprEngine."""
    df = pd.DataFrame([row])
    out = asyncio.run(derive_column.execute(params, df, OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _base_s02e_row(**over) -> dict:
    row = {k: None for k in STEPS["s02e_spec_compare"]["inputs"]["rows"][0]}
    row.update({
        "channel": "web", "default_used": False, "fe_slug": "may-tinh-xach-tay/mau?sku=00905860",
        "go": True, "go_images": False, "has_media": True, "has_monitor": True, "has_ref": True,
        "has_spec_or_bug": True, "image_errors": [], "image_not_read": [], "img_pairs": [],
        "sku": "00905860", "text_no_link": "sai thong so", "ticket_read": True, "upc_found": True,
        "upc_in": "", "upc_many": False, "upc_only": False, "upc_sku_count": 0, "upc_skus_text": "",
        "used_device": False, "variant_error": "",
    })
    row.update(over)
    return row


def _base_s03d_row(concl_rows: list[dict], **over) -> dict:
    row = {k: None for k in STEPS["s03d_ticket_note"]["inputs"]["rows"][0]}
    row.update({
        "both_empty_named_text": "", "channel_label": "Web", "check_id": "spec_match",
        "conclusions_cfg": concl_rows, "default_note": "", "error_lines": [],
        "evidence_filename": "inc-02-2-evidence-run_0123456789abcdef.png",
        "evidence_ref": "minio://agentos-artifacts/tenants/fptshop/runs/r1/ev.png",
        "expanded_scope": "", "media_lines": [], "mismatch_lines": [], "missing_lines": [],
        "n_both_empty_named": 0, "n_compared": 2, "n_mismatch": 0, "n_ok": 2, "n_unchecked": 0,
        "named_rows_n": 2, "ok_lines": [], "ok_names": "", "pim_note": "", "pl_in": None,
        "product_line": "", "project_key": "FADS", "reason": "",
        "reported_summary": "Kích thước, Công suất", "reporter": "Nguyễn Mẫu", "reporter_name": "nv.mau02",
        "sku_label": "00907960", "summary_line": "Đã đối chiếu 2 thông số: 2 khớp.",
        "table_header": "||Thông số||PIM||Web||Kết quả||", "table_lines": [], "table_pick_extra": 0,
        "typed_note": "", "unchecked_block": "", "unchecked_extra": 0, "unchecked_item_lines": [],
        "unchecked_summary_reason": "", "wiki_table": "",
    })
    row.update(over)
    return row


def _eval_w104(inputs: dict) -> dict:
    row = {k: None for k in W104_STEPS["s01b_reply_check"]["inputs"]["rows"][0]}
    row.update(inputs)
    return _exec_derive(W104_STEPS["s01b_reply_check"]["params"], row)


def _valid_issue(**over) -> dict:
    base = {
        "key": "FADS-52876", "summary": "Test INC-02.2", "created": "2026-11-30T10:00:00.000+0700",
        "issuetype": "Incident", "priority": "High", "status": "0. OPEN",
        "monitor_name": "70480", "monitor_email": "monitor70480@mock.example", "labels": [],
    }
    base.update(over)
    return base


def _eval_w102_chain(
    handoff_inputs: dict,
    *,
    s02a_issue: dict,
    s05cx_issue: dict | None = None,
    edit_fields: list[dict] | None = None,
) -> dict:
    """Run REAL W1-02 derivations: s00_run_inputs -> s02h -> s02e -> s04e -> s05cz_actor."""
    s00_row = {k: None for k in W102_STEPS["s00_run_inputs"]["inputs"]["rows"][0]}
    s00_row.update({
        "issue_key": handoff_inputs["issue_key"],
        "monitor": handoff_inputs.get("monitor"),
        "pl": handoff_inputs.get("pl"),
        "assignee_team": handoff_inputs.get("assignee_team"),
        "handoff_parent": "run_parent_001",
        "pl_hold_cfg": W1_TABLES["ams_pl_placeholders"],
        "reply_result": handoff_inputs.get("reply_result"),
        "reply_cause": handoff_inputs.get("reply_cause"),
        "reply_text": handoff_inputs.get("reply_text"),
        "reply_to_testing": handoff_inputs.get("reply_to_testing"),
        "pl_classify_only": handoff_inputs.get("pl_classify_only"),
    })
    s00 = _exec_derive(W102_STEPS["s00_run_inputs"]["params"], s00_row)

    s02h = _exec_derive(W102_STEPS["s02h_ticket_state"]["params"], {
        "status": s02a_issue.get("status") or "",
        "ticket_monitor": s02a_issue.get("monitor_name") or "",
        "open_cfg": W1_TABLES["ams_open_statuses"],
        "ams_team": W1_TABLES["ams_monitors"],
        "conclusion_run": s00["conclusion_run"],
        "uc_unassigned": s00["uc_unassigned"],
    })

    vars_for_guards = {
        "assignee_team": handoff_inputs.get("assignee_team") or "",
        "reply_only": handoff_inputs.get("reply_only", False),
        "skip_narrative": handoff_inputs.get("skip_narrative", False),
        "evidence_ref": handoff_inputs.get("evidence_ref") or "",
        "evidence_files": handoff_inputs.get("evidence_files"),
        "s00_run_inputs": {"rows_derived": [s00]},
        "s02h_ticket_state": {"rows_derived": [s02h]},
    }
    s01_runs = _eval_guard(W102_STEPS["s01_mapping"]["guard"], vars_for_guards)
    pl_rows = (
        [
            r for r in W1_TABLES["ams_assignee_by_pl"]
            if r["project"] == handoff_inputs["project_key"] and r["pl"] == (s00["pl_first"] or "")
        ]
        if s01_runs else []
    )

    if edit_fields is None:
        edit_fields = [
            {"id": "customfield_10530", "allowed_values": [{"id": "31017", "value": "ICT2.1"}]},
            {"id": "customfield_11114", "schema_type": "user"},
            {"id": "customfield_10403", "schema_type": "date"},
        ]

    s02e_row = {k: None for k in W102_STEPS["s02e_transform"]["inputs"]["rows"][0]}
    s02e_row.update({
        "assignee": s00["assignee_in"] or "",
        "assignee_team": handoff_inputs.get("assignee_team") or "",
        "chain_map": W1_TABLES["ams_pl_chain"],
        "created": s02a_issue.get("created", "2026-11-30T10:00:00.000+0700"),
        "duedate_override": "",
        "edit_fields": edit_fields,
        "labels": None,
        "ticket_labels": s02a_issue.get("labels"),
        "tracking_cfg": W1_TABLES["ams_ticket_tracking_labels"],
        "monitor": handoff_inputs.get("monitor") or "",
        "pl": s00["pl_first"] or "",
        "priority": s02a_issue.get("priority") or "High",
        "project_key": handoff_inputs["project_key"],
        "team_assignee": "",
        "ticket_note": handoff_inputs.get("ticket_note") or "",
        "epic": "",
        "pl_all": s00["pl_all"] or "",
        "monitor_only": s00["monitor_only_run"],
        "fields_only_run": s00["fields_only_run"],
        "pl_rows": pl_rows,
        "pl_dropped": s00["pl_dropped"],
        "uc_unassigned": s00["uc_unassigned"],
        "ticket_monitor": s02a_issue.get("monitor_name") or "",
        "conclusion_lane": s02h["conclusion_lane"],
        "status_open": s02h["status_open"],
        "run_started": "2026-11-30T10:05:00+07:00",
        "will_confirm": s02h["status_open"],
        "confirmed_run": s00["confirmed_run"],
        "pl_classify": s00["pl_classify_run"],
        "no_conclusion": False,
        "nc_reason": "",
        "issue_type_to": "",
        "issue_type_now": s02a_issue.get("issuetype") or "Incident",
        "reply_result": handoff_inputs.get("reply_result"),
        "reply_cause": handoff_inputs.get("reply_cause"),
        "issue_key_in": handoff_inputs["issue_key"],
        "s02a_issue": s02a_issue,
    })
    s02e = _exec_derive(W102_STEPS["s02e_transform"]["params"], s02e_row)
    vars_for_guards["s02e_transform"] = {"rows_derived": [s02e]}

    s04_narr_runs = _eval_guard(W102_STEPS["s04_narrative"]["guard"], vars_for_guards)
    s04k_narr_runs = _eval_guard(W102_STEPS["s04k_conclusion_narrative"]["guard"], vars_for_guards)

    s04e = _exec_derive(W102_STEPS["s04e_comment_text"]["params"], {
        "assignee": (s02e["fields"].get("assignee") or {}).get("name") if isinstance(s02e["fields"], dict) else "",
        "assignee_placeholder": "{assignee}",
        "old_body": s02e["ticket_note_block"] or "",
        "team_comment": "",
        "uc_note": s02e["uc_unassigned_note"] or "",
        "nc_text": "",
        "existing_comments": s02a_issue.get("comments"),
    })
    vars_for_guards["s04e_comment_text"] = {"rows_derived": [s04e]}

    now_issue = s05cx_issue if s05cx_issue is not None else s02a_issue
    s05cz = _exec_derive(W102_STEPS["s05cz_actor"]["params"], {
        "key": handoff_inputs["issue_key"],
        "chosen": handoff_inputs.get("monitor") or "",
        "chosen_email": "monitor@mock.example",
        "card_monitor": s02a_issue.get("monitor_name") or "",
        "now_monitor": now_issue.get("monitor_name") or "",
        "now_email": now_issue.get("monitor_email") or "",
        "due": [],
        "problem": "",
        "now_issue": now_issue,
        "open_cfg": W1_TABLES["ams_open_statuses"],
        "from_uc_fallback": s02e["assignee_from_uc_fallback"],
        "planned_assignee": s02e["assignee_final"] or "",
        "planned_fields": s02e["fields"],
        "base_body": s04e["base_body"],
        "no_conclusion": False,
        "existing_comments": s02a_issue.get("comments"),
        "dup_comment": s04e["dup_comment"],
    })
    vars_for_guards["s05cz_actor"] = {"rows_derived": [s05cz]}

    return {
        "s00": s00, "s02h": s02h, "s01_runs": s01_runs, "s02e": s02e, "s04e": s04e, "s05cz": s05cz,
        "final_fields": s05cz["override_fields"] if s05cz["override_fields"] is not None else s02e["fields"],
        "guards": {
            "s01_mapping": s01_runs,
            "s04_narrative": s04_narr_runs,
            "s04k_conclusion_narrative": s04k_narr_runs,
            "s06ka_attach": _eval_guard(W102_STEPS["s06ka_jira_add_attachment"]["guard"], vars_for_guards),
            "s06kb_comment": _eval_guard(W102_STEPS["s06kb_jira_add_comment"]["guard"], vars_for_guards),
            "s06kc_update": _eval_guard(W102_STEPS["s06kc_jira_update_issue"]["guard"], vars_for_guards),
            "s07ka_confirm": _eval_guard(W102_STEPS["s07ka_jira_get_transitions"]["guard"], vars_for_guards),
            "s08k_reply_handoff": _eval_guard(W102_STEPS["s08k_reply_handoff"]["guard"], vars_for_guards),
        },
    }


def _fe_attr(p: str, name: str, val: str | None, unit: str | None = None) -> dict:
    return {
        "propertyName": p,
        "displayName": name,
        "unit": unit,
        "values": ([] if val is None else [{"displayValue": val, "value": val}]),
    }


def _pim_attr(p: str, name: str, val: str | None, unit: str | None = None, uname: str | None = None) -> dict:
    return {"propertyName": p, "propertyDisplayName": name, "value": val, "unit": unit, "name": uname}


def _make_cmp(
    *,
    channel: str = "web",
    fe_attrs: list[dict],
    sku_attrs: list[dict],
    img_pairs: list[dict] | None = None,
    pim_found: bool = True,
    text_no_link: str = "sai thong so",
) -> dict:
    fe_item = {"skuCode": "00905860", "groups": [{"groupName": "Thông số", "attributes": fe_attrs}]}
    sku_item = {"sku": "00905860", "attributeValues": sku_attrs} if pim_found else {}
    return _exec_derive(
        STEPS["s02e_spec_compare"]["params"],
        _base_s02e_row(
            channel=channel,
            go_images=(channel == "app"),
            app_image_count=(1 if channel == "app" else 0),
            img_pairs=img_pairs or [],
            fe_item=fe_item,
            sku_item=sku_item,
            text_no_link=text_no_link,
        ),
    )


def _resolve_s03f(s03d_out: dict, *, monitor_name: str | None = "70480", run_id: str = "run_0123456789abcdef", issue_key: str = "FADS-52876") -> dict:
    return _resolve_value(
        STEPS["s03f_handoff"]["params"]["handoff_inputs"],
        {
            "issue_key": issue_key, "project_key": "FADS", "issue_type": "Incident",
            "run_id": run_id,
            "s00a_jira_get_issue": {"issuetype": "Incident", "monitor_name": monitor_name},
            "s03d_ticket_note": {"rows_derived": [s03d_out]},
        },
        fail_loud=True,
    )


# ── 0. Pack version & authoring sync contract ─────────────────────────────────

def test_pack_versions_and_authoring_sync():
    assert W4_WF["version"] == "1.3.0"
    assert CONCL_TABLE["version"] == "1.3.0"  # #2176: INC-09.1 rows added
    spec_match_rows = [r for r in CONCL if r["use_case"] == "INC-02.2" and r["conclusion"] == "spec_match"]
    assert spec_match_rows == [{
        "use_case": "INC-02.2", "project": "FADS", "conclusion": "spec_match",
        "pl": "ICT2.1", "in_masterdata": True, "labels": [],
    }]
    auth_wf = W4_AUTH["workflows"][WF_ID]
    auth_tbl = next(t for t in W4_AUTH["pack"]["tables"] if t["name"] == "ams_w4_conclusions")
    assert auth_wf["version"] == "1.3.0" and auth_tbl["version"] == "1.3.0"
    assert auth_tbl.get("extends") is True
    assert [r for r in auth_tbl["rows"] if r["use_case"] == "INC-02.2"] == [
        r for r in CONCL if r["use_case"] == "INC-02.2"]


# ── 1. All 10 check_ids: routing, flags, and W1-02 declared inputs ────────────

ALL_10_ORACLES = [
    ("ticket_unreadable", None, None, False, False, ""),
    ("no_monitor", None, None, False, False, ""),
    ("manual_check", None, None, False, False, ""),
    ("need_input", "wf_ams_w1_04", True, False, False, ""),
    ("need_media", "wf_ams_w1_04", True, False, False, ""),
    ("product_unresolved", "wf_ams_w1_04", True, False, False, ""),
    ("lookup_error", "wf_ams_w1_04", True, False, False, ""),
    ("spec_mismatch", "wf_ams_w1_02", False, False, False, "ICT2.1"),
    ("spec_unchecked", "wf_ams_w1_02", False, False, False, ""),
    ("spec_match", "wf_ams_w1_02", True, True, True, "ICT2.1"),
]


@pytest.mark.parametrize("row_spec", ALL_10_ORACLES, ids=[r[0] for r in ALL_10_ORACLES])
def test_all_10_check_ids_routing_flags_and_declared_inputs(row_spec):
    cid, want_target, want_flag, want_reply_only, want_pl_classify, want_pl = row_spec
    vars_cid = {"s03a_detect": {"decisions": [{"check_id": cid}]}}
    g_w104 = _eval_guard(STEPS["s03e_reply_handoff"]["guard"], vars_cid)
    g_w102 = _eval_guard(STEPS["s03f_handoff"]["guard"], vars_cid)

    assert not (g_w104 and g_w102), f"{cid} triggered BOTH handoffs!"
    assert ("wf_ams_w1_04" if g_w104 else ("wf_ams_w1_02" if g_w102 else None)) == want_target

    out = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id=cid))
    assert out["handoff_skip_narrative"] is True
    assert out["handoff_reply_only"] is want_reply_only
    assert out["handoff_pl_classify_only"] is want_pl_classify
    assert out["handoff_pl"] == want_pl
    assert out["evidence_files"] == []

    if want_target == "wf_ams_w1_02":
        assert out["handoff_reply_to_testing"] is want_flag
        for key in ("handoff_reply_to_testing", "handoff_reply_only", "handoff_pl_classify_only", "handoff_skip_narrative"):
            assert isinstance(out[key], bool)
        resolved = _resolve_s03f(out)
        check_declared_inputs(W102_DEF, resolved)
        if cid in ("spec_mismatch", "spec_unchecked"):
            assert (resolved["reply_text"], resolved["reply_result"], resolved["reply_cause"]) == ("", "", "")
            assert (resolved["reply_only"], resolved["reply_to_testing"]) == (False, False)
    elif want_target == "wf_ams_w1_04":
        assert STEPS["s03e_reply_handoff"]["params"]["handoff_inputs"]["keep_status"] is True
        assert out["handoff_reply_to_testing"] is False
        assert out["reply_text"] == ""
        assert (out["reply_greeting"] == "") == (cid == "lookup_error")


def test_none_through_pandas_in_s03d_does_not_crash():
    row = {k: None for k in STEPS["s03d_ticket_note"]["inputs"]["rows"][0]}
    row.update({"check_id": "spec_match", "conclusions_cfg": CONCL, "project_key": "FADS", "n_compared": 2, "n_ok": 2})
    out = _exec_derive(STEPS["s03d_ticket_note"]["params"], row)
    assert "nan" not in out["reply_text"].lower() and "none" not in out["reply_text"].lower()
    assert out["reply_greeting"] == "Dear anh/chị,"
    assert "SKU —" in out["reply_text"] and "ảnh đính kèm" not in out["reply_text"]


# ── 2. W1-02 (1.55.1) Assignee / PL / Labels / Status / Start Date matrix ─────

@pytest.mark.parametrize("case_name,s02a_over,s05cx_over,want_assignee,want_lane,want_drop", [
    ("open_empty_assignee_assigns_monitor", {}, None, {"name": "70480"}, True, False),
    ("reopen_empty_assignee_assigns_monitor", {"status": "8. Re-Open"}, None, {"name": "70480"}, True, False),
    ("open_already_monitor_keeps", {"assignee_name": "70480", "assignee": "Monitor 70480"}, None, None, True, False),
    ("open_existing_other_keeps", {"assignee_name": "dev.cu01", "assignee": "Dev Cu"}, None, None, True, False),
    ("reopen_existing_dev_keeps", {"status": "8. Re-Open", "assignee_name": "dev.cu01"}, None, None, True, False),
    ("changed_during_approval_drops", {}, {"assignee_name": "dev.moi02"}, None, True, True),
    ("monitor_changed_during_approval_drops", {}, {"monitor_name": "66096", "monitor_email": "m66096@mock.example"}, None, True, True),
    ("monitor_cleared_during_approval_drops", {}, {"monitor_name": None, "monitor_email": None}, None, True, True),
    ("status_left_open_during_approval_drops", {}, {"status": "0. Pending"}, None, True, True),
    ("malformed_200_during_approval_drops", {}, {"key": "WRONG-1"}, None, True, True),
    ("monitor_outside_ams_no_conclusion_lane", {"monitor_name": "outsider99"}, None, None, False, False),
    ("existing_labels_preserved", {"labels": ["Urgent"]}, None, {"name": "70480"}, True, False),
])
def test_w102_spec_match_field_matrix(case_name, s02a_over, s05cx_over, want_assignee, want_lane, want_drop):
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id="spec_match"))
    s02a = _valid_issue(**s02a_over)
    s05cx = _valid_issue(**s05cx_over) if s05cx_over is not None else None
    res = _eval_w102_chain(_resolve_s03f(s03d, monitor_name=s02a.get("monitor_name")), s02a_issue=s02a, s05cx_issue=s05cx)

    assert res["s00"]["pl_classify_run"] is True
    assert res["s00"]["team_handover"] is False
    assert res["s00"]["uc_unassigned"] is True
    assert res["s00"]["confirmed_run"] is False
    assert res["s00"]["reply_ready"] is True
    assert res["s00"]["reply_keep_status"] is False
    assert res["guards"]["s01_mapping"] is False
    assert res["guards"]["s04_narrative"] is False and res["guards"]["s04k_conclusion_narrative"] is False
    assert res["guards"]["s06kb_comment"] is False and res["guards"]["s07ka_confirm"] is False
    assert res["s02h"]["conclusion_lane"] is want_lane and res["guards"]["s08k_reply_handoff"] is want_lane

    fields = res["final_fields"]
    assert "customfield_10403" not in fields and "customfield_10101" not in fields
    assert "DoanNT19" not in json.dumps(fields)
    assert fields.get("assignee") == want_assignee
    assert fields.get("customfield_10530") == [{"id": "31017"}]
    assert res["s05cz"]["drop_assignee"] is want_drop
    assert fields["labels"] == list(dict.fromkeys([*(s02a.get("labels") or []), "Oshin"]))


def test_w102_1_55_1_exact_comment_and_posted_dup_values_on_spec_match():
    bare_uc_key = "ket luan khong can chuyen doi du an: giao ams (monitor) theo doi, giu nguyen trang thai ticket."

    for is_empty_both in (False, True):
        s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
            CONCL, check_id="spec_match",
            evidence_ref="" if is_empty_both else "minio://ev/run_1.png",
            n_compared=0 if is_empty_both else 2,
            n_ok=0 if is_empty_both else 2,
            n_both_empty_named=1 if is_empty_both else 0,
            both_empty_named_text="Cổng Thunderbolt" if is_empty_both else "",
        ))
        tn = s03d["ticket_note"]
        assert tn != "" and len(tn) <= 3900
        assert tn.startswith("Requester báo: ") and "\nSKU: " in tn and "\nKết luận: " in tn
        if is_empty_both:
            assert "1 thông số requester nêu (Cổng Thunderbolt) hiện chưa có dữ liệu trên cả PIM portal và trang Web." in tn
        else:
            assert "Khớp 2/2 thông số giữa PIM portal và trang Web." in tn
        for bad in ("\r", "|", "[~", "{", "}", "run_0123456789abcdef"):
            assert bad not in tn

        hi = _resolve_s03f(s03d)
        res_v1 = _eval_w102_chain({**hi, "ticket_note": ""}, s02a_issue=_valid_issue())
        assert res_v1["s04e"]["base_body"] == "" and res_v1["s04e"]["body_key"] == ""  # #2774: no generic note

        res = _eval_w102_chain(hi, s02a_issue=_valid_issue())
        assert res["s02e"]["ticket_note_block"] == "\n\n" + tn
        # #2934: AMS sheet row 5 sentence first, then the note (stays on AgentOS, #2774)
        lead = res["s04e"]["lead"]
        assert lead.startswith("Nhờ ") and lead.endswith("giúp AMS case này ạ.")
        assert res["s04e"]["base_body"] == lead + "\n\n" + tn
        assert res["s04e"]["comment_body"] == lead + "\n\n" + tn
        assert res["s04e"]["body_key"] != bare_uc_key and "00907960" in res["s04e"]["body_key"]
        assert res["s05cz"]["override_comment"] is None and res["s05cz"]["posted_dup"] is False
        assert res["guards"]["s06kb_comment"] is False

        res_drop = _eval_w102_chain(
            hi, s02a_issue=_valid_issue(), s05cx_issue=_valid_issue(assignee_name="dev.moi02", assignee="Dev Moi")
        )
        # #2774: no post_uc_note on Jira; #2934: the AMS sheet row 5 sentence leads the comment
        assert res_drop["s05cz"]["override_comment"] == res_drop["s04e"]["lead"] + "\n\n" + tn
        assert res_drop["s05cz"]["posted_dup"] is False


def test_w102_approval_card_egress_candidates_and_business_keys_determinism():
    s03d_a = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match",
        reported_summary="sai [~admin] {color:red}|màn hình\r\n2", sku_label="00909675", n_compared=2, n_ok=2,
    ))
    s03d_a2 = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match",
        reported_summary="sai [~admin] {color:red}|màn hình\r\n2", sku_label="00909675", n_compared=2, n_ok=2,
    ))
    s03d_b = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match",
        reported_summary="sai [~admin] {color:red}|màn hình\r\n2", sku_label="00909999", n_compared=3, n_ok=3,
    ))
    for bad in ("\r", "|", "[~", "{", "}"):
        assert bad not in s03d_a["ticket_note"]
    assert s03d_a["ticket_note"] == s03d_a2["ticket_note"]

    bkeys = STEPS["s03f_handoff"]["params"]["business_keys"]
    assert "ticket_note" in bkeys
    assert same_business(_resolve_s03f(s03d_a, run_id="run_1"), _resolve_s03f(s03d_a2, run_id="run_2"), bkeys) is True
    assert same_business(_resolve_s03f(s03d_a, run_id="run_1"), _resolve_s03f(s03d_b, run_id="run_3"), bkeys) is False

    compiled_w1 = compile_workflows(W1_PACK, tenant="fptshop")
    w102_steps = compiled_w1["wf_ams_w1_02.fptshop"].definition["steps"]
    uc = "\n\nKết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại (AMS Monitor) và trạng thái ticket."
    cands = egress_candidates(
        w102_steps,
        "s05c_conclusion_approval",
        {
            "issue_key": "FADS-52876", "reply_only": True,
            "evidence_ref": "minio://ev/run_1.png", "evidence_files": [],
            "s00_run_inputs": {"rows_derived": [{"reply_ready": True, "fields_only_run": False, "transition_only_run": False, "assign_only_run": False, "chat_decided_run": False}]},
            "s02h_ticket_state": {"rows_derived": [{"conclusion_lane": True}]},
            "s02e_transform": {"rows_derived": [{"fields": {"customfield_10530": [{"value": "ICT2.1"}]}}]},
            "s04c_actor": {"rows_derived": [{"key": "FADS-52876", "monitor_email": "mon@mock.example"}]},
            "s04d_evidence_items": {"rows_derived": [{"evidence_items": [{"key": "FADS-52876", "monitor_email": "mon@mock.example", "ref": "minio://ev/run_1.png", "filename": "ev.png"}]}]},
            "s04e_comment_text": {"rows_derived": [{"comment_body": s03d_a["ticket_note"] + uc, "dup_comment": False}]},
        },
        _resolve,
        drop_settled=True,
    )
    c_kb = next(c for c in cands if c["step_id"].startswith("s06kb_jira_add_comment"))
    assert c_kb["conditional"] is True
    assert "00909675" in c_kb["arguments"]["comment_body"]
    assert "Khớp 2/2 thông số" in c_kb["arguments"]["comment_body"]


# ── 3. Dynamic evidence_conclusion (R-18) ─────────────────────────────────────

def test_dynamic_evidence_conclusion_across_channels_and_states():
    from reportlab.pdfbase.ttfonts import TTFont

    # Web-only missing_unit (FADS-52875 shape)
    out1 = _make_cmp(
        channel="web",
        fe_attrs=[_fe_attr("ram", "Dung lượng RAM", "36 GB"), _fe_attr("ssd", "Dung lượng SSD", "512")],
        sku_attrs=[_pim_attr("ram", "Dung lượng RAM", "36", "1", "GB"), _pim_attr("ssd", "Dung lượng SSD", "512", "1", "GB")],
    )
    assert out1["evidence_conclusion"] == (
        "Lệch 1/2 thông số giữa PIM portal và trang Web (Web thiếu đơn vị) "
        "— gán PL ICT2.1 (WebFPTShop, CMS, OmniSupport)"
    )
    assert "App" not in out1["evidence_conclusion"] and "PIM chưa có giá trị" not in out1["evidence_conclusion"]

    # Web be_missing
    out2 = _make_cmp(
        channel="web",
        fe_attrs=[_fe_attr("ram", "Dung lượng RAM", "16 GB"), _fe_attr("pin", "Pin", "5000 mAh")],
        sku_attrs=[_pim_attr("ram", "Dung lượng RAM", "16", "1", "GB")],
    )
    assert out2["evidence_conclusion"] == (
        "Lệch 1/2 thông số giữa PIM portal và trang Web (PIM chưa có giá trị) "
        "— gán PL ICT2.1 (WebFPTShop, CMS, OmniSupport)"
    )

    # Web mixed 4 mismatch types
    out3 = _make_cmp(
        channel="web",
        fe_attrs=[
            _fe_attr("a", "Thông số A", None), _fe_attr("b", "Thông số B", "10 GB", "GB"),
            _fe_attr("c", "Thông số C", "500 W"), _fe_attr("d", "Thông số D", "Có"),
        ],
        sku_attrs=[
            _pim_attr("a", "Thông số A", "100"), _pim_attr("b", "Thông số B", "10", "1", "GB"),
            _pim_attr("c", "Thông số C", "600 W"),
        ],
    )
    assert out3["evidence_conclusion"] == (
        "Lệch 4/4 thông số giữa PIM portal và trang Web "
        "(Web không hiển thị; Web lặp đơn vị; Web khác PIM; PIM chưa có giá trị) "
        "— gán PL ICT2.1 (WebFPTShop, CMS, OmniSupport)"
    )

    # App image-only mismatch
    out4 = _make_cmp(
        channel="app",
        fe_attrs=[_fe_attr("ram", "Dung lượng RAM", "16 GB")],
        sku_attrs=[_pim_attr("ram", "Dung lượng RAM", "16", "1", "GB")],
        img_pairs=[{"label": "Dung lượng RAM", "value": "8 GB", "readable": True, "fl": "dung luong ram", "file": "a.png"}],
        text_no_link="tren app sai dung luong ram",
    )
    assert out4["evidence_conclusion"] == (
        "Lệch 1/1 thông số giữa PIM portal và ảnh App (Ảnh App khác PIM) "
        "— gán PL ICT2.1 (WebFPTShop, CMS, OmniSupport)"
    )

    # App mixed Web + App + unchecked
    out5 = _make_cmp(
        channel="app",
        fe_attrs=[_fe_attr("ram", "Dung lượng RAM", "8 GB"), _fe_attr("pin", "Dung lượng pin", "5000 mAh"), _fe_attr("cpu", "CPU", "M3")],
        sku_attrs=[_pim_attr("ram", "Dung lượng RAM", "16", "1", "GB"), _pim_attr("pin", "Dung lượng pin", "5000", "2", "mAh"), _pim_attr("cpu", "CPU", "M3")],
        img_pairs=[
            {"label": "Dung lượng pin", "value": "4000 mAh", "readable": True, "fl": "dung luong pin", "file": "a.png"},
            {"label": "CPU", "value": "", "readable": False, "fl": "cpu", "file": "a.png"},
        ],
        text_no_link="tren app sai thong so",
    )
    assert out5["evidence_conclusion"] == (
        "Lệch 2/3 thông số giữa PIM portal và trang Web và ảnh App "
        "(Web khác PIM; Ảnh App khác PIM), còn 1 thông số chưa đối chiếu được "
        "— gán PL ICT2.1 (WebFPTShop, CMS, OmniSupport)"
    )

    match_web = _make_cmp(channel="web", fe_attrs=[_fe_attr("pw", "Công suất", "70 W")], sku_attrs=[_pim_attr("pw", "Công suất", "70", "1", "W")])
    unc_web = _make_cmp(channel="web", fe_attrs=[_fe_attr("pw", "Công suất", "70 W")], sku_attrs=[], pim_found=False)
    match_app = _make_cmp(
        channel="app", fe_attrs=[_fe_attr("pw", "Công suất", "70 W")], sku_attrs=[_pim_attr("pw", "Công suất", "70", "1", "W")],
        img_pairs=[{"label": "Công suất", "value": "70 W", "readable": True, "fl": "cong suat", "file": "a.png"}],
    )
    unc_app = _make_cmp(channel="app", fe_attrs=[_fe_attr("pw", "Công suất", "70 W")], sku_attrs=[], pim_found=False)
    assert match_web["evidence_conclusion"] == "Thông số trên trang Web khớp dữ liệu PIM portal — phản hồi Requester"
    assert unc_web["evidence_conclusion"] == "Chưa đối chiếu được 1/1 thông số giữa PIM portal và trang Web (chưa ghi nhận lệch) — cần kiểm tay"
    reg = set(TTFont("r", str(ASSETS / "NotoSans-Regular.ttf")).face.charToGlyph)
    bld = set(TTFont("b", str(ASSETS / "NotoSans-Bold.ttf")).face.charToGlyph)
    for res_cmp in (out1, out2, out3, out4, out5, match_web, unc_web, match_app, unc_app):
        txt = res_cmp["evidence_conclusion"]
        assert not [ch for ch in txt if ord(ch) not in reg or ord(ch) not in bld], txt
        for bad in ("aegis", "↔", "→", "⇒", "Bước"):
            assert bad not in txt


# ── 4. Verbatim spec_match comments (R-19 / R-21) & markup sanitization ───────

def test_verbatim_spec_match_and_all_named_empty_through_w104():
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match", reporter_name="toaind1",
        sku_label="00907960", reported_summary="Kích thước, Công suất", n_compared=2, n_ok=2, named_rows_n=2,
    ))
    w104 = _eval_w104({
        "issue_key": "FADS-52876", "result": s03d["reply_result"], "cause": s03d["reply_cause"],
        "requester_action": s03d["reply_action"], "greeting": s03d["reply_greeting"],
        "keep_status": False, "reply_body": s03d["reply_text"],
    })
    assert (w104["ready"], w104["leaks"], w104["keep_status_run"]) == (1, [], False)
    assert w104["reply_text"] == (
        "Dear anh/chị [~toaind1],\n"
        "Kết quả: Thông số SKU 00907960 trên trang Web khớp dữ liệu PIM portal.\n"
        "Requester báo: Kích thước, Công suất\n"
        "Đã đối chiếu 2 thông số: 2 khớp. Chi tiết trong ảnh đính kèm.\n\n"
        "Anh/chị làm mới trang sản phẩm rồi kiểm tra lại; nếu vẫn sai, vui lòng mở lại ticket "
        "(hoặc nhờ Monitor/AMS hỗ trợ mở lại nếu không thao tác được) và gửi kèm ảnh chụp màn hình, "
        "link cùng mã SKU để hệ thống kiểm tra lại."
    )

    s03d_no_ev = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match", reporter_name="toaind1", evidence_ref="",
    ))
    assert "ảnh đính kèm" not in s03d_no_ev["reply_text"]

    s03d_empty = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match", reporter_name="toaind1", evidence_ref="",
        sku_label="00905860", n_compared=0, n_ok=0, named_rows_n=0, n_both_empty_named=1,
        both_empty_named_text="Cổng Thunderbolt", reported_summary="Cổng Thunderbolt",
    ))
    assert (s03d_empty["handoff_reply_only"], s03d_empty["handoff_reply_to_testing"], s03d_empty["handoff_pl_classify_only"], s03d_empty["handoff_pl"]) == (True, True, True, "ICT2.1")
    w104_empty = _eval_w104({
        "issue_key": "FADS-52876", "result": s03d_empty["reply_result"], "cause": s03d_empty["reply_cause"],
        "requester_action": s03d_empty["reply_action"], "greeting": s03d_empty["reply_greeting"],
        "keep_status": False, "reply_body": s03d_empty["reply_text"],
    })
    assert (w104_empty["ready"], w104_empty["leaks"], w104_empty["keep_status_run"]) == (1, [], False)
    assert w104_empty["reply_text"] == (
        "Dear anh/chị [~toaind1],\n"
        "Kết quả: Thông số Cổng Thunderbolt của SKU 00905860 hiện chưa có dữ liệu trên cả PIM portal và trang Web.\n"
        "Requester báo: Cổng Thunderbolt\n"
        "Cả hai hệ thống đều chưa có dữ liệu cho thông số này nên trang sản phẩm không hiển thị.\n\n"
        "Nếu sản phẩm cần bổ sung thông số này, anh/chị cập nhật trên PIM portal hoặc gửi thông số chuẩn "
        "kèm mở lại ticket (hoặc nhờ Monitor/AMS hỗ trợ mở lại nếu không thao tác được) để hệ thống kiểm tra lại."
    )


@pytest.mark.parametrize("sku,channel_label,rep,exp_scope,empty_both,want_ch", [
    ("00907960", "Web", "Kích thước, Công suất", "", False, "trang Web"),
    ("00905860", "Web", "RAM, Ổ cứng", "nhóm Bộ nhớ & Lưu trữ", False, "trang Web"),
    ("00921807", "App (ảnh requester)", "Pin, Sạc nhanh", "", False, "ứng dụng App"),
    ("00921807", "App (ảnh requester)", "Cổng Thunderbolt", "", True, "ứng dụng App"),
    ("00905860", "Web", "Cổng Thunderbolt", "", True, "trang Web"),
    ("máy đổi trả (SKU gốc 00901234)", "Web", "Bảo hành", "", False, "trang Web"),
])
def test_multi_sku_channel_blank_lines_status_pattern_and_length(sku, channel_label, rep, exp_scope, empty_both, want_ch):
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match", sku_label=sku, channel_label=channel_label,
        reported_summary=rep, expanded_scope=exp_scope,
        evidence_ref="" if empty_both else "minio://ev/run_x.png",
        n_compared=0 if empty_both else 4, n_ok=0 if empty_both else 4,
        n_both_empty_named=1 if empty_both else 0, both_empty_named_text=rep if empty_both else "",
    ))
    txt = s03d["reply_text"]
    assert not txt.startswith("\n") and not txt.endswith("\n") and "\n\n\n" not in txt
    assert len(txt) < 1700 and "mở lại ticket" in txt
    assert want_ch in s03d["match_note"] and "App (ảnh requester)" not in s03d["match_note"]
    w104 = _eval_w104({
        "issue_key": "FADS-1", "result": s03d["reply_result"], "cause": s03d["reply_cause"],
        "requester_action": s03d["reply_action"], "greeting": s03d["reply_greeting"],
        "keep_status": False, "reply_body": txt,
    })
    assert (w104["ready"], w104["leaks"]) == (1, []) and w104["reply_text"] == txt


def test_markup_sanitization_and_em_dash_for_empty():
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match", reporter_name="bad user[~admin]",
        reporter="Tên [~DoanNT19] | {color:red}X{color}",
        reported_summary="RAM [~DoanNT19] | {code}rm -rf{code}\nFake line",
        expanded_scope="nhóm {panel}A|B[~x]", sku_label="",
    ))
    for bad in ("[~DoanNT19]", "[~admin]", "[~x]", "|", "{", "}"):
        assert bad not in s03d["reply_text"] and bad not in s03d["ticket_note"]
    assert "SKU —" in s03d["reply_text"]
    assert _eval_w104({"issue_key": "FADS-1", "reply_body": s03d["reply_text"], "keep_status": False})["ready"] == 1
    cmp_m = _make_cmp(
        channel="web",
        fe_attrs=[_fe_attr("a", "Tên [~u]|{x}\r\n1", None)],
        sku_attrs=[_pim_attr("a", "Tên [~u]|{x}\r\n1", "val|{y}[~z]\n2")],
    )
    row0 = cmp_m["mis_clean"][0]
    assert row0["fe"] == "—"
    for bad in ("\r", "\n", "|", "[~", "{", "}"):
        assert bad not in row0["name"] and bad not in row0["pim"]


# ── 5. Length & expression budgets (R-20) ─────────────────────────────────────

def test_length_and_expression_budgets_including_120_specs_and_w104_cliff():
    mis_lines = [f"|Thông số lệch {i}|{'A'*100}|{'B'*100}|Web khác PIM|" for i in range(30)]
    unc_lines = [f"- Chưa đối chiếu {i}: PIM «—», Web «{'C'*80}» — Chưa đối chiếu được." for i in range(20)]
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_mismatch", n_compared=60, n_ok=10, n_mismatch=30, n_unchecked=20,
        table_lines=mis_lines, unchecked_item_lines=unc_lines,
        reported_summary="R" * 400, expanded_scope="E" * 400,
        summary_line="Đã đối chiếu 60 thông số: 10 khớp, 30 lệch, 20 chưa đối chiếu được.",
    ))
    note = s03d["ticket_note"]
    assert len(note) <= 3900
    assert "Kết luận: Lệch 30/60 thông số giữa PIM portal và trang Web, còn 20 thông số chưa đối chiếu được (PL ICT2.1)." in note
    w102 = _eval_w102_chain(_resolve_s03f(s03d, issue_key="FADS-999"), s02a_issue=_valid_issue(key="FADS-999"))
    assert "đã cắt" not in w102["s02e"]["ticket_note_block"]
    assert w102["s04e"]["comment_body"] == w102["s04e"]["lead"] + "\n\n" + note   # #2934 lead first

    assert _eval_w104({"issue_key": "FADS-1", "reply_body": "A" * 10000, "keep_status": False})["ready"] == 1
    assert _eval_w104({"issue_key": "FADS-1", "reply_body": "A" * 10001, "keep_status": False})["ready"] == 0

    s03d_max = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_match", reported_summary="X" * 500, expanded_scope="Y" * 500,
        sku_label="Z" * 300, default_note="D" * 300, typed_note="T" * 300, reporter_name="a" * 64,
    ))
    assert len(s03d_max["reply_text"]) <= 1800 < 3900 < 10000
    assert _eval_w104({"issue_key": "FADS-1", "reply_body": s03d_max["reply_text"], "keep_status": False})["ready"] == 1

    for step_id in ("s02e_spec_compare", "s03d_ticket_note"):
        for d in STEPS[step_id]["params"]["derivations"]:
            assert len(d["expr"]) < 4000, f"{step_id}.{d['as']} expr too long: {len(d['expr'])}"

    fe_attrs = [_fe_attr(f"p{i}", f"Thông số {i}", f"{i} W" if i < 100 else f"{i + 1} W") for i in range(120)]
    pim_attrs = [_pim_attr(f"p{i}", f"Thông số {i}", f"{i}", "1", "W") for i in range(120)]
    out120 = _exec_derive(STEPS["s02e_spec_compare"]["params"], _base_s02e_row(
        channel="web",
        fe_item={"skuCode": "00909999", "groups": [{"groupName": "Chung", "attributes": fe_attrs}]},
        sku_item={"sku": "00909999", "attributeValues": pim_attrs},
    ))
    assert (out120["n_compared"], out120["n_ok"], out120["n_mismatch"]) == (120, 100, 20)
    assert out120["evidence_conclusion"] == (
        "Lệch 20/120 thông số giữa PIM portal và trang Web "
        "(Web khác PIM) — gán PL ICT2.1 (WebFPTShop, CMS, OmniSupport)"
    )
