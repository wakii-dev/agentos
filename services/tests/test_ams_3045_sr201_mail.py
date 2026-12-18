"""#3045 (spec ams-sr-20-1-software-key T-8…T-10, AD-8 / AD-9) — SR-20.1 asks KhoiPD by mail like W7.

Pins what a golden of one workflow cannot see: (1) the W7 result flow resolves the use case from the
workflow that SENT the mail (``request_id`` ``handoff:<workflow>…`` ⇄ W1 ``ams_use_case_routes``), so FADS —
which has both SR-06.1 and SR-20.1 — is never guessed by project; (2) an agreed SR-20.1 mail hands W1-02
the PL / Epic / comment of its chain row, a refused one the SR-20.1 rejection sentence with the reply as
reason; W7 rows keep their old outputs; (3) an all-passed SR-20.1 run with recipients set hands exactly one
mail to ``wf_mail_send``. Red when reverted: a project-only use-case pick, a per-use-case ``if``, a PL / Epic
literal in an expression, a missing mail on all_passed.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import _interpret, compile_workflows, compiled_definition, load_pack_file, run_golden

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
W7, W2 = "ams-w7-data-export.json", "ams-w2-order-payment-investigation.json"
RESULT = "wf_ams_sr_data_export_mail_result"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _table(pack: dict, name: str) -> list[dict]:
    return next(t for t in pack["tables"] if t["name"] == name)["rows"]


_COMPILED: dict = {}


def _r04(**kw) -> dict:
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(W7), RESULT)["steps"]})
    w1 = _load(PACKS / "ams-w1-ticket-coordination.json")
    row = {"status": "replied", "issue_key": "FADS-1", "summary": "s", "ticket_error": "", "reporter_name": "nv.mau",
           "monitor_name": "m", "chains": _table(load_pack_file(W7), "ams_data_export_chains"),
           "verdicts": [{"verdict": "agree"}], "received_at": "2026-12-02T03:00:00+00:00", "sent_at": "x", "read_failed": 0,
           "request_id": "handoff:wf_ams_sr_20_1.fptshop:s03c_mail_send:FADS-1",
           "routes": _table(w1, "ams_use_case_routes"), "replies": _table(w1, "ams_reject_replies"),
           "reply_body": "Anh không đồng ý.\nĐơn này đã xuất key rồi.",
           # #3047: the replier and the sent subject (W7 comments; SR-20.1 uses its own sentences)
           "reply_sender": "khoi.mau@mock.example", "subject": "[AMS] Xin duyệt FADS-1",
           "model_items": [], "words": _table(load_pack_file(W7), "ams_data_export_words")}  # #3149
    out = _interpret(_COMPILED["r04_decide"]["config"]["skill_spec"], {"rows": [{**row, **kw}]}, "run_t", "r04_decide")
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


@pytest.mark.parametrize("sender,use_case", [("wf_ams_sr_20_1.fptshop", "SR-20.1"), ("wf_ams_sr_06_1.fptshop", "SR-06.1"),
                                             ("wf_ams_sr_06_1", "SR-06.1")])
def test_the_use_case_is_the_sending_workflow_not_the_project(sender, use_case):
    out = _r04(request_id=f"handoff:{sender}:step:FADS-1")
    assert (out["use_case"], out["outcome"]) == (use_case, "agree")


def test_an_unknown_sender_on_a_shared_project_is_never_guessed():
    for rid in ("handoff:wf_other:step:FADS-1", "manual-1"):
        assert _r04(request_id=rid)["outcome"] == "chain-config-missing", rid
    # a project with ONE chain row still resolves a request id of another shape (as before #3045)
    assert _r04(request_id="manual-1", issue_key="VADS-1")["use_case"] == "SR-07.1"


def test_an_agreed_sr_20_1_mail_hands_the_chain_row_pl_epic_and_comment():
    out = _r04()
    assert (out["agree_pl"], out["agree_epic"]) == ("ICT5", "FADS-3347")
    assert out["agree_team_comment"].startswith("Dear anh/chị {assignee},") and "FADS-1" in out["agree_team_comment"]
    w7 = _r04(request_id="handoff:wf_ams_sr_06_1.fptshop:ib_mail_send:FADS-1")
    assert (w7["agree_pl"], w7["agree_epic"], w7["agree_team_comment"]) == ("", "", "")  # W7 unchanged


def test_a_refused_sr_20_1_mail_uses_its_rejection_sentence_with_the_reply_as_reason():
    out = _r04(verdicts=[{"verdict": "refuse"}])
    assert out["outcome"] == "refuse" and out["refuse_body"].startswith("Dear anh/chị [~nv.mau], yêu cầu xuất data key phần mềm")
    assert out["refuse_body"].endswith("Lý do: Anh không đồng ý. Đơn này đã xuất key rồi.")
    w7 = _r04(verdicts=[{"verdict": "refuse"}], request_id="handoff:wf_ams_sr_06_1.fptshop:ib_mail_send:FADS-1")
    assert w7["refuse_body"].startswith("Dear anh/chị [~nv.mau], anh khoi.mau không đồng ý cho yêu cầu xuất dữ liệu")  # #3047


def test_the_reason_is_capped_and_no_use_case_literal_is_in_an_expression():
    assert len(_r04(verdicts=[{"verdict": "refuse"}], reply_body="x" * 900)["refuse_reason"]) == 300
    step = next(s for s in _load(PACKS / "authoring/fragments/wf_ams_sr_data_export_mail_result.json")["workflow"]["definition"]
                ["steps"] if s["id"] == "r04_decide")
    exprs = json.dumps(step["params"]["derivations"], ensure_ascii=False)
    for literal in ("SR-20.1", "SR-06.1", "ICT5", "FADS-3347", "wf_ams_sr_"):
        assert literal not in exprs, literal
    hand = next(s for s in _load(PACKS / W7)["workflows"] if s["id"] == RESULT)["definition"]["steps"]
    w102 = next(s for s in hand if s["id"] == "r05_w102")["params"]["handoff_inputs"]
    w1 = _load(PACKS / "ams-w1-ticket-coordination.json")
    declared = {i["name"] for i in next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")["definition"]["inputs"]}
    assert {"pl", "epic", "team_comment"} <= set(w102) <= declared


def test_the_result_flow_reads_the_w1_tables_it_names():
    frag = _load(PACKS / "authoring/fragments/wf_ams_sr_data_export_mail_result.json")
    assert frag["external_tables"] == ["ams_use_case_routes", "ams_reject_replies"]
    routes = {r["workflow_id"]: r["use_case"] for r in _table(_load(PACKS / "ams-w1-ticket-coordination.json"), "ams_use_case_routes")}
    for row in _table(load_pack_file(W7), "ams_data_export_chains"):  # every chain row is reachable from its sender
        assert row["use_case"] in routes.values(), row["use_case"]


def test_an_all_passed_run_with_recipients_hands_one_mail(tmp_path, monkeypatch):
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    objects: dict[str, bytes] = {}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(objects))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: "mock")
    golden = GOLDEN / "wf_ams_sr_20_1.jsonl"
    lines = golden.read_text("utf-8").splitlines()
    case = json.loads(lines[1])
    d = case["expect"]["decisions"]
    for k in [k for k in d if k.startswith(("outputs.s03a_mail", "steps.s03", "run.status"))]:
        del d[k]
    d.update({"run.status": "succeeded", "outputs.s03a_mail.rows_derived.0.mail_state": "ready",
              "outputs.s03c_mail_send.target_workflow": "wf_mail_send",
              "outputs.s03c_mail_send.inputs.mail.to": ["nv.duyet.mau@fpt.com"],
              "outputs.s03c_mail_send.inputs.mail.correlation_id": "FADS-92001",
              "outputs.s03c_mail_send.inputs.mail.result_target": RESULT,
              "outputs.s03c_mail_send.inputs.mail.approver": "70480",
              "steps.s02e_handoff.status": "skipped"})
    path = tmp_path / golden.name
    path.write_text(lines[0] + "\n" + json.dumps(case, ensure_ascii=False) + "\n", "utf-8")
    pack = copy.deepcopy(load_pack_file(W2))
    w7 = copy.deepcopy(load_pack_file(W7))
    rows = next(t for t in w7["tables"] if t["name"] == "ams_data_export_chains")
    for r in rows["rows"]:
        r.update({"mail_to": ["nv.duyet.mau"], "mail_cc": []})
    pack["tables"] = [*pack["tables"], rows]  # synthetic accounts (the seed ships none)
    code, scores, _engine = run_golden(path, tmp_path / "out", compile_workflows(pack, "fptshop"), tenant="fptshop")
    assert code == 0, json.dumps(scores["cases"], ensure_ascii=False)[:2000]
    (body,) = [v.decode("utf-8") for k, v in objects.items() if k.endswith("body.html")]
    assert "58000000000000000020101" in body and "00920102 × 2" in body and "<script" not in body
