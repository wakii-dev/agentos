"""Factory S1d — the two platform pieces the finished packs need.

* ``deployment.workflow_tenants`` (G-c, R-14): a workflow the template scopes to fewer
  tenants installs only there — ``pack_v2.instance_view`` leaves it (and its intent
  label) out of the other tenants' instances; malformed scope fails loud at load; the
  ticket-trigger tenancy check runs over the workflow's OWN tenants;
* ``reconcile`` on an EMPTY side (no upstream rows, no schema): the declared key /
  compare columns are supplied so every row of the other side is ``missing_*`` (INC-16.2
  rejected return); a side WITH rows lacking a key still fails loud.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.workforce_seed import pack_v2

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"


def _w7() -> dict:
    return json.loads((PACKS / "ams-w7-data-export.json").read_text(encoding="utf-8"))


def test_a_scoped_workflow_is_left_out_of_the_other_tenants_instance():
    # #2613 (spec ams-sr-data-export R-2): SR-06.1 (ICT) is FPT Shop only, SR-07.1 / 08.1 Long Châu
    pack = _w7()
    assert pack["deployment"]["workflow_tenants"] == {"wf_ams_sr_06_1": ["fptshop"],
                                                      "wf_ams_sr_07_1": ["long_chau"],
                                                      "wf_ams_sr_08_1": ["long_chau"]}
    fpt = pack_v2.instance_view(pack, "fptshop")
    # #2830: the ONE mail result flow serves both tenants (no workflow_tenants entry)
    assert [w["id"] for w in fpt["workflows"]] == ["wf_ams_sr_06_1.fptshop",
                                                   "wf_ams_sr_data_export_mail_result.fptshop"]
    assert fpt["intent_labels"] == ["workflow:wf_ams_sr_06_1.fptshop",
                                    "workflow:wf_ams_sr_data_export_mail_result.fptshop"]
    lc = pack_v2.instance_view(pack, "long_chau")
    assert [w["id"] for w in lc["workflows"]] == ["wf_ams_sr_07_1.long_chau",
                                                  "wf_ams_sr_08_1.long_chau",
                                                  "wf_ams_sr_data_export_mail_result.long_chau"]
    assert lc["intent_labels"] == ["workflow:wf_ams_sr_07_1.long_chau",
                                   "workflow:wf_ams_sr_08_1.long_chau",
                                   "workflow:wf_ams_sr_data_export_mail_result.long_chau"]
    assert pack_v2.workflow_scope(pack, "wf_ams_sr_06_1") == ["fptshop"]


@pytest.mark.parametrize(("scope", "match"), [
    ({"wf_nope": ["long_chau"]}, "not a workflow of this pack"),
    ({"wf_ams_sr_07_1": []}, "non-empty array"),
    ({"wf_ams_sr_07_1": ["long_chau", "long_chau"]}, "distinct"),
    ({"wf_ams_sr_07_1": ["tenant_x"]}, "not in deployment.tenants"),
])
def test_a_malformed_scope_fails_loud(scope, match):
    pack = _w7()
    pack["deployment"]["workflow_tenants"] = scope
    with pytest.raises(pack_v2.PackShapeError, match=match):
        pack_v2.workflow_tenants(pack)


def test_a_scope_needs_an_ho_shared_pack():
    pack = _w7()
    pack["deployment"] = {"kind": "tenant", "workflow_tenants": {"wf_ams_sr_07_1": ["x"]}}
    pack["tenant_id"] = "long_chau"
    with pytest.raises(pack_v2.PackShapeError, match="ho_shared"):
        pack_v2.workflow_tenants(pack)


def test_a_tenant_with_no_workflow_in_scope_is_refused():
    pack = _w7()
    pack["deployment"]["workflow_tenants"]["wf_ams_sr_06_1"] = ["long_chau"]
    pack["deployment"]["workflow_tenants"]["wf_ams_sr_data_export_mail_result"] = ["long_chau"]
    with pytest.raises(pack_v2.PackShapeError, match="no workflow in scope"):
        pack_v2.instance_view(pack, "fptshop")


def test_ticket_tenancy_is_checked_over_the_workflow_s_own_tenants():
    """A ticket workflow scoped to ONE tenant needs a value for that tenant only."""
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = copy.deepcopy(pack["workflows"][0])
    pack["deployment"]["workflow_tenants"] = {wf["id"]: ["long_chau"]}
    del pack["deployment"]["tenant_params"]["fptshop"]
    pack_v2.check_tenant_scoping(pack, [wf])  # fptshop has no value — not its tenant
    pack["deployment"].pop("workflow_tenants")
    with pytest.raises(pack_v2.PackShapeError, match="fptshop"):
        pack_v2.check_tenant_scoping(pack, [wf])


def _reconcile(left: pd.DataFrame, right: pd.DataFrame) -> pd.DataFrame:
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.reconcile import execute

    params = {"key": ["amount"], "compare_fields": [], "tolerance": 0, "on_mismatch": "flag"}
    return asyncio.run(execute(params, {"left": left, "right": right},
                               OpContext(expr=None)))


def test_an_empty_side_reconciles_to_missing_rows_instead_of_failing():
    right = pd.DataFrame([{"type": "thu", "amount": 100}, {"type": "thu", "amount": 200}])
    out = _reconcile(pd.DataFrame([]), right)
    assert sorted(out["_match"]) == ["missing_left", "missing_left"]
    out = _reconcile(right, pd.DataFrame([]))
    assert sorted(out["_match"]) == ["missing_right", "missing_right"]


def test_a_side_with_rows_but_no_key_still_fails_loud():
    from services.runtime.operations.base import OperationError

    with pytest.raises(OperationError, match="left missing key columns"):
        _reconcile(pd.DataFrame([{"sku": "A"}]), pd.DataFrame([{"amount": 1}]))
