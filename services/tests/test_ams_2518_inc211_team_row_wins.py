"""#2518 (INC-21.1 1.12.0, owner rule (a) 2026-11-26) — an error that needs a team hands the ticket
to that team even when another SKU (need_info, priority 1) is on top; the requester text never
carries an internal line.

Reproduced on origin/ci (rendered s05c order → s05d → s05f): need_info + print_config_suspect ⇒
team_handover False, handoff_pl Data, handoff_team None, reply_only True and the requester reply_text
carried «… nghi cấu hình in PRINT_BOOM_TEMPLATE_CONFIG thiếu mã loại in của mẫu.» (need_info +
not_in_boom_data / price_not_positive: the same with their internal line). Root: s05f read PL / team
/ pl_classify_only from s05c row 0 only, and s05d comment_line fell back to team_line.

Pinned (red on origin/ci):
  * ONE source — the table columns pl / team / pl_classify_only of EVERY s05c row: the first row with
    a PL that is not pl_classify_only decides (team_handover, handoff_pl, handoff_team);
  * a no-team ticket is classified exactly as before;
  * comment_line is never the team line: every non-team check id has a requester line, every team
    check id has none; no requester field contains a team line."""
from __future__ import annotations

import pytest

from services.tests import test_ams_2498_inc211_sku_tokens as fx

TEAM = {"print_config_suspect": ("ICT1", "be_rsa"), "not_in_boom_data": ("Data", None),
        "price_not_positive": ("Data", None)}
KEYS = ("team_handover", "pl_classify_only", "handoff_pl", "handoff_team", "reply_only")


def _rows(*cids: str) -> list[dict]:
    """One s05c row per check id (its own SKU), sorted by priority as s05c sorts."""
    rows = fx.branch_rows(fx.pack())
    out = [dict(rows[c], sku=f"9900020{i}") for i, c in enumerate(cids)]
    return sorted(out, key=lambda r: (r.get("priority") is None, r.get("priority") or 0))


def _render(*cids: str) -> tuple[list[dict], dict]:
    return fx.render(fx.pack(), _rows(*cids))


def _got(out: dict) -> tuple:
    return tuple(out[k] for k in KEYS)


def _requester_text(lines: list[dict], out: dict) -> str:
    return "\n".join([out["reply_text"], out["reply_cause"], out["reply_result"]]
                     + [ln["comment_line"] for ln in lines])


@pytest.mark.parametrize("team_cid", list(TEAM))
def test_need_info_on_top_with_an_error_hands_the_ticket_to_its_team(team_cid):
    lines, out = _render("need_info", team_cid)
    assert lines[0]["check_id"] == "need_info"  # the classify-only row is still on top
    pl, team = TEAM[team_cid]
    assert _got(out) == (True, False, pl, team, False)
    assert out["reply_text"] == "" and out["reply_to_testing"] is False
    # the requester (W1-04) gets the need_info asks only, from the requester_reply_* columns
    assert out["reply_result"] == f"SKU {lines[0]['sku']}: chưa đủ thông tin để kiểm tra."
    assert out["reply_cause"].startswith(f"SKU {lines[0]['sku']}: Ticket còn thiếu thông tin")
    text = _requester_text(lines, out)
    assert lines[1]["team_line"] not in text
    assert "PRINT_BOOM_TEMPLATE_CONFIG" not in text and "update-boom-list-ict" not in text
    assert lines[1]["team_line"] in out["ticket_note"]  # the team still reads it


def test_two_team_rows_the_higher_priority_one_wins():
    _lines, out = _render("print_config_suspect", "not_in_boom_data")
    assert _got(out) == (True, False, "Data", None, False)  # Data (priority 2) before ICT1 (4)


def test_8b_with_a_data_error_is_a_team_handover_unchanged():
    lines, out = _render("boom_shown", "not_in_boom_data")
    assert lines[0]["check_id"] == "not_in_boom_data"
    assert _got(out) == (True, False, "Data", None, False) and out["reply_text"] == ""


@pytest.mark.parametrize("cids", [("need_info", "boom_shown"), ("boom_shown",), ("no_stock", "no_masterdata"),
                                  ("need_info", "no_hotsale_promotion"), ("need_info_ticket",)])
def test_a_ticket_without_a_team_row_is_classified_as_before(cids):
    _lines, out = _render(*cids)
    assert _got(out) == (False, True, "Data", None, True)


def test_the_operator_pl_wins_on_a_team_handover():
    from services.runtime.executor import _resolve_value
    from services.tests import test_s3_w2_inc211 as inc21

    st = fx.steps(fx.pack())
    rows = _rows("need_info", "print_config_suspect")
    lines = inc21._derive_many(st["s05d_sku_lines"]["params"], rows)
    vars_ = {"s05c_conclusion_order": {"rows_sorted": rows}, "s05d_sku_lines": {"rows_derived": lines},
             "s00c_ticket_fields": {"rows_derived": [{"shop": "99901", "source": "x", "ready": 1}]},
             "s05e_evidence": {"report": {}}, "issue_key": "FADS-1", "run_id": "run_x", "pl": "PL9"}
    row = _resolve_value(st["s05f_ticket_text"]["inputs"], vars_, fail_loud=True)["rows"][0]
    out = inc21._derive(st["s05f_ticket_text"]["params"], row)
    assert (out["handoff_pl"], out["handoff_team"]) == ("PL9", "be_rsa")


# ── comment_line: a requester line for every non-team check id, none for a team one ───────────

def _all_branches() -> dict[str, dict]:
    rows = fx.branch_rows(fx.pack())
    rows["need_info_pim_no_industry"] = dict(rows["need_info"], pim_found=1,
                                             missing_reason="mã sản phẩm 99000106 chưa có ngành hàng trên PIM")
    return rows


def test_every_check_id_is_covered():
    rules = {r["id"] for r in fx.steps(fx.pack())["s05a_detect"]["params"]["rules"]}
    assert rules <= set(_all_branches())


@pytest.mark.parametrize("cid", sorted(_all_branches()))
def test_a_non_team_row_has_a_requester_line_and_a_team_row_none(cid):
    row = _all_branches()[cid]
    lines, _out = fx.render(fx.pack(), [row])
    line = lines[0]
    if cid in TEAM:
        assert line["comment_line"] == ""
    else:
        assert line["comment_line"] != ""
        if cid != "need_info_ticket":  # that one IS the same requester sentence, from missing_reason
            assert line["comment_line"] != line["team_line"]


def test_the_ticket_without_fields_keeps_its_requester_sentence():
    lines, _out = fx.render(fx.pack(), [fx.branch_rows(fx.pack())["need_info_ticket"]])
    assert lines[0]["comment_line"] == ("Ticket chưa đủ thông tin để kiểm tra: thiếu mã shop, ảnh/clip màn "
                                        "hình In Bom.")


def test_the_s05f_reads_every_ordered_row():
    """One source: s05d keys each row «PL|team» from the table columns (team rows only); s05f takes
    the first in s05c's priority order (a projection keeps first-seen order)."""
    st = fx.steps(fx.pack())
    row = st["s05f_ticket_text"]["inputs"]["rows"][0]
    assert row["handovers"] == "${s05d_sku_lines.rows_derived.*.handover?}"
    assert not {"team_row", "classify_row", "order_rows"} & set(row)
    assert st["s05d_sku_lines"]["inputs"]["rows"] == "${s05c_conclusion_order.rows_sorted}"
    lines, _out = _render("need_info", "print_config_suspect", "not_in_boom_data")
    assert [ln["handover"] for ln in lines] == ["", "Data|", "ICT1|be_rsa"]
