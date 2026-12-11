"""#2393 — W1-02: a hand-off that names nobody keeps the ticket status (spec ams-inc-21-1 D-L2 Rev 2).

Root (FADS-52176 / FADS-52178, W1-02 run_ad3261cf996a4d45 / run_15c83940ac2640e4): a use case whose
conclusion row has no PL, no team, no assignee and no label (INC-21.1 x5, INC-13.1 missing_fields,
INC-06.1 x2, SR-24.01 x3 in ``ams_w2_conclusions``) hands W1-02 a run with ``conclusion_run`` False,
which fell into the old lane and moved the ticket to «1. Confirm».

Fix at the generic tier: ``s00_run_inputs.uc_unassigned`` (handoff AND not monitor/fields/assign-only
AND no real PL, team, assignee, labels); ``confirmed_run`` = old AND not uc_unassigned. Label-only
conclusions (INC-13.1 label_payment, INC-04.x label_omni_ict) keep the old behaviour.

Offline, no DB: the pack's own expressions through ``specs.expr_engine`` and refs through
``executor._resolve_value``; callers and conclusion rows are ENUMERATED FROM THE PACKS. Red when
the pack change is reverted: every test below that asserts ``uc_unassigned`` / the note.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import _derive, _resolve, _steps, _tables

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1_PACKS = ("ams-w1-ticket-coordination", "ams-w2-order-payment-investigation",
            "ams-w3-finance-reconciliation", "ams-w4-channel-integration-check")
IDENTITY = {"pl": "PL1.2", "assignee_team": "ict", "assignee": "u12345", "labels": ["Data_Bravo"]}
MODES = ("monitor_only", "fields_only", "assign_only", "transition_only")
# off the conclusion lane (Monitor outside AMS / none); on the lane: test_ams_2477 (#2477)
NOTE = "Kết luận này chưa giao PL/đội nên giữ nguyên trạng thái ticket"


def _callers() -> list[tuple[str, str, dict]]:
    out = []
    for name in W1_PACKS:
        pack = json.loads((PACKS / f"{name}.json").read_text("utf-8"))
        for wf in pack["workflows"]:
            for s in wf["definition"].get("steps", []):
                p = s.get("params") or {}
                if (s.get("skill_ref") or {}).get("skill_id") == "workflow_handoff" \
                        and p.get("target_workflow") == "wf_ams_w1_02":
                    out.append((wf["id"], s["id"], p["handoff_inputs"]))
    return out


CALLERS = _callers()
IDS = [f"{w}.{s}" for w, s, _ in CALLERS]


def _set(vars_: dict, path: str, value) -> None:
    cur = vars_
    parts = path.split(".")
    for i, seg in enumerate(parts):
        last = i == len(parts) - 1
        nxt = [] if (not last and parts[i + 1].isdigit()) else {}
        if seg.isdigit():
            idx = int(seg)
            while len(cur) <= idx:
                cur.append(None)
            if last:
                cur[idx] = value
            else:
                cur[idx] = cur[idx] if cur[idx] is not None else nxt
                cur = cur[idx]
        elif last:
            cur[seg] = value
        else:
            cur = cur.setdefault(seg, nxt)


def _refs(template) -> list[str]:
    return [t for t in re.findall(r"[A-Za-z_][\w]*(?:\.\w+)*", re.sub(r"'[^']*'", "", str(template)))
            if t not in ("or", "and", "not")] if "${" in str(template) else []


def _s00(inputs: dict, parent: bool = True) -> dict:
    steps = _steps()
    base = {"issue_key": "FADS-1", "table": _tables(), **inputs}
    if parent:
        base["_handoff"] = {"parent_run_id": "run_p"}
    step = steps["s00_run_inputs"]
    return _derive(step, _resolve(step["inputs"]["rows"][0], base))


def _caller_run(handoff_inputs: dict, filled: set[str]) -> dict:
    """The W1-02 run inputs a caller would hand over, with only the ``filled`` identity keys carrying a
    value (every reference of those keys set to a sentinel; all else unset)."""
    blackboard: dict = {}
    for key, tmpl in handoff_inputs.items():
        if key in IDENTITY and key in filled:
            for ref in _refs(tmpl):
                _set(blackboard, ref, IDENTITY[key])
    from services.runtime.executor import _resolve_value

    inputs = {k: _resolve_value(v, blackboard) for k, v in handoff_inputs.items()}
    return _s00({k: v for k, v in inputs.items() if v is not None})


def test_callers_are_enumerated_from_the_packs():
    assert len(CALLERS) >= 40
    assert {w for w, _, _ in CALLERS} >= {"wf_ams_w1_01", "wf_ams_inc_21_1", "wf_ams_inc_13_1",
                                         "wf_ams_inc_04_1", "wf_ams_sr_24_1", "wf_ams_inc_06_1"}
    declared = {i["name"] for i in next(
        w for w in json.loads((PACKS / f"{W1_PACKS[0]}.json").read_text("utf-8"))["workflows"]
        if w["id"] == "wf_ams_w1_02")["definition"]["inputs"]}
    for wf, sid, hi in CALLERS:
        assert set(hi) <= declared, (wf, sid, set(hi) - declared)


def _named(run: dict) -> bool:
    return bool(run["pl_list"] or run["assignee_team"] or run["assignee"] or run["labels_in"])


@pytest.mark.parametrize("caller", CALLERS, ids=IDS)
def test_caller_naming_nobody_keeps_status_and_naming_anyone_does_not(caller):
    """Red when reverted: ``uc_unassigned`` does not exist (None) / ``confirmed_run`` stays True.
    The caller's real ``handoff_inputs`` are resolved with no identity value available (what a
    conclusion row without PL/team/assignee/labels gives) and then with each identity key alone."""
    _, _, hi = caller
    literal_mode = any(hi.get(m) is True for m in MODES)
    empty = _caller_run(hi, set())
    # a literal fallback in the template (e.g. ``|| 'Data'``) legitimately names somebody
    assert empty["uc_unassigned"] is (not literal_mode and not _named(empty))
    if not literal_mode and not _named(empty):
        assert empty["confirmed_run"] is False and empty["conclusion_run"] is False
    for key in IDENTITY:
        if not _refs(hi.get(key)):
            continue
        got = _caller_run(hi, {key})
        if key == "pl" and hi.get("pl_classify_only") is True:  # #2515 / #3037: a classification
            assert got["uc_unassigned"] is True and got["confirmed_run"] is False, key  # names nobody
            continue
        assert got["uc_unassigned"] is False, key
        if hi.get("confirmed") is None:  # a caller that pins ``confirmed`` (INC-12.1 false) keeps it
            assert got["confirmed_run"] is True, key


def test_most_callers_really_can_be_unassigned():
    """Guards the test above against vacuity: the enumerated callers include many that end
    unassigned when their conclusion names nobody."""
    n = sum(1 for _, _, hi in CALLERS
            if _caller_run(hi, set())["uc_unassigned"] is True)
    assert n >= 25


def _conclusion_rows():
    rows = []
    for name in W1_PACKS[1:]:
        pack = json.loads((PACKS / f"{name}.json").read_text("utf-8"))
        for t in pack["tables"]:
            if t["name"].endswith("_conclusions"):
                for i, r in enumerate(t["rows"]):
                    rows.append((t["name"], i, r))
    return rows


ROWS = _conclusion_rows()


def test_all_three_conclusion_tables_are_enumerated():
    # #2451: + INC-02.3's own table (#2422, 9965fa3c)
    assert {n for n, _, _ in ROWS} == {"ams_w2_conclusions", "ams_w3_conclusions",
                                       "ams_w4_conclusions", "ams_w4_inc_02_3_conclusions"}
    # #2515: a PL that only classifies (pl_classify_only, INC-21.1 no-error rows: PL Data) names nobody
    unassigned = [(r["use_case"], r.get("conclusion")) for _, _, r in ROWS
                  if not ((r.get("pl") and not r.get("pl_classify_only")) or r.get("team")
                          or r.get("assignee") or r.get("labels"))]
    # #2451: INC-13.1 rows all carry label PayNT since #2433 (d189b5e3) ⇒ none is unassigned
    assert {u for u, _ in unassigned} >= {"INC-21.1", "INC-06.1", "SR-24.01"}
    assert "INC-13.1" not in {u for u, _ in unassigned}


@pytest.mark.parametrize("name,i,row", ROWS,
                         ids=[f"{n}[{i}]:{r.get('use_case')}/{r.get('conclusion')}" for n, i, r in ROWS])
def test_every_conclusion_row_decides_uc_unassigned_by_its_own_fields(name, i, row):
    """Red when reverted. Label-only rows (INC-13.1 label_payment, INC-04.x label_omni_ict) keep the
    old lane; rows with no PL/team/assignee/labels keep the status."""
    hold = {str(r["value"]).lower() for r in _tables()["ams_pl_placeholders"]}
    pl = row.get("pl") or ""
    run = _s00({"pl": "" if pl.lower() in hold else pl, "assignee_team": row.get("team") or "",
                "assignee": row.get("assignee") or "", "labels": row.get("labels") or []})
    named = bool((pl and pl.lower() not in hold) or row.get("team") or row.get("assignee")
                 or row.get("labels"))
    assert run["uc_unassigned"] is (not named)
    assert run["confirmed_run"] is named


def test_label_only_conclusions_keep_the_old_behaviour():
    labelled = [r for _, _, r in ROWS if r.get("use_case") in ("INC-13.1", "INC-04.1", "INC-04.2")
                and r.get("labels") and not r.get("pl") and not r.get("team")]
    assert labelled, "INC-13.1 label_payment / INC-04.x label_omni_ict rows must exist"
    for r in labelled:
        run = _s00({"labels": r["labels"]})
        assert run["uc_unassigned"] is False and run["confirmed_run"] is True


def test_monitor_and_fields_runs_of_w1_01_are_unchanged():
    for extra in ({"monitor_only": True}, {"fields_only": True}, {"assign_only": True},
                  {"transition_only": True, "confirmed": True}):
        run = _s00({"monitor": "39668", **extra})
        assert run["uc_unassigned"] is False and run["confirmed_run"] is True, extra
    # the W1-01 «not confirmed» input stays false
    assert _s00({"monitor": "39668", "monitor_only": True, "confirmed": False})["confirmed_run"] is False


def test_manual_run_without_a_parent_is_not_unassigned():
    run = _s00({"monitor": "39668"}, parent=False)
    assert run["uc_unassigned"] is False and run["confirmed_run"] is True


def test_a_placeholder_pl_counts_as_nobody_a_real_pl_as_somebody():
    hold = _tables()["ams_pl_placeholders"][0]["value"]
    assert _s00({"pl": hold})["uc_unassigned"] is True
    assert _s00({"pl": "PL1.2"})["uc_unassigned"] is False


def test_explicit_not_confirmed_stays_not_confirmed():
    assert _s00({"pl": "PL1.2", "confirmed": False})["confirmed_run"] is False


def test_reply_run_is_unchanged_by_uc_unassigned():
    run = _s00({"reply_result": "Đơn 1: Đã thu đủ.", "reply_cause": "isPayment = True."})
    assert run["uc_unassigned"] is True and run["reply_run"] is True and run["reply_ready"] is True


def _note(flag) -> str:
    step = _steps()["s02e_transform"]
    col = {"uc_unassigned": flag}
    for d in step["params"]["derivations"]:
        if d["as"] == "uc_unassigned_note":
            from services.runtime.specs.expr_engine import evaluate
            return evaluate(d["expr"], {"col": col})
    raise AssertionError("uc_unassigned_note missing")


def test_visible_note_is_business_text_on_card_comment_and_stop_reason():
    steps = _steps()
    assert NOTE in _note(True) and _note(False) == "" and _note(None) == ""
    for sid in ("s05_approval", "s05h_chat_approval"):
        assert "uc_unassigned_note" in steps[sid]["payload"]["summary"], sid
    assert "uc_unassigned_note" in steps["s04e_comment_text"]["inputs"]["rows"][0]["uc_note"]
    row = _derive(steps["s04e_comment_text"], {"old_body": "Tóm tắt.", "team_comment": "",
                                               "uc_note": _note(True)})
    assert row["comment_body"] == "Tóm tắt."  # #2774 (TADS-68366): the note stays on the card, not on Jira
    plain = _derive(steps["s04e_comment_text"], {"old_body": "Tóm tắt.", "team_comment": "",
                                                 "uc_note": _note(False)})
    assert plain["comment_body"] == "Tóm tắt."
    for sid in ("s07c_jira_transition", "s07hc_jira_transition"):
        reasons = [c["reason"] for c in steps[sid]["degrade_when_skipped"]["cases"]]
        assert NOTE + "." in reasons
    assert not re.search(r"run_id|API|UTC|\bstep\b", NOTE)


def test_confirmed_input_documents_the_card_edit_caveat():
    wf = next(w for w in json.loads((PACKS / f"{W1_PACKS[0]}.json").read_text("utf-8"))["workflows"]
              if w["id"] == "wf_ams_w1_02")
    inp = next(i for i in wf["definition"]["inputs"] if i["name"] == "confirmed")
    assert "#2393" in inp["note"] and "PL sửa trên thẻ" in inp["note"]
    assert wf["version"] == "1.67.0"  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2310: W1-02 1.39.0
