"""pack_lint ``card_order`` + SR-05.1 card order (GitLab #3104).

A card field whose choices read another card field is listed after it. Offline (no DB, no
network), same harness as ``test_pack_lint_display_labels.py``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from _pack_lint_card_order import check_card_order, parents_of  # noqa: E402

W6 = (ROOT / "services" / "runtime" / "workforce_seed" / "packs"
      / "ams-w6-access-config-admin.json")

#: #3104 - the order the approver fills SR-05.1 in (AMS anh Khải), one group per line.
SR_05_1_CARD = [
    "skip_shops", "shop_name", "short_name", "shop_type", "shop_status", "shop_scope",
    "shop_features", "name_on_bill", "legal_entity",
    "region", "area", "province_inside",
    "province", "district", "ward", "old_address", "short_address",
    "regulated_province", "regulated_ward", "regulated_address", "regulated_short_address",
    "warehouse_ho", "warehouse_ho_mrp", "warehouse_ho_vaccine", "connector_code",
    "cash_account", "cash_account_name", "region_insurance",
]


def _field(name: str, parent: str | None = None, suffix: str = "") -> dict:
    entry: dict = {"name": name}
    if parent:
        entry["x-agentos-options-from"] = {
            "server": "s", "tool": "t",
            "arguments": {"TenantName": "${s01_lookup.rows_derived.0.tenant}",
                          "parent": "${" + parent + suffix + "}"}}
    return entry


def _card(*entries: dict) -> dict:
    return {"steps": [{"id": "s02", "type": "approval", "editable_inputs": list(entries)}]}


def test_child_listed_before_its_parent_is_flagged():
    found = check_card_order(_card(_field("district", "province"), _field("province")), "$.w[0]")
    assert [(f.check, f.where) for f in found] == [
        ("card_order", "$.w[0].step[s02].editable_inputs[district]")]
    assert "'province'" in found[0].message and found[0].blocks


def test_parent_first_is_clean_also_with_the_per_shop_suffix():
    assert check_card_order(_card(_field("province"), _field("district", "province", "{s}")), "$") == []


def test_a_chain_is_checked_link_by_link():
    card = _card(_field("region"), _field("ward", "district"), _field("district", "province"),
                 _field("province", "region"))
    assert [f.where.rsplit("[", 1)[1] for f in check_card_order(card, "$")] == [
        "ward]", "district]"]


def test_step_outputs_and_unknown_names_are_not_card_fields():
    entry = _field("district")
    entry["x-agentos-options-from"] = {"arguments": {"a": "${s01.rows_derived.0.x}", "b": "${elsewhere}"}}
    assert parents_of(entry) == ["elsewhere"]
    assert check_card_order(_card(entry, _field("other")), "$") == []


def test_only_approval_steps_are_judged():
    card = {"steps": [{"id": "s", "type": "tool", "editable_inputs": [
        _field("district", "province"), _field("province")]}]}
    assert check_card_order(card, "$") == []


def _sr_05_1_card() -> list[dict]:
    pack = json.loads(W6.read_text(encoding="utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_05_1")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s02_approval")
    return step["editable_inputs"]


def test_sr_05_1_card_follows_the_chosen_order():
    assert [e["name"] for e in _sr_05_1_card()] == SR_05_1_CARD


@pytest.mark.parametrize("child,parent", [
    ("area", "region"), ("province_inside", "area"), ("province", "region"),
    ("district", "province"), ("ward", "district"),
    ("regulated_province", "region"), ("regulated_ward", "regulated_province")])
def test_sr_05_1_parents_come_before_children(child, parent):
    names = [e["name"] for e in _sr_05_1_card()]
    assert names.index(parent) < names.index(child)


def test_sr_05_1_card_passes_the_rule():
    wf_card = {"steps": [{"id": "s02_approval", "type": "approval",
                          "editable_inputs": _sr_05_1_card()}]}
    assert check_card_order(wf_card, "$") == []
