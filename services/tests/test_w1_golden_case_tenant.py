"""The tenant each W1-01 golden case runs in (#2559): ONE field, ``case["tenant"]``.

The runtime decides a run's tenant from the run (``runs.tenant_id``); the golden engine takes it
from the case, never derives it. ``ams_pl_tenant`` is only CHECKED here (a project with a row
must agree with its cases). The real runner ignores unknown case keys, so the field is validated
in this lint: a typo, a tenant outside the deployment, or a ``<id>.<tenant>`` literal of another
tenant in a case would otherwise be silent.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    golden_case_tenant, golden_tenant_groups, run_golden_by_tenant,
)

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
INSTANCE = re.compile(r"\b(wf_[a-z0-9_]+)\.(fptshop|long_chau)\b")


def _cases() -> list[dict]:
    return [json.loads(ln) for ln in GOLDEN.read_text("utf-8").splitlines()[1:] if ln.strip()]


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def test_every_case_names_a_tenant_of_the_deployment():
    tenants = set(_pack()["deployment"]["tenants"])
    cases = _cases()
    assert cases and all("tenant" in c for c in cases), [c["id"] for c in cases if "tenant" not in c]
    assert {c["tenant"] for c in cases} <= tenants


def test_a_case_tenant_agrees_with_ams_pl_tenant_where_the_project_has_a_row():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_pl_tenant")
    by_project = {r["project"]: r["tenant"] for r in table["rows"]}
    checked = 0
    for case in _cases():
        project = case["trigger"]["inputs"]["ticket"]["key"].split("-")[0]
        if project in by_project:
            checked += 1
            assert case["tenant"] == by_project[project], (case["id"], project)
    assert checked > 100  # QADS has no row: its case carries the tenant explicitly (+ a _comment)


def test_an_instance_literal_in_a_case_carries_the_cases_own_tenant():
    for case in _cases():
        for wf, tenant in INSTANCE.findall(json.dumps(case["expect"], ensure_ascii=False)):
            assert tenant == case["tenant"], (case["id"], f"{wf}.{tenant}")


def test_the_case_tenant_is_read_in_one_place():
    config = {"workflow_id": "wf_ams_w1_01.long_chau"}
    assert golden_case_tenant({"tenant": "fptshop"}, config) == "fptshop"
    assert golden_case_tenant({}, config) == "long_chau"
    assert golden_case_tenant({}, {"workflow_id": "wf_x"}, "fptshop") == "fptshop"
    groups = golden_tenant_groups([json.dumps({"golden_config": {"workflow_id": "wf_a.long_chau"}}),
                                   json.dumps({"id": "a", "tenant": "fptshop"}),
                                   json.dumps({"id": "b"})])
    assert {t: [json.loads(x).get("id") for x in g[1:]] for t, g in groups.items()} == {
        "fptshop": ["a"], "long_chau": ["b"]}
    assert all(json.loads(g[0])["golden_config"]["workflow_id"] == "wf_a" for g in groups.values())


def test_a_replay_in_another_tenant_than_the_case_fails(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    lines = GOLDEN.read_text("utf-8").splitlines()
    fads = next(ln for ln in lines[1:] if json.loads(ln)["tenant"] == "fptshop")
    golden = tmp_path / "g.jsonl"
    golden.write_text("\n".join([json.dumps({"golden_config": {
        **json.loads(lines[0])["golden_config"], "workflow_id": "wf_ams_w1_01"}}), fads]) + "\n", "utf-8")
    with pytest.raises(AssertionError, match="run_golden_by_tenant"):
        run_golden(golden, tmp_path / "out", compile_workflows(_pack(), "long_chau"),
                   tenant="long_chau")
    assert run_golden_by_tenant  # the supported door
