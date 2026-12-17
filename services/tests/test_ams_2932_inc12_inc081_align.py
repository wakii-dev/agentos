"""#2932 (spec ams-inc-12-inc081-align, owner 2026-12-09) — wf_ams_inc_12_1 2.6.0 / 12_2 1.7.0.

INC-12 follows the INC-08.1 standard at two points:

* after an ICT5 conclusion the W1-02 hand-off carries ``reply_result`` / ``reply_cause`` /
  ``reply_greeting`` (INC-08.1 ``s03h_handoff``), so W1-02 sends the requester reply to W1-04
  («Dear anh/chị [~reporter], Kết quả: … Nguyên nhân: …»);
* a 12.1 ``lookup_error`` writes no public comment: it degrades to the #2517 fallback card like
  12_2 and INC-08.1.

Offline (no DB): the shipped pack's own expressions and the golden on the fake engine.
Red on origin/ci: each test below.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc121_doubles import doubles as inc121_doubles
from services.tests._w3_inc122_doubles import doubles as inc122_doubles

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W3, W1 = "ams-w3-finance-reconciliation", "ams-w1-ticket-coordination"
WF121, WF122 = "wf_ams_inc_12_1", "wf_ams_inc_12_2"
REPLY = ("reply_result", "reply_cause", "reply_greeting")


def _json(rel: str) -> dict:
    return json.loads((PACKS / rel).read_text(encoding="utf-8"))


def _wf(pack: dict, wid: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _steps(wid: str) -> dict:
    return {s["id"]: s for s in _wf(_json(f"{W3}.json"), wid)["definition"]["steps"]}


def _records(value) -> list:
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


def _runs(out: Path, wid: str, doubles, monkeypatch) -> dict:
    golden = ROOT / "services/tests/fixtures/workflow_golden" / f"{wid}.jsonl"
    run_golden(golden, out, compile_workflows(_json(f"{W3}.json"), "fptshop"),
               tenant="fptshop", **doubles(monkeypatch))
    lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
    return {r["id"]: r["run"] for r in map(json.loads, lines)}


def _status(run: dict, step: str) -> str | None:
    return {s["step_id"]: s["status"] for s in run["steps"]}.get(step)


def _check_id(run: dict) -> str:
    rows = _records(((run["outputs"] or {}).get("s06a_detect") or {}).get("decisions"))
    return rows[0]["check_id"] if rows else ""


def test_versions_and_the_overlay_say_the_same():
    pack, over = _json(f"{W3}.json"), _json(f"authoring/{W3}.json")["workflows"]
    for wid, version in ((WF121, "2.9.1"), (WF122, "1.9.1")):
        assert _wf(pack, wid)["version"] == over[wid]["version"] == version
        ship = _steps(wid)
        for sid in ("s06f_reply_handoff", "s06g_handoff"):
            for key in ("guard", "degrade_when_skipped"):
                assert over[wid]["steps"][sid][key] == ship[sid][key], (wid, sid, key)
            assert over[wid]["steps"][sid]["params"]["handoff_inputs"] == \
                ship[sid]["params"]["handoff_inputs"], (wid, sid)
        for name in REPLY:
            expr = {d["as"]: d["expr"] for d in
                    over[wid]["steps"]["s06e_ticket_text"]["params"]["derivations"]}[name]
            assert expr == {d["as"]: d["expr"] for d in
                            ship["s06e_ticket_text"]["params"]["derivations"]}[name], (wid, name)


# ── P2-a: the requester reply after ICT5 (INC-08.1 s03h_handoff) ──


@pytest.mark.parametrize("wid", [WF121, WF122])
def test_the_conclusion_hand_off_carries_the_reply_like_inc_08_1(wid):
    params = _steps(wid)["s06g_handoff"]["params"]
    sent = params["handoff_inputs"]
    for name in REPLY:
        assert sent[name] == "${s06e_ticket_text.rows_derived.0.%s}" % name
    assert {"reply_cause", "reply_result"} <= set(params["business_keys"])
    assert sent["skip_narrative"] is True and params["single_card"] is True
    # the receiving side (W1-02 → W1-04) reads exactly these input names
    w102 = {s["id"]: s for s in _wf(_json(f"{W1}.json"), "wf_ams_w1_02")["definition"]["steps"]}
    got = w102["s08k_reply_handoff"]["params"]["handoff_inputs"]
    assert (got["result"], got["cause"], got["greeting"]) == (
        "${reply_result?}", "${reply_cause?}", "${reply_greeting?}")


def _w1_04_text(result: str, cause: str, greeting: str) -> dict:
    w104 = {s["id"]: s for s in _wf(_json(f"{W1}.json"), "wf_ams_w1_04")["definition"]["steps"]}
    step = w104["s01b_reply_check"]
    row = {"issue_key": "FADS-1", "result": result, "cause": cause, "requester_action": "",
           "keep_status": True, "greeting": greeting, "reply_body": ""}
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


@pytest.mark.parametrize("wid, doubles", [(WF121, inc121_doubles), (WF122, inc122_doubles)])
def test_every_ict5_run_sends_the_tagged_requester_reply(tmp_path, monkeypatch, wid, doubles):
    runs = _runs(tmp_path, wid, doubles, monkeypatch)
    seen = set()
    for case, run in runs.items():
        if _status(run, "s06g_handoff") != "succeeded":
            continue
        sent = run["outputs"]["s06g_handoff"]["inputs"]
        row = _records(run["outputs"]["s06e_ticket_text"]["rows_derived"])[0]
        if _check_id(run) != "ict5":  # 12_2 ams_choose: AMS picks, nothing to tell the requester
            assert not sent.get("reply_result") and not sent.get("reply_cause"), case
            continue
        seen.add(case)
        if row.get("new_fmt") == 1:  # #3198: AMS-template hand-off has no requester reply (R-1 exception)
            continue
        assert sent["reply_greeting"].startswith("Dear anh/chị [~") and \
            sent["reply_greeting"].endswith("],"), case
        assert sent["reply_result"] and sent["reply_cause"], case
        assert "ICT5" not in sent["reply_result"] + sent["reply_cause"], case
        # W1-04 accepts it and posts the INC-08.1 shape
        text = _w1_04_text(sent["reply_result"], sent["reply_cause"], sent["reply_greeting"])
        assert text["ready"] == 1, (case, text["stop_reason"])
        assert text["reply_text"].split("\n")[0] == sent["reply_greeting"], case
        assert "\nKết quả: " in text["reply_text"] and "\nNguyên nhân: " in text["reply_text"]
        # the requester is tagged by the W1-04 reply, not by the team note
        assert "Dear anh/chị" not in row["ticket_note"], case
    assert seen, "no ICT5 golden run reached the hand-off"


# ── P2-b: 12.1 lookup_error → #2517 fallback, no public comment ──


def test_12_1_lookup_error_is_not_a_requester_reply_like_12_2():
    s121, s122 = _steps(WF121), _steps(WF122)
    for steps in (s121, s122):
        assert "lookup_error" not in steps["s06f_reply_handoff"]["guard"]
        assert "lookup_error" not in json.dumps(steps["s06g_handoff"], ensure_ascii=False)
        cases = steps["s06f_reply_handoff"]["degrade_when_skipped"]["cases"]
        assert any("== 'lookup_error'" in c["when"] for c in cases)
    for d in s121["s06e_ticket_text"]["params"]["derivations"]:
        if d["as"] in ("reply_result", "reply_cause", "reply_action", "reply_body", "ask_body"):
            assert "lookup_error" not in d["expr"], d["as"]
    assert s121["s06g_handoff"]["degrade_when_skipped"]["unless"].startswith(
        "s06a_detect.decisions.0.check_id != 'ict5'")


def test_every_12_1_lookup_error_run_degrades_and_writes_nothing(tmp_path, monkeypatch):
    runs = _runs(tmp_path, WF121, inc121_doubles, monkeypatch)
    lookups = {c: r for c, r in runs.items() if _check_id(r) == "lookup_error"}
    assert len(lookups) >= 4, sorted(lookups)
    for case, run in lookups.items():
        assert run["status"] == "degraded", case
        assert _status(run, "s06f_reply_handoff") == "skipped", case
        assert _status(run, "s06g_handoff") == "skipped", case
        row = _records(run["outputs"]["s06e_ticket_text"]["rows_derived"])[0]
        assert not (row["reply_body"] or row["reply_result"] or row["reply_cause"]
                    or row["reply_action"] or row["ticket_note"]), case
