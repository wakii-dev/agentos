"""#3093 SR-18.1 (VADS-35423): «Gỡ LP… ra khỏi <15 số>» (LP/LCV đứng ngay sau «gỡ») and «MTCQG» / «MTCQ» for «mã TCQG» route to SR-18.1.

Before: the only SR-18.1 «gỡ … khỏi» row wanted «gỡ [mã] [TCQG] [<15 số>] [ra] khỏi», so «Gỡ  LP… ra khỏi 7014…» matched nothing and the
ticket fell to SR-16.1 on the 0.25 «TCQG» row (inside «MTCQG»). SYNTHETIC codes only (no real LP / TCQG numbers).

Red when reverted: with the new LP/LCV row removed the LP samples leave SR-18.1; with the old row the «MTCQG» samples do too.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2652_sr181_w1 import UC, _route, _rows

LP = "LP1700000000001"          # LP + 13 digits (synthetic)
LP18 = "LP580020000000000001"   # LP + 18 digits (synthetic)
T1, T2 = "700000000000001", "700000000000002"  # 15 digits (synthetic TCQG)

LP_TICKETS = {
    "lp_double_space": f"[58005] Hỗ trợ MTCQG  ra khỏi profile\n||*Mô tả*|58198 \n\nGỡ  {LP} ra khỏi {T1}\nGỡ   {LP18} ra khỏi  {T2}\nDo khách không tìm được mã cũ|",
    "lp_single_space": f"Gỡ {LP} ra khỏi {T1}",
    "lcv": f"Gỡ LCV675385 ra khỏi {T1}",
    "ma_lp": f"Gỡ mã {LP} khỏi {T1}",
}
ALIAS_TICKETS = {
    "mtcqg": f"Gỡ MTCQG {T1} ra khỏi profile {LP}",
    "mtcq": f"gỡ MTCQ {T1} ra khỏi profile {LP}",
    "ma_tcqg": f"Gỡ mã TCQG {T1} ra khỏi {LP}",  # unchanged wording keeps working
}


def _scores(text, rows=None):
    return _route(text, rows, attachments=[{"id": "1", "filename": "a.png", "mime_type": "image/png"}])


def _without_lp_row():
    return [r for r in _rows("ams_use_case_keywords")
            if not (r["use_case"] == UC and any("(?:LP|LCV)" in p for p in r["all_of"]))]


@pytest.mark.parametrize("name", sorted(LP_TICKETS))
def test_go_lp_ra_khoi_routes_to_sr181_with_a_margin(name):
    use_case, scores = _scores(LP_TICKETS[name])
    assert use_case == UC, scores
    assert scores[UC] - max((v for k, v in scores.items() if k != UC), default=0) >= 2, scores


@pytest.mark.parametrize("name", sorted(ALIAS_TICKETS))
def test_mtcqg_and_mtcq_are_the_tcqg_code(name):
    use_case, scores = _scores(ALIAS_TICKETS[name])
    assert use_case == UC, scores


@pytest.mark.parametrize("name", ["lp_double_space", "lp_single_space", "lcv", "ma_lp"])
def test_red_when_the_lp_row_is_removed_the_ticket_leaves_sr181(name):
    assert _scores(LP_TICKETS[name], _without_lp_row())[0] != UC


def test_the_lp_row_is_a_vads_weight_3_row():
    (row,) = [r for r in _rows("ams_use_case_keywords") if r["use_case"] == UC and any("(?:LP|LCV)" in p for p in r["all_of"])]
    assert (row["project"], row["weight"], row["none_of"]) == ("VADS", 3, [])


def test_an_unrelated_go_ra_khoi_phrase_does_not_become_sr181():
    use_case, scores = _scores("Nhờ gỡ voucher ra khỏi đơn")
    assert use_case != UC, scores
