"""#2332 (spec ams-use-case-contract R-1 / K2, B approve 2026-11-19): W1-01's Monitor gate runs
for EVERY routed use case, not only one with an ``ams_use_case_fields`` row.

Root (reproduced on FADS-52329, INC-08.1, W1-01 ``run_8c2291fbb0bb4411``): ``s07d_fields``
(library ``ams_ticket_fields_plan`` 1.0.0) derived ``applies = 1 if len(uc_rows) > 0`` — "the use
case has a fields row" — and every guard of the Monitor gate reads ``applies``, so 38 of the 56
routed use cases skipped ``s07e_fields_handoff`` (W1-02 attaches the Monitor) and ran the use case
on a ticket with no Monitor. #2263 patched SR-05.1 with one more row; the gap came back.

Fix (one place, library ``ams_ticket_fields_plan`` 1.1.0): ``applies`` = the use case has a
route; the fields rows only supply PL / Epic / ``monitor_only`` / ``monitor_ams_required``, none
⇒ PL / Epic blank + ``fields_note``. Red when reverted: tests 1-2 (``applies`` back to 0 ⇒
s07e skipped, s07c runs) and test 4 (pins back to 1.0.0). Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
LIB = PACKS / "library-ams-intake.json"
BLOCK = PACKS / "authoring" / "blocks" / "ams_ticket_intake.json"
SKILL = "ams_ticket_fields_plan"
ASK_BACK = ("s04_approval", "s05_jira_add_comment")
NO_MONITOR = "Ticket chưa có Monitor — đã chuyển AMS gắn Monitor."


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _tables() -> dict[str, list[dict]]:
    return {t["name"]: t["rows"] for t in _load(W1)["tables"]}


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in effective_steps(_wf(_load(W1), "wf_ams_w1_01")["definition"]
                                                ["steps"])}


def _routes() -> dict[str, str]:
    return {r["use_case"]: r["workflow_id"] for r in _tables()["ams_use_case_routes"]
            if r["workflow_id"]}


def _without_fields_row() -> list[str]:
    configured = {r["use_case"] for r in _tables()["ams_use_case_fields"]}
    return sorted(u for u in _routes() if u not in configured)


def _fields(use_case: str, route: str, monitor: str = "", project: str = "FADS",
            status: str = "0. OPEN") -> dict:
    """``s07d_fields`` derivations in order on W1-01's input row, over the real W1 tables."""
    from services.runtime.specs.expr_engine import evaluate

    t = _tables()
    col = {"key": f"{project}-1", "project_key": project, "use_case": use_case, "route": route,
           "ticket_monitor": monitor, "ticket_pl": "", "ticket_assignee": "", "status": status,
           "fields_cfg": t["ams_use_case_fields"], "ams_team": t["ams_monitors"],
           "open_cfg": t["ams_open_statuses"], "pl_hold_cfg": t["ams_pl_placeholders"]}
    for d in _steps()["s07d_fields"]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _vars(fields: dict, route: str, blocked: int = 0) -> dict:
    return {"s07d_fields": {"rows_derived": [fields]},
            "s07b_route": {"rows_mapped": [{"workflow_id": route, "needs_confirmation": 0}]},
            "s03_evaluator": {"verdict": {"blocked": blocked}},
            "s05a_ask_text": {"rows_derived": [{"posted_before": 0}]}}


def _guard(step_id: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(_steps()[step_id]["guard"], vars_)


def test_inc_08_1_without_a_fields_row_and_without_a_monitor_goes_to_w1_02_first():
    """FADS-52329: INC-08.1 has a route but no ``ams_use_case_fields`` row."""
    from services.runtime.specs.guard import eval_guard_tristate
    from services.runtime.triggers.targets import check_declared_inputs

    route = _routes()["INC-08.1"]
    assert "INC-08.1" in _without_fields_row()
    got = _fields("INC-08.1", route)
    assert (got["applies"], got["monitor"], got["monitor_only"]) == (1, "", False)
    # #2993 R-13: Assignee = Monitor for every use case (assignee_from_monitor was False)
    assert (got["pl"], got["epic"], got["assignee"], got["assignee_from_monitor"]) == \
        ("", "", "", True)
    assert got["fields_note"] == "chưa có cấu hình PL/Epic cho project FADS — không ghi PL, Epic"
    assert got["monitor_source"] == "ticket chưa có Monitor — AMS gắn Monitor ở phiếu W1-02"
    vars_ = _vars(got, route)
    assert _guard("s07e_fields_handoff", vars_) is True      # W1-02 attaches the Monitor
    assert _guard("s07c_action", vars_) is False             # the use case waits
    blocked = _vars(got, route, blocked=1)
    assert [_guard(s, blocked) for s in ASK_BACK] == [False, False]   # Monitor before data
    cases = _steps()["s07c_action"]["degrade_when_skipped"]["cases"]
    first = next(c for c in cases if eval_guard_tristate(c["when"], vars_) is True)
    assert first["reason"] == NO_MONITOR
    # the hand-off W1-02 receives (blank PL / Epic) is one it declares
    w12 = _wf(_load(W1), "wf_ams_w1_02")["definition"]
    check_declared_inputs(w12, {
        "issue_key": "FADS-1", "project_key": "FADS", "issue_type": "Incident",
        "pl": got["pl"], "epic": got["epic"], "monitor": got["monitor"],
        "assignee": got["assignee"], "fields_only": True,
        "assignee_from_monitor": got["assignee_from_monitor"],
        "monitor_only": got["monitor_only"], "confirmed": False, "ticket_note": "",
        "assign_only": got["assign_only"]})


def test_the_fixture_covers_the_reproduced_gap():
    """Guard against a vacuous parametrisation: 38 of 56 routes had no fields row (2026-11-19)."""
    # #2451: since then INC-02.1 (#2321), INC-12.1/12.3 (#2302), INC-06.1 (#2414), INC-02.2
    # (#2389) got their own fields row ⇒ 57 routes, 34 without one (still non-vacuous)
    # #2613: SR-06.1 / 07.1 / 08.1 got their rows (SR-04.2 convention) ⇒ 30 without one
    assert len(_routes()) >= 57 and len(_without_fields_row()) >= 18  # #3189: SR-12.1 got its row (19 → 18); #3060: INC-09.1 got its row (20 → 19); #3012: SR-16.1 got its row (21 → 20); INC-02.3 (#2803), SR-09.1 (#2757), SR-13.1 (c535156d2), SR-03.1 (#2837) got their rows (25 → 21); #2641: SR-17.1 got its row (26 → 25); #2307: INC-18.1 got its row (27 → 26); #2731: SR-14.1 got its row (28 → 27); #2746: SR-01.2 got its row; #2652: SR-18.1 got its row; #2465: SR-04.2 got its row


@pytest.mark.parametrize("use_case", _without_fields_row())
def test_every_routed_use_case_without_a_fields_row_waits_for_an_ams_monitor(use_case):
    route = _routes()[use_case]
    nomon = _fields(use_case, route)
    assert nomon["applies"] == 1
    assert (_guard("s07e_fields_handoff", _vars(nomon, route)),
            _guard("s07c_action", _vars(nomon, route))) == (True, False)
    ams = _tables()["ams_monitors"][0]["username"]
    with_mon = _fields(use_case, route, monitor=ams)
    assert (with_mon["applies"], with_mon["monitor"]) == (1, ams)
    # #2993 R-13: AMS Monitor + empty Assignee ⇒ W1-02 sets Assignee = Monitor (s07e was False);
    # the use case still runs (s07c)
    assert (_guard("s07e_fields_handoff", _vars(with_mon, route)),
            _guard("s07c_action", _vars(with_mon, route))) == (True, True)


def test_a_ticket_without_a_route_is_unchanged():
    """#2154: no route ⇒ no use case, no ask-back. #2357 R-1: the Monitor gate runs for it
    (``applies`` = the ticket has a project), so a ticket with no Monitor goes to W1-02 first."""
    got = _fields("", "")
    assert (got["applies"], got["monitor"], got["fields_note"]) == (1, "", "")
    assert got["monitor_source"] == "ticket chưa có Monitor — AMS gắn Monitor ở phiếu W1-02"
    vars_ = _vars(got, "")
    assert _guard("s07e_fields_handoff", vars_) is True
    assert _guard("s07c_action", vars_) is False
    blocked = _vars(got, "", blocked=1)
    assert [_guard(s, blocked) for s in ASK_BACK] == [False, False]


def test_every_usage_pins_the_current_definition():
    """One definition: W1-01 s07d_fields, W2 INC-15.1 ib_fields_plan and the intake block bind
    the library's (only) ``ams_ticket_fields_plan`` version; changed workflows moved forward."""
    entries = [e for e in _load(LIB)["skills"] if e["skill_id"] == SKILL]
    assert [e["version"] for e in entries] == ["1.1.0", "1.2.0", "1.3.0", "1.4.0", "1.5.0", "1.6.0", "1.7.0"]  # 1.7.0 = #3260 R-15; 1.4.0 = #2841 ack_comment
    w1 = _wf(_load(W1), "wf_ams_w1_01")
    inc151 = _wf(_load(W2), "wf_ams_inc_15_1")
    pins = [s["skill_ref"] for s in [*w1["definition"]["steps"], *inc151["definition"]["steps"],
                                     *_load(BLOCK)["steps"]]
            if (s.get("skill_ref") or {}).get("skill_id") == SKILL]
    assert pins == [{"skill_id": SKILL, "version": "1.7.0"},  # #3260 R-15 (1.6.0: #3166 R-14; 1.5.0: #2993 R-13)
                    {"skill_id": SKILL, "version": "1.1.0"},
                    {"skill_id": SKILL, "version": "1.1.0"}]   # W1-01 @1.4.0 (#2841; 1.3.0 = #2412); W2 + block @1.1.0
    assert (w1["version"], inc151["version"]) == ("1.164.0", "1.11.8")  # #2841: W1-01 1.108.0 (ack_comment); #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420: W1-01 1.60.0 (s08d image shrink); #2413 R-11: W1-01 1.59.0; #2411-#2413: W1-01 1.58.0 (fields_plan@1.3.0, route@1.1.0); #2345: W1-01 1.53.0 (s03v_requester_version); #2357: W1-01 1.52.0 (fields_plan@1.2.0); #2201 K5: W1-01 1.50.0 (s06_chat_confirm); #2333: W1-01 1.49.0 (s03r_required), INC-15.1 1.11.2 (required_check@1.1.0)  # #2538: W1-01 1.71.1 (ams_required_fields 1.1.13); #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
