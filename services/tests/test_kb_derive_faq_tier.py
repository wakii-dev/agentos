"""ADR-0084 (spec kb-faq-admin-restore, B 2026-10-22): FAQ generation may run on the
dedicated ``faq`` LLM tier, per tenant, switched from the admin KB settings.

Each test is red when its piece is reverted:

* routing — only feature ``kb_derive`` and only for a tenant listed in
  ``kb.faq.faq_tier_tenants`` resolves to the ``faq`` tier; every other tenant/feature
  (chat, light) keeps the self-hosted ``openai_compat`` tiers;
* fail loud — the ``faq`` tier has no code defaults: a missing/half config raises
  :class:`LLMTierNotConfiguredError` before any model call, and the derive records the
  error per section instead of falling back to H100;
* the admin save is refused (422) while the tier is unconfigured, and every change is
  audited (``admin.kb_setting.set``);
* redaction runs on this route (PII never reaches the anthropic call), the per-call
  ``reasoning_effort`` is NOT sent to anthropic, and ``ai_invocations`` records
  provider / model / tokens / cost.

Synthetic text only; no network (the anthropic invoke is stubbed).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.api.config_llm import LLMTierNotConfiguredError, get_llm_tier_config
from services.runtime import kb_settings_store as kbs
from services.runtime.ai import gateway
from services.runtime.ai.llm_service import (
    LLMService, _breaker_lock, _breakers, _resolve_tier_config,
)

KEY = "kb.faq.faq_tier_tenants"
TENANT, OTHER = "faqtier_t1", "faqtier_t2"
SONNET = "claude-sonnet-4-6"
_ADMIN = "admin.platform"
_H100 = "http://h100.test:8090/v1"


def _bust() -> None:
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for tier in ("LIGHT", "STANDARD"):
        monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "openai_compat")
        monkeypatch.setenv(f"LLM_BASE_URL_{tier}", _H100)
        monkeypatch.setenv(f"LLM_MODEL_{tier}", "gemma-test")
    for name in ("PROVIDER", "MODEL", "BASE_URL", "API_KEY", "EXTRA_BODY"):
        monkeypatch.delenv(f"LLM_{name}_FAQ", raising=False)
    monkeypatch.setenv("AGENTOS_AI_SYNTHETIC_ONLY", "false")
    with _breaker_lock:
        _breakers.clear()
    _bust()
    kbs.set_setting(get_store(), KEY, "")
    yield
    kbs.set_setting(get_store(), KEY, "")
    _bust()


def _faq_env(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER_FAQ", "anthropic")
    monkeypatch.setenv("LLM_MODEL_FAQ", SONNET)


def _opt_in(*tenants: str) -> None:
    kbs.set_setting(get_store(), KEY, ",".join(tenants))


# ── routing ─────────────────────────────────────────────────────────────────

def test_default_is_h100_for_everyone(monkeypatch):
    _faq_env(monkeypatch)
    tier, cfg = _resolve_tier_config("kb_derive", "auto", TENANT)
    assert (tier, cfg["provider"]) == ("light", "openai_compat")


def test_only_kb_derive_of_a_listed_tenant_routes_to_the_faq_tier(monkeypatch):
    _faq_env(monkeypatch)
    _opt_in(TENANT)
    tier, cfg = _resolve_tier_config("kb_derive", "auto", TENANT)
    assert (tier, cfg["provider"], cfg["model"]) == ("faq", "anthropic", SONNET)
    # another tenant, other features of the SAME tenant, and the shared tiers: untouched
    assert _resolve_tier_config("kb_derive", "auto", OTHER)[0] == "light"
    for feature, want in (("chat", "standard"), ("summary", "light"),
                          ("kb.faq.paraphrase", "standard")):
        t, c = _resolve_tier_config(feature, "auto", TENANT)
        assert (t, c["provider"]) == (want, "openai_compat"), feature
    assert get_llm_tier_config("light")["provider"] == "openai_compat"
    # back to H100 by clearing the setting — no redeploy
    _opt_in()
    assert _resolve_tier_config("kb_derive", "auto", TENANT)[0] == "light"


def test_tenant_list_parsing():
    assert kbs.tenant_list(" a , b,,c ") == frozenset({"a", "b", "c"})
    assert kbs.tenant_list("") == frozenset()


# ── fail loud ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("env", [
    {},                                                         # nothing set
    {"LLM_PROVIDER_FAQ": "anthropic"},                          # no model
    {"LLM_MODEL_FAQ": SONNET},                                  # no provider
    {"LLM_PROVIDER_FAQ": "bogus", "LLM_MODEL_FAQ": SONNET},
    {"LLM_PROVIDER_FAQ": "openai_compat", "LLM_MODEL_FAQ": "m"},  # no base url
    {"LLM_PROVIDER_FAQ": "anthropic", "LLM_MODEL_FAQ": SONNET,
     "LLM_EXTRA_BODY_FAQ": '{"reasoning_effort":"none"}'},     # ignored by anthropic
])
def test_faq_tier_has_no_defaults(monkeypatch, env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(LLMTierNotConfiguredError):
        get_llm_tier_config("faq")


def test_misconfigured_route_fails_loud_without_calling_any_model(monkeypatch):
    _faq_env(monkeypatch)
    _opt_in(TENANT)
    monkeypatch.delenv("LLM_MODEL_FAQ")  # the deploy later loses half of the faq tier
    calls: list[str] = []
    monkeypatch.setattr(LLMService, "_invoke_anthropic", lambda self, **kw: calls.append("a"))
    monkeypatch.setattr(LLMService, "_invoke_openai_compat",
                        lambda self, **kw: calls.append("o"))
    with pytest.raises(LLMTierNotConfiguredError):
        LLMService(api_key="k").complete(
            feature="kb_derive", system_prompt="s", user_prompt="u",
            metadata={"tenant_id": TENANT, "dataset_kind": "synthetic"})
    assert calls == []

    from services.runtime.knowledge import faq_gen
    from services.runtime.knowledge.structure import split_sections

    sections = split_sections("# Điều 1\nNhân viên được nghỉ phép 12 ngày mỗi năm.\n")
    got = faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=False)
    assert got.faqs == () and got.errors, "no H100 fallback: every section reports the error"
    assert all("LLMTierNotConfiguredError" in e for e in got.errors)
    assert calls == []


# ── admin switch: validated + audited ───────────────────────────────────────

def _hdr() -> dict:
    return {"Authorization": f"Bearer {make_dev_token(_ADMIN)}"}


def _audits() -> list[dict]:
    rows = get_store().list_audit(page_size=200)[0]
    return [r for r in rows if r.get("event_type") == "admin.kb_setting.set"
            and (r.get("payload") or {}).get("key") == KEY]


def test_admin_switch_is_refused_while_unconfigured_then_audited(monkeypatch):
    client = TestClient(app, raise_server_exceptions=False)
    before = len(_audits())
    r = client.put(f"/admin/kb-settings/{KEY}", json={"value": TENANT}, headers=_hdr())
    assert r.status_code == 422, r.text
    assert len(_audits()) == before
    r = client.put(f"/admin/kb-settings/{KEY}", json={"value": "bad tenant!"}, headers=_hdr())
    assert r.status_code == 422, r.text

    _faq_env(monkeypatch)
    r = client.put(f"/admin/kb-settings/{KEY}", json={"value": TENANT}, headers=_hdr())
    assert r.status_code == 200, r.text
    assert (r.json()["value"], r.json()["source"]) == (TENANT, "db")
    assert _resolve_tier_config("kb_derive", "auto", TENANT)[0] == "faq"
    r = client.put(f"/admin/kb-settings/{KEY}", json={"value": ""}, headers=_hdr())
    assert r.status_code == 200, r.text
    audits = _audits()
    assert len(audits) == before + 2
    assert {(a["payload"]["before"], a["payload"]["after"]) for a in audits[:2]} == {
        ("", TENANT), (TENANT, "")}
    assert _resolve_tier_config("kb_derive", "auto", TENANT)[0] == "light"


# ── the call itself: redaction, no extra_body, audit row ────────────────────

_CCCD = "079012345678"  # synthetic 12-digit id: the redactor masks it


def _anthropic_stub(sent: list[dict]):
    def _invoke(self, **kw):
        sent.append(kw)
        raw = SimpleNamespace(content=[SimpleNamespace(
            type="tool_use", input={"faqs": [], "facts": []})])
        usage = {"input_tokens": 1000, "output_tokens": 200, "cache_read": 0,
                 "cache_creation": 0}
        return "", usage, raw
    return _invoke


def test_route_redacts_drops_extra_body_and_audits(monkeypatch, pg_store):
    _faq_env(monkeypatch)
    _opt_in(TENANT)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **kw: pg_store)
    sent: list[dict] = []
    monkeypatch.setattr(LLMService, "_invoke_anthropic", _anthropic_stub(sent))
    compat: list[dict] = []
    monkeypatch.setattr(LLMService, "_invoke_openai_compat",
                        lambda self, **kw: compat.append(kw))
    redacted: list[str] = []
    real_redact = gateway.Redactor.redact

    def _spy(self, payload, policy, **kw):
        redacted.append(kw.get("tenant_id", ""))
        return real_redact(self, payload, policy, **kw)

    monkeypatch.setattr(gateway.Redactor, "redact", _spy)

    out = gateway.call_tool(
        LLMService(api_key="k"), feature="kb_derive", system_prompt="sys",
        payload={"section_text": f"Người lao động số CCCD {_CCCD} được nghỉ 12 ngày."},
        tool={"name": "propose", "input_schema": {"type": "object"}},
        policy=gateway.capture_spec_policy(), tenant_id=TENANT,
        extra_body={"reasoning_effort": "low"}, max_tokens=4096,
    )
    assert out.data == {"faqs": [], "facts": []}
    assert redacted == [TENANT]
    assert len(sent) == 1 and compat == []
    call = sent[0]
    assert call["model"] == SONNET
    assert _CCCD not in call["user_prompt"]
    assert "reasoning_effort" not in repr(call)  # never reaches the anthropic request
    assert call["max_tokens"] == 4096

    with pg_store._conn() as c:
        rows = pg_store._exec(
            c, "SELECT * FROM ai_invocations WHERE feature = ?", ("kb_derive",)).fetchall()
    assert len(rows) == 1
    row = dict(rows[0])
    assert (row["provider"], row["model"], row["tenant_id"]) == ("anthropic", SONNET, TENANT)
    assert (row["input_tokens"], row["output_tokens"]) == (1000, 200)
    assert float(row["cost_usd"]) == pytest.approx((1000 * 3.0 + 200 * 15.0) / 1e6)
    assert row["redaction_applied"] in (True, 1)


# ── the route itself: only the opt-in, only through the redacting gateway ──────

def test_naming_the_faq_tier_never_reaches_a_model(monkeypatch):
    """A workflow ``llm_generate`` op takes ``model_tier`` from user params: naming the
    tier must not bypass the per-tenant opt-in (any tenant, any feature)."""
    from services.runtime.ai.llm_feature_tier import OptInRouteError

    _faq_env(monkeypatch)
    calls: list[str] = []
    monkeypatch.setattr(LLMService, "_invoke_anthropic", lambda self, **kw: calls.append("a"))
    for tenant in (TENANT, OTHER):
        with pytest.raises(OptInRouteError):
            LLMService(api_key="k").complete(
                feature="narrative", system_prompt="s", user_prompt="u", model_tier="faq",
                metadata={"tenant_id": tenant, "dataset_kind": "synthetic"})
    assert calls == []


def test_the_opt_in_route_needs_the_redacting_gateway(monkeypatch):
    """``feature='kb_derive'`` named by a caller that skips ``call_tool`` (no redaction
    stamp) is refused for an opted-in tenant — raw text never leaves H100."""
    from services.runtime.ai.llm_feature_tier import OptInRouteError

    _faq_env(monkeypatch)
    _opt_in(TENANT)
    calls: list[str] = []
    monkeypatch.setattr(LLMService, "_invoke_anthropic", lambda self, **kw: calls.append("a"))
    with pytest.raises(OptInRouteError):
        LLMService(api_key="k").complete(
            feature="kb_derive", system_prompt="s", user_prompt="CCCD 079012345678",
            metadata={"tenant_id": TENANT, "dataset_kind": "synthetic"})
    assert calls == []
