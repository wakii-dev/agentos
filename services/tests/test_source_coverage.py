from datetime import datetime, timezone

import pytest

from services.runtime.activities.source_coverage import (
    build_recording_receipt,
    coverage_range,
    recording_has_date_control,
    validate_coverage_mode,
)


def _receipt(**overrides):
    base = build_recording_receipt(
        recording_id="rec_1",
        param_keys=["date_from", "date_to"],
        dynamic_params={"date_from": "01/09/2026", "date_to": "05/09/2026"},
        requested_params={"date_from": "01/09/2026", "date_to": "05/09/2026"},
        reference_at=datetime(2026, 9, 6, tzinfo=timezone.utc),
        has_date_control=True,
    )
    return {**base, **overrides}


def test_run_input_range_uses_effective_recording_values():
    assert coverage_range({"coverage_mode": "run_input_range"}, _receipt()) == (
        datetime(2026, 9, 1).date(), datetime(2026, 9, 5).date(),
    )


def test_run_input_range_rejects_configured_date_override():
    receipt = _receipt(requested_date_params={
        "date_from": "02/09/2026", "date_to": "05/09/2026",
    })
    with pytest.raises(ValueError, match="were not the values used"):
        coverage_range({"coverage_mode": "run_input_range"}, receipt)


def test_previous_day_is_explicit_and_timezone_aware():
    receipt = build_recording_receipt(
        recording_id="rec_2", param_keys=[], dynamic_params={},
        reference_at="2026-09-05T17:30:00+00:00",
    )
    assert coverage_range(
        {"coverage_mode": "previous_day", "timezone": "Asia/Ho_Chi_Minh"}, receipt,
    ) == (datetime(2026, 9, 5).date(), datetime(2026, 9, 5).date())


def test_previous_day_requires_a_valid_reference_time():
    receipt = {
        "completed": True, "pagination_complete": True,
        "date_param_keys": [], "has_date_control": False,
    }
    with pytest.raises(ValueError, match="SOURCE_COVERAGE_UNDEFINED"):
        coverage_range({"coverage_mode": "previous_day"}, receipt)


@pytest.mark.parametrize("config", [{}, {"coverage_mode": "unknown"}])
def test_missing_or_unknown_policy_fails_loud(config):
    with pytest.raises(ValueError, match="SOURCE_COVERAGE_UNDEFINED"):
        coverage_range(config, _receipt())


def test_both_recording_mode_mismatches_fail():
    with pytest.raises(ValueError, match="SOURCE_DATE_MODE_MISMATCH"):
        validate_coverage_mode(
            {"coverage_mode": "run_input_range"}, param_keys=[], has_date_control=False,
        )
    with pytest.raises(ValueError, match="SOURCE_DATE_MODE_MISMATCH"):
        validate_coverage_mode(
            {"coverage_mode": "previous_day"},
            param_keys=["date_from", "date_to"], has_date_control=True,
        )


def test_literal_recorded_date_control_is_not_treated_as_no_date_input():
    steps = [{"action": "input", "value": "01/09/2026", "date_format": "dd/MM/yyyy"}]
    assert recording_has_date_control(steps) is True
    with pytest.raises(ValueError, match="SOURCE_DATE_MODE_MISMATCH"):
        validate_coverage_mode(
            {"coverage_mode": "previous_day"}, param_keys=[], has_date_control=True,
        )


def test_non_date_runtime_parameter_does_not_make_previous_day_a_mismatch():
    steps = [{"action": "input", "value": "{{runtime.store_code}}"}]
    assert recording_has_date_control(steps) is False
    validate_coverage_mode(
        {"coverage_mode": "previous_day"}, param_keys=["store_code"],
        has_date_control=recording_has_date_control(steps),
    )
    receipt = build_recording_receipt(
        recording_id="rec-daily", param_keys=["store_code"],
        dynamic_params={"store_code": "store-a"}, reference_at="2026-09-06T00:00:00Z",
        has_date_control=recording_has_date_control(steps),
    )
    assert coverage_range({"coverage_mode": "previous_day"}, receipt)[0].isoformat() == "2026-09-05"
