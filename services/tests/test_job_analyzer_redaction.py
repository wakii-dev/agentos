"""G4 — job_analyzer honours the global redaction controls (G7 flags).

Default: skip redaction (user-uploaded doc) but RECORD the reason.
Strict:  apply identity redaction to the requirement text before the LLM.
Disabled: skip, reason = redaction_disabled_globally.

These tests run in mock mode (keyword heuristic) so no real LLM is called; the
redaction decision + redaction_report are what we assert. Mock keyword detection
runs on the ORIGINAL text, so domain detection must be unaffected by redaction.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.job_analyzer import analyze_requirement


@pytest.fixture(autouse=True)
def _mock_env(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    # Default redaction env clean — let Settings defaults drive each test.
    monkeypatch.delenv("AGENTOS_REDACTION_ENABLED", raising=False)
    monkeypatch.delenv("AGENTOS_REDACTION_STRICT", raising=False)
    # Pin the Settings singleton to its defaults so the env-unset accessor
    # fallback is deterministic regardless of test ordering (another test under
    # xdist may have mutated the shared singleton). Strict-mode tests set
    # AGENTOS_REDACTION_STRICT=true, which the accessor reads BEFORE this
    # fallback, so they are unaffected.
    from services.api import config as _cfg
    monkeypatch.setattr(_cfg.settings, "redaction_enabled", True, raising=False)
    monkeypatch.setattr(_cfg.settings, "redaction_strict", False, raising=False)


# A requirement carrying an identity-shaped value (synthetic, obviously fake).
_REQ = (
    "Đối soát ví điện tử với Bravo TK 1131004001. "
    "Khách Hàng Mẫu Alpha (MST 9999900001) cần được kiểm tra. "
    "Kế toán trưởng duyệt kết quả."
)


class TestDefaultSkipRecordsReason:
    def test_default_skips_but_records_reason(self):
        result = analyze_requirement(_REQ, mock=True)
        rr = result["redaction_report"]
        assert rr["skipped"] is True
        # G4: must now record WHY it was skipped (previously bare {"skipped": True}).
        assert rr["reason"] == "user_uploaded_doc_with_ui_disclaimer"
        # Domain detection unaffected.
        assert result["data"]["analysis"]["domain_detected"] == "finance"


class TestStrictModeRedacts:
    def test_strict_applies_identity_redaction(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_REDACTION_STRICT", "true")
        result = analyze_requirement(_REQ, mock=True)
        rr = result["redaction_report"]
        assert rr["skipped"] is False
        assert rr["reason"] == "strict_mode_identity_redaction"
        # Identity tokens were created from the requirement text.
        assert rr["tokens_created"] >= 1
        assert "token_map_id" in rr
        # Domain detection (mock keyword on ORIGINAL text) unaffected.
        assert result["data"]["analysis"]["domain_detected"] == "finance"

    def test_strict_via_settings_default(self, monkeypatch):
        """Strict can also be driven by the Settings default, not just env."""
        import services.api.config as cfg

        monkeypatch.setattr(cfg.settings, "redaction_strict", True, raising=False)
        result = analyze_requirement(_REQ, mock=True)
        assert result["redaction_report"]["skipped"] is False

    def test_strict_llm_text_has_no_raw_identity(self, monkeypatch):
        """The text that reaches injection-defense (and thus the LLM) is masked."""
        monkeypatch.setenv("AGENTOS_REDACTION_STRICT", "true")
        from services.runtime.ai import job_analyzer as ja

        captured: dict = {}
        orig = ja.defended_prompt

        def _spy(system, user, **kw):
            captured["user"] = user
            return orig(system, user, **kw)

        monkeypatch.setattr(ja, "defended_prompt", _spy)
        analyze_requirement(_REQ, mock=True)
        # PII must NOT reach the prompt sent to the model.
        assert "Khách Hàng Mẫu Alpha" not in captured["user"]
        assert "9999900001" not in captured["user"]


class TestStrictFailClosed:
    """Strict mode must REFUSE (not downgrade to raw send) if it cannot mask."""

    def test_non_string_redaction_refuses(self, monkeypatch):
        """If the redactor returns a non-string in strict mode → REDACTION_FAILED,
        never a raw-text fallback."""
        monkeypatch.setenv("AGENTOS_REDACTION_STRICT", "true")
        from services.runtime.ai import job_analyzer as ja

        class _BadRedactor:
            def redact(self, text, policy, *, tenant_id=""):
                from services.runtime.ai.redactor import TokenMap
                return {"not": "a string"}, TokenMap(tenant_id=tenant_id)

        monkeypatch.setattr(ja, "Redactor", _BadRedactor)
        result = analyze_requirement(_REQ, mock=True)
        assert result["ok"] is False
        assert result["error"] == "REDACTION_FAILED"
        assert "data" not in result

    def test_leak_through_redaction_refuses(self, monkeypatch):
        """If masked identity still appears in the redacted output → refuse."""
        monkeypatch.setenv("AGENTOS_REDACTION_STRICT", "true")
        from services.runtime.ai import job_analyzer as ja

        from services.runtime.ai.redactor import Redactor as _RealRedactor

        class _LeakyRedactor(_RealRedactor):
            def redact(self, text, policy, *, tenant_id=""):
                from services.runtime.ai.redactor import TokenMap
                # Pretend redaction ran but left the raw identity in place.
                return text, TokenMap(tenant_id=tenant_id)

        monkeypatch.setattr(ja, "Redactor", _LeakyRedactor)
        result = analyze_requirement(_REQ, mock=True)
        assert result["ok"] is False
        assert result["error"] == "REDACTION_FAILED"
        # Fail-closed report does not claim a successful redaction.
        assert result["redaction_report"]["reason"] == "strict_mode_refused"


class TestDisabledGlobally:
    def test_disabled_skips_with_reason(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_REDACTION_ENABLED", "false")
        result = analyze_requirement(_REQ, mock=True)
        rr = result["redaction_report"]
        assert rr["skipped"] is True
        assert rr["reason"] == "redaction_disabled_globally"

    def test_disabled_overrides_strict(self, monkeypatch):
        """Master off wins even if strict is set."""
        monkeypatch.setenv("AGENTOS_REDACTION_ENABLED", "false")
        monkeypatch.setenv("AGENTOS_REDACTION_STRICT", "true")
        result = analyze_requirement(_REQ, mock=True)
        assert result["redaction_report"]["reason"] == "redaction_disabled_globally"


class TestFlagAccessors:
    def test_defaults(self, monkeypatch):
        from services.api.config import redaction_enabled, redaction_strict

        monkeypatch.delenv("AGENTOS_REDACTION_ENABLED", raising=False)
        monkeypatch.delenv("AGENTOS_REDACTION_STRICT", raising=False)
        assert redaction_enabled() is True
        assert redaction_strict() is False

    def test_env_overrides(self, monkeypatch):
        from services.api.config import redaction_enabled, redaction_strict

        monkeypatch.setenv("AGENTOS_REDACTION_ENABLED", "false")
        monkeypatch.setenv("AGENTOS_REDACTION_STRICT", "true")
        assert redaction_enabled() is False
        assert redaction_strict() is True


class TestStrictLeakCheckUsesTenantGazetteer:
    """#3030 — assert_no_leak must use the SAME tenant gazetteer as redact().

    A value the tenant allowlist keeps (not masked) must not be re-flagged as a
    leak by a check that ran without the tenant (FADS-53528, 'Anh Kiên').
    """

    class _AllowAll:
        def allows(self, value: str) -> bool:  # tenant keeps every NAME candidate
            return True

    def test_allowlisted_value_is_not_a_false_leak(self, monkeypatch):
        from services.runtime.ai import job_analyzer, redactor

        def _gaz(tenant_id):
            return self._AllowAll() if tenant_id == "t-3030" else None

        monkeypatch.setattr(redactor, "_gazetteer_for", _gaz)
        text = "Anh Kiên báo lỗi đơn hàng không đồng bộ."
        _out, report, _tm = job_analyzer.apply_redaction(text, "t-3030", force_strict=True)
        assert report["skipped"] is False

    def test_without_tenant_name_is_still_masked(self):
        from services.runtime.ai import job_analyzer

        text = "Anh Kiên báo lỗi đơn hàng không đồng bộ."
        out, report, _tm = job_analyzer.apply_redaction(text, "", force_strict=True)
        assert "Kiên" not in out
