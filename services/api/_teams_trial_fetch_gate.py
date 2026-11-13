"""Structured Trial refusal for missing Fetch-owned test input."""
from __future__ import annotations

from services.runtime.ai.trial_fetch_inputs import TrialFetchInputMissing


def missing_fetch_input_verdict(exc: TrialFetchInputMissing) -> dict:
    message = (
        f'Worker "{exc.skill_name}" yêu cầu URL thử nghiệm nhưng chưa được cấu hình. '
        "Vui lòng nhập và lưu URL tại nguồn dữ liệu của skill trước khi chạy thử."
    )
    return {
        "overall_status": "not_ready", "not_ready": True,
        "mode": "real_end_to_end", "real_pass": False,
        "any_simulated": False, "results": [],
        "blocking": [{
            "code": "FETCH_TEST_INPUT_MISSING", "severity": "error",
            "where": f"skill.{exc.skill_id}.fetch.{exc.op_id}",
            "message": message, "input_name": exc.input_name,
        }],
    }


def refuse_missing_fetch_input(
    exc: TrialFetchInputMissing, *, store, session_id: str, tenant_id: str,
    principal, emit_sse, record_audit,
) -> dict:
    """Persist and present a normal, non-dispatched not-ready Trial result."""
    verdict = missing_fetch_input_verdict(exc)
    store.record_trial_not_ready(session_id, tenant_id, latest=verdict)
    emit_sse(session_id, "phase_complete", {
        "phase": "trial", "session_id": session_id,
        "real_pass": False, "not_ready": True,
    })
    record_audit(tenant_id, session_id, principal, "trial", "trial", after_state=verdict)
    issue = verdict["blocking"][0]
    return {"ok": True, "data": {**verdict, "canonical_issues": [{
        "code": issue["code"], "detail": issue["message"],
        "pointer": issue["where"],
    }]}}


__all__ = ["missing_fetch_input_verdict", "refuse_missing_fetch_input"]
