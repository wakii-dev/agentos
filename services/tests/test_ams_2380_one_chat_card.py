"""#2380 — AMS chat: ONE card. The Monitor is chosen on the W1-01 confirmation card and W1-02 does
not ask again; an image / PDF attachment no longer degrades W1-01.

Reproduced 2026-11-20 (FADS-52390: W1-01 ``s06_chat_confirm`` without a Monitor field, then W1-02
``s05_approval`` with one; TADS-67352: «Tệp đính kèm… không phải văn bản» on every ticket with an
image). Design (owner approved):

* W1-01 1.54.0/1.54.1 — ``s06m_chat_confirm_monitor`` = ``s06_chat_confirm`` + a required ``monitor`` field
  (the ``ams_monitors`` list, as W1-02's card), for a chat run on a ticket without a usable Monitor;
  ``s06_chat_confirm`` carries the negated guard, so exactly one of the two fires. The decided value
  is the run's ``monitor`` input (amendment overlay): ONE source, read by ``s07e`` before the plan.
  ``s07g_chat_decided`` (paths only) = either card approved ⇒ ``chat_decided`` for W1-02.
* W1-02 1.37.0 — ``chat_decided`` ⇒ ``s05h_chat_approval`` (same payload / actions, NO editable
  field, ``auto_approve_allowed``) replaces ``s05_approval`` and owns a copy of its branch (the gate
  ``mcp_gate._enforces`` wants each write behind a card whose guard it implies — the #2226 shape).
* ``s01c_jira_get_attachment`` skipped because the file is an image / PDF is not a degrade.

Offline, no DB. Red when reverted: each test below (revert check in the MR note).
"""
from __future__ import annotations

import json

import pytest

from services.runtime.specs.run_terminal import degrade_causes
from services.tests.test_ams_2201_w1_01_chat_confirm import _derive as _derive_row
from services.tests.test_ams_2201_w1_01_chat_confirm import _steps as _w1_01_steps
from services.tests.test_ams_2201_w1_01_chat_confirm import _wf as _w1_01
from services.tests.test_ams_w1_02_conclusion_approval import (
    KEY, MONITOR, _guard, _resolve, _run_vars, _steps as _w1_02_steps, _wf as _w1_02,
)

PLAIN, WITH_MONITOR = "s06_chat_confirm", "s06m_chat_confirm_monitor"
OLD, CHAT = "s05_approval", "s05h_chat_approval"
IMAGE_MIMES = ["image/png", "image/jpeg", "application/pdf"]


# ── W1-01: exactly one chat card, and the Monitor field on the right one ────────

def _w1_01_vars(*, chat: int = 1, applies: int = 1, monitor: str = "", **extra) -> dict:
    return {"s00_run_mode": {"rows_derived": [{"chat": chat}]},
            "s07d_fields": {"rows_derived": [{"applies": applies, "monitor": monitor}]}, **extra}


@pytest.mark.parametrize("case,kw,fires", [
    ("chat_no_monitor", {}, WITH_MONITOR),
    ("chat_monitor_outside_ams_reassigned", {"monitor": ""}, WITH_MONITOR),  # s07d blanks it
    ("chat_has_monitor", {"monitor": MONITOR}, PLAIN),
    ("chat_no_use_case_config", {"applies": 0}, PLAIN),
    ("scanner_no_monitor", {"chat": 0}, None),
    ("scanner_has_monitor", {"chat": 0, "monitor": MONITOR}, None),
])
def test_exactly_one_chat_card_fires_per_case(case, kw, fires):
    steps = _w1_01_steps()
    got = {sid: _guard(steps[sid]["guard"], _w1_01_vars(**kw)) for sid in (PLAIN, WITH_MONITOR)}
    assert got == {sid: sid == fires for sid in (PLAIN, WITH_MONITOR)}, (case, got)  # never None


def test_the_monitor_card_has_a_required_monitor_field_like_w1_02():
    steps = _w1_01_steps()
    card, plain = steps[WITH_MONITOR], steps[PLAIN]
    w1_02_field = _w1_02_steps()[OLD]["editable_inputs"][0]
    assert w1_02_field["name"] == "monitor" and card["editable_inputs"][0] == w1_02_field  # one list
    assert w1_02_field["required"] is True
    assert "editable_inputs" not in plain   # #2569: no PL field on the chat cards (PL is written at the conclusion)
    assert [e["name"] for e in card["editable_inputs"]] == ["monitor"]
    declared = {i["name"]: i for i in _w1_01()["definition"]["inputs"]}
    assert declared["monitor"].get("handoff_only") is not True      # only a declared input is editable
    assert declared["monitor"]["required"] is False
    for key in ("depends_on", "approver_role", "type", "visible_to_roles"):
        assert card.get(key) == plain.get(key), key
    assert set(card["payload"]) == set(plain["payload"])


@pytest.mark.parametrize("sid", ["s04_approval", "s05_jira_add_comment", "s07c_action",
                                 "s07e_fields_handoff", "s07f_transition_handoff"])
def test_every_gated_step_waits_for_both_chat_cards(sid):
    assert {PLAIN, WITH_MONITOR} <= set(_w1_01_steps()[sid]["depends_on"])


# ── W1-01 → W1-02: the decided Monitor is the one source, chat_decided by path ──

TEAM = [{"username": "70480", "label": "Giám sát mẫu - 70480"}, {"username": "abc12", "label": "x"}]


def _s07e_inputs(*, monitor_input=None, pl_input=None, s07d_monitor="", s07d_pl="",
                 plain=None, with_monitor=None) -> dict:
    steps = _w1_01_steps()
    vars_ = {"ticket": {"key": KEY}, "table": {"ams_monitors": TEAM},
             "s07a_project_key": {"rows_derived": [{"project_key": "TADS"}]},
             "s01a_jira_get_issue": {"issuetype": "Support Request"},
             "s07d_fields": {"rows_derived": [{"monitor": s07d_monitor, "pl": s07d_pl, "epic": "",
                                               "assignee": "", "assignee_from_monitor": True,
                                               "monitor_only": False, "assign_only": False}]},
             "s08m_confirm_data": {"rows_derived": [{"confirmed": True}]},
             "s03b_ask_reasons": {"rows_derived": [{"ask_text": "mã đơn"}]},
             PLAIN: {"status": plain} if plain else {"skipped": True},
             WITH_MONITOR: {"status": with_monitor} if with_monitor else {"skipped": True}}
    if monitor_input is not None:
        vars_["monitor"] = monitor_input
    if pl_input is not None:
        vars_["pl"] = pl_input
    vars_["s07g_chat_decided"] = {"rows_derived": [_derive_row(steps["s07g_chat_decided"], vars_)]}
    return _resolve(steps["s07e_fields_handoff"]["params"]["handoff_inputs"], vars_)


def test_s07e_hands_the_monitor_chosen_on_the_card():
    got = _s07e_inputs(monitor_input="70480", with_monitor="approved")
    assert got["monitor"] == "70480" and got["chat_decided"] is True


def test_s07e_without_a_card_choice_hands_the_plan_as_before():
    scanner = _s07e_inputs()                                # scanner run: no chat card ran
    assert scanner["monitor"] == "" and scanner["chat_decided"] is False
    assert _s07e_inputs(s07d_monitor="abc12")["monitor"] == "abc12"


@pytest.mark.parametrize("path,kw", [
    ("scanner", {}),
    ("s06_ticket_has_monitor", {"plain": "approved"}),
    ("s06m_not_approved", {"with_monitor": "rejected"}),
    ("s06m_value_outside_the_ams_team", {"with_monitor": "approved"}),
])
def test_a_monitor_input_the_caller_preset_never_beats_the_ticket_monitor(path, kw):
    """POST /runs / chat slot-fill can set ``monitor``; only the approved s06m card (a value of
    the AMS team) turns it into ``monitor_decided``."""
    forged = "evil99" if path.endswith("team") else "70480"
    got = _s07e_inputs(monitor_input=forged, s07d_monitor="abc12", **kw)
    assert got["monitor"] == "abc12", path


def test_the_handed_pl_is_always_the_configured_one():
    # #2569: no PL field on the cards ⇒ a caller-supplied pl (chat slot-fill, start form) is never handed
    # over, approved card or not; the plan's PL (s07d_fields.pl) is the one W1-02 writes at the conclusion.
    for kw in ({"plain": "approved"}, {"with_monitor": "approved"}, {}, {"plain": "rejected"}):
        assert _s07e_inputs(pl_input="PL9", s07d_pl="PL1", **kw)["pl"] == "PL1", kw
    assert _s07e_inputs(pl_input="", s07d_pl="PL1", plain="approved")["pl"] == "PL1"


def test_no_chat_card_offers_a_pl_field_and_w1_02_s05h_has_no_field():
    """#2569 (vận hành TADS-67787): PL is written at the conclusion (W1-02 step 5), from the use case's
    configuration / conclusion — the chat cards no longer offer a PL field; s07g hands plan_pl only."""
    steps = _w1_01_steps()
    for sid in (PLAIN, WITH_MONITOR):
        assert all(e["name"] != "pl" for e in steps[sid].get("editable_inputs", [])), sid
        assert "(ghi lên Jira ở bước kết luận)" in steps[sid]["payload"]["summary"]
        assert "để trống ô PL" not in steps[sid]["payload"]["summary"]
    decided = {d["as"]: d["expr"] for d in steps["s07g_chat_decided"]["params"]["derivations"]}
    assert decided["pl_hand"] == "cell_text(col['plan_pl'])"
    assert "editable_inputs" not in _w1_02_steps()[CHAT]


def test_chat_decided_is_a_handoff_only_boolean_of_w1_02_the_scanner_never_sets():
    declared = {i["name"]: i for i in _w1_02()["definition"]["inputs"]}["chat_decided"]
    assert declared["type"] == "boolean" and declared["handoff_only"] is True
    assert declared["required"] is False
    # the transition / assign hand-offs (ticket already has a Monitor) are out of scope
    for sid in ("s07f_transition_handoff",):
        assert "chat_decided" not in _w1_01_steps()[sid]["params"]["handoff_inputs"]


# ── W1-02: chat_decided ⇒ s05h replaces s05_approval ────────────────────────────

def _w1_02_vars(**inputs) -> dict:
    vars_ = _run_vars(fields_only=True, ticket_monitor="", **inputs)
    vars_[CHAT] = {"status": "approved"}
    return vars_


def _fires(vars_: dict, *sids: str) -> dict[str, bool | None]:
    steps = _w1_02_steps()
    return {sid: _guard(steps[sid]["guard"], vars_) for sid in sids}


CHAT_BRANCH = ("s05hx_jira_get_issue", "s05hy_monitor_email", "s05hz_actor",
               "s06ha_jira_add_attachment", "s06hb_jira_add_comment", "s06hc_jira_update_issue",
               "s07ha_jira_get_transitions", "s07hb_transition", "s07hc_jira_transition")
OLD_BRANCH = ("s05x_jira_get_issue", "s05y_monitor_email", "s05z_actor",
              "s06a_jira_add_attachment", "s06b_jira_add_comment", "s06c_jira_update_issue",
              "s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")


def test_chat_decided_skips_the_editable_card_and_runs_s05h():
    got = _fires(_w1_02_vars(chat_decided=True), OLD, CHAT, *OLD_BRANCH, *CHAT_BRANCH)
    assert got[OLD] is False and got[CHAT] is True
    assert {s for s in OLD_BRANCH if got[s] is not False} == set()
    assert all(got[s] is not False for s in ("s05hx_jira_get_issue", "s05hz_actor"))


@pytest.mark.parametrize("inputs", [{}, {"chat_decided": False}, {"chat_decided": "false"}])
def test_without_chat_decided_the_card_is_unchanged_and_editable(inputs):
    got = _fires(_w1_02_vars(**inputs), OLD, CHAT, *OLD_BRANCH, *CHAT_BRANCH)
    assert got[OLD] is True and got[CHAT] is False
    assert {s for s in CHAT_BRANCH if got[s] is not False} == set()
    names = [e["name"] if isinstance(e, dict) else e for e in _w1_02_steps()[OLD]["editable_inputs"]]
    assert names == ["monitor", "pl", "epic"]  # #2807: AMS sửa được Epic use case gợi ý


def test_s05h_is_s05_without_the_editable_fields_and_auto_approvable():
    steps = _w1_02_steps()
    old, new = steps[OLD], steps[CHAT]
    assert "editable_inputs" not in new and new["auto_approve_allowed"] is True
    assert "auto_approve_from_parent" not in new
    for key in ("payload", "approver_role", "actor_source", "visible_to_roles", "depends_on"):
        assert new[key] == old[key], key
    assert [s.replace("s05h", "s05") for s in new["on_reject_steps"]] == old["on_reject_steps"]


@pytest.mark.parametrize("lane", [{"transition_only": True}, {"assign_only": True}])
def test_s05h_never_takes_the_other_lanes(lane):
    assert _fires(_w1_02_vars(chat_decided=True, **lane), CHAT)[CHAT] is False


def test_the_chat_lane_is_not_a_conclusion_lane_and_the_pack_passes_the_gate():
    from services.tests.test_ams_w1_02_conclusion_approval import _validate_w1

    _validate_w1()          # every write behind a card its guard implies; reject steps owned once


# ── W1-02: the hand-back to W1-01 after the chat card ───────────────────────────

def _s09(**kw) -> bool | None:
    vars_ = _w1_02_vars(chat_decided=True)
    vars_["s02a_jira_get_issue"] = {**vars_["s02a_jira_get_issue"], "monitor_name": "",
                                    "updated": "2026-11-20T10:00:00.000+0700"}
    vars_["s02e_transform"] = {"rows_derived": [{"fields": {"customfield_11114": MONITOR},
                                                 "monitor_ok": True}]}
    vars_[OLD] = {"skipped": True}
    vars_[CHAT] = {"status": kw.get("card", "approved")}
    vars_["s06c_jira_update_issue"] = {"skipped": True}
    vars_["s06hc_jira_update_issue"] = {"succeeded": kw.get("written", 1), "failed": 0}
    return _guard(_w1_02_steps()["s09_continue_w1_01"]["guard"], vars_)


def test_s09_still_fires_after_the_chat_card_is_approved():
    assert _s09() is True


@pytest.mark.parametrize("kw", [{"card": "rejected"}, {"written": 0}])
def test_s09_does_not_fire_on_a_rejected_card_or_a_failed_write(kw):
    assert not _s09(**kw)


def test_reject_steps_read_the_card_that_was_rejected():
    steps = _w1_02_steps()
    who = steps["s05hr_rejecter"]["inputs"]["rows"][0]["who"]
    assert who == "${s05h_chat_approval.decided_by || ''}"
    assert steps["s05hr_rejecter"]["guard"].startswith("s05h_chat_approval.status == 'rejected'")


# ── W1-01: an image / PDF attachment is not a degrade ───────────────────────────

S01C = "s01c_jira_get_attachment"


def _read_vars(mime: str | None, attachment_id: str | None = "10001") -> dict:
    att = {"id": attachment_id, "mime_type": mime} if attachment_id else None
    return {"s01a_jira_get_issue": {"attachments": [att] if att else []},
            S01C: {"skipped": True, "guard": "x"}}


def _causes(vars_: dict):
    step = _w1_01_steps()[S01C]
    return degrade_causes([step], vars_, vars_=vars_)


@pytest.mark.parametrize("mime", IMAGE_MIMES)
def test_an_image_or_pdf_attachment_does_not_degrade_the_run(mime):
    vars_ = _read_vars(mime)
    step = _w1_01_steps()[S01C]
    assert _guard(step["guard"], vars_) is False        # still skipped: not text
    assert _causes(vars_) == []


def test_no_attachment_still_does_not_degrade():
    assert _causes(_read_vars(None, None)) == []


def test_a_text_attachment_that_was_not_read_still_degrades_with_a_neutral_reason():
    causes = _causes(_read_vars("text/plain"))
    assert len(causes) == 1
    assert "không phải văn bản" not in causes[0][0] and "AMS xem tệp" not in causes[0][0]


def test_the_step_says_the_use_case_step_reads_images():
    title = _w1_01_steps()[S01C]["title"]
    assert "Ảnh/tệp đính kèm sẽ do bước xử lý use case đọc." in title


def test_the_user_text_lint_is_clean():
    import sys
    from pathlib import Path

    scripts = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from pack_lint import lint_pack
    from services.tests._golden_fake_engine import _resolve_usages
    from services.tests.test_ams_2201_w1_01_chat_confirm import _pack

    _, ctx = _resolve_usages()
    found = [f.as_dict() for f in lint_pack(_pack(), ctx) if f.check == "user_text"
             and (WITH_MONITOR in f.where or CHAT in f.where)]
    assert found == []


def test_versions_and_changelog():
    from services.tests.test_ams_2201_w1_01_chat_confirm import _pack

    assert (_w1_01()["version"], _w1_02()["version"]) == ("1.172.1", "2.7.0")  # #3378: W1-02 2.6.0  #2934: W1-02 1.65.0 (câu mẫu AMS dòng 5/6); #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2535: W1-02 1.51.0 (issue_type_to); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2454: W1-02 1.43.2 (reply_greeting); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2443: W1-02 Start Date; #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420: W1-01 1.60.0 (s08d image shrink); #2413 R-11: W1-01 1.59.0; #2411-#2413; #2367 (code in name); #2414: W1-01 1.57.2; #2375: W1-01 1.57.1; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2394 W1-01 1.56.0; #2393 W1-02 1.38.0; #2310: W1-02 1.39.0
    assert any(c.startswith("#2380") and WITH_MONITOR in c for c in _pack()["_comment"])
    assert json.dumps(_pack()).count(CHAT) > 0


def test_s09_guard_reads_a_skipped_s05h_without_error_on_the_scanner_lane():
    """Review lane (``chat_decided`` absent): ``s05h_chat_approval`` is skipped — only the
    engine's skip record, no status — and ``s09`` still fires, in strict mode too."""
    from services.runtime.approval_skip import SKIPPED_OUTPUT
    from services.runtime.specs.guard import eval_guard_strict

    vars_ = _w1_02_vars()
    vars_["s02a_jira_get_issue"] = {**vars_["s02a_jira_get_issue"], "monitor_name": "",
                                    "updated": "2026-11-20T10:00:00.000+0700"}
    vars_["s02e_transform"] = {"rows_derived": [{"fields": {"customfield_11114": MONITOR},
                                                 "monitor_ok": True}]}
    vars_[CHAT] = dict(SKIPPED_OUTPUT)
    vars_[OLD] = {"status": "approved"}
    vars_["s06c_jira_update_issue"] = {"succeeded": 1, "failed": 0}
    vars_["s06hc_jira_update_issue"] = dict(SKIPPED_OUTPUT)
    guard = _w1_02_steps()["s09_continue_w1_01"]["guard"]
    assert _guard(guard, vars_) is True
    assert eval_guard_strict(guard, vars_, raise_with=lambda m, **_: RuntimeError(m)) is True
    vars_[OLD] = {"status": "rejected"}
    assert not _guard(guard, vars_)
