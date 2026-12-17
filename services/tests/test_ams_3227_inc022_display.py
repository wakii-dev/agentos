"""#3227 (spec ams-inc-02-2-aegis §Design «Đọc ảnh Web + lời báo (#3227)»; design display-read-022 v10) — wf_ams_inc_02_2 1.6.0:
the requester's claim text and the Web page pictures can conclude ``web_display_mismatch`` (PL ICT2.1, handed to W1-02),
behind ONE switch (``s00c_inputs.inputs.rows[0].display_conclusion_on``) that ships ON since #3243 (1.7.0; 1.6.0 shipped it OFF). OFF stays absolutely neutral: no
claim model, no picture download / OCR / vision, the conclusion and the comment of 1.5.4.

Everything runs the SHIPPED expressions on the real fake-engine golden (guards, ``${}`` resolver, every op real; only the
model and the OCR are doubles, ``services/tests/_w4_inc022_doubles.py``). Offline, no DB.
"""
from __future__ import annotations

import copy
import itertools
import json
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w4_inc022_doubles import inc022_doubles
from services.tests.test_ams_2389_inc022_rules import _derive

PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_2"
TENANT = "fptshop"
FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN = FIXTURES / "workflow_golden" / f"{WF}.jsonl"
ON_GOLDEN = FIXTURES / "workflow_golden_switch_on" / f"{WF}_display.jsonl"
OFF_GOLDEN = FIXTURES / "workflow_golden_switch_off" / f"{WF}.jsonl"   # #3243: the pre-ON golden, pins the OFF path
AUTHORING = (Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/authoring" / f"{PACK_ID}.json")
SWITCH = "display_conclusion_on"
CID = "s03a_detect.decisions.0.check_id"
URL = ("https://ci-estore-v2.fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb"
       "?sku=00905860")
RAM_CLAIM = "ô Dung lượng RAM bị trống"
RAM_NO_CLAIM = "thông số Dung lượng RAM."


def _wf(pack: dict) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == WF)


def _steps(pack: dict) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _pack(on: bool) -> dict:
    pack = copy.deepcopy(load_pack(PACK_ID))
    _steps(pack)["s00c_inputs"]["inputs"]["rows"][0][SWITCH] = on   # the shipped pack is ON (#3243): force either state
    return pack


STEPS = _steps(load_pack(PACK_ID))
WEB_CHAIN = ("s01e2_web_get_attachment", "s01f2_web_image_ocr", "s01g2_web_image_text", "s01h2_web_fields",
             "s01i2_web_specs")


# ── the run helper: a golden case on the real fake engine ────────────────────────────────────────────
def _golden_lines() -> list[dict]:
    return [json.loads(x) for x in GOLDEN.read_text("utf-8").splitlines() if x.strip()]


def _case(cid: str, description: str, images: tuple[str, ...] = (), key: str = "FADS-97000", fault: str = "",
          summary: str = "Web FPTShop thông số RAM (mẫu CI)") -> dict:
    """A ticket on SKU 00905860 (the golden's laptop) with ``description`` and the named pictures attached."""
    base = next(c for c in _golden_lines()[1:] if c["id"] == "inc022_ci_00905860_laptop_ram_storage")
    c = copy.deepcopy(base)
    c["id"], c["kind"] = cid, "display"
    jr = c["mock"]["records"]["jira-requester-read"][0]
    jr["key"] = key
    jr["outputs"]["jira_get_issue"].update({
        "key": key, "summary": summary, "description": f"Trang {URL} trên web FPTShop, {description}",
        "attachments": [{"filename": n, "id": str(93000 + i), "mime_type": "image/png", "size": 2048}
                        for i, n in enumerate(images)]})
    c["mock"]["records"]["jira-files"] = [{"attachment_id": str(93000 + i), "outputs": {"jira_get_attachment": {
        "attachment_id": str(93000 + i), "encoding": "base64", "filename": n, "mime_type": "image/png",
        "size_bytes": 2048, "text": None, "truncated": False,
        "base64": f"minio://agentos/tenants/fptshop/mcp/jira-files/ingest/run/run_mock_3227/{n}"}}}
        for i, n in enumerate(images)]
    if not images:
        c["mock"]["records"].pop("jira-files")
    if fault:
        c["mock"].setdefault("fixtures", {})["jira-files"] = {"jira-files.jira_get_attachment": fault}
        c["mock"]["records"].pop("jira-files", None)
    c["trigger"]["inputs"]["issue_key"] = key
    c["expect"] = {"decisions": {"run.status": "succeeded"}, "evidence": copy.deepcopy(base["expect"]["evidence"])}
    return c


def _run(cases: list[dict], pack: dict) -> dict[str, dict]:
    """``{case id: {check_id, status, steps, outputs, run}}`` of the cases run on ``pack``."""
    with tempfile.TemporaryDirectory() as tmp:
        g = Path(tmp) / "g.jsonl"
        g.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [_golden_lines()[0], *cases]), "utf-8")
        out = Path(tmp) / "out"
        out.mkdir()
        with inc022_doubles() as kw:
            run_golden(g, out, compile_workflows(pack, TENANT), tenant=TENANT, **kw)
        got = {}
        for line in (out / "results.jsonl").read_text("utf-8").splitlines():
            r = json.loads(line)
            o = r["run"]["outputs"]
            decision = (o.get("s03a_detect") or {}).get("decisions")
            if isinstance(decision, dict) and decision.get("__kind__"):
                decision = decision["records"]
            got[r["id"]] = {
                "check_id": (decision or [{}])[0].get("check_id"), "status": (r["run"].get("status")),
                "steps": {s["step_id"]: s["status"] for s in r["run"].get("steps") or []}, "outputs": o}
        return got


def _skipped(res: dict, step: str) -> bool:
    """A guarded-out (or empty) fan-out: no output, or no item produced anything (the step trace says ``succeeded``)."""
    o = res["outputs"].get(step)
    return o is None or (isinstance(o, dict) and (o.get("skipped") is True or not any(o.get("items") or [])))


def _derived(res: dict, step: str) -> dict:
    d = res["outputs"][step]["rows_derived"]
    return (d["records"] if isinstance(d, dict) else d)[0]


# ── the switch (owner 2026-12-16, #3243): ONE literal, ON ───────────────────────────────────────────────────
def test_switch_ships_on_in_the_pack_and_in_the_overlay_and_lives_in_one_place():
    """Red when the default flips back or a second flag appears: the switch is one value, never the code."""
    assert STEPS["s00c_inputs"]["inputs"]["rows"][0][SWITCH] is True
    authored = json.loads(AUTHORING.read_text("utf-8"))["workflows"][WF]["steps"]
    assert authored["s00c_inputs"]["inputs"]["rows"][0][SWITCH] is True
    literal = [sid for sid, s in STEPS.items()
               if any(k == SWITCH and isinstance(v, bool) for row in (s.get("inputs") or {}).get("rows", [])
                      if isinstance(row, dict) for k, v in row.items())]
    assert literal == ["s00c_inputs"]  # review 2026-12-15 P1-1: s00c (the entry gate) reads it first; s00f reads it back
    assert STEPS["s00f_target"]["inputs"]["rows"][0]["display_on_in"] == "${s00c_inputs.rows_derived.0.display_on}"
    readers = {sid for sid, s in STEPS.items() if "display_on" in json.dumps(s, ensure_ascii=False)}
    assert {"s00c_inputs", "s00f_target", "s00h_claim_extract", "s02g_display_check"} <= readers


#: a ticket the input gate let through (a link, one SKU, a Monitor)
S00F_ROW = {"link_slug": "macbook", "lookup": True, "monitor": "m@mock.example", "sku_in": "00905860"}


@pytest.mark.parametrize("value", [False, None])
@pytest.mark.parametrize(("channel", "images", "web"), [("web", 2, True), ("app", 2, False), ("web", 0, False)])
def test_switch_off_or_missing_never_opens_the_web_picture_chain(value, channel, images, web):
    got = _derive("s00f_target", {**S00F_ROW, "channel": channel, "image_count": images, "display_on_in": value})
    assert got["go_web_images"] is False and got["display_on"] is False
    assert got["go_images"] is (channel == "app" and images > 0)  # the App channel is untouched


@pytest.mark.parametrize(("channel", "images", "web"), [("web", 2, True), ("app", 2, False), ("web", 0, False)])
def test_switch_on_opens_the_web_chain_only_for_a_web_ticket_with_pictures(channel, images, web):
    got = _derive("s00f_target", {**S00F_ROW, "channel": channel, "image_count": images, "display_on_in": True})
    assert got["go_web_images"] is web and got["go_images"] is (channel == "app" and images > 0)


def test_switch_a_row_without_the_column_fails_loud():
    with pytest.raises(Exception, match="display_on_in"):
        _derive_without_column(STEPS["s00f_target"]["params"])


def _derive_without_column(params: dict) -> None:
    import asyncio

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    row = {k: None for k in STEPS["s00f_target"]["inputs"]["rows"][0] if k != "display_on_in"}
    asyncio.run(derive_column.execute(params, pd.DataFrame([row]), OpContext(expr=ExprEngine())))


def test_switch_off_the_claim_extract_and_the_web_picture_chain_do_not_run_either():
    """Red when a guard loses the switch (pack or authoring overlay): OFF is neutral — no model, no download."""
    authored = json.loads(AUTHORING.read_text("utf-8"))["workflows"][WF]["steps"]
    for by_id in (STEPS, authored):
        assert "s00f_target.rows_derived.0.display_on" in by_id["s00h_claim_extract"]["guard"]
        for sid in WEB_CHAIN:
            assert by_id[sid].get("guard") is not None, sid
        assert "s00f_target.rows_derived.0.go_web_images" in by_id["s01e2_web_get_attachment"]["guard"]
    assert "display_on" in [d["as"] for d in STEPS["s00f_target"]["params"]["derivations"]]
    go = next(d for d in STEPS["s00f_target"]["params"]["derivations"] if d["as"] == "go_web_images")
    assert "col['display_on']" in go["expr"]


# ── OFF is neutral, ON concludes (the real engine, a ticket with a claim AND a Web picture) ───────────
ON_OFF = [
    # id, description, pictures, OFF, ON
    ("claim_only_other_image", RAM_CLAIM + ".", ("anh-chat-khac.png",), "spec_match", "web_display_mismatch"),
    ("claim_only_no_image", RAM_CLAIM + ".", (), "need_media", "need_media"),
    ("image_true_blank_no_claim", RAM_NO_CLAIM, ("web-ram-trong-that.png",), "spec_match", "web_display_mismatch"),
    ("image_true_blank_and_claim", RAM_CLAIM + ".", ("web-ram-trong-that.png",), "spec_match", "web_display_mismatch"),
    ("image_differs_8gb", RAM_NO_CLAIM, ("web-ram-8gb.png",), "spec_match", "web_display_mismatch"),
    ("image_sees_36gb_claim_blank", RAM_CLAIM + ".", ("web-ram-36gb.png",), "spec_match", "spec_match"),
    ("claim_shows_8gb", "Dung lượng RAM hiển thị 8GB.", ("anh-chat-khac.png",), "spec_match", "web_display_mismatch"),
    # #3285 reverses #3227 §5 «card / price = weak proof»: only a value inside the 60-character window AFTER the label
    # demotes a blank-cell picture to «empty_weak». A value in a card ABOVE the label or in a price far from it is a loose
    # number of the page, no proof the cell holds it (FADS-54099).
    ("card_no_claim", RAM_NO_CLAIM, ("web-ram-trong-the.png",), "spec_match", "web_display_mismatch"),
    ("card_and_claim", RAM_CLAIM + ".", ("web-ram-trong-the.png",), "spec_match", "web_display_mismatch"),
    ("price_no_claim", RAM_NO_CLAIM, ("web-ram-trong-gia.png",), "spec_match", "web_display_mismatch"),
    ("price_and_claim", RAM_CLAIM + ".", ("web-ram-trong-gia.png",), "spec_match", "web_display_mismatch"),
]
CASES = [_case(f"d_{n}", d, im, key=f"FADS-97{k:03d}") for k, (n, d, im, _off, _on) in enumerate(ON_OFF)]


@pytest.fixture(scope="module")
def runs() -> dict[str, dict[str, dict]]:
    return {"off": _run(CASES, _pack(False)), "on": _run(CASES, _pack(True))}


@pytest.mark.parametrize(("name", "off", "on"), [(n, o, x) for n, _d, _i, o, x in ON_OFF], ids=[x[0] for x in ON_OFF])
def test_the_conclusion_follows_the_switch(runs, name, off, on):
    assert runs["off"][f"d_{name}"]["check_id"] == off
    assert runs["on"][f"d_{name}"]["check_id"] == on


def test_off_reads_nothing_and_the_comment_is_the_old_one(runs):
    for name, *_ in ON_OFF:
        r = runs["off"][f"d_{name}"]
        for sid in ("s00h_claim_extract", *WEB_CHAIN[:4]):
            assert _skipped(r, sid), (name, sid)
        note = _derived(r, "s03d_ticket_note")["ticket_note"]
        assert "Kết quả kiểm tra hiển thị" not in note
        assert _derived(r, "s02g_display_check")["n_display"] == 0
        assert r["status"] == "succeeded"


def test_on_the_picture_chain_runs_only_when_a_picture_can_change_the_verdict(runs):
    assert _skipped(runs["on"]["d_claim_only_no_image"], "s01e2_web_get_attachment")
    assert not _skipped(runs["on"]["d_image_true_blank_and_claim"], "s01e2_web_get_attachment")


def test_on_a_true_blank_cell_carries_its_evidence_picture_and_goes_to_w1_02(runs):
    r = runs["on"]["d_image_true_blank_and_claim"]
    note = _derived(r, "s03d_ticket_note")
    assert note["handoff_pl"] == "ICT2.1" and note["evidence_ref"]
    assert "Kết quả: Màn hình Web/App hiển thị khác dữ liệu hệ thống" in note["ticket_note"]
    assert r["outputs"]["s03f_handoff"]["target_workflow"] == "wf_ams_w1_02"
    assert r["status"] == "succeeded"


def test_on_a_value_read_from_the_picture_never_reaches_the_comment(runs):
    note = _derived(runs["on"]["d_image_differs_8gb"], "s03d_ticket_note")["ticket_note"]
    assert "8 GB" not in note and "8GB" not in note and "36 GB" in note


def test_on_the_claim_only_ticket_says_it_is_not_confirmed_by_a_picture(runs):
    note = _derived(runs["on"]["d_claim_only_other_image"], "s03d_ticket_note")["ticket_note"]
    assert "Chưa xác nhận bằng ảnh" in note


def test_off_a_second_path_to_the_claim_model_is_caught_red_when_the_s00h_guard_loses_the_switch():
    """Review P3-3: the golden counts MCP calls, not model calls; this run asserts the model step itself is skipped when
    OFF, and that the assertion is RED when s00h's guard no longer carries the switch (the extract then runs)."""
    case = [_case("m_claim", RAM_CLAIM + ".", ("anh-chat-khac.png",), key="FADS-97920")]
    assert _skipped(_run(case, _pack(False))["m_claim"], "s00h_claim_extract")
    pack = _pack(False)
    guard = _steps(pack)["s00h_claim_extract"]["guard"]
    assert "s00f_target.rows_derived.0.display_on" in guard
    _steps(pack)["s00h_claim_extract"]["guard"] = guard.replace(" and s00f_target.rows_derived.0.display_on", "")
    assert not _skipped(_run(case, pack)["m_claim"], "s00h_claim_extract")


# ── faults (ON): the picture read degrades, never holds the hand-off (get_attachment@1.2.0) ───────────
@pytest.mark.parametrize("fault", ["__image_busy__", "__server_error__"])
def test_on_a_jira_files_fault_degrades_the_picture_read_and_the_ticket_is_still_concluded(fault):
    cases = [_case("f_claim", RAM_CLAIM + ".", ("web-ram-trong-that.png",), key="FADS-97900", fault=fault),
             _case("f_nothing", RAM_NO_CLAIM, ("web-ram-trong-that.png",), key="FADS-97901", fault=fault)]
    on = _run(cases, _pack(True))
    off = _run(cases, _pack(False))
    for name in ("f_claim", "f_nothing"):
        assert off[name]["check_id"] == "spec_match" and off[name]["status"] == "succeeded"  # OFF: not even fetched
        assert not _skipped(on[name], "s01e2_web_get_attachment")
        assert on[name]["steps"].get("s03f_handoff") != "failed" and on[name]["steps"].get("s03e_reply_handoff") != "failed"
    assert on["f_claim"]["check_id"] == "web_display_mismatch"  # the words still conclude
    # #3251: a picture the system could not fetch is measured, not said — the conclusion is the switch-OFF one
    assert on["f_nothing"]["check_id"] == off["f_nothing"]["check_id"] == "spec_match"


def test_on_a_failed_claim_read_concludes_as_the_switch_off_path():
    """#3251: a claim read with no usable result is measured, never said (1.7.0 said ``lookup_error``)."""
    cases = [_case("c_down", RAM_CLAIM + ". đọc lời báo lỗi", ("anh-chat-khac.png",), key="FADS-97910")]
    assert _run(cases, _pack(False))["c_down"]["check_id"] == "spec_match"  # OFF: the model is never called
    assert _run(cases, _pack(True))["c_down"]["check_id"] == "spec_match"


# ── the golden, both states ──────────────────────────────────────────────────────────────────────────
def test_the_golden_holds_in_both_states_and_the_switch_is_in_the_expectations(tmp_path):
    """ON (shipped, #3243): the shipped 62-case golden (the 2 inc022_off_blank_word_* cases live in the OFF golden only) and the display golden pass on the shipped pack. OFF (forced): the
    pre-ON 64-case golden passes, the display golden goes RED (every case whose download or verdict depends on the switch)."""
    with inc022_doubles() as kw:
        code, scores, _ = run_golden(GOLDEN, tmp_path / "on-shipped", compile_workflows(load_pack(PACK_ID), TENANT),
                                     tenant=TENANT, **kw)
    assert code == 0 and len(scores["cases"]) == 63, [c["id"] for c in scores["cases"] if not c["strict"]]  # 62 + inc022_link_in_comment_of_anyone (#3350)
    with inc022_doubles() as kw:
        code, scores, _ = run_golden(OFF_GOLDEN, tmp_path / "off", compile_workflows(_pack(False), TENANT),
                                     tenant=TENANT, **kw)
    assert code == 0 and len(scores["cases"]) == 64, [c["id"] for c in scores["cases"] if not c["strict"]]
    with inc022_doubles() as kw:
        code, scores, _ = run_golden(ON_GOLDEN, tmp_path / "on", compile_workflows(_pack(True), TENANT),
                                     tenant=TENANT, **kw)
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    n_on = len(scores["cases"])
    with inc022_doubles() as kw:
        code, scores, _ = run_golden(ON_GOLDEN, tmp_path / "on-but-off", compile_workflows(_pack(False), TENANT),
                                     tenant=TENANT, **kw)
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    cases = [json.loads(x) for x in ON_GOLDEN.read_text("utf-8").splitlines()[1:]]
    need_switch = {c["id"] for c in cases
                   if c["expect"]["decisions"].get("calls.jira-files.jira_get_attachment") == 1
                   or c["expect"]["decisions"].get("outputs.s03a_detect.decisions.0.check_id") == "web_display_mismatch"}
    # every case whose verdict or picture download depends on the switch is red when it is off (the rest are the
    # display cases that conclude the same either way: the switch does not change them)
    assert code == 1 and need_switch <= red and len(need_switch) >= 30 and len(red) < n_on, (len(red), n_on)


# ── s03a: 13 rules, exactly one fires on every cell, every condition pinned ───────────────────────────
RULES = STEPS["s03a_detect"]["params"]["rules"]
STATES = ("checked", "ticket_unreadable", "need_input", "need_media", "no_monitor", "lookup_error", "product_unresolved")


def _grid() -> list[dict]:
    out = []
    for st, nm, nu, nd, hc, cf in itertools.product(STATES, (0, 2), (0, 1), (0, 1, 3), (True, False), (False, True)):
        if (nm or nu or nd) and not hc:
            continue
        out.append({"state": st, "n_mismatch": nm, "n_unchecked": nu, "n_display": nd, "has_checked_result": hc,
                    "display_read_failed": cf})
    return out


def _hits(rules: list[dict], rows: list[dict]) -> list[list[str]]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    df = pd.DataFrame(rows)
    mask = [conditions_mask(df, r["conditions"], r.get("match") or "all") if r["conditions"]
            else pd.Series(True, index=df.index) for r in rules]
    return [[r["id"] for r, m in zip(rules, mask, strict=True) if m.iloc[i]] for i in range(len(rows))]


def test_s03a_exactly_one_rule_fires_on_every_cell():
    rows = _grid()
    bad = [(r, h) for r, h in zip(rows, _hits(RULES, rows), strict=True) if len(h) != 1]
    assert len(RULES) == 13 and len({r["id"] for r in RULES}) == 11 and len(rows) == 182 and not bad, bad[:3]


def test_s03a_every_condition_is_pinned_by_the_grid():
    rows = _grid()
    survived = []
    for i, rule in enumerate(RULES):
        for j, cond in enumerate(rule["conditions"]):
            mutated = copy.deepcopy(RULES)
            del mutated[i]["conditions"][j]
            if all(len(h) == 1 for h in _hits(mutated, rows)):
                survived.append((rule["id"], cond["column"]))
    assert not survived, survived


def test_s03a_web_display_mismatch_is_below_spec_mismatch_and_above_match():
    fact = {"state": "checked", "n_mismatch": 0, "n_unchecked": 0, "n_display": 1, "has_checked_result": True,
            "display_read_failed": False}
    assert _hits(RULES, [fact]) == [["web_display_mismatch"]]
    assert _hits(RULES, [{**fact, "n_mismatch": 1}]) == [["spec_mismatch"]]  # a spec that differs wins
    assert _hits(RULES, [{**fact, "n_display": 0}]) == [["spec_match"]]
    assert _hits(RULES, [{**fact, "n_display": 0, "display_read_failed": True}]) == [["lookup_error"]]


# ── the entry gate: «bị/để/đang trống» (typed diacritics) passes, «để trong giỏ hàng» does not ───────
@pytest.mark.parametrize("text", [
    "Dung lượng RAM bị trống mặc dù PIM có dữ liệu", "Dung lượng RAM bị trống nhé", "ô Dung lượng RAM đang bị trống hoàn toàn",
    "Dung lượng RAM bị trống luôn", "Ô Dung lượng RAM bị trống dù đã cập nhật", "phần Dung lượng RAM để trống không có giá trị",
    "Ô Dung lượng RAM BỊ TRỐNG", "ô Dung lượng RAM bị trống.", "ô Dung lượng RAM đang để trống.",
    # pasted text: no-break space, two spaces, a line break, decomposed (NFD) and «tổ hợp» accents (review P3-2)
    "ô RAM bị\u00a0trống", "ô RAM bị  trống", "ô RAM bị\ntrống", unicodedata.normalize("NFD", "Ô Dung lượng RAM bị trống"),
    "ô RAM bi\u0323 tro\u0302\u0301ng", "ô RAM đe\u0302\u0309 tro\u0302\u0301ng"])
def test_gate_the_blank_symptom_the_requester_types_passes_the_entry_gate(text):
    assert _gate(text)["has_bug"] is True


@pytest.mark.parametrize("text", [
    "sản phẩm còn trong kho.", "khách hàng nhờ hỗ trợ trong quá trình mua.", "RAM hiển thị trong trang sản phẩm.",
    "sản phẩm để trong giỏ hàng.", "hàng để trong kho.", "sản phẩm bị trong giỏ.", "o Dung luong RAM bi trong",
    "ô RAM bỏ trống", "ô RAM còn trống", "ô RAM hiển thị trống"])
def test_gate_other_words_stay_out_and_the_known_misses_are_the_owners_choice(text):
    """The accent-less spelling and a blank word with no verb («bỏ / còn / hiển thị trống») are NOT read (owner 2026-12-15:
    accepted loss of recall; the ticket still passes when its title carries another bug word)."""
    assert _gate(text)["has_bug"] is False


def _gate(text: str, on: bool = True) -> dict:
    base = {"summary": "Web FPTShop ô RAM", "description": f"Trang {URL} trên web FPTShop, {text}", "ticket_error": "",
            "ticket_read": True, "comments": None, "excluded_indexes": None, SWITCH: on}   # #3350: the gate now takes the comments
    return _derive("s00c_inputs", base)


def test_gate_bug_pattern_is_the_shipped_one():
    """The folded (accent-less) bug word list is NOT touched: the new signal is a separate flag on the raw text."""
    old = next(d for d in STEPS["s00c_inputs"]["params"]["derivations"] if d["as"] == "bug_pattern")["expr"]
    assert old == ("'(^|[^a-z0-9])(thieu|sai|lech|khong hien( thi)?|chua hien( thi)?|khong dung|khong khop|khac|"
                   "thong so|cau hinh)([^a-z0-9]|$)'")


# ── publish gate (same as test_ams_3204_inc021_publish_gate): no mandatory usage the owner has not bound ──
#: The mandatory ``skill_owner_secret`` usages of wf_ams_inc_02_2 at origin/ci (1.5.4): the new picture download
#: must NOT add one (get_attachment@1.1.0 would: the W1-01 readiness door then sees INC-02.2 as ``tested``).
MANDATORY_AT_ORIGIN_CI = {
    "s00d_get_upc_only", "s00e_get_upc_skus", "s01a_get_products_by_skus", "s01d_get_product_attributes",
    "s01e_jira_get_attachment", "s02a_get_sku_by_sku", "s02b_get_upc_by_upc", "s02d_get_spec_template"}


def _mandatory(pack: dict) -> set[str]:
    from services.runtime.tools.mcp_credentials_resolve import definition_usages
    from services.runtime.tools.mcp_soft_read import mandatory_usages

    compiled = next(c for c in compile_workflows(pack, TENANT).values() if c.canonical == WF)
    return {u["usage_id"] for u in mandatory_usages(definition_usages(compiled.definition))}


def test_the_web_picture_download_is_an_optional_usage_so_inc022_publishes_unbound():
    assert _mandatory(load_pack(PACK_ID)) <= MANDATORY_AT_ORIGIN_CI


def test_the_gate_is_red_without_the_degrade_pin():
    pack = copy.deepcopy(load_pack(PACK_ID))
    _steps(pack)["s01e2_web_get_attachment"]["skill_ref"]["version"] = "1.1.0"
    assert _mandatory(pack) - MANDATORY_AT_ORIGIN_CI == {"s01e2_web_get_attachment"}


def test_s01g2_names_a_degraded_download_like_a_failed_one_and_keeps_a_refusal_apart():
    images = [{"filename": f"{n}.png"} for n in ("a", "b", "c", "d")]
    fetch = [{"index": 0, "status": "degraded", "tool_error": "http"},
             {"index": 1, "status": "degraded", "tool_error": "schema"},
             {"index": 2, "status": "failed", "code": "invalid_arguments"},
             {"index": 3, "status": "succeeded"}]
    got = _derive("s01g2_web_image_text", {"fetch": fetch, "images": images, "ocr": [], "ocr_report": [], "shots": []})
    assert list(got["failed_idx"]) == [0] and list(got["refused_idx"]) == [1, 2]
    assert [d["file"] for d in got["download_failed"]] == ["a.png"]


# ── graph: every step a step reads is its own ancestor, the list is in dependency order ───────────────
def test_t07b_every_step_a_step_reads_is_its_own_ancestor_and_the_list_is_in_order():
    steps = _wf(load_pack(PACK_ID))["definition"]["steps"]
    by = {s["id"]: s for s in steps}
    order = {s["id"]: k for k, s in enumerate(steps)}
    memo: dict[str, set[str]] = {}

    def anc(i: str) -> set[str]:
        if i not in memo:
            memo[i] = set()
            memo[i] = {x for d in by[i].get("depends_on") or [] if d in by for x in ({d} | anc(d))}
        return memo[i]

    ids = sorted(by, key=len, reverse=True)
    pat = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(x) for x in ids) + r")(?![A-Za-z0-9_])")
    bad = []
    for i, s in by.items():
        body = {k: v for k, v in s.items() if k not in ("depends_on", "id", "title", "source_ref", "skill_ref")}
        bad += [(i, r) for r in set(pat.findall(json.dumps(body, ensure_ascii=False))) - {i} if r not in anc(i)]
    assert len(steps) == 42 and not bad, bad   # +2: ib_agent_comments, ib_comment_history (#3350)
    assert not [(i, d) for i in by for d in anc(i) if order[d] > order[i]]


def test_the_whole_pack_version_pins_stay_in_step():
    wf = _wf(load_pack(PACK_ID))
    assert wf["version"] == "1.8.0"   # #3350 link/SKU/UPC từ bình luận người (1.8.0); 1.7.9 trước đó
    authored = json.loads(AUTHORING.read_text("utf-8"))
    assert authored["workflows"][WF]["version"] == "1.8.0"
    tables = {t["name"]: t for t in load_pack(PACK_ID)["tables"]}
    assert tables["ams_w4_conclusions"]["version"] == "1.7.0" and tables["ams_w4_inc_02_epic_rules"]["version"] == "1.1.0"
    assert any(r["use_case"] == "INC-02.2" and r["conclusion"] == "web_display_mismatch" and r["pl"] == "ICT2.1"
               for r in tables["ams_w4_conclusions"]["rows"])
    assert any(r["use_case"] == "INC-02.2" and r["conclusion"] == "web_display_mismatch" and r["epic"] == "FADS-1868"
               for r in tables["ams_w4_inc_02_epic_rules"]["rows"])


def test_the_other_use_cases_keep_their_rows_and_steps():
    tables = {t["name"]: t for t in load_pack(PACK_ID)["tables"]}
    uc = {r["use_case"] for r in tables["ams_w4_conclusions"]["rows"] if r["conclusion"] == "web_display_mismatch"}
    assert uc == {"INC-02.1", "INC-02.2"}


# ── OFF is the gate and the conclusion of 1.5.4 (review 2026-12-15 P1-1, P2-2) ──────────────────────────
BLANK_SENTENCES = ["ô Dung lượng RAM bị trống mặc dù PIM có dữ liệu.", "phần Dung lượng RAM để trống không có giá trị.",
                   "ô RAM bị trống.", "kho đang trống."]


@pytest.mark.parametrize("text", BLANK_SENTENCES)
def test_gate_off_the_blank_word_never_lets_a_ticket_in_and_on_it_does(text):
    """Red when ``has_blank_word`` stops reading the switch: OFF a ticket whose only sign is «… bị trống» stays
    ``need_input`` (1.5.4); ON it passes the entry gate."""
    off, on = _gate(text, on=False), _gate(text, on=True)
    assert off["display_on"] is False and off["has_blank_word"] is False and off["has_bug"] is False
    assert on["display_on"] is True and on["has_blank_word"] is True and on["has_bug"] is True


def test_gate_off_a_missing_switch_is_off():
    assert _derive("s00c_inputs", {"summary": "Web FPTShop ô RAM", "ticket_error": "",
                                   "ticket_read": True, "comments": None, "excluded_indexes": None,
                                   "description": f"Trang {URL} ô RAM bị trống"})["has_bug"] is False


#: origin/ci at the time of #3227 = the pack of 1.5.4 (the last one without the display read)
BASE_154 = "956becfeff3a51539b3508dc6b39e33c6f7ac2c0"


def _pack_154() -> dict:
    """The shipped pack at ``BASE_154`` (git show). Skipped where git history is missing: the EKS test Job copies the
    files with a fresh one-commit ``git init`` (same as ``test_check_pack_versions._ci_ref``)."""
    path = f"services/runtime/workforce_seed/packs/{PACK_ID}.json"
    try:
        done = subprocess.run(["git", "show", f"{BASE_154}:{path}"], cwd=Path(__file__).resolve().parents[2],
                              capture_output=True, text=True, check=False)
    except OSError as exc:  # no git binary
        pytest.skip(f"cannot read the 1.5.4 pack: git is not available ({exc})")
    if done.returncode != 0:
        pytest.skip(f"cannot read the 1.5.4 pack: commit {BASE_154[:9]} is not in this checkout (no git history, e.g. the EKS test Job)")
    return json.loads(done.stdout)


OFF_GATE_CASES = [_case(f"g_blank_{i}", f"{t}", ("loi-trang-san-pham.png",), key=f"FADS-96{i:03d}",
                        summary="Web FPTShop ô RAM") for i, t in enumerate(BLANK_SENTENCES)]


def _hand_off(out: dict | None) -> str:
    """The hand-off as sent; ``team_comment`` (#3285, 1.7.5) is null on every conclusion but ``web_display_mismatch``,
    so a null one is the same hand-off as 1.5.4's."""
    out = json.loads(json.dumps(out))
    if isinstance(out, dict) and (out.get("inputs") or {}).get("team_comment", 0) is None:
        out["inputs"].pop("team_comment")
    return json.dumps(out, ensure_ascii=False, sort_keys=True)


def _comparable(r: dict) -> dict:
    d = _derived(r, "s03d_ticket_note")
    return {"check_id": r["check_id"], "status": r["status"],
            "s03e": r["steps"].get("s03e_reply_handoff"), "s03f": r["steps"].get("s03f_handoff"),
            "out_e": json.dumps(r["outputs"].get("s03e_reply_handoff"), ensure_ascii=False, sort_keys=True),
            "out_f": _hand_off(r["outputs"].get("s03f_handoff")),
            "s03d": {k: d[k] for k in ("ticket_note", "reply_result", "reply_cause", "reply_greeting", "evidence_ref")
                     if k in d}}


def test_off_is_the_conclusion_and_the_comment_of_1_5_4_on_every_case():
    """The shipped pack with the switch OFF against the pack of 1.5.4 (git show), same cases, character for character:
    check_id, run.status, the ticket note and the requester reply, the two hand-offs. The golden alone missed the gate."""
    old = _run([*CASES, *OFF_GATE_CASES], _pack_154())
    new = _run([*CASES, *OFF_GATE_CASES], _pack(False))      # same list, same order: the fake engine numbers its child runs
    assert set(old) == set(CASES_IDS := [c["id"] for c in [*CASES, *OFF_GATE_CASES]])
    for cid in CASES_IDS:
        assert _comparable(new[cid]) == _comparable(old[cid]), cid
    assert {old[c["id"]]["check_id"] for c in OFF_GATE_CASES} == {"need_input"}   # the class P1-1 was about
