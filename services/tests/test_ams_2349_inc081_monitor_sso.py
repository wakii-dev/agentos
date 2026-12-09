"""#2349 (spec ams-use-case-contract R-10) — INC-08.1 reads RSA ICT as the ticket's Monitor.

E2E FADS-52332 (2026-11-19): W1-01 1.49.0 run_d3bb414dc3ab4910 handed the ticket to INC-08.1
1.7.2 run_b5e393f5771d440d, whose ``s01a_get_order_by_order_code[0]`` failed verbatim
"FPTShop — đọc đơn hàng và thanh toán chỉ nhận yêu cầu từ tài khoản công ty, nhưng anh chị đang
đăng nhập bằng tên đăng nhập và mật khẩu": ``ict-order-read`` is ``token_strategy: user`` and an
automatic hand-off runs on behalf of the W1-01 owner (an internal account). Same fix as INC-03.1 /
INC-14.1 / INC-15.1 (khuôn #2065, ADR-0103), data only:

* ``ict-order-read`` is ``item_actor_sso`` in INC-08.1's definition only (server-level stays
  ``user`` for SR-02.1 / SR-23.x);
* every order read is a ``for_each`` item ``{code, monitor_email}`` whose ``actor_from`` is the
  item's ``monitor_email`` — the ticket's Monitor (``s00a_jira_get_issue.monitor_email``, as
  INC-03.1 / INC-14.1); the run input ``monitor`` (W1-01 hand-off) is not a second source;
* no Monitor on the ticket ⇒ an empty lookup (0 RSA calls) and a degraded run that names why,
  no conclusion (golden ``no_monitor_degrades``).

Offline (no DB): the shipped pack, the real ``derive_column`` op, the platform ``child_step``
stamp and the golden file. Red when reverted: each test.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.step_for_each import child_step
from services.tests.test_ams_2121_sr23_gapfix import _derive, _pack, _steps

WF = "wf_ams_inc_08_1"
CODES, READ, FOLD = "s00c_order_codes", "s01a_get_order_by_order_code", "s01b_order_list"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
MON = "monitor.mau08@mock.example"
HAS = f"{CODES}.rows_derived.0.has_monitor"


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _cases(name: str = WF) -> dict[str, dict]:
    rows = (GOLDEN / f"{name}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _row(monitor_email, codes=("ICT-T-1", "ICT-T-2")) -> dict:
    return {"typed": list(codes), "single": None, "summary": "Ticket", "description": "",
            "monitor_email": monitor_email}


def test_every_rsa_ict_read_runs_as_the_monitor_and_only_in_inc_08_1():
    wf = _wf()
    assert wf["version"] == "1.11.1"  # #2474: 1.11.0 (ghi chú mang nguyên nhân); #2361 on top of #2349
    assert wf["definition"]["mcp_server_strategies"] == {"ict-order-read": "item_actor_sso"}
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    assert servers["ict-order-read"]["token_strategy"] == "user"  # SR-02.1 / SR-23.x unchanged
    others = {w["id"] for w in _pack()["workflows"] if w["id"] != WF and
              (w["definition"].get("mcp_server_strategies") or {}).get("ict-order-read")}
    assert others == {"wf_ams_sr_23_1", "wf_ams_sr_23_2", "wf_ams_sr_23_3", "wf_ams_sr_20_1"}  # #2523: SR-23.2 joined (its own override, test_ams_2523); #2756: SR-20.1 reads as the Monitor (actor_from monitor_email)
    calls = {sid: s for sid, s in _steps(WF).items()
             if (s.get("skill_ref") or {}).get("skill_id", "").startswith("mcp_ict_")}
    assert set(calls) == {READ}  # the one aegis read of INC-08.1
    for sid, step in calls.items():
        each = step["for_each"]
        assert each["actor_from"] == "${%s.monitor_email}" % each["as"], sid
        assert each["over"] == f"${{{CODES}.rows_derived.0.lookup}}", sid
        assert step["params"] == {"order_code": "${%s.code}" % each["as"]}, sid


def test_the_lookup_carries_the_ticket_monitor_and_is_empty_without_one():
    steps = _steps(WF)
    assert steps[CODES]["inputs"]["rows"][0]["monitor_email"] == \
        "${s00a_jira_get_issue.monitor_email?}"
    (got,) = _derive(WF, CODES, [_row(MON)])
    assert got["has_monitor"] == 1
    assert got["lookup"] == [{"code": "ICT-T-1", "monitor_email": MON},
                             {"code": "ICT-T-2", "monitor_email": MON}]
    for blank in ("", None):
        (none,) = _derive(WF, CODES, [_row(blank)])
        assert (none["has_monitor"], none["lookup"]) == (0, []), blank
        assert none["run_codes"] == ["ICT-T-1", "ICT-T-2"]  # the codes are still read


def test_each_order_read_is_stamped_with_the_monitor_as_the_acting_person():
    """The platform stamp (``child_step`` → ``inputs._item_actor_sub``) the hub's
    ``item_actor_sso`` reads: the Monitor of the item, never the run's owner."""
    step = {**_steps(WF)[READ], "inputs": {"step_id": READ}}
    (got,) = _derive(WF, CODES, [_row(MON)])
    for i, item in enumerate(got["lookup"]):
        child = child_step(step, i, item)
        assert child["inputs"]["_item_actor_sub"] == MON
    # the golden pins the same items: every concluding ticket names its Monitor
    lookup = _cases()["all_payments_paid"]["expect"]["decisions"][
        f"outputs.{CODES}.rows_derived.0.lookup"]
    assert [child_step(step, 0, x)["inputs"]["_item_actor_sub"] for x in lookup] == [MON]


def test_no_monitor_degrades_with_no_rsa_call_and_no_conclusion():
    steps = _steps(WF)
    fold = steps[FOLD]
    assert fold["guard"].endswith(f" and {HAS} == 1")
    assert steps["s01c_order_rows"]["guard"] == fold["guard"]  # one gate for the fold
    # s01b owns the one reason: the later steps stay quiet without a Monitor (as with no code)
    for sid in ("s01d_payments", "s01h_gateway_rows"):
        assert f"{HAS} != 1" in steps[sid]["degrade_when_skipped"]["unless"], sid
    case = next(c for c in fold["degrade_when_skipped"]["cases"] if f"{HAS} != 1" in c["when"])
    assert case["reason"].startswith("Ticket chưa có Monitor — INC-08.1 tra RSA ICT bằng phiên "
                                     "đăng nhập của Monitor")
    golden = _cases()["no_monitor_degrades"]
    (record,) = golden["mock"]["records"]["jira-requester-read"]
    assert "monitor_email" not in record["outputs"]["jira_get_issue"]
    d = golden["expect"]["decisions"]
    assert (d["run.status"], d["calls.ict-order-read.getOrderByOrderCode"], d["writes"]) == \
        ("degraded", 0, 0)
    assert d["steps.s03h_handoff.status"] == "skipped"


def test_every_other_golden_ticket_has_a_monitor():
    for name in (WF, f"{WF}_broken"):
        for cid, case in _cases(name).items():
            if cid == "no_monitor_degrades":
                continue
            for rec in case["mock"]["records"]["jira-requester-read"]:
                assert rec["outputs"]["jira_get_issue"]["monitor_email"] == MON, (name, cid)


def test_the_hand_off_carries_the_ticket_monitor_to_w1_02(tmp_path):
    """AD-8 (#2067/#2212), as INC-03.1 s06i / INC-14.1 s03e: W1-02 opens its conclusion lane
    (``s02h_ticket_state.conclusion_lane`` ⇒ ``s05c_conclusion_approval``) only when the
    hand-off names the Monitor — its Jira username, a business key (another Monitor ⇒ new card)."""
    from services.tests.test_s3_w2_golden import INC08_ROUTES, _inc08_handoffs

    params = _steps(WF)["s03h_handoff"]["params"]
    assert params["handoff_inputs"]["monitor"] == "${s00a_jira_get_issue.monitor_name?}"
    assert "monitor" in params["business_keys"]
    code, _scores, runs = _inc08_handoffs(tmp_path)
    assert code == 0
    for cid in INC08_ROUTES:
        assert runs[cid][1]["monitor"] == "monitor.mau08", cid
