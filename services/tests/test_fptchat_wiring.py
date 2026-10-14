"""Tests for B3.3 config wiring — settings, FptChatNotifier delegation."""
from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest


class TestSettingsReadsFptchatEnvVars:
    """test_settings_reads_fptchat_env_vars"""

    def test_settings_reads_fptchat_env_vars(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_FPTCHAT_ENABLED", "true")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_BASE_URL", "https://example.com")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_BOT_TOKEN", "bot:tok")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_ESCALATION_GROUP", "grp1")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_ESCALATION_EMAIL", "a@b.com")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_RATE_LIMIT_RPM", "99")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_TIMEOUT_S", "5")
        monkeypatch.setenv("AGENTOPS_FPTCHAT_MAX_RETRIES", "2")

        # Re-instantiate Settings to pick up env
        from services.api.config import Settings
        s = Settings()
        assert s.fptchat_enabled is True
        assert s.fptchat_base_url == "https://example.com"
        assert s.fptchat_bot_token == "bot:tok"
        assert s.fptchat_escalation_group == "grp1"
        assert s.fptchat_escalation_email == "a@b.com"
        assert s.fptchat_rate_limit_rpm == 99
        assert s.fptchat_timeout_s == 5.0
        assert s.fptchat_max_retries == 2


class TestFptChatNotifierDisabled:
    """test_fpt_chat_notifier_disabled_returns_false"""

    def test_fpt_chat_notifier_disabled_returns_false(self):
        with patch("services.runtime.agents.router.settings") as mock_settings:
            mock_settings.fptchat_enabled = False
            mock_settings.fptchat_bot_token = "some-token"
            from services.runtime.agents.router import FptChatNotifier
            notifier = FptChatNotifier()
            assert notifier.notify("test") is False


class TestFptChatNotifierNoToken:
    """test_fpt_chat_notifier_no_token_returns_false"""

    def test_fpt_chat_notifier_no_token_returns_false(self):
        with patch("services.runtime.agents.router.settings") as mock_settings:
            mock_settings.fptchat_enabled = True
            mock_settings.fptchat_bot_token = ""
            from services.runtime.agents.router import FptChatNotifier
            notifier = FptChatNotifier()
            assert notifier.notify("test") is False


class TestFptChatNotifierDelegatesToService:
    """test_fpt_chat_notifier_delegates_to_notifications_service"""

    def test_fpt_chat_notifier_delegates_to_notifications_service(self):
        # config-sot P3: the master switch is read via config.fptchat_enabled
        # (env → Settings → per-tenant override); the secret/recipient stay on
        # router.settings. Patch both surfaces.
        with patch("services.runtime.agents.router.settings") as mock_settings, \
             patch("services.api.config.fptchat_enabled", return_value=True):
            mock_settings.fptchat_bot_token = "bot:token"
            mock_settings.fptchat_escalation_email = "test@fpt.com"
            mock_settings.fptchat_escalation_group = ""

            mock_result = MagicMock()
            mock_result.sent = True

            with patch("services.notifications.service.notify", return_value=mock_result) as mock_notify:
                from services.runtime.agents.router import FptChatNotifier
                notifier = FptChatNotifier()
                result = notifier.notify("hello world")

                assert result is True
                mock_notify.assert_called_once()
                event = mock_notify.call_args[0][0]
                assert event.event_type == "custom"
                assert event.data == {"message": "hello world"}
                assert event.recipients == ["test@fpt.com"]
