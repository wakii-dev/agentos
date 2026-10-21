"""R-13 (spec mcp-enablement): a recorded form submit on a person's machine pauses and
asks before it sends — core side (`devices/write_approvals*.py`, `edge_dispatch`,
`_edge_outcome`, the migration). HTTP surfaces: `test_device_write_approvals_api.py`.

Red when reverted:

* `write_approvals.commit_point` / `build_summary` / `summary_hash` → the pure tests;
* the `confirm_block` call in `edge_dispatch` → the job carries no `payload.confirm`
  (`test_dispatch_*`);
* `handle_request`'s job/device/confirm checks → a foreign or non-form request is
  answered (`test_request_is_rejected_*`); its hash/level check → a mismatched form is
  asked about (`test_request_with_a_mismatched_*`); the pending lookup → a re-sent
  request makes a second row (`test_a_re_sent_request_*`);
* `decide`'s owner check / pending check / flag check (`test_decide_*`);
* the standing branch + fingerprint (`test_standing_*`);
* `next_result` expiry + delivery (`test_next_result_*`);
* the four `HOST_HARD_DENIALS` entries (`test_write_denials_*`);
* the migration's partial unique indexes (`test_migration_*`).
"""
from __future__ import annotations

import pytest
from temporalio.exceptions import ApplicationError

from contracts.generated.python.schemas import (
    EdgeFrameApprovalResult, EdgeJobWriteConfirm, EdgeWriteApprovalRef,
)
from services.runtime.activities import _edge_outcome
from services.runtime.devices import credentials, policy_pack
from services.runtime.devices import jobs as jobs_module
from services.runtime.devices import write_approvals as wa
from services.runtime.devices import write_approvals_store as ws
from services.runtime.devices.replay_payload import ReplayPayloadError
from services.runtime.tenant_config_store import set_value
from services.tests._de_support import OTHER, OWNER, TENANT, seed_device
from services.api._devices_internal import standing_creator_permitted
from services.tests._write_approvals_support import (
    FORM_REC, FORM_STEPS, PARAMS, STEP_ID, STEP_TITLE, WORKFLOW_NAME, audit_events, seed_roles,
    confirmation_rows, dispatch_form, form_env, form_job_on_machine, request_frame,
)

__all__ = ["form_env"]  # the fixture is used by name below


def _ask(pg_store, device_id: str, frame: dict) -> dict:
    with pg_store._conn() as c:
        return ws.handle_request(pg_store, c, device_id=device_id, request=frame,
                                 creator_permitted=standing_creator_permitted)


def _decide(pg_store, confirmation_id: str, *, who: str = OWNER, decision: str = "confirm",
            standing: bool = False) -> dict:
    with pg_store._conn() as c:
        return ws.decide(pg_store, c, tenant_id=TENANT, principal_sub=who,
                         confirmation_id=confirmation_id, decision=decision, standing=standing,
                         principal_roles=seed_roles(who))


def _next(pg_store, device_id: str) -> dict:
    with pg_store._conn() as c:
        return ws.next_result(pg_store, c, device_id=device_id)


def _flag(pg_store, on: bool) -> None:
    set_value(pg_store, TENANT, ws.FLAG_STANDING, "true" if on else "false")


# ── the commit point, the summary, the hash (pure) ──────────────────────────


def test_an_input_after_the_submit_button_never_lets_the_submit_run_first():
    """(a) AD-R13-1 / TD-0664: a form whose result page has a field AFTER the submit
    (a search box used to read the result back). The old rule — first click after
    the LAST field — paused at the search click and let the submit (seq 3) run
    unconfirmed. Marked or not, the pause is now before seq 3."""
    form = [{"seq": 0, "action": "navigate", "url": "https://ppx.example.test/new"},
            {"seq": 1, "action": "input", "value": "A"},
            {"seq": 2, "action": "input", "value": "B"},
            {"seq": 3, "action": "click", "submits": True},
            {"seq": 4, "action": "input", "value": "tìm"},
            {"seq": 5, "action": "click"},
            {"seq": 6, "action": "read_text", "result_field": "account_id"}]
    assert wa.commit_point(form) == 3
    unmarked = [{k: v for k, v in s.items() if k != "submits"} for s in form]
    assert wa.commit_point(unmarked) == 3


def test_an_unmarked_click_before_the_marked_submit_pauses_first():
    """B 2026-10-21 (TD-0675) — the EARLIEST of the marked submit and the first
    state-changing step once filling starts. A multi-page form's "Tiếp" (seq 3, an SPA
    "Lưu" of type=button looks the same) may already write, so the machine asks there,
    not at the marked "Gửi" (seq 5). Red when the marker is preferred again."""
    steps = [{"seq": 1, "action": "input"}, {"seq": 2, "action": "select"},
             {"seq": 3, "action": "click"}, {"seq": 4, "action": "input"},
             {"seq": 5, "action": "click", "submits": True}, {"seq": 6, "action": "click"}]
    assert wa.commit_point(steps) == 3


def test_an_unmarked_recording_pauses_at_the_first_state_changing_step():
    """(b) No marker (an older recording): the first click / navigation / download
    after filling BEGINS — not after the last field — so a "Tiếp" between two pages
    of fields already asks."""
    steps = [{"seq": 0, "action": "click"}, {"seq": 1, "action": "input"},
             {"seq": 2, "action": "hover"}, {"seq": 3, "action": "click"},
             {"seq": 4, "action": "input"}, {"seq": 5, "action": "click"}]
    assert wa.commit_point(steps) == 3
    navigates = [{"seq": 1, "action": "input"}, {"seq": 2, "action": "wait"},
                 {"seq": 3, "action": "navigate", "url": "https://p.test/next"},
                 {"seq": 4, "action": "click"}]
    assert wa.commit_point(navigates) == 3


def test_the_normal_case_pauses_exactly_once_before_its_submit():
    """(c) The ordinary form (fill, fill, submit, read back): one commit point, the
    submit; every field before it is in the summary, nothing after it is."""
    assert wa.commit_point(FORM_STEPS) == 3
    marked = [{**s, "submits": True} if s["seq"] == 3 else s for s in FORM_STEPS]
    assert wa.commit_point(marked) == 3
    before = [s for s in FORM_STEPS if s["seq"] < 3 and s["action"] in wa.FIELD_ACTIONS]
    assert len(before) == 2


def test_the_sign_in_phase_is_neither_summarised_nor_a_commit_point():
    """Review R-13 #1: the extension never replays steps up to the first
    ``__login_phase_end`` (``replayStartIndex``), so the person must not be asked
    about them and ``filled`` can never contain them. Red when ``confirm_block``
    stops slicing: the user-name field joins the summary and every run of a
    recording made behind a login ends ``write_confirm_mismatch``."""
    steps = [
        {"seq": 0, "action": "navigate", "url": "https://ppx.example.test/login"},
        {"seq": 1, "action": "input", "value": "an.nv", "description_user": "Tài khoản"},
        {"seq": 2, "action": "input", "value": "pw", "sensitive": True},
        {"seq": 3, "action": "click", "description_user": "Đăng nhập"},
        {"seq": 4, "action": "__login_phase_end"},
        *[{**s, "seq": s["seq"] + 5} for s in FORM_STEPS],
    ]
    assert [s["seq"] for s in wa.replayed_steps(steps)] == [5, 6, 7, 8, 9]
    assert wa.replayed_steps(FORM_STEPS) == FORM_STEPS
    material = {"steps": steps, "dynamic_params": PARAMS, "origin": "https://ppx.example.test",
                "recording_id": FORM_REC}

    class _Store:  # run_context's one read, without a database
        @staticmethod
        def _fetchone(_c, _sql, _params):
            return {"workflow_id": "wf", "workflow_name": "Q", "workflow_version_id": None,
                    "workflow_definition": {}, "version_definition": None,
                    "definition_hash": None}

    confirm = wa.confirm_block(_Store(), None, run_id="r", step_id=STEP_ID,
                               material=material, job_timeout_s=600)
    assert confirm["before_seq"] == 8
    assert [f["seq"] for f in confirm["summary"]["fields"]] == [6, 7]
    assert confirm["summary"]["page_url"] == "https://ppx.example.test/accounts/new"


def test_a_marker_before_the_first_field_is_not_this_forms_submit():
    """Review Pass 2 P1: a search submitted to find the record (marked, seq 1) comes
    before the form's fields. Pausing there confirmed an EMPTY form and let the fill
    and the real submit (seq 4) run unasked. Red when markers before filling count."""
    steps = [{"seq": 0, "action": "navigate"},
             {"seq": 1, "action": "click", "submits": True},
             {"seq": 2, "action": "input", "value": "A"},
             {"seq": 3, "action": "input", "value": "B"},
             {"seq": 4, "action": "click", "submits": True}]
    assert wa.commit_point(steps) == 4
    unmarked_after = [*steps[:4], {"seq": 4, "action": "click"}]
    assert wa.commit_point(unmarked_after) == 4


@pytest.mark.parametrize("seqs", [[0, 1, 1, 2], [0, 2, 1, 3]])
def test_a_duplicate_or_out_of_order_seq_is_refused(seqs):
    """Review Pass 2 P1: the host refused a block summarising one seq twice and, being
    under its pack ceiling, replayed the job WITHOUT pausing. Fail closed at dispatch.
    Red when ``_assert_ordered_seqs`` is removed."""
    actions = ["navigate", "input", "input", "click"]
    steps = [{"seq": q, "action": a} for q, a in zip(seqs, actions)]
    with pytest.raises(ReplayPayloadError) as excinfo:
        wa.commit_point(steps, recording_id="rec_x")
    assert excinfo.value.reason == "recording_invalid"


@pytest.mark.parametrize("steps", [
    [{"seq": 0, "action": "navigate"}, {"seq": 1, "action": "navigate"}],       # opens only
    [{"seq": 0, "action": "click"}, {"seq": 1, "action": "input"}],             # no submit
    [{"seq": 0, "action": "input"}, {"action": "click"}],                        # no seq
])
def test_commit_point_refuses_a_recording_with_no_locatable_submit(steps):
    with pytest.raises(ReplayPayloadError) as excinfo:
        wa.commit_point(steps, recording_id="rec_x")
    assert excinfo.value.reason == "recording_invalid"


def test_summary_labels_values_and_sensitive_fields():
    steps = [
        {"seq": 0, "action": "navigate", "url": "https://a.test/${tax_id}/form"},
        {"seq": 1, "action": "input", "value": "${full_name}", "description_user": "Tên NV",
         "selectors": [{"strategy": "aria-label", "value": "ignored"}]},
        {"seq": 2, "action": "select", "value": "HN",
         "selectors": [{"strategy": "css", "value": "#c"},
                       {"strategy": "role-name", "value": "combobox|Chi nhánh"}]},
        {"seq": 3, "action": "input", "value": "secret", "sensitive": True,
         "selectors": [{"strategy": "text", "value": "Mật khẩu"}]},
        {"seq": 4, "action": "input", "value": None, "selectors": []},
        {"seq": 5, "action": "click"},
        {"seq": 6, "action": "input", "value": "after the submit"},
    ]
    summary = wa.build_summary(
        steps, dynamic_params={"full_name": "An", "tax_id": "0101"}, before_seq=5,
        workflow_id="wf", workflow_name="Quy trình", step_name="Bước", origin="https://a.test")
    assert summary["page_url"] == "https://a.test/0101/form"
    assert summary["fields"] == [
        {"seq": 1, "label": "Tên NV", "value": "An", "sensitive": False},
        {"seq": 2, "label": "Chi nhánh", "value": "HN", "sensitive": False},
        {"seq": 3, "label": "Mật khẩu", "value": None, "sensitive": True},
        {"seq": 4, "label": "Ô 4", "value": "", "sensitive": False},
    ]
    assert wa.summary_hash(summary) == __import__("hashlib").sha256(
        policy_pack.canonical_json(summary).encode()).hexdigest()
    with pytest.raises(ReplayPayloadError) as excinfo:
        wa.build_summary(steps, dynamic_params={}, before_seq=5, workflow_id=None,
                         workflow_name="q", step_name="b", origin="https://a.test")
    assert excinfo.value.reason == "param_missing"


# ── edge_dispatch carries payload.confirm ───────────────────────────────────


def test_dispatch_puts_the_confirm_block_on_a_form_submit_job(form_env):
    payload = dispatch_form(form_env, "run_wa_dispatch")
    confirm = payload["confirm"]
    EdgeJobWriteConfirm.model_validate(confirm)
    assert confirm["before_seq"] == 3 and confirm["timeout_s"] == wa.CONFIRM_TIMEOUT_S
    assert confirm["summary"] == {
        "workflow_id": "finance.device-step", "workflow_name": WORKFLOW_NAME,
        "step_name": STEP_TITLE, "origin": "https://ppx.example.test",
        "page_url": "https://ppx.example.test/accounts/new",
        "fields": [{"seq": 1, "label": "Họ tên", "value": PARAMS["full_name"],
                    "sensitive": False},
                   {"seq": 2, "label": "Mật khẩu", "value": None, "sensitive": True}]}
    assert confirm["summary_hash"] == wa.summary_hash(confirm["summary"])
    assert payload["level"] == 3 and payload["result_fields"] == ["account_id"]


def test_a_form_submit_step_without_a_level_is_still_an_l3_write(form_env):
    """Review Pass 2 P1: ``expect=result`` with no ``level`` took the replay_web read
    default (L2) — under the pack ceiling, so a host that could not read the block
    replayed it unasked. A form submit is a write: at least CONFIRMABLE_LEVEL."""
    payload = dispatch_form(form_env, "run_wa_nolevel", drop_level=True)
    assert payload["level"] == wa.CONFIRMABLE_LEVEL and "confirm" in payload


def test_dispatch_refuses_a_form_with_no_submit_click(form_env):
    with form_env._conn() as c:
        form_env._exec(c, "UPDATE skill_recordings SET recorded_steps = ? WHERE id = ?",
                       (form_env._json([s for s in FORM_STEPS if s["seq"] != 3]), FORM_REC))
    with pytest.raises(ApplicationError) as excinfo:
        dispatch_form(form_env, "run_wa_noclick")
    assert excinfo.value.details == ("recording_invalid",)


# ── the machine asks ────────────────────────────────────────────────────────


def test_a_manual_ask_is_pending_with_the_summary_stored(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_ask")
    answer = _ask(form_env, device_id, request_frame(job))
    assert answer["decision"] == "pending" and answer["approval_ref"] is None
    [row] = confirmation_rows(form_env, job["job_id"])
    assert row["status"] == "pending" and row["mode"] == "manual"
    assert row["confirmation_id"] == answer["confirmation_id"]
    assert row["summary"]["step_name"] == STEP_TITLE and row["user_sub"] == OWNER
    assert row["level"] == 3 and row["workflow_fingerprint"]
    assert audit_events(form_env) == ["edge.write.confirmation_requested"]


def test_a_re_sent_request_is_idempotent(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_twice")
    first = _ask(form_env, device_id, request_frame(job))
    second = _ask(form_env, device_id, request_frame(job))
    assert second["decision"] == "pending"
    assert second["confirmation_id"] == first["confirmation_id"]
    assert len(confirmation_rows(form_env, job["job_id"])) == 1
    # Decided but not yet delivered: a re-send waits for that answer, it does not ask again.
    _decide(form_env, first["confirmation_id"])
    third = _ask(form_env, device_id, request_frame(job))
    assert (third["decision"], third["confirmation_id"]) == ("pending", first["confirmation_id"])
    assert len(confirmation_rows(form_env, job["job_id"])) == 1
    assert _next(form_env, device_id)["result"]["decision"] == "approved"


@pytest.mark.parametrize("override", [{"decision_hash": "0" * 64}, {"level": 2}])
def test_a_request_with_a_mismatched_hash_or_level_is_refused(form_env, override):
    job, device_id = form_job_on_machine(form_env, "run_wa_mismatch")
    answer = _ask(form_env, device_id, request_frame(job, **override))
    assert answer["decision"] == "rejected"
    assert answer["reason"] == jobs_module.DEGRADE_WRITE_CONFIRM_MISMATCH
    assert [r["status"] for r in confirmation_rows(form_env, job["job_id"])] == ["refused"]
    assert audit_events(form_env) == ["edge.write.refused"]


def test_an_l4_job_is_never_signed_even_with_a_matching_hash(form_env):
    """Review R-13 #2: the server signs no reference above L3 (host twin:
    ``CONFIRMABLE_LEVEL``). Red when the level guard in ``handle_request`` goes."""
    job, device_id = form_job_on_machine(form_env, "run_wa_l4")
    with form_env._conn() as c:
        form_env._exec(c, "UPDATE edge_jobs SET payload = jsonb_set(payload, '{level}', '4') "
                       "WHERE job_id = ?", (job["job_id"],))
    answer = _ask(form_env, device_id, request_frame(job, level=4))
    assert (answer["decision"], answer["reason"]) == ("rejected", ws.REJECT_LEVEL_EXCEEDED)
    assert answer["approval_ref"] is None
    assert [r["status"] for r in confirmation_rows(form_env, job["job_id"])] == ["refused"]


def test_request_is_rejected_when_it_is_not_a_form_submit_of_this_machine(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_foreign")
    other_machine = seed_device(form_env, pubkey="2" * 43)
    for device, frame in ((other_machine, request_frame(job)),
                          (device_id, request_frame(job, job_id="ej_00000000deadbeef"))):
        answer = _ask(form_env, device, frame)
        assert (answer["decision"], answer["reason"]) == ("rejected", ws.REJECT_UNSUPPORTED)
    with form_env._conn() as c:  # a job without payload.confirm (a download)
        form_env._exec(c, "UPDATE edge_jobs SET payload = payload - 'confirm' WHERE job_id = ?",
                       (job["job_id"],))
    answer = _ask(form_env, device_id, request_frame(job))
    assert (answer["decision"], answer["reason"]) == ("rejected", ws.REJECT_UNSUPPORTED)
    assert confirmation_rows(form_env) == []


# ── the owner decides; the answer goes back ─────────────────────────────────


def test_decide_confirm_signs_a_reference_bound_to_the_job(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_confirm")
    ask = _ask(form_env, device_id, request_frame(job))
    row = _decide(form_env, ask["confirmation_id"])
    assert row["status"] == "confirmed" and row["decided_by"] == OWNER
    out = _next(form_env, device_id)
    result, ref = out["result"], out["result"]["approval_ref"]
    assert isinstance(out["seq"], int) and out["seq"] > 0
    assert (result["decision"], result["reason"]) == ("approved", None)
    EdgeWriteApprovalRef.model_validate(ref)
    EdgeFrameApprovalResult.model_validate(
        {"v": 1, "t": "approval_result", "seq": out["seq"],
         **{k: v for k, v in result.items() if k != "confirmation_id"}})
    bindings = {"approval_id": ask["confirmation_id"], "tenant_id": TENANT,
                "job_id": job["job_id"], "run_id": "run_wa_confirm", "step_id": STEP_ID,
                "device_id": device_id, "level": 3, "mode": "manual", "standing_id": None,
                "summary_hash": job["payload"]["confirm"]["summary_hash"]}
    assert wa.verify_ref(ref, expect=bindings,
                         public_key_b64=credentials.signing_public_key_b64())
    assert ref["signature"]["kid"] == "edge-1"
    assert not wa.verify_ref({**ref, "device_id": "dev_00000000deadbeef"})
    assert not wa.verify_ref(ref, expect={"job_id": "ej_00000000deadbeef"})
    assert _next(form_env, device_id) == {"result": None}  # delivered once
    assert audit_events(form_env) == [
        "edge.write.confirmation_requested", "edge.write.confirmed"]


def test_decide_cancel_delivers_write_not_confirmed(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_cancel")
    ask = _ask(form_env, device_id, request_frame(job))
    assert _decide(form_env, ask["confirmation_id"], decision="cancel")["status"] == "cancelled"
    result = _next(form_env, device_id)["result"]
    assert (result["decision"], result["reason"], result["approval_ref"]) == (
        "rejected", jobs_module.DEGRADE_WRITE_NOT_CONFIRMED, None)


def test_decide_is_owner_only_and_once(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_owner")
    ask = _ask(form_env, device_id, request_frame(job))
    with pytest.raises(ws.WriteApprovalError) as excinfo:
        _decide(form_env, ask["confirmation_id"], who=OTHER)
    assert excinfo.value.reason == "forbidden"
    _decide(form_env, ask["confirmation_id"])
    with pytest.raises(ws.WriteApprovalError) as excinfo:
        _decide(form_env, ask["confirmation_id"], decision="cancel")
    assert excinfo.value.reason == "conflict"


def test_next_result_expires_an_unanswered_ask(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_expire")
    ask = _ask(form_env, device_id, request_frame(job, expires_at="2020-01-01T00:00:00Z"))
    result = _next(form_env, device_id)["result"]
    assert (result["decision"], result["reason"]) == (
        "expired", jobs_module.DEGRADE_WRITE_CONFIRM_TIMEOUT)
    assert confirmation_rows(form_env, job["job_id"])[0]["status"] == "expired"
    assert "edge.write.expired" in audit_events(form_env)
    with pytest.raises(ws.WriteApprovalError) as excinfo:
        _decide(form_env, ask["confirmation_id"])
    assert excinfo.value.reason == "conflict"


# ── standing approval ───────────────────────────────────────────────────────


def _standing_after_confirm(form_env, run_id: str) -> tuple[str, str]:
    job, device_id = form_job_on_machine(form_env, run_id)
    ask = _ask(form_env, device_id, request_frame(job))
    _decide(form_env, ask["confirmation_id"], standing=True)
    with form_env._conn() as c:
        [standing] = wa.list_standing(form_env, c, tenant_id=TENANT, user_sub=OWNER,
                                      active_only=True)
    return standing["standing_id"], device_id


def test_an_overdue_pending_ask_lists_as_expired_before_the_sweep(form_env):
    """Pass 2: ``status=all`` must not show a dead ask as "waiting for you"."""
    job, device_id = form_job_on_machine(form_env, "run_wa_overdue")
    ask = _ask(form_env, device_id, request_frame(job))
    with form_env._conn() as c:
        form_env._exec(c, "UPDATE edge_write_confirmations SET expires_at = NOW() - "
                       "INTERVAL '1 minute' WHERE confirmation_id = ?", (ask["confirmation_id"],))
        c.commit()
        rows = wa.list_confirmations(form_env, c, tenant_id=TENANT, user_sub=OWNER,
                                     pending_only=False)
    assert [r["status"] for r in rows if r["confirmation_id"] == ask["confirmation_id"]] == [
        "expired"]


def test_decide_standing_needs_the_tenant_flag(form_env):
    job, device_id = form_job_on_machine(form_env, "run_wa_flagoff")
    ask = _ask(form_env, device_id, request_frame(job))
    _flag(form_env, False)
    with pytest.raises(ws.WriteApprovalError) as excinfo:
        _decide(form_env, ask["confirmation_id"], standing=True)
    assert excinfo.value.reason == "conflict"


def test_standing_auto_approves_the_next_run_and_keeps_its_summary(form_env):
    standing_id, device_id = _standing_after_confirm(form_env, "run_wa_s1")
    _next(form_env, device_id)  # deliver run 1's answer
    job2, _ = form_job_on_machine(form_env, "run_wa_s2", device_id)
    answer = _ask(form_env, device_id, request_frame(job2))
    assert answer["decision"] == "approved"
    ref = answer["approval_ref"]
    assert wa.verify_ref(ref, expect={"mode": "standing", "standing_id": standing_id,
                                      "job_id": job2["job_id"], "device_id": device_id})
    [row] = confirmation_rows(form_env, job2["job_id"])
    assert (row["status"], row["mode"], row["standing_id"]) == (
        "auto_approved", "standing", standing_id)
    assert row["summary"]["fields"][0]["value"] == PARAMS["full_name"]
    assert row["result_delivered_at"] is not None
    assert _next(form_env, device_id) == {"result": None}
    assert audit_events(form_env)[-1] == "edge.write.auto_approved"
    # Review Pass 2: one decision per job — a redelivered job asking again is refused,
    # never handed a second valid reference (red when the already-approved check goes).
    again = _ask(form_env, device_id, request_frame(job2))
    assert (again["decision"], again["approval_ref"], again["reason"]) == (
        "rejected", None, jobs_module.DEGRADE_WRITE_REF_INVALID)
    assert len(confirmation_rows(form_env, job2["job_id"])) == 1


def test_standing_is_not_honoured_while_the_flag_is_off(form_env):
    _, device_id = _standing_after_confirm(form_env, "run_wa_s3")
    _flag(form_env, False)
    job2, _ = form_job_on_machine(form_env, "run_wa_s4", device_id)
    assert _ask(form_env, device_id, request_frame(job2))["decision"] == "pending"
    with form_env._conn() as c:
        assert wa.list_standing(form_env, c, tenant_id=TENANT, user_sub=OWNER,
                                active_only=True)  # kept, just not used


def test_standing_a_re_recorded_form_invalidates_and_asks_again(form_env):
    standing_id, device_id = _standing_after_confirm(form_env, "run_wa_s5")
    changed = [dict(s, description_user="Họ và tên") if s["seq"] == 1 else s
               for s in FORM_STEPS]
    with form_env._conn() as c:
        form_env._exec(c, "UPDATE skill_recordings SET recorded_steps = ? WHERE id = ?",
                       (form_env._json(changed), FORM_REC))
    job2, _ = form_job_on_machine(form_env, "run_wa_s6", device_id)
    assert _ask(form_env, device_id, request_frame(job2))["decision"] == "pending"
    with form_env._conn() as c:
        [standing] = wa.list_standing(form_env, c, tenant_id=TENANT, user_sub=None,
                                      active_only=False)
    assert (standing["standing_id"], standing["status"], standing["end_reason"]) == (
        standing_id, "invalidated", ws.END_WORKFLOW_CHANGED)
    assert "edge.write.standing_invalidated" in audit_events(form_env)


def test_standing_revoked_asks_again(form_env):
    standing_id, device_id = _standing_after_confirm(form_env, "run_wa_s7")
    with form_env._conn() as c:
        with pytest.raises(ws.WriteApprovalError) as excinfo:
            ws.revoke_standing(form_env, c, tenant_id=TENANT, standing_id=standing_id,
                               actor_sub=OTHER, owner_sub=OTHER, reason="không dùng nữa")
        assert excinfo.value.reason == "not_found"
        with pytest.raises(ws.WriteApprovalError):
            ws.revoke_standing(form_env, c, tenant_id=TENANT, standing_id=standing_id,
                               actor_sub=OWNER, owner_sub=OWNER, reason="  ab ")
    with form_env._conn() as c:
        row = ws.revoke_standing(form_env, c, tenant_id=TENANT, standing_id=standing_id,
                                 actor_sub=OWNER, owner_sub=OWNER, reason="không dùng nữa")
    assert (row["status"], row["ended_by"], row["end_reason"]) == (
        "revoked", OWNER, "không dùng nữa")
    assert row["workflow_name"] == WORKFLOW_NAME and row["step_name"] == STEP_TITLE
    with form_env._conn() as c, pytest.raises(ws.WriteApprovalError) as excinfo:
        ws.revoke_standing(form_env, c, tenant_id=TENANT, standing_id=standing_id,
                           actor_sub=OWNER, owner_sub=OWNER, reason="lần hai nữa")
    assert excinfo.value.reason == "conflict"
    job2, _ = form_job_on_machine(form_env, "run_wa_s8", device_id)
    assert _ask(form_env, device_id, request_frame(job2))["decision"] == "pending"
    assert "edge.write.standing_revoked" in audit_events(form_env)


# ── the step stops on the four write reasons ────────────────────────────────


@pytest.mark.parametrize("reason", [
    jobs_module.DEGRADE_WRITE_NOT_CONFIRMED, jobs_module.DEGRADE_WRITE_CONFIRM_TIMEOUT,
    jobs_module.DEGRADE_WRITE_REF_INVALID, jobs_module.DEGRADE_WRITE_CONFIRM_MISMATCH,
])
def test_write_denials_stop_the_step_and_name_the_reason(reason):
    assert reason in _edge_outcome.HOST_HARD_DENIALS
    with pytest.raises(ApplicationError) as excinfo:
        _edge_outcome.raise_for({"job_id": "ej_00000000deadbeef", "status": "degraded",
                                 "degrade_reason": reason}, None, linked_devices=1)
    assert excinfo.value.non_retryable is True and excinfo.value.type == "EdgeJobDenied"
    assert excinfo.value.details == (reason,)
    assert "biểu mẫu không được gửi" in str(excinfo.value)


# ── migration ───────────────────────────────────────────────────────────────


def test_migration_applies_twice_and_holds_one_pending_per_job(pg_conn):
    import psycopg

    from services.runtime.migrations import edge_write_approvals

    edge_write_approvals.apply_postgres(pg_conn)
    edge_write_approvals.apply_postgres(pg_conn)
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT indexname, indexdef FROM pg_indexes WHERE tablename IN "
                    "('edge_write_confirmations', 'edge_standing_approvals')")
        indexes = {r[0] if isinstance(r, tuple) else r["indexname"]:
                   r[1] if isinstance(r, tuple) else r["indexdef"] for r in cur.fetchall()}
    assert "WHERE (status = 'pending'::text)" in indexes["uq_edge_write_conf_pending_job"]
    assert "WHERE (status = 'active'::text)" in indexes["uq_edge_standing_active_key"]
    with pg_conn.cursor() as cur, pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("INSERT INTO edge_standing_approvals (standing_id, tenant_id, workflow_id, "
                    "step_id, user_sub, device_id, workflow_fingerprint, status, created_by) "
                    "VALUES ('dsa_1', 't', 'w', 's', 'u', 'd', 'f', 'deleted', 'u')")
    pg_conn.rollback()


def test_the_step_is_named_by_its_task_not_only_the_workers_name():
    """The person must see WHICH form is sent: the graph node's task (``data.desc``)
    leads, the digital worker's name (the step ``title``) follows. A title alone
    ("An Dũng") was what kind showed before this rule (lane mcp_onboarding)."""
    from services.runtime.devices import write_approvals as wa

    definition = {
        "nodes": [{"id": "act_ppx", "data": {"desc": "Tạo tài khoản PPX", "label": "An Dũng"}}],
        "steps": [{"id": "act_ppx", "title": "An Dũng"}],
    }
    ctx = {"version_definition": definition}
    assert wa.step_display_name(ctx, "act_ppx") == "Tạo tài khoản PPX · An Dũng"
    only_title = {"version_definition": {"steps": [{"id": "act_ppx", "title": "An Dũng"}]}}
    assert wa.step_display_name(only_title, "act_ppx") == "An Dũng"
    assert wa.step_display_name({}, "act_ppx") == "act_ppx"
