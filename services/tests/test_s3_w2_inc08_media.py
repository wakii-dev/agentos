"""The image/clip entry check of INC-08.1 and INC-11.1: the ticket must carry an image/clip
BEFORE any RSA lookup (INC-08.1: spec ams-inc-08-1-aegis R-14, owner OQ-16 = B; INC-11.1: spec
ams-inc-11-1-aegis R-12, AD-6 — the SAME rule, so one set of tests and a test that the two
expressions never drift). Both workflows stay READ-ONLY. Offline, on the shared golden engine;
the golden cases pin the end-to-end behaviour, this file pins the rule itself (which file names
count), the guards that skip everything downstream, the absence of any write / owner credential
beyond the declared one, and red-on-revert of each piece."""
from __future__ import annotations

import re
from dataclasses import dataclass

import pytest

from services.tests._golden_fake_engine import GoldenEngine, compile_workflows, run_golden
from services.tests._w2_inc032_doubles import doubles as _doubles
from services.tests.test_s3_w2_golden import (
    GOLDEN, INC08, INC08_NO_MEDIA, _cases, _OneAnswer, _pack, _ticket,
)

INC11 = "wf_ams_inc_11_1"
READ, ORDER = "s00a_jira_get_issue", "s01a_get_order_by_order_code"
CHECK = "s00b_media_check"
#: v1.7.0 (R-15): the codes of the run, then the fold of the per-order reads that says why
#: nothing was read (one place for the media / no code / too many codes reasons)
CODES, FOLD = "s00c_order_codes", "s01b_order_list"
HAS_MEDIA = f"{CHECK}.rows_derived.0.has_media"
REASON = ("Ticket chưa có ảnh/clip đính kèm — chưa tra RSA ICT cho đơn {order}. AMS xin Requester "
          "đính kèm ảnh hoặc clip lỗi (jpg, png, heic, webp, mp4, mov) vào ticket rồi chạy lại.")
PAID_ORDER = {"orderCode": "ICT-T-1", "orderStatusName": "Hoàn tất", "totalBill": 700000,
              "payments": [{"paymentCode": "PAY-T-1", "isPayment": True, "total": 700000,
                            "remainingAmount": 0, "methods": []}],
              "omsPayments": [{"paymentCode": "PAY-T-1", "total": 700000}]}
#: INC-11.1 (v2.0.0): the check is the second step of the ticket facts, one row with the Monitor
#: and the ticket code; the RSA VAC read is a one-item for_each over its ``lookup``
INC11_CHECK, INC11_FOLD, INC11_ORDER = "s00b_ticket_facts", "s01b_order_facts", "s01a_get_vaccine_order_by_ticket"
INC11_REASON = ("Ticket chưa có ảnh/clip đính kèm — chưa tra RSA VAC cho đơn {order}. AMS xin Requester "
                "đính kèm ảnh hoặc clip lỗi (jpg, png, heic, webp, mp4, mov) vào ticket rồi chạy lại.")
INC11_NO_MEDIA = ("media_no_attachment_stops", "media_only_pdf_and_xlsx_stops",
                  "media_lookalike_names_stop", "media_then_monitor_then_code_one_reason_only")
INC11_ORDER_ANSWER = {"orderCode": "VAC-T-1", "orderStatusName": "Chờ thanh toán", "payment": 500000,
                      "remainingAmount": 500000, "orderPayments": [
                          {"paymentCode": "PC-T-1", "paymentAmount": 500000, "paymentStatus": 1}]}
INC11_PAYMENT_ANSWER = {"paymentCode": "PC-T-1", "isPayment": False, "total": 500000,
                        "totalRealAmount": 0, "remainingAmount": 500000}


@dataclass(frozen=True)
class Entry:
    """What differs between the two workflows that share the image/clip rule."""

    workflow: str
    tenant: str
    check: str            # the step holding ``has_media`` (derivation 0)
    fold: str             # the first step that is skipped when there is no media
    order_read: str       # the per-order RSA read (for_each)
    reason: str           # the one sentence, ``{order}`` filled
    no_media: tuple[str, ...]   # golden cases whose ticket has no image/clip
    skipped: tuple[str, ...]    # steps with a skip of their own in a no-media run
    usage: frozenset[str]       # servers the workflow calls
    strategies: dict[str, str]  # effective token strategy per server
    items: tuple[tuple[int, int], tuple[int, int]]  # (succeeded, skipped) of the read: media / none
    inputs: dict
    ticket_extra: dict
    #: #2927 (owner 2026-12-09): INC-11.1 needs an ERROR image to go on; a ticket whose media cannot be read (this offline run has no
    #: OCR) is `has_media` all the same but stops at the image gate and asks the Requester (W1-04) — no RSA read
    asks_when_nothing_readable: bool = False


ENTRIES = {
    INC08: Entry(INC08, "fptshop", CHECK, FOLD, ORDER, REASON, INC08_NO_MEDIA,
                 (),   # every step of s01/s03 but the read itself: see _skipped_steps
                 frozenset({"jira-requester-read", "ict-order-read"}),
                 {"jira-requester-read": "runner_pat", "ict-order-read": "item_actor_sso"},  # #2349
                 ((1, 0), (0, 1)),
                 {"issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS",
                  "order_code": "ICT-T-1", "pl": "ICT1"}, {}),
    INC11: Entry(INC11, "long_chau", INC11_CHECK, INC11_FOLD, INC11_ORDER, INC11_REASON,
                 INC11_NO_MEDIA, ("s01b_order_facts", "s02b_payment_facts", "s03a_detect",
                                  "s03b_conclusion", "s03e_ticket_text", "s03f_evidence", "s03c_handoff"),
                 frozenset({"jira-requester-read", "jira-files", "vac-order-read", "lc-payment-read"}),
                 {"jira-requester-read": "skill_owner_secret", "jira-files": "skill_owner_secret",
                  "vac-order-read": "item_actor_sso", "lc-payment-read": "item_actor_sso"},
                 ((1, 0), (0, 0)),   # an empty lookup list is a success with 0 items, not a skip
                 {"issue_key": "VADS-9301", "issue_type": "Incident", "project_key": "VADS",
                  "order_code": "VAC-T-1", "ticket_code": "TK-T-1"},
                 {"monitor_email": "monitor.mau11@mock.example"}, True),
}
BOTH = pytest.mark.parametrize("entry", list(ENTRIES.values()), ids=list(ENTRIES))


class _ByTool(_OneAnswer):
    """INC-11.1 reads three different tools: the ticket, the order, the payment."""

    def __init__(self, ticket: dict) -> None:
        super().__init__({}, ticket)

    def run(self, _server, tool, *_a, **_kw) -> dict:
        return {"jira_get_issue": self.ticket, "getVaccineOrderByTicket": INC11_ORDER_ANSWER,
                "getPaymentHistory": INC11_PAYMENT_ANSWER}.get(tool, self.answer)


def _run(entry: Entry, filenames: tuple[str, ...]) -> dict:
    """One run of the workflow on the fake engine; its ticket carries ``filenames``."""
    ticket = {**_ticket(*filenames), **entry.ticket_extra}
    answers = (_OneAnswer(PAID_ORDER, ticket) if entry.workflow == INC08 else _ByTool(ticket))
    engine = GoldenEngine(compile_workflows(_pack(), entry.tenant), answers, tenant=entry.tenant)
    engine._start({"workflow_id": f"{entry.workflow}.{entry.tenant}", "inputs": entry.inputs},
                  "finance.lead")
    (run,) = engine.runs.values()
    return run


def _skipped_steps(entry: Entry, done: dict[str, str]) -> list[str]:
    """The steps a no-media run skips: INC-08.1 every s01/s03 step but its own read; INC-11.1 the
    fold and everything after it (its read is a for_each over an EMPTY lookup: 0 items)."""
    if entry.workflow == INC08:
        return [s for s in done if s.startswith(("s01", "s03")) and s != entry.order_read]
    return list(entry.skipped)


@pytest.mark.parametrize(("filenames", "media"), [
    ((), False),
    (("bien-ban.pdf",), False),
    (("bien-ban.pdf", "bao-cao.xlsx"), False),
    (("anh-loi-jpg",), False),                 # a name that ends in the letters, no extension
    (("png",), False),
    (("ghi-chu.jpg.txt",), False),             # the LAST extension decides
    (("anh.jpg.pdf",), False),
    (("nhac.mp3", "hinh.gif", "ban-ve.svg"), False),
    (("ANH-LOI.JPG",), True),                  # case-insensitive
    (("anh.jpeg",), True),
    (("anh.PNG",), True),
    (("anh.HEIC",), True),
    (("anh.webp",), True),
    (("clip.mp4",), True),
    (("clip.MOV",), True),
    (("bien-ban.pdf", "clip.mov"), True),      # one media file among documents is enough
    (("ảnh lỗi đơn hàng.png",), True),
])
@BOTH
def test_only_an_image_or_clip_extension_counts_as_media(entry, filenames, media):
    """The rule, through the whole engine: has_media is a real bool; media ⇒ the run goes on
    and succeeds; no media ⇒ it ends at once, degraded, with the RSA lookup skipped."""
    run = _run(entry, filenames)
    has_media = run["outputs"][entry.check]["rows_derived"]["records"][0]["has_media"]
    assert has_media is media
    goes_on = media and not entry.asks_when_nothing_readable
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert steps[READ] == "succeeded" and steps[entry.fold] == ("succeeded" if goes_on else "skipped")
    # the read runs once per order code (for_each): with no image/clip its item is skipped
    # (INC-08.1) or there is no item at all (INC-11.1: an empty lookup list)
    read = run["outputs"][entry.order_read]
    assert (read["succeeded"], read["skipped"]) == entry.items[0 if goes_on else 1]
    assert run["status"] == ("succeeded" if goes_on else "degraded"), run["error"]
    assert run["approvals"] == []  # nothing waits for a person, in either case
    if not media:
        assert run["error"] == entry.reason.format(order=entry.inputs["order_code"])
    elif not goes_on:  # INC-11.1 #2927: media that cannot be read is no error image ⇒ asks the Requester, no RSA read
        assert steps["s00e_image_reply"] == "succeeded" and "chưa tra RSA VAC" in run["error"]


def test_the_two_workflows_apply_the_very_same_image_clip_rule():
    """INC-11.1 R-12 / AD-6: ONE rule for W2 (AMS asks the Requester the same thing). The
    regular expression of ``has_media`` and the list of extensions in the sentence are the same
    text in both workflows; change one and this goes red until the other follows."""
    def expr(wf_id: str, step_id: str) -> str:
        wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
        step = next(s for s in wf["definition"]["steps"] if s["id"] == step_id)
        return step["params"]["derivations"][0]["expr"]

    a, b = expr(INC08, CHECK), expr(INC11, INC11_CHECK)
    assert a == b
    assert "(?i)" in a and a.count("jpe?g|png|heic|webp|mp4|mov") == 1 and a.endswith("$') for a in (col['ticket_attachments'] or []) if a])")
    for reason in (REASON, INC11_REASON):
        assert "(jpg, png, heic, webp, mp4, mov)" in reason


def test_the_entry_guard_skips_the_lookup_and_the_reason_is_said_once():
    steps = {s["id"]: s for s in _pack()["workflows"][
        [w["id"] for w in _pack()["workflows"]].index(INC08)]["definition"]["steps"]}
    assert steps[ORDER]["guard"] == HAS_MEDIA and steps[ORDER]["depends_on"] == [CODES]
    assert steps[CODES]["depends_on"] == [CHECK]
    assert steps[CHECK]["depends_on"] == [READ] and steps[READ]["depends_on"] == []
    # one sentence, in words: the media reason (a `cases` entry of the fold, so the codes are
    # filled); the per-item read declares none, the payment fold stays silent on it
    assert "degrade_when_skipped" not in steps[ORDER]
    case = steps[FOLD]["degrade_when_skipped"]["cases"][0]
    assert case["when"] == f"not {HAS_MEDIA}"
    assert case["reason"] == REASON.replace("đơn {order}",
                                            "${" + CODES + ".rows_derived.0.codes_phrase}")
    assert steps["s01d_payments"]["degrade_when_skipped"]["unless"].startswith(
        f"not {HAS_MEDIA} or ")


def test_inc11_entry_check_is_one_go_flag_and_one_reason_in_the_fold():
    """INC-11.1: the media rule and the Monitor are ONE ``go`` flag with ONE ``stop_reason`` (image/clip first,
    AD-12) computed at ``s00b`` (#2848: the ticket code is no longer a stop); the read is a for_each over
    the ``lookup`` it leaves empty when ``go`` is 0, and the fold says the reason once."""
    steps = {s["id"]: s for s in next(w for w in _pack()["workflows"]
                                      if w["id"] == INC11)["definition"]["steps"]}
    facts = f"{INC11_CHECK}.rows_derived.0"
    assert steps[INC11_CHECK]["depends_on"] == [READ] and steps[READ]["depends_on"] == []
    derived = {d["as"]: d["expr"] for d in steps[INC11_CHECK]["params"]["derivations"]}
    assert derived["go"] == "1 if col['has_media'] and col['has_monitor'] == 1 else 0"
    assert derived["lookup"].endswith("if col['go'] == 1 and col['has_ticket_code'] == 1 else []")  # by ticket
    assert derived["lookup_code"].endswith("if col['go'] == 1 and col['has_ticket_code'] == 0 else []")  # by code (#2848)
    # the image/clip reason is the FIRST branch of the one sentence (AD-12)
    assert derived["stop_reason"].index("not col['has_media']") < derived["stop_reason"].index(
        "Ticket chưa có Monitor")  # #2848: the Monitor is the last branch (no ticket-code branch any more)
    assert "mã phiếu khám" not in derived["stop_reason"]
    # #2700: the RSA lookup follows the image gate, which passes the lookup through (or empties it)
    assert steps[INC11_ORDER]["for_each"]["over"] == "${s00d_image_gate.rows_derived.0.lookup}"
    by_code = "s01a2_get_vaccine_order_by_code"
    assert steps[INC11_FOLD]["guard"] == (
        f"{facts}.go == 1 and ({INC11_ORDER}.items.0.orderCode or {by_code}.items.0.orderCode)")
    cases = steps[INC11_FOLD]["degrade_when_skipped"]["cases"]
    assert cases[0] == {"when": f"{facts}.go != 1", "reason": "${" + facts + ".stop_reason}"}
    assert steps[INC11_ORDER]["for_each"]["on_item_error"] == "continue"
    # #2700: a blocked image (verdict clear) is its own reason, so "order not found" never says it
    gate = "s00d_image_gate.rows_derived.0"
    assert [c["when"] for c in cases[1:]] == [
        f"{gate}.verdict == 'clear'",
        f"{facts}.go == 1 and ({INC11_ORDER}.failed > 0 or {by_code}.failed > 0)",
        f"{facts}.go == 1 and {facts}.has_ticket_code == 1 and not {INC11_ORDER}.items.0.orderCode"
        f" and not {INC11_ORDER}.failed and {gate}.verdict != 'clear'",
        f"{facts}.go == 1 and {facts}.has_ticket_code == 0 and not {by_code}.items.0.orderCode"
        f" and not {by_code}.failed and {gate}.verdict != 'clear'",
    ]
    assert "degrade_when_skipped" not in steps[INC11_ORDER]  # an empty for_each is a success


@BOTH
def test_the_workflow_stays_read_only_and_calls_only_the_declared_servers(entry):
    """Read-only (no comment, no approval, no Jira write). INC-08.1: the ticket is read with the
    PAT of the person who runs (runner_pat), the order with their SSO token (user) - so no
    ``skill_owner_secret`` usage gates publishing. INC-11.1 (AD-8/AD-10): the ticket with the
    OWNER's credential (an automatic hand-over has no runner), the order and the payment as the
    ticket's Monitor (item_actor_sso)."""
    from services.runtime.tools.mcp_credentials_resolve import definition_usages

    pack = _pack()
    compiled = compile_workflows(pack, entry.tenant)[f"{entry.workflow}.{entry.tenant}"].definition
    assert all(s.get("type") != "approval" for s in compiled["steps"])
    calls = [s["inputs"] for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert {c["compiled_effects"] for c in calls} == {"read"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    used = {u["server_key"] for u in definition_usages(compiled)}
    assert used == entry.usage
    override = compiled.get("mcp_server_strategies") or {}
    assert {k: override.get(k, servers[k]["token_strategy"]) for k in used} == entry.strategies
    assert servers["jira-requester-read"]["allow_tools"] == ["jira_get_issue"]
    assert servers["jira-requester-read"]["delegation_level"] == "L0"
    # origin/ci's tool list of the comment server is untouched
    assert servers["jira-confluence"]["allow_tools"] == ["jira_add_comment", "jira_get_attachment"]


def test_inc08_reads_the_order_codes_off_the_ticket_it_already_read():
    # s00c reads the order codes off the ticket already read: deterministic, no call of its own
    compiled = compile_workflows(_pack(), "fptshop")[f"{INC08}.fptshop"].definition
    assert next(s for s in compiled["steps"] if s["id"] == CODES).get("activity") != "mcp_call"


def _golden_run(entry: Entry, tmp_path):
    with pytest.MonkeyPatch.context() as mp:  # #2700: INC-11.1 reads the pictures (OCR + vision doubles)
        return run_golden(GOLDEN / f"{entry.workflow}.jsonl", tmp_path,
                          compile_workflows(_pack(), entry.tenant), tenant=entry.tenant,
                          **_doubles(mp, entry.workflow))


@pytest.mark.parametrize(("workflow", "case_id"), [(INC08, c) for c in INC08_NO_MEDIA]
                         + [(INC11, c) for c in INC11_NO_MEDIA])
def test_no_media_runs_call_no_rsa_step_write_nothing_and_say_one_reason(tmp_path, workflow, case_id):
    entry = ENTRIES[workflow]
    code, _scores, engine = _golden_run(entry, tmp_path)
    assert code == 0
    index = list(_cases(workflow)).index(case_id)
    run = list(engine.runs.values())[index]
    order = _cases(workflow)[case_id]["trigger"]["inputs"]["order_code"]
    assert run["status"] == "degraded" and run["error"] == entry.reason.format(order=order)
    assert "Không tìm thấy đơn" not in run["error"] and " · " not in run["error"]
    done = {s["step_id"]: s["status"] for s in run["steps"]}
    assert done[READ] == done[entry.check] == "succeeded"
    assert all(done[s] == "skipped" for s in _skipped_steps(entry, done))
    assert run["outputs"][entry.order_read]["succeeded"] == 0  # no RSA call
    assert run["approvals"] == []  # no card, no write: the golden pins calls.* = 0 and writes = 0


def _golden_failures(tmp_path, entry: Entry, mutate) -> tuple[int, set[str]]:
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == entry.workflow)
    mutate({s["id"]: s for s in wf["definition"]["steps"]}, entry)
    with pytest.MonkeyPatch.context() as mp:
        code, scores, _ = run_golden(GOLDEN / f"{entry.workflow}.jsonl", tmp_path,
                                     compile_workflows(pack, entry.tenant), tenant=entry.tenant,
                                     **_doubles(mp, entry.workflow))
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}


def _no_entry_guard(steps: dict, entry: Entry) -> None:
    """Reverted: the RSA lookup no longer waits for the media check (INC-08.1: its read;
    INC-11.1: the fold that says the reason)."""
    steps[entry.order_read if entry.workflow == INC08 else entry.fold].pop("guard")


def _everything_is_media(steps: dict, entry: Entry) -> None:
    steps[entry.check]["params"]["derivations"][0]["expr"] = "True"


def _documents_count(steps: dict, entry: Entry) -> None:
    expr = steps[entry.check]["params"]["derivations"][0]["expr"]
    steps[entry.check]["params"]["derivations"][0]["expr"] = expr.replace("mov)", "mov|pdf|xlsx)")


def _case_sensitive(steps: dict, entry: Entry) -> None:
    expr = steps[entry.check]["params"]["derivations"][0]["expr"]
    steps[entry.check]["params"]["derivations"][0]["expr"] = expr.replace("(?i)", "")


_UPPER = {INC08: "uppercase_jpg_continues", INC11: "media_uppercase_jpg_runs"}
_PDF = {INC08: "only_pdf_and_xlsx_asks_for_media", INC11: "media_only_pdf_and_xlsx_stops"}


@pytest.mark.parametrize("mutate", [_no_entry_guard, _everything_is_media, _documents_count,
                                    _case_sensitive])
@BOTH
def test_the_golden_is_red_when_a_piece_of_the_entry_check_is_reverted(tmp_path, entry, mutate):
    """Red-on-revert: each mutation breaks exactly the cases that pin it (and exits 1)."""
    red = {_no_entry_guard: set(entry.no_media), _everything_is_media: set(entry.no_media),
           _documents_count: {_PDF[entry.workflow]},
           _case_sensitive: {_UPPER[entry.workflow]}}[mutate]
    code, failed = _golden_failures(tmp_path, entry, mutate)
    assert code == 1
    assert red <= failed, failed


@BOTH
def test_the_golden_declares_the_ticket_it_runs_on_in_every_case(entry):
    """Every case seeds the jira-requester-read mock with a ticket of its own issue_key, so
    the entry check never leans on the fixture default (which has a png)."""
    media = re.compile(r"(?i)\.(jpe?g|png|heic|webp|mp4|mov)$")
    for cid, case in _cases(entry.workflow).items():
        (record,) = case["mock"]["records"]["jira-requester-read"]
        assert record["key"] == case["trigger"]["inputs"]["issue_key"], cid
        names = [a["filename"] for a in record["outputs"]["jira_get_issue"]["attachments"]]
        assert any(media.search(n) for n in names) is (cid not in entry.no_media), (cid, names)
