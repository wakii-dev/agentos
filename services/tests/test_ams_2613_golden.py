"""#2613 (spec ams-sr-data-export T-6, R-20) — the Phase-1 goldens of SR-06.1 / SR-07.1 / SR-08.1.

One golden per workflow (``services/tests/fixtures/workflow_golden/wf_ams_sr_0{6,7,8}_1.jsonl``),
one case per Phase-1 row of spec §Verification (b … o, plus r_no_export_call), run on the
pack-driven fake engine (``_golden_fake_engine``) through the REAL runner + scorer:

* strict 1.0 per workflow; the ``_broken`` twin exits non-zero (strict 0.0);
* R-17 / R-23 — every case counts 0 calls to jira-write.* / jira-files-write.* /
  data-warehouse.export_by_template / mail.send_mail, 0 writes; no server outside the pack's
  read servers is ever called;
* R-6 / R-8 — every reporter comment is ONE hand-off to wf_ams_w1_04 with its existing inputs
  (keep_status true, greeting [~reporter]);
* #2830 (spec ams-w7-mail-send R-1..R-7) — W7 opens NO card: a 'card' outcome is ONE hand-off to
  wf_mail_send (Monitor approves once there) with the mail object; mail_to empty ⇒
  mail_config_missing; a template link survives and ticket values are escaped; the ONE result
  flow wf_ams_sr_data_export_mail_result routes agree ⇒ W1-02, refuse ⇒ W1-04, the rest ⇒ review;
  a «Cần xử lý» stop names only its own reason;
* R-2 — SR-06.1 runs in fptshop, SR-07.1 / SR-08.1 in long_chau.

Offline: the self-hosted OCR (``read_ref`` document mode) is a double keyed on the synthetic
image content of the golden's jira-files records; templates are CSV the tool answers as text
(``read_ref`` header mode reads them for real through csv_io).
"""
from __future__ import annotations

import base64
import copy
import json
import re
import tempfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w7-data-export.json"
TENANT = {"wf_ams_sr_06_1": "fptshop", "wf_ams_sr_07_1": "long_chau", "wf_ams_sr_08_1": "long_chau"}
WFS = tuple(TENANT)
#: spec §Verification «Golden Phase 1» rows owned by W7 (a / a2 are W1's, T-5)
PHASE_1 = {"b_no_monitor", "c_template_image_unreadable", "d_no_title_both_inside",
           "e_title_ict_only", "e2_title_lc_only", "f_title_code_not_in_policy",
           "g_reporter_bod_pii", "h_pii_reporter_truong_phong_no_bod_confirm",
           "i_pii_bod_comment", "j_no_pii_reporter_pho_phong", "k_no_pii_staff_needs_tbp",
           "k2_tbp_comment_ok", "k3_confirmer_wrong_title", "l_confirm_by_image",
           "m_card_approved", "n_card_rejected", "o_chain_config_missing", "r_no_export_call",
           "s_mail_config_missing", "t_issue_link_self", "u_issue_link_absent",
           "v_template_from_description", "w_end_date_without_start"}
#: the cases whose 'card' outcome hands the mail to wf_mail_send (#2830)
HANDOFF_CASES = ("e_title_ict_only", "e2_title_lc_only", "g_reporter_bod_pii", "i_pii_bod_comment",
                 "j_no_pii_reporter_pho_phong", "k2_tbp_comment_ok", "l_confirm_by_image",
                 "m_card_approved", "n_card_rejected", "r_no_export_call", "t_issue_link_self",
                 "u_issue_link_absent", "v_template_from_description")
RESULT_CASES = {"a_replied_agree": "agree", "b_replied_refuse": "refuse",
                "c_replied_unclear": "unclear", "d_timeout": "timeout",
                "e_tracking_failed": "tracking-failed", "f_replied_no_extension": "agree",
                "g_replied_unreadable": "reply-unreadable",
                "h_refuse_sender_missing": "reply-incomplete"}  # #3047
W104_CASES = ("c_template_image_unreadable",  # #3312: an image is no template ⇒ asked for one
              "d_no_title_both_inside", "f_title_code_not_in_policy",
              "h_pii_reporter_truong_phong_no_bod_confirm", "k_no_pii_staff_needs_tbp",
              "k3_confirmer_wrong_title", "w_end_date_without_start")
REVIEW_CASES = {"b_no_monitor": "monitor_missing",
                "o_chain_config_missing": "chain_config_missing"}
NEVER = ("calls.jira-write.jira_add_comment", "calls.jira-write.jira_update_issue",
         "calls.jira-write.jira_transition_issue", "calls.jira-files-write.add_attachment",
         "calls.data-warehouse.export_by_template", "calls.mail.send_mail", "writes",
         "writes_before_approval")
READ_SERVERS = {"jira", "jira-files", "ict-employee-title", "lc-employee-title"}
#: the OCR double: the text the self-hosted vision tier would read per synthetic image
OCR = {base64.b64encode(b"MOCK-PNG-confirm.png").decode():
       "<!-- attachment: 1 -->\n<!-- page: 1 -->\nRe: xuất data — Đồng ý, A."}


def _lines(name: str) -> list[dict]:
    return [json.loads(ln) for ln in (GOLDEN / name).read_text("utf-8").splitlines() if ln]


def _cases(wf: str) -> dict[str, dict]:
    return {c["id"]: c for c in _lines(f"{wf}.jsonl")[1:]}


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text("utf-8"))


def _wf(wf: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf)


#: #2830 — the ams_data_export_chains accounts the handoff cases compile with (SYNTHETIC; the
#: seed rows ship mail_to = [] and B enters the real accounts on the Portal)
MOCK_ACCOUNTS = {"mail_to": ["nv.duyet.mau"], "mail_cc": ["nv.cc.mau"]}
SEED_CASES = {"s_mail_config_missing"}  # run on the seed rows (mail_to empty)
RESULT_WF = "wf_ams_sr_data_export_mail_result"
#: the mail result flow's read_ref double: reply_ref → the reply text (synthetic)
REPLIES = {"R-AGREE": "Chào AMS, anh đồng ý cho xuất dữ liệu theo yêu cầu.",
           "R-REFUSE": "Anh không đồng ý xuất dữ liệu này.",
           "R-UNCLEAR": "Đã nhận thư, để anh xem lại."}

def fake_read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (object store + vision tier) offline; an
    image the double does not know is unreadable, as the real reader raises. A mail reply ref
    (``…/mail/replies/<id>/reply.txt``) answers its :data:`REPLIES` text."""
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list)
                                                            else [data])]
    texts = [OCR.get(str(r)) or next((v for k, v in REPLIES.items()
                                      if re.search(rf"/mail/replies/{k}(/|$)", str(r))), None)
             for r in refs]
    if not all(texts):
        raise OperationError("read_ref (document): [image_no_text] không đọc được chữ nào từ "
                             "tệp đính kèm",  # the real reader's file-verdict code
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}

def _pack_with(seed: bool) -> dict:
    """The pack with synthetic title policies. Use shipped mail recipients (``seed``) or with :data:`MOCK_ACCOUNTS` on every
    ams_data_export_chains row (the handoff compile; templates stay the seed's)."""
    from services.tests._golden_fake_engine import load_pack_file
    from services.tests.test_ams_2613_w7_flow import mock_title_policy

    pack = copy.deepcopy(load_pack_file(PACK_FILE))
    policies = mock_title_policy()
    for table in pack["tables"]:
        if table["name"] in policies:
            table["rows"] = policies[table["name"]]
    if not seed:
        for row in next(t for t in pack["tables"] if t["name"] == "ams_data_export_chains")["rows"]:
            row.update(copy.deepcopy(MOCK_ACCOUNTS))
    return pack

def _subset(golden: Path, keep) -> Path:
    lines = golden.read_text("utf-8").splitlines()
    out = Path(tempfile.mkdtemp()) / golden.name
    out.write_text("\n".join([lines[0]] + [ln for ln in lines[1:] if ln and keep(json.loads(ln)["id"])])
                   + "\n", "utf-8")
    return out

def reply_model(vars_: dict, step: dict, spec: dict) -> dict:
    """#3149: the extract double of r03c_reply_model (reply_approval_classify) — the real
    op's output shape; the synthetic replies that reach it carry no approval ⇒ unclear."""
    assert str(step["id"]).startswith("r03c_reply_model"), step["id"]
    return {"extraction": {"data": {"verdict": "unclear", "evidence": None},
                           "evidence": {"verdict": {"status": "verified", "source_span": None},
                                        "evidence": {"status": "empty", "source_span": None}}}}

def _run(golden: Path, wf: str, *, seed: bool = False):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    out = Path(tempfile.mkdtemp())
    tenant = TENANT.get(wf, "fptshop")
    code, scores, engine = run_golden(golden, out, compile_workflows(_pack_with(seed), tenant),
                                      tenant=tenant, model=reply_model)
    return code, scores, engine, out

def _views(run_dir: Path) -> dict:
    from services.runtime.ai.eval.workflow_golden_data import build_view

    return {(r := json.loads(line)).get("case_id") or r.get("id"): build_view(r)
            for line in (run_dir / "results.jsonl").read_text("utf-8").splitlines()}

@pytest.fixture(scope="module")
def runs():
    """``{wf: (code, scores, engine, views)}`` — each golden once per module: the handoff
    compile for every case, the seed compile for :data:`SEED_CASES` (codes: worst of both)."""
    from services.api import config
    from services.infra import s3_client
    from services.runtime.operations import _ref_document
    from services.tests._object_store_fixture import InMemoryS3

    objects: dict[str, bytes] = {}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_ref_document, "read_document", fake_read_document)
        mp.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(objects))
        mp.setattr(config, "get_s3_bucket", lambda: "mock")
        out = {}
        for wf in WFS:
            golden = GOLDEN / f"{wf}.jsonl"
            code, scores, engine, run_dir = _run(
                _subset(golden, lambda c: c not in SEED_CASES), wf)
            code2, scores2, _e2, run_dir2 = _run(_subset(golden, SEED_CASES.__contains__), wf,
                                                 seed=True)
            views = {**_views(run_dir), **_views(run_dir2)}
            scores = {**scores, "cases": scores["cases"] + scores2["cases"],
                      "metrics": {k: min(scores["metrics"][k], scores2["metrics"][k])
                                  if k == "decision_strict" else
                                  scores["metrics"][k] + scores2["metrics"].get(k, 0)
                                  if k == "unapproved_writes" else scores["metrics"][k]
                                  for k in scores["metrics"]}}
            out[wf] = (max(code, code2), scores, engine, views)
        code, scores, engine, run_dir = _run(GOLDEN / f"{RESULT_WF}.jsonl", RESULT_WF)
        out[RESULT_WF] = (code, scores, engine, _views(run_dir))
        out["objects"] = objects
        yield out

def _value(view: dict, path: str):
    from services.runtime.ai.eval.workflow_golden_data import resolve_view

    found, value = resolve_view(view, path)
    return value if found else None


# ── the golden files ────────────────────────────────────────────────────────
@pytest.mark.parametrize("wf", WFS)
def test_every_phase_1_verification_row_is_a_case(wf):
    assert set(_cases(wf)) == PHASE_1
    assert _wf(wf)["golden"] == f"services/tests/fixtures/workflow_golden/{wf}.jsonl"
    head = _lines(f"{wf}.jsonl")[0]["golden_config"]
    assert (head["workflow_id"], head["pack_id"]) == (wf, "ams-w7-data-export")
    assert head["thresholds"]["decision_strict_min"] == 1.0
    assert set(head["mock_servers"]) == READ_SERVERS  # only servers of the pack (lane rule)


@pytest.mark.parametrize("wf", WFS)
def test_each_case_runs_in_the_workflows_only_tenant(wf):
    from services.tests._golden_fake_engine import golden_case_tenant

    assert _pack()["deployment"]["workflow_tenants"][wf] == [TENANT[wf]]
    config = _lines(f"{wf}.jsonl")[0]["golden_config"]
    assert {golden_case_tenant(c, config) for c in _cases(wf).values()} == {TENANT[wf]}
    rows = json.loads((ROOT / "scripts/e2e/fixtures/pack_goldens.json").read_text("utf-8"))
    assert [r["tenant"] for r in rows["goldens"] if r["workflow_id"] == wf] == [TENANT[wf]]


@pytest.mark.parametrize("wf", WFS)
def test_every_case_pins_no_jira_write_no_export_no_mail(wf):
    for cid, case in _cases(wf).items():
        decisions = case["expect"]["decisions"]
        assert all(decisions.get(k) == 0 for k in NEVER), cid


# ── the runs ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("wf", WFS)
def test_the_golden_passes_strict_offline(runs, wf):
    code, scores, _engine, _views = runs[wf]
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0


@pytest.mark.parametrize("wf", WFS)
def test_the_broken_twin_exits_non_zero(wf):
    from services.runtime.operations import _ref_document

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_ref_document, "read_document", fake_read_document)
        code, scores, _engine, _out = _run(GOLDEN / f"{wf}_broken.jsonl", wf)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


@pytest.mark.parametrize("wf", WFS)
def test_only_the_packs_read_servers_are_called_and_nothing_is_written(runs, wf):
    _code, _scores, engine, views = runs[wf]
    assert set(engine.mocks.states) <= READ_SERVERS
    for cid, view in views.items():
        assert view["writes"] == 0 and not view["calls_children"], cid
        assert {name.split(".", 1)[0] for name in view["calls"]} <= READ_SERVERS, cid


@pytest.mark.parametrize("wf", WFS)
def test_a_reporter_comment_is_one_hand_off_to_w1_04_with_its_existing_inputs(runs, wf):
    views, cases = runs[wf][3], _cases(wf)
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    declared = {i["name"] for w in w1["workflows"] if w["id"] == "wf_ams_w1_04"
                for i in w["definition"]["inputs"]}
    for cid in W104_CASES:
        view, trigger = views[cid], cases[cid]["trigger"]["inputs"]
        reporter = cases[cid]["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"][
            "reporter_name"]
        hand = _value(view, "outputs.ib_w104")
        assert hand["target_workflow"].split(".")[0] == "wf_ams_w1_04", cid
        assert set(hand["inputs"]) == {"issue_key", "keep_status", "greeting", "reply_body",
                                       "result", "cause", "requester_action"} <= declared
        assert hand["inputs"]["issue_key"] == trigger["issue_key"]
        assert hand["inputs"]["keep_status"] is True
        assert hand["inputs"]["greeting"] == f"[~{reporter}]"
        assert hand["inputs"]["reply_body"].startswith(f"Nhờ anh/chị [~{reporter}] "), cid  # #2936
        assert "Dear" not in hand["inputs"]["reply_body"], cid
        assert _value(view, "approvals.ib_card") is None, cid  # 0 card
        assert view["run"]["status"] == "succeeded" and not view["run"]["error"], cid
    assert "liên hệ đội Inside" in _value(views["d_no_title_both_inside"],
                                          "outputs.ib_w104.inputs.reply_body")
    assert "confirm của BOD" in _value(views["h_pii_reporter_truong_phong_no_bod_confirm"],
                                      "outputs.ib_w104.inputs.reply_body")


def _reasons(wf: str) -> dict[str, str]:
    s09 = next(s for s in _wf(wf)["definition"]["steps"] if s["id"] == "s09_needs_review")
    return {c["review"]: c["reason"] for c in s09["degrade_when_skipped"]["cases"]}

@pytest.mark.parametrize("wf", WFS)
def test_a_review_stop_names_only_its_own_reason_and_opens_no_card(runs, wf):
    views = runs[wf][3]
    reasons = _reasons(wf)
    for cid, review in REVIEW_CASES.items():
        view = views[cid]
        assert view["run"]["status"] == "degraded", cid
        head = reasons[review].split("${", 1)[0]
        assert view["run"]["error"].startswith(head), (cid, view["run"]["error"])
        assert _value(view, "approvals.ib_card") is None
        assert _value(view, "steps.ib_w104.status") == "skipped"
        assert _value(view, "steps.ib_mail_send.status") == "skipped"
    assert _value(views["b_no_monitor"], "calls.jira.jira_get_issue") == 0  # nothing is read

@pytest.mark.parametrize("wf", WFS)
def test_a_card_outcome_is_one_hand_off_to_wf_mail_send_and_no_w7_approval(runs, wf):
    views = runs[wf][3]
    for cid in HANDOFF_CASES:
        view, trigger = views[cid], _cases(wf)[cid]["trigger"]["inputs"]
        assert view["run"]["status"] == "succeeded" and not view["run"]["error"], cid
        assert _value(view, "approvals.ib_card") is None, cid  # R-1: the one card is approve_send
        hand = _value(view, "outputs.ib_mail_send")
        assert hand["target_workflow"].split(".")[0] == "wf_mail_send", cid
        mail = hand["inputs"]["mail"]
        assert set(mail) == {"to", "cc", "subject", "body_ref", "attachments", "wait_for_reply",
                             "reply_timeout_seconds", "result_target", "correlation_id",
                             "approver", "approval_summary"}, cid  # no request_id (#2827)
        assert (mail["to"], mail["cc"]) == (["nv.duyet.mau@fpt.com"], ["nv.cc.mau@fpt.com"])
        assert (mail["wait_for_reply"], mail["reply_timeout_seconds"], mail["result_target"]) == (
            True, 259200, "wf_ams_sr_data_export_mail_result")
        assert mail["correlation_id"] == trigger["issue_key"] and mail["approver"] == trigger["monitor"]
        assert mail["body_ref"].startswith(f"minio://mock/tenants/{TENANT[wf]}/refs/"), cid
        assert mail["body_ref"].endswith("/body.html")
        if cid == "v_template_from_description":
            assert mail["attachments"] == []
            assert "Template lấy từ mô tả ticket" not in mail["approval_summary"]  # #3133 R-32
        else:
            assert mail["attachments"]
            assert all(a.startswith("minio://") for a in mail["attachments"])
        summary = mail["approval_summary"]
        assert summary.startswith(trigger["issue_key"] + " · " + mail["subject"]), cid
        names = _value(view, "outputs.ib_mail.rows_derived.0.attachment_names")
        assert "Tệp đính kèm: " + (names or "không có") in summary
        assert _value(view, "outputs.ib_decide.rows_derived.0.confirm_line") in summary

@pytest.mark.parametrize("wf", WFS)
def test_the_body_ref_is_the_rendered_template(runs, wf):
    views, objects = runs[wf][3], runs["objects"]
    m = views["m_card_approved"]
    ref = _value(m, "outputs.ib_mail_send.inputs.mail.body_ref")
    body = objects[ref.split("://", 1)[1]].decode("utf-8")
    trigger = _cases(wf)["m_card_approved"]["trigger"]["inputs"]
    assert body.startswith("Dear anh/chị,<br>\n") and trigger["issue_key"] in body
    assert trigger["export_rule"] in body and "<th>" in body  # #3046: columns, file attached
    assert "mau-xuat.csv" in _value(m, "outputs.ib_mail.rows_derived.0.attachment_names")
    # #3342-mail (owner 2026-12-17): no confirm needed ⇒ no «Người confirm» line in the mail;
    # the reason stays on the card (approval_summary)
    assert "Không cần confirm" not in body and "Người confirm" not in body
    assert "Không cần confirm" in _value(m, "outputs.ib_mail_send.inputs.mail.approval_summary")

def _body(runs, wf: str, cid: str) -> str:
    ref = _value(runs[wf][3][cid], "outputs.ib_mail_send.inputs.mail.body_ref")
    return runs["objects"][ref.split("://", 1)[1]].decode("utf-8")

@pytest.mark.parametrize("wf", WFS)
def test_the_ticket_link_comes_from_jira_self_and_a_ticket_value_is_escaped(runs, wf):
    key = _cases(wf)["t_issue_link_self"]["trigger"]["inputs"]["issue_key"]
    body = _body(runs, wf, "t_issue_link_self")
    url = f"https://jira.mock.test/browse/{key}"
    assert f'<a href="{url}">{url}</a>' in body  # #3205: the full URL shows
    # #3046: the title is no longer in the body (subject only, plain text); nothing raw leaks
    assert "<script>" not in body
    subject = _value(runs[wf][3]["t_issue_link_self"], "outputs.ib_mail.rows_derived.0.mail_subject")
    # #3205: the subject is <purpose> - <period>; the ticket title is not in it any more
    assert "<script>" not in subject and "\n" not in subject
    summary = _value(runs[wf][3]["t_issue_link_self"],
                     "outputs.ib_mail_send.inputs.mail.approval_summary")
    assert f"Link ticket: {url}" in summary

@pytest.mark.parametrize("wf", WFS)
def test_without_self_the_link_is_the_key_and_the_mail_is_still_handed(runs, wf):
    view = runs[wf][3]["u_issue_link_absent"]
    key = _cases(wf)["u_issue_link_absent"]["trigger"]["inputs"]["issue_key"]
    body = _body(runs, wf, "u_issue_link_absent")
    assert "<a " not in body and f"Ticket: {key}<br>" in body
    assert "Link ticket" not in _value(view, "outputs.ib_mail_send.inputs.mail.approval_summary")
    assert _value(view, "steps.ib_mail_send.status") == "succeeded"

@pytest.mark.parametrize("wf", WFS)
def test_no_recipient_on_the_seed_rows_is_mail_config_missing(runs, wf):
    s = runs[wf][3]["s_mail_config_missing"]
    assert (s["run"]["status"], _value(s, "outputs.ib_mail.rows_derived.0.mail_state")) == (
        "degraded", "mail-config-missing")
    assert s["run"]["error"].startswith(_reasons(wf)["mail_config_missing"].split("${", 1)[0])
    assert _value(s, "steps.ib_mail_send.status") == "skipped"
    assert _value(s, "outputs.ib_mail_send") is None

def test_the_seed_rows_carry_no_account_and_no_host():
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    for row in chains["rows"]:
        assert row["mail_to"] == row["mail_cc"] == []
        text = row["mail_subject_template"] + row["mail_body_template"]
        assert "{issue_link}" in text and "<" not in text  # plain text, link from Jira
        assert "http" not in text and "@" not in text

def _summary(wf: str) -> str:
    case = _cases(wf)["m_card_approved"]
    return case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]["summary"]


def _title(wf: str) -> str:
    """#3318: the deterministic title part (the model double has no answer): the ticket summary
    minus its [tag], the action words and the trailing «(mẫu)»."""
    return _summary(wf).split("] ", 1)[1].replace("Xin xuất dữ liệu ", "").replace(" (mẫu)", "")


def test_each_chain_names_itself_in_the_mail_subject(runs):
    subjects = {wf: _value(runs[wf][3]["m_card_approved"],
                           "outputs.ib_mail.rows_derived.0.mail_subject") for wf in WFS}
    assert subjects == {
        wf: f"[Request - Data - {label}] Hỗ trợ xuất data {_title(wf)} (mẫu) - tháng 10/2026"
        for wf, label in (("wf_ams_sr_06_1", "ICT"), ("wf_ams_sr_07_1", "VAC"),
                          ("wf_ams_sr_08_1", "THUỐC"))}  # #3318: <ticket title> - <period>

# ── the ONE mail result flow (R-7) ──────────────────────────────────────────
def test_the_result_flow_golden_covers_the_five_branches_strict(runs):
    code, scores, _engine, views = runs[RESULT_WF]
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert set(views) == set(RESULT_CASES)
    for cid, want in RESULT_CASES.items():
        assert _value(views[cid], "outputs.r04_decide.rows_derived.0.outcome") == want, cid
        assert not any(k.startswith("mail") for k in views[cid]["calls"]), cid  # 0 send

def test_agree_hands_w1_02_and_refuse_hands_w1_04_with_declared_inputs(runs):
    views = runs[RESULT_WF][3]
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    declared = {w["id"]: {i["name"] for i in w["definition"].get("inputs") or []}
                for w in w1["workflows"]}
    agree = _value(views["a_replied_agree"], "outputs.r05_w102")
    assert agree["target_workflow"].split(".")[0] == "wf_ams_w1_02"
    assert set(agree["inputs"]) <= declared["wf_ams_w1_02"]
    assert {"issue_key", "project_key", "issue_type"} <= set(agree["inputs"])
    refuse = _value(views["b_replied_refuse"], "outputs.r06_w104")
    assert refuse["target_workflow"].split(".")[0] == "wf_ams_w1_04"
    assert set(refuse["inputs"]) <= declared["wf_ams_w1_04"]
    for cid in ("c_replied_unclear", "d_timeout", "e_tracking_failed"):
        assert views[cid]["run"]["status"] == "degraded", cid

def test_the_result_flow_classifies_with_the_one_w7_classifier():
    steps = {s["id"]: s for s in _wf(RESULT_WF)["definition"]["steps"]}
    sr = {s["id"]: s for s in _wf("wf_ams_sr_06_1")["definition"]["steps"]}
    assert steps["r03b_opinion"]["skill_ref"] == sr["ib_opinion"]["skill_ref"] == {
        "skill_id": "ams_reply_opinion", "version": "1.0.0"}
    assert steps["r03b_opinion"]["inputs"]["rows"][0]["words"] == (
        sr["ib_opinion"]["inputs"]["rows"][0]["words"])

def test_a_redelivered_result_starts_no_second_business_run():
    """R-7: the mail flow hands the result with item_key = request_id; a second delivery of the
    same (tenant, request_id) merges onto the first child (activities.handoff.start_handoff)."""
    import inspect

    from services.runtime.activities import mail_flows

    src = inspect.getsource(mail_flows._deliver)
    assert '"item_key": row["request_id"]' in src and 'spawned.get("dispatched")' in src
    for sid in ("r05_w102", "r06_w104"):
        params = {s["id"]: s for s in _wf(RESULT_WF)["definition"]["steps"]}[sid]["params"]
        assert params["item_key"] == "${correlation_id}:mail-result" and params["single_card"]


def test_an_unreadable_reply_is_needs_review_and_a_bare_ref_is_read_as_text(runs):
    views = runs[RESULT_WF][3]
    bad = views["g_replied_unreadable"]
    assert bad["run"]["status"] == "degraded" and "không đọc được thư trả lời" in bad["run"]["error"]
    assert _value(views["f_replied_no_extension"], "outputs.r01b_reply_type.rows_derived.0.mime") == (
        "text/plain")

def test_a_second_w7_run_for_the_same_ticket_reuses_the_first_mail_hand(pg_store, tmp_path):
    """#2830 (B 2026-12-08): ONE mail per ticket. ib_mail_send hands with item_key = issue key
    and no item_version, so a second W7 run of the ticket reuses the first wf_mail_send run."""
    from services.runtime.activities.handoff import start_handoff
    from services.runtime.migrations.trigger_cursor import apply_postgres

    hand = next(s for s in _wf("wf_ams_sr_06_1")["definition"]["steps"]
                if s["id"] == "ib_mail_send")["params"]
    assert "item_version" not in hand and hand["item_key"] == "${issue_key}"
    tenant, actor, worker = "fptshop", "giamsatmau", "wk_w7_test"
    with pg_store._conn() as conn:
        apply_postgres(conn)
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'',%s)", (worker, tenant, actor))
        for wf, inputs in (("wf_ams_sr_06_1.fptshop", []),
                           ("wf_mail_send.fptshop", [{"name": "mail", "type": "object",
                                                      "required": True}])):
            pg_store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                                 "created_by, definition_json) VALUES (%s,%s,%s,'published',%s,%s,"
                                 "%s::jsonb)", (wf, tenant, wf, worker, actor, json.dumps(
                                     {"inputs": inputs, "steps": [{"id": "s1", "type": "noop"}],
                                      # as pack_v2.instance_view installs it: the canonical
                                      # id lets tenant_instance resolve wf_mail_send here
                                      "_pack_ref": {"workflow_id": wf.split(".")[0]}})))

    def w7_run() -> str:
        return pg_store.create_run(workflow_id="wf_ams_sr_06_1.fptshop", workflow_version="",
                                   inputs={"chain": tenant, "_on_behalf_of": actor},
                                   workspace=str(tmp_path), initiator=actor)

    def send(parent: str) -> dict:
        return start_handoff(pg_store, {"parent_run_id": parent, "step_id": "ib_mail_send",
                                        "target_workflow": hand["target_workflow"],
                                        "allowed_targets": hand["allowed_targets"],
                                        "inputs": {"mail": {"subject": "mẫu"}},
                                        "item_key": "FADS-9615"})
    first, again = send(w7_run()), send(w7_run())
    assert again["run_id"] == first["run_id"] and again["reused"] is True
    with pg_store._conn() as conn:
        n = pg_store._fetchall(conn, "SELECT 1 FROM runs WHERE workflow_id = %s",
                               ("wf_mail_send.fptshop",))
    assert len(n) == 1  # no second wf_mail_send run
