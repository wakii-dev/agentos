"""Unit tests for the shared browser-context TLS options helper (TD-0055 bridge).

Pins the invariant: ``ignore_https_errors`` is injected ONLY when the bridge flag
``AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS`` is enabled — default OFF (fail-safe), so
prod / local keep full TLS validation. No Playwright / browser needed (pure logic).

**Superseded in part by MR!394 Package 4A** (``test_browser_tls_policy_4a.py``): the flag
alone is no longer sufficient. A bypass now also requires the environment to say ``ci``
explicitly, so the two "flag ON" cases below set ``AGENTOPS_ENVIRONMENT=ci`` as well. The
flag-OFF cases are unchanged and still assert the fail-safe default. The full decision
matrix — production and unknown environments refusing despite the flag, the audit trail,
and the AST inventory proving one decision point — lives in the 4A suite.
"""
from __future__ import annotations

import services.api.config_infra as config_infra
from services.runtime.browser_context_opts import apply_tls_opts


def _set_flag(monkeypatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", raising=False)
    else:
        monkeypatch.setenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", value)


def _approve_environment(monkeypatch) -> None:
    """Package 4A: the flag is only half the gate — the environment must say ``ci``."""
    monkeypatch.setenv("AGENTOPS_ENVIRONMENT", "ci")


# ── the getter itself ─────────────────────────────────────────────────────

def test_getter_default_is_false(monkeypatch):
    """Unset env → fail-safe False (full cert validation)."""
    _set_flag(monkeypatch, None)
    assert config_infra.get_browser_ignore_https_errors() is False


def test_getter_true_only_for_literal_true(monkeypatch):
    _set_flag(monkeypatch, "true")
    assert config_infra.get_browser_ignore_https_errors() is True
    _set_flag(monkeypatch, "TRUE")
    assert config_infra.get_browser_ignore_https_errors() is True
    _set_flag(monkeypatch, "  true  ")
    assert config_infra.get_browser_ignore_https_errors() is True


def test_getter_false_for_other_values(monkeypatch):
    """Anything that is not literally 'true' stays False — no accidental enable
    from '1' / 'yes' / 'on' typos in env.ci."""
    for v in ("false", "1", "yes", "on", "", "0"):
        _set_flag(monkeypatch, v)
        assert config_infra.get_browser_ignore_https_errors() is False, v


# ── apply_tls_opts (the shared call-site helper) ──────────────────────────

def test_apply_off_leaves_kwargs_untouched(monkeypatch):
    """Flag OFF → the context kwargs are returned unchanged (cert validation stays on)."""
    _set_flag(monkeypatch, None)
    kw = {"viewport": {"width": 1280, "height": 720}}
    out = apply_tls_opts(kw)
    assert out == {"viewport": {"width": 1280, "height": 720}}
    assert "ignore_https_errors" not in out


def test_apply_on_injects_ignore(monkeypatch):
    """Flag ON → ignore_https_errors=True is injected alongside existing kwargs."""
    _set_flag(monkeypatch, "true")
    _approve_environment(monkeypatch)
    out = apply_tls_opts({"storage_state": {"cookies": []}})
    assert out["ignore_https_errors"] is True
    assert out["storage_state"] == {"cookies": []}


def test_apply_none_returns_fresh_dict_off(monkeypatch):
    """Bare new_context() sites pass None → get an empty dict when flag is off."""
    _set_flag(monkeypatch, None)
    assert apply_tls_opts(None) == {}


def test_apply_none_returns_flagged_dict_on(monkeypatch):
    """Bare new_context() sites still honour the bridge when flag is on."""
    _set_flag(monkeypatch, "true")
    _approve_environment(monkeypatch)
    assert apply_tls_opts(None) == {"ignore_https_errors": True}
