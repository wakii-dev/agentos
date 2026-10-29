"""The derive hosts reach the gateway redactor (spec access-request-chat-self-service T-16,
rule 2): every ``intent.derive_hosts.<name>`` of the tenant, read by prefix, is the
redaction policy's ``link_hosts`` — so a digit id inside a declared link survives S0."""
from __future__ import annotations

from services.runtime.intent import config as intent_config
from services.runtime.tenant_config_store import list_prefixed, set_value

JIRA, WIKI = "jira.example.test", "wiki.example.test"


def test_list_prefixed_reads_every_key_of_the_prefix_and_escapes_like(pg_store):
    set_value(pg_store, "t1", "intent.derive_hosts.jira", JIRA)
    set_value(pg_store, "t1", "intent.derive_hosts.confluence", WIKI)
    # `_` in the prefix is a LIKE wildcard: an unescaped pattern would also match this
    set_value(pg_store, "t1", "intent.deriveXhosts.other", "x.example.test")
    set_value(pg_store, "t1", "intent.derive_hosts.empty", "")
    set_value(pg_store, "t2", "intent.derive_hosts.jira", "other-tenant.example.test")
    assert list_prefixed(pg_store, "t1", "intent.derive_hosts.") == {
        "intent.derive_hosts.jira": JIRA, "intent.derive_hosts.confluence": WIKI}


def test_a_write_is_seen_by_the_next_prefixed_read(pg_store):
    assert list_prefixed(pg_store, "t3", "intent.derive_hosts.") == {}
    set_value(pg_store, "t3", "intent.derive_hosts.jira", JIRA)
    assert list_prefixed(pg_store, "t3", "intent.derive_hosts.") == {
        "intent.derive_hosts.jira": JIRA}


def test_all_derive_hosts_is_the_union_through_the_one_host_rule(monkeypatch):
    stored = {"intent.derive_hosts.jira": f"{JIRA} bad_host!",
              "intent.derive_hosts.confluence": f"{WIKI}:8443"}
    monkeypatch.setattr("services.runtime.tenant_config_store.list_prefixed",
                        lambda store, tenant, prefix: dict(stored))
    monkeypatch.setattr("services.api.app.get_store", lambda: object())
    monkeypatch.setattr(intent_config, "_tenant_text", lambda key, t: stored.get(key))
    assert intent_config.all_derive_hosts("t1") == frozenset({JIRA, f"{WIKI}:8443"})
    assert intent_config.all_derive_hosts(None) == frozenset()


def test_the_gateway_redactor_keeps_an_id_in_a_declared_link_only(monkeypatch):
    from services.runtime.ai import guard
    from services.runtime.intent import gateway

    monkeypatch.setattr(guard, "check_input", lambda *a, **k: type("V", (), {"action": "allow"})())
    link = f"https://{WIKI}/pages/viewpage.action?pageId=3083473551&spaceKey=TOS"
    text = f"cho em vào {link} nhé, sđt 0912345678"
    monkeypatch.setattr(intent_config, "all_derive_hosts", lambda t: frozenset({WIKI}))
    kept, _, _ = gateway._guard_and_redact(None, text, surface="kb_chat", tenant_id="t1",
                                           turn_id="kbt_1")
    assert link in kept and "0912345678" not in kept
    monkeypatch.setattr(intent_config, "all_derive_hosts", lambda t: frozenset())
    masked, _, _ = gateway._guard_and_redact(None, text, surface="kb_chat", tenant_id="t1",
                                             turn_id="kbt_1")
    assert "3083473551" not in masked  # no declared host ⇒ masked exactly as before
