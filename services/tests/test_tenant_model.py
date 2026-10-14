"""Stage 3H: tenant (chain) sourced from the verified identity, fail-closed.

tenant_of() must return the chain claim and reject a human identity that carries
no chain — the old username fallback is gone (tenant is a security boundary)."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.api.auth import Principal, tenant_of, make_dev_token, _decode_dev, SEED_USERS


def _principal(**kw) -> Principal:
    base = dict(username="u", email="", name="", roles=[], groups=[])
    base.update(kw)
    return Principal(**base)


def test_tenant_of_returns_chain():
    assert tenant_of(_principal(tenant_id="fptshop")) == "fptshop"


def test_tenant_of_fail_closed_when_no_chain():
    with pytest.raises(HTTPException) as exc:
        tenant_of(_principal(tenant_id=None))
    assert exc.value.status_code == 403
    assert exc.value.detail["error"] == "NO_TENANT"


def test_tenant_of_never_falls_back_to_username():
    # Even with a username present, a missing chain must NOT resolve to it.
    with pytest.raises(HTTPException):
        tenant_of(_principal(username="finance.lead", tenant_id=None))


def test_dev_token_carries_chain_claim():
    tok = make_dev_token("finance.lead")
    claims = _decode_dev(tok)
    assert claims["chain"] == "fptshop"


def test_admin_in_different_chain_than_finance():
    # The two seed users used by the cross-tenant isolation tests must remain in
    # distinct chains, otherwise those tests would no longer exercise isolation.
    assert SEED_USERS["finance.lead"]["chain"] == "fptshop"
    assert SEED_USERS["admin.platform"]["chain"] == "long_chau"


def test_every_seed_user_has_a_chain():
    for name, u in SEED_USERS.items():
        assert u.get("chain"), f"seed user {name} missing chain"
