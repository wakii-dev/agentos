"""#2054 — INC-03.1 after the TADS-66903 / TADS-66931 runs (spec ams-inc-03-1-aegis).

Offline, no DB: the pack's own expressions run through ``specs.expr_engine`` (as the
``column_derive`` op runs them) and its guards through ``specs.guard``.

1. ``ams_use_case_fields.monitor_only`` (DATA, not an ``if`` on a use-case code): W1-01 hands
   W1-02 the Monitor only, W1-02 does not read ``ams_assignee_by_pl`` and writes no PL / due date;
   #2157: it writes the Monitor as Assignee (and as the Monitor field) until the use case's own
   hand-off after its conclusion writes PL, due date and the responsible person.
2. INC-03.1 reads the ticket / images with the owner's credential (per-workflow override),
   only the RSA reads keep the Monitor's SSO — see test_s3_w2_inc031_pack.py.
4. A failed attachment download is ``fetch_failed``, never "ảnh không đọc được".
6. W1-04 replies only from real conclusion fields; empty / internal status ⇒ no card, no
   comment, no transition.

Red when reverted: each test below.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_step, resolved_spec

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W2_OVERLAY = PACKS / "authoring/ams-w2-order-payment-investigation.json"
INC031 = "wf_ams_inc_03_1"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(path: Path, wf_id: str) -> dict:
    return next(w for w in _load(path)["workflows"] if w["id"] == wf_id)


def _raw_steps(path: Path, wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(path, wf_id)["definition"]["steps"]}


def _steps(path: Path, wf_id: str) -> dict[str, dict]:
    return {sid: effective_step(s) for sid, s in _raw_steps(path, wf_id).items()}


def _table(name: str) -> list[dict]:
    return next(t["rows"] for t in _load(W1)["tables"] if t["name"] == name)


def _derive(step: dict, row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    # A step's CONSTANT row inputs (no template ref) reach it at run time; the caller's row
    # only supplies the template ones (#2426: concluded_checks / unpaid_checks are data).
    rows = (step.get("inputs") or {}).get("rows")
    const = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
    col = {k: v for k, v in const.items() if not (isinstance(v, str) and "${" in v)}
    col.update(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


# ── 1. monitor_only: W1-01 → W1-02 without PL / Assignee ──────────────────────

def _w1_01_fields(use_case: str, ticket_pl="", monitor="") -> dict:
    route = next(r["workflow_id"] for r in _table("ams_use_case_routes")
                 if r["use_case"] == use_case)
    return _derive(_steps(W1, "wf_ams_w1_01")["s07d_fields"],
                   {"key": "TADS-1", "project_key": "TADS", "use_case": use_case,
                    "route": route, "ticket_monitor": monitor, "ticket_pl": ticket_pl,
                    "fields_cfg": _table("ams_use_case_fields")})


def test_the_monitor_only_flag_is_data_on_the_use_case_row():
    rows = {(r["project"], r["use_case"]): r for r in _table("ams_use_case_fields")}
    assert rows[("TADS", "INC-03.1")]["monitor_only"] is True
    assert rows[("TADS", "SR-10.1")]["monitor_only"] is False
    # generic: no use-case code in the W1-01 / W1-02 expressions that read the flag
    for wf, sid in (("wf_ams_w1_01", "s07d_fields"), ("wf_ams_w1_02", "s00_run_inputs")):
        step = _raw_steps(W1, wf)[sid]  # bound usage: rules live in the library spec
        text = json.dumps(step if "params" in step else resolved_spec(step), ensure_ascii=False)
        assert "monitor_only" in text and "INC-03.1" not in text


def test_a_monitor_only_ticket_hands_w1_02_no_pl_and_no_assignee():
    """TADS-66903: the creator picked a PL; before #2054 W1-01 kept it and W1-02 wrote it
    with an Assignee before INC-03.1 concluded."""
    got = _w1_01_fields("INC-03.1", ticket_pl=["PL1.2"], monitor="")
    assert got["monitor_only"] is True
    assert (got["pl"], got["assignee"], got["assignee_from_monitor"]) == ("", "", False)
    assert got["pl_source"].startswith("chỉ gắn Monitor lúc quét")
    hand = _steps(W1, "wf_ams_w1_01")["s07e_fields_handoff"]["params"]["handoff_inputs"]
    assert hand["monitor_only"] == "${s07d_fields.rows_derived.0.monitor_only}"
    # #2451: #2380 (9a4b335b) — PL hand-off goes through s07g_chat_decided.pl_hand
    assert hand["pl"] == "${s07g_chat_decided.rows_derived.0.pl_hand}"


def test_a_row_without_the_flag_keeps_pl_and_assignee_as_before():
    got = _w1_01_fields("SR-10.1", ticket_pl=["PL3. Bán hàng"], monitor="66096")
    assert got["monitor_only"] is False
    assert got["pl"] == "PL3. Bán hàng" and got["assignee"] == "66096"
    assert got["assignee_from_monitor"] is True


def _w1_02_inputs(**kw) -> dict:
    row = {"issue_key": "TADS-1", "monitor": "39668", "assignee": "", "duedate": "",
           "labels": None, "fields_only": True, "handoff_parent": "run_p",
           "assignee_from_monitor": "True", "pl": "PL1.2", "monitor_only": ""}
    row.update(kw)
    return _derive(_steps(W1, "wf_ams_w1_02")["s00_run_inputs"], row)


#: s02e columns the date op computes (the offline run takes ``due_date`` preset instead)
DATE_COLUMNS = {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}
EDIT_FIELDS = [{"id": "customfield_10530", "allowed_values": [{"id": "10", "value": "PL1.2"}]},
               {"id": "customfield_11114"}]
RULE_DUE = "2026-11-20"
PL_PERSON = {"assignee": "TrungTM7", "assignee_role": "Dev phụ trách Mẫu – TADS"}


def _s02e(monitor_only, *, monitor="39668", pl="PL1.2", labels=None, duedate="",
          pl_rows=None, assignee_team="", team_assignee="") -> dict:
    """W1-02 ``s02e_transform`` on one run: the row is built from ``s00_run_inputs`` as the
    pack wires it (a ``monitor_only`` run has no PL there), the date op's columns are replaced
    by ``due_date`` = the override or :data:`RULE_DUE`."""
    from services.runtime.specs.expr_engine import evaluate

    s00 = _w1_02_inputs(monitor_only=monitor_only, monitor=monitor, pl=pl, labels=labels,
                        duedate=duedate, assignee_from_monitor="")
    col = {"issue_key_in": "TADS-1",
           "s02a_issue": {"key": "TADS-1", "status": "0. OPEN", "summary": "Ticket mau",
                          "created": "2026-10-20T09:15:00.000+0700", "issuetype": "Incident",
                          "assignee": None, "monitor_name": monitor},
           "assignee": s00["assignee_in"] or "", "assignee_team": assignee_team,
           "chain_map": [], "edit_fields": EDIT_FIELDS, "labels": s00["labels_in"],
           "monitor": monitor, "pl": s00["pl_first"], "pl_all": s00["pl_all"],
           "project_key": "TADS", "team_assignee": team_assignee, "ticket_note": "",
           "epic": "", "pl_rows": pl_rows or [], "monitor_only": s00["monitor_only_run"],
           "will_confirm": False,
           "duedate_override": s00["duedate_in"] or "", "due_date": s00["duedate_in"] or RULE_DUE}
    for d in _steps(W1, "wf_ams_w1_02")["s02e_transform"]["params"]["derivations"]:
        if d["as"] not in DATE_COLUMNS:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _s02f(s02e: dict, pl_rows=None) -> dict:
    return _derive(_steps(W1, "wf_ams_w1_02")["s02f_assignee_line"],
                   {"assignee_given": s02e["assignee"], "fields": s02e["fields"],
                    "pl_rows": pl_rows or [], "team_given": s02e["team_given"],
                    "team_role": "", "monitor_only_on": s02e["monitor_only_on"]})


def test_w1_02_monitor_only_reads_no_masterdata_and_s00_hands_no_pl_or_assignee():
    steps = _steps(W1, "wf_ams_w1_02")
    off = _w1_02_inputs(monitor_only=True)
    assert off["monitor_only_run"] is True
    assert off["assignee_in"] is None and off["pl_first"] == "" and off["pl_all"] == ""
    assert _guard(steps["s01_mapping"]["guard"],
                  {"assignee_team": None, "s00_run_inputs": {"rows_derived": [off]}}) is False
    # the same hand-off without the flag still maps PL → assignee (W1-02 1.12.4 behaviour)
    on = _w1_02_inputs()
    assert on["monitor_only_run"] is False
    assert on["assignee_in"] == "39668" and on["pl_first"] == "PL1.2"
    assert _guard(steps["s01_mapping"]["guard"],
                  {"assignee_team": None, "s00_run_inputs": {"rows_derived": [on]}}) is True


def test_w1_02_monitor_only_fields_carry_the_monitor_only():
    """#2157: the scan run writes the Monitor as Monitor AND as Assignee, no PL, no due date."""
    step = _steps(W1, "wf_ams_w1_02")["s02e_transform"]
    assert step["inputs"]["rows"][0]["monitor_only"] == \
        "${s00_run_inputs.rows_derived.0.monitor_only_run}"
    col = _s02e(True)
    assert col["fields"] == {"assignee": {"name": "39668"},
                             "customfield_11114": {"name": "39668"}}
    assert col["due_write"] == "" and col["due_date"] == "2026-11-20"   # computed, not written
    assert col["note_pl"].startswith("chỉ gắn Monitor lúc quét")   # said, not silent
    assert col["skip_note"].startswith("chỉ gắn Monitor lúc quét")
    assert "Assignee = Monitor" in col["note_pl"] and "Hạn xử lý" in col["note_pl"]


# ── 1b. monitor_only: labels + Monitor + Assignee, no PL / due date (#2157), no transition ──

TRANSITION_STEPS = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")


def _ticket_state(status: str) -> dict:
    """``s02h_ticket_state`` (#2160) on the ticket read: the Open group from its table."""
    from services.runtime.executor import _resolve_value

    step = _steps(W1, "wf_ams_w1_02")["s02h_ticket_state"]
    vars_ = {"table": {t["name"]: t["rows"] for t in _load(W1)["tables"]},
             "s02a_jira_get_issue": {"status": status, "monitor_name": "39668"}}
    row = _resolve_value(step["inputs"]["rows"][0], vars_, fail_loud=True)
    return {"rows_derived": [_derive(step, row)]}


def _transition_vars(monitor_only: bool, status: str = "0. OPEN") -> dict:
    return {"s02a_jira_get_issue": {"status": status},
            "s02h_ticket_state": _ticket_state(status),
            "s00_run_inputs": {"rows_derived": [_w1_02_inputs(monitor_only=monitor_only)]},
            "s07b_transition": {"matched": [{"id": "161"}]},
            "s02e_transform": {"rows_derived": [{"fields": {"duedate": "2026-11-20"}}]}}


def test_w1_02_monitor_only_does_not_transition_the_ticket():
    """B 2026-11-13 (#2054): at scan time the ticket keeps its status (no '1. Confirm');
    the transition belongs to the hand-off after INC-03.1's conclusion."""
    steps = _steps(W1, "wf_ams_w1_02")
    for monitor_only, want in ((True, False), (False, True)):
        vars_ = _transition_vars(monitor_only)
        assert {sid: _guard(steps[sid]["guard"], vars_) for sid in TRANSITION_STEPS} == \
            {sid: want for sid in TRANSITION_STEPS}, monitor_only
    # a skipped transition under monitor_only is expected, not a degraded run
    unless = steps["s07c_jira_transition"]["degrade_when_skipped"]["unless"]
    assert _guard(unless, _transition_vars(True)) is True
    assert _guard(unless, _transition_vars(False)) is False
    # a non-open ticket still keeps its status and says why, as before
    assert _guard(steps["s07c_jira_transition"]["guard"],
                  _transition_vars(False, status="1. Confirm")) is False


def test_w1_02_monitor_only_writes_labels_monitor_and_assignee_but_no_due_date():
    """#2157 (reverses B 2026-11-13 for the due date): the scan run keeps writing the labels and
    the Monitor and now also the Assignee, but not the due date — even one AMS typed."""
    steps = _steps(W1, "wf_ams_w1_02")
    col = _s02e(True, labels=["Data_Bravo"], duedate="2026-11-20")
    assert "duedate" not in col["fields"] and col["due_write"] == ""
    assert col["fields"] == {"labels": ["Data_Bravo"], "assignee": {"name": "39668"},
                             "customfield_11114": {"name": "39668"}}
    vars_ = {**_transition_vars(True),
             "s02e_transform": {"rows_derived": [{"fields": col["fields"]}]}}
    assert _guard(steps["s06c_jira_update_issue"]["guard"], vars_) is True
    assert "monitor_only" not in steps["s06c_jira_update_issue"]["guard"]
    got = _w1_02_inputs(monitor_only=True, labels=["Data_Bravo"], duedate="2026-11-20")
    assert got["labels_in"] == ["Data_Bravo"] and got["duedate_in"] == "2026-11-20"
    assert got["monitor_in"] == "39668"


@pytest.mark.parametrize("monitor", ["", "a b", "x", "a/b"])
def test_w1_02_monitor_only_without_a_valid_monitor_assigns_nobody(monitor):
    """No guess: an empty / malformed Monitor is no Assignee (and no Monitor field)."""
    col = _s02e(True, monitor=monitor, labels=["Data_Bravo"])
    assert col["monitor_user"] == "" and col["assignee_final"] == ""
    assert col["fields"] == {"labels": ["Data_Bravo"]}


def test_w1_02_monitor_only_assigns_the_monitor_whatever_the_pl_masterdata_says():
    """The Monitor is read from the run input, not from ``ams_assignee_by_pl``: a PL person (or
    a project with no PL row at all) never changes the scan run's Assignee."""
    for rows in ([PL_PERSON], []):
        assert _s02e(True, pl_rows=rows)["fields"]["assignee"] == {"name": "39668"}


def test_w1_02_a_conclusion_run_sets_pl_due_date_and_the_responsible_assignee():
    """R-12: the same row as the scan run, only without the flag ⇒ PL + due date + the person
    of the PL (not the Monitor) — the branch is the flag alone."""
    row = {"pl_rows": [PL_PERSON], "labels": ["Data_Bravo"], "duedate": ""}
    scan, conclusion = _s02e(True, **row), _s02e(False, **row)
    assert set(scan["fields"]) == {"labels", "assignee", "customfield_11114"}
    assert conclusion["fields"] == {
        "duedate": RULE_DUE, "labels": ["Data_Bravo"], "assignee": {"name": "TrungTM7"},
        "customfield_10530": [{"id": "10"}], "customfield_11114": {"name": "39668"}}
    assert conclusion["due_write"] == RULE_DUE and not conclusion["monitor_only_on"]
    # a typed due date wins over the rule on a conclusion run, as before
    assert _s02e(False, duedate="2026-12-01")["fields"]["duedate"] == "2026-12-01"


def test_w1_02_a_conclusion_run_by_team_assigns_the_team_person_not_the_monitor():
    got = _s02e(False, assignee_team="ict", team_assignee="VanLTB8")
    assert got["fields"]["assignee"] == {"name": "VanLTB8"} and got["fields"]["duedate"]
    # no person for the PL (several SMs): no Assignee is sent, the scan run's Monitor stays
    many = _s02e(False, pl_rows=[PL_PERSON, {"assignee": "KhiemHT"}])
    assert "assignee" not in many["fields"]


def test_w1_02_the_comment_says_what_was_written():
    """R-13: no due date / source claimed that the run did not write."""
    steps = _steps(W1, "wf_ams_w1_02")
    line = steps["s02f_assignee_line"]
    assert line["inputs"]["rows"][0]["monitor_only_on"] == \
        "${s02e_transform.rows_derived.0.monitor_only_on?}"
    scan = _s02f(_s02e(True))
    assert scan["assignee_written"] == "39668"
    assert scan["assignee_source"] == "Monitor của ticket lúc quét, chờ kết luận"
    conclusion = _s02f(_s02e(False, pl_rows=[PL_PERSON]), [PL_PERSON])
    assert conclusion["assignee_written"] == "TrungTM7"
    assert conclusion["assignee_source"] == PL_PERSON["assignee_role"]
    # #2335 (R-5 / R-6): the due date the run wrote is on the card, no longer on the comment
    plan = next(d for d in steps["s02e_transform"]["params"]["derivations"]
                if d["as"] == "card_plan_note")["expr"]
    assert "' · Hạn xử lý: ' + (cell_text(col['due_write']) or 'chưa ghi')" in plan
    assert "col['due_date']" not in plan
    assert "Hạn xử lý" not in steps["s06b_jira_add_comment"]["params"]["comment_body"]


def test_w1_02_the_scan_branch_holds_no_use_case_code():
    """G0 inv. 3: the flag is data (ams_use_case_fields); no mapping by use case here."""
    steps = _steps(W1, "wf_ams_w1_02")
    for sid in ("s00_run_inputs", "s02e_transform", "s02f_assignee_line"):
        assert re.search(r"\b(?:INC|SR)-\d", json.dumps(steps[sid], ensure_ascii=False)) is None


def test_w1_02_declares_the_monitor_only_input_and_the_versions_moved():
    from services.runtime.triggers.targets import check_declared_inputs

    w2 = _wf(W1, "wf_ams_w1_02")
    item = next(i for i in w2["definition"]["inputs"] if i["name"] == "monitor_only")
    assert (item["type"], item["required"], item["handoff_only"]) == ("boolean", False, True)
    check_declared_inputs(w2["definition"], {
        "issue_key": "TADS-1", "project_key": "TADS", "issue_type": "Incident", "pl": "",
        "epic": "", "monitor": "", "assignee": "", "fields_only": True,
        "assignee_from_monitor": False, "monitor_only": True})
    versions = {w["id"]: w["version"] for w in _load(W1)["workflows"]}
    # #2160: W1-01 1.42.0 + W1-02 1.20.0 (Monitor re-assign, PL placeholders, open statuses)
    assert (versions["wf_ams_w1_01"], versions["wf_ams_w1_02"], versions["wf_ams_w1_04"]) == (
        "1.114.0", "1.65.0", "1.15.0")  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (ams_required_fields 1.5.0, INC-24.1 rows); #2634: W1-04 1.14.1 (transition by target status); #2576: W1-01 1.84.0 (re-read before ask, CSKH refusal); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2535: W1-02 1.51.0 (issue_type_to); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2454: W1-02 1.43.2 (reply_greeting); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2377: W1-01 1.60.4 (SR-24.01 image row, ghép ci); #2443: W1-02 Start Date; #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420: W1-01 1.60.0 (s08d image shrink); #2413 R-11: W1-01 1.59.0 (Oshin stops a Re-Open only); #2415: W1-04 1.12.0 (blank line before requester_action); #2411-#2413: W1-01 1.58.0, W1-02 1.42.0; #2367 (code in name): 1.57.3 / 1.41.1 / 1.11.1; #2414: W1-01 1.57.2; #2375: W1-01 1.57.1 (content version, tracking stop, daily cap); #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2394: W1-01 1.56.0; #2393: W1-02 1.38.0; #2321: W1-01 1.55.2 (INC-02.1 fields row); #2302: W1-01 1.55.1 (INC-12.3 route / keywords, INC-12.x fields; ci sync), W1-04 1.11.0 (evidence_files); #2345: W1-01 1.53.0 (s03v_requester_version); #2361 lát 1: W1-02 1.33.0 (thẻ duyệt gọn); #2357: W1-01 1.52.0 (fields_plan@1.2.0); #2360; #2201 K5: W1-01 1.50.0 (s00_run_mode + s06_chat_confirm); #2335: W1-02 1.31.0 (K6 comment + card); #2334: W1-02 1.30.0 (reply → W1-04); #2025 W1-01 1.47.1 (+ INC-06.1 target), then #2332: W1-01 1.48.0 (fields_plan@1.1.0), then #2333: W1-01 1.49.0 (s03r_required); #2317: W1-02 1.29.1; #2205 W1-01 1.47.0 (+ wf_ams_sr_24_1 target, above ci 1.46.1); #2293: W1-01 1.46.1 (route INC-13.1); #2285: W1-04 1.10.1 (auto_approve_from_parent removed); #2266: W1-04 1.11.0 (greeting); #2284: W1-02 1.29.0 (Due date → Thursday after the Wednesday train); #2275: W1-01 1.46.0 (intake steps bind library-ams-intake); #2219: W1-01 1.45.5 (fields 1.19.0, INC-19.1 monitor_ams_required); #2177: W1-01 1.45.4 (fields 1.18.0, INC-07.1 monitor_ams_required); #2263: W1-01 1.45.3 (fields 1.17.0, SR-05.1); #2262: W1-02 1.28.0 (re-seed); #2090: W1-01 1.45.1 (fields 1.16.0, SR-22.2 monitor_ams_required); #2259: W1-01 1.45.0 (s07e/s07f single_card), W1-02 1.26.0 (ticket re-read after each card, assign_only_run); #2253 W1-01 1.44.2 (INC-20.1 merged: keywords 1.11.0, routes 1.9.0, no wf_ams_inc_20_1 target); #2091 W1-01 1.44.1 (fields 1.15.0 INC-11.1 VADS); #2218 W1-01 1.44.0 (INC-15.1 Monitor in ams_monitors, username); #2226 W1-02 1.24.0 (s05c conclusion card); #2171 W1-01 1.43.1 (fields 1.13.0 INC-14.1); #2190 W1-01 1.43.0 (s07c_action item_version); #2192 PL Yet to be assigned; #2160 W1-01 1.42.0 + W1-02 1.23.0; #2158 W1-04 1.9.0 (keep_status); #2157 W1-02 1.22.0; merge of #2154/#2135 with #2140/#2141/#2145: W1-01 1.41.0, W1-02 1.19.0; #2145 W1-02 1.18.0; #2141 W1-01 1.40.0 + W1-02 1.17.0; #2140 W1-01 1.39.0; #2132 W1-01 1.38.0 (+ wf_ams_sr_22_1 target, keywords 1.9.0); #2090 W1-01 1.37.0 (keywords 1.8.0: voucher + KM row), 1.36.0 (+ wf_ams_sr_22_2 target); #2126 W1-01 1.35.0 (+ wf_ams_sr_23_1 target); #2120 W1-02 re-binds ams_assignee_by_pl 1.3.0 / ams_team_pic 1.2.0; #2066 table rebinds; #2077 SR-22.3, #2084 SR-23.2, #2091 INC-11.1,; #2310: W1-02 1.39.0
    # #2055 INC-15.2 tables, #2085 SR-23.3 (+ review Pass 5 routing; 1.34.3 = fields 1.9.0, review F-1)
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_use_case_fields")
    assert tuple(map(int, table["version"].split("."))) >= (1, 3, 0)  # #2063, #2065 1.4.0
    assert {"name": "monitor_only", "type": "boolean"} in table["columns"]


# ── 6. W1-04: reply gate, reply only from conclusion fields ────────────────────

def _reply(**kw) -> dict:
    row = {"issue_key": "TADS-1", "result": None, "cause": None, "requester_action": None}
    row.update(kw)
    return _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], row)


def test_w1_04_no_conclusion_fields_means_no_reply():
    """TADS-66931 (a): an empty conclusion was drafted and sent anyway."""
    got = _reply()
    assert got["ready"] == 0 and got["reply_text"] == ""
    assert got["stop_reason"] == "thiếu kết quả, nguyên nhân của kết luận"
    assert _reply(result="Đã xử lý xong.", cause="   ")["stop_reason"] == \
        "thiếu nguyên nhân của kết luận"


@pytest.mark.parametrize("cause", [
    "Ticket đang ở trạng thái \"1. Confirm\", chờ đội dự án.",
    "đã chuyển 2. In Progress",
    "chuyển sang 3.Testing để requester kiểm tra",
    "trạng thái 0. OPEN",
])
def test_w1_04_an_internal_status_name_is_never_sent(cause):
    """TADS-66931 (b): the reply quoted the Jira status '1. Confirm'."""
    got = _reply(result="Chưa có kết quả.", cause=cause)
    assert got["ready"] == 0 and got["reply_text"] == ""
    assert got["stop_reason"] == "có tên trạng thái Jira nội bộ trong nguyên nhân"


@pytest.mark.parametrize("text", [
    "Đơn 12300000000000000000001: số tiền 1.500.000đ khớp.",
    "Theo mục 2. Kết quả kiểm tra, đơn đã thanh toán.",
    "Đã xử lý trong 3 ngày.",
])
def test_w1_04_ordinary_numbers_are_not_status_names(text):
    assert _reply(result=text, cause="Đã kiểm tra trên hệ thống.")["ready"] == 1


def test_w1_04_reply_is_built_from_the_fields_only():
    got = _reply(result="  Chưa xác nhận được thanh toán của đơn X. ",
                 cause="Đơn X: ảnh thanh toán không đọc được số tiền hoặc mã giao dịch.",
                 requester_action="Nhờ [~nv.mau] gửi lại ảnh thanh toán rõ nét (PNG/JPEG).",
                 keep_status=True)
    assert got["ready"] == 1 and got["stop_reason"] == ""
    assert got["reply_text"] == (      # #2415 (R-10): one blank line before the ask
        "Kết quả: Chưa xác nhận được thanh toán của đơn X.\n"
        "Nguyên nhân: Đơn X: ảnh thanh toán không đọc được số tiền hoặc mã giao dịch.\n\n"
        "Nhờ [~nv.mau] gửi lại ảnh thanh toán rõ nét (PNG/JPEG).")   # keep_status: no closing


def test_w1_04_closing_is_the_ams_sheet_sentence_by_ticket_type():
    """#2934: AMS sheet rows 10 (Incident) / 11 (Support Request) after Kết quả / Nguyên nhân."""
    base = dict(result="Đã đồng bộ lại phiếu thu.", cause="Phiếu thu chưa đồng bộ.",
                reporter_name="nv.mau")
    head = "Kết quả: Đã đồng bộ lại phiếu thu.\nNguyên nhân: Phiếu thu chưa đồng bộ."
    inc = _reply(**base, issuetype="Incident", summary="  Lỗi phiếu thu đơn A ")
    assert inc["reply_text"] == head + (
        "\n\nTrường hợp Lỗi phiếu thu đơn A đã được xử lý. "
        "Nhờ [~nv.mau] kiểm tra lại và theo dõi giúp em nhé.")
    sr = _reply(**base, issuetype="Support Request", summary="Xin hỗ trợ")
    assert sr["reply_text"] == head + (
        "\n\nYêu cầu đã được hỗ trợ hoàn tất. Nhờ [~nv.mau] kiểm tra lại giúp em nhé.")
    # no usable reporter login ⇒ «anh/chị»; no summary ⇒ «Trường hợp này»
    anon = _reply(result=base["result"], cause=base["cause"], issuetype="Incident",
                  summary="", reporter_name="")
    assert anon["reply_text"].endswith(
        "Trường hợp này đã được xử lý. Nhờ anh/chị kiểm tra lại và theo dõi giúp em nhé.")
    # a question to the requester / note to the Monitor (keep_status) is not «đã xử lý»
    asked = _reply(**base, issuetype="Incident", summary="x", keep_status=True)
    assert asked["reply_text"] == head
    # a prefabricated reply_body is sent as written, no closing added
    body = _reply(**base, issuetype="Incident", summary="x", reply_body="Dear [~a], nội dung soạn sẵn.")
    assert body["reply_text"] == "Dear [~a], nội dung soạn sẵn."


def test_w1_04_not_ready_skips_the_card_the_comment_and_every_transition():
    wf = _wf(W1, "wf_ams_w1_04")["definition"]
    steps = {s["id"]: s for s in wf["steps"]}
    assert not [s for s in wf["steps"] if s.get("skill_ref", {}).get("skill_id") == "text_draft"]
    assert steps["s04_jira_add_comment"]["params"]["comment_body"] == \
        "${s01b_reply_check.rows_derived.0.reply_text}"
    # #2135: the reason with ${…} lives in a case (run_terminal renders cases, not the plain
    # reason — the plain one used to reach runs.error with the template unrendered)
    declared = steps["s04_jira_add_comment"]["degrade_when_skipped"]
    assert "${" not in declared["reason"]
    assert [c["when"] for c in declared["cases"]] == ["s01b_reply_check.rows_derived.0.ready != 1"]
    assert "${s01b_reply_check.rows_derived.0.stop_reason}" in declared["cases"][0]["reason"]
    gated = ("s03_approval", "s04_jira_add_comment", "s05a_jira_get_transitions",
             "s05b_transition", "s05t_target", "s05c_jira_transition",
             "s06a_jira_get_transitions", "s06b_transition", "s06t_target",
             "s06c_jira_transition", "s07a_jira_get_transitions", "s07b_transition",
             "s07t_target", "s07c_jira_transition")  # #2634: + s0Xt_target
    matched = {"matched": [{"id": "161"}]}
    picked = {"rows_derived": [{"go": True}]}  # #2634: the pick lives in s0Xt_target.go
    for ready, want in ((0, False), (1, True)):
        vars_ = {"s01b_reply_check": {"rows_derived": [{"ready": ready}]},
                 "s05b_transition": matched, "s06b_transition": matched,
                 "s07b_transition": matched, "s05t_target": picked, "s06t_target": picked,
                 "s07t_target": picked}
        assert {sid: _guard(steps[sid]["guard"], vars_) for sid in gated} == \
            {sid: want for sid in gated}, ready
    # the 3. Testing reason is not added on top of the gate's own reason
    unless = steps["s07c_jira_transition"]["degrade_when_skipped"]["unless"]
    assert _guard(unless, {"s01_jira_get_issue": {"status": "1. Confirm"},
                           "s01b_reply_check": {"rows_derived": [{"ready": 0}]}}) is True


def test_w1_04_declares_the_conclusion_inputs_inc_03_1_hands_over():
    from services.runtime.triggers.targets import check_declared_inputs

    hand = _steps(W2, INC031)["s06j_handoff"]["params"]["handoff_inputs"]
    assert hand == {
        "cause": "${s06f_ticket_text.rows_derived.0.reply_cause}",
        "greeting": "${s06f_ticket_text.rows_derived.0.reply_greeting}",   # #2266 (R-29)
        "issue_key": "${issue_key}",
        "keep_status": True,   # #2158: a question / a note never moves the ticket's status
        "requester_action": "${s06f_ticket_text.rows_derived.0.reply_action}",
        "result": "${s06f_ticket_text.rows_derived.0.reply_result}"}
    check_declared_inputs(_wf(W1, "wf_ams_w1_04")["definition"], {
        "issue_key": "TADS-1", "result": "r", "cause": "c", "requester_action": "a",
        "keep_status": True, "greeting": "Dear anh/chị [~nv.mau],"})


# ── 4. a failed download is fetch_failed, never "ảnh không đọc được" ──────────

IMAGES = [{"id": "1", "filename": "a.png", "mime": "image/png", "size": 10},
          {"id": "2", "filename": "b.png", "mime": "image/png", "size": 10}]
OCR_A = {"document": {"text": "Số tiền: 100.000đ"}}
ERR_500 = ("McpCallError: jira-files.jira_get_attachment báo lỗi: call failed, status: 500, "
           "response: {}")


def _image_text(ocr, fetch, ocr_report=None) -> dict:
    return _derive(_steps(W2, INC031)["s02c_image_text"],
                   {"images": IMAGES, "ocr": ocr, "fetch": fetch, "ocr_report": ocr_report})


def test_a_500_on_download_is_fetch_failed_not_unreadable():
    """TADS-66931: jira_get_attachment answered 500 ⇒ the run said 'ảnh không đọc được' and
    W1-04 asked the requester for a new image."""
    got = _image_text([OCR_A, None], [{"index": 0, "status": "succeeded"},
                                      {"index": 1, "status": "failed", "error": ERR_500}])
    assert got["fetch_failed"] == [{"file": "b.png", "why": "tải ảnh từ Jira lỗi (HTTP 500) — "
                                    "lỗi hệ thống, không phải lỗi ảnh của requester"}]
    assert got["fetch_failed_count"] == 1
    assert got["ocr_unread"] == []
    assert [t["file"] for t in got["read_items"]] == ["a.png"]


def test_a_transport_error_without_status_is_fetch_failed_too():
    got = _image_text([None, None], [{"index": 0, "status": "failed",
                                      "error": "ActivityError: connection reset"},
                                     {"index": 1, "status": "skipped"}])
    assert [f["file"] for f in got["fetch_failed"]] == ["a.png"]
    assert got["fetch_failed"][0]["why"].startswith("tải ảnh từ Jira lỗi — ")
    assert [u["file"] for u in got["ocr_unread"]] == ["b.png"]     # downloaded, no text


def test_a_downloaded_but_blank_image_is_still_unreadable():
    got = _image_text([OCR_A, {"document": {"text": ""}}],
                      [{"index": 0, "status": "succeeded"}, {"index": 1, "status": "succeeded"}])
    assert got["fetch_failed"] == [] and [u["file"] for u in got["ocr_unread"]] == ["b.png"]


# ── 4b. the OCR SERVICE failing is a system fault too (B 2026-11-13) ──────────

def _ocr_error(code: str) -> str:
    return f"OperationError: [read_text:read_ref] read_ref (document): [{code}] …"


def test_an_ocr_service_failure_is_fetch_failed_not_unreadable():
    from services.runtime.operations._ref_document import IMAGE_NO_TEXT, OCR_SERVICE_FAILED

    got = _image_text([None, None], [{"index": 0, "status": "succeeded"},
                                     {"index": 1, "status": "succeeded"}],
                      [{"index": 0, "status": "failed",
                        "error": _ocr_error(f"{OCR_SERVICE_FAILED}:model_failed")},
                       {"index": 1, "status": "failed", "error": _ocr_error(IMAGE_NO_TEXT)}])
    assert got["ocr_failed"] == [{"file": "a.png", "why": "đọc chữ ảnh lỗi (dịch vụ OCR: "
                                  "model_failed) — lỗi hệ thống, không phải lỗi ảnh của requester"}]
    assert got["fetch_failed"] == got["ocr_failed"] and got["fetch_failed_count"] == 1
    assert [u["file"] for u in got["ocr_unread"]] == ["b.png"]       # read, no text: requester


@pytest.mark.parametrize("error", [
    "ActivityError: activity StartToClose timeout",       # the vision call never answered
    "RuntimeError: worker lost",                          # anything without a file code
])
def test_an_uncoded_ocr_failure_is_a_system_fault(error):
    got = _image_text([OCR_A, None], [{"index": 0, "status": "succeeded"},
                                      {"index": 1, "status": "succeeded"}],
                      [{"index": 0, "status": "succeeded"},
                       {"index": 1, "status": "failed", "error": error}])
    assert [f["file"] for f in got["fetch_failed"]] == ["b.png"]
    assert got["fetch_failed"][0]["why"].startswith("đọc chữ ảnh lỗi (dịch vụ OCR) — ")
    assert got["ocr_unread"] == []


def test_a_bad_image_file_stays_unreadable():
    from services.runtime.operations._ref_document import IMAGE_BAD

    got = _image_text([OCR_A, None], [{"index": 0, "status": "succeeded"},
                                      {"index": 1, "status": "succeeded"}],
                      [{"index": 0, "status": "succeeded"},
                       {"index": 1, "status": "failed", "error": _ocr_error(IMAGE_BAD)}])
    assert got["fetch_failed"] == [] and [u["file"] for u in got["ocr_unread"]] == ["b.png"]


def test_the_pack_reads_the_ops_own_codes():
    from services.runtime.operations import _ref_document as rd

    exprs = {d["as"]: d["expr"] for d in
             _steps(W2, INC031)["s02c_image_text"]["params"]["derivations"]}
    assert f"({rd.IMAGE_NO_TEXT}|{rd.IMAGE_BAD})" in exprs["ocr_failed_idx"]
    assert f"{rd.OCR_SERVICE_FAILED}:" in exprs["ocr_failed"]
    assert _steps(W2, INC031)["s02c_image_text"]["inputs"]["rows"][0]["ocr_report"] == \
        "${s02b_image_ocr.report?}"


@pytest.mark.parametrize(("reason", "code"), [
    ("model_failed", "ocr_service_failed"), ("image_undelivered", "ocr_service_failed"),
    ("store_failed", "ocr_service_failed"), ("pymupdf_missing", "ocr_service_failed"),
    ("open_failed", "image_bad")])
def test_the_ocr_op_codes_why_it_could_not_read(monkeypatch, reason, code):
    """Generic tier (operations/_ref_document): every refusal names its cause by a stable
    code, so a consumer never has to read the Vietnamese sentence. Red when reverted."""
    from types import SimpleNamespace

    from services.runtime.knowledge import pdf_ocr, pdf_pages
    from services.runtime.operations import _ref_document as rd
    from services.runtime.operations.base import OpContext, OperationError
    from services.runtime.specs.expr_engine import ExprEngine

    def boom(*_a, **_k):
        raise pdf_ocr.OcrUnavailable("mẫu", reason=reason)

    monkeypatch.setattr(pdf_pages, "inspect_pdf_pages",
                        lambda _b, _n: [SimpleNamespace(number=1, text="")])
    monkeypatch.setattr(pdf_pages, "thin_text_pages", lambda _p: [1])
    monkeypatch.setattr(rd, "_require_self_hosted_vision", lambda: None)
    monkeypatch.setattr(pdf_ocr, "ocr_pdf_to_markdown", boom)
    with pytest.raises(OperationError) as err:
        rd._pdf_pages(b"%PDF", "a.pdf", OpContext(expr=ExprEngine(), extra={"run_id": "r"}),
                      "long_chau")
    assert f"[{code}:{reason}]" in str(err.value)


def test_the_ocr_op_codes_a_non_self_hosted_vision_tier_and_an_empty_image(monkeypatch):
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.operations import _ref_document as rd
    from services.runtime.operations.base import OpContext, OperationError
    from services.runtime.specs.expr_engine import ExprEngine

    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda _t: False)
    with pytest.raises(OperationError, match=f"\\[{rd.OCR_SERVICE_FAILED}:"
                                             "vision_not_self_hosted\\]"):
        rd._require_self_hosted_vision()
    # the vision tier answered, the image has no text ⇒ the FILE code, never the service one
    monkeypatch.setattr(object_refs, "read_ref_bytes", lambda *_a, **_k: b"\x89PNG-mau")
    monkeypatch.setattr(rd, "_image_pages", lambda *_a: ([(1, "", "ocr")], "image/png"))
    with pytest.raises(OperationError) as err:
        rd.read_document([{"ref": "minio://b/k/anh.png", "mime": "image/png"}], {},
                         OpContext(expr=ExprEngine(), extra={"run_id": "r"}))
    assert f"[{rd.IMAGE_NO_TEXT}]" in str(err.value)
    assert rd.OCR_SERVICE_FAILED not in str(err.value)


CODE = "99001000000000000000331"
#: #2266 (R-24 / R-26): the order's clear detail image (its last 7 digits, its total)
DETAIL = {"file": "d.png", "suffix": CODE[-7:], "amount": 100000}


def _order_state(**kw) -> str:
    step = _steps(W2, INC031)["s04i_order_facts"]
    order = {"orderCode": CODE, "found": 1, "not_found": 0,
             "error_text": "", "order_status": "x", "total_bill": 100000,
             "created_at": "", "payment_code": "P1", "order_is_payment": True,
             "order_txns": [{"code": "TX-1", "amounts": [100000]}], "h": None}
    row = {"orders": [order], "usable": [], "details": [DETAIL], "confirmed_codes": [],
           "unusable_count": 0, "fetch_failed_count": 0, "multi": 0,
           "tolerance": 5000, "use_case": "INC-03.1", "project": "TADS"}
    row.update(kw)
    return _derive(step, row)["facts"][0]["state"]


def _transfer(ref: str, amount: int) -> dict:
    """A usable transfer image printing the order's code (#2266 R-25)."""
    return {"file": "a.png", "txn_ref": ref, "amount": amount, "code": CODE, "kind": "transfer"}


def test_the_order_state_names_the_failed_download():
    assert _order_state(fetch_failed_count=1) == "fetch_failed"
    assert _order_state(fetch_failed_count=1, unusable_count=1) == "fetch_failed"
    # #2252: a picture that matches no amount of the order (the code alone no longer decides)
    wrong = [_transfer("TX-9", 200000)]
    off = {**DETAIL, "amount": 200000}            # #2266: both pictures agree, RSA does not
    assert _order_state(usable=wrong, details=[off], fetch_failed_count=1) == "fetch_failed"
    assert _order_state(usable=wrong, details=[off]) == "amount_mismatch"   # was txn_missing
    # #2266 (bảng điểm lệch "Ảnh không đọc được", R-28): an unclear picture asks for a clearer
    # one (was unreadable)
    assert _order_state(unusable_count=1) == "unclear"
    good = [_transfer("TX-1", 100000)]
    assert _order_state(usable=good, fetch_failed_count=1) == "ok"        # a match stands


def test_fetch_failed_is_its_own_conclusion_and_never_reaches_the_requester():
    steps = _steps(W2, INC031)
    order_rules = {r["id"]: r for r in steps["s06a_detect"]["params"]["rules"]}
    assert order_rules["image_fetch_failed"]["conditions"] == [
        {"column": "state", "op": "==", "value": "fetch_failed"}]
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    ids = [r["id"] for r in rules]
    assert ids.index("fetch_failed") < ids.index("needs_requester")
    assert {"column": "n_fetch", "op": ">", "value": 0} in rules[ids.index("fetch_failed")][
        "conditions"]
    for rid in ("needs_requester", "paid", "not_paid", "mixed"):   # mutually exclusive
        assert {"column": "n_fetch", "op": "==", "value": 0} in rules[ids.index(rid)][
            "conditions"], rid
    facts = {d["as"]: d["expr"] for d in steps["s06b_ticket_facts"]["params"]["derivations"]}
    assert "image_fetch_failed" in facts["n_fetch"]
    assert "image_fetch_failed" not in facts["n_problem"]
    j = steps["s06j_handoff"]
    assert j["guard"] == ("s06c_ticket_decision.decisions.0.check_id in "
                          "['needs_requester', 'no_order_code', 'order_code_invalid', 'partial']")  # #2426; #2489
    assert any(c["when"].endswith("== 'fetch_failed'") and c.get("review") == "fetch_failed"
               for c in j["degrade_when_skipped"]["cases"])  # #2489: one case per stop code


def test_the_finished_pack_matches_the_overlay_for_the_changed_steps():
    """The finished pack is draft + overlay (pack_from_template --finish): the authored
    values changed by #2054 are the same on both sides."""
    overlay = _load(W2_OVERLAY)["workflows"][INC031]
    finished = _steps(W2, INC031)
    for sid in ("s02c_image_text", "s02e_image_rows", "s04i_order_facts", "s06a_detect",
                "s06b_ticket_facts", "s06c_ticket_decision", "s06e_order_lines",
                "s06f_ticket_text", "s06j_handoff"):
        for part in ("params", "inputs"):
            for key, value in (overlay["steps"][sid].get(part) or {}).items():
                assert finished[sid][part][key] == value, (sid, part, key)
    assert overlay["version"] == _wf(W2, INC031)["version"] == "2.19.1"  # #2823 R-5b source; 2.19.0: #2823 T-13; 2.18.0: #2823 T-5c; 2.17.0: #2823; #2500; #2489; 2.14.0: #2426; 2.13.0: (detail re-read, partial); #2420 (aegis image shrink, 422 asks again); 2.12.0: #2415 (near code ⇒ Monitor, other picture named, reply template); 2.11.1: #2367 (code in name); 2.11.0: #2383 (code by its 23-digit shape, epic TADS-18205, team comment template); 2.10.0: #2368 (code from the picture's OCR text); 2.9.0: #2360; 2.8.0: #2354 (picture usable by its read, size = hint only); 2.7.1: #2323 (cross_text bound); 2.7.0: #2305 (pictures read on the image + double read); 2.6.0: #2304 (image kind by rule); 2.5.0: #2266 (evidence per order); 2.2.0: #2158; 2.2.1: #2175; 2.2.2: #2190; 2.2.3: #2212; 2.3.0: #2217; 2.3.1: #2231; 2.4.0: #2252; 2.4.1: #2253 (intent: INC-20.1 merged); 2.4.2: #2259 (s06i/s06j single_card)
    # 0.3.0 (#2054); 0.4.0 = SR-02.1 1.3.0 (#2061) — overlay and finished pack stay in step
    assert _load(W2_OVERLAY)["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.7.53"  # 0.7.53: SR-23.2 promo log (#2912); 0.7.30: + SR-20.1 (#2756); 0.7.21: + INC-24.1 (#2536); 0.7.5: SR-23.2 Monitor SSO (#2523); 0.7.4: INC-06.1 carrier (#2499); 0.7.2: #2489; 0.7.1: SR-24.01 PL5.2 + fallback assignee (#2377); 0.7.0: + INC-06.1 (#2025); 0.6.0: + INC-13.1 (#2293); 0.5.0: + INC-19.1 (#2219)


# ── 6 (producer side): INC-03.1 hands W1-04 the conclusion fields ─────────────

def _ticket_text(decision: str, lines=None, asks=None) -> dict:
    return _derive(_steps(W2, INC031)["s06f_ticket_text"], {
        "note_lines": None, "image_lines": None, "fields": None, "decision": decision,
        "decision_reason": "r", "reporter_name": "nv.mau", "reporter": "nv.mau",
        "unusable_text": "", "fetch_failed_text": "", "requester_lines": lines,
        "asks": asks, "codes_phrase": "đơn LC-1"})


def test_inc031_reply_fields_say_what_the_requester_must_do():
    """TADS-66931 (c): the reply said 'chờ đội dự án' when the requester had to send an
    image. #2266 (R-29): one comment greets the reporter, lists each order's problem and asks
    without tagging again."""
    missing = "Đơn LC-1:\n+Thiếu ảnh chi tiết đơn hàng"   # #2415 (R-10): «Đơn X:» then «+» per problem
    ask = "gửi ảnh chi tiết đơn hàng trên hệ thống"
    got = _ticket_text("needs_requester", lines=[missing], asks=[ask])
    assert got["reply_greeting"] == "Dear anh/chị [~nv.mau],"
    assert got["reply_result"] == "Chưa xác nhận được thanh toán của đơn LC-1."
    assert got["reply_cause"] == "Còn thiếu hoặc lệch bằng chứng của từng đơn:\n" + missing
    assert got["reply_action"] == f"Nhờ anh/chị {ask}."
    # every reply field passes W1-04's own gate, the greeting too
    gate = _reply(result=got["reply_result"], cause=got["reply_cause"],
                  requester_action=got["reply_action"], greeting=got["reply_greeting"])
    assert gate["ready"] == 1
    assert gate["reply_text"].startswith("Dear anh/chị [~nv.mau],\nKết quả: ")


def test_inc031_has_no_reply_fields_outside_the_requester_branches_without_a_monitor():
    """#2158 item 2: a stop WITH a Monitor gets a note for the Monitor (see
    test_ams_2158_inc03_unviewable_order_code.py); without one (row has no has_monitor) nothing."""
    for decision in ("fetch_failed", "lookup_error", "paid", "no_image"):
        got = _ticket_text(decision)
        assert (got["reply_result"], got["reply_cause"], got["reply_action"]) == ("", "", "")


def test_order_lines_name_the_reason_and_the_ask_per_conclusion():
    """#2266: the requester line / ask are the fact's own ``problem_text`` / ``problem_ask``
    (s04i, one sentence per problem); ``image_unreadable`` is ``image_unclear`` (R-28)."""
    step = _steps(W2, INC031)["s06e_order_lines"]
    base = {"orderCode": "LC-1", "image_amounts": None, "image_refs": None,
            "matched_ref": None, "is_payment": "true", "total_bill": 1, "error_text": None}
    said = {"image_mismatch": ("số tiền trên ảnh chuyển khoản (410000đ) không khớp tổng tiền "
                               "đơn hay giao dịch nào của đơn trên hệ thống.",
                               "kiểm tra lại số tiền trên ảnh chuyển khoản"),
            "order_not_found": ("không tìm thấy đơn trên RSA Long Châu (đơn không tồn tại hoặc "
                                "khách đã ẩn đơn).", "kiểm tra lại mã đơn"),
            "image_unclear": ("có ảnh chưa rõ nét nên chưa đủ bằng chứng của đơn.", "")}
    got = {cid: _derive(step, {**base, "check_id": cid, "mismatch_field": mf,
                               "problem_text": said.get(cid, ("", ""))[0],
                               "problem_ask": said.get(cid, ("", ""))[1],
                               # #2415 (R-10): the line reads the fact's «+…» problem lines
                               "problem_lines": ("+" + said[cid][0]) if cid in said else ""})
           for cid, mf in (("image_mismatch", "số tiền"), ("order_not_found", None),
                           ("image_unclear", None), ("image_fetch_failed", None),
                           ("paid", None))}
    assert got["image_mismatch"]["requester_line"] == "Đơn LC-1:\n+" + said["image_mismatch"][0]
    assert got["image_mismatch"]["requester_field"] == "số tiền"
    assert got["image_unclear"]["requester_field"] == "ảnh thanh toán"
    assert got["image_unclear"]["conclusion_text"] == "Ảnh chưa rõ"
    assert got["order_not_found"]["requester_ask"] == "kiểm tra lại mã đơn"
    assert got["image_fetch_failed"]["conclusion_text"] == "Chưa tải được ảnh"
    for cid in ("image_fetch_failed", "paid"):          # nothing for the requester to do
        assert (got[cid]["requester_line"], got[cid]["requester_ask"]) == ("", ""), cid
