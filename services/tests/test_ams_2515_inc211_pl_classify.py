"""#2515 (INC-21.1 1.10.0, chủ dự án chọn (a)) — PL on an AMS ticket is a CLASSIFICATION.

Reproduced on CI: FADS-52689 — the Monitor run of WF-W1-02 ``run_ad841ba930354aee`` gave the ticket
to the PL person + «1. Confirm» before the INC-21.1 conclusion ``run_618d1c0acad24eeb``, which then
found the ticket no longer Open and could not set the Monitor. W1 (W1-02 1.49.0) adds the
handoff-only input ``pl_classify_only``: PL written, no PL-person lookup, no Confirm, unassigned AMS
lane (Assignee = Monitor, status by ``reply_to_testing``).

Pinned here (red on origin/ci, INC-21.1 1.9.0):
  * every INC-21.1 conclusion that does NOT hand the ticket to a team (8a need_info / not found,
    8b boom_shown, 8c no_stock, 8d no_masterdata, 8 no_hotsale_promotion) carries PL Data and
    ``pl_classify_only`` = true in ``ams_w2_conclusions`` (ONE source); error conclusions keep their
    PL / team and false;
  * s05f derives ``handoff_pl`` and ``pl_classify_only`` from the TOP row only, and ONE boolean
    ``team_handover`` keys the #2513 one-comment path (reply_text / reply_only) — so a no-error
    conclusion still writes exactly one W1-04 comment with the reporter tag, and
    ``reply_to_testing`` is unchanged;
  * s05h hands ``pl_classify_only`` to WF-W1-02 (business key).
Offline: the shipped packs, the real ``derive_column`` / ``_resolve_value`` bindings."""
from __future__ import annotations

import json

import pytest

from services.tests import test_ams_2498_inc211_sku_tokens as fx
from services.tests import test_ams_2513_inc211_one_comment as one
from services.tests._golden_fake_engine import PACKS

NO_ERROR = ["boom_shown", "no_stock", "no_masterdata", "no_hotsale_promotion", "need_info"]
ERROR = {"not_in_boom_data": ("Data", None), "price_not_positive": ("Data", None),
         "print_config_suspect": ("ICT1", "be_rsa")}
KEYS = ("handoff_pl", "pl_classify_only", "team_handover", "reply_only", "reply_to_testing")


def _table(pack: dict) -> dict[str, dict]:
    t = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    return {r["conclusion"]: r for r in t["rows"] if r["use_case"] == "INC-21.1"}


def _got(out: dict) -> tuple:
    return tuple(out[k] for k in KEYS)


def test_the_conclusion_table_is_the_one_source_of_the_classification():
    rows = _table(fx.pack())
    for cid in NO_ERROR:
        r = rows[cid]
        assert (r["pl"], r["pl_classify_only"], r["team"], r["in_masterdata"]) == ("Data", True, "", True), cid
    for cid, (pl, team) in ERROR.items():
        assert (rows[cid]["pl"], rows[cid]["pl_classify_only"], rows[cid]["team"] or None) == \
            (pl, False, team), cid
    table = next(t for t in fx.pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert {"name": "pl_classify_only", "type": "boolean"} in table["columns"]
    assert all(r["pl_classify_only"] is False for r in table["rows"] if r["use_case"] != "INC-21.1")


@pytest.mark.parametrize(("cid", "testing"), [("boom_shown", True), ("no_stock", True),
                                               ("no_masterdata", True), ("no_hotsale_promotion", True)])
def test_a_no_error_conclusion_classifies_data_and_stays_one_comment(cid, testing):
    out = one._render([one._row(cid, sku="00001001")])
    assert _got(out) == ("Data", True, False, True, testing)
    assert out["handoff_team"] is None
    one._assert_one_short_comment(out, 1)


def test_a_sku_not_found_classifies_data_keeps_status_and_says_not_found():
    out = one._render([one._row("need_info", sku="00030-037672")])
    assert _got(out) == ("Data", True, False, True, False)
    assert one._assert_one_short_comment(out, 1) == [one.R, one.CHECKED, one.NOT_FOUND]


def test_a_ticket_missing_fields_classifies_data_and_keeps_status():
    out = one._render([fx.branch_rows(fx.pack())["need_info_ticket"]],
                      {"shop": "", "source": "đọc từ tiêu đề + mô tả ticket", "ready": 0})
    assert _got(out) == ("Data", True, False, True, False)


@pytest.mark.parametrize("cid", sorted(ERROR))
def test_an_error_conclusion_hands_the_ticket_to_its_team(cid):
    out = one._render([one._row(cid)])
    pl, team = ERROR[cid]
    assert _got(out) == (pl, False, True, False, False)
    assert out["handoff_team"] == team and out["reply_text"] == ""


def test_mixed_data_error_on_top_of_8b_is_a_team_handover():
    out = one._render([one._row("not_in_boom_data", sku="00001001"), one._row("boom_shown", sku="00001002")])
    assert _got(out) == ("Data", False, True, False, False)
    assert out["reply_text"] == ""


def test_mixed_8b_on_top_of_a_data_error_is_still_a_team_handover():
    """#2518 (rule (a)): ANY row needing a team decides the hand-over, whatever row is on top."""
    out = one._render([one._row("boom_shown", sku="00001002"), one._row("not_in_boom_data", sku="00001001")])
    assert _got(out)[:4] == ("Data", False, True, False)


def test_an_operator_pl_only_overrides_a_team_handover():
    """The run input ``pl`` (AMS chooses another PL) applies to a hand-over, never to the
    classification of a no-error conclusion."""
    st = fx.steps(fx.pack())
    from services.runtime.executor import _resolve_value
    from services.tests import test_s3_w2_inc211 as inc21

    def render(cid: str) -> dict:
        rows = [one._row(cid)]
        lines = inc21._derive_many(st["s05d_sku_lines"]["params"], rows)
        vars_ = {"s05c_conclusion_order": {"rows_sorted": rows}, "s05d_sku_lines": {"rows_derived": lines},
                 "s00c_ticket_fields": {"rows_derived": [{"shop": "31438", "source": "x", "ready": 1}]},
                 "s00a_jira_get_issue": {"reporter_name": "31184"}, "s05e_evidence": {"report": {}},
                 "issue_key": "FADS-1", "run_id": "run_x", "pl": "PL9"}
        row = _resolve_value(st["s05f_ticket_text"]["inputs"], vars_, fail_loud=True)["rows"][0]
        return inc21._derive(st["s05f_ticket_text"]["params"], row)

    assert render("not_in_boom_data")["handoff_pl"] == "PL9"
    assert render("boom_shown")["handoff_pl"] == "Data"


@pytest.mark.parametrize("rows", [
    ["boom_shown"], ["need_info", "no_hotsale_promotion"],
])
def test_the_one_comment_text_is_unchanged_by_the_classification(rows):
    """FADS-52691 / FADS-52689-like rows: the #2513 comment text is byte-identical."""
    skus = {"boom_shown": "00895190", "need_info": "00030-037672", "no_hotsale_promotion": "00001002"}
    out = one._render([one._row(c, sku=skus[c], **({"groups_present_text": "BoomGia, BoomGia_Hotsale"}
                                                    if c == "boom_shown" else {})) for c in rows])
    if rows == ["boom_shown"]:
        assert out["reply_text"].split("\n") == [one.R, one.CHECKED, "SKU 00895190: Dữ liệu In Bom của shop "
                                                 "đã có đủ mẫu boom cần in.", one.BOOM_ACTION]
    else:
        assert out["reply_text"].split("\n") == [
            one.R, one.CHECKED, one.NOT_FOUND,
            "SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không "
            "có boom hotsale.", "Đây là thiết kế của hệ thống."]


def test_every_sku_failed_is_no_classification_and_no_comment():
    out = one._render([one._row("lookup_failed", sku="00001001")])
    assert (out["handoff_pl"], out["pl_classify_only"], out["reply_only"]) == (None, False, False)


def test_the_handoff_passes_the_flag_and_w1_02_declares_it():
    hi = fx.steps(fx.pack())["s05h_handoff"]["params"]
    assert hi["handoff_inputs"]["pl_classify_only"] == "${s05f_ticket_text.rows_derived.0.pl_classify_only}"
    assert "pl_classify_only" in hi["business_keys"]
    st = fx.steps(fx.pack())["s05f_ticket_text"]
    # #2518: every ordered row is read (the first TEAM row decides), not only row 0
    assert st["inputs"]["rows"][0]["handovers"] == "${s05d_sku_lines.rows_derived.*.handover?}"
    # one derived boolean keys the one-comment path (no second «no PL» condition)
    exprs = {d["as"]: d["expr"] for d in st["params"]["derivations"]}
    assert "has_pl'] == 0" not in exprs["reply_text"] and "has_pl'] == 0" not in exprs["reply_only"]
    assert "team_handover" in exprs["reply_text"] and "team_handover" in exprs["reply_only"]


def test_versions_and_changelog_agree():
    pack = fx.pack()
    overlay = json.loads((PACKS / f"authoring/{fx.W2}.json").read_text("utf-8"))
    assert next(w for w in pack["workflows"] if w["id"] == fx.WF)["version"] == "1.13.0"  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406
    assert overlay["workflows"][fx.WF]["version"] == "1.13.0"  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406
    ext = next(t for t in overlay["pack"]["tables"] if t["name"] == "ams_w2_conclusions")
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    assert ext["version"] == table["version"] == "1.42.0"
    for comments in (pack["_comment"], overlay["pack"]["_comment"]):
        assert sum(c.startswith("#2515 (2026-11-26") for c in comments) == 1
    steps = fx.steps(pack)
    for sid in ("s05f_ticket_text", "s05h_handoff"):
        authored = overlay["workflows"][fx.WF]["steps"][sid]
        assert {k: steps[sid].get(k) for k in authored} == authored, sid
    authored_rows = {r["conclusion"]: r for r in ext["rows"] if r["use_case"] == "INC-21.1"}
    assert {c: {k: r[k] for k in authored_rows[c]} for c, r in _table(pack).items()} == authored_rows
