"""#2648 — SR-05.1 1.7.2: the card's pickers, and the two faults of the live try TADS-68012 (dev EKS, 02/12).

Live (``run_27f5129a7ca94900``, approved by the Monitor, 3 shops 89997 / 89998 / 58998):
* every shop's «Mã kết nối kho» was prefilled with shop 1's ``L9997`` (the repeat entry suggested
  ``s01c…0.sug_connector``), the approval sent it (``connector_code_2/_3 = L9997``) and the
  warehouses of 89998 / 58998 were created with the name ``L9997``;
* the read-back ``s07a`` named its Monitor through ``${item.monitorEmail}`` but s06e's records carry
  ``monitor_email``: no actor ⇒ the three reads were refused (``auth``) and the hand-over HELD
  (``SystemFaultHeld``), no evidence, no comment.
1.7.2 reads both per shop, adds the pickers «Phạm vi shop» / «Trạng thái» (pack tables, DSMS has no
master list — OQ-22) and «Bỏ qua shop» (the table's own codes). Offline: the shipped pack, the real
``column_derive`` op and the real ``approval_repeat`` expansion.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pandas as pd

from services.runtime.approval_amendments import suggested_values
from services.runtime.approval_repeat import expand_definition, repeat_problems
from services.tests.test_ams_2504_sr051_ksnh import _row, _ticket
from services.tests.test_dsms_aegis_w6_guards import _lookup, _workflow

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"


def _definition() -> dict:
    return _workflow("wf_ams_sr_05_1")["definition"]


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _definition()["steps"]}


def _entries(definition: dict | None = None) -> dict[str, dict]:
    card = next(s for s in (definition or _definition())["steps"] if s["id"] == "s02_approval")
    return {e["name"]: e for e in card["editable_inputs"] if isinstance(e, dict)}


def _shops_in(shops: list[dict]) -> list[dict]:
    """s01e_shops_in's own ``list`` derivation on the lookup's shops (real column_derive op)."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps()["s01e_shops_in"]
    row = {k: None for k in step["inputs"]["rows"][0]}
    row.update(shops=shops, edits={}, refs=[], ksnh_rows=len(shops))
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()["list"]


def test_each_shop_suggests_its_own_connector_code():
    """TADS-68012: the three warehouses must be named L9997 / L9998 / VX998, not L9997 three times."""
    got = _lookup(shop_code=None, description=_ticket(_row("89997"), _row("89998"), _row("58998")))
    items = _shops_in(got["shops"])
    assert [i["sugConnector"] for i in items] == [["L9997"], ["L9998"], ["VX998"]]
    # the card, opened by the platform for this run: shop k's field reads shop k's suggestion
    board = {"s01c_lookup": {"rows_derived": [got]}, "s01f_shop_value": {"rows_derived": items}}
    opened = _entries(expand_definition(_definition(), "s02_approval", board))
    assert suggested_values(opened["connector_code"], board) == ["L9997"]
    assert suggested_values(opened["connector_code_2"], board) == ["L9998"]
    assert suggested_values(opened["connector_code_3"], board) == ["VX998"]


def test_no_repeat_entry_of_any_shipped_card_suggests_the_first_element_for_all():
    """The generic rule (``repeat_problems``, run by pack_lint ``check_approvals``): a repeat entry's
    suggestion reads its own element; red on SR-05.1 1.7.1 (``connector_code``)."""
    bad = {}
    for path in sorted(PACKS.glob("*.json")):
        for wf in json.loads(path.read_text("utf-8")).get("workflows") or []:
            problems = repeat_problems(wf.get("definition"))
            if problems:
                bad[f"{path.name}:{wf['id']}"] = problems
    assert bad == {}


def test_every_per_person_read_names_a_key_its_list_carries():
    """TADS-68012 s07a: a for_each ``actor_from`` names a key the walked list's items carry (read
    on the producer's derivation), else the per-person read has nobody and is refused (auth)."""
    steps = _steps()
    for sid, step in steps.items():
        fe = step.get("for_each") or {}
        if not fe.get("actor_from"):
            continue
        key = re.fullmatch(r"\$\{item\.([A-Za-z0-9_]+)\}", fe["actor_from"]).group(1)
        src = re.fullmatch(r"\$\{([a-z0-9_]+)\.rows_derived\.(?:0\.)?([A-Za-z0-9_]+)\}", fe["over"])
        producer = steps[src.group(1)]
        exprs = {d["as"]: d["expr"] for d in producer["params"]["derivations"]}
        if src.group(2) in exprs:  # a list column: its items are dicts built in that expression
            body = exprs[src.group(2)]
        else:  # ``records``: the rows of a step that reads a list column of an earlier step
            rows = producer["inputs"]["rows"]
            up = re.fullmatch(r"\$\{([a-z0-9_]+)\.rows_derived\.0\.([A-Za-z0-9_]+)\}", rows)
            body = next(d["expr"] for d in steps[up.group(1)]["params"]["derivations"] if d["as"] == up.group(2))
        assert f"'{key}':" in body, f"{sid}: actor_from {key!r} is not a key of {fe['over']}"
    assert steps["s07a_get_dsms_shop"]["for_each"]["actor_from"] == "${item.monitor_email}"


def test_scope_and_status_are_picked_from_pack_tables_the_check_accepts():
    entries = _entries()
    tables = {t["name"]: t for t in json.loads((PACKS / "ams-w6-access-config-admin.json").read_text("utf-8"))["tables"]}
    inputs = {i["name"]: i for i in _definition()["inputs"]}
    for name, table in (("shop_scope", "dsms_shop_scope"), ("shop_status", "dsms_shop_status")):
        assert entries[name]["x-agentos-options-from"] == {"table": table, "value": "code", "label": "name"}
        codes = [r["code"] for r in tables[table]["rows"]]
        # the picker offers exactly what the run input accepts (no value the write would refuse)
        assert all(re.fullmatch(inputs[name]["pattern"], c) for c in codes), name
    assert [(r["code"], r["name"]) for r in tables["dsms_shop_scope"]["rows"]] == [("1", "Nội thành"), ("0", "Ngoại thành")]
    assert [r["code"] for r in tables["dsms_shop_status"]["rows"]] == ["true", "false"]


def test_skip_shops_is_a_multi_pick_of_the_table_codes():
    entry = _entries()["skip_shops"]
    assert entry["multiple"] is True and entry["suggested"] == "${s01c_lookup.rows_derived.0.codes}"
    assert entry["show_when"] == "s01c_lookup.rows_derived.0.ksnh_rows >= 2"
    got = _lookup(shop_code=None, description=_ticket(_row("89997"), _row("89998"), _row("58998")))
    assert suggested_values(entry, {"s01c_lookup": {"rows_derived": [got]}}) == ["89997", "89998", "58998"]
    # the card stores a multi-value one per line; the plan reads that form
    plan = next(d["expr"] for d in _steps()["s04b_plan"]["params"]["derivations"] if d["as"] == "skip_codes")
    assert "'\\n'" in plan


def test_sr_05_1_is_bumped():
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.10.1"  # 1.10.0: #2924 issue_type_to; 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
