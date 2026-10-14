"""Tests cho FPT Chat client — unit + property-based tests.
Tests for FPT Chat client — unit + property-based tests.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest

# ``hypothesis`` is a test-only property-based-testing dep (not in
# services/requirements.txt). Skip the whole module gracefully when it is absent
# so the DB-free be-checks subset stays runnable in the slim CI image.
hypothesis = pytest.importorskip("hypothesis", reason="hypothesis not installed")
given = hypothesis.given
h_settings = hypothesis.settings
st = hypothesis.strategies

from services.integrations.fptchat.client import (
    FPTChatClient,
    FPTChatResponse,
    _truncate,
    _MAX_MESSAGE_LEN,
    _TRUNCATION_SUFFIX,
    _cb_record_failure,
    _cb_record_success,
    _cb_is_open,
    _CB_FAILURE_THRESHOLD,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_circuit_breaker():
    """Reset circuit breaker state trước mỗi test."""
    import services.integrations.fptchat.client as mod
    mod._cb_failure_count = 0
    mod._cb_open_since = 0.0
    mod._rate_buckets.clear()
    yield


# ---------------------------------------------------------------------------
# Truncation Tests
# ---------------------------------------------------------------------------


class TestTruncate:
    @h_settings(max_examples=200)
    @given(text=st.text(min_size=0, max_size=1999))
    def test_truncate_short_message_unchanged(self, text):
        """PBT: message ≤ 2000 chars không bị thay đổi."""
        assert _truncate(text) == text

    def test_truncate_long_message_has_suffix(self):
        """Message > 2000 chars bị cắt + suffix."""
        text = "x" * 2500
        result = _truncate(text)
        assert len(result) == _MAX_MESSAGE_LEN
        assert result.endswith(_TRUNCATION_SUFFIX)

    def test_exact_2000_unchanged(self):
        text = "a" * 2000
        assert _truncate(text) == text


# ---------------------------------------------------------------------------
# Circuit Breaker Tests
# ---------------------------------------------------------------------------


class TestCircuitBreaker:
    def test_circuit_breaker_opens_after_threshold(self):
        """CB mở sau 5 failures liên tiếp."""
        for _ in range(_CB_FAILURE_THRESHOLD):
            _cb_record_failure()
        assert _cb_is_open() is True

    def test_circuit_breaker_recovers_after_timeout(self):
        """CB đóng lại sau recovery timeout."""
        import services.integrations.fptchat.client as mod
        for _ in range(_CB_FAILURE_THRESHOLD):
            _cb_record_failure()
        assert _cb_is_open() is True
        # Simulate time passing beyond recovery timeout
        with patch("services.integrations.fptchat.client.time.time", return_value=mod._cb_open_since + 61.0):
            assert _cb_is_open() is False

    def test_resets_on_success(self):
        """CB reset khi có success."""
        import services.integrations.fptchat.client as mod
        for _ in range(3):
            _cb_record_failure()
        _cb_record_success()
        assert mod._cb_failure_count == 0


# ---------------------------------------------------------------------------
# send_message Tests
# ---------------------------------------------------------------------------


class TestSendMessage:
    def test_send_message_validates_recipient(self):
        """Raises ValueError nếu cả user_emails và group_id đều missing."""
        client = FPTChatClient(base_url="http://test", bot_token="tok")
        with pytest.raises(ValueError, match="Either user_emails or group_id"):
            client.send_message(text="hello")

    @patch.object(httpx.Client, "post")
    def test_send_message_2xx_returns_success(self, mock_post):
        """2xx response → success=True + message_id."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"result": {"messageId": 12345}}
        mock_post.return_value = mock_resp

        client = FPTChatClient(base_url="http://test", bot_token="tok")
        result = client.send_message(user_emails=["a@b.com"], text="hi")
        assert result.success is True
        assert result.message_id == 12345

    @patch.object(httpx.Client, "post")
    def test_send_message_4xx_returns_failure(self, mock_post):
        """4xx response → success=False."""
        mock_resp = MagicMock()
        mock_resp.status_code = 400
        mock_resp.text = "bad request"
        mock_post.return_value = mock_resp

        client = FPTChatClient(base_url="http://test", bot_token="tok")
        result = client.send_message(user_emails=["a@b.com"], text="hi")
        assert result.success is False
        assert result.status_code == 400


# ---------------------------------------------------------------------------
# health_check Tests
# ---------------------------------------------------------------------------


class TestHealthCheck:
    @patch.object(httpx.Client, "post")
    def test_health_check_calls_get_me(self, mock_post):
        """health_check gọi endpoint /get-me."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_post.return_value = mock_resp

        client = FPTChatClient(base_url="http://test", bot_token="tok")
        result = client.health_check()
        assert result is True
        call_url = mock_post.call_args[0][0]
        assert call_url.endswith("/get-me")
