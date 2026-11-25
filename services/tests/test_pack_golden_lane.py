"""``scripts/e2e/pack_golden_e2e.py`` — the data-driven `pack_goldens` lane (spec
ams-inc-08-1-aegis R-5). Offline: the row → plan derivation (tenant instance, hand-off
targets, servers that forward the requester's own token) and the lane's verdicts — a missing
precondition SKIPS with the reason (exit 0, printed ``K skipped``), a failing golden is exit 1.
The cluster half runs on dev EKS only (scripts/e2e-local.sh --only pack_goldens)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_E2E = Path(__file__).resolve().parents[2] / "scripts" / "e2e"
if str(_E2E) not in sys.path:
    sys.path.insert(0, str(_E2E))

import pack_golden_e2e as LANE  # noqa: E402

INC08 = {"workflow_id": "wf_ams_inc_08_1", "tenant": "fptshop",
         "golden": "services/tests/fixtures/workflow_golden/wf_ams_inc_08_1.jsonl"}


@pytest.mark.parametrize("row", LANE.load_rows(), ids=lambda r: r["workflow_id"])
def test_every_listed_golden_plans(row):
    plan = LANE.plan_row(row)
    assert plan.instance in plan.needed and plan.golden.is_file()
    assert set(plan.requester_roles) <= set(plan.roles)


def test_inc08_plan_derives_instance_handoff_target_and_company_sso_servers():
    plan = LANE.plan_row(INC08)
    assert plan.instance == "wf_ams_inc_08_1.fptshop"
    assert plan.needed == {
        # 1.10.1: #2367 (ba177e15) code-prefixed name; 1.10.0: #2361
        "wf_ams_inc_08_1.fptshop": ("ams-w2-order-payment-investigation", "1.10.2"),  # e7645ea5: shop_value hand-off (#2480)
        "wf_ams_w1_02.fptshop": ("ams-w1-ticket-coordination",
                                   plan.needed["wf_ams_w1_02.fptshop"][1])}
    assert plan.company_sso_servers == ["ict-order-read"]
    assert plan.requester_roles == ["requester"]


def test_the_tenant_is_derived_when_the_pack_deploys_the_workflow_to_one_tenant():
    assert LANE.plan_row({k: v for k, v in INC08.items() if k != "tenant"}).tenant == "fptshop"


def test_a_row_naming_another_workflow_than_its_golden_fails_loud():
    with pytest.raises(LANE.RowError, match="golden of 'wf_ams_inc_08_1'"):
        LANE.plan_row({**INC08, "workflow_id": "wf_ams_inc_03_1"})


@pytest.mark.parametrize("data", [{}, {"goldens": []}, {"goldens": [{"golden": "x"}]}])
def test_a_malformed_rows_file_fails_loud(tmp_path, data):
    path = tmp_path / "rows.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(LANE.RowError):
        LANE.load_rows(path)


def _offline(monkeypatch, *, mocks_missing=(), no_sso=(), published=True, golden_ok=True):
    plan = LANE.plan_row(INC08)
    monkeypatch.setattr(LANE, "load_rows", lambda: [INC08])
    monkeypatch.setattr(LANE.L, "_assert_sandbox", lambda: None)
    monkeypatch.setattr(LANE, "_mock_missing", lambda _p: list(mocks_missing))
    monkeypatch.setattr(LANE, "_requesters_without_sso", lambda _p: list(no_sso))
    monkeypatch.setattr(LANE, "_published", lambda inst: (
        f"published|{plan.needed[inst][1]}" if published else ""))
    monkeypatch.setattr(LANE, "_install", lambda pack: "exit 2: invalid pack")
    ran: list[str] = []
    monkeypatch.setattr(LANE, "run_row", lambda p, report: (
        ran.append(p.instance), report.record("G golden", golden_ok, "scored")))
    return ran


def test_a_requester_without_company_sso_skips_with_the_reason(monkeypatch, capsys):
    ran = _offline(monkeypatch, no_sso=["requester=e2e.finance.lead"])
    assert LANE.main() == 0 and ran == []
    out = capsys.readouterr().out
    assert "1 skipped" in out and "#1596" in out and "requester=e2e.finance.lead" in out


def test_a_missing_mock_skips_before_the_sso_check(monkeypatch, capsys):
    ran = _offline(monkeypatch, mocks_missing=["ict-order-read (MockControlError: …)"])
    assert LANE.main() == 0 and ran == []
    assert "mcp-mocks.yaml" in capsys.readouterr().out


def test_a_failing_golden_fails_the_lane(monkeypatch):
    ran = _offline(monkeypatch, golden_ok=False)
    assert LANE.main() == 1 and ran == ["wf_ams_inc_08_1.fptshop"]


def test_an_instance_the_installer_cannot_publish_fails_without_running_the_golden(monkeypatch,
                                                                                   capsys):
    ran = _offline(monkeypatch, published=False)
    assert LANE.main() == 1 and ran == []
    assert "invalid pack" in capsys.readouterr().out


def test_all_preconditions_met_runs_the_golden_and_passes(monkeypatch, capsys):
    ran = _offline(monkeypatch)
    assert LANE.main() == 0 and ran == ["wf_ams_inc_08_1.fptshop"]
    assert "3/3 checks passed" in capsys.readouterr().out
