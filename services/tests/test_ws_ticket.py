"""Unit tests for the short-lived signed WebSocket ticket (TD-0148).

No Postgres needed — the signing key is derived from ``AGENTOPS_VAULT_KEY``
(monkeypatched here) with a ``JWT_DEV_SECRET`` dev fallback; nothing touches the
DB. Covers: mint→verify round-trip (all principal fields incl. tenant/roles/kind),
wrong-scope, expiry, tamper (body + sig + malformed), and the no-key path.
"""
from __future__ import annotations

import pytest

from services.api._ws_ticket import (
    TICKET_TTL_SECONDS,
    WsTicketUnavailable,
    mint_ws_ticket,
    verify_ws_ticket,
)
from services.api.auth import Principal


def _principal() -> Principal:
    return Principal(
        username="finance.lead",
        email="finance.lead@local",
        name="Finance Lead",
        roles=["finance.tax_lead", "finance.operator"],
        groups=["finance.tax_lead"],
        kind="human",
        worker_id=None,
        tenant_id="fptshop",
    )


@pytest.fixture(autouse=True)
def _stable_key(monkeypatch):
    # A stable derived key regardless of ambient env / dev-secret fallback, so the
    # tests are deterministic on any harness.
    monkeypatch.setenv("AGENTOPS_VAULT_KEY", "unit-test-vault-key-0123456789abcdef")
    yield


def test_mint_verify_roundtrip_preserves_principal():
    p = _principal()
    scope = "rec:worker_x:rec_123"
    ticket = mint_ws_ticket(p, scope=scope)
    assert isinstance(ticket, str) and ticket.count(".") == 1

    got = verify_ws_ticket(ticket, scope=scope)
    assert got is not None
    assert got.username == p.username
    assert got.email == p.email
    assert got.name == p.name
    assert got.roles == p.roles
    assert got.groups == p.groups
    assert got.kind == p.kind
    assert got.worker_id == p.worker_id
    assert got.tenant_id == p.tenant_id


def test_service_principal_fields_roundtrip():
    # A service (worker-runtime) principal carries kind='service' + worker_id + no tenant.
    p = Principal(
        username="svc", email="", name="", roles=[], groups=[],
        kind="service", worker_id="an_fetch_1", tenant_id=None,
    )
    ticket = mint_ws_ticket(p, scope="sess:sess_1")
    got = verify_ws_ticket(ticket, scope="sess:sess_1")
    assert got is not None
    assert got.kind == "service"
    assert got.worker_id == "an_fetch_1"
    assert got.tenant_id is None
    assert got.roles == []


def test_wrong_scope_returns_none():
    ticket = mint_ws_ticket(_principal(), scope="rec:worker_x:rec_123")
    assert verify_ws_ticket(ticket, scope="rec:worker_x:rec_999") is None
    assert verify_ws_ticket(ticket, scope="sess:rec_123") is None


def test_expired_ticket_returns_none(monkeypatch):
    # Fake clock injected into the module namespace (isolated — does NOT touch the
    # global time module). mint at t0, verify at t0+TTL+1 → expired → None.
    class _Clock:
        def __init__(self, t: float) -> None:
            self.t = t

        def time(self) -> float:
            return self.t

    clk = _Clock(1_000_000.0)
    monkeypatch.setattr("services.api._ws_ticket.time", clk)

    ticket = mint_ws_ticket(_principal(), scope="rec:a:b")
    # Still valid just before the TTL boundary.
    clk.t = 1_000_000.0 + TICKET_TTL_SECONDS - 1
    assert verify_ws_ticket(ticket, scope="rec:a:b") is not None
    # Expired one second past the TTL.
    clk.t = 1_000_000.0 + TICKET_TTL_SECONDS + 1
    assert verify_ws_ticket(ticket, scope="rec:a:b") is None


def test_tampered_body_or_sig_returns_none():
    scope = "rec:a:b"
    ticket = mint_ws_ticket(_principal(), scope=scope)
    body, sig = ticket.split(".", 1)

    # Flip a char in the body → HMAC over the body no longer matches the sig.
    bad_body = ("A" if body[0] != "A" else "B") + body[1:]
    assert verify_ws_ticket(f"{bad_body}.{sig}", scope=scope) is None

    # Flip a char in the sig.
    bad_sig = ("A" if sig[0] != "A" else "B") + sig[1:]
    assert verify_ws_ticket(f"{body}.{bad_sig}", scope=scope) is None

    # Malformed / empty / None → miss (never raises).
    assert verify_ws_ticket("not-a-ticket", scope=scope) is None
    assert verify_ws_ticket("only-one-part.", scope=scope) is None
    assert verify_ws_ticket(".only-sig", scope=scope) is None
    assert verify_ws_ticket("", scope=scope) is None
    assert verify_ws_ticket(None, scope=scope) is None


def test_no_key_mint_raises_and_verify_none(monkeypatch):
    # No vault key AND no dev secret → no derivable signing key.
    monkeypatch.delenv("AGENTOPS_VAULT_KEY", raising=False)
    monkeypatch.setattr("services.api._ws_ticket.JWT_DEV_SECRET", "")

    with pytest.raises(WsTicketUnavailable):
        mint_ws_ticket(_principal(), scope="rec:a:b")
    # verify never raises even without a key — it just misses.
    assert verify_ws_ticket("anything.anything", scope="rec:a:b") is None


def test_validly_signed_but_type_malformed_payload_is_clean_miss():
    # Defense-in-depth (matters in the known-constant dev-secret tier where forgery
    # is possible): a payload that PASSES the HMAC check but carries a NON-ITERABLE
    # roles/groups (e.g. an int/bool) previously raised TypeError out of verify —
    # violating the "NEVER raises" contract the fail-closed 4001 path leans on. It
    # must instead be a clean None miss. (A dict/str is iterable → not a raise vector.)
    import hashlib
    import hmac
    import json
    import time

    from services.api import _ws_ticket as wt

    key = wt._ticket_key()
    assert key is not None
    now = int(time.time())

    def _signed(extra: dict) -> str:
        payload = {
            "v": 1, "sub": "u", "kind": "human", "tenant": "fptshop",
            "email": "", "name": "", "worker_id": None,
            "roles": [], "groups": [],
            "scope": "rec:a:b", "iat": now, "exp": now + 60,
            **extra,
        }
        body = wt._b64url_encode(json.dumps(payload).encode("utf-8"))
        sig = hmac.new(key, body.encode("ascii"), hashlib.sha256).digest()
        return f"{body}.{wt._b64url_encode(sig)}"

    # Non-iterable roles/groups → previously TypeError; now a clean None miss (no raise).
    for extra in ({"roles": 5}, {"roles": True}, {"groups": 7}):
        assert verify_ws_ticket(_signed(extra), scope="rec:a:b") is None
