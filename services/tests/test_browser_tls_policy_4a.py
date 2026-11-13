"""Shared browser TLS context policy — Package 4A, the BEHAVIOURAL half.

Package 4P made the config owner small enough to change; this package makes the decision
itself defensible. Disabling certificate validation now needs TWO independent conditions —
the bridge flag literally ``true`` AND the environment explicitly ``ci`` — and the answer
is audited. Everything else keeps full validation, including an UNSET environment, because
"we don't know where we are" must never be a reason to stop checking certificates.

This suite pins:

1. **The decision matrix** — every flag × environment combination, including the values
   that look truthy but deliberately are not (``1`` / ``yes`` / ``on``).
2. **The kwargs contract** — the option is injected only on a honoured bypass, and a
   caller that pre-set it itself has it STRIPPED on a refusal (the helper is authoritative,
   not merely additive), so routing through it can only tighten the decision.
3. **Auditability** — a honoured bypass logs WARNING, a refusal-despite-the-flag logs
   ERROR, both naming environment and reason, and neither leaking a URL or payload; and
   every decision increments an alertable Prometheus counter by reason.

The STRUCTURAL half — the alias-aware AST inventory proving the policy is the only
decision point, and that no launch flag or non-browser escape hatch disables validation
either — lives in ``test_browser_tls_inventory_4a.py``.
"""
from __future__ import annotations

import logging

import pytest

from services.runtime import browser_context_opts as policy_mod
from services.runtime.browser_context_opts import (
    BYPASS_ENVIRONMENTS,
    REASON_CI_EXPLICIT,
    REASON_FLAG_OFF,
    REASON_REFUSED_DEVELOPMENT,
    REASON_REFUSED_PRODUCTION,
    REASON_REFUSED_STAGING,
    REASON_REFUSED_UNKNOWN,
    apply_tls_opts,
    resolve_tls_policy,
)


def _set(monkeypatch, flag: str | None, environment: str | None) -> None:
    for name, value in (
        ("AGENTOS_BROWSER_IGNORE_HTTPS_ERRORS", flag),
        ("AGENTOS_ENVIRONMENT", environment),
    ):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


class TestDecisionMatrix:
    def test_default_refuses_with_nothing_configured(self, monkeypatch) -> None:
        _set(monkeypatch, None, None)
        p = resolve_tls_policy()
        assert (p.bypass, p.reason, p.flag_enabled) == (False, REASON_FLAG_OFF, False)
        assert p.environment == "development"

    @pytest.mark.parametrize("flag", [None, "false", "0", "", "1", "yes"])
    @pytest.mark.parametrize("environment", ["ci", "production", "prod", "development", "staging", "", "  ", "qa", "CI-2"])
    def test_flag_off_refuses_in_every_environment(self, monkeypatch, flag: str | None, environment: str) -> None:
        """The flag is the first gate: with it not literally ``true``, the environment is
        irrelevant — including in ``ci``, and including the truthy-LOOKING spellings."""
        _set(monkeypatch, flag, environment)
        p = resolve_tls_policy()
        assert p.bypass is False
        assert p.reason == REASON_FLAG_OFF

    @pytest.mark.parametrize("raw", ["true", "TRUE", " true ", "True", "\ttrue\n"])
    def test_flag_true_in_ci_is_honoured_case_and_space_insensitively(
        self, monkeypatch, raw: str
    ) -> None:
        _set(monkeypatch, raw, "ci")
        p = resolve_tls_policy()
        assert (p.bypass, p.reason, p.environment) == (True, REASON_CI_EXPLICIT, "ci")

    @pytest.mark.parametrize("raw", ["1", "yes", "on", "y", "TRUE!", "0", "", "  "])
    def test_truthy_looking_values_do_not_enable_a_bypass_even_in_ci(
        self, monkeypatch, raw: str
    ) -> None:
        """A typo in an environment file must not disable certificate validation. This is
        the property the next packages are most likely to erode by unifying bool parsing."""
        _set(monkeypatch, raw, "ci")
        p = resolve_tls_policy()
        assert p.bypass is False
        assert p.reason == REASON_FLAG_OFF

    @pytest.mark.parametrize("environment", ["production", "prod", " Production "])
    def test_production_refuses_even_with_the_flag_on(self, monkeypatch, environment: str) -> None:
        _set(monkeypatch, "true", environment)
        p = resolve_tls_policy()
        assert p.bypass is False
        assert p.reason == REASON_REFUSED_PRODUCTION
        assert p.flag_enabled is True, "the refusal must record that the flag WAS on"

    @pytest.mark.parametrize(
        "environment,reason",
        [
            # UNSET reads as ``development`` (get_deploy_environment's documented default).
            (None, REASON_REFUSED_DEVELOPMENT),
            ("development", REASON_REFUSED_DEVELOPMENT),
            ("local", REASON_REFUSED_DEVELOPMENT),
            # TD-0144: a known non-prod tier is labelled by its tier, not "unknown".
            ("staging", REASON_REFUSED_STAGING),
            ("preprod", REASON_REFUSED_STAGING),
            ("", REASON_REFUSED_UNKNOWN),
            ("   ", REASON_REFUSED_UNKNOWN),
            ("ci-2", REASON_REFUSED_UNKNOWN),
            ("cid", REASON_REFUSED_UNKNOWN),
            ("sandbox", REASON_REFUSED_UNKNOWN),
        ],
    )
    def test_non_approved_environments_refuse_with_their_tier_label(
        self, monkeypatch, environment: str | None, reason: str
    ) -> None:
        """Includes the UNSET case and two near-misses (``ci-2``, ``cid``): approval is an
        EXACT membership test after normalisation — never a prefix, and never merely "not
        production". Case and surrounding space DO normalise, which the next test pins.
        The refusal label is ``classify_environment``'s tier (TD-0144)."""
        _set(monkeypatch, "true", environment)
        p = resolve_tls_policy()
        assert p.bypass is False
        assert p.reason == reason

    def test_ci_with_surrounding_space_still_matches_after_normalisation(self, monkeypatch) -> None:
        _set(monkeypatch, "true", "  CI  ")
        assert resolve_tls_policy().bypass is True

    @pytest.mark.parametrize("environment", ["uat", "UAT", "  uat  "])
    def test_uat_is_an_approved_nonprod_bypass_environment(self, monkeypatch, environment: str) -> None:
        """UAT added 2026-08-17 (internal / VPN-only network). Honoured like ci — case- and
        space-insensitive after normalisation."""
        _set(monkeypatch, "true", environment)
        p = resolve_tls_policy()
        assert p.bypass is True
        assert p.reason == REASON_CI_EXPLICIT

    def test_the_approved_bypass_environments_are_ci_and_uat_nonprod_only(self) -> None:
        """Widening this tuple must edit a test that says so. NON-PROD only — ``production``
        must NEVER appear here (a prod bypass is a separate, deliberate decision)."""
        assert BYPASS_ENVIRONMENTS == ("ci", "uat")
        assert "production" not in BYPASS_ENVIRONMENTS and "prod" not in BYPASS_ENVIRONMENTS


class TestApplyTlsOpts:
    def test_refusal_leaves_kwargs_untouched(self, monkeypatch) -> None:
        _set(monkeypatch, None, None)
        out = apply_tls_opts({"viewport": {"width": 1280, "height": 720}})
        assert out == {"viewport": {"width": 1280, "height": 720}}
        assert "ignore_https_errors" not in out

    def test_bypass_injects_alongside_existing_kwargs(self, monkeypatch) -> None:
        _set(monkeypatch, "true", "ci")
        out = apply_tls_opts({"storage_state": {"cookies": []}})
        assert out["ignore_https_errors"] is True
        assert out["storage_state"] == {"cookies": []}

    def test_bare_call_site_gets_an_empty_dict_on_refusal(self, monkeypatch) -> None:
        _set(monkeypatch, None, None)
        assert apply_tls_opts(None) == {}

    def test_bare_call_site_gets_the_flag_when_honoured(self, monkeypatch) -> None:
        _set(monkeypatch, "true", "ci")
        assert apply_tls_opts(None) == {"ignore_https_errors": True}

    def test_a_production_environment_never_reaches_the_kwargs(self, monkeypatch) -> None:
        """The end-to-end shape of the refusal: the flag is on, and the option still
        never appears in what Playwright would receive."""
        _set(monkeypatch, "true", "production")
        assert apply_tls_opts({"storage_state": {"cookies": []}}) == {
            "storage_state": {"cookies": []}
        }

    def test_the_decision_is_read_at_call_time(self, monkeypatch) -> None:
        _set(monkeypatch, "true", "production")
        assert apply_tls_opts(None) == {}
        monkeypatch.setenv("AGENTOS_ENVIRONMENT", "ci")
        assert apply_tls_opts(None) == {"ignore_https_errors": True}

    @pytest.mark.parametrize(
        "flag,environment",
        [(None, None), ("false", "ci"), ("true", "production"), ("true", "staging"), ("1", "ci")],
    )
    def test_a_caller_supplied_option_is_stripped_when_the_policy_refuses(
        self, monkeypatch, flag: str | None, environment: str | None
    ) -> None:
        """The helper used to be purely ADDITIVE, so a call site that pre-set the option
        itself routed around the policy entirely. A refusal now REMOVES it: passing through
        here can only ever tighten the decision, never loosen it."""
        _set(monkeypatch, flag, environment)
        out = apply_tls_opts({"ignore_https_errors": True, "viewport": None})
        assert out == {"viewport": None}

    def test_stripping_a_caller_supplied_option_is_audited_at_error(
        self, monkeypatch, caplog
    ) -> None:
        _set(monkeypatch, None, None)
        with caplog.at_level(logging.DEBUG, logger=policy_mod.__name__):
            apply_tls_opts({"ignore_https_errors": True})
        errors = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert len(errors) == 1
        assert "STRIPPED" in errors[0].getMessage()

    def test_a_caller_supplied_option_survives_only_when_the_policy_agrees(
        self, monkeypatch
    ) -> None:
        _set(monkeypatch, "true", "ci")
        assert apply_tls_opts({"ignore_https_errors": True}) == {"ignore_https_errors": True}

    def test_the_option_name_is_defined_once(self) -> None:
        """Injection and strip must not drift apart on a rename."""
        assert policy_mod.TLS_OPTION == "ignore_https_errors"


class TestPolicyIsTamperProof:
    def test_the_resolved_decision_cannot_be_mutated(self, monkeypatch) -> None:
        """A frozen decision: a caller cannot flip ``bypass`` after the audit line was
        written, which would make the log and the behaviour disagree."""
        _set(monkeypatch, None, None)
        p = resolve_tls_policy()
        with pytest.raises(Exception):
            p.bypass = True  # type: ignore[misc]

    def test_the_accessor_resolves_from_both_config_paths(self) -> None:
        """``config_infra`` is the owner and ``services.api.config`` is the documented
        single surface (Package 4P contract); the policy imports it from the latter."""
        from services.api import config, config_infra

        assert config.get_deploy_environment is config_infra.get_deploy_environment


class TestAuditability:
    def test_a_honoured_bypass_is_audited_at_warning(self, monkeypatch, caplog) -> None:
        _set(monkeypatch, "true", "ci")
        with caplog.at_level(logging.WARNING, logger=policy_mod.__name__):
            resolve_tls_policy()
        records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(records) == 1
        msg = records[0].getMessage()
        assert "BYPASSED" in msg and "ci" in msg and REASON_CI_EXPLICIT in msg

    @pytest.mark.parametrize(
        "environment,reason",
        [("production", REASON_REFUSED_PRODUCTION), ("development", REASON_REFUSED_DEVELOPMENT)],
    )
    def test_a_refusal_despite_the_flag_is_audited_at_error(
        self, monkeypatch, caplog, environment: str, reason: str
    ) -> None:
        _set(monkeypatch, "true", environment)
        with caplog.at_level(logging.ERROR, logger=policy_mod.__name__):
            resolve_tls_policy()
        records = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert len(records) == 1
        msg = records[0].getMessage()
        assert "REFUSED" in msg and environment in msg and reason in msg

    def test_the_normal_path_is_silent(self, monkeypatch, caplog) -> None:
        """Flag off is the overwhelmingly common state; auditing it would drown the signal."""
        _set(monkeypatch, None, None)
        with caplog.at_level(logging.DEBUG, logger=policy_mod.__name__):
            resolve_tls_policy()
        assert caplog.records == []

    def test_no_audit_line_carries_a_url_or_a_payload(self, monkeypatch, caplog) -> None:
        _set(monkeypatch, "true", "ci")
        with caplog.at_level(logging.DEBUG, logger=policy_mod.__name__):
            resolve_tls_policy()
        _set(monkeypatch, "true", "production")
        with caplog.at_level(logging.DEBUG, logger=policy_mod.__name__):
            resolve_tls_policy()
        for record in caplog.records:
            msg = record.getMessage()
            assert "http" not in msg.lower(), msg
            assert "cookie" not in msg.lower(), msg
            assert "storage_state" not in msg, msg


class TestAlertability:
    """A log line is greppable, not alertable. Every decision also lands on a counter so
    ops can alert on "a context was created with certificate validation disabled" and on
    "the bridge flag is set somewhere it is not approved" (observability guardrail)."""

    _METRIC = "agentos_browser_tls_policy_total"

    def _value(self, reason: str) -> float:
        from prometheus_client import REGISTRY

        return REGISTRY.get_sample_value(self._METRIC, {"reason": reason}) or 0.0

    @pytest.mark.parametrize(
        "flag,environment,reason",
        [
            ("true", "ci", REASON_CI_EXPLICIT),
            ("true", "production", REASON_REFUSED_PRODUCTION),
            ("true", "staging", REASON_REFUSED_STAGING),
            ("true", "sandbox", REASON_REFUSED_UNKNOWN),
            (None, None, REASON_FLAG_OFF),
        ],
    )
    def test_every_decision_increments_its_reason(
        self, monkeypatch, flag: str | None, environment: str | None, reason: str
    ) -> None:
        pytest.importorskip("prometheus_client")
        before = self._value(reason)
        _set(monkeypatch, flag, environment)
        resolve_tls_policy()
        assert self._value(reason) == before + 1

    def test_stripping_a_caller_supplied_option_is_counted(self, monkeypatch) -> None:
        pytest.importorskip("prometheus_client")
        before = self._value(policy_mod.REASON_STRIPPED)
        _set(monkeypatch, None, None)
        apply_tls_opts({"ignore_https_errors": True})
        assert self._value(policy_mod.REASON_STRIPPED) == before + 1

    def test_a_metrics_failure_never_breaks_the_decision(self, monkeypatch) -> None:
        """Telemetry is advisory: with the metrics module unimportable, the DECISION must
        still come back (the log line stays the load-bearing audit record). ``None`` in
        ``sys.modules`` makes the import inside ``_record_decision`` raise, so this
        exercises the real guard rather than a stub of it."""
        import sys

        _set(monkeypatch, "true", "ci")
        monkeypatch.setitem(sys.modules, "services.infra.metrics", None)
        assert resolve_tls_policy().bypass is True
        _set(monkeypatch, "true", "production")
        assert resolve_tls_policy().bypass is False

