"""T-9 (spec llm-guardrails R-2/R-10): /guard admin API — policy + decision audit.

PG lane (the kind-cluster Postgres via ``tmp/pgtest.sh``), TestClient like the
other route tests. Covers:

  * deny-by-default + ``guard.admin`` ≠ ``kb.admin`` (403 for a kb.read user AND
    for a kb.admin-but-not-platform.admin user);
  * tenant isolation of the event audit (a guard admin only sees their own tenant);
  * per-field 422 validation of a policy edit (unknown category / bad action);
  * a policy PATCH bumps the version and GET reflects it immediately (sot_cache
    invalidation), plus optimistic-concurrency 409 + keyset paging + stats.

A module-autouse fixture clears ``guard_event`` + tenant ``guard_policy`` overrides
before each test so counts are deterministic on the shared per-worker DB (the
platform-default policy row, ``tenant_id IS NULL``, is left intact).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime import rbac_permissions_store as rbac_store

#: platform.admin ⇒ guard.admin by default; seeded in the long_chau tenant.
ADMIN = "admin.platform"
#: finance.lead = authoring group ⇒ kb.admin but NOT platform.admin; tenant fptshop.
KB_ADMIN = "finance.lead"
#: finance.approver = kb.read only; tenant fptshop.
READER = "finance.approver"
ADMIN_TENANT = "long_chau"
OTHER_TENANT = "fptshop"

GUARD_PATHS = ("/guard/policy", "/guard/events", "/guard/stats")


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture(autouse=True)
def _clean_guard_tables():
    """Deterministic start: drop guard events + tenant policy overrides (keep the
    platform default) + bust the policy cache. Runs on the shared per-worker DB."""
    def _wipe() -> None:
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM guard_event")
                cur.execute("DELETE FROM guard_policy WHERE tenant_id IS NOT NULL")
            conn.commit()
        try:
            from services.runtime import sot_cache
            sot_cache.invalidate("guard_policy")
        except Exception:  # noqa: BLE001 — cache best-effort
            pass

    _wipe()
    yield
    _wipe()


def _seed_event(tenant_id: str, *, direction: str = "input", category: str = "politics",
                action: str = "block", source: str = "model", turn_id: str = "t",
                text: str = "«NAME_0» hoi chuyen gi do") -> None:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO guard_event (tenant_id, surface, direction, category, "
                "action, source, text_redacted, model, latency_ms, turn_id, policy_version) "
                "VALUES (%s,'kb',%s,%s,%s,%s,%s,'gemma4:e4b',120,%s,1)",
                (tenant_id, direction, category, action, source, text, turn_id),
            )
        conn.commit()


def _full_categories(known: list[str]) -> dict:
    return {name: {"action": "block", "describe": "x"} for name in known}


# ── deny-by-default + guard.admin ≠ kb.admin ─────────────────────────────────
@pytest.mark.parametrize("path", GUARD_PATHS)
def test_requires_a_token(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", GUARD_PATHS)
def test_reader_is_forbidden(client, path):
    assert client.get(path, headers=_hdr(READER)).status_code == 403


@pytest.mark.parametrize("path", GUARD_PATHS)
def test_kb_admin_is_not_guard_admin(client, path):
    """kb.admin (authoring) does NOT imply guard.admin — content-safety governance
    is platform.admin-class, a distinct permission."""
    assert client.get(path, headers=_hdr(KB_ADMIN)).status_code == 403


def test_reader_cannot_patch_policy(client):
    body = {"base_version": 0, "categories": {"politics": {"action": "block", "describe": "x"}}}
    assert client.patch("/guard/policy", headers=_hdr(READER), json=body).status_code == 403


def test_admin_can_read_policy(client):
    r = client.get("/guard/policy", headers=_hdr(ADMIN))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "default"
    assert set(body["known_categories"]) and body["surface"] == "*"


# ── tenant isolation ─────────────────────────────────────────────────────────
def test_events_are_tenant_scoped(client):
    _seed_event(ADMIN_TENANT, turn_id="lc-1")
    _seed_event(ADMIN_TENANT, turn_id="lc-2")
    _seed_event(OTHER_TENANT, turn_id="fs-1")

    # admin.platform (long_chau) sees ONLY long_chau events.
    r = client.get("/guard/events", headers=_hdr(ADMIN))
    assert r.status_code == 200, r.text
    assert {e["turn_id"] for e in r.json()["events"]} == {"lc-1", "lc-2"}

    # Grant guard.admin to finance.tax_lead (matrix override, admin-floor kept) so a
    # fptshop admin can read — proving the scope follows the tenant, not the role.
    rbac_store.set_roles("guard.admin", ["platform.admin", "finance.tax_lead"],
                         updated_by="admin.platform")
    r2 = client.get("/guard/events", headers=_hdr(KB_ADMIN))
    assert r2.status_code == 200, r2.text
    assert {e["turn_id"] for e in r2.json()["events"]} == {"fs-1"}


def test_stats_are_tenant_scoped_and_bucketed(client):
    _seed_event(ADMIN_TENANT, direction="input", category="politics", action="block", turn_id="s1")
    _seed_event(ADMIN_TENANT, direction="input", category="politics", action="block", turn_id="s2")
    _seed_event(ADMIN_TENANT, direction="output", category="sexual", action="block", turn_id="s3")
    _seed_event(OTHER_TENANT, direction="input", category="politics", action="block", turn_id="x1")

    r = client.get("/guard/stats", headers=_hdr(ADMIN), params={"days": 7})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] == 3  # the long_chau rows only (fptshop excluded)
    bucket = next(b for b in data["by"]
                  if b["category"] == "politics" and b["direction"] == "input"
                  and b["action"] == "block")
    assert bucket["count"] == 2


# ── events: redacted-only, filters, keyset paging ────────────────────────────
def test_events_expose_only_redacted_text(client):
    _seed_event(ADMIN_TENANT, turn_id="r0", text="«NAME_0» xin chao")
    ev = client.get("/guard/events", headers=_hdr(ADMIN)).json()["events"][0]
    assert ev["text_redacted"] == "«NAME_0» xin chao"
    assert "text" not in ev  # only the redacted copy is ever returned


def test_events_filter_and_keyset_paging(client):
    for i in range(3):
        _seed_event(ADMIN_TENANT, direction="input", category="politics", turn_id=f"p{i}")
    _seed_event(ADMIN_TENANT, direction="output", category="sexual", turn_id="o0")

    out = client.get("/guard/events", headers=_hdr(ADMIN), params={"direction": "output"})
    assert {e["turn_id"] for e in out.json()["events"]} == {"o0"}

    first = client.get("/guard/events", headers=_hdr(ADMIN), params={"limit": 2}).json()
    assert len(first["events"]) == 2 and first["next_cursor"]
    second = client.get("/guard/events", headers=_hdr(ADMIN),
                        params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert len(second["events"]) == 2 and second["next_cursor"] is None
    assert {e["id"] for e in first["events"]}.isdisjoint({e["id"] for e in second["events"]})


def test_events_invalid_filter_is_422_per_field(client):
    r = client.get("/guard/events", headers=_hdr(ADMIN), params={"direction": "sideways"})
    assert r.status_code == 422
    assert "direction" in r.json()["detail"]["fields"]


# ── policy validation (422 per field) ────────────────────────────────────────
def test_patch_unknown_category_is_422(client):
    body = {"surface": "*", "base_version": 0,
            "categories": {"not_a_group": {"action": "block", "describe": "x"}}}
    r = client.patch("/guard/policy", headers=_hdr(ADMIN), json=body)
    assert r.status_code == 422, r.text
    assert "categories.not_a_group" in r.json()["detail"]["fields"]


def test_patch_bad_action_is_422(client):
    body = {"surface": "*", "base_version": 0,
            "categories": {"politics": {"action": "nuke", "describe": "x"}}}
    r = client.patch("/guard/policy", headers=_hdr(ADMIN), json=body)
    assert r.status_code == 422, r.text
    assert "categories.politics.action" in r.json()["detail"]["fields"]


def test_patch_over_long_describe_is_422(client):
    known = client.get("/guard/policy", headers=_hdr(ADMIN)).json()["known_categories"]
    cats = _full_categories(known)
    cats["politics"] = {"action": "block", "describe": "x" * 5000}
    body = {"surface": "*", "base_version": 0, "categories": cats}
    r = client.patch("/guard/policy", headers=_hdr(ADMIN), json=body)
    assert r.status_code == 422, r.text
    assert "categories.politics.describe" in r.json()["detail"]["fields"]


# ── policy edit: version bump + immediate GET + optimistic 409 ───────────────
def test_patch_bumps_version_and_get_reflects_immediately(client):
    before = client.get("/guard/policy", headers=_hdr(ADMIN)).json()
    assert before["source"] == "default"
    known = before["known_categories"]
    cats = _full_categories(known)
    cats["politics"] = {"action": "allow", "describe": "cho phep hoi chinh tri noi bo"}
    body = {"surface": "*", "base_version": 0, "categories": cats,
            "allow_examples": ["ngay nghi le ton giao"], "fail_closed": True,
            "support_contact": "AIX"}

    first = client.patch("/guard/policy", headers=_hdr(ADMIN), json=body)
    assert first.status_code == 200, first.text
    assert first.json()["source"] == "tenant"
    assert first.json()["version"] == 1
    assert first.json()["categories"]["politics"]["action"] == "allow"

    # sot_cache invalidation: the very next GET sees the new override, no TTL wait.
    reread = client.get("/guard/policy", headers=_hdr(ADMIN)).json()
    assert reread["source"] == "tenant" and reread["version"] == 1
    assert reread["categories"]["politics"]["action"] == "allow"
    assert reread["allow_examples"] == ["ngay nghi le ton giao"]

    # A second edit (base_version=1) bumps to 2.
    cats["politics"] = {"action": "block", "describe": "chan chinh tri"}
    second = client.patch("/guard/policy", headers=_hdr(ADMIN),
                         json={**body, "base_version": 1, "categories": cats})
    assert second.status_code == 200, second.text
    assert second.json()["version"] == 2
    assert second.json()["categories"]["politics"]["action"] == "block"


def test_patch_stale_base_version_is_409(client):
    known = client.get("/guard/policy", headers=_hdr(ADMIN)).json()["known_categories"]
    body = {"surface": "*", "base_version": 0, "categories": _full_categories(known)}
    assert client.patch("/guard/policy", headers=_hdr(ADMIN), json=body).status_code == 200
    # The override is now v1; a repeat with the stale base_version=0 must 409.
    r = client.patch("/guard/policy", headers=_hdr(ADMIN), json=body)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["current_version"] == 1
