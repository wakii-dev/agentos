"""#3190 — wf_ams_inc_02_2 1.5.4 (spec ams-inc-02-2-aegis §2.5; review P1-2 + P2-8; AMS 15/12): when the requester
names a spec by an exact label, that label compares ONLY its own spec (its own group is not opened); every OTHER
mention (another group, a synonym, a core) still joins the scope; the longest label wins.

Verified on the pack's OWN expressions (real ``column_derive`` op), SKU 00905860 (FADS-53867): its PIM has
``ram`` = «Dung lượng RAM» (Web label «RAM», group RAM) and ``hddCapacity`` = «Dung Lượng» (a short label that sits
INSIDE the long one); group «Lưu trữ» has three present props.

* longest match: «Dung lượng RAM bị trống» ⇒ only ``ram`` (n_compared 1); «Dung Lượng» of the disk and the
  group RAM are NOT opened by the words inside «Dung lượng RAM»;
* an exact label next to the group name OF THAT SAME spec («Thông số RAM lỗi, Dung lượng RAM trống») ⇒ still only ``ram``;
* an exact label next to ANOTHER group or spec («RAM, ổ cứng» / «RAM và pin») ⇒ ``ram`` + that group (the disk's
  ``ssdcapacity`` mismatch is caught again; the mention is never dropped without a trace);
* only a group name («Lưu trữ bị trống») and no exact label ⇒ the whole group, as before;
* «Phạm vi đối chiếu» says «thông số X» without «(quy trình mở rộng)»; a group keeps «nhóm X» + the suffix.

Red when reverted: ``ex_free`` ⇒ «every literal label» (the disk label joins); ``has_exact`` ⇒ False (old «core ∪ group»);
``named_set`` ⇒ exact only (the other mention vanishes) or exact ∪ every group (the own group comes back).
"""
from __future__ import annotations

import copy

from services.tests.test_ams_2389_inc022_rules import NOTE, STEPS, _cmp, _derive

SLUG = "may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb"
SKU = "00905860"
GROUP_STORAGE = ["harddrivetype", "ssdtype", "ssdcapacity"]
GROUP_STORAGE_ALL = [
    "harddrivetype", "isoptane", "ssdhddtraytotal", "ssdhddtrayavailable", "maxupgradeharddrive", "ssdtype",
    "ssdcapacity", "m2standard", "hddtype", "hddcapacity", "hddspeed"]


def _run(text: str, params: dict | None = None) -> dict:
    row = {"sku": SKU, "slug": SLUG, "upc": f"UPC-CI-{SKU}", "text_no_link": text}
    from services.tests.test_ams_2389_inc022_rules import _cmp_row

    return _derive("s02e_spec_compare", _cmp_row(**row), params)


def _mutated(name: str, expr: str) -> dict:
    params = copy.deepcopy(STEPS["s02e_spec_compare"]["params"])
    for d in params["derivations"]:
        if d["as"] == name:
            d["expr"] = expr
            return params
    raise AssertionError(name)


def test_full_label_names_only_that_spec_longest_label_wins():
    got = _run("Dung lượng RAM bị trống")
    assert [r["p"] for r in got["rows"]] == ["ram"] and got["n_compared"] == 1
    assert got["expanded_scope"] == "thông số Dung lượng RAM" and "nhóm" not in got["expanded_scope"]
    assert got["reported_summary"] == "Dung lượng RAM"      # neither «RAM» nor «Dung Lượng» (disk) is listed
    assert got["named_props"] == ["ram"]


def test_longest_match_is_red_when_reverted_disk_label_joins_the_scope():
    params = _mutated("ex_free", "col['ex_lit']")           # every literal label counts again
    got = _run("Dung lượng RAM bị trống", params)
    assert got["named_props"] == ["ram", "hddcapacity"], got["named_props"]      # fixed code: ["ram"]
    assert got["reported_summary"] == "RAM, Dung lượng RAM, Dung Lượng"


def test_an_exact_label_alone_is_one_spec_even_when_it_is_also_a_group_name():
    got = _run("RAM bị trống")                               # «RAM» is the Web label of ``ram`` and the group name
    assert got["named_props"] == ["ram"] and got["n_compared"] == 1 and got["expanded_scope"] == "thông số RAM"


def test_only_a_group_name_opens_the_whole_group_as_before():
    got = _run("Lưu trữ bị trống")
    assert [r["p"] for r in got["rows"]] == GROUP_STORAGE and got["n_compared"] == 3
    assert got["expanded_scope"] == "nhóm Lưu trữ" and got["reported_summary"] == "Lưu trữ"


def test_own_group_name_next_to_an_exact_label_never_expands_the_group():
    got = _run("Thông số RAM lỗi, Dung lượng RAM trống")
    assert got["named_props"] == ["ram"] and got["n_compared"] == 1
    assert got["expanded_scope"] == "thông số Dung lượng RAM" and got["reported_summary"] == "RAM, Dung lượng RAM"


def test_exact_label_next_to_another_group_mention_joins_both():
    got = _run("Dung lượng RAM bị trống, Lưu trữ cũng lỗi")
    assert got["named_props"] == ["ram"] + GROUP_STORAGE_ALL and got["n_compared"] == 4
    assert got["expanded_scope"] == "thông số Dung lượng RAM và nhóm Lưu trữ" and got["scope_kind"] == ""


def test_ram_and_storage_mention_catches_the_ssd_capacity_mismatch():
    got = _run("RAM, ổ cứng")
    assert "ssdcapacity" in got["named_props"] and got["named_props"][0] == "ram"
    assert got["n_compared"] == 4 and got["n_mismatch"] == 1 and got["scope_kind"] == ""
    assert got["expanded_scope"] == "thông số RAM và nhóm Lưu trữ" and got["reported_summary"] == "RAM, ổ cứng"


def test_ram_and_battery_mention_joins_the_battery_specs():
    got = _run("RAM và pin")
    assert got["named_props"] == ["ram", "pintype", "batterycapacity"] and got["n_compared"] == 3


def test_owner_decision_15_12_display_mention_next_to_ram_opens_the_display_group():
    """Chủ 15/12: «Màn hình hiển thị 8GB ở ô RAM» so thêm nhóm Màn hình (như origin/ci)."""
    got = _run("Màn hình hiển thị 8GB ở ô RAM")
    assert got["named_props"][0] == "ram" and "screensize" in got["named_props"]
    assert len(got["named_props"]) == 12 and len(got["rows"]) == 7 and got["n_compared"] == 7
    assert got["expanded_scope"] == "thông số RAM và nhóm Màn hình"


def test_exact_rule_is_red_when_reverted_the_old_scope_comes_back():
    old = _mutated("has_exact", "False")                     # the old «core ∪ group» scope
    got = _run("Dung lượng RAM bị trống", old)
    assert got["n_compared"] == 6 and got["expanded_scope"] == "nhóm RAM"
    only = _mutated("named_set", "set(col['exact_hits'])")   # one mention wins the whole ticket
    got = _run("RAM, ổ cứng", only)
    assert got["named_props"] == ["ram"] and got["n_mismatch"] == 0      # fixed code: ssdcapacity is compared
    keep = _mutated("named_set", "set(col['exact_hits'] + col['grp_hits'])")
    got = _run("Thông số RAM lỗi, Dung lượng RAM trống", keep)
    assert got["n_compared"] == 6                            # the own group came back next to the exact label


def _note(got: dict, **over) -> str:
    return _derive("s03d_ticket_note", {
        **NOTE, "check_id": "spec_mismatch", "sku_label": SKU, "n_compared": got["n_compared"],
        "n_ok": 0, "n_mismatch": 1, "n_unchecked": 0, "named_rows_n": got["named_rows_n"],
        "reported_summary": got["reported_summary"], "expanded_scope": got["expanded_scope"],
        "scope_kind": got["scope_kind"], "wiki_table": got["wiki_table"], "summary_line": got["summary_line"],
        **over})["ticket_note"]


def test_fads_53867_scope_line_names_the_spec_without_the_expansion_suffix():
    note = _note(_run("Dung lượng RAM bị trống"))
    assert "Requester báo: Dung lượng RAM\nPhạm vi đối chiếu: thông số Dung lượng RAM\nSKU: 00905860" in note
    assert "quy trình mở rộng" not in note and "nhóm RAM" not in note


def test_a_group_scope_keeps_the_expansion_suffix():
    note = _note(_run("Lưu trữ bị trống"))
    assert "Phạm vi đối chiếu (quy trình mở rộng): nhóm Lưu trữ" in note
