"""#2929 (spec ams-inc-12-2-one-image, owner 2026-12-09) — wf_ams_inc_12_2 1.6.0.

INC-12.2 and INC-12.4 tickets carry ONE mRSA screenshot (FADS-53250); only INC-12.01 (wf_ams_inc_12_1)
checks with the partner. Offline (no DB): the shipped pack's own ``s04c_facts`` / ``s06e_ticket_text``
expressions and the shared golden on the fake engine.

* a readable pending image of the ticket's code + a PIS / PIM answer ⇒ the concluding branch for
  BOTH branches (no ``need_info``), with no partner / KTHO image and no waiver sentence;
* the ask names only the pending image (or the unusable-image reasons), never a partner / KTHO;
* the pack, the overlay and the draft say the same thing.
Red when reverted: each test below (``origin/ci`` 1.5.0 asked a shop ticket for the partner image).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc122_doubles import INC122, code, code124, doubles

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W3 = "ams-w3-finance-reconciliation"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden" / f"{INC122}.jsonl"
BRANCHES = ["INC-12.2", "INC-12.4"]
BANNED = ("đối tác", "KTHO")


def _json(rel: str) -> dict:
    return json.loads((PACKS / rel).read_text(encoding="utf-8"))


def _ship_steps() -> dict:
    wf = next(w for w in _json(f"{W3}.json")["workflows"] if w["id"] == INC122)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(step: dict, row: dict) -> dict:
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _facts(branch: str, images: list[dict], status: int = 2, waiver: str = "") -> dict:
    """``s04c_facts`` on one ticket with one code whose PIM status is ``status`` (ict5 result)."""
    c = code124("1240001") if branch == "INC-12.4" else code("1220001")
    imgs = [{"file": f"i{k}.png", "kind": i.get("kind", "pending_status"), "code_ok": True,
             "code": c, "code_match": "full", "label": i.get("label", "Đang xử lý"),
             "is_partner": i.get("is_partner", "unknown"), "result": i.get("result", "")}
            for k, i in enumerate(images)]
    res = [{"code": c, "result": "ict5", "status": status, "status_text": f"x ({status})", "why": "",
            "branch": branch, "type_text": "Thu hộ (5)", "service": "S", "provider": "P",
            "updated": "u"}]
    row = {"ticket_read": 1, "ticket_error": "", "ready": 1, "lookup": 1, "has_monitor": 1,
           "reassign": 0, "codes": [c], "total_codes": 1, "unqueried": [], "mixed_branch": 0,
           "ticket_branch": branch, "missing_text": "", "typed_note": "", "waiver_quote": waiver,
           "text_claim": "", "images_over": 0, "not_read": [], "images": imgs, "unusable": [],
           "fetch_failed_count": 0, "results": res, "error_count": 0, "error_text": "",
           "use_case": branch, "project": "FADS"}
    return _derive(_ship_steps()["s04c_facts"], row)


PARTNER_IMG = {"kind": "partner_check", "is_partner": "yes", "result": "đối tác xác nhận (mẫu)"}


@pytest.mark.parametrize("branch", BRANCHES)
def test_one_readable_pending_image_concludes_without_a_partner_image(branch):
    got = _facts(branch, [{}])
    assert (got["images_ok"], got["state"], got["asks"]) == (1, "ict5", [])
    assert "đối tác" not in got["image_check"] and "KTHO" not in got["image_check"]


@pytest.mark.parametrize("branch", BRANCHES)
def test_a_partner_image_is_neither_needed_nor_a_substitute_for_the_pending_one(branch):
    assert _facts(branch, [{}, PARTNER_IMG])["state"] == "ict5"
    only_partner = _facts(branch, [PARTNER_IMG])
    assert (only_partner["images_ok"], only_partner["state"]) == (0, "need_info")
    assert len(only_partner["asks"]) == 1 and "pending" in only_partner["asks"][0]


@pytest.mark.parametrize("branch", BRANCHES)
def test_the_ask_names_only_the_pending_image(branch):
    got = _facts(branch, [{"kind": "other"}])
    assert got["state"] == "need_info" and len(got["asks"]) == 1
    assert "thiếu ảnh trạng thái giao dịch đang pending" in got["asks"][0]
    assert not any(w in got["asks"][0] + got["image_check"] for w in BANNED)


@pytest.mark.parametrize("waiver", ["", "chưa có mã GD NCC nên KTHO không check được"])
def test_the_waiver_sentence_changes_nothing(waiver):
    assert _facts("INC-12.2", [{}], waiver=waiver)["images_ok"] == 1
    assert _facts("INC-12.2", [{"kind": "other"}], waiver=waiver)["images_ok"] == 0


def _text(cid: str, branch: str, **kw) -> dict:
    step = _ship_steps()["s06e_ticket_text"]
    row = {name: "" for name in step["inputs"]["rows"][0]}
    row |= {"check_id": cid, "rows": [], "choose": [], "asks": [], "missing": [], "unqueried": [],
            "total_codes": 1, "is124": int(branch == "INC-12.4"), "ticket_branch": branch,
            "images_ok": 1, "image_failed": 0, "reporter_name": "requester.mock"}
    return _derive(step, row | kw)


@pytest.mark.parametrize("branch", BRANCHES)
def test_the_need_code_ask_and_the_checked_line_never_name_the_partner(branch):
    ask = _text("need_code", branch, missing=["mã giao dịch thu hộ FRT"])
    assert ask["reply_cause"] == ("Để kiểm tra giao dịch thu hộ treo cần mã giao dịch FRT và ảnh "
                                  "trạng thái giao dịch đang pending.")
    checked = _text("ict5", branch, waiver_quote="")["img_line"]
    assert checked == "- Ảnh trạng thái pending requester gửi: đạt."
    for field in (ask["reply_body"], ask["reply_cause"], checked):
        assert not any(w in field for w in BANNED)


def _texts(node) -> list[str]:
    if isinstance(node, dict):
        return [s for v in node.values() for s in _texts(v)]
    if isinstance(node, list):
        return [s for v in node for s in _texts(v)]
    return [node] if isinstance(node, str) else []


def _views() -> dict:
    ship = {s["id"]: s for s in next(w for w in _json(f"{W3}.json")["workflows"]
                                     if w["id"] == INC122)["definition"]["steps"]}
    overlay = _json(f"authoring/{W3}.json")["workflows"][INC122]["steps"]
    return {"ship": ship, "overlay": overlay}


@pytest.mark.parametrize("view", ["ship", "overlay"])
def test_the_decision_steps_say_nothing_about_a_partner_or_ktho(view):
    steps = _views()[view]
    for sid in ("s04c_facts", "s06e_ticket_text"):
        derived = steps[sid]["params"]["derivations"]
        assert not {"part_ok", "waived"} & {d["as"] for d in derived}, sid
        for d in derived:
            assert not any(w in d["expr"] for w in BANNED), (sid, d["as"])
    reasons = [r["reason"] for r in steps["s06a_detect"]["params"]["rules"]]
    assert not any(w in r for r in reasons for w in BANNED)


def test_pack_overlay_and_description_agree():
    views = _views()
    for sid in ("s04c_facts", "s06e_ticket_text"):
        assert views["overlay"][sid]["params"]["derivations"] == \
            views["ship"][sid]["params"]["derivations"], sid
    assert views["overlay"]["s06a_detect"]["params"]["rules"] == \
        views["ship"]["s06a_detect"]["params"]["rules"]
    ship_wf = next(w for w in _json(f"{W3}.json")["workflows"] if w["id"] == INC122)
    draft_wf = next(w for w in _json(f"drafts/{W3}.json")["workflows"] if w["id"] == INC122)
    over = _json(f"authoring/{W3}.json")["workflows"][INC122]
    assert ship_wf["version"] == over["version"] == "1.8.0"
    assert ship_wf["description"] == draft_wf["description"]
    assert "KTHO" not in ship_wf["description"] and "đối tác" not in ship_wf["description"]


# ── the golden on the fake engine: a ticket with ONE mRSA image concludes (both branches) ──

ONE_IMAGE = {"c122_ict5_one_image_only": "ict5", "c124_ict5_status_2": "ict5"}


def test_a_ticket_with_one_mrsa_image_reaches_the_conclusion(tmp_path, monkeypatch):
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    keep = [lines[0]] + [ln for ln in lines[1:] if json.loads(ln)["id"] in ONE_IMAGE]
    assert len(keep) == 1 + len(ONE_IMAGE)
    subset = tmp_path / "one.jsonl"
    subset.write_text("\n".join(keep) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    rc, _scores, _ = run_golden(subset, out, compile_workflows(_json(f"{W3}.json"), "fptshop"),
                                tenant="fptshop", **doubles(monkeypatch))
    assert rc == 0
    for line in (out / "results.jsonl").read_text(encoding="utf-8").splitlines():
        res = json.loads(line)
        run = res["run"]
        steps = {s["step_id"]: s["status"] for s in run["steps"]}
        decisions = run["outputs"]["s06a_detect"]["decisions"]
        decisions = decisions["records"] if isinstance(decisions, dict) else decisions
        assert decisions[0]["check_id"] == ONE_IMAGE[res["id"]], res["id"]
        assert (steps["s06g_handoff"], steps["s06f_reply_handoff"]) == ("succeeded", "skipped")
