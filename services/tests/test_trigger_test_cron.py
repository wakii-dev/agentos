"""``test_cron`` on a schedule trigger (spec ams-w1-03-monitor-pat-auto R-9): used instead of
``cron`` ONLY in a test environment (``AGENTOS_TICKET_POLL_SUMMARY_PREFIXES`` set); prod/dev
arm the declared ``cron``. Red when ``arming.effective_cron`` is reverted to ``trigger["cron"]``.
"""
from __future__ import annotations

from services.runtime.triggers.arming import effective_cron

TRIGGER = {"kind": "schedule", "cron": "0 8-17 * * 1-6", "test_cron": "*/5 * * * *"}


def test_test_environment_arms_test_cron(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST,TEST AI")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "fast")
    assert effective_cron(TRIGGER) == "*/5 * * * *"


def test_prod_ignores_test_cron(monkeypatch):
    monkeypatch.delenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", raising=False)
    assert effective_cron(TRIGGER) == "0 8-17 * * 1-6"


def test_trigger_without_test_cron_keeps_cron_in_test(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    assert effective_cron({"kind": "schedule", "cron": "0 9 * * *"}) == "0 9 * * *"


def test_test_environment_with_prod_cadence_arms_declared_cron(monkeypatch):
    """#2028: test tickets only, but the business cadence. Red when ``effective_cron`` gates on
    ``is_test_ticket_env`` instead of ``use_test_cadence``."""
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST,TEST AI")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "prod")
    assert effective_cron(TRIGGER) == "0 8-17 * * 1-6"


def test_explicit_fast_cadence_arms_test_cron(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "FAST")
    assert effective_cron(TRIGGER) == "*/5 * * * *"


def test_test_environment_defaults_to_declared_cron(monkeypatch):
    """#2028: test tickets only, no cadence set ⇒ the business cadence (no 5-minute spam)."""
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.delenv("AGENTOS_TICKET_TEST_CADENCE", raising=False)
    assert effective_cron(TRIGGER) == "0 8-17 * * 1-6"


def test_unknown_cadence_fails_loud(monkeypatch):
    import pytest

    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "5m")
    with pytest.raises(ValueError):
        effective_cron(TRIGGER)


def test_pinned_trial_ignores_env_cadence(monkeypatch):
    from services.api.config_run_limits import pinned_test_ticket_env

    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "prod")
    with pinned_test_ticket_env(True):
        assert effective_cron(TRIGGER) == "*/5 * * * *"
