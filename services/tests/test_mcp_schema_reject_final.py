"""ams-w1 T-4b (R-8): an argument rejection is FINAL (no retry) and names the argument."""
from __future__ import annotations

import pytest

from services.runtime.activities.mcp_call import call_is_final
from services.runtime.tools import mcp_client_hub as hub

SCHEMA = {"type": "object", "required": ["username"],
          "properties": {"username": {"type": "string"}, "n": {"type": "integer"}}}


@pytest.mark.parametrize("blank", ["", "  "])
def test_blank_required_string_is_rejected_locally_and_final(blank):
    # the stored schema has no minLength/pattern — the generic rule still rejects it
    with pytest.raises(hub.McpCallError) as err:
        hub._reject_blank_required({"username": blank}, SCHEMA)
    assert err.value.reason == "schema" and "username" in str(err.value)
    assert call_is_final(err.value)


def test_present_value_passes_blank_check():
    hub._reject_blank_required({"username": "nv.a"}, SCHEMA)


def test_server_invalid_arguments_is_final():
    exc = hub.McpCallError("x báo lỗi", reason="schema", code="invalid_arguments")
    assert call_is_final(exc)


def test_transient_errors_stay_retryable():
    assert not call_is_final(hub.McpCallError("down", reason="http", code="upstream_unavailable"))
    # a garbled server answer is reason=schema too, but NOT an argument rejection
    assert not call_is_final(hub.McpCallError("not JSON", reason="schema"))
