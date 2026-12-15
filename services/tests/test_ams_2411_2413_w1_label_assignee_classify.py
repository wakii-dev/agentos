"""#2411 / #2412 / #2413 (spec ams-w1-monitor-label-uc-classify R-1…R-7) — trace TADS-67441.

W1-01 08:33 scored INC-03.1 = INC-03.2 = INC-05.1 = 1 (tie ⇒ no route); W1-02 attached the Monitor
(``fields_only``) with no Assignee and wrote the tracking label «Oshin»; the next W1-01 run saw
«Oshin» and stopped (#2375) — the ticket was stuck.

* R-1 (#2411): W1-02 ``s02e_transform.labels_final`` adds the tracking label(s) only on a lane
  that is NOT monitor_only / fields_only / transition_only / assign_only (``fields_only_run``
  covers the last three); the labels already on the ticket are kept.
* R-2 (#2412): ``ams_ticket_fields_plan`` 1.3.0 — a ticket without a route also hands
  ``assignee_from_monitor``; W1-02 then writes Assignee = the Monitor of its card (an amended
  Monitor re-runs ``s00_run_inputs`` → ``s02e_transform``). Routed use cases: same plan as 1.2.0.
* R-3…R-5 (#2413): ``ams_use_case_route`` 1.1.0 — ``none_of``; a ticket written without
  diacritics is matched on ``fold_text`` of text AND pattern (upper-case regex escapes kept);
  ``INC3.1`` → ``INC-03.1``. R-6: data rows of ``ams_use_case_keywords`` 1.15.0. R-7: the
  classification golden below runs the real 1.1.0 definition on the pack's real table.

Offline, no DB. Red when reverted: R-1 the ``labels_final`` guard; R-2 the 1.3.0 pin / expr;
R-3 / R-4 / R-5 the 1.1.0 derivations; R-6 the table rows (TADS-67441 ties again).
#2450 (W1-01 1.61.0): ``s01t_tracking.skip`` is always 0 (Oshin only tracks). Before — R-11 (W1-01 1.59.0): ``s01t_tracking.skip`` stopped only a tracking-labelled ticket that is Re-Open
(and not a chat run) — red when the ``not col['reopen']`` rule of #2375 is put back.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.tests.test_ams_2332_monitor_gate_by_route import _fields, _guard, _routes, _vars
from services.tests.test_ams_2357_monitor_gate_no_route import (
    CLOSED,
    OPEN,
    OUTSIDE,
    _library,
    _plan,
)
from services.tests.test_ams_2375_w1_pack import _steps as _w1_01_steps
from services.tests.test_ams_2375_w1_pack import _tracking
from services.tests.test_ams_2375_w1_pack import _vars as _tracked_vars
from services.tests.test_ams_2378_w1_02_oshin_label import TRACKING, _s02e
from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars
from services.tests.test_ams_w1_02_conclusion_approval import _steps as _w1_02_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LIB = PACKS / "library-ams-intake.json"
ROUTE, PLAN = "ams_use_case_route", "ams_ticket_fields_plan"

#: TADS-67441 as W1-01 s07a_project_key builds ``text`` (summary + " " + description + " ")
TITLE = ("[AI TEST][RSA ecom] Đơn TTOL thành công đã map tiền vào đơn nhưng không đẩy shop")
DESC = "Đơn hàng TTOL thành công, check RSA thấy đã map tiền vào đơn nhưng chưa đẩy đơn"
TEXT = f"{TITLE} {DESC} "
PLAIN = ("[AI TEST][RSA ecom] Don TTOL thanh cong da map tien vao don nhung khong day shop "
         "Don hang TTOL thanh cong, check RSA thay da map tien vao don nhung chua day don ")


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _table(name: str) -> dict:
    return next(t for t in _load(W1)["tables"] if t["name"] == name)


def _wf(wf_id: str) -> dict:
    return next(w for w in _load(W1)["workflows"] if w["id"] == wf_id)


def _entry(skill_id: str, version: str) -> dict:
    return next(e for e in _load(LIB)["skills"]
                if e["skill_id"] == skill_id and e["version"] == version)


def _classify(text: str, code: str = "", *, rules: list[dict] | None = None,
              version: str = "1.1.0", key: str = "TADS-67441") -> dict:
    """One ticket through the library definition (binder + interpreter + derive_column), on
    the pack's own ``ams_use_case_keywords`` rows unless ``rules`` is given."""
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    row = {"key": key, "text": text, "use_case_code": code, "target_user": "",
           "comments": [], "attachments": [],
           "kw_rules": _table("ams_use_case_keywords")["rows"] if rules is None else rules}
    spec = bind_usage(_entry(ROUTE, version), {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame([row])}, extra={"run_id": "t", "step_id": "t"}))
    got = result.outputs["rows_derived"].to_dict("records")[0]
    got["scores"] = {p[0]: p[1] for p in got["kw_scores"]}
    return got


def test_w1_01_binds_the_new_definitions():
    steps = {s["id"]: s for s in _wf("wf_ams_w1_01")["definition"]["steps"]}
    # #2618: s07a ghim route 1.2.2 (nhận nhóm use case từ mã trước); 1.1.0 còn trong thư viện
    assert steps["s07a_project_key"]["skill_ref"] == {"skill_id": ROUTE, "version": "1.3.0"}  # #2681: 1.3.0 = 1.2.2 + variants by issue type
    assert steps["s07d_fields"]["skill_ref"] == {"skill_id": PLAN, "version": "1.3.0"}
    assert _table("ams_use_case_keywords")["version"] == "1.48.0"  # #2536 INC-24.1 (routes 1.17.0, keywords 1.28.0 two TADS rows, fields 1.32.0); #2321 INC-02.1 five FADS rows (1.25.0); #2486: SR-04.2 «xóa/hủy tài khoản gia đình», «TKGĐ»


# ── R-7: classification golden on the real table ────────────────────────────────────────────

CLASSIFY = [
    ("tads_67441", TEXT, "", "INC-03.1"),
    ("tads_67441_code_written_inc3_1",
     "[AI TEST][INC3.1][RSA ecom] Đơn TTOL thành công đã map tiền vào đơn nhưng không đẩy shop "
     + DESC + " ", "INC3.1", "INC-03.1"),
    ("tads_67441_without_diacritics", PLAIN, "", "INC-03.1"),
    ("ttol_chua_day_don", "[AI TEST] Đơn TTOL thành công nhưng chưa đẩy đơn ", "", "INC-03.1"),
    ("ck_chua_ve_don", "Khách CK thành công nhưng tiền chưa về đơn ", "", "INC-03.1"),
    ("tads_67441_with_voucher", TEXT + "Khách có dùng voucher. ", "", "INC-03.2"),
    ("voucher_without_diacritics", PLAIN + "khach co dung voucher ", "", "INC-03.2"),
    ("payment_words_with_voucher",
     "Đơn thanh toán online có voucher, isPayment = true nhưng chưa đẩy đơn ", "", "INC-03.2"),
    ("phieu_thu_bravo_khong_day", "[AI TEST] Phiếu thu đơn hàng không đẩy sang Bravo ", "",
     "INC-05.1"),
]


@pytest.mark.parametrize(("case", "text", "code", "want"), CLASSIFY, ids=[c[0] for c in CLASSIFY])
def test_the_classification_golden(case, text, code, want):
    got = _classify(text, code)
    assert got["use_case"] == want, (case, got["scores"])
    assert got["route_reason"] == "", case
    if not code:  # chosen by keywords: one use case on top, no tie
        assert got["kw_hits"] == [want], (case, got["scores"])
    assert want in {r["use_case"] for r in _table("ams_use_case_routes")["rows"]}


def test_tads_67441_tied_before_the_change():
    """The reproduced root: 1.0.0 on the rows of 1.14.0 shape (no none_of, no new rows) ties."""
    old_rows = [{k: v for k, v in r.items() if k != "none_of"}
                for r in _table("ams_use_case_keywords")["rows"]
                if not (r["use_case"] in ("INC-03.1", "INC-03.2") and r["weight"] >= 2
                        and "(?i)thanh\\ toán" not in r["all_of"])]
    for r in old_rows:
        if r["use_case"] == "INC-05.1" and r["all_of"][0] == "(?i)không\\ đẩy":
            r["all_of"] = r["all_of"][:1]
    got = _classify(TEXT, rules=old_rows, version="1.0.0")
    assert got["use_case"] == ""
    assert (got["kw_top"], got["kw_hits"]) == (1, ["INC-03.1", "INC-03.2", "INC-05.1"])


def test_a_bare_khong_day_no_longer_scores_inc_05_1():
    """R-6 / AD-1: «không đẩy» counts for INC-05.1 only with phiếu thu / phiếu chi / Bravo / quỹ."""
    got = _classify("Đơn hàng không đẩy sang hệ thống giao vận ")
    assert "INC-05.1" not in got["scores"]
    rows = [r for r in _table("ams_use_case_keywords")["rows"] if r["use_case"] == "INC-05.1"]
    assert ["(?i)không\\ đẩy"] not in [r["all_of"] for r in rows]


# ── R-3: none_of ─────────────────────────────────────────────────────────────────────────────

NONE_OF_RULES = [
    {"use_case": "X-1", "all_of": ["(?i)mẫu"], "none_of": ["(?i)loại\\ trừ"], "weight": 1,
     "project": ""},
    {"use_case": "X-2", "all_of": ["(?i)mẫu"], "weight": 0.5},   # no none_of key ⇒ as before
]


def test_a_rule_is_dropped_when_a_none_of_pattern_matches():
    assert _classify("ticket mẫu", rules=NONE_OF_RULES)["use_case"] == "X-1"
    got = _classify("ticket mẫu bị loại trừ", rules=NONE_OF_RULES)
    assert (got["use_case"], got["scores"]) == ("X-2", {"X-2": 0.5})
    # 1.0.0 (still pinned by the W2 block) ignores the column
    assert _classify("ticket mẫu bị loại trừ", rules=NONE_OF_RULES,
                     version="1.0.0")["use_case"] == "X-1"


def test_every_keyword_row_carries_none_of():
    """The pack table validator wants every row to have every column; [] = no exclusion."""
    rows = _table("ams_use_case_keywords")["rows"]
    assert all(isinstance(r["none_of"], list) for r in rows)
    with_exclusions = {(r["use_case"], r["all_of"][0]) for r in rows if r["none_of"]}
    assert {u for u, _ in with_exclusions} == {"INC-01.1", "INC-02.3", "INC-03.1", "INC-04.1", "INC-06.1", "INC-12.1", "INC-12.2", "INC-12.3", "INC-12.4", "INC-18.1", "INC-24.1", "SR-01.2", "SR-02.1-VAC", "SR-02.2-VAC", "SR-03.1", "SR-04.1", "SR-09.1", "SR-14.1", "SR-18.1", "SR-20.1", "SR-23.1", "SR-23.3"}  # #2583: INC-04.1 excludes delay/realtime comments, INC-06.1 & SR-03.1 & INC-18.1 (FADS) gain none_of in keywords 1.38.0; !1163 (keywords 1.39.0): SR-04.1/INC-01.1/SR-09.1 gain none_of guards on the loose 0.25 rows; #2756: SR-20.1 excludes a pending key delivery (INC-12.1); #2746: SR-01.2 «inactive» excludes bị/đang inactive & active lại KH; #2652: SR-18.1 «active lại mã KH» excludes inactive requests; #2536: INC-24.1 excludes INC-24.02 («tư vấn», «không / chưa (tự) (được) phân công»); #2578 AD-23: INC-12.1..12.4 none_of; #2389 AD-26: INC-02.3 excludes «thông số»; #2086: SR-02.1-VAC excludes promotion, e-invoice, Pay_Core and error tickets


# ── R-4: a ticket written without diacritics ─────────────────────────────────────────────────

def test_an_unaccented_ticket_matches_an_accented_pattern():
    rules = [{"use_case": "X-1", "all_of": ["(?i)thanh\\ toán\\ online", "(?i)chuyển\\ khoản"],
              "none_of": [], "weight": 1, "project": ""}]
    text = "khach chuyen khoan, thanh toan online xong"
    got = _classify(text, rules=rules)
    assert (got["kw_plain"], got["use_case"]) == (True, "X-1")
    assert _classify(text, rules=rules, version="1.0.0")["use_case"] == ""


def test_upper_case_regex_escapes_survive_the_fold():
    """``\\W`` must not become ``\\w`` (the INC-12.1 / 12.3 shop-30298 sign uses ``[^\\W_]``)."""
    rules = [{"use_case": "X-1", "all_of": ["(?i)(?<![^\\W_])shop\\s*30298"], "none_of": [],
              "weight": 1, "project": ""}]
    assert _classify("ma shop 30298 loi don", rules=rules)["use_case"] == "X-1"


def test_an_accented_ticket_is_not_folded():
    """Folding an accented ticket would merge different words (thẻ / thể): matched as before."""
    rules = [{"use_case": "X-1", "all_of": ["(?i)thẻ"], "none_of": [], "weight": 1,
              "project": ""}]
    got = _classify("Có thể kiểm tra giúp đơn này", rules=rules)
    assert (got["kw_plain"], got["use_case"]) == (False, "")


# ── R-5: the use-case code written by hand ───────────────────────────────────────────────────

@pytest.mark.parametrize(("code", "want"), [
    ("INC3.1", "INC-03.1"), ("inc-3.1", "INC-03.1"), ("INC 03.1", "INC-03.1"),
    ("INC-03.1", "INC-03.1"), ("SR10.1", "SR-10.1"), ("sr-24.01", "SR-24.01"),
    ("INC-99.9", "INC-99.9"), ("khác", "khác"),
])
def test_a_written_code_is_normalised_before_the_route_lookup(code, want):
    got = _classify("x", code, rules=[])
    assert (got["use_case_code_norm"], got["use_case"]) == (want, want)


# ── R-1: the tracking label only on a lane with a conclusion ─────────────────────────────────

NO_TRACKING = [{"monitor_only": True, "fields_only": True}, {"fields_only": True},
               {"transition_only": True}, {"assign_only": True, "fields_only": True}]


@pytest.mark.parametrize(
    "run", NO_TRACKING, ids=["monitor_only_scan", "fields_only", "transition_only", "assign_only"])
def test_a_lane_without_a_conclusion_writes_no_tracking_label(run):
    col = _s02e(ticket_labels=["Data_Bravo"], **run)
    assert col["tracking_labels"] == [TRACKING]          # the table still has the row
    assert col["labels_final"] == ["Data_Bravo"]
    assert col["fields"]["labels"] == ["Data_Bravo"]
    # an old label of the ticket — «Oshin» included — is never removed
    assert _s02e(ticket_labels=["Oshin", "Keep"], **run)["fields"]["labels"] == ["Oshin", "Keep"]
    assert "labels" not in _s02e(**run)["fields"]


@pytest.mark.parametrize("run", [{}, {"handoff": False}], ids=["handoff", "run_by_hand"])
def test_a_lane_with_a_conclusion_still_writes_it(run):
    assert _s02e(ticket_labels=["Data_Bravo"], **run)["fields"]["labels"] == \
        ["Data_Bravo", TRACKING]


def test_s02e_reads_the_lane_from_s00():
    row = _w1_02_steps()["s02e_transform"]["inputs"]["rows"][0]
    assert row["fields_only_run"] == "${s00_run_inputs.rows_derived.0.fields_only_run?}"


# ── R-2: a ticket without a route gets Assignee = the Monitor of the card ────────────────────

def test_the_plan_of_a_ticket_without_a_route_asks_for_the_monitor_as_assignee():
    got = _fields("", "")
    assert (got["applies"], got["assignee_from_monitor"]) == (1, True)
    assert (got["assignee"], got["assign_pending"], got["assign_only"]) == ("", False, False)
    assert _guard("s07e_fields_handoff", _vars(got, "")) is True
    assert _guard("s07c_action", _vars(got, "")) is False
    assert _fields("", "", project="")["assignee_from_monitor"] is False   # no project, no gate


def test_1_3_0_differs_from_1_2_0_in_assignee_from_monitor_only():
    old, new = _library("1.2.0"), _library("1.3.0")
    assert [d["as"] for d in new] == [d["as"] for d in old]
    assert {n["as"] for o, n in zip(old, new, strict=True) if o["expr"] != n["expr"]} == \
        {"assignee_from_monitor"}


@pytest.mark.parametrize("use_case", sorted(_routes()))
def test_a_routed_use_case_gets_the_same_plan_in_1_3_0_as_in_1_2_0(use_case):
    from services.tests.test_ams_2332_monitor_gate_by_route import _tables

    route = _routes()[use_case]
    old, new = _library("1.2.0"), _library("1.3.0")
    ams = _tables()["ams_monitors"][0]["username"]
    rows = _tables()["ams_use_case_fields"]
    for project in sorted({r["project"] for r in rows if r["use_case"] == use_case} | {"FADS"}):
        for monitor, status in (("", OPEN), (ams, OPEN), (OUTSIDE, OPEN), (OUTSIDE, CLOSED)):
            args = (use_case, route, project, monitor, status)
            assert _plan(new, *args) == _plan(old, *args), args


def _w1_02_fields(**inputs) -> dict:
    """W1-02 ``s02e_transform`` on one run whose inputs are ``inputs`` (bindings resolved from the
    pack, ``s00_run_inputs`` derived), on a ticket without PL masterdata, Monitor field editable."""
    from services.runtime.specs.expr_engine import evaluate

    vars_ = _run_vars(project_key="TADS", ticket_monitor="", **inputs)
    vars_.update({
        "s02a_jira_get_issue": {**vars_["s02a_jira_get_issue"], "labels": [], "priority": "High",
                                "created": "2026-10-20T09:15:00.000+0700"},
        "s02b_jira_get_edit_fields": {"items": [{"id": "assignee"}, {"id": "customfield_11114"}]},
        "s02c_team_pic": {"rows_mapped": [{"assignee": ""}]},
        "s01_mapping": {"rows_mapped": []}})
    step = _w1_02_steps()["s02e_transform"]
    col = _resolve(step["inputs"]["rows"][0], vars_)
    col["due_date"] = "2026-10-29"
    for d in step["params"]["derivations"]:
        if d["as"] not in {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def test_the_monitor_chosen_on_the_card_is_also_the_assignee():
    """W1-01's hand-off for an unclassified ticket (monitor blank, AMS picks it on s05_approval)
    → the amended ``monitor`` input re-runs s00 and s02e ⇒ Assignee = that Monitor; a second
    change on the card is followed the same way (the last Monitor wins)."""
    from services.runtime.approval_amendments import dependent_steps

    plan = _fields("", "")
    steps = list(_w1_02_steps().values())
    rerun = {s["id"] for s in dependent_steps(steps, "s05_approval", ["monitor"])}
    assert {"s00_run_inputs", "s02e_transform"} <= rerun
    team = [r["username"] for r in _table("ams_monitors")["rows"]]
    for chosen in team[:2]:
        col = _w1_02_fields(pl="", epic="", assignee=plan["assignee"], monitor=chosen,
                            fields_only=True, assignee_from_monitor=plan["assignee_from_monitor"],
                            monitor_only=plan["monitor_only"], assign_only=plan["assign_only"])
        assert col["fields"]["assignee"] == {"name": chosen}
        assert col["fields"]["customfield_11114"] == {"name": chosen}
        assert "labels" not in col["fields"]                 # R-1: no tracking label either


def test_without_the_flag_no_assignee_is_written():
    """The 1.2.0 hand-off (assignee_from_monitor false) — what TADS-67441 got."""
    col = _w1_02_fields(pl="", epic="", assignee="", monitor="66096", fields_only=True,
                        assignee_from_monitor=False, monitor_only=False, assign_only=False)
    assert "assignee" not in col["fields"]


# ── R-11 (#2413), reversed by #2450: the tracking label never stops a scan ─────────────

@pytest.mark.parametrize(("labels", "status", "chat", "skip"), [
    (["Oshin"], "0. OPEN", 0, 0),          # labelled, Open, automatic ⇒ runs like an unlabelled one
    (["Oshin"], "2. IN PROGRESS", 0, 0),   # labelled, any other status ⇒ runs
    (["Oshin"], "8. Re-Open", 0, 0),       # #2450: labelled + Re-Open, automatic ⇒ runs too
    (["Data_Bravo", "Oshin"], "8. Re-Open", 0, 0),
    (["Oshin"], "8. Re-Open", 1, 0),       # labelled + Re-Open, run from chat ⇒ runs
    ([], "8. Re-Open", 0, 0),              # no label + Re-Open ⇒ runs
    (["Data_Bravo"], "8. Re-Open", 0, 0),  # another label + Re-Open ⇒ runs
], ids=["oshin_open", "oshin_in_progress", "oshin_reopen", "oshin_among_labels_reopen",
        "oshin_reopen_chat", "no_label_reopen", "other_label_reopen"])
def test_2450_no_labelled_ticket_is_stopped(labels, status, chat, skip):
    assert _tracking(labels, status, chat)["skip"] == skip


def test_r11_the_stop_reason_names_the_reopen_and_the_chat_way_out():
    from services.runtime.specs.run_terminal import degrade_causes

    step = _w1_01_steps()["s07c_action"]
    causes = degrade_causes([step], {"s07c_action": {"skipped": True}}, vars_=_tracked_vars(1))
    assert [text for text, _ in causes] == [
        "Ticket đã giao team dự án (nhãn Oshin) và đang Re-Open — không tự chạy lại; "
        "muốn kiểm lại thì chạy tay từ chat."]


def test_r11_no_other_step_reads_the_reopen_of_s01t_tracking():
    """Every W1-01 guard reads only ``skip`` of the tracking step — the Re-Open rule lives in
    one place (s01t_tracking), so no guard keeps the old «label ⇒ stopped» assumption."""
    for sid, step in _w1_01_steps().items():
        if sid == "s01t_tracking":
            continue
        text = json.dumps(step, ensure_ascii=False)
        assert "s01t_tracking.rows_derived.0.reopen" not in text, sid
