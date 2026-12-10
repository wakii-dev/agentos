"""#2630 (vận hành FB-0059, TADS-67957) — SR-22.2 / SR-23.2 read a BARE promotion code «KM-1026-057».

BU added the missing promotion code as a bare line (description) and a bare comment, as real tickets do
(TADS-65806 lists «KM-1222-025 … 028» with no label). The required-field gate only knew a code after a label
(«mã KM» / «CTKM» / «cơ cấu KM»), so W1-01 kept asking and never handed over to the use case. Data only:

* W1 ``ams_required_fields`` 1.4.3: ``promo_code`` (SR-22.2, SR-23.2) also matches ``km-dddd-ddd`` on the folded
  text; the ``\\u201c`` / ``\\xab`` escapes became the literal characters so the pattern stays within the 200
  characters ``regex_match`` accepts (a longer pattern silently matches nothing);
* ``wf_ams_sr_22_2`` 1.1.9 / ``wf_ams_sr_23_2`` 1.3.9: ``s00b_ticket_facts.text_codes`` also takes every bare
  ``KM-dddd-ddd`` of the ticket text (labelled codes unchanged).

Offline (no DB). Red when reverted: each test.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate
from services.tests._ams_required_check import required_check

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
ORDER = "80006293511794816299577"
DESC_67957 = ("Ticket TEST cho AgentOS WF SR-22.2 (Check thông tin khuyến mãi) trên môi trường CI.\n"
              f"Mã đơn: {ORDER}\nThời gian áp dụng: 16/11/2026 15:04\nKM-1026-057\n"
              "Mong muốn: nhờ kiểm tra CTKM có áp đúng điều kiện trên đơn không")


def _load(p: Path) -> dict:
    return json.loads(p.read_text("utf-8"))


def _rows() -> list[dict]:
    return next(t for t in _load(W1)["tables"] if t["name"] == "ams_required_fields")["rows"]


def _promo_rows() -> list[dict]:
    return [r for r in _rows() if r["field"] == "promo_code"]


def _gate(use_case: str, description: str, comments: list | None = None) -> dict:
    return required_check([dict(summary="Nhờ kiểm tra thông tin khuyến mãi của đơn " + ORDER, description=description,
                                comments=comments or [], required=_rows(), provided={}, attachments=[],
                                agent_comment_times=[], use_case=use_case)])[0]


def _find(o, key: str):
    if isinstance(o, dict):
        if o.get("as") == key:
            return o["expr"]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            got = _find(v, key)
            if got:
                return got
    return None


def _text_codes(wf_id: str, text: str) -> list[str]:
    wf = next(w for w in _load(W2)["workflows"] if w["id"] == wf_id)
    return evaluate(_find(wf, "text_codes"), {"col": {"text": text, "code": ORDER}})


def test_the_promo_rows_read_a_bare_code_and_stay_within_the_regex_limit():
    rows = _promo_rows()
    assert {r["use_case"] for r in rows} == {"SR-22.2", "SR-23.2"} and len({r["pattern"] for r in rows}) == 1
    pattern = rows[0]["pattern"]
    assert len(pattern) <= 200  # regex_match answers False on a longer pattern
    rx = re.compile(pattern)
    for text in ("km-1026-057", "nho check\nkm-1222-027 \nkm-1222-026", "ma km: km-1026-057", "ctkm km-1026-057",
                 "chuong trinh: “mua 1 tang 1”", "chuong trinh «mua 2 giam 10»"):
        assert rx.search(text), text
    for text in (f"ma don: {ORDER} nho kiem tra khuyen mai", "nho check km giam 10% tren don", "km-10-57"):
        assert not rx.search(text), text


def test_tads_67957_a_bare_code_in_the_description_or_a_comment_passes_the_gate():
    label = _promo_rows()[0]["label"]
    assert int(_gate("SR-22.2", DESC_67957)["complete"]) == 1  # the FB-0059 ticket goes on to the use case
    no_code = DESC_67957.replace("KM-1026-057\n", "")
    for uc in ("SR-22.2", "SR-23.2"):  # SR-23.2 also needs «mã user thao tác»: only the promo line is checked
        assert label not in _gate(uc, DESC_67957)["missing_list"], uc
        assert label in _gate(uc, no_code)["missing_list"], uc  # still asked when there is no code at all
        assert label not in _gate(uc, no_code, [{"author": "bu.mau01", "body": "KM-1026-057"}])["missing_list"], uc


def test_text_codes_take_every_bare_code_and_keep_the_labelled_rule():
    for wf in ("wf_ams_sr_22_2", "wf_ams_sr_23_2"):
        assert _text_codes(wf, DESC_67957) == ["KM-1026-057"], wf
        assert _text_codes(wf, "KM-1222-027 \nKM-1222-026 \nKM-1222-028\nKM-1222-025") == [
            "KM-1222-027", "KM-1222-026", "KM-1222-028", "KM-1222-025"], wf
        assert "KM2026A" in _text_codes(wf, "Mã KM: KM2026A"), wf  # labelled code, not KM-dddd-ddd
        assert _text_codes(wf, f"Mã đơn: {ORDER}") == [], wf  # the order code is never a promotion code


def test_the_fragments_and_the_pack_carry_the_same_expression_and_versions():
    pack = {w["id"]: w for w in _load(W2)["workflows"]}
    for wf_id, version in (("wf_ams_sr_22_2", "1.4.0"), ("wf_ams_sr_23_2", "1.3.11")):
        frag = _load(PACKS / f"authoring/fragments/{wf_id}.json")
        assert _find(frag, "text_codes") == _find(pack[wf_id], "text_codes")
        assert pack[wf_id]["version"] == version
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_required_fields")
    assert table["version"] == "1.34.0"  # #2977 resync: ams_required_fields 1.28.0 (f81e50761 #2025; #2922 ask_alt)
