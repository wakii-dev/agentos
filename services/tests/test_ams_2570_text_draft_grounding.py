"""#2570 — a number the model drops a digit of never reaches the AMS comment.

``text_draft@1.1.0`` switches ``llm_generate``'s identifier grounding on (the rule and the op
are tested in ``test_llm_generate_grounding.py``); W1-02 1.53.0 moves its two drafting steps
(``s04_narrative``, ``s04k_conclusion_narrative``) onto it. Here: the pins, the step wiring,
the deterministic tail that keeps the conclusion when the draft is dropped, the approval
fingerprints (no auto-approval policy goes stale) and the golden cases — the model double
returns the real bad sentence («…đơn hàng (mã số 5800261373179585022234)…») for a ticket that
holds 58002613731795850222234 and the comment text is asserted exactly.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from services.runtime.executor import _resolve_value
from services.runtime.specs import expr_engine
from services.tests import test_s1_w1_pack as base

PACKS = Path(base.PACK_PATH).parent
HEAD = ("Phần tóm tắt tự động đã được bỏ vì có mã hoặc số chưa khớp với mô tả của phiếu; "
        "anh/chị xem trực tiếp mô tả của phiếu.")
#: sha256 of ``json.dumps(entry, sort_keys=True, ensure_ascii=False)`` of text_draft@1.0.0 on
#: origin/ci b2479b59 — 1.0.0 is published and immutable.
TEXT_DRAFT_1_0_0_SHA = "3b31f907445ddeee74f66d5ca805c5991d6eb595584125173b7396b2746c88e9"
#: step_fingerprint of the five W1-02 approval steps on origin/ci b2479b59: a change here makes
#: every auto-approval policy of that step "stale".
APPROVAL_FINGERPRINTS = {
    "s05_approval": "086d803dac2e9dc7ee9c2dfbde8e635f51ea7fd95ff91805df8e303c83c32909",  # #3166 R-14: guard skips monitor_confirm_run (require policy); #3047: show_when PL/Epic
    "s05h_chat_approval": "69f6a303e84b98daff4bacbfe07eb5ba2237deabb45d2368dc92cf1e8b27b239",
    "s05t_confirm_approval": "7c319a52c9eac315a26c6f0d6e0a2e6201150ae7eac15aaffd46b95f9447d456",
    "s05a_assign_approval": "9269b2610e308f2f2113b9926ab966034c3248e0d6e9fe2fca4f3766d199a6c8",
    "s05c_conclusion_approval": "9ba1d418015bea9056ca9cc4bf695bd91ab514d5484313522f87f7f545f96fcd",  # #2704; #3047: guard not final_assign_manual
    "s05cm_conclusion_manual_approval": "a03f1f653fd8b0f827510bcfb888dc0d0794f50d8164a8d93c059a543f02395d",  # #3047: AMS nhập Assignee
    "s05m_monitor_confirm_approval": "e716df6401ed15244d013439aaa1f2cd09130ab34375759bf945b91a863cf961",  # #3166 R-14: new card; #3246 guard not monitor_stale; #3287 nhãn ô «Monitor sẽ ghi»
}


def _library() -> dict:
    return json.loads((PACKS / "library-text.json").read_text(encoding="utf-8"))


def _entry(version: str) -> dict:
    return next(s for s in _library()["skills"]
                if s["skill_id"] == "text_draft" and s["version"] == version)


def _w1_02() -> dict:
    return next(w for w in base._pack()["workflows"] if w["id"] == "wf_ams_w1_02")["definition"]


def _step(sid: str) -> dict:
    return next(s for s in _w1_02()["steps"] if s["id"] == sid)


# ── library: text_draft@1.1.0 ────────────────────────────────────────────────


def test_text_draft_1_0_0_is_untouched():
    blob = json.dumps(_entry("1.0.0"), sort_keys=True, ensure_ascii=False).encode()
    assert hashlib.sha256(blob).hexdigest() == TEXT_DRAFT_1_0_0_SHA
    params = _entry("1.0.0")["spec"]["operations"][0]["params"]
    assert "ground_identifiers" not in params and "ungrounded_fallback" not in params


def test_text_draft_1_1_0_only_adds_the_check_and_the_tail():
    old, new = _entry("1.0.0")["spec"], _entry("1.1.0")["spec"]
    p_old, p_new = old["operations"][0]["params"], new["operations"][0]["params"]
    for key in ("prompt", "system_prompt", "feature", "model_tier", "max_tokens"):
        assert p_new[key] == p_old[key]  # no prompt / tier change ⇒ no eval (G7)
    assert p_new["ground_identifiers"] is True
    assert p_new["ungrounded_fallback"] == HEAD + "${fallback_tail?}"
    added = [i for i in new["inputs"] if i not in old["inputs"]]
    assert added == [{"name": "fallback_tail", "type": "string", "source": "skill",
                      "required": False, "description": added[0]["description"]}]
    assert _library()["pack_version"] == "1.4.0"


def test_the_head_sentence_is_plain_business_vietnamese():
    for technical in ("LLM", "mô hình", "model", "token", "prompt", "hash", "AI"):
        assert technical not in HEAD
    assert "mô tả của phiếu" in HEAD


def test_only_text_draft_1_1_0_switches_the_check_on():
    """Every other caller of ``llm_generate`` in the packs and the library keeps the op's
    default (off): a flag nobody asked for would change what they send."""
    on = []
    for path in sorted(PACKS.glob("*.json")):
        if path.parent.name in ("drafts", "trials", "authoring"):
            continue
        text = path.read_text(encoding="utf-8")
        if "ground_identifiers" in text:
            on.append(path.name)
    assert on == ["library-text.json"]
    flagged = [(s["skill_id"], s["version"]) for s in _library()["skills"]
               for op in s["spec"].get("operations") or []
               if "ground_identifiers" in (op.get("params") or {})]
    assert flagged == [("text_draft", "1.1.0")]


# ── W1-02 1.53.0 ─────────────────────────────────────────────────────────────


def test_both_drafting_steps_use_1_1_0_and_nothing_else_does():
    refs = {s["id"]: s["skill_ref"]["version"] for s in _w1_02()["steps"]
            if s.get("skill_ref", {}).get("skill_id") == "text_draft"}
    assert refs == {"s04_narrative": "1.1.0", "s04k_conclusion_narrative": "1.1.0"}
    assert _w1_02()["steps"] and next(w for w in base._pack()["workflows"]
                                      if w["id"] == "wf_ams_w1_02")["version"] == "2.4.0"  # #2934: W1-02 1.65.0


def test_overlay_and_draft_pin_the_same_text_draft_as_the_finished_pack():
    """``--finish`` = draft + overlay: both must carry the version the finished pack uses, or a
    regeneration silently puts text_draft@1.0.0 (no grounding) back. s04k exists only in the
    finished pack (not in the draft/overlay) — if it ever appears there it must match too."""
    finished = {s["id"]: s["skill_ref"]["version"] for s in _w1_02()["steps"]
                if s.get("skill_ref", {}).get("skill_id") == "text_draft"}
    overlay = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json")
                         .read_text("utf-8"))["workflows"]["wf_ams_w1_02"]["steps"]
    draft = next(w for w in json.loads((PACKS / "drafts/ams-w1-ticket-coordination.json")
                                       .read_text("utf-8"))["workflows"]
                 if w["id"] == "wf_ams_w1_02")["definition"]["steps"]
    draft = {s["id"]: s for s in draft}
    assert overlay["s04_narrative"]["skill_ref"] == {"skill_id": "text_draft",
                                                     "version": finished["s04_narrative"]}
    assert draft["s04_narrative"]["skill_ref"]["version"] == finished["s04_narrative"]
    for sid in ("s04k_conclusion_narrative",):
        for steps in (overlay, draft):
            if sid in steps:
                assert steps[sid]["skill_ref"]["version"] == finished[sid]


def test_s04k_passes_the_tail_through_inputs_with_an_optional_ref():
    step = _step("s04k_conclusion_narrative")
    assert step["inputs"]["fallback_tail"] == "${s02e_transform.rows_derived.0.fallback_tail?}"
    assert "fallback_tail" not in (step.get("params") or {})  # a run-time value: inputs only
    assert "fallback_tail" not in _step("s04_narrative")["inputs"]


def test_the_model_context_gains_no_field():
    assert set(_step("s04_narrative")["inputs"]["context"]) == {"issue_key", "summary",
                                                                "description"}
    assert set(_step("s04k_conclusion_narrative")["inputs"]["context"]) == {
        "issue_key", "summary", "description", "conclusion"}


def test_the_reply_refs_of_s02e_are_optional():
    row = _step("s02e_transform")["inputs"]["rows"][0]
    assert row["reply_result"] == "${reply_result?}"
    assert row["reply_cause"] == "${reply_cause?}"


def test_a_run_without_reply_values_still_resolves_the_s02e_columns():
    """The engine resolves step inputs fail-loud: a ref without `?` that has no value raises
    and would break every scan run (no reply_*); with `?` it is empty."""
    row = _step("s02e_transform")["inputs"]["rows"][0]
    got = _resolve_value({k: row[k] for k in ("reply_result", "reply_cause")}, {},
                         fail_loud=True)
    assert not got["reply_result"] and not got["reply_cause"]


def _tail_expr() -> str:
    derivations = _step("s02e_transform")["params"]["derivations"]
    return next(d["expr"] for d in derivations if d["as"] == "fallback_tail")


@pytest.mark.parametrize("result,cause,want", [
    ("R", "C", "\nKết quả kiểm tra: R\nLý do: C"),
    ("R", "", "\nKết quả kiểm tra: R"),
    ("R", None, "\nKết quả kiểm tra: R"),
    ("", "C", ""),
    (None, None, ""),
])
def test_the_tail_column_in_its_four_forms(result, cause, want):
    got = expr_engine.evaluate(_tail_expr(), {"col": {"reply_result": result,
                                                      "reply_cause": cause}})
    assert got == want


def test_resolving_s04k_inputs_without_any_reply_value_does_not_raise():
    """The real resolver, ``vars`` with neither reply_result nor reply_cause: the `?` refs
    give empty values, the run is not broken (a ref without `?` would raise)."""
    vars_ = {"issue_key": "TADS-1", "s02a_jira_get_issue": {"summary": "s", "description": "d"},
             "s02e_transform": {"rows_derived": [{"fallback_tail": ""}]}}
    got = _resolve_value(_step("s04k_conclusion_narrative")["inputs"], vars_)
    assert got["fallback_tail"] == ""
    assert not got["context"]["conclusion"]["result"]
    assert not got["context"]["conclusion"]["cause"]
    missing = {k: v for k, v in vars_.items() if k != "s02e_transform"}
    assert not _resolve_value(_step("s04k_conclusion_narrative")["inputs"],
                              missing)["fallback_tail"]


def test_approval_step_fingerprints_are_unchanged():
    from services.runtime import approval_auto_rules as shared
    from services.runtime import approval_step_policy as policy

    definition = _w1_02()
    got = {s["id"]: policy.step_fingerprint(definition, s["id"])
           for s in shared.approval_steps(definition)}
    assert got == APPROVAL_FINGERPRINTS


# ── the skill through the interpreter: the fallback keeps what the pack computed ──────────


def _run_skill(monkeypatch, inputs: dict, text: str) -> dict:
    import asyncio

    from services.api import config as cfg
    from services.runtime.ai import llm_service
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    monkeypatch.setattr(llm_service.LLMService, "complete",
                        lambda self, **kw: type("R", (), {"text": text})())
    monkeypatch.setattr(cfg.settings, "anthropic_api_key", "sk-test", raising=False)
    monkeypatch.setattr(cfg, "llm_mock_enabled", lambda override=None: False)
    spec = bind_usage(_entry("1.1.0"), {"instruction": "Tóm tắt."})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, inputs, extra={"run_id": "run_t", "step_id": "s04k_conclusion_narrative"}))
    return {"text": result.outputs["text"], "warnings": result.warnings}


BAD = "Requester nhờ kiểm tra log đơn hàng (mã số 5800261373179585022234) tại Shop 58002."
CONTEXT = {"description": "Nhờ kiểm tra log đơn hàng số 58002613731795850222234 tại shop 58002"}


def test_skill_drops_the_bad_sentence_and_keeps_the_conclusion(monkeypatch):
    tail = "\nKết quả kiểm tra: Đã thu đủ.\nLý do: đủ mã thanh toán."
    out = _run_skill(monkeypatch, {"context": CONTEXT, "fallback_tail": tail}, BAD)
    assert out["text"] == HEAD + tail
    assert out["warnings"] and "5800261373179585022234" not in out["warnings"][0]
    assert "digits" not in out["warnings"][0] and "llm_generate" not in out["warnings"][0]


def test_skill_without_a_tail_gives_the_head_only(monkeypatch):
    assert _run_skill(monkeypatch, {"context": CONTEXT}, BAD)["text"] == HEAD


def test_skill_keeps_a_sentence_with_the_right_number(monkeypatch):
    good = BAD.replace("5800261373179585022234", "58002613731795850222234")
    assert _run_skill(monkeypatch, {"context": CONTEXT}, good) == {"text": good, "warnings": []}


# ── the goldens: one per branch, exact comment text ───────────────────────────


def _golden_lines() -> list[dict]:
    lines = (base.GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines]


_CASES = ("reply_note_summary_dropped", "reply_no_note_summary_dropped",
          "scan_no_note_no_conclusion_summary_dropped", "scan_summary_with_the_right_number_kept")
_BODY = "outputs.s04e_comment_text.rows_derived.0.comment_body"


def _case(case_id: str) -> dict:
    return next(c for c in _golden_lines()[1:] if c["id"] == case_id)


def test_the_golden_tickets_hold_the_real_number_and_the_double_drops_a_digit():
    for case_id in _CASES[:3]:
        issue = _case(case_id)["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
        assert "58002613731795850222234" in issue["description"]


def test_golden_comment_texts_are_exact_per_branch():
    note = _case("reply_note_summary_dropped")["expect"]["decisions"]
    assert note[_BODY].startswith(HEAD + "\n\nĐơn 2610200001 — tổng hoá đơn")  # s04 + note
    tail = ("\nKết quả kiểm tra: Đơn 2610200001: Đã thu đủ.\nLý do: Đơn 2610200001: mọi mã "
            "thanh toán của đơn đều isPayment = True.")
    conclusion = _case("reply_no_note_summary_dropped")["expect"]["decisions"]
    assert conclusion[_BODY] == HEAD + tail  # s04k keeps the conclusion
    assert _case("scan_no_note_no_conclusion_summary_dropped")["expect"]["decisions"][_BODY] \
        == HEAD
    kept = _case("scan_summary_with_the_right_number_kept")["expect"]["decisions"][_BODY]
    assert kept == "Requester nhờ kiểm tra log đơn hàng (mã số 58002613731795850234) tại Shop 58002."


@pytest.mark.parametrize("case_id", _CASES)
def test_new_golden_cases_pass_on_the_real_op(tmp_path, case_id):
    from services.tests._golden_fake_engine import compile_workflows

    lines = (base.GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    golden = tmp_path / "one.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(_case(case_id), ensure_ascii=False)])
                      + "\n", "utf-8")
    rc, scores = base._score(compile_workflows(base._pack(), base.TENANT), golden,
                             tmp_path / "out")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
