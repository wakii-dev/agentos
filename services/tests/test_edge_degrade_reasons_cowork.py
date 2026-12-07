"""The degrade reasons the Cowork host added for a code typed on the page and a busy browser.

The host (`apps/cowork` `jobs::MANUAL_INPUT_REQUIRED`, `job_queue::QUEUE_TIMEOUT` /
`QUEUE_FULL`) parks a job instead of failing it. A parked job is only worth anything if the
person can put it back (`jobs_transitions.requeue` refuses a reason outside
`RESOLVABLE_DEGRADE_REASONS`), and if the run reports the right wait while it is parked.
"""
from __future__ import annotations

import pytest

from services.runtime.activities import _edge_outcome as outcome
from services.runtime.devices import job_reasons
from services.runtime.devices import jobs as jobs_module

NEW_REASONS = ("manual_input_required", "queue_timeout", "queue_full")


@pytest.mark.parametrize("reason", NEW_REASONS)
def test_a_person_can_run_a_parked_job_again(reason: str) -> None:
    # RED when a reason is dropped from the set: "Chạy lại" would answer 409
    # `Lý do chờ … không thể tự chạy lại` and the shift would sit until its deadline.
    assert reason in jobs_module.RESOLVABLE_DEGRADE_REASONS


def test_the_host_spellings_are_the_server_spellings() -> None:
    # The host's constants (apps/cowork/src-tauri/src/jobs.rs, job_queue.rs) are strings on
    # the wire; this pins the server's side of the same three words.
    assert job_reasons.DEGRADE_MANUAL_INPUT_REQUIRED == "manual_input_required"
    assert job_reasons.DEGRADE_QUEUE_TIMEOUT == "queue_timeout"
    assert job_reasons.DEGRADE_QUEUE_FULL == "queue_full"


def _degraded(reason: str) -> dict:
    return {"status": "degraded", "degrade_reason": reason, "job_id": "ej_00000000000000c3"}


def test_a_code_nobody_typed_waits_like_a_login_and_is_not_a_policy_denial() -> None:
    assert "manual_input_required" not in outcome.HOST_HARD_DENIALS
    with pytest.raises(outcome.EdgeStepWaiting) as waiting:
        outcome.raise_for(_degraded("manual_input_required"), None, linked_devices=1)
    assert waiting.value.state == outcome.WAIT_AWAITING_LOGIN


@pytest.mark.parametrize("reason", ("queue_timeout", "queue_full"))
def test_a_busy_machine_waits_for_the_device_and_is_not_a_policy_denial(reason: str) -> None:
    assert reason not in outcome.HOST_HARD_DENIALS
    with pytest.raises(outcome.EdgeStepWaiting) as waiting:
        outcome.raise_for(_degraded(reason), None, linked_devices=1)
    assert waiting.value.state == outcome.WAIT_AWAITING_DEVICE
