"""``test_cron`` on a schedule trigger (spec ams-w1-03-monitor-pat-auto R-9): used instead of
``cron`` ONLY in a test environment (``AGENTOS_TICKET_POLL_SUMMARY_PREFIXES`` set); prod/dev
arm the declared ``cron``. Red when ``arming.effective_cron`` is reverted to ``trigger["cron"]``.
"""
from __future__ import annotations

from services.runtime.triggers.arming import effective_cron

TRIGGER = {"kind": "schedule", "cron": "0 8-17 * * 1-6", "test_cron": "*/5 * * * *"}


def test_test_environment_arms_test_cron(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST,TEST AI")
    assert effective_cron(TRIGGER) == "*/5 * * * *"


def test_prod_ignores_test_cron(monkeypatch):
    monkeypatch.delenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", raising=False)
    assert effective_cron(TRIGGER) == "0 8-17 * * 1-6"


def test_trigger_without_test_cron_keeps_cron_in_test(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    assert effective_cron({"kind": "schedule", "cron": "0 9 * * *"}) == "0 9 * * *"
