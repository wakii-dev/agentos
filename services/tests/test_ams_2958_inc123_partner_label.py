"""#2958 (spec ams-inc-12-ams-feedback, E2E 09/12 FADS-53425) — wf_ams_inc_12_1 2.6.1.

INC-12.3 needs ONE pending image (no partner image). The extractor sometimes labels the order-detail
screen ``partner_check`` (it shows «Nhà cung cấp chưa phản hồi kết quả»), which left ``pend`` empty and
the ticket got ``need_info`` (1 of 3 runs on the same image). Offline: the shipped ``s04c_facts``
derivations (``pend`` … ``images_ok``) on the rows ``s02e_image_rows`` emits.

* 12.3 + no pending_status image + partner_check with no partner name, no partner txn and the full
  order code in the image ⇒ it counts as the pending image;
* never for INC-12.1 (needs both images), never with a partner name / txn, never when the full
  code is not in the image, never when a real pending_status image already exists.
Red when reverted: the first test (``origin/ci`` 2.6.0 gave images_ok = 0).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs"
W3 = "ams-w3-finance-reconciliation"
WF = "wf_ams_inc_12_1"
CODE = "3029858831796638326915"


def _ship() -> dict:
    d = json.loads((PACKS / f"{W3}.json").read_text(encoding="utf-8"))
    return {s["id"]: s for s in next(w for w in d["workflows"] if w["id"] == WF)["definition"]["steps"]}


def _facts(branch: str, images: list[dict]) -> dict:
    col = {"ticket_read": 1, "codes": [CODE], "pis_codes": [], "branch": branch, "images": images,
           "read": [], "imgs": [], "ocr": [], "ex": []}
    for d in _ship()["s04c_facts"]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
        if d["as"] == "images_ok":
            break
    return col


def _img(kind: str, **kw) -> dict:
    base = {"file": "a.png", "kind": kind, "suffix_len_raw": 0, "suffix": "", "has_code": False,
            "code_ok": True, "code_source": "ocr_text", "is_partner": "unknown", "handler": "",
            "txn": "", "result": "", "ii": False}
    return base | kw


LABELLED_PARTNER = _img("partner_check", is_partner="yes", result="Nhà cung cấp chưa phản hồi kết quả.")


def test_mislabelled_order_screen_counts_as_the_pending_image_on_inc123():
    got = _facts("INC-12.3", [LABELLED_PARTNER])
    assert [p["file"] for p in got["pend_ok"]] == ["a.png"] and got["images_ok"] == 1


def test_inc121_is_unchanged_the_same_image_is_not_a_pending_image():
    got = _facts("INC-12.1", [LABELLED_PARTNER])
    assert got["pend"] == [] and got["images_ok"] == 0


def test_a_real_partner_image_with_a_name_or_txn_is_never_pending():
    for kw in ({"handler": "Payoo"}, {"txn": "PY2508020912311HD"}):
        got = _facts("INC-12.3", [_img("partner_check", is_partner="yes", **kw)])
        assert got["pend"] == [] and got["images_ok"] == 0, kw


def test_a_partner_image_without_the_full_order_code_is_never_pending():
    got = _facts("INC-12.3", [_img("partner_check", code_ok=False)])
    assert got["pend"] == [] and got["images_ok"] == 0


def test_a_real_pending_image_wins_and_the_partner_image_is_not_added():
    got = _facts("INC-12.3", [_img("pending_status", file="p.png"), LABELLED_PARTNER])
    assert [p["file"] for p in got["pend"]] == ["p.png"] and got["images_ok"] == 1


def test_other_kinds_are_not_promoted():
    got = _facts("INC-12.3", [_img("other")])
    assert got["pend"] == [] and got["images_ok"] == 0


def test_version_is_bumped_and_overlay_matches_ship():
    ov = json.loads((PACKS / f"authoring/{W3}.json").read_text(encoding="utf-8"))["workflows"][WF]
    d = json.loads((PACKS / f"{W3}.json").read_text(encoding="utf-8"))
    assert next(w for w in d["workflows"] if w["id"] == WF)["version"] == ov["version"] == "2.8.4"
    expr = ov["steps"]["s04c_facts"]["params"]["derivations"]
    ship = _ship()["s04c_facts"]["params"]["derivations"]
    assert [x["expr"] for x in expr if x["as"] == "pend"] == [x["expr"] for x in ship if x["as"] == "pend"]
