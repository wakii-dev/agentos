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
* R-21 / R-22 — an approved AMS card ends degraded with review mail_deferred only, a rejected
  one ends with nothing; a «Cần xử lý» stop names only its own reason;
* R-2 — SR-06.1 runs in fptshop, SR-07.1 / SR-08.1 in long_chau.

Offline: the self-hosted OCR (``read_ref`` document mode) is a double keyed on the synthetic
image content of the golden's jira-files records; templates are CSV the tool answers as text
(``read_ref`` header mode reads them for real through csv_io).
"""
from __future__ import annotations

import base64
import json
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
           "e_title_ict_only", "e2_title_lc_only", "f_title_unknown_ke_toan_truong",
           "g_reporter_bod_pii", "h_pii_reporter_truong_phong_no_bod_confirm",
           "i_pii_bod_comment", "j_no_pii_reporter_pho_phong", "k_no_pii_staff_needs_tbp",
           "k2_tbp_comment_ok", "k3_confirmer_wrong_title", "l_confirm_by_image",
           "m_card_approved", "n_card_rejected", "o_chain_config_missing", "r_no_export_call"}
W104_CASES = ("d_no_title_both_inside", "h_pii_reporter_truong_phong_no_bod_confirm",
              "k_no_pii_staff_needs_tbp", "k3_confirmer_wrong_title")
REVIEW_CASES = {"b_no_monitor": "monitor_missing", "c_template_image_unreadable":
                "template_unreadable", "f_title_unknown_ke_toan_truong": "title_unknown",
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


def fake_read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (object store + vision tier) offline; an
    image the double does not know is unreadable, as the real reader raises."""
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list)
                                                            else [data])]
    texts = [OCR.get(str(r)) for r in refs]
    if not all(texts):
        raise OperationError("read_ref (document): [image_no_text] không đọc được chữ nào từ "
                             "tệp đính kèm",  # the real reader's file-verdict code
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _run(golden: Path, wf: str):
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    out = Path(tempfile.mkdtemp())
    tenant = TENANT[wf]
    code, scores, engine = run_golden(golden, out, compile_workflows(
        load_pack_file(PACK_FILE), tenant), tenant=tenant)
    return code, scores, engine, out


@pytest.fixture(scope="module")
def runs():
    """``{wf: (code, scores, engine, views)}`` — each golden once per module."""
    from services.runtime.ai.eval.workflow_golden_data import build_view
    from services.runtime.operations import _ref_document

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_ref_document, "read_document", fake_read_document)
        out = {}
        for wf in WFS:
            code, scores, engine, run_dir = _run(GOLDEN / f"{wf}.jsonl", wf)
            views = {(r := json.loads(line)).get("case_id") or r.get("id"): build_view(r)
                     for line in (run_dir / "results.jsonl").read_text("utf-8").splitlines()}
            out[wf] = (code, scores, engine, views)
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
        assert hand["inputs"]["reply_body"].startswith(f"Dear anh/chị [~{reporter}], ")
        assert _value(view, "approvals.ib_card") is None, cid  # 0 card
        assert view["run"]["status"] == "succeeded" and not view["run"]["error"], cid
    assert "liên hệ đội Inside" in _value(views["d_no_title_both_inside"],
                                          "outputs.ib_w104.inputs.reply_body")
    assert "thành viên BOD" in _value(views["h_pii_reporter_truong_phong_no_bod_confirm"],
                                      "outputs.ib_w104.inputs.reply_body")


def _reasons(wf: str) -> dict[str, str]:
    s09 = next(s for s in _wf(wf)["definition"]["steps"] if s["id"] == "s09_mail_send_slot")
    return {c["review"]: c["reason"] for c in s09["degrade_when_skipped"]["cases"]}


@pytest.mark.parametrize("wf", WFS)
def test_a_review_stop_names_only_its_own_reason_and_opens_no_card(runs, wf):
    views = runs[wf][3]
    reasons = _reasons(wf)
    for cid, review in REVIEW_CASES.items():
        view = views[cid]
        assert view["run"]["status"] == "degraded", cid
        assert reasons["mail_deferred"] not in view["run"]["error"], cid  # no card was shown
        head = reasons[review].split("${", 1)[0]
        assert view["run"]["error"].startswith(head), (cid, view["run"]["error"])
        assert _value(view, "approvals.ib_card") is None
        assert _value(view, "steps.ib_w104.status") == "skipped"
    assert _value(views["b_no_monitor"], "calls.jira.jira_get_issue") == 0  # nothing is read


@pytest.mark.parametrize("wf", WFS)
def test_an_approved_card_is_mail_deferred_and_a_rejected_one_ends_with_nothing(runs, wf):
    views, case = runs[wf][3], _cases(wf)["m_card_approved"]
    m = views["m_card_approved"]
    assert (m["run"]["status"], m["run"]["error"]) == ("degraded", _reasons(wf)["mail_deferred"])
    body = _value(m, "outputs.ib_mail.rows_derived.0.mail_body")
    inputs = case["trigger"]["inputs"]
    for part in (inputs["export_purpose"], inputs["period"], inputs["export_rule"],
                 "mau-xuat.csv (cột: Mã cửa hàng, Tháng, Doanh thu)", inputs["issue_key"]):
        assert part in body
    assert body.count("Không cần confirm") == 1
    n = views["n_card_rejected"]
    assert (n["run"]["status"], n["run"]["outcome"], n["run"]["error"]) == (
        "succeeded", "rejected", None)
    assert _value(n, "steps.ib_w104.status") == "skipped"
    assert _value(n, "outputs.s09_mail_send_slot") is None


def test_each_chain_names_itself_in_the_mail_subject(runs):
    subjects = {wf: _value(runs[wf][3]["m_card_approved"],
                           "outputs.ib_mail.rows_derived.0.mail_subject") for wf in WFS}
    assert subjects == {
        "wf_ams_sr_06_1": "[AMS] Xin duyệt xuất dữ liệu chuỗi ICT — ticket FADS-9615",
        "wf_ams_sr_07_1": "[AMS] Xin duyệt xuất dữ liệu chuỗi Vaccine — ticket VADS-9715",
        "wf_ams_sr_08_1": "[AMS] Xin duyệt xuất dữ liệu chuỗi Nhà thuốc — ticket TADS-9815"}
