"""#2275 (spec ams-w1-intake-skills T-2 data, T-4 block, T-6) — the shared intake block
``ams_ticket_intake`` in INC-15.1 1.9.0.

* T-4 / R-3 / AD-7 — the block file is generic (no use-case code in its steps; codes come in as
  params), and the finished ``wf_ams_inc_15_1`` carries exactly what the finisher's
  ``insert_blocks`` makes of it, right before ``s00c_requester_info`` (whose ``depends_on``
  gains ``ib_gate``).
* R-4 / AD-4 — MANUAL (no ``_handoff.parent_run_id``) vs AUTO, on the REAL guard evaluator
  (``specs.guard``: strict for a data step, tri-state for the approval barrier): AUTO runs only
  the ticket read, the completeness check and the gate; MANUAL adds detection + routing.
* R-5 / OQ-1 — mismatch ⇒ approval card naming the detected use case + keywords; on the fake
  engine a REJECT stops the run (succeeded, outcome rejected, no lookup, no hand-off) and an
  APPROVE runs the investigation.
* R-7 / R-9 / OQ-3 — early W1-02 hand-off only on MANUAL + Open + Monitor not AMS (real
  ``ams_ticket_fields_plan`` over the real W1 tables); its inputs ⊆ W1-02's declared inputs,
  ``item_key`` distinct from every other hand-off to W1-02 / W1-04.
* T-2 / R-2 / R-6 — ``ams_ticket_required_fields`` 1.6.0 (+ ``source``, + INC-15.1 rows; #2333: W1 ``ams_required_fields``)
  through ``ams_ticket_required_check`` + the new thin ``s00c`` gives the SAME answer as the
  replaced 1.8.1 ``s00c`` (frozen below) on its 13 cases; the 15.1 golden stays green.
* AD-2 — the W1 tables the block binds are declared by the W1 pack only.

Offline, no DB. The W1 tables are bound by name the way install binds them
(``skill_library._bind_step_tables`` → ``pack_tables.read_table``): :func:`install_view`.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.specs.expr_engine import evaluate
from services.runtime.specs.guard import eval_guard_strict, eval_guard_tristate
from services.runtime.triggers.targets import check_declared_inputs
from services.tests._w2_inc031_doubles import intake_model

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
W1_FILE, W2_FILE = "ams-w1-ticket-coordination.json", "ams-w2-order-payment-investigation.json"
BLOCK = PACKS / "authoring" / "blocks" / "ams_ticket_intake.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_inc_15_1.jsonl"
WF, USE_CASE = "wf_ams_inc_15_1", "INC-15.1"
TABLE = "ams_required_fields"  # #2333: renamed, owned by W1 (was W2 ams_ticket_required_fields)
if str(ROOT / "scripts") not in sys.path:  # _pack_from_template_blocks (the finisher's rule)
    sys.path.insert(0, str(ROOT / "scripts"))
IB = ["ib_run", "ib_get_issue", "ib_detect", "ib_route", "ib_route_lookup",
      "ib_use_case_check", "ib_use_case_approval", "ib_required_agent_comments", "ib_required", "ib_fields_plan",
      "ib_fields_handoff", "ib_gate"]
MANUAL_ONLY = {"ib_detect", "ib_route", "ib_route_lookup", "ib_use_case_check",
               "ib_use_case_approval", "ib_fields_plan", "ib_fields_handoff"}
W1_TABLES = {"ams_use_case_routes", "ams_use_case_keywords", "ams_use_case_fields",
             "ams_monitors", "ams_open_statuses", "ams_pl_placeholders"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _w1() -> dict:
    return _load(PACKS / W1_FILE)


def _w2() -> dict:
    return _load(PACKS / W2_FILE)


def _wf(pack: dict, wf_id: str = WF) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(pack: dict | None = None, wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack or _w2(), wf_id)["definition"]["steps"]}


def _table(pack: dict, name: str) -> dict:
    return next(t for t in pack["tables"] if t["name"] == name)


def _rows(value) -> list[dict]:
    return list(value["records"]) if isinstance(value, dict) else list(value)


def _derive(step: dict, row: dict) -> dict:
    """A ``column_derive`` step's derivations, evaluated in order on one row."""
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _skill(skill_id: str, rows: list[dict]) -> list[dict]:
    """A library definition through the loader's binder + the interpreter (no DB)."""
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.skills.contract_trial import bind_usage

    entry = next(e for p in PACKS.glob("library-*.json") for e in _load(p)["skills"]
                 if e["skill_id"] == skill_id)
    spec = bind_usage(entry, {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame(rows)}, extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["rows_derived"].to_dict("records")


def install_view(w2: dict | None = None) -> dict:
    """W2 with the W1 tables it binds by name, as install sees them (AD-2: read by name from
    the tenant's installed tables — W1 installs first); W2 itself declares none of them."""
    pack = copy.deepcopy(w2 or _w2())
    own = {t["name"] for t in pack["tables"]}
    pack["tables"] += [t for t in _w1()["tables"] if t["name"] not in own]
    return pack


# ── T-4: a generic block, inserted by the finisher's own rule ─────────────────────────────

def test_the_block_names_no_use_case_and_takes_it_as_params():
    block = _load(BLOCK)
    assert BLOCK.stem == "ams_ticket_intake" and [s["id"] for s in block["steps"]] == IB
    body = json.dumps(block["steps"], ensure_ascii=False)
    assert not re.search(r"(INC|SR)-\d|wf_ams_(inc|sr)_\d", body)   # codes are params only
    assert {"use_case", "workflow_id"} <= {p for p, s in block["params"].items() if s["required"]}
    assert block["exit_step"] == "ib_gate"
    assert set(block["requires_inputs"]) == {"issue_key", "project_key", "issue_type", "monitor"}
    for s in block["steps"]:
        if s["id"] in MANUAL_ONLY - {"ib_use_case_approval"}:
            assert s["guard"].startswith("ib_run.rows_derived.0.manual == 1"), s["id"]
        if s["id"] in {"ib_run", "ib_get_issue", "ib_required", "ib_gate"}:
            assert "guard" not in s, s["id"]                          # every run (AD-4)


def test_inc151_carries_the_block_right_before_s00c():
    import _pack_from_template_blocks as BLOCKS

    wf = _wf(_w2())
    assert wf["version"] == "1.11.8" and "ticket_content" in wf["data_classes"]  # #2332 fields_plan@1.1.0; #2333 required_check@1.1.0  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert ids[:4] == ["s00a_jira_get_issue", "s00m_monitor_email", "s00n_order_codes",
                       "s00b_ticket_facts"]                       # #2297: s00n before s00b
    assert ids[4:4 + len(IB)] == IB and ids[4 + len(IB)] == "s00c_requester_info"
    steps = _steps()
    assert steps["s00c_requester_info"]["depends_on"] == ["s00b_ticket_facts", "s00n_order_codes",
                                                          "ib_gate"]
    assert steps["s01a_get_order_history"]["depends_on"] == ["s00c_requester_info"]
    # the shipped steps ARE the finisher's output for the overlay entry (no hand edit)
    overlay = _load(PACKS / "authoring" / W2_FILE)["workflows"][WF]
    entries = overlay["include_blocks"]
    assert entries == [{"block": "ams_ticket_intake", "before": "s00c_requester_info",
                        "params": {"use_case": USE_CASE, "workflow_id": WF,
                                   "provided": {"order_code": "${order_code?}",
                                                "customer_phone": "${customer_phone?}"}}}]
    pack = _w2()
    host = _wf(pack)
    host["definition"]["steps"] = [s for s in host["definition"]["steps"]
                                   if not s["id"].startswith("ib_")]
    nxt = next(s for s in host["definition"]["steps"] if s["id"] == "s00c_requester_info")
    nxt["depends_on"] = ["s00b_ticket_facts", "s00n_order_codes"]
    BLOCKS.insert_blocks(pack, host, entries, "test")
    assert host["definition"]["steps"] == _wf(_w2())["definition"]["steps"]


# ── R-4 / AD-4: which steps a MANUAL / AUTO run takes (real guard evaluator) ──────────────

def _walk(parent: str | None, *, matched: int, plan: dict | None = None) -> dict[str, str]:
    """``{step: ran|skipped|card}`` over the block in definition order, as both engines walk
    it: a data step's guard through ``eval_guard_strict`` (unevaluable ⇒ raise), the
    approval barrier through ``eval_guard_tristate`` (skipped only when cleanly false)."""
    steps = _steps()
    vars_: dict = {"issue_key": "TADS-1", "_handoff": {"parent_run_id": parent} if parent else None}
    fake = {"ib_run": {"rows_derived": [_derive(steps["ib_run"], {"handoff_parent": parent})]},
            "ib_get_issue": {"summary": "x"},
            "ib_use_case_check": {"rows_derived": [{"matched": matched,
                                                    "mismatch": 1 - matched}]},
            "ib_fields_plan": {"rows_derived": [plan or {"applies": 0}]},
            "ib_required": {"rows_derived": [{"complete": 1, "missing_sentence": ""}]}}
    out = {}
    for sid in IB:
        step, guard = steps[sid], steps[sid].get("guard")
        if step["type"] == "approval":
            card = eval_guard_tristate(guard, vars_) is not False
            out[sid] = "card" if card else "skipped"
            vars_[sid] = {"status": "approved"} if card else {"skipped": True}
            continue
        if guard and not eval_guard_strict(guard, vars_, raise_with=RuntimeError):
            vars_[sid], out[sid] = {"skipped": True, "guard": guard}, "skipped"
            continue
        vars_[sid], out[sid] = fake.get(sid, {}), "ran"
    return out


def test_an_auto_run_only_reads_checks_and_gates():
    got = _walk("run_parent_1", matched=0, plan={"applies": 1, "status_open": True,
                                                 "monitor_in_ams": False})
    assert {s for s, v in got.items() if v == "ran"} == {"ib_run", "ib_get_issue", "ib_required_agent_comments", "ib_required",
                                                        "ib_gate"}
    assert all(got[s] == "skipped" for s in MANUAL_ONLY)   # no card even with mismatch data


def test_a_manual_run_detects_and_cards_only_a_mismatch():
    matched = _walk(None, matched=1)
    assert matched["ib_use_case_approval"] == "skipped"
    assert {s for s, v in matched.items() if v == "ran"} == set(IB) - {
        "ib_use_case_approval", "ib_fields_handoff"}             # plan says applies 0
    assert _walk(None, matched=0)["ib_use_case_approval"] == "card"


def _plan(status: str, ticket_monitor: str) -> dict:
    w1 = _w1()
    row = {"key": "TADS-1", "project_key": "TADS", "use_case": USE_CASE, "route": WF,
           "ticket_monitor": ticket_monitor, "ticket_pl": "", "ticket_assignee": "",
           "status": status,
           **{k: _table(w1, n)["rows"] for k, n in (
               ("fields_cfg", "ams_use_case_fields"), ("ams_team", "ams_monitors"),
               ("open_cfg", "ams_open_statuses"), ("pl_hold_cfg", "ams_pl_placeholders"))}}
    return _skill("ams_ticket_fields_plan", [row])[0]


@pytest.mark.parametrize(("parent", "status", "monitor", "hands"), [
    (None, "0. OPEN", "", True),                 # new ticket, no Monitor
    (None, "0. OPEN", "ngoai.ams01", True),      # Monitor outside AMS ⇒ AMS picks one
    (None, "0. OPEN", "AMS", False),             # Monitor already AMS ⇒ nothing to do (R-9)
    (None, "1. Confirm", "", False),             # past Confirm ⇒ not Open (R-9)
    ("run_parent_1", "0. OPEN", "", False),      # W1-01 hand-off: W1-01 did it already (R-4)
])
def test_the_early_fields_hand_off_only_for_an_open_ticket_without_an_ams_monitor(
        parent, status, monitor, hands):
    ams = _table(_w1(), "ams_monitors")["rows"][0]["username"]
    plan = _plan(status, ams if monitor == "AMS" else monitor)
    assert plan["applies"] == 1                  # INC-15.1 has a route (#2332: not its fields row)
    assert (_walk(parent, matched=1, plan=plan)["ib_fields_handoff"] == "ran") is hands


# ── R-5: the card names what was detected ────────────────────────────────────────────────

@pytest.mark.parametrize(("use_case", "route", "rules", "code", "mismatch", "says"), [
    (USE_CASE, WF, [], "", 0, None),
    ("INC-15.2", "wf_ams_inc_15_2",
     [{"use_case": "INC-15.2", "all_of": ["(?i)điểm\\ bị\\ book"]},
      {"use_case": "INC-15.1", "all_of": ["(?i)Fsell"]}], "", 1,
     ["INC-15.2 (từ khoá: điểm bị book)", "wf_ams_inc_15_2", "khác INC-15.1", "Từ chối = dừng"]),
    ("SR-10.1", "", [], "SR-10.1", 1, ["SR-10.1 (mã ghi trên ticket)", "chưa có quy trình"]),
    ("", "", [], "", 1, ["Chưa nhận diện được", "không có từ khoá", "INC-15.1"]),
])
def test_the_use_case_check_and_its_card_text(use_case, route, rules, code, mismatch, says):
    step = _steps()["ib_use_case_check"]
    got = _derive(step, {"expected_use_case": USE_CASE, "expected_workflow": WF,
                         "use_case": use_case, "use_case_code": code, "route": route,
                         "kw_hit_rules": rules, "needs_confirmation": 0,
                         "route_reason": "" if use_case else
                         "không ghi mã use case và không có từ khoá nào chỉ ra quy trình"})
    assert (got["matched"], got["mismatch"]) == (1 - mismatch, mismatch)
    assert (got["card_text"] == "") is (not mismatch)
    assert got["confirmed"] is (not mismatch)    # review F-5: only a matched run confirms
    # #2287 (E2E TADS-67248): the value reaches W1-02 through the ADR-0093 type check
    w1_02 = _wf(_w1(), "wf_ams_w1_02")["definition"]
    check_declared_inputs(w1_02, {"issue_key": "TADS-1", "project_key": "TADS",
                                  "issue_type": "Incident", "confirmed": got["confirmed"]})
    for text in says or []:
        assert text in got["card_text"], (text, got["card_text"])
    approval = _steps()["ib_use_case_approval"]
    assert approval["approver_role"] == "ams.approver"
    assert approval["payload"]["summary"] == "${ib_use_case_check.rows_derived.0.card_text}"
    assert "on_reject_steps" not in approval     # reject ⇒ the run stops (engine break)


# ── R-7 / OQ-3: the hand-off contract ────────────────────────────────────────────────────

def test_the_hand_off_passes_only_w1_02_inputs_with_its_own_item_key():
    hand = _steps()["ib_fields_handoff"]["params"]
    declared = {i["name"] for i in _wf(_w1(), "wf_ams_w1_02")["definition"]["inputs"]}
    assert set(hand["handoff_inputs"]) <= declared, set(hand["handoff_inputs"]) - declared
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["allowed_targets"] == ["wf_ams_w1_02"]
    assert hand["handoff_inputs"]["monitor"] == "${monitor}"        # the run's chosen Monitor
    assert hand["handoff_inputs"]["fields_only"] is True
    # review F-3: the SAME single-card key + business keys as W1-01 s07e ⇒ one W1-02 card per
    # ticket; still distinct from 15.1's own ":conclusion" hand (run_spawns per item_key)
    s07e = next(s for s in _w1()["workflows"][0]["definition"]["steps"]
                if s["id"] == "s07e_fields_handoff")["params"]
    assert hand["item_key"] == "${issue_key}" and ".updated" in hand["item_version"]
    # #3166 R-14: monitor_confirm is a W1-01-only lane key (fields plan 1.6.0); the block pins 1.1.0
    assert hand["single_card"] is True and hand["business_keys"] == [
        k for k in s07e["business_keys"] if k != "monitor_confirm"]
    # #2456: chat_decided (#2380) = AMS approved W1-01's OWN chat card (s06_chat_confirm /
    # s06m_chat_confirm_monitor → s07g_chat_decided); the block has no such card (only
    # ib_use_case_approval on a mismatch), so it never sends it — every other key is shared
    # #2515: pl_classify_only = W1-01's route column (ams_use_case_routes.concludes) and is
    # W1-01-only. The block lives in the use-case packs (W2/W3, out of #2515's scope):
    # ib_fields_plan.pl is '' for INC-15.1 (monitor_only) but, for INC-12.1 / INC-12.3, the
    # ticket's existing PL — that hand-off still assigns the PL team + «1. Confirm» as on ci
    # until the block passes the flag too (follow-up reported with #2515)
    # #2841 (d1f31ef4d): ack_comment is W1-01-only too (only TADS · SR-05.1 fills it; the block's
    # use cases have none), so the block does not pass it
    w1_only = {"chat_decided", "pl_classify_only", "ack_comment",
               "monitor_confirm"}  # #3166 R-14: W1-01 fields plan 1.6.0 only; the block pins 1.1.0
    assert set(s07e["handoff_inputs"]) - w1_only == set(hand["handoff_inputs"])
    assert w1_only <= set(s07e["handoff_inputs"])
    conclusion = next(s for s in _wf(_w2(), WF)["definition"]["steps"]
                      if s["id"] == "s04e_handoff")["params"]["item_key"]
    assert conclusion != hand["item_key"]


# ── AD-2: the W1 tables stay in W1 ───────────────────────────────────────────────────────

def test_every_table_the_block_binds_is_declared_once():
    from services.runtime.workforce_seed.data_flow import table_refs

    block = _load(BLOCK)
    refs = set(table_refs(block["steps"]))
    w1 = {t["name"] for t in _w1()["tables"]}
    w2 = {t["name"] for t in _w2()["tables"]}
    assert refs == W1_TABLES | {TABLE} == set(block["external_tables"])
    # #2333: the required-data table is W1's too (a name belongs to one pack; W1 installs first)
    assert W1_TABLES | {TABLE} <= w1 and not (W1_TABLES | {TABLE}) & w2  # bound by name only
    assert "ams_ticket_required_fields" not in w1 | w2   # the old W2 name is declared nowhere


# ── T-2 / R-2 / R-6: the table rows replace s00c's regexes, same answer ──────────────────

#: ``s00c_requester_info`` of INC-15.1 1.8.1, frozen (the step this change replaced).
S00C_181 = [
    ("ticket_text", "join_text([col['description']] + [map_value('body', c, '') for c in "
                    "(col['comments'] or []) if c], '\\n')"),
    ("has_order", "1 if cell_text(col['order_code']) != '' else 0"),
    ("has_phone", "1 if cell_text(col['customer_phone']) != '' or regex_match(cell_text("
                  "col['ticket_text']), '(?<!\\\\d)(0|\\\\+?84)[ .\\\\-]?[35789](?:[ .\\\\-]?"
                  "\\\\d){8}(?!\\\\d)') else 0"),
    ("has_points", "1 if regex_match(cell_text(col['ticket_text']), '(?i)(?<![\\\\d.,])\\\\d"
                   "[\\\\d.,]*[ \\\\t]*điểm|điểm(?:[ \\\\t]+cần[ \\\\t]+hoàn)?[ \\\\t*|]*[:=\\\\-]?"
                   "[ \\\\t*|]*\\\\d') else 0"),
    ("has_image", "1 if any([regex_match(cell_text(map_value('mime_type', a, '')), "
                  "'(?i)^image/') or regex_match(cell_text(map_value('filename', a, '')), "
                  "'(?i)\\\\.(png|jpe?g|gif|webp|heic|bmp)$') for a in (col['attachments'] or "
                  "[]) if a]) else 0"),
    ("requester_ok", "1 if col['has_order'] == 1 and col['has_phone'] == 1 and "
                     "col['has_points'] == 1 and col['has_image'] == 1 else 0"),
    ("missing_list", "[x for x in ['mã đơn hàng' if col['has_order'] == 0 else '', "
                     "'SĐT khách hàng' if col['has_phone'] == 0 else '', 'điểm cần hoàn' if "
                     "col['has_points'] == 0 else '', 'ảnh đính kèm' if col['has_image'] == 0 "
                     "else ''] if x != '']"),
    ("missing_text", "join_text(col['missing_list'], ', ')"),
    ("requester_sentence", "('Requester chưa cung cấp đủ thông tin trên ticket, còn thiếu: ' + "
                           "col['missing_text'] + '.') if col['requester_ok'] == 0 else ''"),
]


def _old_s00c(case: dict, order: str) -> dict:
    col = {"order_code": order, "customer_phone": None, "description": None, "comments": None,
           "attachments": None, **case}
    for name, expr in S00C_181:
        col[name] = evaluate(expr, {"col": col})
    return col


def _new_s00c(case: dict, order: str) -> dict:
    """ib_required (library skill on the shipped table) → ib_gate → the new s00c."""
    steps = _steps()
    checked = _skill("ams_ticket_required_check", [{
        "agent_comment_times": [], "use_case": USE_CASE, "required": _table(_w1(), TABLE)["rows"], "summary": "",
        "description": case.get("description"), "comments": case.get("comments"),
        "attachments": case.get("attachments"),
        "provided": {"order_code": case.get("order_code", order),
                     "customer_phone": case.get("customer_phone")}}])[0]
    gate = _derive(steps["ib_gate"], {k: checked[k] for k in (
        "complete", "missing_list", "missing_text", "missing_sentence")})
    # #2297: s00c also reads how many order codes s00n found (typed or on the ticket); these
    # 13 cases carry a code only as the typed one, so that is the count
    typed = case.get("order_code", order)
    return _derive(steps["s00c_requester_info"], {
        **{k: gate[k] for k in ("missing_list", "missing_text", "missing_sentence")},
        "n_codes": 1 if typed else 0})


def test_the_inc151_rows_answer_exactly_like_the_replaced_s00c():
    from services.tests.test_library_ams_intake import ORDER, S00C_CASES

    assert len(S00C_CASES) == 13
    outcomes = set()
    for case in S00C_CASES:
        old, new = _old_s00c(case, ORDER), _new_s00c(case, ORDER)
        for key in ("requester_ok", "missing_list", "missing_text", "requester_sentence"):
            assert new[key] == old[key], (key, case, new[key], old[key])
        outcomes.add(old["requester_ok"])
    assert outcomes == {0, 1}                    # the fixtures are not vacuous


def test_the_table_carries_source_and_the_inc151_rows():
    table = _table(_w1(), TABLE)
    # #2333: 1.7.0 — + column ask (W1-01 s03b_ask_reasons; the skill does not read it)
    assert table["version"] == "1.37.0" and "#2275" in table["description"]  # #2977 resync: ams_required_fields 1.28.0 (f81e50761 #2025; #2922 ask_alt); #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user; #2465: W1-01 1.63.0 (SR-04.2 confirm); #2377: 1.1.0 = + 2 rows SR-24.01  # #2333: = W2 1.7.0
    assert [c["name"] for c in table["columns"]] == ["use_case", "field", "label", "pattern",
                                                     "source", "ask", "tier"]  # #2086: tier = '' (labelled rule) | 'fallback'
    mine = [r for r in table["rows"] if r["use_case"] == USE_CASE]
    assert [(r["field"], r["label"], r["source"]) for r in mine] == [
        ("order_code", "mã đơn hàng", "text"), ("customer_phone", "SĐT khách hàng", "text"),
        ("points", "điểm cần hoàn", "text"), ("image", "ảnh đính kèm", "image_attachment")]
    # #2333: the image rows of other use cases (INC-03.x, INC-07.1 …) use the same source; the
    # «ảnh/clip» rows of INC-08.1 / 11.1 / 21.1 use media_attachment (skill 1.1.0, D-B)
    # #2613: + template_attachment (the «xuất data» template file or image, check 1.3.0)
    assert all(r["source"] in ("text", "image_attachment", "media_attachment", "template_attachment")
               for r in table["rows"])
    for r in mine:
        assert r["pattern"] == r["pattern"].lower() and not re.search(r"[^\x00-\x7f]",
                                                                      r["pattern"])  # folded


# ── the fake engine: the golden + the three new paths end to end ─────────────────────────

def _golden_run(tmp_path: Path, golden: Path) -> tuple[int, dict, object]:
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    return run_golden(golden, tmp_path / "out", compile_workflows(install_view(), "long_chau"),
                      tenant="long_chau", model=intake_model)


def test_the_inc151_golden_stays_green_with_the_block(tmp_path):
    code, scores, _ = _golden_run(tmp_path, GOLDEN)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0


def _case(case_id: str, *, description: str, status: str, approvals: list, decisions: dict,
          summary: str = "Ticket mẫu TADS-9203") -> dict:
    lines = GOLDEN.read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == "a_not_cancelled")
    ticket = case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
    ticket.update(description=description, status=status, summary=summary)
    case.update(id=case_id, approvals=approvals)
    case["expect"] = {"decisions": decisions, "evidence": [
        {"conclusion": "outputs.ib_use_case_check.rows_derived", "tools": ["jira.jira_get_issue"]}]}
    return case


def _write_golden(tmp_path: Path, cases: list[dict]) -> Path:
    config = json.loads(GOLDEN.read_text("utf-8").splitlines()[0])
    config["golden_config"]["users"] = {"requester": "finance.lead", "approver": "ams.approver"}
    path = tmp_path / "intake.jsonl"
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [config, *cases]) + "\n",
                    encoding="utf-8")
    return path


COMPLETE = "Đơn huỷ chưa hoàn điểm (mẫu). SĐT khách 0901 234 567, cần hoàn 50 điểm."
BOOKED = "Đơn huỷ nhưng điểm bị book chưa trả (mẫu). SĐT khách 0901 234 567, cần hoàn 50 điểm."


def test_the_three_intake_paths_on_the_fake_engine(tmp_path):
    cases = [
        _case("open_ticket_hands_w1_02_early", description=COMPLETE, status="0. OPEN",
              approvals=[], decisions={
                  "run.status": "succeeded",
                  "steps.ib_use_case_approval.status": "skipped",
                  "steps.ib_fields_handoff.status": "succeeded",
                  "outputs.ib_fields_handoff.target_workflow": "wf_ams_w1_02",
                  "outputs.s04f_handoff.target_workflow": "wf_ams_w1_04",   # #2297: comment-only
                  "outputs.s04a_detect.decisions.0.check_id": "order_not_cancelled"}),
        _case("mismatch_rejected_stops", description=BOOKED, status="0. OPEN",
              approvals=[{"as_user": "approver", "decision": "rejected",
                          "step_id": "ib_use_case_approval"}], decisions={
                  "run.status": "succeeded", "run.outcome": "rejected",
                  "outputs.ib_use_case_check.rows_derived.0.use_case": "INC-15.2",
                  "outputs.ib_fields_handoff.target_workflow": {"$present": False},
                  "outputs.s04e_handoff.target_workflow": {"$present": False},
                  "calls.lc-rsa-order-read.getOrderHistory": 0, "writes": 0}),
        _case("mismatch_approved_continues", description=BOOKED, status="1. Confirm",
              approvals=[{"as_user": "approver", "decision": "approved",
                          "step_id": "ib_use_case_approval"}], decisions={
                  "run.status": "succeeded",
                  "steps.ib_fields_handoff.status": "skipped",
                  "calls.lc-rsa-order-read.getOrderHistory": 1,
                  "outputs.s04f_handoff.target_workflow": "wf_ams_w1_04"}),    # #2297
    ]
    code, scores, engine = _golden_run(tmp_path, _write_golden(tmp_path, cases))
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    runs = {r["run_id"]: r for r in engine.runs.values()}
    card = [a for r in runs.values() for a in r["approvals"]]
    assert [a["step_id"] for a in card] == ["ib_use_case_approval"] * 2
    summary = next(r for r in runs.values() if r["approvals"])
    text = summary["outputs"]["ib_use_case_check"]["rows_derived"]
    assert "điểm bị book" in _rows(text)[0]["card_text"]


def test_red_when_the_block_no_longer_gates_s00c(tmp_path):
    """Revert check: s00c reading nothing from the block ⇒ every case concludes missing info."""
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = install_view()
    _steps_of = {s["id"]: s for s in _wf(pack)["definition"]["steps"]}
    _steps_of["s00c_requester_info"]["inputs"]["rows"][0]["missing_list"] = ["x"]  # #2297: s00c reads the list
    code, scores, _ = run_golden(GOLDEN, tmp_path / "out", compile_workflows(pack, "long_chau"),
                                 tenant="long_chau", model=intake_model)
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert code == 1 and "d_cancelled_not_refunded_no_serial" in red
