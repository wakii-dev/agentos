from services.api.routes_intake import _extract_failure_status


def test_invalid_llm_output_is_422_not_bad_gateway():
    assert _extract_failure_status("INVALID_INTAKE_OUTPUT") == 422


def test_actual_llm_outage_remains_service_unavailable():
    assert _extract_failure_status("LLM_UNAVAILABLE") == 503


def test_strict_redaction_refusal_is_422_not_service_unavailable():
    # TD-0158: strict-redaction refusal is a DETERMINISTIC policy/config condition — the
    # SAME input can never be processed safely, so a retry is pointless. It must surface as
    # a resolvable 422 (input can't be processed safely), NOT a 503 that implies "retry the
    # outage". This was the ledger regression: REDACTION_FAILED used to map to 503.
    assert _extract_failure_status("REDACTION_FAILED") == 422


def test_unclassified_or_upstream_extract_errors_remain_service_unavailable():
    # 503 is kept ONLY for a genuine/unclassified upstream failure: the route's fallback
    # ``EXTRACT_FAILED`` (an UNKNOWN failure must not be mislabelled a client error) and any
    # unexpected code. Classifying an unknown failure as 422 would falsely blame the input.
    assert _extract_failure_status("EXTRACT_FAILED") == 503
    assert _extract_failure_status(None) == 503
    assert _extract_failure_status("SOME_UNEXPECTED_CODE") == 503
