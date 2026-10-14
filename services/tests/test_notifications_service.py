"""Tests cho notification service — unit tests.
Tests for notification service — unit tests.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from services.notifications.service import (
    NotificationEvent,
    NotificationResult,
    notify,
    notify_group,
    notify_photo,
)
from services.notifications.templates import render_template, reload_templates
from services.notifications.recipients import resolve_recipients


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_template_cache():
    """Reset template cache trước mỗi test."""
    reload_templates()
    yield


# ---------------------------------------------------------------------------
# notify() Tests
# ---------------------------------------------------------------------------


class TestNotify:
    @patch("services.notifications.service._is_enabled", return_value=False)
    def test_notify_disabled_returns_not_sent(self, _):
        """Khi disabled → sent=False."""
        event = NotificationEvent(event_type="custom", data={"message": "hi"}, recipients=["a@b.com"])
        result = notify(event)
        assert result.sent is False

    @patch("services.notifications.service._is_enabled", return_value=True)
    @patch("services.notifications.recipients._resolve_from_db_overrides", return_value=[])
    def test_notify_no_recipients_returns_error(self, _, __):
        """Không có recipients → error='no_recipients'."""
        event = NotificationEvent(event_type="custom", data={"message": "hi"}, recipients=[])
        result = notify(event)
        assert result.sent is False
        assert "no_recipients" in result.error

    @patch("services.notifications.service._is_enabled", return_value=True)
    @patch("services.integrations.fptchat.client.FPTChatClient.send_message")
    def test_notify_calls_client_send_message(self, mock_send, _):
        """notify() gọi FPTChatClient.send_message."""
        from services.integrations.fptchat import FPTChatResponse
        mock_send.return_value = FPTChatResponse(success=True, status_code=200, message_id=1)

        event = NotificationEvent(event_type="custom", data={"message": "hello"}, recipients=["x@fpt.com"])
        result = notify(event)
        assert result.sent is True
        mock_send.assert_called_once()


# ---------------------------------------------------------------------------
# notify_group() Tests
# ---------------------------------------------------------------------------


class TestNotifyGroup:
    @patch("services.notifications.service._is_enabled", return_value=True)
    @patch("services.integrations.fptchat.client.FPTChatClient.send_message")
    def test_notify_group_calls_send_message_with_group_id(self, mock_send, _):
        """notify_group() gọi send_message với group_id."""
        from services.integrations.fptchat import FPTChatResponse
        mock_send.return_value = FPTChatResponse(success=True, status_code=200)

        result = notify_group(event_type="custom", group_id="grp123", data={"message": "hi"})
        assert result.sent is True
        _, kwargs = mock_send.call_args
        assert kwargs["group_id"] == "grp123"


# ---------------------------------------------------------------------------
# notify_photo() Tests
# ---------------------------------------------------------------------------


class TestNotifyPhoto:
    @patch("services.notifications.service._is_enabled", return_value=True)
    @patch("services.integrations.fptchat.client.FPTChatClient.send_photo")
    def test_notify_photo_calls_send_photo(self, mock_send, _):
        """notify_photo() gọi FPTChatClient.send_photo."""
        from services.integrations.fptchat import FPTChatResponse
        mock_send.return_value = FPTChatResponse(success=True, status_code=200)

        result = notify_photo(recipient_email="a@b.com", image_url="http://img.png", caption="test")
        assert result.sent is True
        mock_send.assert_called_once()


# ---------------------------------------------------------------------------
# render_template() Tests
# ---------------------------------------------------------------------------


class TestRenderTemplate:
    @patch("services.notifications.recipients._load_template_from_db", return_value=None)
    def test_render_template_yaml_default(self, _):
        """hitl_approval_request template chứa 🔔 và issue_key."""
        result = render_template("hitl_approval_request", {"chain_id": "VAC", "issue_key": "X-1"})
        assert "🔔" in result
        assert "X-1" in result

    @patch("services.notifications.recipients._load_template_from_db", return_value="DB override: {message}")
    def test_render_template_db_override_takes_precedence(self, _):
        """DB override ưu tiên hơn YAML."""
        result = render_template("custom", {"message": "hello"})
        assert "DB override: hello" == result

    @patch("services.notifications.recipients._load_template_from_db", return_value=None)
    def test_render_template_truncates_to_2000(self, _):
        """Output ≤ 2000 chars."""
        long_msg = "x" * 3000
        result = render_template("custom", {"message": long_msg})
        assert len(result) <= 2000

    @patch("services.notifications.recipients._load_template_from_db", return_value="{missing_var} present")
    def test_render_template_missing_key_empty_string(self, _):
        """Missing key → empty string."""
        result = render_template("custom", {})
        assert result == "present"


# ---------------------------------------------------------------------------
# resolve_recipients() Tests
# ---------------------------------------------------------------------------


class TestResolveRecipients:
    def test_resolve_recipients_explicit(self):
        """Explicit recipients trả về nguyên."""
        event = NotificationEvent(event_type="custom", recipients=["a@b.com"])
        assert resolve_recipients(event) == ["a@b.com"]

    @patch("services.notifications.recipients._resolve_from_db_overrides", return_value=["x@y.com"])
    def test_resolve_recipients_from_db_override(self, _):
        """DB override trả về emails từ DB."""
        event = NotificationEvent(event_type="custom", recipients=[], chain_id="VAC", data={"reviewer_role": "admin"})
        assert resolve_recipients(event) == ["x@y.com"]
