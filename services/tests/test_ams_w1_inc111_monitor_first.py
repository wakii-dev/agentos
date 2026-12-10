"""INC-11.1 in W1-01 (spec ams-inc-11-1-aegis R-13, OQ-16; #2091): the Monitor comes FIRST, like
INC-03.1 (#2000) and INC-15.1 (#2065) — a ticket of VADS · INC-11.1 without a Monitor goes to W1-02
(Monitor only, no PL / Assignee: ``monitor_only``) and only a ticket that already has one goes
straight to ``wf_ams_inc_11_1``, which reads as the Monitor and stops without one.

VADS, not TADS (2026-11-17, spec Pass 4): the real INC-11.1 tickets (Pay_Core.0090x on RSA VAC) are
in Jira project VADS (e.g. VADS-34224, VADS-34248); OQ-16 had assumed TADS. ``s07d_fields`` keys
``monitor_only`` by (project, use case), so with the TADS row a real VADS ticket without a Monitor
took the "no PL/Epic configuration" detour instead of Monitor-only — pinned below, red on revert.

What the single ``VADS · INC-11.1`` row does to OTHER projects is pinned too: an INC-11.1 ticket
of another project also goes Monitor-first, with the note that no PL / Epic is configured for it
(nothing is written) — exactly what INC-03.1 does in a project without its row. #2332: ``applies``
is "the use case has a route", so the Monitor gate no longer depends on the row at all.

Helpers of test_ams_w1_inc031_monitor_first.py (the same ``s07d_fields`` evaluation). Offline."""
from __future__ import annotations

import pytest

from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard, _steps, _table

ROUTE = "wf_ams_inc_11_1"
KEYS = ("applies", "monitor_only", "assignee_from_monitor", "pl", "epic", "assignee")


def _without_inc_11_1() -> list[dict]:
    return [r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] != "INC-11.1"]


def _decision(fields: dict, project: str = "VADS") -> tuple[bool | None, bool | None]:
    """(W1-02 first, straight to the use case) for one evaluated ``s07d_fields`` row."""
    steps = _steps()
    vars_ = {"s07d_fields": {"rows_derived": [fields]},
             "s07b_route": {"rows_mapped": [{"workflow_id": ROUTE}]},
             "s07a_project_key": {"rows_derived": [{"project_key": project}]},
             "s03_evaluator": {"verdict": {"blocked": 0}}}
    return (_guard(steps["s07e_fields_handoff"]["guard"], vars_),
            _guard(steps["s07c_exam_action"]["guard"], vars_))


def test_the_vads_inc_11_1_row_is_monitor_only_with_nothing_to_write():
    table = _table("ams_use_case_fields")
    rows = [r for r in table["rows"] if r["use_case"] == "INC-11.1"]
    assert rows == [{"project": "VADS", "use_case": "INC-11.1", "pl": "", "epic": "",
                     "assignee": "", "monitor_only": True,
                     "monitor_ams_required": False}]  # #2218: only INC-15.1 sets it


def test_vads_inc_11_1_without_a_monitor_goes_to_w1_02_first_and_with_one_straight_on():
    nomon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert {k: nomon[k] for k in KEYS} == {
        "applies": 1, "monitor_only": True, "assignee_from_monitor": False,
        "pl": "", "epic": "", "assignee": ""}
    assert nomon["fields_note"] == "" and nomon["monitor"] == ""
    assert _decision(nomon) == (True, False)            # W1-02 first (Monitor only)
    with_mon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE,
                       ticket_monitor="66096")
    assert (with_mon["monitor"], with_mon["monitor_only"], with_mon["assignee"]) == (
        "66096", True, "")
    assert _decision(with_mon) == (False, True)         # straight to wf_ams_inc_11_1


def test_without_the_row_the_monitor_gate_still_runs_only_monitor_only_is_lost():
    """#2332 (spec ams-use-case-contract R-1, B 2026-11-19): ``applies`` = the use case has a
    route, so with the row removed INC-11.1 still goes Monitor-first (was: ran at once whatever
    the Monitor). The row only supplies ``monitor_only`` / PL / Epic."""
    nomon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE,
                    ticket_monitor="", fields_cfg=_without_inc_11_1())
    assert (nomon["applies"], nomon["monitor_only"], nomon["pl"], nomon["epic"]) == (
        1, False, "", "")
    assert nomon["fields_note"] == "chưa có cấu hình PL/Epic cho project VADS — không ghi PL, Epic"
    assert _decision(nomon) == (True, False)            # W1-02 first
    with_mon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE,
                       ticket_monitor="66096", fields_cfg=_without_inc_11_1())
    assert with_mon["applies"] == 1 and _decision(with_mon) == (False, True)


@pytest.mark.parametrize("project", ["FADS", "LADS"])
def test_another_project_now_takes_the_monitor_first_detour_like_inc_03_1(project):
    """Pinned CHANGE: the table keys the PL / Epic by (project, use case) but ``applies`` only by
    route (#2332; was: by use case), so INC-11.1 of another project goes to W1-02 first when it has no Monitor, with
    the note that it has no PL / Epic configuration (none is written, ``monitor_only`` False
    there) — the very same outcome INC-03.1 has in that project today."""
    nomon = _fields(project_key=project, use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert (nomon["applies"], nomon["monitor_only"], nomon["pl"], nomon["epic"]) == (
        1, False, "", "")
    assert nomon["fields_note"] == (
        f"chưa có cấu hình PL/Epic cho project {project} — không ghi PL, Epic")
    assert _decision(nomon, project) == (True, False)
    sibling = _fields(project_key=project, use_case="INC-03.1", route="wf_ams_inc_03_1",
                      ticket_monitor="")
    assert {k: nomon[k] for k in KEYS} == {k: sibling[k] for k in KEYS}
    assert nomon["fields_note"] == sibling["fields_note"]
    # With a Monitor the Vaccine check runs for ANY project routed to INC-11.1 (review of
    # #2091: scoped to VADS, such a ticket was handed to nothing and left unprocessed).
    with_mon = _fields(project_key=project, use_case="INC-11.1", route=ROUTE,
                       ticket_monitor="66096")
    assert _decision(with_mon, project) == (False, True)


def test_a_real_vads_ticket_is_monitor_only_and_a_tads_one_is_not():
    """OQ-16 (Pass 4): the row's project is the real tickets' project. Red when the row goes back
    to TADS: a VADS INC-11.1 ticket without a Monitor would get ``monitor_only`` False and the
    "no PL/Epic configuration" note instead of the Monitor-only hand-off."""
    vads = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert (vads["monitor_only"], vads["fields_note"]) == (True, "")
    tads = _fields(project_key="TADS", use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert (tads["applies"], tads["monitor_only"]) == (1, False)
    assert tads["fields_note"] == (
        "chưa có cấu hình PL/Epic cho project TADS — không ghi PL, Epic")


@pytest.mark.parametrize(("project", "title", "explicit", "expected"), [
    ("VADS", "Hoàn tất đơn báo Pay_Core.00907, kiểm isPayment", "", "INC-11.1"),
    ("VADS", "Hoàn tất đơn báo 00908, kiểm isPayment", "", "INC-11.1"),
    ("VADS", "Hoàn tất đơn báo Pay_Core.0090x, kiểm isPayment", "", "INC-11.1"),
    ("FADS", "Hoàn tất đơn báo đã được ghi nhận thanh toán bằng phương thức đã chọn", "", "INC-08.1"),
    ("VADS", "Pay_Core.00901 khi hoàn tất đơn, isPayment đã được ghi nhận thanh toán "
             "bằng phương thức đã chọn", "", "INC-11.1"),
    ("VADS", "Hoàn tất đơn báo Pay_Core.009071, kiểm isPayment", "", "INC-08.1"),
    ("FADS", "Hoàn tất đơn báo 00907, kiểm isPayment", "", "INC-08.1"),
    ("VADS", "Hoàn tất đơn báo Pay_Core.00907, kiểm isPayment", "inc 8.1", "INC-08.1"),
])
def test_inc111_keyword_routing(project, title, explicit, expected):
    from services.tests.test_s1_w1_pack import _w1_01_route

    assert _w1_01_route(title, _table("ams_use_case_keywords")["rows"],
                        project=project, use_case_code=explicit) == expected


def test_inc111_requires_an_order_and_media_and_reads_the_exam_code_without_requiring_it():
    """#2848: the examination ticket code is OPTIONAL (tier ``optional``): the row stays — W1 still extracts the code — but a
    ticket without it is no longer asked for it (W2 reads the order by its code then)."""
    rows = [r for r in _table("ams_required_fields")["rows"] if r["use_case"] == "INC-11.1"]
    assert {r["field"] for r in rows} == {"order_code", "ticket_code", "media"}
    assert {r["field"]: r["tier"] for r in rows} == {"order_code": "", "media": "", "ticket_code": "optional"}


def test_exam_handoff_waits_for_the_order_code_and_asks_once_the_ticket_code_is_optional():
    """#2848: the ticket asks for the order code and the media only; the exam ticket code (``tier = optional``) is never asked
    and never waited for — with it W2 reads by ticket, without it by order code (hand-off payload below)."""
    import re

    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.triggers.handoff_options import OPTION_KEYS
    from services.runtime.specs.expr_text import _fold_text
    from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs
    from services.runtime.triggers.workflows import handoff_payload
    from services.runtime.workflow_resolve import _resolve
    from services.tests._pack_step_params import resolved_spec
    from services.tests.test_ams_2077_sr223_routing import _derived
    from services.tests.test_ams_2333_required_data import IMG, _library, _run
    from services.tests.test_s3_w2_inc11 import _pack, _workflow

    library = _library()
    steps = _steps()
    exam = steps["s07c_exam_action"]
    normal = steps["s07c_action"]
    assert exam["depends_on"] == normal["depends_on"]
    assert ROUTE not in normal["params"]["allowed_targets"]
    inc08 = next(w["definition"] for w in _pack()["workflows"] if w["id"] == "wf_ams_inc_08_1")
    with pytest.raises(SpawnRefused, match="ticket_code"):
        check_declared_inputs(inc08, {"ticket_code": None})
    for option in (*OPTION_KEYS, "item_key", "item_version"):
        assert exam["params"].get(option) == normal["params"].get(option)
    compiled = compile_handoff_step({**exam, "config": {"skill_spec": resolved_spec(exam)}})

    first = _run(library, "INC-11.1", project="VADS", attachments=IMG)
    question = first["s05a_ask_text"]["rows_derived"][0]["body"]
    # One ask per missing field (VADS-34959): the order code is named once, the media already attached is not
    # asked for, and the exam ticket code is NOT asked for (#2848).
    assert question.count("thiếu Mã đơn hàng") == 1 and "Mã phiếu khám" not in question
    assert "ảnh hoặc đoạn phim" not in question
    assert _guard(exam["guard"], first) is False
    assert _guard(steps["s05_jira_add_comment"]["guard"], first) is True
    folded = _fold_text(question)
    # TADS-68538: only a text row's pattern is a regex (an image row's pattern is a minimum image count)
    patterns = [row["pattern"] for row in _table("ams_required_fields")["rows"]
                if row["pattern"] and row["source"] == "text"]
    assert not [match.group() for pattern in patterns for text in (question, folded)
                if (match := re.search(pattern, text)) and match.group()]
    # A keyword row matches only when every condition matches. The generic «đơn»
    # component of SR-23.1 still needs the employee-action phrase in the same row.
    for project in ("VADS", "FADS", "TADS"):
        assert _derived(f"{project}-1", question)["kw_hit_rules"] == []

    # the ask is not posted again on the next scan
    again = _run(library, "INC-11.1", project="VADS", comments=[{"body": question}], attachments=IMG)
    assert again["s05a_ask_text"]["rows_derived"][0]["body"] == question
    assert again["s05a_ask_text"]["rows_derived"][0]["posted_before"] == 1
    assert _guard(steps["s05_jira_add_comment"]["guard"], again) is False

    for text in ("Mã đơn hàng: VAc__One-01", ""):
        comments = [{"body": question}]
        if not text:
            comments.append({"body": "Mã đơn hàng: VAc__One-01"})
        # the order code alone is enough: nothing is asked, the ticket goes straight to W2 …
        complete = _run(library, "INC-11.1", project="VADS", text=text, comments=comments, attachments=IMG)
        assert complete["s03r_required_values"]["rows_derived"][0]["missing_text"] == ""
        assert _guard(exam["guard"], complete) is True
        assert _guard(normal["guard"], complete) is False
        assert _guard(steps["s05_jira_add_comment"]["guard"], complete) is False
        complete["s03v_requester_version"] = {"rows_derived": [{"version": "requester-content"}]}
        complete["s07b_route"]["rows_mapped"][0]["concludes"] = True
        resolved = _resolve(compiled["inputs"], complete, fail_loud=True)
        payload = handoff_payload(compiled, resolved, run_id="offline")
        target = _workflow()["definition"]
        check_declared_inputs(target, payload["inputs"])
        assert payload["target_workflow"] == ROUTE
        assert payload["item_version"] == "requester-content"
        assert not payload["inputs"].get("ticket_code")  # no code on the ticket ⇒ none handed over (W2 reads by order code)
        assert payload["inputs"] == {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Incident",
                                     "order_code": "VAc__One-01", **({"ticket_code": ""} if "ticket_code" in payload["inputs"] else {}),
                                     **({"order_codes": None} if "order_codes" in payload["inputs"] else {})}  # #3018: one code ⇒ no list

        # … and the exam ticket code, when the requester gives one, is still extracted and handed over
        comments.append({"body": "Mã phiếu khám | KhAm_09"})
        with_code = _run(library, "INC-11.1", project="VADS", text=text, comments=comments, attachments=IMG)
        assert _guard(exam["guard"], with_code) is True
        with_code["s03v_requester_version"] = {"rows_derived": [{"version": "requester-content"}]}
        with_code["s07b_route"]["rows_mapped"][0]["concludes"] = True
        payload = handoff_payload(compiled, _resolve(compiled["inputs"], with_code, fail_loud=True), run_id="offline")
        check_declared_inputs(target, payload["inputs"])
        assert payload["inputs"] == {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Incident",
                                     "order_code": "VAc__One-01", "ticket_code": "KhAm_09", "order_codes": None}  # #3018


def test_exam_handoff_serves_any_project_and_reads_jira_bold_labels():
    """Review of #2091: (1) an INC-11.1 ticket outside VADS (routed by its explicit code) is
    handed to the Vaccine check too — before, neither hand-off step fired and the ticket was
    left unprocessed; (2) Jira bold with the colon INSIDE the bold («**Mã đơn hàng:** …») is
    read like the plain label. Red when either fix is reverted."""
    from services.tests.test_ams_2333_required_data import IMG, _library, _run

    steps = _steps()
    text = "**Mã đơn hàng:** VAc__One-01\n**Mã phiếu khám:** KhAm_09"
    for project in ("TADS", "VADS"):
        state = _run(_library(), "INC-11.1", project=project, text=text, attachments=IMG)
        row = state["s03r_required_values"]["rows_derived"][0]
        assert row["matches"][0] == ["VAc__One-01"] and "KhAm_09" in str(row["matches"]), project
        assert _guard(steps["s07c_exam_action"]["guard"], state) is True, project
        assert _guard(steps["s07c_action"]["guard"], state) is False, project


def test_exam_handoff_ignores_automated_comments_and_never_guesses_between_conflicting_codes():
    """#2848: a ticket code that cannot be read (a robot's own comment, two different codes) is no longer a block — the code is
    '' (never a guess) and the ticket goes to W2, which reads the order by its code."""
    from services.tests.test_ams_2333_required_data import IMG, _library, _run

    library = _library()
    exam = _steps()["s07c_exam_action"]
    created = "2026-11-28T10:00:00.000000Z"
    requester = [{"body": "Mã phiếu khám: EXAM-01"}]
    cases = (
        (requester * 2, [], "EXAM-01"),
        (requester + [{"body": "Mã phiếu khám: EXAM-02"}], [], ""),
        ([{**requester[0], "created": created}], [{"created": created}], ""),
    )
    for comments, ledger, ticket_code in cases:
        state = _run(library, "INC-11.1", project="VADS", comments=comments, agent_comment_times=ledger,
                     extracted={"order_code": "Attached-01"}, attachments=IMG)
        assert _guard(exam["guard"], state) is True
        values = state["s03r_required_values"]["rows_derived"][0]["values"]
        assert values["order_code"] == "Attached-01"
        assert values["ticket_code"] == ticket_code

    other = _run(library, "INC-08.1", project="FADS", text="Đơn 99000000000000000000901 lỗi", attachments=IMG)
    assert _guard(_steps()["s07c_action"]["guard"], other) is True
    assert _guard(exam["guard"], other) is False
    assert "ticket_code" not in _steps()["s07c_action"]["params"]["handoff_inputs"]


def test_a_ticket_without_media_is_asked_for_the_error_screenshot():
    """#2805 (VADS-35171, owner 2026-12-08): the INC-11.1 media ask names the error screenshot
    (the Pay_Core popup), not "ảnh hoặc đoạn phim ghi lại sự cố". Red on revert of the ask."""
    from services.tests.test_ams_2333_required_data import _library, _run

    text = "Mã đơn hàng: VAc__One-01\nMã phiếu khám: KhAm_09"
    state = _run(_library(), "INC-11.1", project="VADS", text=text)
    question = state["s05a_ask_text"]["rows_derived"][0]["body"]
    assert "thiếu hình ảnh báo lỗi (ảnh chụp màn hình có thông báo lỗi khi thanh toán" in question
    assert "ảnh hoặc đoạn phim" not in question
    assert "Mã đơn hàng" not in question and "Mã phiếu khám" not in question
    assert _guard(_steps()["s05_jira_add_comment"]["guard"], state) is True
