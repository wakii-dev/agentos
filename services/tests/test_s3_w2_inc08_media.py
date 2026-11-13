"""INC-08.1 entry check: the ticket must carry an image/clip BEFORE any RSA ICT lookup
(spec ams-inc-08-1-aegis R-14; owner OQ-16 = B: the workflow stays READ-ONLY). Offline, on the
shared golden engine; the golden cases pin the end-to-end behaviour, this file pins the rule
itself (which file names count), the guards that skip everything downstream, the absence of
any write / owner credential, and red-on-revert of each piece."""
from __future__ import annotations

import re

import pytest

from services.tests._golden_fake_engine import GoldenEngine, compile_workflows, run_golden
from services.tests.test_s3_w2_golden import (
    GOLDEN, INC08, INC08_NO_MEDIA, _cases, _OneAnswer, _pack, _ticket,
)

CHECK, READ, ORDER = "s00b_media_check", "s00a_jira_get_issue", "s01a_get_order_by_order_code"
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


def _run(filenames: tuple[str, ...]) -> dict:
    """One INC-08.1 run on the fake engine; its ticket carries ``filenames``."""
    engine = GoldenEngine(compile_workflows(_pack(), "fptshop"),
                          _OneAnswer(PAID_ORDER, _ticket(*filenames)), tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS",
        "order_code": "ICT-T-1", "pl": "ICT1"}}, "finance.lead")
    (run,) = engine.runs.values()
    return run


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
def test_only_an_image_or_clip_extension_counts_as_media(filenames, media):
    """The rule, through the whole engine: has_media is a real bool; media ⇒ the run goes on
    and succeeds; no media ⇒ it ends at once, degraded, with the RSA lookup skipped."""
    run = _run(filenames)
    has_media = run["outputs"][CHECK]["rows_derived"]["records"][0]["has_media"]
    assert has_media is media
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert steps[READ] == "succeeded" and steps[FOLD] == ("succeeded" if media else "skipped")
    # the read runs once per order code (for_each): with no image/clip its item is skipped
    read = run["outputs"][ORDER]
    assert (read["succeeded"], read["skipped"]) == ((1, 0) if media else (0, 1))
    assert run["status"] == ("succeeded" if media else "degraded"), run["error"]
    assert run["approvals"] == []  # nothing waits for a person, in either case
    if not media:
        assert run["error"] == REASON.format(order="ICT-T-1")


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


def test_the_workflow_stays_read_only_and_needs_no_owner_credential():
    """Owner OQ-16 = B: no comment, no approval, no Jira write; the ticket is read with the
    PAT of the person who runs (runner_pat), the order with their SSO token (user) - so no
    ``skill_owner_secret`` usage gates publishing."""
    from services.runtime.tools.mcp_credentials_resolve import definition_usages

    pack = _pack()
    compiled = compile_workflows(pack, "fptshop")[f"{INC08}.fptshop"].definition
    assert all(s.get("type") != "approval" for s in compiled["steps"])
    # s00c reads the order codes off the ticket already read: deterministic, no call of its own
    assert next(s for s in compiled["steps"] if s["id"] == CODES).get("activity") != "mcp_call"
    calls = [s["inputs"] for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert {c["compiled_effects"] for c in calls} == {"read"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    used = {u["server_key"] for u in definition_usages(compiled)}
    assert used == {"jira-requester-read", "ict-order-read"}
    assert {servers[k]["token_strategy"] for k in used} == {"runner_pat", "user"}
    assert servers["jira-requester-read"]["allow_tools"] == ["jira_get_issue"]
    assert servers["jira-requester-read"]["delegation_level"] == "L0"
    # origin/ci's tool list of the comment server is untouched
    assert servers["jira-confluence"]["allow_tools"] == ["jira_add_comment", "jira_get_attachment"]


@pytest.mark.parametrize("case_id", INC08_NO_MEDIA)
def test_no_media_runs_call_no_rsa_step_write_nothing_and_say_one_reason(tmp_path, case_id):
    code, _scores, engine = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                       compile_workflows(_pack(), "fptshop"), tenant="fptshop")
    assert code == 0
    index = list(_cases(INC08)).index(case_id)
    run = list(engine.runs.values())[index]
    order = _cases(INC08)[case_id]["trigger"]["inputs"]["order_code"]
    assert run["status"] == "degraded" and run["error"] == REASON.format(order=order)
    assert "Không tìm thấy đơn" not in run["error"] and " · " not in run["error"]
    done = {s["step_id"]: s["status"] for s in run["steps"]}
    assert done[READ] == done[CHECK] == "succeeded"
    assert all(done[s] == "skipped" for s in done if s.startswith(("s01", "s03")) and s != ORDER)
    assert run["outputs"][ORDER]["succeeded"] == 0  # its one item was skipped: no RSA call
    assert run["approvals"] == []  # no card, no write: the golden pins calls.* = 0 and writes = 0


def _golden_failures(tmp_path, mutate) -> tuple[int, set[str]]:
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC08)
    mutate({s["id"]: s for s in wf["definition"]["steps"]})
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(pack, "fptshop"), tenant="fptshop")
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}


def _no_entry_guard(steps: dict) -> None:
    """Reverted: the RSA lookup no longer waits for the media check."""
    steps[ORDER].pop("guard")


def _everything_is_media(steps: dict) -> None:
    steps[CHECK]["params"]["derivations"][0]["expr"] = "True"


def _documents_count(steps: dict) -> None:
    expr = steps[CHECK]["params"]["derivations"][0]["expr"]
    steps[CHECK]["params"]["derivations"][0]["expr"] = expr.replace("mov)", "mov|pdf|xlsx)")


def _case_sensitive(steps: dict) -> None:
    expr = steps[CHECK]["params"]["derivations"][0]["expr"]
    steps[CHECK]["params"]["derivations"][0]["expr"] = expr.replace("(?i)", "")


@pytest.mark.parametrize(("mutate", "red"), [
    (_no_entry_guard, set(INC08_NO_MEDIA)),
    (_everything_is_media, set(INC08_NO_MEDIA)),
    (_documents_count, {"only_pdf_and_xlsx_asks_for_media"}),
    (_case_sensitive, {"uppercase_jpg_continues"}),
])
def test_the_golden_is_red_when_a_piece_of_the_entry_check_is_reverted(tmp_path, mutate, red):
    """Red-on-revert: each mutation breaks exactly the cases that pin it (and exits 1)."""
    code, failed = _golden_failures(tmp_path, mutate)
    assert code == 1
    assert red <= failed, failed


def test_the_golden_declares_the_ticket_it_runs_on_in_every_case():
    """Every case seeds the jira-requester-read mock with a ticket of its own issue_key, so
    the entry check never leans on the fixture default (which has a png)."""
    media = re.compile(r"(?i)\.(jpe?g|png|heic|webp|mp4|mov)$")
    for cid, case in _cases(INC08).items():
        (record,) = case["mock"]["records"]["jira-requester-read"]
        assert record["key"] == case["trigger"]["inputs"]["issue_key"], cid
        names = [a["filename"] for a in record["outputs"]["jira_get_issue"]["attachments"]]
        assert any(media.search(n) for n in names) is (cid not in INC08_NO_MEDIA), (cid, names)
