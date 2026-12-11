"""#2924 (specs ams-sr-05-1-go-live R-21, ams-sr-09-1 R-15, ams-sr-18-1 R-14) — SR-05.1, SR-09.1 and
SR-18.1 are Support Requests on the AMS sheet, yet an Incident ticket stayed an Incident after the
run: each use case handed WF-W1-02 only the ticket's current ``issue_type``.

Pinned here (red when the change is removed), on the SHIPPED packs:
  * every hand-off of the three workflows to WF-W1-02 carries ``issue_type_to`` from its own
    ticket_text step, whose column is the constant 'Support Request' (the SR-22.1 / INC-21.1 shape);
  * none of them carries ``monitor_only`` (W1-02 blanks ``type_to`` on a «Monitor only» pass) and
    ``issue_type_to`` stays out of ``business_keys`` (a constant: a rerun on an already concluded
    ticket must not mint a second W1-02 hand);
  * W1-02, fed what each hand-off resolves, writes ``issuetype = Support Request`` for an Incident
    and writes no ``issuetype`` for a ticket that already is a Support Request;
  * the hand-written source (fragment / overlay) and the finished pack agree.
Offline: the real ``_resolve_value`` / ``expr_engine.evaluate`` and W1-02's own ``s02e_transform``."""
from __future__ import annotations

import json
import re

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.tests._ams_need_info_w102 import resolve_handoff, w102
from services.tests._golden_fake_engine import PACKS

SR = "Support Request"
W5, W6 = "ams-w5-customer-vaccination-data", "ams-w6-access-config-admin"
#: (pack stem, workflow, version, {W1-02 hand-off step: its ticket_text step})
CASES = [
    (W6, "wf_ams_sr_05_1", "1.11.2", {"s08b_handoff": "s07d_ticket_text"}),  # 1.10.1: #2928
    # 3.0.0: #2954 (khuôn SR-06.1) — one W1-02 hand-off; the 2.4 question goes to W1-04
    (W6, "wf_ams_sr_09_1", "3.2.0", {"s06_handoff": "s05d_ticket_text"}),
    (W5, "wf_ams_sr_18_1", "2.10.0", {"s02e_handoff": "s02d_ticket_text"}),
]
HANDS = [(stem, wf, hand, text) for stem, wf, _, hands in CASES for hand, text in hands.items()]
_REF = re.compile(r"\$\{([A-Za-z0-9_]+)((?:\.[A-Za-z0-9_]+)*)\??\}")
_BOOL = {"reply_only", "reply_to_testing", "skip_narrative", "pl_classify_only"}
_LIST = {"evidence_files", "labels"}


def _load(path: str) -> dict:
    return json.loads((PACKS / path).read_text("utf-8"))


def _wf(stem: str, wf_id: str) -> dict:
    return next(w for w in _load(f"{stem}.json")["workflows"] if w["id"] == wf_id)


def _steps(stem: str, wf_id: str) -> dict:
    return {s["id"]: s for s in _wf(stem, wf_id)["definition"]["steps"]}


def _blackboard(handoff_inputs: dict, text_step: str, row: dict, issue_type: str) -> dict:
    """A run blackboard holding every value the hand-off refers to (the ticket_text row given)."""
    bb: dict = {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": issue_type,
                text_step: {"rows_derived": [row]}}
    for ref in handoff_inputs.values():
        for head, tail in _REF.findall(str(ref)):
            if head in bb:
                continue
            node = bb.setdefault(head, {})
            parts = [p for p in tail.split(".") if p]
            if parts[:2] == ["rows_derived", "0"]:
                node.setdefault("rows_derived", [{}])
                parts = parts[2:]
                node = node["rows_derived"][0]
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            if parts:
                node[parts[-1]] = issue_type if parts[-1] == "issuetype" else "VADS-1" if parts[-1] == "key" \
                    else "VADS" if parts[-1] == "project" else "31184"
    return bb


def _row(handoff_inputs: dict, text_step: str, derivations: list, reply_only: bool) -> dict:
    """The ticket_text row: the real issue_type_to column, plausible values for the rest."""
    keys = {m.split(".")[-1] for v in handoff_inputs.values()
            for m in re.findall(r"\$\{" + text_step + r"\.rows_derived\.0\.([A-Za-z0-9_]+)", str(v))}
    row = {k: (reply_only if k in _BOOL else [] if k in _LIST else "x") for k in keys}
    row["pl"] = "" if reply_only else "Vaccine"
    issue_type_to = next(d["expr"] for d in derivations if d["as"] == "issue_type_to")
    row["issue_type_to"] = evaluate(issue_type_to, {"col": {}})
    return row


@pytest.mark.parametrize(("stem", "wf", "hand", "text"), HANDS)
def test_every_hand_to_w1_02_carries_support_request(stem, wf, hand, text):
    st = _steps(stem, wf)
    params = st[hand]["params"]
    assert params["target_workflow"] == "wf_ams_w1_02"
    inputs = params["handoff_inputs"]
    assert inputs["issue_type_to"] == "${%s.rows_derived.0.issue_type_to}" % text
    assert "monitor_only" not in inputs
    assert "issue_type_to" not in params.get("business_keys", [])
    derived = [d["expr"] for d in st[text]["params"]["derivations"] if d["as"] == "issue_type_to"]
    assert derived == ["'Support Request'"]


def test_no_other_hand_to_w1_02_is_left_without_the_type():
    for stem, wf, _, hands in CASES:
        to_w102 = {s["id"] for s in _wf(stem, wf)["definition"]["steps"]
                   if s.get("params", {}).get("target_workflow") == "wf_ams_w1_02"}
        assert to_w102 == set(hands), (wf, to_w102)


@pytest.mark.parametrize("reply_only", [False, True])
@pytest.mark.parametrize(("stem", "wf", "hand", "text"), HANDS)
def test_w1_02_turns_an_incident_into_a_support_request(stem, wf, hand, text, reply_only):
    st = _steps(stem, wf)
    inputs = st[hand]["params"]["handoff_inputs"]
    row = _row(inputs, text, st[text]["params"]["derivations"], reply_only)
    handed = resolve_handoff(inputs, _blackboard(inputs, text, row, "Incident"))
    assert handed["issue_type_to"] == SR and handed["issue_type"] == "Incident"
    got = w102({**handed, "_handoff_parent": "run_x"}, ticket_monitor="31184")["s02e"]
    assert got["type_to"] == SR
    assert got["fields"]["issuetype"] == {"name": SR}


@pytest.mark.parametrize(("stem", "wf", "hand", "text"), HANDS)
def test_w1_02_leaves_a_support_request_as_it_is(stem, wf, hand, text):
    st = _steps(stem, wf)
    inputs = st[hand]["params"]["handoff_inputs"]
    row = _row(inputs, text, st[text]["params"]["derivations"], False)
    handed = resolve_handoff(inputs, _blackboard(inputs, text, row, SR))
    got = w102({**handed, "_handoff_parent": "run_x"}, ticket_monitor="31184")["s02e"]
    assert got["type_to"] == "" and "issuetype" not in got["fields"]


@pytest.mark.parametrize(("stem", "wf", "version", "hands"), CASES)
def test_source_and_finished_pack_agree(stem, wf, version, hands):
    shipped = _wf(stem, wf)
    assert shipped["version"] == version
    if wf == "wf_ams_sr_05_1":
        source = _load(f"authoring/{stem}.json")["workflows"][wf]
        assert source["version"] == version
        for sid in ("s07d_ticket_text", "s08b_handoff"):
            own = {s["id"]: s for s in shipped["definition"]["steps"]}[sid]
            assert {k: own["params"].get(k) for k in source["steps"][sid]["params"]} == \
                source["steps"][sid]["params"]
    else:
        import copy
        import sys

        frag = _load(f"authoring/fragments/{wf}.json")
        source = copy.deepcopy(frag["workflow"])
        assert source["version"] == version
        if frag.get("include_blocks"):  # #2954: the shipped steps carry the block's ib_* steps too (the finisher's insert)
            sys.path.insert(0, str(PACKS.parents[3] / "scripts"))
            from _pack_from_template_blocks import insert_blocks

            insert_blocks(_load(f"{stem}.json"), source, frag["include_blocks"], wf)
        assert source["definition"]["steps"] == shipped["definition"]["steps"]
    for path in (f"{stem}.json", f"authoring/{stem}.json"):
        doc = _load(path)
        comments = doc.get("_comment") or doc.get("pack", {}).get("_comment") or []
        if wf != "wf_ams_sr_18_1" or path == f"{stem}.json":
            assert any(c.startswith("#2924") and wf in c for c in comments), (path, wf)
