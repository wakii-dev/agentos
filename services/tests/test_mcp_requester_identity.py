"""Run door: a password sign-in is refused before a run that reaches a company system.

``mcp_requester_identity.assert_requester_identity`` (chat ``dispatch.start_run`` and
``POST /runs``): a ``token_strategy="user"`` usage on a ``transport='aegis'`` server needs
a requester who signed in through a company IdP. Refused with ``CredentialNotReady``
(reason ``sso_required``) naming the system and the SSO buttons — before any run row.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.runtime.intent import dispatch
from services.runtime.tools import mcp_credential_gate as gate
from services.runtime.tools import mcp_policy
from services.runtime.tools.mcp_requester_identity import (
    REASON_SSO_REQUIRED, assert_requester_identity,
)

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    DEFINITION, REQUESTER, TENANT, WORKER, WORKFLOW, seed,
)

_LABELS = [{"alias": "frt-identity", "label": "FRT ID - FPTShop"},
           {"alias": "frt-identity-lc", "label": "FRT ID - Long Châu"}]


@pytest.fixture
def db(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_KEYCLOAK_IDP_ALIASES", json.dumps(_LABELS))
    with pg_store._conn() as conn:
        seed(conn, strategy="user")
        with conn.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET transport = 'aegis' WHERE tenant_id = %s",
                        (TENANT,))
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_store


def _gate(db, identity_provider):
    assert_requester_identity(db, tenant_id=TENANT, workflow_id=WORKFLOW,
                              definition=DEFINITION, identity_provider=identity_provider)


def test_password_sign_in_is_refused_naming_system_and_sso_buttons(db):
    with pytest.raises(gate.CredentialNotReady) as exc:
        _gate(db, None)
    assert [m["reason"] for m in exc.value.missing] == [REASON_SSO_REQUIRED]
    text = str(exc.value)
    assert "Tracker" in text and "tên đăng nhập và mật khẩu" in text
    assert "«FRT ID - FPTShop» hoặc «FRT ID - Long Châu»" in text


def test_sso_sign_in_passes(db):
    _gate(db, "frt-identity-lc")


def test_non_aegis_server_does_not_need_sso(db):
    with db._conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET transport = NULL WHERE tenant_id = %s", (TENANT,))
        conn.commit()
    _gate(db, None)


def test_owner_secret_strategy_does_not_need_sso(db):
    with db._conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET token_strategy = 'skill_owner_secret' "
                    "WHERE tenant_id = %s", (TENANT,))
        conn.commit()
    _gate(db, None)


class _Store:
    def __init__(self):
        self.created: list[dict] = []

    def create_run(self, **kw):
        self.created.append(kw)
        return "run_sso_gate"


def test_chat_run_refused_before_any_run_row(monkeypatch, db):
    """The chat door threads ``Principal.identity_provider`` into the gate."""
    monkeypatch.setattr(dispatch, "_assert_assigned", lambda *a, **k: {
        "id": WORKFLOW, "tenant_id": TENANT, "worker_id": WORKER,
        "definition_json": DEFINITION})
    store = _Store()
    principal = SimpleNamespace(username=REQUESTER, tenant_id=TENANT, identity_provider=None)
    with db._conn() as conn, pytest.raises(gate.CredentialNotReady) as exc:
        asyncio.run(dispatch.start_run(
            SimpleNamespace(params={}, plan_hash="h1"), principal=principal, store=store,
            client=object(), workflow_id=WORKFLOW, worker_id=WORKER, conn=conn))
    assert store.created == []
    assert exc.value.missing[0]["reason"] == REASON_SSO_REQUIRED
