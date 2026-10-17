"""T-31 — recording lifecycle on real PostgreSQL: the ``tested`` promotion,
copy-on-write on an active recording, and upgrade proposals on rollback/re-record.

Both levels are covered on purpose: the state machine directly (so the rules are
pinned where they live) AND through the HTTP routes (so the contract change —
``PUT`` now answers with a NEW ``recording_id`` when it forks — is proven at the
boundary a caller actually sees).
"""
from __future__ import annotations

import copy
from unittest.mock import patch
from uuid import uuid4

import pytest

from services.runtime.skills import dependents as deps
from services.runtime.skills import store as skills
from services.runtime.skills.recording_lifecycle import (
    copy_on_write, next_version, promote_tested, propose_recording_upgrade,
    snapshot_version,
)
from services.runtime.skills.versioning import definition_hash

TENANT = "fptshop"
ACTOR = "finance.lead"

STEPS = [{"seq": 1, "action": "goto", "url": "https://portal.test/login"},
         {"seq": 2, "action": "click", "selector": "#submit"}]
EDITED_STEPS = [*STEPS, {"seq": 3, "action": "download", "selector": "#export"}]


@pytest.fixture
def store(pg_store):
    return pg_store


def make_skill(store, *, name="Kỹ năng ghi") -> str:
    return skills.create_skill(store, TENANT, skill_type="fetch", name=name,
                               actor_sub=ACTOR)["skill_id"]


def make_recording(store, skill_id: str | None, *, status="draft", version=1,
                   steps=None, team_session_id=None, source_key=None) -> str:
    recording_id = f"rec_{uuid4().hex[:12]}"
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, name, version, "
            "recorded_steps, recorded_by, status, team_session_id, source_key) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (recording_id, skill_id, TENANT, "Ghi thử", version,
             store._json(STEPS if steps is None else steps), ACTOR, status,
             team_session_id, source_key))
    return recording_id


def read_recording(store, recording_id: str) -> dict:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM skill_recordings WHERE id=%s", (recording_id,))
    return dict(row)


def audit_rows(store, event_type: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM audit_events WHERE event_type=%s ORDER BY id",
            (event_type,))
    return [dict(r) for r in rows]


# ── tested promotion ─────────────────────────────────────────────────────────

class TestPromoteTested:
    def test_a_passed_test_run_promotes_a_draft(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        assert promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                              result={"status": "success"}) is True
        assert read_recording(store, recording_id)["status"] == "tested"

    def test_a_failed_test_run_changes_nothing(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        assert promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                              result={"status": "failed"}) is False
        assert read_recording(store, recording_id)["status"] == "draft"

    def test_a_running_result_is_not_a_promotion(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        assert promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                              result={"status": "running"}) is False

    def test_an_active_recording_is_never_demoted(self, store):
        """Re-testing a live recording must not drag it out of ``active`` — a pinned
        run is replaying it right now."""
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id, status="active")
        assert promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                              result={"status": "success"}) is False
        assert read_recording(store, recording_id)["status"] == "active"

    def test_a_broken_recording_can_be_proven_again(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id, status="needs_rerecord")
        assert promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                              result={"status": "success"}) is True

    def test_promotion_is_idempotent(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                       result={"status": "success"})
        assert promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                              result={"status": "success"}) is False
        assert len(audit_rows(store, "recording.tested")) == 1

    def test_another_tenant_cannot_promote(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        assert promote_tested(store, recording_id=recording_id,
                              tenant_id="long_chau",
                              result={"status": "success"}) is False

    def test_the_audit_row_carries_the_tenant(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        promote_tested(store, recording_id=recording_id, tenant_id=TENANT,
                       result={"status": "success"}, actor=ACTOR)
        rows = audit_rows(store, "recording.tested")
        assert rows[-1]["tenant_id"] == TENANT


# ── copy-on-write ────────────────────────────────────────────────────────────

class TestCopyOnWrite:
    def test_an_active_recording_is_left_untouched(self, store):
        skill_id = make_skill(store)
        active = make_recording(store, skill_id, status="active")
        result = copy_on_write(store, recording_id=active, tenant_id=TENANT,
                               actor=ACTOR, steps=EDITED_STEPS)
        assert result["copy_on_write"] is True
        assert result["recording_id"] != active
        frozen = read_recording(store, active)
        assert frozen["status"] == "active"
        assert frozen["recorded_steps"] == STEPS, "the frozen steps must not change"

    def test_the_fork_is_a_draft_carrying_the_edit(self, store):
        skill_id = make_skill(store)
        active = make_recording(store, skill_id, status="active", version=3)
        result = copy_on_write(store, recording_id=active, tenant_id=TENANT,
                               actor=ACTOR, steps=EDITED_STEPS)
        fork = read_recording(store, result["recording_id"])
        assert fork["status"] == "draft"
        assert fork["version"] == 4
        assert fork["parent_recording_id"] == active
        assert fork["recorded_steps"] == EDITED_STEPS
        assert fork["skill_id"] == skill_id
        assert fork["tenant_id"] == TENANT

    def test_the_frozen_steps_are_snapshotted(self, store):
        skill_id = make_skill(store)
        active = make_recording(store, skill_id, status="active")
        copy_on_write(store, recording_id=active, tenant_id=TENANT, actor=ACTOR,
                      steps=EDITED_STEPS)
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT * FROM skill_recording_versions WHERE recording_id=%s",
                (active,))
        assert row is not None
        assert dict(row)["steps_json"] == STEPS
        assert dict(row)["steps_hash"] == definition_hash(STEPS)

    def test_a_draft_is_edited_in_place(self, store):
        skill_id = make_skill(store)
        draft = make_recording(store, skill_id, status="draft")
        result = copy_on_write(store, recording_id=draft, tenant_id=TENANT,
                               actor=ACTOR, steps=EDITED_STEPS)
        assert result["copy_on_write"] is False
        assert result["recording_id"] == draft

    def test_a_provisional_recording_is_edited_in_place(self, store):
        """Before the owning skill exists there is nothing pinned to protect."""
        provisional = make_recording(store, None, status="active",
                                     team_session_id="ts_1", source_key="src_1")
        result = copy_on_write(store, recording_id=provisional, tenant_id=TENANT,
                               actor=ACTOR, steps=EDITED_STEPS)
        assert result["copy_on_write"] is False

    def test_phase_end_only_edit_keeps_the_recorded_steps(self, store):
        skill_id = make_skill(store)
        active = make_recording(store, skill_id, status="active")
        result = copy_on_write(store, recording_id=active, tenant_id=TENANT,
                               actor=ACTOR, steps=None, session_phase_end=2)
        fork = read_recording(store, result["recording_id"])
        assert fork["recorded_steps"] == STEPS
        assert fork["session_phase_end"] == 2

    def test_an_unknown_recording_yields_nothing(self, store):
        assert copy_on_write(store, recording_id="rec_nope", tenant_id=TENANT,
                             actor=ACTOR) == {}

    def test_snapshot_is_idempotent_per_version(self, store):
        skill_id = make_skill(store)
        active = make_recording(store, skill_id, status="active")
        snapshot_version(store, recording_id=active, tenant_id=TENANT, actor=ACTOR)
        snapshot_version(store, recording_id=active, tenant_id=TENANT, actor=ACTOR)
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT count(*) AS n FROM skill_recording_versions "
                   "WHERE recording_id=%s", (active,))
        assert dict(row)["n"] == 1

    def test_next_version_is_per_skill(self, store):
        skill_id = make_skill(store)
        make_recording(store, skill_id, version=1)
        make_recording(store, skill_id, version=7)
        assert next_version(store, skill_id=skill_id, tenant_id=TENANT) == 8


# ── propagation ──────────────────────────────────────────────────────────────

class TestPropagation:
    def test_the_owning_skill_and_its_workflows_are_offered_the_move(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                           "VALUES ('wf_rec',%s,'Quy trình','published')", (TENANT,))
            store._exec(c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, "
                           "version, skill_refs) VALUES ('wv_rec','wf_rec',%s,'1.0.0',%s)",
                        (TENANT, store._json([{"skill_id": skill_id, "version": "1.0.0"}])))
        created = propose_recording_upgrade(
            store, tenant_id=TENANT, skill_id=skill_id, recording_id=recording_id,
            from_version=1, to_version=2, actor=ACTOR)
        targets = {(p["target_kind"], p["target_id"]) for p in created}
        assert targets == {("skill", skill_id), ("workflow", "wf_rec")}
        assert all(p["dep_kind"] == "recording" for p in created)
        assert all(p["status"] == "open" for p in created)

    def test_a_provisional_recording_has_nothing_to_propagate(self, store):
        recording_id = make_recording(store, None, team_session_id="ts",
                                      source_key="src")
        assert propose_recording_upgrade(
            store, tenant_id=TENANT, skill_id=None, recording_id=recording_id,
            from_version=1, to_version=2) == []

    def test_proposals_are_not_duplicated(self, store):
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        for _ in range(2):
            propose_recording_upgrade(
                store, tenant_id=TENANT, skill_id=skill_id,
                recording_id=recording_id, from_version=1, to_version=2)
        assert len(deps.open_proposals(store, TENANT, dep_kind="recording",
                                        dep_id=recording_id)) == 1


# ── Route boundary ───────────────────────────────────────────────────────────

@pytest.fixture
def client(pg_store):
    """TestClient on the real app, authenticated as a seeded finance user."""
    from fastapi.testclient import TestClient

    from services.api.auth import make_dev_token

    token = make_dev_token(ACTOR)
    with patch("services.api.app._store", pg_store):
        from services.api.app import app
        yield TestClient(app), {"Authorization": f"Bearer {token}"}, pg_store


class TestRouteBoundary:
    def test_put_on_an_active_recording_returns_the_new_id(self, client):
        """The contract change T-31 introduces: a caller that keeps saving with the
        OLD id would be editing a frozen recording, so the fork is announced."""
        api, headers, store = client
        skill_id = make_skill(store)
        active = make_recording(store, skill_id, status="active")
        resp = api.put(f"/skills/{skill_id}/recordings/{active}",
                       json={"recorded_steps": EDITED_STEPS}, headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["copy_on_write"] is True
        assert body["recording_id"] != active
        assert body["parent_recording_id"] == active
        assert read_recording(store, active)["recorded_steps"] == STEPS

    def test_put_on_a_draft_edits_in_place(self, client):
        api, headers, store = client
        skill_id = make_skill(store)
        draft = make_recording(store, skill_id, status="draft")
        resp = api.put(f"/skills/{skill_id}/recordings/{draft}",
                       json={"recorded_steps": EDITED_STEPS}, headers=headers)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"ok": True, "copy_on_write": False,
                               "recording_id": draft}
        assert read_recording(store, draft)["recorded_steps"] == EDITED_STEPS

    def test_put_audit_carries_the_tenant(self, client):
        api, headers, store = client
        skill_id = make_skill(store)
        draft = make_recording(store, skill_id)
        api.put(f"/skills/{skill_id}/recordings/{draft}",
                json={"recorded_steps": EDITED_STEPS}, headers=headers)
        assert audit_rows(store, "recording.updated")[-1]["tenant_id"] == TENANT

    def test_put_with_an_empty_body_is_a_400(self, client):
        api, headers, store = client
        skill_id = make_skill(store)
        draft = make_recording(store, skill_id)
        resp = api.put(f"/skills/{skill_id}/recordings/{draft}", json={},
                       headers=headers)
        assert resp.status_code == 400

    def test_put_on_another_tenants_recording_is_a_404(self, client):
        api, headers, store = client
        skill_id = make_skill(store)
        recording_id = f"rec_{uuid4().hex[:12]}"
        with store._conn() as c:
            store._exec(
                c, "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, "
                   "recorded_steps, recorded_by, status) "
                   "VALUES (%s,%s,'long_chau',1,%s,%s,'active')",
                (recording_id, skill_id, store._json(STEPS), ACTOR))
        resp = api.put(f"/skills/{skill_id}/recordings/{recording_id}",
                       json={"recorded_steps": EDITED_STEPS}, headers=headers)
        assert resp.status_code == 404

    def test_rollback_offers_the_dependents_the_move(self, client):
        api, headers, store = client
        skill_id = make_skill(store)
        old = make_recording(store, skill_id, status="archived", version=1)
        live = make_recording(store, skill_id, status="active", version=2)
        resp = api.post(f"/skills/{skill_id}/recordings/{old}/rollback",
                        headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "active"
        assert body["dependents_notified"] >= 1
        proposals = deps.open_proposals(store, TENANT, dep_kind="recording",
                                         dep_id=old)
        assert [p["target_id"] for p in proposals] == [skill_id]
        assert proposals[0]["from_version"] == "2" and proposals[0]["to_version"] == "1"
        assert read_recording(store, live)["status"] == "archived"
        assert audit_rows(store, "recording.rollback")[-1]["tenant_id"] == TENANT

    def test_rerecord_snapshots_the_parent_and_offers_the_move(self, client):
        api, headers, store = client
        skill_id = make_skill(store)
        parent = make_recording(store, skill_id, status="active", version=1)
        resp = api.post(f"/skills/{skill_id}/recordings/{parent}/rerecord",
                        headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["version"] == 2
        assert body["parent_recording_id"] == parent
        assert body["dependents_notified"] >= 1
        with store._conn() as c:
            snap = store._fetchone(
                c, "SELECT steps_json FROM skill_recording_versions "
                   "WHERE recording_id=%s", (parent,))
        assert dict(snap)["steps_json"] == STEPS
        assert audit_rows(store, "recording.rerecord")[-1]["tenant_id"] == TENANT

    def test_a_passed_test_run_promotes_through_the_single_writer(self, client):
        """``_persist_test_result`` is the ONE place both test-run lanes write the
        result, so the promotion lives there and both lanes inherit it."""
        from services.api.routes_recording_library import _persist_test_result

        api, headers, store = client
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        _persist_test_result(store, skill_id=skill_id, recording_id=recording_id,
                             tid=TENANT, payload={"status": "success",
                                                  "invocation_id": "inv_1"})
        row = read_recording(store, recording_id)
        assert row["status"] == "tested"
        assert row["test_result"]["invocation_id"] == "inv_1"

    def test_a_failed_test_run_leaves_the_status_alone(self, client):
        from services.api.routes_recording_library import _persist_test_result

        api, headers, store = client
        skill_id = make_skill(store)
        recording_id = make_recording(store, skill_id)
        _persist_test_result(store, skill_id=skill_id, recording_id=recording_id,
                             tid=TENANT, payload={"status": "failed",
                                                  "error": "selector gone"})
        row = read_recording(store, recording_id)
        assert row["status"] == "draft"
        assert row["test_result"]["error"] == "selector gone"
