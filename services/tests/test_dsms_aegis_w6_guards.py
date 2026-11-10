"""Spec ams-dsms-aegis R-3 / R-4, T-5 / T-6 — review findings P1-a, P1-b, P2-c pinned on the W6 pack.

  * P1-a: every ``mock_servers`` host of the SR-05.1 / SR-17.1 goldens is the base_url host of a
    pack server (a golden that talks to another pod measures the wrong process);
  * P1-b: ``shop_code`` of SR-05.1 (the key of every DSMS write) carries a ``pattern`` — a code
    with a space or a different length never reaches the exact-code guard, so it cannot create a
    twin of an existing shop;
  * P2-c: SR-17.1 tells "the shop has no province" apart from "the region does not contain it".
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
GOLDEN_DIR = ROOT / "services/tests/fixtures/workflow_golden"
WORKFLOWS = ("wf_ams_sr_05_1", "wf_ams_sr_17_1")


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _workflow(wf: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf)


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("suffix", ("", "_broken"))
def test_golden_mock_hosts_are_the_pack_server_hosts(wf, suffix):
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    config = json.loads((GOLDEN_DIR / f"{wf}{suffix}.jsonl").read_text(encoding="utf-8").splitlines()[0])["golden_config"]
    for key, url in config["mock_servers"].items():
        base = servers[key].get("base_url")
        if base:  # a server without a pack base_url (jira-confluence) is resolved by the platform
            assert urlparse(url).netloc == urlparse(base).netloc, (wf, key, url, base)
        else:
            assert key == "jira-confluence", f"{key}: no base_url in the pack, nothing to compare"


def _shop_code_input() -> dict:
    return next(i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"] if i["name"] == "shop_code")


@pytest.mark.parametrize("code", ("82433", "89901", "58123"))
def test_shop_code_pattern_accepts_the_template_codes(code):
    assert re.fullmatch(_shop_code_input()["pattern"], code)


@pytest.mark.parametrize("code", ("89901 ", " 89901", "8990", "899011", "189904", "89901\n", "abcde", "", "9990 1"))
def test_shop_code_pattern_refuses_what_could_become_a_twin_shop(code):
    assert not re.fullmatch(_shop_code_input()["pattern"], code)


def test_the_region_check_has_a_verdict_for_a_shop_without_province():
    """province_unknown sits after region_not_found and BEFORE the contains/mismatch pair (chain order = precedence)."""
    steps = _workflow("wf_ams_sr_17_1")["definition"]["steps"]
    step = next(s for s in steps if s.get("id") == "s01d_region_check")
    text = json.dumps(step, ensure_ascii=False)
    order = [text.index(v) for v in ("shop_not_found", "region_not_found", "province_unknown", "region_contains_province")]
    assert order == sorted(order)


def test_shop_value_is_a_required_input_so_a_missing_one_fails_loud():
    """OQ-12 / AD-14: no soft 'read only' path — without shop_value the run is refused at the input."""
    inputs = {i["name"]: i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"]}
    assert inputs["shop_value"].get("required") is True
    steps = json.dumps(_workflow("wf_ams_sr_05_1")["definition"]["steps"], ensure_ascii=False)
    assert "no_value" not in steps


_VALUE = {"code": "89903", "name": "Nhà thuốc Mock", "status": True, "shopType": ["01"], "nameOnBill": "NT Mock",
          "shopScope": "01", "legalEntity": "01", "address": "1 Đường Mock", "province": "01", "district": "001",
          "ward": "00001", "region": "00901", "area": "01901", "regionInsurance": "3", "provinceInside": "01911",
          "regulatedProvince": "911", "regulatedWard": "90101", "regulatedAddress": "1 Đường Mock",
          "wareHouseHO": "80001", "wareHouseHOMRP": "80001"}


@pytest.mark.parametrize("step", ("s04c_update_dsms_shop", "s05_create_dsms_shop", "s06b_create_dsms_warehouse"))
def test_a_write_needs_all_20_shop_fields_not_only_the_matching_code(step):
    """AD-14: the real aegis tool only declares `value: object`, so completeness is checked by the workflow guard."""
    from services.runtime.specs.guard import eval_guard_strict

    guard = next(x for x in _workflow("wf_ams_sr_05_1")["definition"]["steps"] if x.get("id") == step)["guard"]
    assert len(_VALUE) == 20

    def ok(value):
        # a state in which the shop lookups would let this very step run
        vars_ = {"shop_code": "89903", "shop_value": value,
                 "s04a_find_dsms_shop": {"total": 1, "items": [{"id": "x", "code": "89903"}]},
                 "s06a_find_dsms_warehouse": {"total": 0, "items": []}, "s05_create_dsms_shop": {"id": "n"}}
        if step == "s05_create_dsms_shop":
            vars_["s04a_find_dsms_shop"] = {"total": 0, "items": []}
        return eval_guard_strict(guard, vars_, raise_with=lambda m, **_: RuntimeError(m))

    assert ok(dict(_VALUE)) is True
    for key in _VALUE:
        assert ok({k: v for k, v in _VALUE.items() if k != key}) is False, key
    assert ok({**_VALUE, "address": ""}) is False
    assert ok({**_VALUE, "shopType": []}) is False
    assert ok({**_VALUE, "status": False}) is True  # a closed shop is a valid value
