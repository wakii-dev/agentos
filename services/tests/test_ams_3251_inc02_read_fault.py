"""#3251 (spec ams-inc-02-1-aegis / ams-inc-02-2-aegis; owner 2026-12-16) — wf_ams_inc_02_1 1.8.1, wf_ams_inc_02_2 1.7.1:
a display read that gives NO usable result (the picture cannot be downloaded — auth, timeout, busy, server error —, the OCR /
vision / claim model fails, the step degrades or is skipped) is only MEASURED, never SAID: the conclusion, the comment and
the hand-off are the ones of the switch-OFF path, character for character. A read that succeeds still concludes.

Every case runs the SHIPPED pack on the real fake engine twice — switch ON (shipped) and switch OFF (forced) — and the
tail of the workflow (decision, evidence, comment, hand-off, run status) must be identical. Offline, no DB.
"""
from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

import pytest

from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.workforce_seed import load_pack
from services.tests import _w4_inc022_doubles as doubles
from services.tests import test_ams_3227_inc022_display as t22
from services.tests._golden_fake_engine import GoldenMocks, compile_workflows, run_golden
from services.tests.test_ams_2389_inc022_rules import _derive

PACK_ID = "ams-w4-channel-integration-check"
TENANT = "fptshop"
FIXTURES = Path(__file__).parent / "fixtures"
WF21, WF22 = "wf_ams_inc_02_1", "wf_ams_inc_02_2"
#: the steps from the decision to the hand-off: what a person (the comment) and the next workflow (W1-02 / W1-04) see
TAIL = {
    WF21: ("s08a_detect", "s08b0_view", "s08b1_display_rows", "s08b_result", "s08c_evidence", "s08d_ticket_note",
           "s08e_handoff", "s08f_handoff"),
    WF22: ("s03a_detect", "s03b_result", "s03c_evidence", "s03b2_display_rows", "s03c2_display_evidence",
           "s03d_ticket_note", "s03e_reply_handoff", "s03f_handoff"),
}
SWITCH_STEP = {WF21: "s00b_media_check", WF22: "s00c_inputs"}
SWITCH = "display_conclusion_on"
CHECK = {WF21: "s08a_detect", WF22: "s03a_detect"}


# ── how a jira-files fault is injected ───────────────────────────────────────────────────────────────
def _jira_files_raises(monkeypatch, reason: str) -> None:
    """``jira-files.jira_get_attachment`` answers like the platform does when the owner secret / the Monitor session
    is refused (``auth``, the CI state of #3243) or the call times out: the hub raises ``McpCallError``."""
    real = GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        if (server, tool) == ("jira-files", "jira_get_attachment"):
            raise McpCallError(f"jira-files.jira_get_attachment: {reason}", reason=reason)
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(GoldenMocks, "run", run)


FAULTS = ["server_error", "image_busy", "auth", "timeout"]


def _apply_fault(monkeypatch, case: dict, fault: str) -> None:
    if fault in ("auth", "timeout"):
        _jira_files_raises(monkeypatch, fault)
        return
    case["mock"].setdefault("fixtures", {})["jira-files"] = {"jira-files.jira_get_attachment": f"__{fault}__"}
    case["mock"]["records"].pop("jira-files", None)


# ── the run helper: a case on the shipped pack, switch forced ───────────────────────────────────────
def _pack(wf: str, on: bool) -> dict:
    pack = copy.deepcopy(load_pack(PACK_ID))
    step = next(s for w in pack["workflows"] if w["id"] == wf for s in w["definition"]["steps"]
                if s["id"] == SWITCH_STEP[wf])
    step["inputs"]["rows"][0][SWITCH] = on
    return pack


def _golden(wf: str) -> list[dict]:
    return [json.loads(x) for x in (FIXTURES / "workflow_golden" / f"{wf}.jsonl").read_text("utf-8").splitlines() if x]


def _run(wf: str, case: dict, on: bool) -> dict:
    """The case on the shipped pack with the switch forced ``on``: ``{tail steps: outputs + status, run status}``."""
    with tempfile.TemporaryDirectory() as tmp:
        g = Path(tmp) / "g.jsonl"
        g.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [_golden(wf)[0], case]), "utf-8")
        out = Path(tmp) / "out"
        out.mkdir()
        with pytest.MonkeyPatch.context() as mp:
            kw = doubles.doubles(mp, wf)
            run_golden(g, out, compile_workflows(_pack(wf, on), TENANT), tenant=TENANT, **kw)
        r = json.loads((out / "results.jsonl").read_text("utf-8").splitlines()[0])
    run = r["run"]
    steps = {s["step_id"]: s["status"] for s in run.get("steps") or []}
    return {"status": run.get("status"), "steps": {k: steps.get(k) for k in TAIL[wf]},
            "outputs": {k: (run["outputs"] or {}).get(k) for k in TAIL[wf]}, "_all_steps": steps}


def _same_as_off(wf: str, case: dict, monkeypatch=None) -> tuple[dict, dict]:
    on, off = _run(wf, case, True), _run(wf, case, False)
    assert on["status"] == off["status"], (on["status"], off["status"])
    assert on["steps"] == off["steps"]
    for sid in TAIL[wf]:
        assert json.dumps(on["outputs"][sid], ensure_ascii=False, sort_keys=True) == json.dumps(
            off["outputs"][sid], ensure_ascii=False, sort_keys=True), sid
    return on, off


def _check(res: dict, wf: str) -> str:
    out = res["outputs"][CHECK[wf]]["decisions"]
    out = out["records"] if isinstance(out, dict) and out.get("__kind__") else out
    return out[0]["check_id"]


# ── INC-02.2: the Web page picture is the only reading that can fail ──────────────────────────────────
@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("claim", [t22.RAM_NO_CLAIM, t22.RAM_CLAIM + ". (đọc lời báo lỗi)"], ids=["no-claim", "claim-model-down"])
def test_022_a_picture_that_cannot_be_downloaded_concludes_as_switch_off(monkeypatch, fault, claim):
    case = t22._case("f", claim, ("web-ram-trong-that.png",), key="FADS-97951")
    _apply_fault(monkeypatch, case, fault)
    on, off = _same_as_off(WF22, case)
    assert _check(on, WF22) == "spec_match" and on["status"] == "succeeded"
    assert on["steps"]["s03f_handoff"] == "succeeded" and on["steps"]["s03e_reply_handoff"] != "succeeded"


@pytest.mark.parametrize("picture", ["web-khong-co-trong-bang.png", doubles.OCR_DOWN],
                         ids=["ocr-reads-nothing", "ocr-service-down"])
def test_022_an_ocr_failure_concludes_as_switch_off(picture):
    case = t22._case("o", t22.RAM_NO_CLAIM, (picture,), key="FADS-97952")
    on, _off = _same_as_off(WF22, case)
    assert _check(on, WF22) == "spec_match" and on["status"] == "succeeded"
    assert "Lỗi hệ thống" not in json.dumps(on["outputs"], ensure_ascii=False)


def test_022_a_claim_model_that_fails_concludes_as_switch_off_without_a_picture_read():
    case = t22._case("c", t22.RAM_CLAIM + ". đọc lời báo lỗi", ("anh-chat-khac.png",), key="FADS-97953")
    on, _off = _same_as_off(WF22, case)
    assert _check(on, WF22) == "spec_match" and on["status"] == "succeeded"


def test_022_a_read_that_succeeds_still_concludes_and_a_failed_picture_never_hides_the_words():
    ok = t22._case("ok", t22.RAM_CLAIM + ".", ("web-ram-trong-that.png",), key="FADS-97954")
    assert _check(_run(WF22, ok, True), WF22) == "web_display_mismatch"
    assert _check(_run(WF22, ok, False), WF22) == "spec_match"


def test_022_the_failure_is_measured_not_said():
    """The facts keep the measurement (``claim_read_seen`` / ``image_read_seen``) and say nothing."""
    row = {"cases": [], "rows": [], "r_claim": [{"index": 0, "status": "failed", "reason": "model_down"}],
           "i_claim": [None], "image_errors": [{"file": "a.png", "why": "tải ảnh từ Jira lỗi"}],
           SWITCH: True}
    got = _derive("s02g_display_check", row)
    assert got["claim_read_seen"] is True and got["image_read_seen"] is True
    assert got["display_error_lines"] == [] and got["display_read_failed"] is False and got["n_display"] == 0


# ── INC-02.1 ───────────────────────────────────────────────────────────────────────────────────────
def _case21(case_id: str, **over) -> dict:
    c = copy.deepcopy(next(x for x in _golden(WF21)[1:] if x["id"] == case_id))
    c["id"] = "f_" + case_id
    c["expect"]["decisions"] = {"human_approvals": 0}   # the golden needs one expectation; the test compares ON with OFF
    for k, v in over.items():
        c[k] = v
    return c


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("case_id", ["inc021_display_image_cod", "inc021_display_image_vision_value_not_in_comment",
                                      "inc021_display_image_dep_label"])
# picture-only tickets: words that read fine would still conclude (covered by the claim tests)
def test_021_a_picture_that_cannot_be_downloaded_concludes_as_switch_off(monkeypatch, fault, case_id):
    """CONTROL cases, not the regression of the image-error line (review P2-2, checked): they stay green on the pre-#3251 pack.
    Two causes. (1) The golden fake engine keeps a degraded item as ``succeeded`` (its ``_for_each`` hands ``step_for_each.collect``
    the flat degraded output, the platform wraps it under ``output`` and marks ``report[].status = degraded``), so the fault
    never reaches ``s00n_image_read.image_errors``; with that marking patched in, it does. (2) Even then a picture-only ticket
    concludes ``config_ok``, a conclusion that never prints ``error_lines``: the old line «Lỗi hệ thống khi đọc ảnh…» only showed
    beside another failed read (``lookup_error``). That bug is pinned at the facts level, red when #3251 is removed:
    ``test_ams_3204…::test_t09_a_failed_picture_read…`` and ``test_021_the_failure_is_measured_not_said…`` below."""
    case = _case21(case_id)
    _apply_fault(monkeypatch, case, fault)
    on, off = _same_as_off(WF21, case)
    assert _check(on, WF21) == _check(off, WF21)
    assert on["status"] == off["status"]


def _rename_picture(case: dict, new: str) -> None:
    jr = case["mock"]["records"]["jira-requester-read"][0]["outputs"]["jira_get_issue"]
    for a in jr["attachments"]:
        a["filename"] = new
    for rec in case["mock"]["records"].get("jira-files", []):
        o = rec["outputs"]["jira_get_attachment"]
        o["filename"] = new
        o["base64"] = o["base64"].rsplit("/", 1)[0] + "/" + new


def test_021_an_ocr_failure_concludes_as_switch_off():
    case = _case21("inc021_display_image_cod")
    _rename_picture(case, "checkout-khong-co-trong-bang.png")
    on, off = _same_as_off(WF21, case)
    assert _check(on, WF21) == "config_ok" == _check(off, WF21)


@pytest.mark.parametrize("case_id", ["inc021_display_claim_only_cod", "inc021_display_paid_mismatch_claim_secondary",
                                      "inc021_display_promo_wrong_claim_secondary"])
def test_021_a_claim_model_that_fails_concludes_as_switch_off(monkeypatch, case_id):
    monkeypatch.setattr(doubles, "CLAIMS", {"đọc lời báo lỗi": None, **doubles.CLAIMS})
    case = _case21(case_id)
    jr = case["mock"]["records"]["jira-requester-read"][0]["outputs"]["jira_get_issue"]
    jr["description"] = jr["description"] + " (đọc lời báo lỗi)"
    on, off = _same_as_off(WF21, case)
    assert _check(on, WF21) == _check(off, WF21)
    assert "lời báo" not in json.dumps(on["outputs"]["s08d_ticket_note"], ensure_ascii=False)


def test_021_a_read_that_succeeds_still_concludes():
    case = _case21("inc021_display_image_cod")
    assert _check(_run(WF21, case, True), WF21) == "web_display_mismatch"
    assert _check(_run(WF21, case, False), WF21) == "config_ok"


def test_021_the_failure_is_measured_not_said_and_adds_no_error_line_to_another_failed_read():
    """s07c: another read fails (the order) — the Monitor's error lines are those of the 7 data reads only."""
    from services.tests.test_ams_3204_inc021_display import REAL, _facts

    bad = {"status": "failed", "reason": "http"}
    err = {"file": "a.png", "why": "tải ảnh từ Jira lỗi"}
    claim = [{"index": 0, "status": "failed", "reason": "model_down"}]
    base = _facts(REAL, r_pay=[bad], i_pay=[None])
    got = _facts(REAL, r_pay=[bad], i_pay=[None], image_errors=[err], r_claim=claim)
    assert got["claim_read_seen"] is True and got["claim_read_failed"] is False
    assert got["error_lines"] == base["error_lines"] and len(base["error_lines"]) == 1
    for k in ("state", "lookup_failed", "status_label", "detail", "display_mismatch"):
        assert got[k] == base[k], k
