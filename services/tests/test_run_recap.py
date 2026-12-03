"""Spec ``kb-chat-run-recap`` R-1–R-4, R-6, R-8: the fact pack, the verifier and the
composer of the KB chat run recap.

The fact pack (:mod:`run_recap_facts`) is pure and tested as such. ``compose`` runs the REAL
redactor, parser and verifier; only the model and the guard endpoint are doubled at the
module's own seams (``_complete``, ``_guard_input``, ``_guard_output`` — same names as
``run_summary_narrative``). The tenant switch reads a real migrated PostgreSQL (``pg_store``).

Red when removed:
* ``group_of`` rejected / cancelled rule → a refused or cancelled run gets a model call;
* the number / URL / code / tone / length checks of ``verify`` → each case below is shown;
* the closed action set → a model-picked "retry_later" on a success is shown;
* the input guard → the model is called on input the guard refused;
* the output guard / leftover-token check → blocked or tokenised text is shown;
* the provider check → run output is sent to an external provider.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import kb_tone
from services.runtime.ai import run_recap as rr
from services.runtime.ai import run_recap_facts as rf
from services.runtime.ai.chat_run_followup import RECHECK_LABEL

TENANT = "fptshop"
DEFINITION = {"steps": [{"id": "s1", "title": "Đọc bảng kê"}, {"id": "s2", "name": "Gửi kết quả"},
                        {"id": "s3"}]}
RUN_OK = {"run_id": "run_rc_1", "status": "succeeded", "tenant_id": TENANT}
RUN_FAILED = {"run_id": "run_rc_2", "status": "failed", "tenant_id": TENANT,
              "error": "TimeoutError: không phản hồi sau 30 giây"}
STEPS_OK = [
    {"step_id": "s1", "status": "succeeded",
     "outputs_json": {"rows": [{"ma": "HR-1234", "so_tien": 1500}, {"ma": "HR-1235"}],
                      "total": 12, "_trace": "internal"}},
    {"step_id": "s2", "status": "succeeded",
     "outputs_json": {"link": "https://portal.example.com/t/77", "ok": True}},
]


def _facts(run=RUN_OK, steps=STEPS_OK, *, recheck=False):
    return rf.build(run, steps, DEFINITION, workflow_name="Đối chiếu bảng kê", recheck=recheck)


# ── R-1: which runs get a recap ──────────────────────────────────────────────

@pytest.mark.parametrize(("status", "outcome", "group"), [
    ("succeeded", None, "success"), ("partially_failed", None, "success"),
    ("succeeded", "rejected", None),                 # refused approval: REJECTED_TEXT says it
    ("failed", None, "failure"), ("degraded", None, "failure"),
    ("cancelled", None, None), ("running", None, None), ("awaiting_approval", None, None),
    ("pending", None, None),
])
def test_group_of_the_phase_and_outcome_table(status, outcome, group):
    run = {"status": status, "outcome": outcome}
    assert rf.group_of(run) == group
    assert (rf.build(run, [], DEFINITION, workflow_name="x", recheck=False) is None) \
        == (group is None)


@pytest.mark.parametrize(("group", "recheck", "actions"), [
    ("success", False, ("none", "open_run")),
    ("success", True, ("none", "open_run", "recheck")),
    ("failure", False, ("none", "open_run", "retry_later", "contact_owner")),
    ("failure", True, ("none", "open_run", "retry_later", "contact_owner", "recheck")),
])
def test_allowed_actions_is_a_closed_set(group, recheck, actions):
    assert rf.allowed_actions(group, recheck=recheck) == actions
    assert set(actions) <= set(rf.ACTIONS)


# ── R-2: the fact pack ───────────────────────────────────────────────────────

def test_the_pack_shape_labels_order_and_leaves():
    facts = _facts()
    assert set(facts) == {"workflow", "outcome", "run_status", "run_error", "steps",
                          "allowed_actions", "truncated"}
    assert facts["workflow"] == "Đối chiếu bảng kê" and facts["outcome"] == "success"
    assert [s["step"] for s in facts["steps"]] == ["Đọc bảng kê", "Gửi kết quả"]
    outputs = facts["steps"][0]["outputs"]
    assert outputs == {"rows[]": 2, "rows[0].ma": "HR-1234", "rows[0].so_tien": 1500,
                       "rows[1].ma": "HR-1235", "total": 12}      # "_trace" skipped
    assert facts["allowed_actions"] == ["none", "open_run"] and facts["truncated"] is False
    json.dumps(facts)                                              # JSON-serialisable


def test_the_label_falls_back_to_name_then_id():
    steps = [{"step_id": "s2", "status": "succeeded"}, {"step_id": "s3", "status": "succeeded"},
             {"step_id": "s9", "status": "succeeded"}]
    labels = [s["step"] for s in _facts(steps=steps)["steps"]]
    assert labels == ["Gửi kết quả", "s3", "s9"]


def test_the_same_rows_give_the_same_bytes():
    """Determinism (R-2): key order of the stored JSONB does not matter."""
    a = [{"step_id": "s1", "status": "succeeded", "outputs_json": {"b": 1, "a": {"y": 2, "x": 3}}}]
    b = [{"step_id": "s1", "status": "succeeded", "outputs_json": {"a": {"x": 3, "y": 2}, "b": 1}}]
    dump = lambda f: json.dumps(f, ensure_ascii=False).encode("utf-8")  # noqa: E731
    assert dump(_facts(steps=a)) == dump(_facts(steps=b)) == dump(_facts(steps=a))


def test_leaf_caps_strings_arrays_and_count():
    long = "x" * (rf.MAX_STRING_CHARS + 50)
    many = {f"k{i:02d}": i for i in range(rf.MAX_LEAVES_PER_STEP + 10)}
    outputs = rf.step_outputs({"items": [{"v": i} for i in range(7)], "note": long})
    assert outputs["items[]"] == 7
    assert [k for k in outputs if k.startswith("items[") and k != "items[]"] == \
        [f"items[{i}].v" for i in range(rf.MAX_ARRAY_SAMPLE)]
    assert outputs["note"] == "x" * rf.MAX_STRING_CHARS
    assert len(rf.step_outputs(many)) == rf.MAX_LEAVES_PER_STEP


def test_secret_looking_keys_are_masked_at_any_depth():
    outputs = rf.step_outputs({"api_key": "k1", "Authorization": "Bearer abc",
                               "session_cookie": "c1", "db_password": "p1",
                               "nested": {"refresh_token": "t1", "kept": "ok"}})
    assert outputs == {"Authorization": rf.MASKED, "api_key": rf.MASKED,
                       "db_password": rf.MASKED, "nested.kept": "ok",
                       "nested.refresh_token": rf.MASKED, "session_cookie": rf.MASKED}


def test_errors_keep_the_type_and_lose_urls_and_addresses():
    err = ("ConnectionError: cannot reach 192.0.2.10:5432, see "
           "https://internal.example.com/runbook?id=3 or www.example.com/x")
    assert rf.scrub_error(err) == ("ConnectionError: cannot reach [địa chỉ]:5432, see [link] "
                                   "or [link]")
    assert rf.scrub_error("E: " + "y" * 900) == ("E: " + "y" * 900)[:rf.MAX_ERROR_CHARS]
    assert rf.scrub_error("   ") is None


def test_a_failed_step_shows_its_error_not_its_outputs():
    steps = [{"step_id": "s1", "status": "failed", "outputs_json": {"partial": 3},
              "error": "ValueError: thiếu cột so_tien"}]
    facts = _facts(RUN_FAILED, steps)
    assert facts["outcome"] == "failure" and facts["run_error"] == RUN_FAILED["error"]
    assert facts["steps"] == [{"step": "Đọc bảng kê", "status": "failed", "outputs": {},
                               "error": "ValueError: thiếu cột so_tien"}]
    assert facts["allowed_actions"] == ["none", "open_run", "retry_later", "contact_owner"]


def test_over_budget_drops_outputs_from_the_last_step_first():
    big = {f"k{i:02d}": "v" * rf.MAX_STRING_CHARS for i in range(rf.MAX_LEAVES_PER_STEP)}
    steps = [{"step_id": f"s{i}", "status": "succeeded", "outputs_json": big} for i in range(8)]
    facts = _facts(steps=steps)
    assert len(json.dumps(facts, ensure_ascii=False).encode("utf-8")) <= rf.MAX_FACT_BYTES
    assert facts["truncated"] is True
    assert facts["steps"][0]["outputs"] and not facts["steps"][-1]["outputs"]
    assert len(facts["steps"]) == 8                      # steps stay, their outputs go


def test_over_budget_errors_are_cut_and_the_cap_always_holds():
    steps = [{"step_id": f"s{i}", "status": "failed", "error": "E: " + "z" * 600}
             for i in range(40)]
    facts = _facts(RUN_FAILED, steps)
    assert len(json.dumps(facts, ensure_ascii=False).encode("utf-8")) <= rf.MAX_FACT_BYTES
    assert facts["truncated"] is True
    assert all(len(s["error"]) <= 200 for s in facts["steps"])


def test_output_values_are_the_outputs_only():
    values = rf.output_values(_facts())
    assert {"HR-1234", "12", "https://portal.example.com/t/77", "True"} <= values
    assert "Đối chiếu bảng kê" not in values


# ── R-4: the verifier, branch by branch ──────────────────────────────────────

def test_a_grounded_sentence_passes():
    facts = _facts()
    assert rr.verify("Anh chị ơi, em đối chiếu xong 12 dòng, có mã HR-1234 và 1.500 đồng.",
                     facts) is None


@pytest.mark.parametrize(("text", "reason"), [
    ("Em đối chiếu xong 13 dòng.", "ungrounded_number"),                         # (a)
    ("Em đã gửi kết quả ở https://evil.example.com/x nha.", "unknown_url"),        # (b)
    ("Em đã tạo phiếu HR-9999 cho anh chị.", "unknown_code"),                      # (b)
    ("Tôi đã chạy xong quy trình cho bạn.", "tone"),                               # (c)
    ("Em xong rồi. " * 60, "too_long"),                                            # (d)
])
def test_each_verifier_branch_holds_its_case(text, reason):
    assert rr.verify(text, _facts()) == reason


def test_a_url_and_a_number_written_in_the_data_may_be_repeated():
    assert rr.verify("Kết quả ở https://portal.example.com/t/77 nha anh chị.", _facts()) is None
    failed = _facts(RUN_FAILED, [])
    assert rr.verify("Hệ thống không phản hồi sau 30 giây, anh chị thử lại giúp em.",
                     failed) is None
    assert rr.verify("Không phản hồi sau 31 giây.", failed) == "ungrounded_number"


@pytest.mark.parametrize(("text", "reason"), [
    ("Em tạo phiếu HR-123 rồi nha.", "unknown_code"),          # a prefix of HR-1234
    ("Em tạo phiếu hr-4242 rồi nha.", "unknown_code"),         # lower case is a code too
    ("Em ghi cho EMAIL_ADDRESS_12 rồi nha.", "unknown_code"),  # a token no map issued
    ("Xem ở https://portal.example.com/t nha.", "unknown_url"),  # a cut-down link
    ("Tỷ lệ khớp 12% nha anh chị.", "ungrounded_number"),     # 12 rows is no 12 %
])
def test_codes_urls_and_percentages_must_match_whole(text, reason):
    assert rr.verify(text, _facts()) == reason


def test_a_percentage_written_in_the_data_may_be_repeated():
    steps = [{"step_id": "s1", "status": "succeeded", "outputs_json": {"ty_le": "88%"}}]
    assert rr.verify("Tỷ lệ khớp 88% nha anh chị.", _facts(steps=steps)) is None


def test_errors_and_strings_lose_internal_hosts_and_credentials():
    err = ("ConnectionError: cannot reach db.agentos-infra.svc.cluster.local:5432; "
           "Authorization: Bearer abcdef123456 token=xyz789")
    scrubbed = rf.scrub_error(err)
    for leaked in ("svc.cluster.local", "5432", "abcdef123456", "xyz789"):
        assert leaked not in scrubbed, leaked
    assert scrubbed.startswith("ConnectionError: cannot reach [địa chỉ];")
    assert rf.step_outputs({"note": "gọi lại với api_key=sk_live_1"}) == \
        {"note": f"gọi lại với api_key={rf.MASKED}"}


def test_a_code_from_an_error_is_not_an_output():
    """Codes may come from step OUTPUTS only: an error is the tool's words, not a fact."""
    run = dict(RUN_FAILED, error="ValueError: phiếu SR-42 không tồn tại")
    assert rr.verify("Phiếu SR-42 không tồn tại.", _facts(run, [])) == "unknown_code"


RUN_DEGRADED = {"run_id": "run_rc_3", "status": "degraded", "tenant_id": TENANT,
                "error": "Kết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại và trạng thái ticket."}


@pytest.mark.parametrize("text", [
    "Lượt chạy không thành công vì kết luận không cần chuyển đội dự án.",
    "Quy trình thất bại ở bước chuyển đội.",
    "Lượt chạy bị lỗi, em giữ nguyên người phụ trách.",
])
def test_a_degraded_run_is_never_called_failed(text):
    """#2680 (TADS-68112, W1-02 degraded by rule #2477): the run ended with a result and a
    reason; a recap calling it failed is held."""
    assert rr.verify(text, _facts(RUN_DEGRADED, STEPS_OK)) == "degraded_as_failed"


def test_a_degraded_run_said_plainly_is_shown_and_failed_runs_keep_their_words():
    ok = "Em đã kiểm xong, kết luận không cần chuyển đội dự án nên giữ nguyên người phụ trách và trạng thái ticket."
    assert rr.verify(ok, _facts(RUN_DEGRADED, STEPS_OK)) is None
    assert rr.verify("Lượt chạy không thành công: hệ thống không phản hồi sau 30 giây.",
                     _facts(RUN_FAILED, [])) is None


def test_the_prompt_tells_the_model_how_to_speak_of_a_degraded_run():
    assert "run_status = degraded" in rr._SYSTEM_PROMPT
    assert "KHÔNG viết 'không thành công'" in rr._SYSTEM_PROMPT


# ── compose (R-3, R-4, R-2 redaction) ────────────────────────────────────────

@pytest.fixture()
def doubles(monkeypatch):
    calls: dict = {"model": 0, "text": "", "in": True, "out": True}

    def complete(prompt, *, tenant_id, run_id):
        calls["model"] += 1
        calls["prompt"] = prompt
        return calls["text"]

    monkeypatch.setattr(rr, "_complete", complete)
    monkeypatch.setattr(rr, "_guard_input", lambda *a, **k: calls["in"])
    monkeypatch.setattr(rr, "_guard_output", lambda *a, **k: calls["out"])
    return calls


def _reply(recap, action="open_run"):
    return json.dumps({"recap": recap, "action": action}, ensure_ascii=False)


def test_a_grounded_recap_is_verified(doubles):
    doubles["text"] = "```json\n" + _reply("Anh chị ơi, em đối chiếu xong 12 dòng rồi nha.") \
        + "\n```"
    out = rr.compose(_facts(), tenant_id=TENANT, run_id="run_rc_1")
    assert out == rr.Recap("verified", text="Anh chị ơi, em đối chiếu xong 12 dòng rồi nha.",
                           action="open_run")
    assert "Đối chiếu bảng kê" in doubles["prompt"] and '"total": 12' in doubles["prompt"]


@pytest.mark.parametrize(("raw", "reason"), [
    (_reply("Em đối chiếu xong 99 dòng."), "ungrounded_number"),
    (_reply("Em đã tạo phiếu HR-7777."), "unknown_code"),
    (_reply("Xem ở https://evil.example.com nha anh chị."), "unknown_url"),
    (_reply("Em xong rồi nha.", "retry_later"), "action_not_allowed"),   # success: not offered
    (_reply("Em xong rồi nha.", "call_ceo"), "action_not_allowed"),
    ("Em xong rồi, không có JSON.", "unparseable"),
    (_reply(""), "unparseable"),
    (_reply("Khách «NAME_7» có 12 dòng."), "leftover_token"),
])
def test_anything_unverified_is_held(doubles, raw, reason):
    doubles["text"] = raw
    assert rr.compose(_facts(), tenant_id=TENANT, run_id="r") == rr.Recap("held", reason=reason)


def test_the_output_guard_holds_a_verified_sentence(doubles):
    doubles["text"], doubles["out"] = _reply("Em đối chiếu xong 12 dòng."), False
    assert rr.compose(_facts(), tenant_id=TENANT, run_id="r") == \
        rr.Recap("held", reason="output_guard")


def test_input_guard_block_means_no_model_call(doubles):
    doubles["in"] = False
    assert rr.compose(_facts(), tenant_id=TENANT, run_id="r") == \
        rr.Recap("none", reason="input_guard")
    assert doubles["model"] == 0


def test_a_redaction_or_model_fault_means_no_recap(doubles, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(rr, "_complete", boom)
    assert rr.compose(_facts(), tenant_id=TENANT, run_id="r").outcome == "none"
    monkeypatch.setattr(rr, "_redact", boom)
    calls = {"model": 0}
    monkeypatch.setattr(rr, "_complete", lambda *a, **k: calls.update(model=1) or "")
    assert rr.compose(_facts(), tenant_id=TENANT, run_id="r") == \
        rr.Recap("none", reason="redaction_failed")
    assert calls["model"] == 0


def test_pii_in_outputs_never_reaches_the_model_and_comes_back_on_the_way_out(doubles):
    steps = [{"step_id": "s1", "status": "succeeded",
              "outputs_json": {"nguoi_nhan": "an.nguyen@example.com", "total": 12}}]
    facts = _facts(steps=steps)
    doubles["text"] = "{}"
    rr.compose(facts, tenant_id=TENANT, run_id="r")
    assert "an.nguyen@example.com" not in doubles["prompt"]
    token = next(t for t in doubles["prompt"].split('"') if t.startswith("«EMAIL"))
    doubles["text"] = _reply(f"Em đã gửi 12 dòng cho {token} rồi nha.")
    out = rr.compose(facts, tenant_id=TENANT, run_id="r")
    assert out.outcome == "verified" and "an.nguyen@example.com" in out.text


def test_the_model_call_is_capped_self_hosted_tier_and_idempotent(monkeypatch):
    seen: dict = {}

    class FakeLLM:
        def complete(self, **kw):
            seen.update(kw)
            return type("R", (), {"text": "ok"})()

    monkeypatch.setattr("services.runtime.ai.llm_service.LLMService", FakeLLM)
    assert rr._complete("p", tenant_id="t", run_id="r9") == "ok"
    assert seen["feature"] == "run.recap" and seen["model_tier"] == "light"
    assert seen["max_tokens"] == rr.MAX_TOKENS and seen["timeout"] == rr.TIMEOUT_SECONDS
    assert seen["idempotency_key"] == "run.recap:r9"
    assert seen["metadata"]["dataset_kind"] == "synthetic"
    assert seen["metadata"]["redaction_policy_key"] == "generic/run.recap"
    assert "response_format" not in seen and "JSON" in seen["system_prompt"]


def test_the_feature_is_on_the_light_tier():
    from services.runtime.ai.llm_feature_tier import FEATURE_TIER

    assert FEATURE_TIER[rr.FEATURE] == "light"


# ── R-3: the code-owned action line ──────────────────────────────────────────

def test_every_action_line_is_in_tims_voice():
    from services.runtime.ai import kb_persona

    assert set(kb_persona.RECAP_ACTION_COPY) == set(rf.ACTIONS) - {"none"}
    for text in kb_persona.RECAP_ACTION_COPY.values():
        assert kb_tone.lint(text) == [], text
        assert kb_persona.ADDRESS in text.lower()
    assert f"«{RECHECK_LABEL}»" in kb_persona.RECAP_ACTION_RECHECK


@pytest.mark.parametrize(("action", "tail"), [
    ("open_run", "\nAnh chị xem chi tiết ở trang lượt chạy: /runs/run_x"),
    ("retry_later", "\nAnh chị thử chạy lại sau ít phút giúp em nha, chi tiết ở: /runs/run_x"),
    ("contact_owner", "\nAnh chị báo người phụ trách quy trình xem giúp, chi tiết ở: /runs/run_x"),
    ("recheck", f"\nAnh chị đăng nhập xong thì bấm «{RECHECK_LABEL}» giúp em nha."),
    ("none", ""),
])
def test_each_action_gives_its_code_owned_line(monkeypatch, action, tail):
    from services.runtime import run_summary

    monkeypatch.setattr(run_summary, "portal_run_link", lambda run_id, tenant: f"/runs/{run_id}")
    recap = rr.Recap("verified", text="Em xong rồi nha.", action=action)
    assert rr.message_text(recap, run_id="run_x", tenant_id=TENANT) == "Em xong rồi nha." + tail


# ── R-6: on by default, off per tenant, self-hosted only ─────────────────────

def test_the_tenant_switch_has_three_states(pg_store):
    from services.runtime.tenant_config_store import set_value

    assert rr.enabled(pg_store, TENANT) is True                    # absent ⇒ ON
    for value, on in (("false", False), ("OFF", False), ("0", False), ("no", False),
                      ("true", True)):
        set_value(pg_store, TENANT, rr.TENANT_KEY, value)
        assert rr.enabled(pg_store, TENANT) is on, value


def test_only_a_self_hosted_light_tier_counts(monkeypatch, pg_store):
    monkeypatch.setenv("LLM_PROVIDER_LIGHT", "openai_compat")
    assert rr.self_hosted() is True
    assert rr.expected(RUN_OK, pg_store) is True
    assert rr.expected(dict(RUN_OK, status="cancelled"), pg_store) is False
    monkeypatch.setenv("LLM_PROVIDER_LIGHT", "anthropic")
    assert rr.self_hosted() is False
    assert rr.expected(RUN_OK, pg_store) is False


def test_post_refuses_a_run_of_another_tenant_and_counts_it(doubles):
    from prometheus_client import REGISTRY

    class OtherTenant:
        def get_run(self, run_id):
            return dict(RUN_OK, tenant_id="longchau")

    def sample():
        return REGISTRY.get_sample_value("agentos_run_recap_total",
                                         {"group": "unknown", "outcome": "error"}) or 0.0

    before = sample()
    assert rr.post("run_rc_1", "kbc_1", tenant_id=TENANT, store=OtherTenant()) is None
    assert sample() == before + 1 and doubles["model"] == 0


def test_schedule_never_raises_when_the_pool_refuses(monkeypatch):
    class Closed:
        def submit(self, *a, **k):
            raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(rr, "_POOL", Closed())
    rr.schedule("run_rc_1", "kbc_1", tenant_id=TENANT)             # no exception


def test_the_surface_is_registered_for_both_guards():
    from services.runtime.ai.guard import CONVERSATIONAL_SURFACES, SURFACE_RUN_RECAP

    assert rr.SURFACE == SURFACE_RUN_RECAP == "run_recap"
    assert CONVERSATIONAL_SURFACES[SURFACE_RUN_RECAP] == "services.runtime.ai.run_recap"
