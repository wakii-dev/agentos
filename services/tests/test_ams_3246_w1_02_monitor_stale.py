"""#3246 (spec ams-w1-02-monitor-stale-guard, TADS-69016): W1-02 2.3.0 does not write back a
Monitor the user has just changed on Jira.

Rule (§Design, one place, every branch)::

    amended       = 'monitor' in amended_inputs                     (R-6)
    monitor_stale = input != '' and jira != '' and jira != input and not amended
                    and not (seen != '' and jira == seen)

``input`` = run input ``monitor``, ``seen`` = run input ``monitor_seen`` (the Monitor the
hand-off read on Jira when it meant to change it), ``amended_inputs`` = the run variable both
engines set after an approver changed inputs on a card, ``jira`` = Monitor on Jira (``s02a``;
before the conclusion write ``s05cx`` reads it again).

Offline, no DB, no Jira: runs the real ``derive_column.execute`` on the pack's own derivations,
the real template resolver for the lookup / write payload and the real guard evaluator, plus
red-when-reverted mutations of the rule.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.executor import _eval_guard, _resolve_value
from services.runtime.operations.base import OpContext
from services.runtime.operations.derive_column import execute as derive_execute
from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH, ExprEngine, check_expr
from services.tests import test_s1_w1_02_pic_evidence as engine

PACK_PATH = engine.PACK_PATH
BLOCK_PATH = PACK_PATH.parent / "authoring" / "blocks" / "ams_ticket_fields.json"

#: TADS-69016: W1-01 read Monitor OLD, the Reporter changed it to NEW before W1-02 wrote.
OLD, NEW = "106123", "39668"
#: ca f): AMS picks AMS_PICK on the card while Jira has JIRA_NOW.
AMS_PICK, JIRA_NOW = "66096", "70480"
EMAIL = {u: f"nv{u}@example.com" for u in (OLD, NEW, AMS_PICK, JIRA_NOW)}
F11114 = "customfield_11114"
NOTE_STALE = f"Monitor trên Jira vừa đổi sang {NEW} — giữ người mới, không ghi Monitor {OLD}"
SEEN_REF = "${s01a_jira_get_issue.monitor_name || ''}"
PAYLOAD = "${s05cz_actor.rows_derived.0.override_fields || s02e_transform.rows_derived.0.fields}"
ITEMS = "${s05cz_actor.rows_derived.0.update_items || s04c_actor.rows_derived}"
APPROVER = "${s04c_actor.rows_derived.0.monitor_email?}"
#: Post-card actors that name the person of every Jira write (grep ``chosen_on_card``);
#: s05cz_actor has the same rule and recomputes ``monitor_stale`` from its own re-read.
CARD_ACTORS = ("s05z_actor", "s05rz_actor", "s05hz_actor", "s05hrz_actor", "s05tz_actor",
               "s05az_actor", "s05mz_actor", "s05krz_actor")
S05M_LANE = ("s05m_monitor_confirm_approval", "s05mx_jira_get_issue", "s05my_monitor_email",
             "s05mz_actor", "s06ma_jira_update_issue")
OPEN_CFG = [{"status": "0. OPEN"}, {"status": "8. Re-Open"}]
CARD_STALE_CLAUSE = (" and not (cell_text(map_value('monitor_stale', col, ''))"
                     " in ['True', 'true', '1'])")
AMENDED_CLAUSE = " and not ('monitor' in (map_value('amended', col, None) or []))"
S05M_STALE_CLAUSE = " and not s02e_transform.rows_derived.0.monitor_stale"
EDIT_FIELDS = [
    {"id": "duedate", "schema_type": "date"}, {"id": "assignee", "schema_type": "user"},
    {"id": "labels", "schema_type": "array"}, {"id": "customfield_10403", "schema_type": "date"},
    {"id": F11114, "schema_type": "user"},
]


def _pack() -> dict:
    return json.loads(PACK_PATH.read_text("utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(pack: dict | None = None, wf_id: str = "wf_ams_w1_02") -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack or _pack(), wf_id)["definition"]["steps"]}


def _derive(step: dict, row: dict) -> dict:
    out = asyncio.run(derive_execute(step["params"], pd.DataFrame([row]),
                                     OpContext(expr=ExprEngine())))
    return out.to_dict(orient="records")[0]


def _issue(monitor: str) -> dict:
    issue = {"key": "TADS-69016", "status": "0. OPEN", "summary": "Ticket mẫu",
             "created": "2026-12-16T09:00:00.000+0700", "issuetype": "Support Request"}
    if monitor:
        issue.update(monitor_name=monitor, monitor_email=EMAIL.get(monitor, ""))
    return issue


def _s02e(steps: dict, *, monitor: str, seen: str, jira: str,
          amended: list | None = None) -> dict:
    """``s02e_transform`` on one row: planned Assignee empty (no PL, no team, no Assignee).
    ``amended`` = ``${amended_inputs?}`` (R-6), absent unless an approver changed an input."""
    row = {
        "issue_key_in": "TADS-69016", "s02a_issue": _issue(jira), "assignee": "",
        "assignee_team": "", "chain_map": [], "created": "2026-12-16T09:00:00.000+0700",
        "duedate_override": "", "edit_fields": EDIT_FIELDS, "labels": None, "ticket_labels": [],
        "tracking_cfg": [], "monitor": monitor, "monitor_seen": seen, "amended": amended,
        "pl": "", "priority": "High", "project_key": "TADS", "team_assignee": "",
        "ticket_note": "", "epic": "", "pl_all": "", "monitor_only": False,
        "awaiting_requester": False, "fields_only_run": False, "pl_rows": [], "pl_dropped": [],
        "uc_unassigned": False, "ticket_monitor": jira, "conclusion_lane": True,
        "status_open": True, "run_started": "2026-12-16T09:05:00+07:00", "will_confirm": True,
        "confirmed_run": False, "pl_classify": False, "no_conclusion": False, "nc_reason": "",
        "issue_type_to": "", "issue_type_now": "Support Request", "reply_result": None,
        "reply_cause": None, "skip_chain": False, "start_on_conclusion": None,
    }
    return _derive(steps["s02e_transform"], row)


def _s04(steps: dict, s02e: dict, monitor: str) -> tuple[str, dict]:
    """``s04b_monitor_email`` looks up the username its params resolve to (the account read
    back stands for the lookup), ``s04c_actor`` = the approver of every card + pre-card actor."""
    ref = steps["s04b_monitor_email"]["params"]["username"]
    user = _resolve_value(ref, {"s02e_transform": {"rows_derived": [s02e]}, "monitor": monitor})
    s04c = _derive(steps["s04c_actor"], {"key": "TADS-69016", "monitor_email": EMAIL[user]})
    return user, s04c


def _card_actor(step: dict, *, chosen: str, card: str, now: str, stale: bool) -> dict:
    row = {
        "key": "TADS-69016", "chosen": chosen, "chosen_email": EMAIL[chosen],
        "card_monitor": card, "monitor_stale": stale, "now_monitor": now,
        "now_email": EMAIL[now], "due": None, "problem": None, "assignee_in": "",
        "edit_fields": EDIT_FIELDS,
    }
    return _derive(step, row)


def _s05cz(steps: dict, *, chosen: str, seen: str, card: str, reread: str, card_stale: bool,
           planned_fields: dict, amended: list | None = None, **extra) -> dict:
    row = {
        "key": "TADS-69016", "chosen": chosen, "chosen_email": EMAIL[chosen],
        "card_monitor": card, "card_stale": card_stale, "monitor_seen": seen,
        "amended": amended, "now_monitor": reread, "now_email": EMAIL.get(reread, ""),
        "due": None, "problem": None, "now_issue": _issue(reread), "open_cfg": OPEN_CFG,
        "from_uc_fallback": False, "planned_assignee": "", "planned_fields": planned_fields,
        "base_body": "BODY", "no_conclusion": False, "existing_comments": [],
        "dup_comment": False, **extra,
    }
    return _derive(steps["s05cz_actor"], row)


def _payload(s05cz: dict, s02e: dict, s04c: dict) -> tuple[dict, list]:
    vars_ = {"s05cz_actor": {"rows_derived": [s05cz]},
             "s02e_transform": {"rows_derived": [s02e]},
             "s04c_actor": {"rows_derived": [s04c]}}
    return (_resolve_value(PAYLOAD, vars_, fail_loud=True),
            _resolve_value(ITEMS, vars_, fail_loud=True))


def _s05m_open(steps: dict, *, stale: bool) -> bool:
    vars_ = {"s00_run_inputs": {"rows_derived": [{"monitor_confirm_run": True}]},
             "s02e_transform": {"rows_derived": [{"monitor_stale": stale}]}}
    return _eval_guard(steps["s05m_monitor_confirm_approval"]["guard"], vars_)


def _lane(steps: dict, *, monitor: str, seen: str, jira: str, reread: str | None = None,
          amended: list | None = None) -> dict:
    """One W1-02 conclusion lane: s02e → s04b/s04c → (card) → s05cz → the s06kc payload."""
    s02e = _s02e(steps, monitor=monitor, seen=seen, jira=jira, amended=amended)
    user, s04c = _s04(steps, s02e, monitor)
    s05cz = _s05cz(steps, chosen=monitor, seen=seen, card=jira,
                   reread=jira if reread is None else reread,
                   card_stale=s02e["monitor_stale"], planned_fields=s02e["fields"],
                   amended=amended)
    payload, items = _payload(s05cz, s02e, s04c)
    return {"s02e": s02e, "lookup": user, "s04c": s04c, "s05cz": s05cz, "payload": payload,
            "items": items}


# ── a) TADS-69016: Monitor changed on Jira after the hand-off read it ──


def test_a_tads_69016_stale_monitor_is_not_written_and_every_role_is_the_jira_monitor():
    steps = _steps()
    r = _lane(steps, monitor=OLD, seen="", jira=NEW)
    s02e, s05cz = r["s02e"], r["s05cz"]
    assert s02e["monitor_stale"] is True and s02e["monitor_effective"] == NEW
    assert F11114 not in s02e["fields"] and s02e["fields"]  # other fields are still written
    assert s02e["note_monitor"] == NOTE_STALE and NOTE_STALE in s02e["skip_note"]
    # R-2: approver of every card + pre-card actor = Monitor on Jira
    assert r["lookup"] == NEW and r["s04c"]["monitor_email"] == EMAIL[NEW]
    assert _resolve_value(APPROVER, {"s04c_actor": {"rows_derived": [r["s04c"]]}}) == EMAIL[NEW]
    # R-3: no s05m card for the stale Monitor; the whole s05m lane is gated
    assert _s05m_open(steps, stale=True) is False
    for sid in S05M_LANE:
        assert S05M_STALE_CLAUSE.strip()[4:] in steps[sid]["guard"], sid
    assert "s02e_transform" in steps["s05m_monitor_confirm_approval"]["depends_on"]
    # R-1 / R-2 on the conclusion write (s06kc)
    assert s05cz["monitor_stale"] is True
    assert s05cz["chosen_on_card"] is False and s05cz["monitor_email"] == EMAIL[NEW]
    assert F11114 not in r["payload"]
    assert [i["monitor_email"] for i in r["items"]] == [EMAIL[NEW]]


@pytest.mark.parametrize("sid", CARD_ACTORS)
def test_post_card_actors_name_the_jira_monitor_when_stale(sid):
    step = _steps()[sid]
    stale = _card_actor(step, chosen=OLD, card=NEW, now=NEW, stale=True)
    assert stale["chosen_on_card"] is False and stale["monitor_email"] == EMAIL[NEW]
    if "fields" in stale:  # s05az / s05mz: Assignee = Monitor on Jira, never the stale one
        assert stale["fields"].get("assignee") == {"name": NEW}
        assert F11114 not in stale["fields"]
    # not stale + chosen differs from the ticket ⇒ still "AMS chose on the card" (#2259 / #3166)
    chosen = _card_actor(step, chosen=OLD, card=NEW, now=NEW, stale=False)
    assert chosen["chosen_on_card"] is True and chosen["monitor_email"] == EMAIL[OLD]


def test_s05cz_shares_the_chosen_on_card_rule_of_every_actor():
    """One rule (#2259 test_the_actor_derivations_are_one_rule_in_every_chain): s05cz differs
    only in where its ``monitor_stale`` comes from (s02e + its own re-read)."""
    steps = _steps()
    rule = next(d["expr"] for d in steps["s05z_actor"]["params"]["derivations"]
                if d["as"] == "chosen_on_card")
    assert CARD_STALE_CLAUSE in rule
    for sid in (*CARD_ACTORS, "s05cz_actor"):
        mine = next(d["expr"] for d in steps[sid]["params"]["derivations"]
                    if d["as"] == "chosen_on_card")
        assert mine == rule, sid


def test_s05cz_rereads_jira_and_drops_the_monitor_changed_while_the_card_waited():
    """s02a still had the input Monitor (not stale), s05cx reads the new one ⇒ 11114 dropped by
    the key list, the other planned fields kept, the actor = Monitor on Jira."""
    r = _lane(_steps(), monitor=OLD, seen="", jira=OLD, reread=NEW)
    s02e, s05cz = r["s02e"], r["s05cz"]
    assert s02e["monitor_stale"] is False and s02e["fields"][F11114] == {"name": OLD}
    assert s05cz["monitor_stale"] is True and s05cz["drop_monitor"] is True
    assert s05cz["dropped_keys"] == [F11114]
    assert s05cz["drop_assignee"] is False  # #2587 unchanged
    assert r["payload"] == {k: v for k, v in s02e["fields"].items() if k != F11114}
    assert [i["monitor_email"] for i in r["items"]] == [EMAIL[NEW]]


def test_s05cz_drops_only_listed_keys_and_keeps_the_2587_assignee_drop():
    steps = _steps()
    planned = {"assignee": {"name": OLD}, F11114: {"name": OLD}, "duedate": "2026-12-25"}
    common = dict(chosen=OLD, seen="", card=OLD, reread=NEW, card_stale=False)
    rec = _s05cz(steps, **common, planned_fields=planned, from_uc_fallback=True,
                 planned_assignee=OLD, now_issue={**_issue(NEW), "assignee_name": "dev1"})
    assert rec["drop_assignee"] is True and rec["drop_assignee_reason"] == "assignee_present"
    assert rec["dropped_keys"] == ["assignee", F11114]
    assert rec["override_fields"] == {"duedate": "2026-12-25"}
    rec2 = _s05cz(steps, **common, planned_fields={F11114: {"name": OLD}})
    assert rec2["override_fields"] == {} and rec2["update_items"] == []  # 0 empty PUT


# ── b) c) d) R-4: intended changes keep writing Monitor ──


@pytest.mark.parametrize(
    "monitor,seen,jira",
    [(OLD, "", OLD), (OLD, "", ""), (OLD, NEW, NEW)],
    ids=["b_unchanged", "c_ticket_without_monitor", "d_handoff_meant_to_change"],
)
def test_intended_monitor_changes_still_write_11114(monitor, seen, jira):
    steps = _steps()
    r = _lane(steps, monitor=monitor, seen=seen, jira=jira)
    s02e, s05cz = r["s02e"], r["s05cz"]
    assert s02e["monitor_stale"] is False and s02e["monitor_effective"] == OLD
    assert s02e["fields"][F11114] == {"name": OLD} and s02e["note_monitor"] == ""
    assert r["lookup"] == OLD and r["s04c"]["monitor_email"] == EMAIL[OLD]  # as before
    assert _s05m_open(steps, stale=False) is True
    assert s05cz["monitor_stale"] is False and s05cz["dropped_keys"] == []
    assert s05cz["override_fields"] is None
    assert r["payload"][F11114] == {"name": OLD}


# ── f) R-6: AMS changed Monitor on the card (no monitor_seen) ──


def test_f_monitor_amended_on_the_card_is_written_and_names_the_actor():
    steps = _steps()
    r = _lane(steps, monitor=AMS_PICK, seen="", jira=JIRA_NOW, amended=["monitor"])
    s02e, s05cz = r["s02e"], r["s05cz"]
    assert s02e["monitor_stale"] is False and s02e["monitor_effective"] == AMS_PICK
    assert s02e["fields"][F11114] == {"name": AMS_PICK} and s02e["note_monitor"] == ""
    assert r["lookup"] == AMS_PICK and r["s04c"]["monitor_email"] == EMAIL[AMS_PICK]
    assert s05cz["monitor_stale"] is False and s05cz["chosen_on_card"] is True
    assert s05cz["monitor_email"] == EMAIL[AMS_PICK] and s05cz["dropped_keys"] == []
    assert r["payload"][F11114] == {"name": AMS_PICK}
    assert [i["monitor_email"] for i in r["items"]] == [EMAIL[AMS_PICK]]
    # another input amended (not monitor) ⇒ the stale rule still applies
    other = _lane(steps, monitor=AMS_PICK, seen="", jira=JIRA_NOW, amended=["pl"])
    assert other["s02e"]["monitor_stale"] is True and F11114 not in other["payload"]
    assert other["lookup"] == JIRA_NOW


def test_f_removing_the_amended_check_makes_the_ams_choice_stale():
    pack = copy.deepcopy(_pack())
    _mutate(pack, "s02e_transform", "monitor_stale", AMENDED_CLAUSE, "")
    _mutate(pack, "s05cz_actor", "monitor_stale", AMENDED_CLAUSE, "")
    r = _lane(_steps(pack), monitor=AMS_PICK, seen="", jira=JIRA_NOW, amended=["monitor"])
    assert r["s02e"]["monitor_stale"] is True and F11114 not in r["payload"]
    assert r["s05cz"]["chosen_on_card"] is False and r["lookup"] == JIRA_NOW


# ── Contract: inputs, hand-offs, versions, expression vocabulary ──


def test_monitor_seen_input_and_handoffs_pass_the_monitor_read_on_jira():
    pack = _pack()
    w102 = _wf(pack, "wf_ams_w1_02")
    spec = next(i for i in w102["definition"]["inputs"] if i["name"] == "monitor_seen")
    assert (spec["advanced"], spec["handoff_only"], spec["type"], spec["required"]) == (
        True, True, "string", False)
    assert "#3246" in spec["note"]
    steps = _steps(pack)
    for sid in ("s02e_transform", "s05cz_actor"):
        row = steps[sid]["inputs"]["rows"][0]
        assert row["monitor_seen"] == "${monitor_seen || ''}", sid
        assert row["amended"] == "${amended_inputs?}", sid
    assert steps["s04b_monitor_email"]["params"]["username"] == \
        "${s02e_transform.rows_derived.0.monitor_effective || monitor}"
    w101 = _steps(pack, "wf_ams_w1_01")
    for sid in ("s07e_fields_handoff", "s07f_transition_handoff", "s07r_refused_handoff"):
        params = w101[sid]["params"]
        assert params["handoff_inputs"]["monitor_seen"] == SEEN_REF, sid
        assert "monitor_seen" not in params.get("business_keys", []), sid

    def find(node, sid):
        if isinstance(node, dict):
            if node.get("id") == sid:
                return node
            node = list(node.values())
        if isinstance(node, list):
            for child in node:
                hit = find(child, sid)
                if hit:
                    return hit
        return None

    block = find(json.loads(BLOCK_PATH.read_text("utf-8")), "ib_fields_handoff")
    block_seen = block["params"]["handoff_inputs"]["monitor_seen"]
    assert block_seen == "${ib_get_issue.monitor_name || ''}"
    assert "monitor_seen" not in block["params"]["business_keys"]
    assert (_wf(pack, "wf_ams_w1_01")["version"], w102["version"]) == ("1.172.0", "2.7.0")
    assert any("#3246" in c for c in pack["_comment"][:2])  # #3287 (same MR) heads the list


def test_new_expressions_use_the_engine_vocabulary_only():
    steps = _steps()
    wanted = {"s02e_transform": {"monitor_stale", "monitor_effective", "note_monitor", "fields"},
              "s05cz_actor": {"monitor_stale", "chosen_on_card", "drop_monitor",
                              "dropped_keys", "override_fields", "update_items"}}
    for sid in CARD_ACTORS:
        wanted[sid] = {"chosen_on_card"}
    for sid, names in wanted.items():
        ders = {d["as"]: d["expr"] for d in steps[sid]["params"]["derivations"]}
        assert names <= set(ders), (sid, names - set(ders))
        for name in names:
            assert len(ders[name]) <= MAX_EXPRESSION_LENGTH, (sid, name)
            check_expr(ders[name], strict_vocabulary=True)


# ── e) Red when reverted ──


def _mutate(pack: dict, sid: str, name: str, old: str, new: str) -> None:
    der = next(d for d in _steps(pack)[sid]["params"]["derivations"] if d["as"] == name)
    assert old in der["expr"], (sid, name)  # the mutation must actually change the rule
    der["expr"] = der["expr"].replace(old, new)


def test_e_removing_the_stale_rule_brings_tads_69016_back():
    pack = copy.deepcopy(_pack())
    steps = _steps(pack)
    _mutate(pack, "s02e_transform", "fields", " and not col['monitor_stale']", "")
    steps["s04b_monitor_email"]["params"]["username"] = "${monitor}"
    _mutate(pack, "s05cz_actor", "chosen_on_card", CARD_STALE_CLAUSE, "")
    _mutate(pack, "s05cz_actor", "drop_monitor", "col['monitor_stale'] and ", "False and ")
    r = _lane(_steps(pack), monitor=OLD, seen="", jira=NEW)
    assert r["s02e"]["fields"][F11114] == {"name": OLD}  # bug: writes the old Monitor back
    assert r["s04c"]["monitor_email"] == EMAIL[OLD]  # bug: card goes to the old Monitor
    assert r["s05cz"]["chosen_on_card"] is True and r["s05cz"]["monitor_email"] == EMAIL[OLD]
    assert r["payload"][F11114] == {"name": OLD}

    for sid in CARD_ACTORS:
        _mutate(pack, sid, "chosen_on_card", CARD_STALE_CLAUSE, "")
        rec = _card_actor(_steps(pack)[sid], chosen=OLD, card=NEW, now=NEW, stale=True)
        assert rec["chosen_on_card"] is True and rec["monitor_email"] == EMAIL[OLD], sid

    s05m = _steps(pack)["s05m_monitor_confirm_approval"]  # same dict as in ``pack``
    assert S05M_STALE_CLAUSE in s05m["guard"]
    s05m["guard"] = s05m["guard"].replace(S05M_STALE_CLAUSE, "")
    assert _s05m_open(_steps(pack), stale=True) is True  # bug: card asks about the old Monitor


def test_e_reverting_the_reread_check_loses_the_change_made_during_the_wait():
    pack = copy.deepcopy(_pack())
    _mutate(pack, "s05cz_actor", "monitor_stale", " or (cell_text(col['chosen'])",
            " and (cell_text(col['chosen'])")
    r = _lane(_steps(pack), monitor=OLD, seen="", jira=OLD, reread=NEW)
    assert r["payload"][F11114] == {"name": OLD}  # reverted ⇒ the change made in the wait is lost


def test_pack_file_is_valid_json():
    for path in (PACK_PATH, BLOCK_PATH):
        assert isinstance(json.loads(Path(path).read_text("utf-8")), dict)
