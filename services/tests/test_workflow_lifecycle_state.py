"""T-28 — the workflow lifecycle rules as units: diff, ownership, grace window.

Separated from the API suite on purpose: these are the deterministic
**Validation** rules (rules.md §0 component 3) and must be provable without a
TestClient, so a reviewer can see WHY a transition is refused rather than only
that a route returned 409.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from services.api._workflows_lifecycle_state import (
    GRACE_DAYS, WorkflowConflict, WorkflowNotFound, WorkflowValidationError,
    can_write, deprecate_workflow, diff_definitions, grace_deadline, load_for_write,
    needs_approver, owner_of, transfer_workflow, unarchive_workflow,
)

TENANT = "fptshop"
OWNER = "finance.lead"


def seed_workflow(store, wf_id="finance.wf1", *, tenant=TENANT, status="published",
                  owner_sub=OWNER, created_by=OWNER, definition=None) -> str:
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
            "created_by, definition_json, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (wf_id, "WF", "finance", status, tenant, owner_sub, created_by,
             store._json(definition or {"steps": []}), now, now))
    return wf_id


class TestDiff:
    def test_identical_definitions_report_no_change(self):
        defn = {"steps": [{"id": "a", "params": {"x": 1}}], "inputs": [{"name": "f"}]}
        out = diff_definitions(defn, dict(defn))
        assert out["identical"] is True
        assert out["steps_added"] == out["steps_removed"] == out["steps_changed"] == []
        assert out["inputs_added"] == out["inputs_removed"] == []

    def test_a_changed_step_names_only_the_keys_that_moved(self):
        before = {"steps": [{"id": "a", "skill_id": "s1", "params": {"tol": 1}}]}
        after = {"steps": [{"id": "a", "skill_id": "s1", "params": {"tol": 9}}]}
        changed = diff_definitions(before, after)["steps_changed"]
        assert changed == [{"step_id": "a", "changed_keys": ["params"]}]

    def test_a_swapped_skill_is_visible_as_such(self):
        """"wrong_skill" is a reported issue kind, so the diff must distinguish
        "the skill changed" from "its params changed"."""
        before = {"steps": [{"id": "a", "skill_id": "s1"}]}
        after = {"steps": [{"id": "a", "skill_id": "s2"}]}
        assert diff_definitions(before, after)["steps_changed"] == [
            {"step_id": "a", "changed_keys": ["skill_id"]}]

    def test_added_and_removed_steps_are_sorted_sets(self):
        before = {"steps": [{"id": "a"}, {"id": "b"}]}
        after = {"steps": [{"id": "b"}, {"id": "c"}]}
        out = diff_definitions(before, after)
        assert out["steps_added"] == ["c"]
        assert out["steps_removed"] == ["a"]

    def test_a_malformed_definition_does_not_raise(self):
        """A definition is user data: a diff endpoint must never 500 on garbage."""
        for bad in (None, "nope", {"steps": "nope"}, {"steps": [None, 7]}, {}):
            out = diff_definitions(bad, {"steps": [{"id": "a"}]})
            assert out["steps_added"] == ["a"]

    def test_steps_without_an_id_fall_back_to_position(self):
        """Position keys keep an id-less chain diffable instead of collapsing it."""
        out = diff_definitions({"steps": [{"skill_id": "s1"}]},
                               {"steps": [{"skill_id": "s2"}]})
        assert out["steps_changed"] == [{"step_id": "#0", "changed_keys": ["skill_id"]}]


class TestOwnership:
    def test_owner_sub_wins_and_created_by_is_the_legacy_fallback(self):
        assert owner_of({"owner_sub": "a", "created_by": "b"}) == "a"
        assert owner_of({"owner_sub": "", "created_by": "b"}) == "b"
        assert owner_of({"owner_sub": None, "created_by": None}) == ""

    def test_an_unowned_row_is_writable_only_by_an_admin(self):
        """Fail-closed with an exit: nobody but an admin can write a row whose
        owner cannot be proven, and the admin can hand it over via transfer."""
        row = {"owner_sub": "", "created_by": ""}
        assert can_write(row, "anyone") is False
        assert can_write(row, "anyone", is_admin=True) is True

    def test_load_for_write_refuses_a_stranger_and_hides_another_tenant(self, pg_store):
        wf_id = seed_workflow(pg_store)
        assert load_for_write(pg_store, TENANT, wf_id, actor_sub=OWNER)["id"] == wf_id
        with pytest.raises(PermissionError):
            load_for_write(pg_store, TENANT, wf_id, actor_sub="someone.else")
        with pytest.raises(WorkflowNotFound):
            load_for_write(pg_store, "long_chau", wf_id, actor_sub=OWNER)


class TestTransitions:
    def test_deprecate_rejects_an_empty_reason(self, pg_store):
        wf_id = seed_workflow(pg_store)
        with pytest.raises(WorkflowValidationError):
            deprecate_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER, reason="   ")

    def test_deprecate_refuses_an_unknown_replacement(self, pg_store):
        wf_id = seed_workflow(pg_store)
        with pytest.raises(WorkflowValidationError):
            deprecate_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                               reason="r", replaced_by="finance.nope")

    def test_replaced_by_itself_is_rejected(self, pg_store):
        wf_id = seed_workflow(pg_store)
        with pytest.raises(WorkflowValidationError):
            deprecate_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                               reason="r", replaced_by=wf_id)

    def test_a_replacement_in_another_tenant_is_not_a_replacement(self, pg_store):
        wf_id = seed_workflow(pg_store)
        other = seed_workflow(pg_store, "long_chau.wf", tenant="long_chau")
        with pytest.raises(WorkflowValidationError):
            deprecate_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                               reason="r", replaced_by=other)

    def test_the_grace_deadline_comes_from_the_audit_row(self, pg_store):
        """Read from ``audit_events``, not ``workflows.updated_at``: a later
        metadata edit must not silently move the window."""
        wf_id = seed_workflow(pg_store)
        assert grace_deadline(pg_store, TENANT, wf_id) is None
        out = deprecate_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                                 reason="thay bản mới")
        deadline = grace_deadline(pg_store, TENANT, wf_id)
        assert deadline is not None
        assert out["grace_until"] == deadline.isoformat()
        assert deadline - pg_store._now() > timedelta(days=GRACE_DAYS - 1)

    def test_unarchive_is_admin_only(self, pg_store):
        wf_id = seed_workflow(pg_store, status="archived")
        with pytest.raises(PermissionError):
            unarchive_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER, reason="r")

    def test_unarchive_refuses_a_workflow_that_is_not_archived(self, pg_store):
        wf_id = seed_workflow(pg_store, status="published")
        with pytest.raises(WorkflowConflict):
            unarchive_workflow(pg_store, TENANT, wf_id, actor_sub="admin.platform",
                               reason="r", is_admin=True)

    def test_transfer_requires_transfer_any_for_someone_elses_workflow(self, pg_store):
        wf_id = seed_workflow(pg_store, owner_sub="other.person",
                              created_by="other.person")
        with pytest.raises(PermissionError):
            transfer_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                              new_owner_sub=OWNER)
        out = transfer_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                                new_owner_sub=OWNER, can_transfer_any=True)
        assert out == {"workflow_id": wf_id, "owner_sub": OWNER,
                       "previous_owner_sub": "other.person"}

    def test_transfer_rejects_an_empty_owner(self, pg_store):
        wf_id = seed_workflow(pg_store)
        with pytest.raises(WorkflowValidationError):
            transfer_workflow(pg_store, TENANT, wf_id, actor_sub=OWNER,
                              new_owner_sub="  ")


class TestApprovalScope:
    @pytest.mark.parametrize("visibility,expected", [
        (None, False), ("personal", False),
        ("department", True), ("tenant", True), ("ho", True),
    ])
    def test_wide_scopes_need_an_approver(self, visibility, expected):
        """SDD §1.4: personal is self-service, department and wider is approval."""
        assert needs_approver(visibility) is expected
