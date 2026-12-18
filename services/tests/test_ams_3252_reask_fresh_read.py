"""#3252 (TADS-69013): W1-01 posted «AMS đã nhận phản hồi nhưng thông tin chưa hợp lệ» and asked AGAIN for the
order code the requester had JUST given right. The reply landed while the scan ran: s05a read the fresh comments
(s05r_reread_comments) — so it saw «a person answered» — but the missing list came from s03b, scored on s01a at the
start of the run, before the reply.

Fix (generic tier, every use case): s05l_comment_history scores the use case's real required fields AGAIN on the
comments just re-read (same skill, same inputs as s03r_required except the comments and the ledger read after them);
s05h_reask_hold = 1 when that score differs from s03r_required, or s05r carries a file s01a did not (not OCR-ed);
s04_approval / s05_jira_add_comment skip on hold ⇒ no card, no comment this run; the next scan scores the new data.
Nothing new ⇒ hold = 0 ⇒ the guards give exactly the origin/ci verdict.

The REAL W1-01 steps run here (s03r_required → s03r_required_values → s03b → s05l → s05h → s05a → the guards of
s04 / s05) through the pinned skills; only the upstream tool outputs are data. Offline, no DB.
Red when the fix is reverted: s05h is gone (KeyError) and with the old s05l inputs (use_case '', required [])
nothing is re-scored (hold = 0 ⇒ the stale ask is posted again).
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd

from services.runtime.specs.guard import eval_guard_tristate
from services.tests.test_ams_2333_required_data import PACKS, _derive, _load, _rows, _steps, _w1_tables

CLAUSE = "AMS đã nhận phản hồi nhưng thông tin chưa hợp lệ."
HOLD_TAIL = " and not s05h_reask_hold.rows_derived.0.hold"
POST_TAIL = " and not s05q_post_check.rows_derived.0.skip"  # #3353 adds this after the hold clause

UC = "SR-22.1"
KEY = "TADS-69013"
SUMMARY = "[AI TEST] SR-22.1 Kiểm tra đơn hàng"
DESCRIPTION = "User thao tác: nvmau02\nMô tả: user tạo đơn bị lỗi thanh toán, nhờ AMS kiểm tra giúp em"
REPORTER = "nvmau02"
MONITOR = "monitor@mock.example"
ORDER = "80006729301796176606344"  # the 23 digits of TADS-69013's reply
WRONG = "80006729301796176606"  # 20 digits: not an order code of SR-22.1
ASK_ITEM = "Mã đơn hàng"
T0 = "2026-12-17T11:15:00.000+0700"
T_ASK, L_ASK = "2026-12-17T11:20:00.000+0700", "2026-12-17T04:20:00.000000Z"  # the same moment, UTC µs
T_REPLY = "2026-12-17T11:21:30.000+0700"
IMG_OLD = {"id": "10900", "filename": "loi.png", "mime_type": "image/png"}
IMG_NEW = {"id": "10901", "filename": "image-20261217-112130.png", "mime_type": "image/png"}


def _c(created: str, body: str, who: str = "u") -> dict:
    """A comment as jira_get_issue returns it (no id)."""
    return {"author": who, "author_name": who, "created": created, "body": body}


def _ledger(*times: str) -> list[dict]:
    return [{"created": t, "id": str(1810000 + i), "unresolved": 0} for i, t in enumerate(times)]


def _plain(x):
    """Numpy scalars / arrays → plain JSON values, as the blackboard holds them after the activity boundary."""
    return json.loads(json.dumps(x, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))


def _skill(step: dict, vars_: dict) -> dict:
    """A multi-op ``ams_ticket_required_check`` step through the version it PINS (tables bound by name)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.workforce_seed.data_flow import bind_tables

    tables = _w1_tables()
    inputs = bind_tables(step["inputs"], {"ams_required_fields": _rows(),
                                          "ams_data_export_template_words": tables["ams_data_export_template_words"]})
    row = _resolve_value(inputs["rows"][0], vars_)
    ref = step["skill_ref"]
    entry = next(e for e in _load(PACKS / "library-ams-intake.json")["skills"]
                 if (e["skill_id"], e["version"]) == (ref["skill_id"], ref["version"]))
    out = asyncio.run(Interpreter().run_skill_spec(bind_usage(entry, {}), {"rows": pd.DataFrame([row])}))
    return _plain(out.outputs["rows_derived"].to_dict("records")[0])


def _round(comments: list[dict], ledger: list[dict], *, reread: list[dict] | None = None,
           attachments: list[dict] | None = None, reread_attachments: list[dict] | None = None,
           steps: dict | None = None) -> dict:
    """One W1-01 scan of the ticket. ``comments`` / ``attachments`` = what s01a read at the start of the run;
    ``reread`` / ``reread_attachments`` = what s05r read just before the ask (default: the same)."""
    steps = steps or _steps()
    attachments = attachments or []
    issue = {"key": KEY, "summary": SUMMARY, "description": DESCRIPTION, "comments": comments,
             "attachments": attachments, "updated": max([T0] + [c["created"] for c in comments]),
             "reporter_name": REPORTER, "monitor_email": MONITOR}
    v: dict = {"ticket": {"key": KEY}, "s01a_jira_get_issue": issue,
               "s07a_project_key": {"rows_derived": [{"use_case": UC, "route_note": "", "route_note_requester": "",
                                                      "access_username": ""}]},
               "s03l_line_values": {"rows_derived": [{"required": _rows()}]},
               "s03r_required_agent_comments": {"rows": ledger},
               "s05k_required_agent_comments": {"rows": ledger},
               "s05r_reread_comments": {"comments": comments if reread is None else reread,
                                        "attachments": attachments if reread_attachments is None
                                        else reread_attachments},
               "s08c_confirm_facts": {"rows_derived": [{"reporter_mention": "", "unlisted_note": "",
                                                        "listed_refused": False}]},
               "table": {"ams_ask_styles": _w1_tables()["ams_ask_styles"]}}
    v["s03r_required"] = {"rows_derived": [_skill(steps["s03r_required"], v)]}
    v["s03r_required_values"] = {"rows_derived": [_plain(_derive(steps["s03r_required_values"], v))]}
    missing = v["s03r_required_values"]["rows_derived"][0]["missing_text"]
    v["s03_evaluator"] = {"verdict": {"blocked": 1 if missing else 0,
                                      "reasons": ["ticket còn thiếu thông tin"] if missing else [],
                                      "by_check": {"missing_fields": 1 if missing else 0}}}
    v["s03b_ask_reasons"] = {"rows_derived": [_plain(_derive(steps["s03b_ask_reasons"], v))]}
    # s05l's guard: blocked > 0 and the late ledger has a row
    v["s05l_comment_history"] = ({"rows_derived": [_skill(steps["s05l_comment_history"], v)]} if missing and ledger
                                 else {"skipped": True})
    if "s05h_reask_hold" in steps:
        v["s05h_reask_hold"] = ({"rows_derived": [_plain(_derive(steps["s05h_reask_hold"], v))]} if missing
                                else {"skipped": True})
    v["s05a_ask_text"] = {"rows_derived": [_plain(_derive(steps["s05a_ask_text"], v))]}
    v.update(s07d_fields={"rows_derived": [{"applies": 0, "monitor": MONITOR}]},
             s07b_route={"rows_mapped": [{"use_case": UC, "workflow_id": "wf_ams_sr_22_1"}]},
             s01t_tracking={"rows_derived": [{"skip": 0}]})
    card, cmt = (steps[s]["guard"].removesuffix(POST_TAIL) for s in ("s04_approval", "s05_jira_add_comment"))
    return {"vars": v, "ask": v["s05a_ask_text"]["rows_derived"][0], "s03b": v["s03b_ask_reasons"]["rows_derived"][0],
            "hold": (v.get("s05h_reask_hold", {}).get("rows_derived") or [{}])[0],
            "card": eval_guard_tristate(card, v), "comment": eval_guard_tristate(cmt, v),
            "ci_card": eval_guard_tristate(_ci(card), v), "ci_comment": eval_guard_tristate(_ci(cmt), v)}


def _ci(guard: str) -> str:
    """The origin/ci guard: the #3252 hold clause taken off the end."""
    assert guard.endswith(HOLD_TAIL), guard
    return guard[: -len(HOLD_TAIL)]


def _first_ask() -> str:
    first = _round([], [])
    assert (first["card"], first["comment"]) == (True, True)
    assert ASK_ITEM in first["s03b"]["unique_asks"] and CLAUSE not in first["ask"]["body"]
    return first["ask"]["body"]


def _asked() -> list[dict]:
    return [_c(T_ASK, _first_ask(), "bot")]


# ── TADS-69013: the right answer lands while the scan runs ─────────────────
def test_tads_69013_a_right_order_code_given_during_the_run_is_not_asked_again():
    asked = _asked()
    got = _round(asked, _ledger(L_ASK), reread=asked + [_c(T_REPLY, ORDER, REPORTER)])
    # the bug, as origin/ci decides it: the stale list + «a person answered» ⇒ «chưa hợp lệ», the same item again
    assert ASK_ITEM in got["s03b"]["unique_asks"]
    assert (got["ci_card"], got["ci_comment"]) == (True, True)
    assert CLAUSE in got["ask"]["body"]
    # the fix: re-scored on the re-read comments, the order code is there ⇒ no card, no comment
    fresh = got["vars"]["s05l_comment_history"]["rows_derived"][0]
    old = got["vars"]["s03r_required"]["rows_derived"][0]
    i = [r["field"] for r in old["rules"]].index("order_code")
    assert (old["present"][i], fresh["present"][i]) == (0, 1)
    assert (got["hold"]["hold"], got["hold"]["score_changed"], got["hold"]["answered"]) == (1, 1, [i])
    assert (got["card"], got["comment"]) == (False, False)
    # the next scan reads the reply at the start: the order code is no longer asked for
    nxt = _round(asked + [_c(T_REPLY, ORDER, REPORTER)], _ledger(L_ASK))
    assert ASK_ITEM not in nxt["s03b"]["unique_asks"]


def test_a_wrong_reply_during_the_run_is_still_asked_again_with_the_sentence_and_the_same_item():
    asked = _asked()
    got = _round(asked, _ledger(L_ASK), reread=asked + [_c(T_REPLY, WRONG, REPORTER)])
    fresh = got["vars"]["s05l_comment_history"]["rows_derived"][0]
    assert fresh["has_rules"] == 1 and WRONG in fresh["key"]  # re-scored on the reply (old s05l: no rules)
    assert fresh["present"] == got["vars"]["s03r_required"]["rows_derived"][0]["present"]
    # #3353: ANY new comment of a person between the two reads holds this run (the score did not change, the
    # reply is still wrong); the next scan reads it and asks again with the sentence and the same item
    assert (got["hold"]["hold"], got["hold"]["score_changed"]) == (1, 0)
    assert (got["card"], got["comment"]) == (False, False)
    assert got["ask"]["posted_before"] == 0 and CLAUSE in got["ask"]["body"] and ASK_ITEM in got["ask"]["body"]


# ── R3: a new image is not read yet ───────────────────────────────────────
def test_an_image_sent_during_the_run_is_never_answered_with_the_sentence_this_run():
    asked = _asked()
    pasted = _c(T_REPLY, f"!{IMG_NEW['filename']}|thumbnail!", REPORTER)
    got = _round(asked, _ledger(L_ASK), attachments=[IMG_OLD], reread=asked + [pasted],
                 reread_attachments=[IMG_OLD, IMG_NEW])
    assert (got["ci_comment"], CLAUSE in got["ask"]["body"]) == (True, True)  # origin/ci: «chưa hợp lệ»
    assert got["hold"]["score_changed"] == 0  # no OCR in the re-score: the text alone says nothing new
    assert got["hold"]["new_files"] == [f"{IMG_NEW['id']}|{IMG_NEW['filename']}"]
    assert (got["hold"]["hold"], got["card"], got["comment"]) == (1, False, False)


def test_an_image_attached_without_a_comment_holds_too_and_agentos_own_images_do_not():
    asked = _asked()
    got = _round(asked, _ledger(L_ASK), attachments=[IMG_OLD], reread_attachments=[IMG_OLD, IMG_NEW])
    assert (got["hold"]["hold"], got["comment"]) == (1, False)
    own = {"id": "10902", "filename": "evidence-run_0123456789abcdef.png", "mime_type": "image/png"}
    same = _round(asked, _ledger(L_ASK), attachments=[IMG_OLD], reread_attachments=[IMG_OLD, own])
    assert (same["hold"]["new_files"], same["hold"]["hold"]) == ([], 0)
    assert (same["card"], same["comment"]) == (same["ci_card"], same["ci_comment"])


# ── R4: nothing new ⇒ origin/ci, verdict for verdict ──────────────────────
def test_nothing_new_since_the_start_of_the_run_gives_the_origin_ci_verdict():
    asked = _asked()
    reply = [_c(T_REPLY, WRONG, REPORTER)]
    cases = {"first ask, no ledger": ([], []),
             "asked, nothing since": (asked, _ledger(L_ASK)),
             "asked, the reply already read at the start": (asked + reply, _ledger(L_ASK))}
    for label, (comments, ledger) in cases.items():
        for files in ([], [IMG_OLD]):
            got = _round(comments, ledger, attachments=files)
            assert int(got["hold"].get("hold", 0)) == 0, label
            assert (got["card"], got["comment"]) == (got["ci_card"], got["ci_comment"]), label
    assert _round(asked, _ledger(L_ASK))["comment"] is False  # unchanged ticket: still never asked twice
    assert _round(asked + reply, _ledger(L_ASK))["comment"] is True  # the reply read at the start: asked as on ci


def test_s05l_keeps_the_ledger_indexes_s05a_reads_and_scores_with_the_inputs_of_s03r_required():
    steps = _steps()
    fresh, gate = (steps[s]["inputs"]["rows"][0] for s in ("s05l_comment_history", "s03r_required"))
    differ = {k for k in set(fresh) | set(gate) if fresh.get(k) != gate.get(k)}
    assert differ == {"comments", "agent_comment_times"}
    assert fresh["comments"] == "${s05r_reread_comments.comments || s01a_jira_get_issue.comments?}"
    assert fresh["agent_comment_times"] == "${s05k_required_agent_comments.rows}"
    assert steps["s05l_comment_history"]["skill_ref"] == steps["s03r_required"]["skill_ref"]
    # _excluded_indexes / the card note depend on comments + ledger only: the same as the old history-only inputs
    asked = _asked()
    v = _round(asked, _ledger(L_ASK), reread=asked + [_c(T_REPLY, ORDER, REPORTER)])["vars"]
    old_inputs = {**steps["s05l_comment_history"], "inputs": {"rows": [{
        "use_case": "", "required": [], "summary": "", "description": "", "attachments": [], "provided": {},
        "comments": fresh["comments"], "agent_comment_times": fresh["agent_comment_times"]}]}}
    new, old = v["s05l_comment_history"]["rows_derived"][0], _skill(old_inputs, v)
    assert (new["_excluded_indexes"], new["agent_comment_note"]) == (old["_excluded_indexes"], old["agent_comment_note"])
    assert new["_excluded_indexes"] == "0"


def test_the_hold_gates_both_the_card_and_the_comment_and_is_decided_before_them():
    steps = _steps()
    for sid in ("s04_approval", "s05_jira_add_comment"):
        assert steps[sid]["guard"].removesuffix(POST_TAIL).endswith(HOLD_TAIL), sid
        assert "s05h_reask_hold" in steps[sid]["depends_on"], sid
    hold = steps["s05h_reask_hold"]
    assert hold["skill_ref"] == {"skill_id": "column_derive", "version": "1.0.1"}
    assert {"s03r_required", "s05r_reread_comments", "s05l_comment_history"} <= set(hold["depends_on"])


def test_every_step_s05l_and_s05h_read_is_a_declared_dependency():
    """#3317 class: an optional ref (``${x?}``, ``|| fallback``) to an undeclared step resolves to None silently."""
    import re

    from services.tests.test_ams_2333_required_data import _wf

    raw = {s["id"]: s for s in _wf()["definition"]["steps"]}
    for sid in ("s05l_comment_history", "s05h_reask_hold"):
        body = json.dumps({k: raw[sid].get(k) for k in ("inputs", "params")}, ensure_ascii=False)
        read = {o for o in raw if o != sid and re.search(r"(?<![\w])" + re.escape(o) + r"\.", body)}
        assert read, sid
        assert read <= set(raw[sid]["depends_on"]), (sid, sorted(read - set(raw[sid]["depends_on"])))
