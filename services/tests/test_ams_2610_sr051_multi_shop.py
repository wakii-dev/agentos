"""#2610 — SR-05.1 1.7.0 writes any number of shops in one run (spec ams-sr-05-1-go-live R-17..R-19, AD-31..AD-38).

One shop per row of the KSNH table (cap 200). The card opens a set of fields per shop (``repeat``), a
text field lists the shops AMS does not want written (``skip_shops``, shown only for 2+ rows), and
every read / write stage runs as a ``for_each`` over the shop list. Offline: the shipped pack only; the
end-to-end behaviour (read, approve, write, evidence) is the golden of the pack
(``wf_ams_sr_05_1.jsonl``, cases ``sr05_n_*``) and the platform feature is pinned in
``test_approval_repeat*.py``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_sr_05_1.jsonl"
MAX_SHOPS = 200
SHOPS = "${s01c_lookup.rows_derived.0.shops}"


def _wf() -> dict:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_05_1")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def test_the_version_and_the_step_order():
    assert _wf()["version"] == "1.11.1"  # 1.10.0: #2924 issue_type_to; 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
    order = [s["id"] for s in _wf()["definition"]["steps"]]
    assert order == [
        # 1.8.0 (#2651): no reference shop ⇒ no s01d find / s01e ids / s01f read of it
        "s01a_jira_get_issue", "s01b_jira_get_attachment", "s01c_lookup", "s01d_get_dsms_master_data",
        # #2672 (sheet 4.2.1): the shop is read before the card; s01j sums every shop up for it
        "s01g_find_dsms_shop", "s01h_cur_plan", "s01i_get_dsms_shop",
        "s01e_shops_in", "s01f_shop_value", "s01j_card_text", "s02_approval",
        "s04a_find_dsms_shop", "s04b_plan", "s04c_get_dsms_shop", "s04d_update_value", "s04e_update_dsms_shop",
        "s05_create_dsms_shop", "s06a_find_dsms_warehouse", "s06b_wh_plan", "s06c_create_dsms_warehouse",
        "s06d_rows_in", "s06e_result", "s07a_get_dsms_shop",
        # #2834: names of the cadastre codes for the evidence image (read after the write)
        "s07e_geo_in", "s07f_find_wards", "s07g_find_regulated_wards", "s07b_evidence_rows", "s07c_evidence",
        "s07d_ticket_text", "s08a_jira_add_comment", "s08b_handoff"]


def test_every_dsms_stage_runs_once_per_shop_up_to_the_cap():
    steps = _steps()
    over = {
        "s04a_find_dsms_shop": SHOPS, "s04c_get_dsms_shop": "${s04b_plan.rows_derived.0.plan}",
        "s04e_update_dsms_shop": "${s04d_update_value.rows_derived.0.upd}",
        "s05_create_dsms_shop": "${s04d_update_value.rows_derived.0.cre}",
        "s06a_find_dsms_warehouse": "${s04d_update_value.rows_derived.0.whs}",
        "s06c_create_dsms_warehouse": "${s06b_wh_plan.rows_derived.0.todo}"}
    for sid, ref in over.items():
        fe = steps[sid]["for_each"]
        assert (fe["over"], fe["max_items"], fe["as"]) == (ref, MAX_SHOPS, "item"), sid
        assert fe["on_item_error"] == "continue", sid  # one shop failing does not stop the others
    # reads stand in the Monitor, writes in the approver (R-2): the write loops carry no per-item actor
    for sid in ("s04e_update_dsms_shop", "s05_create_dsms_shop", "s06c_create_dsms_warehouse"):
        assert "actor_from" not in steps[sid]["for_each"], sid
        assert steps[sid]["guard"] == "item.go == 1", sid
    for sid in ("s01d_get_dsms_master_data", "s04a_find_dsms_shop", "s04c_get_dsms_shop",
                "s06a_find_dsms_warehouse"):
        assert steps[sid]["for_each"]["actor_from"] == "${item.monitorEmail}", sid


def test_the_card_opens_the_shop_fields_for_every_shop_and_asks_which_to_skip():
    card = _steps()["s02_approval"]
    entries = {e["name"]: e for e in card["editable_inputs"] if isinstance(e, dict)}
    repeated = {n: e["repeat"] for n, e in entries.items() if "repeat" in e}
    assert "skip_shops" in entries and "repeat" not in entries["skip_shops"]
    assert entries["skip_shops"]["show_when"] == "s01c_lookup.rows_derived.0.ksnh_rows >= 2"
    assert {"shop_type", "district", "ward", "name_on_bill", "connector_code"} <= set(repeated)
    assert "reference_shop_code" not in entries  # #2651
    for name, cfg in repeated.items():
        assert cfg == {"over": SHOPS, "key": "code", "start": 1, "max": MAX_SHOPS, "into": "shop_edits"}, name
    # shop 1 keeps the plain names; the suggestion of shop k is the k-th item of the shop value list
    assert entries["shop_type"]["suggested"] == "${s01f_shop_value.rows_derived.{i}.sug_shop_type}"
    # a child list of shop k reads the parent field of shop k
    assert entries["district"]["x-agentos-options-from"]["arguments"]["province"] == "${province{s}}"


def test_the_shop_list_and_the_card_text_carry_no_field_or_tool_names():
    """R-12 (#2361): the card and the evidence image say the problem, the data checked and the conclusion
    only; the item keys of the shop list are camelCase so the lint does not read them as field names."""
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from _pack_lint_user_text import pack_hits

    pack = json.loads(PACK.read_text(encoding="utf-8"))
    assert [h for h in pack_hits(pack) if h[1] == "wf_ams_sr_05_1"] == []


def test_a_write_needs_the_plan_to_set_it_and_the_plan_needs_a_ready_value():
    steps = _steps()
    plan = next(d["expr"] for d in steps["s04b_plan"]["params"]["derivations"] if d["as"] == "plan")
    assert "ready" in plan and "skip_codes" in plan and "'write'" in plan
    todo = next(d["expr"] for d in steps["s06b_wh_plan"]["params"]["derivations"] if d["as"] == "todo")
    assert "'go'" in todo and "p['write'] == 1" in todo
    # the update keeps only what the tool can write (AD-23, #2597), shop by shop
    upd = next(d["expr"] for d in steps["s04d_update_value"]["params"]["derivations"] if d["as"] == "upd")
    assert "'closingDate'" in upd and "'pwDQG'" not in upd


def test_the_golden_has_the_multi_shop_cases():
    cases = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines()[1:] if line.strip()]
    ids = {c["id"] for c in cases}
    assert {"sr05_n_two_shops_both_written", "sr05_n_second_shop_skipped_by_ams",
            "sr05_n_second_shop_missing_shop_type_is_not_written"} <= ids
    assert len([i for i in ids if i.startswith("sr05_n_")]) >= 7
