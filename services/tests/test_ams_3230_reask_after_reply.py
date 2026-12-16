"""#3230 — W1-01 stayed silent when the requester answered its ask and the field was still wrong
(VADS-35641 run_d3c168675cff4b99, VADS-35737 run_e5a99a524c3e4d94, 2026-12-15).

Owner 2026-12-15: a comment of anybody but AgentOS after the latest ask, field still missing / invalid ⇒
ask again ONCE for that comment (no cap), the generic sentence first; nothing new ⇒ no repeat.
Owner 2026-12-15 (binding, fix pass 2): ZERO behaviour change for every other case — skill 1.3.0 = 1.2.0 (flag
``reask_after_reply``, id ledger, every blocking rule) + this ONE rule; the differential against origin/ci is in the build report.

T1 default rule on the real shape (no per-use-case flag) · T2 the AgentOS comments are found by the
ledger's UTC time on comments that carry NO id (what ``jira_get_issue`` returns) · T3 an unchanged
ticket is never asked twice · T4 the REAL W1-01 steps (s03r_required_values → s03b → s05k → s05l → s05a →
the guard of s05_jira_add_comment) for a 22-digit reply after a VAC ask.
Fix pass 1 (review F1 / F4 / F6): F1 the generic sentence goes right AFTER the greeting of a «Dear …» ask
(dear / dear_info / dear_basis / dear_ams / image_link_only / order_mismatch), after the tag for the default
style · F6 ``reasked`` for EVERY ask kind (also those that hold no ask_universe item) · F4 the ledger is read
a second time AFTER the re-read of the comments (s05k), so a parallel run's ask counts as AgentOS.
Red when the fix is reverted: T1, T2 (1.2.0 finds no ask), T4 (``posted_before = 1`` ⇒ s05 skipped), F1 / F4 / F6.
Offline, no DB.
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd

from services.tests._ams_required_check import required_check
from services.tests.test_ams_2333_required_data import _derive, _rows, _steps, _w1_tables
from services.tests.test_ams_2938_reask_rule import _ask, _entry

CLAUSE = "AMS đã nhận phản hồi nhưng thông tin chưa hợp lệ."

UC = "SR-02.1-VAC"
SUMMARY = "[AI TEST] Check đơn tiêm chủng"
DESCRIPTION = "Shop: 40001\nSO: \nMô tả: kiểm tra đơn tiêm chủng của khách"
REPORTER = "31184"
MONITOR = "monitor@mock.example"
T_ASK, T_REPLY = "2026-12-15T19:42:12.869+0700", "2026-12-15T19:43:41.783+0700"
L_ASK, L_REPLY = "2026-12-15T12:42:12.869000Z", "2026-12-15T12:43:41.783000Z"  # the same moments, UTC, µs


def _c(created: str, body: str, who: str = "u") -> dict:
    """What jira_get_issue returns for a comment: author, author_name, created, body — NO id."""
    return {"author": who, "author_name": who, "created": created, "body": body}


def _ledger(*times: str) -> list[dict]:
    return [{"created": t, "id": str(1710599 + i), "unresolved": 0} for i, t in enumerate(times)]


def _excluded(comments: list[dict], ledger: list[dict]) -> str:
    """``_excluded_indexes`` of ams_ticket_required_check — the #3087 ledger / UTC-time source."""
    return required_check([{"use_case": "", "required": [], "summary": "", "description": "", "comments": comments,
                            "attachments": [], "provided": {}, "agent_comment_times": ledger}])[0]["_excluded_indexes"]


ASK = "Nhờ cung cấp mã đơn"
UNIVERSE = ["mã đơn"]


def _skill_row(comments: list[dict], ledger: list[dict], *, updated: str, now: list[str] | None = None) -> dict:
    return {"key": "VADS-1", "body": ASK, "comments": comments, "ticket_monitor_email": MONITOR,
            "reporter_name": REPORTER, "excluded_indexes": _excluded(comments, ledger),
            "ask_universe": UNIVERSE, "asks_now": now or UNIVERSE, "updated": updated}


# ── T2 ─────────────────────────────────────────────────────────────────────
def test_t2_the_ask_is_found_by_ledger_time_on_comments_without_an_id():
    comments = [_c(T_ASK, f"[~{REPORTER}] {ASK}", "bot"), _c(T_REPLY, "5700537700179725662522", REPORTER)]
    ledger = _ledger(L_ASK)
    assert not any("id" in c for c in comments)
    got = _ask([_skill_row(comments, ledger, updated=T_REPLY)])[0]
    assert (got["ref_pos"], got["reasked"]) == (0, 1)
    # 1.2.0 matched the bot comment by id: with the shape Jira really returns it never found the ask — and 1.3.0 keeps that
    # blocking rule as it was (zero behaviour change); only the new rule reads the ledger by UTC time.
    assert got["ask_pos"] == -1
    old = _ask([{**_skill_row(comments, ledger, updated=T_REPLY), "agent_comment_times": ledger,
                 "reask_after_reply": 0}], "1.2.0")[0]
    assert (old["ask_pos"], old["human_after"], old["posted_before"]) == (-1, 0, 1)


# ── T1 / T3 ────────────────────────────────────────────────────────────────
def test_t1_a_person_comment_after_the_ask_with_the_field_still_missing_is_asked_again():
    comments = [_c(T_ASK, f"[~{REPORTER}] {ASK}", "bot"), _c(T_REPLY, "5700537700179725662522", REPORTER)]
    got = _ask([_skill_row(comments, _ledger(L_ASK), updated=T_REPLY)])[0]
    assert (got["posted_before"], got["reasked"]) == (0, 1)  # same list: asked all the same
    assert got["body"] == f"[~{REPORTER}] {CLAUSE} {ASK}"


def test_t1_any_comment_counts_not_only_the_requester():
    comments = [_c(T_ASK, f"[~{REPORTER}] {ASK}", "bot"), _c(T_REPLY, "cảm ơn", "monitor")]
    assert _ask([_skill_row(comments, _ledger(L_ASK), updated=T_REPLY)])[0]["posted_before"] == 0


def test_t3_no_new_comment_and_an_unchanged_ticket_is_never_asked_twice():
    comments = [_c(T_ASK, f"[~{REPORTER}] {ASK}", "bot")]
    got = _ask([_skill_row(comments, _ledger(L_ASK), updated=T_ASK)])[0]
    assert (got["posted_before"], got["reasked"]) == (1, 0)
    # the ask the bot wrote for a reply: the next scan with nothing new stays silent
    again = comments + [_c(T_REPLY, "sai", REPORTER), _c("2026-12-15T19:45:00.000+0700", f"[~{REPORTER}] {CLAUSE} {ASK}", "bot")]
    ledger = _ledger(L_ASK, "2026-12-15T12:45:00.000000Z")
    got = _ask([_skill_row(again, ledger, updated="2026-12-15T19:45:00.000+0700")])[0]
    assert (got["posted_before"], got["reasked"]) == (1, 0)


# ── T4: the real W1-01 steps ───────────────────────────────────────────────
def _skill_step(step: dict, vars_: dict) -> dict:
    """A multi-op library step (s05l) on its inputs resolved like the executor does, through the version it PINS."""
    from services.runtime.executor import _resolve_value
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter
    from services.tests.test_ams_2333_required_data import PACKS, _load

    ref = step["skill_ref"]
    entry = next(e for e in _load(PACKS / "library-ams-intake.json")["skills"]
                 if (e["skill_id"], e["version"]) == (ref["skill_id"], ref["version"]))
    row = _resolve_value(step["inputs"]["rows"][0], vars_)
    out = asyncio.run(Interpreter().run_skill_spec(bind_usage(entry, {}), {"rows": pd.DataFrame([row])}))
    return out.outputs["rows_derived"].to_dict("records")[0]


def _w1_round(comments: list[dict], ledger: list[dict], updated: str, *, uc: str = UC, summary: str = SUMMARY,
              description: str = DESCRIPTION, late_ledger: list[dict] | None = None,
              reread: list[dict] | None = None) -> dict:
    """The W1-01 blackboard for one scan of a ticket, from the steps' own definitions. ``ledger`` = what
    s03r_required_agent_comments read at the start of the run; ``late_ledger`` = what s05k read AFTER the
    re-read s05r (a parallel run's ask is in ``reread`` and in the late ledger, not in ``ledger``)."""
    from services.runtime.specs.guard import eval_guard_tristate

    steps = _steps()
    styles = _w1_tables()["ams_ask_styles"]
    issue = {"summary": summary, "description": description, "comments": comments, "updated": updated,
             "reporter_name": REPORTER, "monitor_email": MONITOR}
    req = required_check([{"use_case": uc, "required": _rows(), "summary": summary, "description": description,
                           "attachments": [], "comments": comments, "provided": {}, "agent_comment_times": ledger}])[0]
    v: dict = {"ticket": {"key": "VADS-1"}, "s01a_jira_get_issue": issue, "s03r_required": {"rows_derived": [req]},
               "s07a_project_key": {"rows_derived": [{"route_note": "", "use_case": uc}]},
               "s03r_required_agent_comments": {"rows": ledger},
               "s05k_required_agent_comments": {"rows": ledger if late_ledger is None else late_ledger},
               "s05r_reread_comments": {"comments": comments if reread is None else reread},
               "s08c_confirm_facts": {"rows_derived": [{"reporter_mention": "", "unlisted_note": "", "listed_refused": False}]},
               "table": {"ams_ask_styles": styles}}
    vals = _derive(steps["s03r_required_values"], v)
    v["s03r_required_values"] = {"rows_derived": [vals]}
    v["s03_evaluator"] = {"verdict": {"blocked": 1, "reasons": ["ticket còn thiếu thông tin"], "by_check": {"missing_fields": 1}}}
    v["s03b_ask_reasons"] = {"rows_derived": [_derive(steps["s03b_ask_reasons"], v)]}
    v["s05l_comment_history"] = {"rows_derived": [_skill_step(steps["s05l_comment_history"], v)]}
    v["s05a_ask_text"] = {"rows_derived": [_derive(steps["s05a_ask_text"], v)]}
    v.update(s07d_fields={"rows_derived": [{"applies": 0, "monitor": MONITOR}]},
             s07b_route={"rows_mapped": [{"use_case": uc, "workflow_id": "wf_ams_sr_02_1_vac"}]},
             s01t_tracking={"rows_derived": [{"skip": 0}]})
    ask = v["s05a_ask_text"]["rows_derived"][0]
    guard = eval_guard_tristate(steps["s05_jira_add_comment"]["guard"], v)
    return {"ask": ask, "comment_runs": guard, "s03b": v["s03b_ask_reasons"]["rows_derived"][0], "vars": v}


def test_t4_a_22_digit_reply_after_a_vac_ask_is_answered_by_one_new_comment_on_the_real_pack():
    first = _w1_round([], [], "2026-12-15T19:40:00.000+0700")
    assert (first["comment_runs"], first["ask"]["posted_before"], first["ask"]["reasked"]) == (True, 0, 0)
    ask_text = first["ask"]["body"]
    assert CLAUSE not in ask_text and "23 chữ số" in ask_text

    comments = [_c(T_ASK, ask_text, "bot"), _c(T_REPLY, "5700537700179725662522", REPORTER)]
    ledger = _ledger(L_ASK)
    second = _w1_round(comments, ledger, T_REPLY)
    assert second["s03b"]["unique_asks"], "a 22-digit code is still a missing order code"
    assert second["vars"]["s05l_comment_history"]["rows_derived"][0]["_excluded_indexes"] == "0"
    assert (second["comment_runs"], second["ask"]["posted_before"], second["ask"]["reasked"]) == (True, 0, 1)
    assert second["ask"]["body"].startswith(f"[~{REPORTER}] {CLAUSE} ") and "23 chữ số" in second["ask"]["body"]

    # …and exactly one: the scan after the new ask has nothing new ⇒ s05_jira_add_comment is skipped
    t_ask2, l_ask2 = "2026-12-15T19:45:02.000+0700", "2026-12-15T12:45:02.000000Z"
    comments += [_c(t_ask2, second["ask"]["body"], "bot")]
    third = _w1_round(comments, ledger + _ledger(l_ask2)[:1], t_ask2)
    assert (third["comment_runs"], third["ask"]["posted_before"]) == (False, 1)

    # a second wrong reply is answered again (no cap)
    comments += [_c("2026-12-15T19:47:00.000+0700", "570053770017972566252", REPORTER)]
    fourth = _w1_round(comments, ledger + _ledger(l_ask2)[:1], "2026-12-15T19:47:00.000+0700")
    assert (fourth["comment_runs"], fourth["ask"]["posted_before"], fourth["ask"]["reasked"]) == (True, 0, 1)


def test_t4_the_same_ticket_without_a_new_comment_stays_silent_on_the_real_pack():
    ask_text = _w1_round([], [], "2026-12-15T19:40:00.000+0700")["ask"]["body"]
    again = _w1_round([_c(T_ASK, ask_text, "bot")], _ledger(L_ASK), T_ASK)
    assert (again["comment_runs"], again["ask"]["posted_before"]) == (False, 1)


def test_the_new_skill_entry_declares_no_parameters_and_one_operation():
    entry = _entry("1.3.0")
    assert entry["parameters"] == [] and len(entry["spec"]["operations"]) == 1
    assert json.loads(json.dumps(entry))["status"] == "published"


# ── fix pass 1: F1 (greeting first) ────────────────────────────────────────
WHO = f"[~{REPORTER}]"
# the bodies s03b really writes (one per greeting shape): (body, dear_who, the re-ask: the sentence right after the greeting)
BODIES = {
    "dear / dear_info / image_link_only (Dear anh/chị <who>, …)": (
        f"Dear anh/chị {WHO}, nhờ anh/chị cung cấp thêm mã đơn", WHO,
        f"Dear anh/chị {WHO}, {CLAUSE} nhờ anh/chị cung cấp thêm mã đơn"),
    "dear_basis / dear_ams (Dear <who>, …)": (
        f"Dear {WHO}, AMS đã tiếp nhận ticket VADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: mã đơn.", WHO,
        f"Dear {WHO}, {CLAUSE} AMS đã tiếp nhận ticket VADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: mã đơn."),
    "no mention (Dear anh/chị, …)": (
        "Dear anh/chị, nhờ anh/chị cung cấp thêm mã đơn", "",
        f"Dear anh/chị, {CLAUSE} nhờ anh/chị cung cấp thêm mã đơn"),
    "order_mismatch (Dear <who> Thông tin …, no comma)": (
        f"Dear {WHO} Thông tin mã đơn hàng chưa khớp ở Tiêu đề (1) và Description (2), nhờ anh/ chị kiểm tra lại", WHO,
        f"Dear {WHO} {CLAUSE} Thông tin mã đơn hàng chưa khớp ở Tiêu đề (1) và Description (2), nhờ anh/ chị kiểm tra lại"),
}


def _reask_row(body: str, who: str, *, reporter: str = "", comments: list[dict] | None = None, bots: str = "0") -> dict:
    cs = comments if comments is not None else [_c(T_ASK, body, "bot"), _c(T_REPLY, "sai", REPORTER)]
    return {"key": "VADS-1", "body": body, "comments": cs, "ticket_monitor_email": MONITOR, "reporter_name": reporter,
            "excluded_indexes": bots, "ask_universe": ["mã đơn"], "asks_now": ["mã đơn"], "updated": T_REPLY, "dear_who": who}


def test_f1_the_generic_sentence_goes_right_after_the_greeting_of_every_dear_ask():
    for label, (body, who, want) in BODIES.items():
        got = _ask([_reask_row(body, who)])[0]
        assert (got["reasked"], got["body"]) == (1, want), label


def test_f1_the_default_style_keeps_the_sentence_after_the_tag_as_before():
    body = "AMS đã tiếp nhận ticket VADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: mã đơn."
    got = _ask([_reask_row(body, WHO, reporter=REPORTER)])[0]
    assert got["body"] == f"{WHO} {CLAUSE} {body}"


def test_f1_a_greeting_first_re_ask_is_its_own_marker_and_is_not_posted_twice():
    for label, (body, who, _) in BODIES.items():
        first = _ask([_reask_row(body, who)])[0]["body"]
        cs = [_c(T_ASK, body, "bot"), _c(T_REPLY, "sai", REPORTER), _c("2026-12-15T19:45:00.000+0700", first, "bot")]
        again = _ask([_reask_row(body, who, comments=cs, bots="0\n2")])[0]
        assert (again["posted_before"], again["posted_exact"]) == (1, 1), label  # the raw body is NOT a substring any more


def test_f1_on_the_real_pack_sr_22_1_dear_ams_keeps_its_greeting_first_with_excluded_indexes():
    kw = {"uc": "SR-22.1", "summary": "[AI TEST] SR-22.1 Check log", "description": "Mô tả: kiểm tra"}
    first = _w1_round([], [], "2026-12-15T19:40:00.000+0700", **kw)
    assert first["s03b"]["ask_reporter"] == "" and first["ask"]["reasked"] == 0
    body = first["ask"]["body"]
    assert body.startswith(f"Dear {WHO}, AMS đã tiếp nhận ticket VADS-1.") and CLAUSE not in body
    comments = [_c(T_ASK, body, "bot"), _c(T_REPLY, "66096", REPORTER)]
    second = _w1_round(comments, _ledger(L_ASK), T_REPLY, **kw)
    assert second["vars"]["s05l_comment_history"]["rows_derived"][0]["_excluded_indexes"] == "0"
    assert (second["comment_runs"], second["ask"]["reasked"]) == (True, 1)
    assert second["ask"]["body"] == body.replace(f"Dear {WHO}, ", f"Dear {WHO}, {CLAUSE} ", 1)
    # …and once: the scan after it is silent (the raw body is not a substring of the greeting-first comment)
    t2, l2 = "2026-12-15T19:45:02.000+0700", "2026-12-15T12:45:02.000000Z"
    third = _w1_round(comments + [_c(t2, second["ask"]["body"], "bot")], _ledger(L_ASK, l2), t2, **kw)
    assert (third["comment_runs"], third["ask"]["posted_before"]) == (False, 1)


# ── fix pass 1: F6 (every kind of ask carries the sentence) ────────────────
W1_FILE = "ams-w1-ticket-coordination.json"


def _s03b(**kw) -> dict:
    from services.tests.test_ams_2465_sr042 import _derive as _row_derive, _table

    base = {"rules": [], "present": [], "reasons": ["r"], "missing_hit": 0, "styles": _table("ams_ask_styles")["rows"],
            "use_case": "SR-10.1", "reporter_name": REPORTER, "mention": WHO + " ", "key": "VADS-1", "route_note": ""}
    return _row_derive(str(W1_FILE), "wf_ams_w1_01", "s03b_ask_reasons", {**base, **kw})


IMAGE_ASK = 'nhờ anh/chị đính kèm hình ảnh lên description bằng cách "Drop files to attach, or browse" giúp em. Em cảm ơn nhé.'
KINDS = {
    "order_mismatch": dict(use_case="SR-22.1", order_mismatch=1, summary_order_codes=["80006523641796138406526"],
                           desc_order_codes=["80006523641796138406525"]),
    "image_link_ask": dict(image_link_only=1, image_link_ask=IMAGE_ASK),
    "other_reasons_only": dict(reasons=["ticket chưa đủ cơ sở để xử lý"], missing_hit=0),
}


def _kind_round(kind: str, *, replied: bool, ask_back: str | None = None) -> dict:
    """s03b (real) → skill 1.3.0 via the s05a wiring; the ask kinds that hold NO item of ask_universe."""
    s03b = _s03b(**KINDS[kind])
    assert s03b["ask_universe"] == [], kind
    first = s03b["ask_body"]
    comments = [_c(T_ASK, first, "bot")]
    if replied:
        comments.append(_c(T_REPLY, "đã sửa rồi mà", REPORTER))
    if ask_back:
        comments.append(_c("2026-12-15T19:45:00.000+0700", ask_back, "bot"))
    ledger = _ledger(L_ASK) + (_ledger("2026-12-15T12:45:00.000000Z")[:1] if ask_back else [])
    bots = "0" + ("\n" + str(len(comments) - 1) if ask_back else "")
    row = {"key": "VADS-1", "body": first, "comments": comments, "ticket_monitor_email": MONITOR,
           "reporter_name": s03b["ask_reporter"], "dear_who": s03b["dear_who"], "ask_universe": s03b["ask_universe"],
           "asks_now": s03b["unique_asks"], "updated": comments[-1]["created"], "excluded_indexes": bots,
           "reask_after_reply": s03b["reask_after_reply"]}
    return {**_ask([row])[0], "first": first, "ledger": ledger}


def test_f6_every_kind_of_re_ask_carries_the_generic_sentence_and_is_asked_once():
    for kind in KINDS:
        quiet = _kind_round(kind, replied=False)
        assert (quiet["posted_before"], quiet["reasked"]) == (1, 0), kind  # nothing new
        got = _kind_round(kind, replied=True)
        assert (got["posted_before"], got["reasked"]) == (0, 1), kind
        assert CLAUSE in got["body"] and got["body"] != got["first"], kind
        again = _kind_round(kind, replied=True, ask_back=got["body"])
        assert (again["posted_before"], again["reasked"]) == (1, 0), kind  # the re-ask is the new marker


def test_f6_the_sentence_needs_a_person_after_a_comment_of_agentos_and_a_ledger():
    body, who, _ = BODIES["dear_basis / dear_ams (Dear <who>, …)"]
    no_reply = _ask([_reask_row(body, who, comments=[_c(T_ASK, body, "bot")])])[0]
    assert no_reply["reasked"] == 0
    no_ledger = _ask([{**_reask_row(body, who), "excluded_indexes": ""}])[0]
    assert no_ledger["reasked"] == 0  # nobody known as AgentOS ⇒ no «reply» wording (the ask itself is posted_exact-gated)


# ── fix pass 1: F4 (a parallel run's ask) ──────────────────────────────────
def test_f4_the_ledger_is_read_again_after_the_re_read_of_the_comments_by_the_same_skill_and_source():
    steps = _steps()
    s03r, s05k, s05l = (steps[i] for i in ("s03r_required_agent_comments", "s05k_required_agent_comments", "s05l_comment_history"))
    assert s05k["skill_ref"] == s03r["skill_ref"] and s05k["inputs"] == s03r["inputs"]  # one source: ticket_agent_comments
    assert "s05r_reread_comments" in s05k["depends_on"] and set(s03r["depends_on"]) <= set(s05k["depends_on"])
    assert s05l["inputs"]["rows"][0]["agent_comment_times"] == "${s05k_required_agent_comments.rows}"
    assert "s05k_required_agent_comments.rows.0" in s05l["guard"]


def test_f4_an_ask_posted_by_a_parallel_run_counts_as_agentos():
    kw = {"uc": "SR-22.1", "summary": "[AI TEST] SR-22.1 Check log", "description": "Mô tả: kiểm tra"}
    first = _w1_round([], [], "2026-12-15T19:40:00.000+0700", **kw)
    replied = [_c(T_ASK, first["ask"]["body"], "bot"), _c(T_REPLY, "66096", REPORTER)]
    mine = _w1_round(replied, _ledger(L_ASK), T_REPLY, **kw)["ask"]["body"]
    # a parallel run answered the reply a moment ago with the same re-ask; this run read the ledger and the issue BEFORE it,
    # s05r re-read the comments and s05k the ledger AFTER it
    t_par, l_par = "2026-12-15T19:44:30.000+0700", "2026-12-15T12:44:30.000000Z"
    other = mine.replace(CLAUSE, "AMS đã nhận được phản hồi nhưng thông tin vẫn chưa hợp lệ.")  # another wording: no marker of this skill
    assert other != mine
    parallel = _c(t_par, other, "bot")
    got = _w1_round(replied, _ledger(L_ASK), T_REPLY, reread=replied + [parallel], late_ledger=_ledger(L_ASK, l_par), **kw)
    assert got["vars"]["s05l_comment_history"]["rows_derived"][0]["_excluded_indexes"] == "0\n2"
    assert got["ask"]["reasked"] == 0  # AgentOS's own ask stands after the person's comment: no «reply» wording
    # red when s05k is the first ledger read: the parallel comment is «a person's comment» ⇒ the sentence of a reply is added
    stale = _w1_round(replied, _ledger(L_ASK), T_REPLY, reread=replied + [parallel], late_ledger=_ledger(L_ASK), **kw)
    assert (stale["comment_runs"], stale["ask"]["reasked"]) == (True, 1)
    # the same text as this run's own re-ask is recognised without the ledger (fix pass 3 F2): silent even on the stale ledger
    same = _w1_round(replied, _ledger(L_ASK), T_REPLY, reread=replied + [_c(t_par, mine, "bot")], late_ledger=_ledger(L_ASK), **kw)
    assert (same["comment_runs"], same["ask"]["posted_before"], same["ask"]["reasked"]) == (False, 1, 0)


# ── fix pass 2: ZERO behaviour change outside the re-ask path ──────────────
def test_p2_s03b_keeps_the_flag_column_and_s05a_the_flag_and_the_id_ledger_exactly_as_origin_ci_wired_them():
    steps = _steps()
    s03b = next(d["expr"] for d in steps["s03b_ask_reasons"]["params"]["derivations"] if d["as"] == "reask_after_reply")
    # #3259 AD-4: + the use cases whose rows read column_rule / column_template (data, no use-case name)
    assert s03b == ("1 if col['ask_style'] == 'dear_ams' or num(map_value('image_link_only', col, 0)) == 1 or len([r for r in "
                    "(col['rules'] or []) if r and cell_text(map_value('source', r, '')) in ['column_rule', 'column_template']]) > 0 else 0")
    row = steps["s05a_ask_text"]["inputs"]["rows"][0]
    assert row["reask_after_reply"] == "${s03b_ask_reasons.rows_derived.0.reask_after_reply || 0}"
    assert row["agent_comment_times"] == "${s03r_required_agent_comments.rows}"
    assert {"s03r_required_agent_comments", "s05l_comment_history"} <= set(steps["s05a_ask_text"]["depends_on"])


def test_p2_tads_68316_editing_title_or_description_or_reverting_the_codes_posts_again_on_the_real_pack():
    """#2703 B1..B4 through skill 1.3.0 (test_ams_2703 runs the kept 1.1.0): SR-22.1 is dear_ams ⇒ flag 1 ⇒ the latest-comment
    rule and no re-shuffle block, as on origin/ci. Nobody commented ⇒ the new rule stays out (no generic sentence)."""
    kw = {"uc": "SR-22.1", "description": "Mã đơn 80006523641796138406525"}
    code = lambda n: f"Đơn 800065236417961384065{n}"  # noqa: E731
    t0, t1, t2, t3, t4 = ("2026-12-07T08:00:00.000+0700", "2026-12-07T08:03:00.000+0700", "2026-12-07T08:05:00.000+0700",
                          "2026-12-07T08:07:00.000+0700", "2026-12-07T08:08:00.000+0700")
    b1 = _w1_round([], [], t0, summary=code(26), **kw)
    assert (b1["comment_runs"], b1["ask"]["posted_before"], b1["s03b"]["reask_after_reply"]) == (True, 0, 1)
    c1, l1 = [_c(t0, b1["ask"]["body"], "bot")], _ledger("2026-12-07T01:00:00.000000Z")
    repoll = _w1_round(c1, l1, "2026-12-07T08:00:00.500+0700", summary=code(26), **kw)
    assert (repoll["comment_runs"], repoll["ask"]["posted_before"]) == (False, 1)
    b2 = _w1_round(c1, l1, t1, summary=code(24), **kw)  # title edited
    assert (b2["comment_runs"], b2["ask"]["posted_before"], b2["ask"]["reasked"]) == (True, 0, 0)
    c2, l2 = c1 + [_c(t2, b2["ask"]["body"], "bot")], l1 + _ledger("2026-12-07T01:05:00.000000Z")[:1]
    b3 = _w1_round(c2, l2, t3, summary=code(24), description="Mã đơn 80006523641796138406527")  # description edited
    assert (b3["comment_runs"], b3["ask"]["posted_before"], b3["ask"]["reasked"]) == (True, 0, 0)
    b4 = _w1_round(c2, l2, t4, summary=code(26), **kw)  # the first pair again
    assert (b4["comment_runs"], b4["ask"]["posted_before"], b4["ask"]["reasked"]) == (True, 0, 0)


def test_p2_the_flag_keeps_the_latest_comment_rule_and_the_default_the_any_comment_rule():
    body = "Dear [~nv.r] Đơn: thiếu mã đơn hàng"
    comments = [{"body": body, "created": T_ASK}, {"body": "AMS đã tiếp nhận", "created": "2026-12-15T19:44:00.000+0700"}]
    row = {"key": "K-1", "body": body, "comments": comments, "ticket_monitor_email": "", "reporter_name": ""}
    assert _ask([{**row, "reask_after_reply": 1}])[0]["posted_before"] == 0  # the ask is no longer the latest comment
    assert _ask([{**row, "reask_after_reply": 0}])[0]["posted_before"] == 1  # any comment holds it
    assert _ask([{**row, "reask_after_reply": 1}], "1.2.0")[0]["posted_before"] == 0
    assert _ask([{**row, "reask_after_reply": 0}], "1.2.0")[0]["posted_before"] == 1


# ── fix pass 3 (review2 F1 / F2 / F3) ──────────────────────────────────────
TAGGED = "[~nvmau02] AMS đã tiếp nhận ticket TADS-9138. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: mã đơn."


def test_p3_f1_a_default_style_ask_that_opens_with_a_tag_gets_the_sentence_after_the_tag():
    for reporter in ("", "nvmau02"):  # s03b hands the tag in the body (`mention`); the skill adds none when the body has it
        got = _ask([_reask_row(TAGGED, "", reporter=reporter)])[0]
        assert (got["reasked"], got["posted_before"]) == (1, 0), reporter
        assert got["body"] == f"[~nvmau02] {CLAUSE} " + TAGGED.split("] ", 1)[1], reporter
    # …the re-ask is its own marker: the next scan with nothing new is silent
    first = _ask([_reask_row(TAGGED, "")])[0]["body"]
    cs = [_c(T_ASK, TAGGED, "bot"), _c(T_REPLY, "sai", REPORTER), _c("2026-12-15T19:45:00.000+0700", first, "bot")]
    again = _ask([_reask_row(TAGGED, "", comments=cs, bots="0\n2")])[0]
    assert (again["reasked"], again["posted_before"]) == (0, 1)
    # a tag with spaces after it / a body without tag are unchanged
    assert _ask([_reask_row("[~x]   Nhờ cung cấp mã đơn", "")])[0]["body"] == f"[~x] {CLAUSE} Nhờ cung cấp mã đơn"


def test_p3_f2_a_re_ask_the_ledger_has_no_row_for_is_still_agentos_not_asked_every_scan():
    """S4 of review2: ledger = the first ask only; the bot's re-ask is in the comments. Silent; a NEW person comment asks again."""
    comments = [_c(T_ASK, f"[~{REPORTER}] {ASK}", "bot"), _c(T_REPLY, "sai", REPORTER)]
    re_ask = _ask([_skill_row(comments, _ledger(L_ASK), updated=T_REPLY)])[0]["body"]
    assert (CLAUSE in re_ask)
    posted = comments + [_c("2026-12-15T19:45:00.000+0700", re_ask, "bot")]
    for _ in range(3):  # every following scan: the ledger still misses the row
        got = _ask([_skill_row(posted, _ledger(L_ASK), updated="2026-12-15T19:45:00.000+0700")])[0]
        assert (got["posted_before"], got["reasked"]) == (1, 0)
    more = posted + [_c("2026-12-15T19:47:00.000+0700", "vẫn sai", REPORTER)]
    got = _ask([_skill_row(more, _ledger(L_ASK), updated="2026-12-15T19:47:00.000+0700")])[0]
    assert (got["posted_before"], got["reasked"], got["body"]) == (0, 1, re_ask)
    # the style with the flag (latest comment): the same
    flag = {**_skill_row(posted, _ledger(L_ASK), updated="2026-12-15T19:45:00.000+0700"), "reask_after_reply": 1}
    assert _ask([flag])[0]["posted_before"] == 1
    # a person who quotes the whole re-ask is not AgentOS in the ledger, but holds the sentence ⇒ counted as the bot's (accepted: no spam)
    assert _ask([_skill_row(comments + [_c("2026-12-15T19:46:00.000+0700", re_ask, REPORTER)], _ledger(L_ASK), updated=T_REPLY)])[0]["reasked"] == 0


def test_p3_f2_on_the_real_pack_a_ledger_without_the_re_ask_row_does_not_post_every_scan():
    ask_text = _w1_round([], [], "2026-12-15T19:40:00.000+0700")["ask"]["body"]
    comments = [_c(T_ASK, ask_text, "bot"), _c(T_REPLY, "5700537700179725662522", REPORTER)]
    second = _w1_round(comments, _ledger(L_ASK), T_REPLY)
    assert (second["comment_runs"], second["ask"]["reasked"]) == (True, 1)
    t_ask2 = "2026-12-15T19:45:02.000+0700"
    comments += [_c(t_ask2, second["ask"]["body"], "bot")]
    for _ in range(2):  # the ledger (s03r and s05k) has no row for the re-ask
        third = _w1_round(comments, _ledger(L_ASK), t_ask2)
        assert (third["comment_runs"], third["ask"]["posted_before"]) == (False, 1)
    comments += [_c("2026-12-15T19:47:00.000+0700", "570053770017972566252", REPORTER)]
    fourth = _w1_round(comments, _ledger(L_ASK), "2026-12-15T19:47:00.000+0700")
    assert (fourth["comment_runs"], fourth["ask"]["posted_before"], fourth["ask"]["reasked"]) == (True, 0, 1)


def test_p3_f3_the_first_ask_after_an_ack_and_a_person_comment_is_1_2_0_row_for_row():
    """S1 of review2: AgentOS acked (no question), a person wrote, THEN the first ask: no sentence — the ack is not an ask."""
    ack = "AMS đã tiếp nhận ticket VADS-1"
    for reporter, bots in ((REPORTER, "0"), ("", "0")):
        comments = [_c(T_ASK, ack, "bot"), _c(T_REPLY, "chào AMS", REPORTER)]
        row = {**_skill_row(comments, _ledger(L_ASK), updated=T_REPLY), "reporter_name": reporter, "excluded_indexes": bots}
        new = _ask([row])[0]
        old = _ask([{k: v for k, v in row.items() if k not in ("excluded_indexes", "dear_who")}], "1.2.0")[0]
        assert (new["reasked"], new["ref_pos"]) == (0, -1)
        assert (new["posted_before"], new["body"], new["monitor_email"]) == (old["posted_before"], old["body"], old["monitor_email"])
        assert CLAUSE not in new["body"]
    # a conclusion that happens to hold no item of the universe is no ask either; an ask that holds one is
    concl = [_c(T_ASK, "AMS đã xử lý xong", "bot"), _c(T_REPLY, "cảm ơn", REPORTER)]
    assert _ask([_skill_row(concl, _ledger(L_ASK), updated=T_REPLY)])[0]["reasked"] == 0
    # on the real pack
    first = _w1_round([_c(T_ASK, ack, "bot"), _c(T_REPLY, "chào AMS", REPORTER)], _ledger(L_ASK), T_REPLY)
    assert (first["comment_runs"], first["ask"]["posted_before"], first["ask"]["reasked"]) == (True, 0, 0)
    assert CLAUSE not in first["ask"]["body"]


def test_p3_f3_the_kinds_without_an_item_keep_the_sentence_only_when_the_previous_ask_holds_the_same_body():
    for kind in KINDS:
        s03b = _s03b(**KINDS[kind])
        first = s03b["ask_body"]
        base = {"key": "VADS-1", "ticket_monitor_email": MONITOR, "reporter_name": s03b["ask_reporter"], "dear_who": s03b["dear_who"],
                "ask_universe": s03b["ask_universe"], "asks_now": s03b["unique_asks"], "excluded_indexes": "0",
                "reask_after_reply": s03b["reask_after_reply"]}
        reply = _c(T_REPLY, "đã sửa rồi mà", REPORTER)
        same = _ask([{**base, "body": first, "comments": [_c(T_ASK, first, "bot"), reply], "updated": T_REPLY}])[0]
        assert (same["reasked"], same["posted_before"]) == (1, 0), kind  # same body ⇒ a reply to THAT ask ⇒ the sentence
        other = first + " (đã đổi)"  # the body changed since: the previous ask is not this ask ⇒ exactly 1.2.0, no sentence
        row = {**base, "body": other, "comments": [_c(T_ASK, first, "bot"), reply], "updated": T_REPLY}
        new = _ask([row])[0]
        old = _ask([{k: v for k, v in row.items() if k not in ("excluded_indexes", "dear_who")}], "1.2.0")[0]
        assert new["reasked"] == 0, kind
        assert (new["posted_before"], new["body"]) == (old["posted_before"], old["body"]), kind
