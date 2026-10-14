"""Route tests for the API fetch source (spec docs/specs/teams-new-api-fetch-source.html).

Covers the two HTTP surfaces (mirroring services/tests/test_routes_intake.py fixtures):
  * PATCH /v1/teams/{sid}/agents/{aid}/operations/{op}/fetch-source — persists the
    non-secret api request/auth CONFIG on the op (folded into the source PATCH).
  * POST  /v1/teams/{sid}/agents/{aid}/operations/{op}/fetch-secret — stores the secret
    in the vault, returns a secret_ref, NEVER echoes the secret; the persisted spec's op
    auth carries the secret_ref (not the raw secret).

The env fixture sets LLM_MOCK=1, AGENTOPS_DEV_AUTH=1, and AGENTOPS_VAULT_KEY to a valid
Fernet key so the (test) SessionVault constructs. The agent_spec carrying a source=api
fetch op is seeded directly into the session store (find_agent_spec reads agent_specs),
which is far lighter than driving the whole team-build flow.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

try:
    from cryptography.fernet import Fernet
    _FERNET_KEY = Fernet.generate_key().decode()
except ImportError:  # pragma: no cover — cryptography is a hard dep in CI
    _FERNET_KEY = ""


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    # A valid Fernet key so SessionVault (Fernet at rest) constructs in fetch-secret.
    monkeypatch.setenv("AGENTOPS_VAULT_KEY", _FERNET_KEY)
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()

    import services.api.app as app_mod

    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# The agent_id MUST be a schema-valid slug (^[a-z][a-z0-9_]*$) so the spec validator in
# prepare_spec_edit accepts the round-tripped spec.
AGENT_ID = "src_api_erp"
OP_ID = "op_fetch_src_api_erp"


def _api_fetch_spec(*, source="api", auth=None) -> dict:
    """A schema-valid fetch agent_spec with one source=api fetch op (the shape
    build_api_agent emits)."""
    params: dict = {"source": source}
    if source == "api":
        params.update({"url": "", "method": "GET"})
    if auth is not None:
        params["auth"] = auth
    return {
        "agent_id": AGENT_ID, "name": "An API", "archetype": "fetch",
        "mission": "Gọi API ERP để lấy dữ liệu.",
        "inputs": [], "outputs": [{"name": f"{AGENT_ID}_data", "type": "table"}],
        "operations": [{"id": OP_ID, "kind": "fetch", "params": params}],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "version": 1,
    }


def _new_session(client: TestClient, headers: dict) -> str:
    resp = client.post(
        "/v1/teams/from-requirement",
        data={"description": "Đối soát API ERP.", "name": "Đội API test"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


def _seed_agent_spec(session_id: str, spec: dict) -> None:
    """Seed agent_specs directly into the session blob (find_agent_spec reads it)."""
    from services.api._teams_session import get_store

    get_store().update(session_id, agent_specs=[spec])


def _seeded_session(client: TestClient, headers: dict, **spec_kwargs) -> str:
    session_id = _new_session(client, headers)
    _seed_agent_spec(session_id, _api_fetch_spec(**spec_kwargs))
    return session_id


def _persisted_op(session_id: str) -> dict:
    from services.api._teams_session import get_store

    spec = get_store().get(session_id)["agent_specs"][0]
    return next(o for o in spec["operations"] if o["id"] == OP_ID)


# ── PATCH …/fetch-source with api config ──────────────────────────────────────


class TestFetchSourceConfig:
    def test_patch_persists_api_config_on_op(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "api", "config": {
                "url": "https://api.frankfurter.app/latest",
                "method": "GET",
                "record_path": "rates",
                "response_format": "json",
                "auth": {"type": "bearer"},
            }},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        # The config round-trips onto the persisted op params.
        params = _persisted_op(session_id)["params"]
        assert params["source"] == "api"
        assert params["url"] == "https://api.frankfurter.app/latest"
        assert params["method"] == "GET"
        assert params["record_path"] == "rates"
        assert params["auth"]["type"] == "bearer"

    def test_patch_switch_to_upload_drops_api_fields(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "upload"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        params = _persisted_op(session_id)["params"]
        assert params["source"] == "upload"
        assert "url" not in params  # canonical upload drops api/recording fields

    def test_patch_invalid_source_422(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "totally_invalid"},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text

    def test_patch_unknown_op_404(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/op_nope/fetch-source",
            json={"source": "api", "config": {"url": "https://api.test"}},
            headers=auth_headers,
        )
        # Canonical migration: an unknown OP inside an EXISTING spec is a
        # workflow-contract problem (422), not 404 — 404 SPEC_NOT_FOUND is reserved
        # for an unknown agent/spec (see TestFetchSecret::test_unknown_agent_404).
        # The offending op id rides along in location.operation_id for the FE.
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        assert body["location"]["operation_id"] == "op_nope"

    def test_patch_no_auth_401(self, client):
        resp = client.patch(
            f"/v1/teams/whatever/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "api"},
        )
        assert resp.status_code in (401, 403), resp.text


# ── POST …/fetch-secret — vault store, never echoes the secret ────────────────


class TestFetchSecret:
    def test_post_returns_secret_ref_never_echoes_secret(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers, auth={"type": "bearer"})
        resp = client.post(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "S3CRET"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # A secret_ref (vault key) is returned …
        assert data["secret_ref"].startswith("api_cred:fptshop:")
        assert data["secret_ref"].endswith(":token")
        # … and the raw secret is NEVER in the response body.
        assert "S3CRET" not in resp.text

    def test_persisted_spec_carries_secret_ref_not_raw_secret(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers, auth={"type": "bearer"})
        resp = client.post(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "S3CRET"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        secret_ref = resp.json()["data"]["secret_ref"]
        # The op's auth carries the secret_ref; the raw secret is NOWHERE in the spec.
        op = _persisted_op(session_id)
        assert op["params"]["auth"]["secret_ref"] == secret_ref
        assert op["params"]["auth"]["type"] == "bearer"  # deep-merge kept the prior type

        from services.api._teams_session import get_store
        import json as _json

        blob = _json.dumps(get_store().get(session_id))
        assert "S3CRET" not in blob, "raw secret leaked into the persisted session blob"

    def test_secret_ref_targets_the_op_vault_key(self, client, auth_headers):
        # The returned secret_ref is the deterministic vault key for THIS (tenant, op,
        # kind) — i.e. the exact key the runtime auth-injection path
        # (_build_auth → load_api_secret) reads from. (The in-memory test vault is
        # per-instance so we assert the key convention, not a cross-instance read.)
        session_id = _seeded_session(client, auth_headers, auth={"type": "bearer"})
        resp = client.post(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "VAULTED"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        from services.runtime.api_credentials import api_secret_key

        expected = api_secret_key("fptshop", f"{AGENT_ID}.{OP_ID}", "token")
        assert resp.json()["data"]["secret_ref"] == expected

    def test_empty_secret_rejected_422(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers, auth={"type": "bearer"})
        resp = client.post(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "   "},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text

    def test_unknown_kind_rejected_422(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers, auth={"type": "bearer"})
        resp = client.post(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "not_a_kind", "secret": "x"},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text

    def test_secret_on_non_api_op_rejected_422(self, client, auth_headers):
        # The op must be source=api — an upload op cannot carry an api credential.
        session_id = _seeded_session(client, auth_headers, source="upload")
        resp = client.post(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "x"},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text

    def test_unknown_agent_404(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers, auth={"type": "bearer"})
        resp = client.post(
            f"/v1/teams/{session_id}/agents/no_such_agent/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "x"},
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text

    def test_no_auth_401(self, client):
        resp = client.post(
            f"/v1/teams/whatever/agents/{AGENT_ID}/operations/{OP_ID}/fetch-secret",
            json={"kind": "token", "secret": "x"},
        )
        assert resp.status_code in (401, 403), resp.text


# ── GET …/fetch/live-capabilities — the FE dropdown registry ──────────────────


class TestLiveCapabilitiesEndpoint:
    def test_lists_capabilities_with_public_shape(self, client, auth_headers):
        resp = client.get("/v1/teams/fetch/live-capabilities", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        caps = resp.json()["data"]["capabilities"]
        assert isinstance(caps, list) and caps
        ids = {c["id"] for c in caps}
        assert "fetch_competitor_prices" in ids  # the clean registered capability
        price = next(c for c in caps if c["id"] == "fetch_competitor_prices")
        assert set(price) == {
            "id", "access_method", "label", "description",
            "params", "needs_session", "session_role",
        }
        assert price["needs_session"] is False
        # internal resolution wiring must NOT leak to the FE
        assert "generic_resolvable" not in price
        assert "dedicated_resolver" not in price
        # tax capabilities are present + flagged needs_session
        cqt = next((c for c in caps if c["id"] == "fetch_cqt_sources"), None)
        assert cqt is not None and cqt["needs_session"] is True

    def test_requires_auth(self, client):
        resp = client.get("/v1/teams/fetch/live-capabilities")
        assert resp.status_code in (401, 403), resp.text


class TestReportFormatsEndpoint:
    def test_lists_registry_derived_public_shape(self, client, auth_headers):
        resp = client.get("/v1/teams/report/formats", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        formats = resp.json()["data"]["formats"]
        assert {item["id"] for item in formats} >= {"text", "pdf", "md", "txt", "xlsx", "docx", "csv", "attachment"}
        assert all(set(item) == {
            "id", "label_vi", "label_en", "channels", "extensions",
            "passthrough", "extension_locked",
        } for item in formats)
        attachment = next(item for item in formats if item["id"] == "attachment")
        assert attachment["channels"] == ["download"]
        assert attachment["extensions"] == []
        assert attachment["passthrough"] is True
        assert attachment["extension_locked"] is True

    def test_requires_auth(self, client):
        resp = client.get("/v1/teams/report/formats")
        assert resp.status_code in (401, 403), resp.text


# ── PATCH …/fetch-source — opened to live / upload config (api unchanged) ─────


class TestFetchSourceOpenedConfig:
    def test_switch_to_live_with_capability_config_persists(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)  # seeded api op
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "live", "config": {
                "access_method": "fetch_competitor_prices",
                "params": {"targets": [{"sku": "S1", "url": "https://tiki.vn/s1"}]},
            }},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        params = _persisted_op(session_id)["params"]
        assert params["source"] == "live"
        assert params["access_method"] == "fetch_competitor_prices"
        assert params["params"]["targets"][0]["sku"] == "S1"
        assert "url" not in params  # api keys cleared on the source switch

    def test_switch_to_live_bad_capability_422(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "live", "config": {"access_method": "no_such_cap"}},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert resp.json()["code"] == "VALIDATION_ERROR", resp.text

    def test_switch_to_upload_with_name_config_persists(self, client, auth_headers):
        session_id = _seeded_session(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{AGENT_ID}/operations/{OP_ID}/fetch-source",
            json={"source": "upload", "config": {"name": "cqt", "expected": ["a", "b"]}},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        params = _persisted_op(session_id)["params"]
        assert params["source"] == "upload"
        assert params["name"] == "cqt"
        assert params["expected"] == ["a", "b"]
        assert "url" not in params
