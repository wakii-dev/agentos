"""#3354 review fixes (ROOT: a test that goes red when each behaviour change is removed), W1-01 side.

1. the W1 row flag ``required_in_use_case`` for FADS·SR-23.1 and VADS·SR-02.1-VAC: W1-01 neither blocks nor asks, the use case asks;
2. ``order_code?`` in ``s07c_order_action`` / ``s07c_exam_action``: the hand-off resolves when W1-01 holds no order code;
3. guard: a ticket WITHOUT an order code on the other routes of those two steps (SR-23.3, INC-11.1 via the vaccine chain) stays blocked and
   never reaches ``s07c_*``.
Offline on the golden fake engine, no DB."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from services.tests._golden_fake_tenants import run_golden_by_tenant
from services.tests.test_ams_3354_sr021_vac import GOLDEN_DIR, ROOT, W1, _load
from services.tests.test_ams_w1_access_confirmation import _model

WF = "wf_ams_w1_01"
ROWS = {("FADS", "SR-23.1"), ("VADS", "SR-02.1-VAC")}
FLAG_CASES = {"fptshop": ["sr231_comment_so_ask_once", "sr231_two_so_asks_for_one"],
              "long_chau": ["sr021v_description_missing_ask_once"]}
HAND_CASES = {"fptshop": ["sr231_comment_so_dispatch_only_dedicated"], "long_chau": ["sr021v_dispatch_so_row", "sr021v_old_template_dispatch"]}
GUARD_CASES = {"fptshop": ["sr233_ask_once", "sr233_conflicting_orders"], "long_chau": ["vaccine_asks_once", "vaccine_asks_only_missing_exam"]}
OPTIONAL = "values.order_code?}"


def w1_fails(pack, cases):
    """Ids of the W1-01 golden cases that fail strictly on ``pack``; a run the runner aborts (a step failed to resolve) counts as all red."""
    header, *lines = (GOLDEN_DIR / f"{WF}.jsonl").read_text("utf-8").splitlines()
    config = json.loads(header)
    config["golden_config"]["workflow_id"] = WF
    ids = {i for group in cases.values() for i in group}
    picked = [ln for ln in lines if json.loads(ln)["id"] in ids]
    assert len(picked) == len(ids), ids
    with TemporaryDirectory(dir=ROOT) as tmp:
        try:
            res = run_golden_by_tenant([json.dumps(config), *picked], Path(tmp), pack, model=_model)
        except AssertionError:
            return set(ids)
    # `calls.jira.jira_get_issue` is the one count the offline engine already misses on HEAD (the W1-01 goldens are red there for it):
    # it says nothing about the hand-off or the ask, so it is not what these tests look at
    return {c["id"] for _t, (_rc, scores, _e) in res.items() for c in scores["cases"]
            if [f for f in c["failed_fields"] if f["path"] != "calls.jira.jira_get_issue"]}


def _table_row(pack, project, use_case):
    table = next(t for t in pack["tables"] if t["name"] == "ams_use_case_fields")
    return next(r for r in table["rows"] if (r["project"], r["use_case"]) == (project, use_case))


def test_the_two_rows_carry_the_flag_and_w1_01_does_not_ask_or_block_for_them():
    pack = _load(W1)
    assert all(_table_row(pack, *k)["required_in_use_case"] is True for k in ROWS)
    assert w1_fails(pack, FLAG_CASES) == set()  # golden: blocked 0, no comment, no approval from W1-01
    flat = json.loads(json.dumps(pack))
    for k in ROWS:
        _table_row(flat, *k)["required_in_use_case"] = False
    assert w1_fails(flat, FLAG_CASES) == {i for ids in FLAG_CASES.values() for i in ids}  # reverting the flag: W1-01 asks/blocks again


def test_the_hand_off_resolves_without_an_order_code_only_because_the_reference_is_optional():
    pack = _load(W1)
    steps = {s["id"]: s for s in next(w for w in pack["workflows"] if w["id"] == WF)["definition"]["steps"]}
    for sid in ("s07c_order_action", "s07c_exam_action"):
        assert steps[sid]["params"]["handoff_inputs"]["order_code"].endswith(OPTIONAL)
    assert w1_fails(pack, HAND_CASES) == set()  # dispatch succeeds, order_code observed None, target workflow reached
    old = json.loads(json.dumps(pack))
    for w in old["workflows"]:
        if w["id"] == WF:
            raw = json.dumps(w["definition"], ensure_ascii=False)
            assert raw.count(OPTIONAL) == 2
            w["definition"] = json.loads(raw.replace(OPTIONAL, "values.order_code}"))
    assert w1_fails(old, HAND_CASES) == {i for ids in HAND_CASES.values() for i in ids}  # reverting `?`: the hand-off fails to resolve


def test_a_ticket_without_an_order_code_on_the_other_routes_stays_blocked_and_never_reaches_s07c():
    lines = (GOLDEN_DIR / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]
    cases = {json.loads(ln)["id"]: json.loads(ln)["expect"]["decisions"] for ln in lines}
    for ids in GUARD_CASES.values():
        for cid in ids:
            d = cases[cid]
            assert d["outputs.s03_evaluator.verdict.blocked"] == 1 and d["calls.jira-write.jira_add_comment"] == 1, cid
            assert all(v == "skipped" for k, v in d.items() if k.startswith("steps.s07c_") and k.endswith(".status")), cid
    # the real run agrees on the shipped pack for SR-23.3 (the vaccine-chain cases are already red offline on HEAD for the model-read
    # «missing_text», so for INC-11.1 the guard is the golden pin above)
    assert w1_fails(_load(W1), {"fptshop": GUARD_CASES["fptshop"]}) == set()
