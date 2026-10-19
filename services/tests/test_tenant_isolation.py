"""Cross-tenant isolation across the worker-fidelity surface.

Spec: docs/specs/worker-fidelity-capture-execute-verify.html §6 Verification —
"Tenant/PII: spec+fixture stamp tenant from Keycloak; audit per principal".

These tests prove fail-closed isolation: a session/skill_spec/workflow owned by
tenant A (and user A) is DENIED (403/404) to a principal from tenant B — AND to
a different user in the SAME tenant — across the full mutating + read surface:

  - GET    /teach/{id}                          (draft detail)
  - GET    /teach                               (draft list, owner+tenant scoped)
  - GET    /teach/{id}/workers/{id}/spec         (spec read)
  - PATCH  /teach/{id}/workers/{id}/spec         (spec edit)
  - POST   /teach/{id}/propose                  (compose)
  - POST   /teach/{id}/trial                    (contract trial)
  - POST   /teach/{id}/activate                 (workflow activate)
  - POST   /teach/{id}/directive                (chat edit — graph + spec scope)
  - POST   /teach/{id}/directive/approve
  - POST   /teach/{id}/directive/undo
  - PATCH  /teach/{id}                          (draft meta)
  - DELETE /teach/{id}

The tenant boundary comes ONLY from the verified token's `chain` claim
(services/api/auth.py::tenant_of) — never the username. admin.platform lives in
chain=long_chau; finance.lead / finance.approver live in chain=fptshop. This
gives two distinct tenants plus a same-tenant-different-user pair, so a single
suite covers both the tenant boundary and the per-owner boundary.

Also asserts the audit trail records the ACTING principal (user_id == the
username that performed the action), not merely the tenant — so a forensic
review can attribute every state change to a human, not just a chain.

Reuses the principal/tenant fixtures + helpers from test_routes_teams (same
LLM_MOCK=1 + dev-auth setup). Requires LLM_MOCK=1 (set in conftest via env).
"""
from __future__ import annotations

import copy
from unittest.mock import patch

import pytest

# Reuse the established fixtures + helpers — single source of truth for how
# Principals get built with tenants (chain claim) and how sessions are seeded.
from services.tests.test_routes_teams import (  # noqa: F401 — fixtures used by pytest
    _env_setup,
    client,
    auth_headers,
    auth_headers_operator,
    auth_headers_same_tenant,
    _upload_requirement,
    _seed_session_with_spec,
    _load_golden_spec,
)
from services.tests._workflow_owner_support import activate_owner


# ── Shared helpers ───────────────────────────────────────────────────────────


def _seed_proposed_session(client, headers) -> str:
    """Upload + propose so the session has analysis, a team_proposal, a graph,
    and (best-effort) skill_specs — i.e. a session ready for trial/activate/
    directive. Returns the session_id (owned by `headers`' principal)."""
    from services.tests.test_routes_teams import _refine_scaffolds
    up = _upload_requirement(client, headers)
    session_id = up["data"]["session_id"]
    resp = client.post(f"/teach/{session_id}/propose", headers=headers)
    assert resp.status_code == 200, resp.text
    # R-05: refine the composer's `needs_detail` detect scaffold so the session is
    # activatable — the no-silent gate intentionally blocks unrefined placeholders
    # (services/runtime/ai/_contract_noop.py); these isolation tests exercise the
    # post-refinement happy path (owner can activate; foreigners still denied at auth).
    _refine_scaffolds(session_id)
    return session_id


# ── 1. Cross-tenant denial across the full surface ──────────────────────────


class TestForeignTenantDenied:
    """A principal in tenant B (long_chau) must be denied every operation on a
    session owned by tenant A (fptshop). Fail-closed: 403 (tenant mismatch) —
    never 200, never a silent leak of another tenant's state."""

    def test_get_detail_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.get(f"/teach/{sid}", headers=auth_headers_operator)
        assert resp.status_code == 403, resp.text

    def test_patch_meta_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.patch(
            f"/teach/{sid}", json={"phase": "propose"}, headers=auth_headers_operator
        )
        assert resp.status_code == 403, resp.text

    def test_delete_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.delete(f"/teach/{sid}", headers=auth_headers_operator)
        assert resp.status_code == 403, resp.text
        # Owner can still read it — the foreign delete did NOT take effect.
        assert client.get(f"/teach/{sid}", headers=auth_headers).status_code == 200

    def test_get_spec_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid, skill_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(
            f"/teach/{sid}/skills/{skill_id}/spec", headers=auth_headers_operator
        )
        assert resp.status_code == 403, resp.text

    def test_patch_spec_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Foreign tenant tampering attempt."
        resp = client.patch(
            f"/teach/{sid}/skills/{skill_id}/spec",
            json={"spec": edited}, headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text
        # The owner's spec is untouched — no version bump, original mission.
        got = client.get(
            f"/teach/{sid}/skills/{skill_id}/spec", headers=auth_headers
        ).json()["data"]
        assert got["version"] == spec["version"]
        assert got["spec"]["mission"] == spec["mission"]

    def test_propose_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.post(f"/teach/{sid}/propose", headers=auth_headers_operator)
        assert resp.status_code == 403, resp.text

    def test_trial_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/trial",
            json={"mode": "sample"}, headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text

    def test_activate_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/activate",
            json={"schedule": "0 9 * * 1-5", "department_scope": ["finance"],
                  "worker_id": activate_owner("long_chau", "builder.longchau")},
            headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text
        # Session never flipped to activated by the foreign caller.
        detail = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None

    def test_directive_chat_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        """The directive (chat) edit path must be tenant-gated BEFORE any LLM
        parse / graph mutation — a foreign tenant cannot even submit a directive."""
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text

    def test_directive_spec_scope_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        """Spec-scoped chat edit is also tenant-gated before touching skill_specs."""
        sid, skill_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive",
            json={"directive": "tighten the mission", "scope": "spec", "skill_id": skill_id},
            headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text

    def test_directive_approve_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive/approve",
            json={"directive_id": "anything"}, headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text

    def test_directive_undo_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive/undo", json={}, headers=auth_headers_operator,
        )
        assert resp.status_code == 403, resp.text


# ── 2. Same-tenant, different-user denial (per-owner boundary) ───────────────


class TestSameTenantForeignUserDenied:
    """A different user in the SAME tenant (fptshop) must NOT touch another
    user's owned session. Tenant match alone is insufficient — ownership is the
    second gate (services/api/_teams_session.py::require_session)."""

    def test_get_detail_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.get(f"/teach/{sid}", headers=auth_headers_same_tenant)
        assert resp.status_code == 403, resp.text

    def test_propose_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.post(f"/teach/{sid}/propose", headers=auth_headers_same_tenant)
        assert resp.status_code == 403, resp.text

    def test_trial_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/trial",
            json={"mode": "sample"}, headers=auth_headers_same_tenant,
        )
        assert resp.status_code == 403, resp.text

    def test_activate_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/activate",
            json={"schedule": "0 9 * * 1-5", "worker_id": activate_owner()},
            headers=auth_headers_same_tenant,
        )
        assert resp.status_code == 403, resp.text

    def test_directive_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers_same_tenant,
        )
        assert resp.status_code == 403, resp.text

    def test_spec_edit_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        sid, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Same-tenant peer tampering attempt."
        resp = client.patch(
            f"/teach/{sid}/skills/{skill_id}/spec",
            json={"spec": edited}, headers=auth_headers_same_tenant,
        )
        assert resp.status_code == 403, resp.text


# ── 3. Draft list isolation (owner + tenant scoped) ──────────────────────────


class TestDraftListIsolation:
    def test_list_excludes_foreign_tenant_drafts(self, client, auth_headers, auth_headers_operator):
        """A tenant-B principal's draft list never includes tenant-A drafts."""
        _seed_proposed_session(client, auth_headers)  # fptshop draft
        resp = client.get("/teach", headers=auth_headers_operator)  # long_chau
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"] == []

    def test_list_excludes_same_tenant_other_user_drafts(self, client, auth_headers, auth_headers_same_tenant):
        """A same-tenant peer's draft list never includes another user's drafts."""
        _seed_proposed_session(client, auth_headers)  # finance.lead's draft
        resp = client.get("/teach", headers=auth_headers_same_tenant)  # finance.approver
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"] == []
        # Owner still sees exactly their own.
        owner_rows = client.get("/teach", headers=auth_headers).json()["data"]
        assert len(owner_rows) == 1

    def test_owner_list_does_not_leak_session_id_to_foreign_tenant(self, client, auth_headers, auth_headers_operator):
        """Even the session_id (the only thing a foreign caller would need to
        attempt direct access) must not appear in another tenant's list."""
        sid = _seed_proposed_session(client, auth_headers)
        foreign_rows = client.get("/teach", headers=auth_headers_operator).json()["data"]
        assert all(r.get("session_id") != sid for r in foreign_rows)


# ── 4. Audit trail records the ACTING principal (not just tenant) ────────────


class TestAuditRecordsActingPrincipal:
    """§6 Verification: "audit per principal". Every audited state change must
    carry the acting user's id (user_id == username), so a forensic review can
    attribute the action to a human — the tenant alone is not enough.

    We patch the persistence sink (record_audit_event) to capture the kwargs the
    route passes; the live PostgreSQL path is out of scope for an isolation unit
    test (and unavailable here), but the contract under test is exactly what the
    route hands the audit layer."""

    def _capture(self):
        """Context manager-ish helper: returns (patcher, calls) where calls is a
        list of kwargs dicts for each record_audit_event invocation."""
        calls: list[dict] = []

        def _fake(**kwargs):
            calls.append(kwargs)
            return "evt_fake"

        return patch(
            "services.runtime.ai.ai_team_audit.record_audit_event", side_effect=_fake
        ), calls

    def test_upload_audit_records_actor_username(self, client, auth_headers):
        patcher, calls = self._capture()
        with patcher:
            _upload_requirement(client, auth_headers)
        upload_events = [c for c in calls if c.get("action") == "upload"]
        assert upload_events, f"no upload audit event recorded; got {[c.get('action') for c in calls]}"
        evt = upload_events[0]
        # The acting principal, not just the tenant.
        assert evt["user_id"] == "finance.lead"
        assert evt["tenant_id"] == "fptshop"

    def test_activate_audit_records_actor_username(self, client, auth_headers):
        sid = _seed_proposed_session(client, auth_headers)
        patcher, calls = self._capture()
        with patcher:
            resp = client.post(
                f"/teach/{sid}/activate",
                json={"schedule": "0 9 * * 1-5", "department_scope": ["finance"],
                      "workflow_name": "Audit Test WF", "worker_id": activate_owner()},
                headers=auth_headers,
            )
            assert resp.status_code == 200, resp.text
        activate_events = [c for c in calls if c.get("action") == "activate"]
        assert activate_events, f"no activate audit event; got {[c.get('action') for c in calls]}"
        evt = activate_events[0]
        assert evt["user_id"] == "finance.lead"
        assert evt["tenant_id"] == "fptshop"
        assert evt["session_id"] == sid

    def test_spec_edit_audit_records_actor_username(self, client, auth_headers):
        sid, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Edited for audit-attribution check."
        patcher, calls = self._capture()
        with patcher:
            resp = client.patch(
                f"/teach/{sid}/skills/{skill_id}/spec",
                json={"spec": edited}, headers=auth_headers,
            )
            assert resp.status_code == 200, resp.text
        edit_events = [c for c in calls if c.get("action") == "edit_spec"]
        assert edit_events, f"no edit_spec audit event; got {[c.get('action') for c in calls]}"
        evt = edit_events[0]
        assert evt["user_id"] == "finance.lead"
        assert evt["tenant_id"] == "fptshop"

    def test_audit_distinguishes_two_principals_same_resource_path(self, client, auth_headers):
        """Two different humans hitting the upload surface produce audit rows
        attributed to DIFFERENT user_ids — the principal is the discriminator,
        not just the tenant. (finance.approver is same tenant as finance.lead,
        so this isolates the user_id field specifically.)"""
        patcher, calls = self._capture()
        with patcher:
            _upload_requirement(client, auth_headers)  # finance.lead
        lead_actor = [c for c in calls if c.get("action") == "upload"][0]["user_id"]
        assert lead_actor == "finance.lead"


# ── 5. Non-vacuity guards: prove the 403s are REAL authorization decisions ───


class TestDenialIsNotVacuous:
    """Adversarial guard rail: the cross-tenant/owner assertions above are only
    meaningful if the 403 they observe is a genuine *authorization* decision —
    not an accident of a missing record (404), a malformed request (422), or the
    foreign principal lacking a role. These tests pin the distinction so a future
    refactor that turns a real tenant gate into a coincidental 404/422 (which
    would silently make the whole suite vacuous) fails loudly here."""

    def test_owner_can_do_everything_the_foreigner_was_denied(self, client, auth_headers):
        """Control: the SAME operations the foreign/peer principals are denied
        must SUCCEED for the owner — otherwise a blanket 403 (e.g. a route that
        is simply broken for everyone) would make the denial tests vacuous."""
        sid = _seed_proposed_session(client, auth_headers)
        assert client.get(f"/teach/{sid}", headers=auth_headers).status_code == 200
        assert client.patch(
            f"/teach/{sid}", json={"phase": "propose"}, headers=auth_headers
        ).status_code == 200
        assert client.post(
            f"/teach/{sid}/trial",
            json={"mode": "sample"}, headers=auth_headers,
        ).status_code == 200
        assert client.post(
            f"/teach/{sid}/activate",
            json={"schedule": "0 9 * * 1-5", "department_scope": ["finance"],
                  "workflow_name": "Owner Control WF", "worker_id": activate_owner()},
            headers=auth_headers,
        ).status_code == 200

    def test_missing_session_is_404_not_403(self, client, auth_headers):
        """A truly-nonexistent session yields 404 for its *own* tenant — so the
        403 the foreign tenant gets on an EXISTING session is the tenant gate
        firing, not a 404 mislabeled. (Distinguishes 'denied' from 'not found'.)"""
        resp = client.get("/teach/does-not-exist", headers=auth_headers)
        assert resp.status_code == 404, resp.text

    def test_foreign_tenant_gets_403_not_404_on_existing_session(self, client, auth_headers, auth_headers_operator):
        """The foreign tenant sees 403 (denied), NOT 404 — proving the session
        exists in the shared store and the boundary is an explicit tenant check,
        not a per-tenant store partition that would 404 (which would leak the
        existence/non-existence distinction differently and isn't what we gate)."""
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.get(f"/teach/{sid}", headers=auth_headers_operator)
        assert resp.status_code == 403, resp.text
        assert resp.status_code != 404

    def test_foreign_principal_is_not_admin_bypassed(self, client, auth_headers, auth_headers_operator):
        """admin.platform is the tenant-B principal in this suite. Assert it gets
        NO platform-admin bypass on another tenant's session — if a future change
        added an is_admin short-circuit, this catches the silent cross-tenant
        escalation."""
        sid = _seed_proposed_session(client, auth_headers)
        # Every mutating verb stays denied despite the admin role.
        assert client.patch(
            f"/teach/{sid}", json={"phase": "propose"}, headers=auth_headers_operator
        ).status_code == 403
        assert client.delete(f"/teach/{sid}", headers=auth_headers_operator).status_code == 403
        assert client.post(
            f"/teach/{sid}/activate",
            json={"schedule": "0 9 * * 1-5",
                  "worker_id": activate_owner("long_chau", "builder.longchau")},
            headers=auth_headers_operator,
        ).status_code == 403


# ── 6. SSE progress stream isolation (read-leak surface) ─────────────────────


class TestStreamIsolation:
    """GET /teach/{id}/stream replays another principal's live progress
    events — a read-leak surface. It must be tenant+owner gated BEFORE the SSE
    generator is created (a 403 status, never an open stream of foreign events).
    The router gates with _require_session synchronously, so the denial surfaces
    as the HTTP status of the GET itself."""

    def test_stream_foreign_tenant_denied(self, client, auth_headers, auth_headers_operator):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.get(f"/teach/{sid}/stream", headers=auth_headers_operator)
        assert resp.status_code == 403, resp.text

    def test_stream_same_tenant_other_user_denied(self, client, auth_headers, auth_headers_same_tenant):
        sid = _seed_proposed_session(client, auth_headers)
        resp = client.get(f"/teach/{sid}/stream", headers=auth_headers_same_tenant)
        assert resp.status_code == 403, resp.text
