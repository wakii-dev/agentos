"""TD-2089 — the consent a PAT carries depends on how the PAT is used (B 2026-10-28).

* ``skill_owner_secret`` (a digital worker presents its OWNER's PAT, bound per usage)
  ⇒ ``mcp-owner-consent-v1`` — unchanged;
* ``runner_pat`` / ``approver_pat`` (AgentOS presents the PAT of the person who runs or
  approves a step, R-11) ⇒ ``mcp-personal-pat-consent-v1``, B's wording.

Both sides of the boundary: ``GET /mcp/credentials`` shows each server's consent
(``servers[].consent``) and ``POST /mcp/credentials`` accepts ONLY that version for that
server. Real PostgreSQL clone, real writers, the in-memory vault double.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api import _mcp_credentials_view as view
from services.api import app as app_mod
from services.api import routes_sessions
from services.tests import _mcp_credentials_support as sup

PERSON = "finance.lead"   # fptshop, mcp.credential.manage
PERSONAL = "mcp-personal-pat-consent-v1"
OWNER_V = "mcp-owner-consent-v1"
RUNNER_ONLY, MIXED_RUNNER = "lone", "tracker-write"
AUTO_V, AUTO_ONLY = "mcp-auto-comment-consent-v1", "auto-write"


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _add_server(cur, key: str, strategy: str, system: str | None) -> None:
    cur.execute(
        "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
        " token_strategy, delegation_level, timeout_s, credential_headers, credential_system) "
        "VALUES (%s, %s, %s, %s, 'http://tracker.svc.cluster.local:8000', %s, 'L0', 30, "
        " %s::jsonb, %s)",
        (f"mcps_{key}", sup.TENANT, key, key.title(), strategy,
         json.dumps({sup.HEADER: "secret"}), system))


@pytest.fixture
def env(monkeypatch, pg_store, pg_conn):
    """``tracker`` (skill_owner_secret) shares system ``tracker`` with ``tracker-write``
    (runner_pat) — a mixed system; ``lone`` is reached by runner_pat only."""
    from services.tests.conftest import TestSessionVault

    sup.seed(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_system = 'tracker' "
                    "WHERE tenant_id = %s AND server_key = %s", (sup.TENANT, sup.SERVER))
        _add_server(cur, MIXED_RUNNER, "runner_pat", "tracker")
        _add_server(cur, RUNNER_ONLY, "runner_pat", None)
        _add_server(cur, AUTO_ONLY, "item_actor_pat", None)
    pg_conn.commit()
    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", TestSessionVault())
    return TestClient(app_mod.app, raise_server_exceptions=False), pg_conn


def _register(client, server: str, version: str | None):
    return client.post("/mcp/credentials", headers=_hdr(PERSON), json={
        "server_key": server, "secret": sup.PAT, "label": "", "consent_text_version": version,
        "expires_at": sup.future(30).isoformat()})


def test_the_personal_text_is_the_b_approved_wording():
    assert view.PERSONAL_CONSENT_TEXT_VERSION == PERSONAL
    assert view.PERSONAL_CONSENT_TEXT == (
        "Tôi cho phép AgentOS dùng mã truy cập cá nhân này để gọi hệ thống {server} thay mặt "
        "tôi, chỉ khi tôi chạy hoặc duyệt một bước quy trình. AgentOS chỉ làm được những gì "
        "chính tôi được phép làm trên {server}, và không dùng mã này cho người khác. Tôi có "
        "thể thu hồi bất cứ lúc nào; mọi lượt dùng đều được ghi nhật ký.")
    assert view.CONSENT_TEXT_VERSION == OWNER_V  # skill_owner_secret keeps its text


def test_each_server_shows_the_consent_of_its_credential_kind(env):
    client, _ = env
    body = client.get("/mcp/credentials", headers=_hdr(PERSON)).json()
    by = {s["server_key"]: s["consent"] for s in body["servers"]}
    assert sorted(by) == [AUTO_ONLY, RUNNER_ONLY, sup.SERVER]  # one entry per system (R-12)
    assert by[AUTO_ONLY]["version"] == PERSONAL             # the required text is unchanged
    autos = {s["server_key"]: s["auto_consent"] for s in body["servers"]}
    assert autos[AUTO_ONLY]["version"] == AUTO_V            # item_actor_pat ⇒ opt-in (R-3)
    assert autos[RUNNER_ONLY] is None and autos[sup.SERVER] is None
    assert by[RUNNER_ONLY]["version"] == PERSONAL           # runner_pat only
    assert by[RUNNER_ONLY]["text"] == view.PERSONAL_CONSENT_TEXT
    assert by[sup.SERVER]["version"] == OWNER_V             # system reached by owner secret


def test_a_personal_pat_is_stored_with_the_personal_consent(env):
    client, _ = env
    resp = _register(client, RUNNER_ONLY, PERSONAL)
    assert resp.status_code == 201, resp.text
    assert resp.json()["consent_text_version"] == PERSONAL


def test_an_auto_comment_pat_registers_through_the_route(env):
    """Review ams-w1-03 P0: the Portal shows the auto-comment consent for an
    ``item_actor_pat`` server — POST must accept it (RED when ``secret_fields`` drops
    ``AUTO_COMMENT_CONSENT_TEXT_VERSION`` from its whitelist)."""
    client, _ = env
    resp = _register(client, AUTO_ONLY, AUTO_V)
    assert resp.status_code == 201, resp.text
    assert resp.json()["consent_text_version"] == AUTO_V


def test_the_auto_opt_in_is_optional(env):
    """R-3: not ticking the opt-in keeps today's behaviour — the required text alone is
    accepted for an ``item_actor_pat`` server (other flows on the system are unaffected)."""
    client, _ = env
    resp = _register(client, AUTO_ONLY, PERSONAL)
    assert resp.status_code == 201, resp.text
    assert resp.json()["consent_text_version"] == PERSONAL


@pytest.mark.parametrize(("server", "version"), [
    (RUNNER_ONLY, AUTO_V),         # the auto text for a runner-only server
    (RUNNER_ONLY, OWNER_V),        # the owner text for a personal PAT
    (sup.SERVER, PERSONAL),        # the personal text for an owner-secret system
    (MIXED_RUNNER, PERSONAL),      # same system as an owner-secret server ⇒ owner text
    (RUNNER_ONLY, "stale-v0"),
])
def test_a_consent_of_the_other_kind_is_refused(env, server, version):
    client, conn = env
    resp = _register(client, server, version)
    assert resp.status_code == 422, resp.text
    assert sup.PAT not in resp.text
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM mcp_credentials")
        assert cur.fetchone()["n"] == 0


def test_a_personal_pat_never_binds_to_a_worker_usage(cred_db_personal):
    """TD-2089 review P1: the personal text says "only when I run or approve a step" —
    a binding would let the digital worker present it on the owner's behalf. The writer
    refuses it (RED when the ``consent_scope`` check in ``bind_credential`` is removed);
    an owner-consent PAT of the same server still binds."""
    from services.runtime.tools import mcp_credentials as mc

    conn, vault = cred_db_personal
    ids = {}
    for version in (PERSONAL, OWNER_V):
        row = mc.register_credential(
            conn, vault, tenant_id=sup.TENANT, owner_sub=sup.OWNER, server_key=sup.SERVER,
            secret=sup.PAT, expires_at=sup.future(30), consent_text_version=version,
            actor=sup.OWNER)
        ids[version] = row["id"]
    bind = dict(tenant_id=sup.TENANT, workflow_id=sup.WORKFLOW, usage_id="s_search_a",
                server_key=sup.SERVER, actor=sup.OWNER)
    with pytest.raises(mc.CredentialRefused) as exc:
        mc.bind_credential(conn, vault, credential_id=ids[PERSONAL], **bind)
    assert exc.value.code == "consent_scope"
    conn.rollback()
    assert mc.bind_credential(conn, vault, credential_id=ids[OWNER_V], **bind)[
        "credential_id"] == ids[OWNER_V]
    wf = {"tenant_id": sup.TENANT, "owner": sup.OWNER}
    offered = {c["id"] for c in view.bind_candidates(conn, wf, {sup.SERVER: {}})}
    assert offered == {ids[OWNER_V]}            # the Portal never offers the personal one


@pytest.fixture
def cred_db_personal(pg_conn):
    from services.tests.conftest import TestSessionVault

    sup.seed(pg_conn)
    return pg_conn, TestSessionVault()
