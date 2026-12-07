"""R-23 (spec hr-07b-econtract-signing-reminder): a ``notify_send`` step names the tenant's
FPT Chat bot that speaks (``config.bot``); its token lives in the vault, never in a pack or a
response. Pure: an in-memory vault double with the SessionVault service-read gate."""
from __future__ import annotations

import asyncio

import pytest

from services.notifications import bots


class _Vault:
    """put/get/bind_worker of ``SessionVault`` as ``api_credentials`` calls them: a service
    read needs the caller bound to the key (the real vault's worker-binding gate)."""

    def __init__(self):
        self.rows: dict[str, bytes] = {}
        self.bound: dict[str, set] = {}

    def put(self, key, blob, **_kw):
        self.rows[key] = blob

    def bind_worker(self, key, worker_id, **_kw):
        self.bound.setdefault(key, set()).add(worker_id)

    def get(self, key, *, tenant_id=None, caller_kind="human", caller_worker_id=None, **_kw):
        if key not in self.rows:
            return None
        if caller_kind == "service" and caller_worker_id not in self.bound.get(key, set()):
            raise PermissionError("worker not bound")
        return self.rows[key]


def test_no_bot_means_the_default_bot():
    assert bots.token_for({"channel": "fptchat"}, "long_chau", vault=_Vault()) is None


def test_named_bot_reads_its_tenant_token_through_the_bound_reader():
    vault = _Vault()
    bots.put_token(vault, tenant_id="long_chau", name="flc_ban_nhan_su", token="tok-1",
                   actor="admin")
    key = "api_cred:long_chau:fptchat_bot.flc_ban_nhan_su:token"
    assert vault.bound[key] == {bots.READER}
    assert bots.token_for({"bot": "flc_ban_nhan_su"}, "long_chau", vault=vault) == "tok-1"


def test_bot_of_another_tenant_is_not_configured_here():
    vault = _Vault()
    bots.put_token(vault, tenant_id="fptshop", name="flc_ban_nhan_su", token="tok-1",
                   actor="admin")
    with pytest.raises(bots.BotNotConfigured, match="NOTIFY_BOT_NOT_CONFIGURED"):
        bots.token_for({"bot": "flc_ban_nhan_su"}, "long_chau", vault=vault)


@pytest.mark.parametrize("name", ["", "A", "Bad-Name", "1bot", "x" * 41, 7])
def test_bad_name_is_refused_by_lint_and_runtime(name):
    step = {"id": "s08", "activity": "notify_send", "config": {"bot": name}}
    assert bots.config_problems(step) and "NOTIFY_BOT_INVALID" in bots.config_problems(step)[0]
    with pytest.raises(ValueError, match="NOTIFY_BOT_INVALID"):
        bots.token_for({"bot": name}, "long_chau", vault=_Vault())


def test_lint_accepts_a_good_name_and_no_bot():
    assert bots.config_problems({"id": "s", "config": {"bot": "flc_ban_nhan_su"}}) == []
    assert bots.config_problems({"id": "s", "config": {"channel": "fptchat"}}) == []


def test_send_text_speaks_with_the_given_bot_token(monkeypatch):
    from services.notifications import service

    seen: list = []

    class _Client:
        def __init__(self, bot_token=None, **_kw):
            seen.append(bot_token)

        def send_message(self, **_kw):
            from services.integrations.fptchat.client import FPTChatResponse
            return FPTChatResponse(success=True, status_code=200)

    monkeypatch.setattr(service, "_is_enabled", lambda *_a, **_k: True)
    monkeypatch.setattr("services.integrations.fptchat.FPTChatClient", _Client)
    assert service.send_text(["a@corp.test"], "x", bot_token="tok-1").sent
    assert service.send_text(["a@corp.test"], "x").sent
    assert seen == ["tok-1", None]


def test_admin_route_stores_the_token_and_never_echoes_it(monkeypatch):
    from services.api import routes_admin_notify_bots as route

    vault, audits = _Vault(), []

    class _Store:
        def audit(self, **kw):
            audits.append(kw)

    monkeypatch.setattr(route, "_vault", lambda: vault)
    monkeypatch.setattr(route, "_get_store", lambda: _Store())
    p = type("P", (), {"username": "admin"})()
    out = asyncio.run(route.put_notify_bot("flc_ban_nhan_su",
                                           {"tenant": "long_chau", "token": "tok-secret"}, p=p))
    assert out == {"bot": "flc_ban_nhan_su", "tenant": "long_chau", "configured": True}
    assert bots.token_for({"bot": "flc_ban_nhan_su"}, "long_chau", vault=vault) == "tok-secret"
    assert "tok-secret" not in repr(audits) and audits[0]["payload"] == {"bot": "flc_ban_nhan_su"}


@pytest.mark.parametrize("body", [{"tenant": "long_chau"}, {"tenant": "long_chau", "token": "a b"},
                                  {"tenant": "long_chau", "token": "t", "x": 1}, "tok-secret"])
def test_admin_route_refuses_a_bad_body_without_the_token(monkeypatch, body):
    from services.api import routes_admin_notify_bots as route

    monkeypatch.setattr(route, "_vault", lambda: _Vault())
    p = type("P", (), {"username": "admin"})()
    with pytest.raises(Exception) as exc:
        asyncio.run(route.put_notify_bot("flc_ban_nhan_su", body, p=p))
    assert "tok-secret" not in repr(exc.value) and "a b" not in repr(exc.value)
