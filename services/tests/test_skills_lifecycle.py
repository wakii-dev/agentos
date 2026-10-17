"""T-27 — the skill state machine on real PostgreSQL (SDD §1.4 / §1.5).

Covers the gates that make the lifecycle trustworthy rather than decorative:
the tested gate before publish, the approver rule for wide scopes and L3+, the
mandatory deprecation reason, the archive block while something still references
the skill, the grace window, admin-only un-archive, and the upgrade proposals a
publish hands to its dependents.
"""
from __future__ import annotations

import copy
from datetime import timedelta

import pytest

from services.runtime.skills import (
    SkillApprovalRequired, SkillConflict, SkillValidationError,
)
from services.runtime.skills import dependents as deps
from services.runtime.skills import lifecycle, store as skills
from services.runtime.skills.versioning import gate_signature

TENANT = "fptshop"
OWNER = "an.owner"
STRANGER = "an.stranger"

#: An L1 skill type — publishing one at personal scope is self-service.
ORDINARY_TYPE = "mapping"
#: An L3 skill type — SDD §1.4 says L3+ ALWAYS needs an approver, at any scope.
HIGH_DELEGATION_TYPE = "transform"

BASE_SPEC = {
    "skill_id": "skill_demo",
    "name": "Gộp sao kê",
    "skill_type": ORDINARY_TYPE,
    "inputs": [{"name": "files", "type": "file[]", "source": "user"}],
    "outputs": [{"name": "clean", "type": "table", "schema": {"txn_id": "string"}}],
    "operations": [{"id": "op_merge", "kind": "merge", "input_ref": "files",
                    "params": {"mode": "concat", "expected_parts": 2,
                               "on_missing_part": "fail"}}],
    "version": 1,
}


def spec(parts: int = 2, **overrides) -> dict:
    out = copy.deepcopy(BASE_SPEC)
    out["operations"][0]["params"]["expected_parts"] = parts
    out.update(copy.deepcopy(overrides))
    return out


@pytest.fixture
def store(pg_store):
    return pg_store


def published_skill(store, *, parts: int = 2, visibility: str = "personal",
                    skill_type: str = ORDINARY_TYPE) -> tuple[str, str]:
    """A skill published at ``visibility`` → ``(skill_id, version)``."""
    row = skills.create_skill(store, TENANT, skill_type=skill_type,
                              name="Kỹ năng A", actor_sub=OWNER,
                              visibility="personal")
    version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(parts),
                                    actor_sub=OWNER)["version"]
    skills.mark_tested(store, TENANT, row["skill_id"], version=version,
                       signature=gate_signature(spec(parts)), actor_sub=OWNER)
    lifecycle.publish_skill(store, TENANT, row["skill_id"], version=version,
                            actor_sub=OWNER, visibility=visibility,
                            is_approver=visibility != "personal")
    return row["skill_id"], version


def make_workflow_pinning(store, skill_id: str, *, version: str,
                          status: str = "published", wf_id: str = "wf_dep") -> str:
    """A workflow version whose ``skill_refs`` pins ``skill_id@version``."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status, owner_sub) "
                       "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE "
                       "SET status=EXCLUDED.status",
                    (wf_id, TENANT, "Quy trình phụ thuộc", status, OWNER))
        store._exec(c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, "
                       "version, skill_refs) VALUES (%s,%s,%s,%s,%s) "
                       "ON CONFLICT (workflow_id, version) DO NOTHING",
                    (f"wv_{wf_id}", wf_id, TENANT, "1.0.0",
                     store._json([{"skill_id": skill_id, "version": version}])))
    return wf_id


# ── Publish ──────────────────────────────────────────────────────────────────

class TestPublish:
    def test_personal_publish_is_self_service(self, store):
        skill_id, version = published_skill(store)
        row = skills.get_skill(store, TENANT, skill_id, actor_sub=OWNER)
        assert row["status"] == "published"
        assert row["current_version"] == version

    def test_publish_without_a_passed_trial_is_refused(self, store):
        row = skills.create_skill(store, TENANT, skill_type=ORDINARY_TYPE,
                                  name="Chưa thử", actor_sub=OWNER)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)["version"]
        with pytest.raises(SkillConflict, match="trial"):
            lifecycle.publish_skill(store, TENANT, row["skill_id"], version=version,
                                    actor_sub=OWNER)

    def test_editing_after_a_green_trial_closes_the_gate_again(self, store):
        """The actionable message is "re-run the trial", not "wrong state": the
        person changed the chain the verdict was about."""
        row = skills.create_skill(store, TENANT, skill_type=ORDINARY_TYPE,
                                  name="Sửa sau khi thử", actor_sub=OWNER)
        first = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                      actor_sub=OWNER)["version"]
        skills.mark_tested(store, TENANT, row["skill_id"], version=first,
                           signature=gate_signature(spec()), actor_sub=OWNER)
        second = skills.create_version(store, TENANT, row["skill_id"], spec=spec(6),
                                       actor_sub=OWNER)["version"]
        with pytest.raises(SkillConflict, match="trial"):
            lifecycle.publish_skill(store, TENANT, row["skill_id"], version=second,
                                    actor_sub=OWNER)

    def test_department_scope_needs_an_approver(self, store):
        row = skills.create_skill(store, TENANT, skill_type=ORDINARY_TYPE,
                                  name="Chia sẻ BP", actor_sub=OWNER)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)["version"]
        skills.mark_tested(store, TENANT, row["skill_id"], version=version,
                           signature=gate_signature(spec()), actor_sub=OWNER)
        with pytest.raises(SkillApprovalRequired, match="department"):
            lifecycle.publish_skill(store, TENANT, row["skill_id"], version=version,
                                    actor_sub=OWNER, visibility="department")
        result = lifecycle.publish_skill(store, TENANT, row["skill_id"],
                                         version=version, actor_sub=OWNER,
                                         visibility="department", is_approver=True)
        assert result["status"] == "published"
        assert result["visibility"] == "department"

    def test_a_high_delegation_skill_type_needs_an_approver_even_at_personal_scope(
            self, store):
        """SDD §1.4: L3+ always needs a human, whatever the sharing scope. The level
        comes from the canonical delegation helper, not a local re-count."""
        from services.runtime.workers.delegation_hint import requires_human_approval
        assert requires_human_approval(HIGH_DELEGATION_TYPE), (
            "fixture assumption: this type must be L3+")
        row = skills.create_skill(store, TENANT, skill_type=HIGH_DELEGATION_TYPE,
                                  name="Biến đổi", actor_sub=OWNER)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)["version"]
        skills.mark_tested(store, TENANT, row["skill_id"], version=version,
                           signature=gate_signature(spec()), actor_sub=OWNER)
        verdict = lifecycle.needs_approver(store, skill_type=HIGH_DELEGATION_TYPE,
                                           target_visibility="personal")
        assert verdict["required"] and verdict["rai_checklist_required"]
        with pytest.raises(SkillApprovalRequired, match="L3"):
            lifecycle.publish_skill(store, TENANT, row["skill_id"], version=version,
                                    actor_sub=OWNER)
        assert lifecycle.publish_skill(
            store, TENANT, row["skill_id"], version=version, actor_sub=OWNER,
            is_approver=True)["status"] == "published"

    def test_an_unknown_skill_type_fails_safe_to_approval_required(self, store):
        verdict = lifecycle.needs_approver(store, skill_type="not_registered",
                                           target_visibility="personal")
        assert verdict["required"] is True

    def test_publishing_a_new_version_offers_dependents_the_upgrade(self, store):
        skill_id, first = published_skill(store)
        make_workflow_pinning(store, skill_id, version=first)
        second = skills.create_version(store, TENANT, skill_id, spec=spec(6),
                                       actor_sub=OWNER)["version"]
        skills.mark_tested(store, TENANT, skill_id, version=second,
                           signature=gate_signature(spec(6)), actor_sub=OWNER)
        result = lifecycle.publish_skill(store, TENANT, skill_id, version=second,
                                         actor_sub=OWNER)
        assert [p["target_id"] for p in result["upgrade_proposals"]] == ["wf_dep"]
        proposal = result["upgrade_proposals"][0]
        assert (proposal["from_version"], proposal["to_version"]) == (first, second)
        assert proposal["status"] == "open"

    def test_proposals_are_not_duplicated_on_a_repeat_publish(self, store):
        skill_id, first = published_skill(store)
        make_workflow_pinning(store, skill_id, version=first)
        second = skills.create_version(store, TENANT, skill_id, spec=spec(6),
                                       actor_sub=OWNER)["version"]
        skills.mark_tested(store, TENANT, skill_id, version=second,
                           signature=gate_signature(spec(6)), actor_sub=OWNER)
        lifecycle.publish_skill(store, TENANT, skill_id, version=second,
                                actor_sub=OWNER)
        lifecycle.publish_skill(store, TENANT, skill_id, version=second,
                                actor_sub=OWNER)
        assert len(deps.open_proposals(store, TENANT, dep_kind="skill",
                                       dep_id=skill_id)) == 1

    def test_a_dependent_already_on_the_new_version_gets_no_offer(self, store):
        skill_id, first = published_skill(store)
        second = skills.create_version(store, TENANT, skill_id, spec=spec(6),
                                       actor_sub=OWNER)["version"]
        make_workflow_pinning(store, skill_id, version=second)
        skills.mark_tested(store, TENANT, skill_id, version=second,
                           signature=gate_signature(spec(6)), actor_sub=OWNER)
        result = lifecycle.publish_skill(store, TENANT, skill_id, version=second,
                                         actor_sub=OWNER)
        assert result["upgrade_proposals"] == []


# ── Deprecate / archive / unarchive ──────────────────────────────────────────

class TestDeprecate:
    def test_reason_is_mandatory(self, store):
        skill_id, _ = published_skill(store)
        with pytest.raises(SkillValidationError, match="reason"):
            lifecycle.deprecate_skill(store, TENANT, skill_id, reason="  ",
                                      actor_sub=OWNER)

    def test_deprecate_records_the_replacement_and_a_grace_window(self, store):
        skill_id, _ = published_skill(store)
        other_id, _ = published_skill(store)
        result = lifecycle.deprecate_skill(store, TENANT, skill_id, reason="API đổi",
                                           actor_sub=OWNER, replaced_by=other_id)
        assert result["status"] == "deprecated"
        assert result["replaced_by"] == other_id
        assert result["grace_until"], "the grace window must be resolvable"
        row = skills.get_skill(store, TENANT, skill_id, actor_sub=OWNER)
        assert row["status"] == "deprecated" and row["replaced_by"] == other_id

    def test_unknown_replacement_is_rejected(self, store):
        skill_id, _ = published_skill(store)
        with pytest.raises(SkillValidationError, match="replaced_by"):
            lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x",
                                      actor_sub=OWNER, replaced_by="skl_nope")

    def test_self_replacement_is_rejected(self, store):
        skill_id, _ = published_skill(store)
        with pytest.raises(SkillValidationError):
            lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x",
                                      actor_sub=OWNER, replaced_by=skill_id)

    def test_an_unpublished_draft_is_deleted_not_deprecated(self, store):
        row = skills.create_skill(store, TENANT, skill_type=ORDINARY_TYPE, name="Nháp",
                                  actor_sub=OWNER)
        with pytest.raises(SkillConflict, match="DELETE"):
            lifecycle.deprecate_skill(store, TENANT, row["skill_id"], reason="x",
                                      actor_sub=OWNER)

    def test_the_grace_window_comes_from_the_audit_record(self, store):
        """``skills.updated_at`` is not the decision time — any later metadata edit
        moves it, which would silently stretch or shrink the window."""
        skill_id, _ = published_skill(store)
        lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x", actor_sub=OWNER)
        at = lifecycle.deprecated_at(store, TENANT, skill_id)
        assert at is not None
        skills.update_skill(store, TENANT, skill_id, actor_sub=OWNER, name="Tên mới")
        assert lifecycle.deprecated_at(store, TENANT, skill_id) == at


class TestArchive:
    def _deprecated_long_ago(self, store, skill_id: str) -> None:
        """Deprecate, then back-date the audit row past the grace window."""
        lifecycle.deprecate_skill(store, TENANT, skill_id, reason="hết dùng",
                                  actor_sub=OWNER)
        with store._conn() as c:
            store._exec(
                c, "UPDATE audit_events SET created_at = created_at - %s::interval "
                   "WHERE event_type='skill.deprecated' AND payload_json->>'skill_id'=%s",
                (f"{lifecycle.GRACE_DAYS + 1} days", skill_id))

    def test_archive_requires_deprecate_first(self, store):
        skill_id, _ = published_skill(store)
        with pytest.raises(SkillConflict, match="deprecate"):
            lifecycle.archive_skill(store, TENANT, skill_id, actor_sub=OWNER)

    def test_archive_is_blocked_inside_the_grace_window(self, store):
        skill_id, _ = published_skill(store)
        lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x", actor_sub=OWNER)
        with pytest.raises(SkillConflict, match="grace"):
            lifecycle.archive_skill(store, TENANT, skill_id, actor_sub=OWNER)

    def test_archive_is_blocked_by_an_active_published_dependent(self, store):
        skill_id, version = published_skill(store)
        make_workflow_pinning(store, skill_id, version=version, status="published")
        self._deprecated_long_ago(store, skill_id)
        with pytest.raises(SkillConflict, match="referenced"):
            lifecycle.archive_skill(store, TENANT, skill_id, actor_sub=OWNER)

    def test_an_archived_dependent_does_not_block(self, store):
        skill_id, version = published_skill(store)
        make_workflow_pinning(store, skill_id, version=version, status="archived")
        self._deprecated_long_ago(store, skill_id)
        assert lifecycle.archive_skill(store, TENANT, skill_id,
                                       actor_sub=OWNER)["status"] == "archived"

    def test_an_active_schedule_blocks_even_when_the_workflow_is_a_draft(self, store):
        skill_id, version = published_skill(store)
        make_workflow_pinning(store, skill_id, version=version, status="draft")
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflow_schedules (id, tenant_id, "
                           "workflow_id, cron, status) VALUES (%s,%s,%s,%s,'active')",
                        ("sch_1", TENANT, "wf_dep", "0 7 * * *"))
        self._deprecated_long_ago(store, skill_id)
        with pytest.raises(SkillConflict, match="schedule"):
            lifecycle.archive_skill(store, TENANT, skill_id, actor_sub=OWNER)

    def test_an_admin_can_force_past_the_block_and_the_force_is_audited(self, store):
        skill_id, version = published_skill(store)
        make_workflow_pinning(store, skill_id, version=version, status="published")
        lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x", actor_sub=OWNER)
        result = lifecycle.archive_skill(store, TENANT, skill_id, actor_sub="an.admin",
                                          reason="dọn catalog", force=True,
                                          is_admin=True)
        assert result["status"] == "archived"
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT payload_json FROM audit_events "
                   "WHERE event_type='skill.archived' AND payload_json->>'skill_id'=%s",
                (skill_id,))
        assert dict(row)["payload_json"]["forced"] is True

    def test_archive_is_idempotent(self, store):
        skill_id, _ = published_skill(store)
        self._deprecated_long_ago(store, skill_id)
        lifecycle.archive_skill(store, TENANT, skill_id, actor_sub=OWNER)
        assert lifecycle.archive_skill(store, TENANT, skill_id,
                                       actor_sub=OWNER)["status"] == "archived"

    def test_an_archived_skill_cannot_be_edited_before_unarchive(self, store):
        skill_id, _ = published_skill(store)
        self._deprecated_long_ago(store, skill_id)
        lifecycle.archive_skill(store, TENANT, skill_id, actor_sub=OWNER)
        with pytest.raises(SkillConflict, match="unarchive"):
            skills.update_skill(store, TENANT, skill_id, actor_sub=OWNER, name="X")


class TestUnarchive:
    def _archived(self, store) -> str:
        skill_id, _ = published_skill(store)
        lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x", actor_sub=OWNER)
        lifecycle.archive_skill(store, TENANT, skill_id, actor_sub="an.admin",
                                force=True, is_admin=True)
        return skill_id

    def test_only_an_admin_may_unarchive(self, store):
        skill_id = self._archived(store)
        with pytest.raises(PermissionError):
            lifecycle.unarchive_skill(store, TENANT, skill_id, actor_sub=OWNER,
                                      reason="cần lại")

    def test_a_reason_is_mandatory(self, store):
        skill_id = self._archived(store)
        with pytest.raises(SkillValidationError, match="reason"):
            lifecycle.unarchive_skill(store, TENANT, skill_id, actor_sub="an.admin",
                                      reason="", is_admin=True)

    def test_unarchive_restores_the_published_state(self, store):
        skill_id = self._archived(store)
        result = lifecycle.unarchive_skill(store, TENANT, skill_id,
                                           actor_sub="an.admin", reason="dùng lại",
                                           is_admin=True)
        assert result["status"] == "published"

    def test_a_skill_with_nothing_published_returns_to_draft(self, store):
        row = skills.create_skill(store, TENANT, skill_type=ORDINARY_TYPE, name="N",
                                  actor_sub=OWNER)
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET status='archived' WHERE id=%s",
                        (row["skill_id"],))
        assert lifecycle.unarchive_skill(store, TENANT, row["skill_id"],
                                         actor_sub="an.admin", reason="x",
                                         is_admin=True)["status"] == "draft"


# ── Clone / dependents ───────────────────────────────────────────────────────

class TestClone:
    def test_clone_is_an_untested_personal_draft_with_lineage(self, store):
        skill_id, version = published_skill(store)
        clone = lifecycle.clone_skill(store, TENANT, skill_id, actor_sub=STRANGER,
                                      is_admin=True)
        assert clone["status"] == "draft"
        assert clone["visibility"] == "personal"
        assert clone["owner_sub"] == STRANGER
        assert clone["based_on"] == skill_id
        assert clone["forked_from_version"] == version
        assert clone["current_version"] is None, "a fork must pass its own gate"

    def test_the_source_is_untouched(self, store):
        skill_id, version = published_skill(store)
        before = skills.get_skill(store, TENANT, skill_id, actor_sub=OWNER)
        lifecycle.clone_skill(store, TENANT, skill_id, actor_sub=OWNER)
        after = skills.get_skill(store, TENANT, skill_id, actor_sub=OWNER)
        assert (after["status"], after["current_version_id"]) == (
            before["status"], before["current_version_id"])
        assert after["current_version"] == version

    def test_the_spec_is_carried_into_the_clone(self, store):
        skill_id, _ = published_skill(store, parts=4)
        clone = lifecycle.clone_skill(store, TENANT, skill_id, actor_sub=OWNER)
        versions = skills.list_versions(store, TENANT, clone["skill_id"],
                                        actor_sub=OWNER)
        assert [v["version"] for v in versions] == ["1.0.0"]
        row = skills.get_version_row(store, TENANT, clone["skill_id"], "1.0.0")
        assert row["spec_json"]["operations"][0]["params"]["expected_parts"] == 4

    def test_cloning_straight_into_a_shared_scope_is_refused(self, store):
        skill_id, _ = published_skill(store)
        with pytest.raises(SkillConflict, match="publish"):
            lifecycle.clone_skill(store, TENANT, skill_id, actor_sub=OWNER,
                                  visibility="tenant")


class TestDependents:
    def test_dependents_are_read_from_the_pinned_skill_refs(self, store):
        skill_id, version = published_skill(store)
        make_workflow_pinning(store, skill_id, version=version)
        rows = deps.skill_dependents(store, TENANT, skill_id)
        assert len(rows) == 1
        assert rows[0]["workflow_id"] == "wf_dep"
        assert rows[0]["pinned_version"] == version
        assert rows[0]["workflow_status"] == "published"

    def test_a_malformed_skill_refs_row_does_not_break_the_read(self, store):
        """``jsonb_array_elements`` raises on a non-array; one bad row must not turn
        every dependents read in the tenant into a 500."""
        skill_id, version = published_skill(store)
        make_workflow_pinning(store, skill_id, version=version)
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                           "VALUES ('wf_bad',%s,'Hỏng','draft')", (TENANT,))
            store._exec(c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, "
                           "version, skill_refs) VALUES "
                           "('wv_bad','wf_bad',%s,'1.0.0','{}'::jsonb)", (TENANT,))
        assert len(deps.skill_dependents(store, TENANT, skill_id)) == 1

    def test_another_tenants_workflow_is_not_a_dependent(self, store):
        skill_id, version = published_skill(store)
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                           "VALUES ('wf_other','long_chau','Khác','published')")
            store._exec(c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, "
                           "version, skill_refs) VALUES "
                           "('wv_other','wf_other','long_chau','1.0.0',%s)",
                        (store._json([{"skill_id": skill_id, "version": version}]),))
        assert deps.skill_dependents(store, TENANT, skill_id) == []

    def test_proposals_reject_an_unknown_kind(self, store):
        with pytest.raises(ValueError, match="dep_kind"):
            deps.propose_upgrades(store, TENANT, dep_kind="nonsense", dep_id="x",
                                  from_version="1", to_version="2",
                                  targets=[("skill", "skl_1")])
        with pytest.raises(ValueError, match="target_kind"):
            deps.propose_upgrades(store, TENANT, dep_kind="skill", dep_id="x",
                                  from_version="1", to_version="2",
                                  targets=[("galaxy", "g1")])

    def test_grace_window_is_the_configured_number_of_days(self, store):
        skill_id, _ = published_skill(store)
        result = lifecycle.deprecate_skill(store, TENANT, skill_id, reason="x",
                                           actor_sub=OWNER)
        at = lifecycle.deprecated_at(store, TENANT, skill_id)
        assert result["grace_until"] == (at + timedelta(days=lifecycle.GRACE_DAYS)
                                         ).isoformat()
