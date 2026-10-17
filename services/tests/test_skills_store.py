"""T-27 — the skill store on real PostgreSQL: CRUD, visibility scope, pagination,
version capture and the tested gate.

PG-only harness (rules.md §5.1): every test runs on a freshly cloned, fully
migrated database via the ``pg_store`` fixture, so JSONB, the ``skill_types`` FK and
the ``(skill_id, version)`` unique key are the REAL ones — not a double that would
pass while production fails.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.skills import SkillConflict, SkillNotFound, SkillValidationError
from services.runtime.skills import store as skills
from services.runtime.skills.versioning import gate_signature

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
OWNER = "an.owner"
STRANGER = "an.stranger"

BASE_SPEC = {
    "skill_id": "skill_demo",
    "name": "Gộp sao kê",
    "skill_type": "transform",
    "inputs": [{"name": "files", "type": "file[]", "source": "user"}],
    "outputs": [{"name": "clean", "type": "table", "schema": {"txn_id": "string"}}],
    "operations": [{"id": "op_merge", "kind": "merge", "input_ref": "files",
                    "params": {"mode": "concat", "expected_parts": 2,
                               "on_missing_part": "fail"}}],
    "version": 1,
}


def spec(**overrides) -> dict:
    out = copy.deepcopy(BASE_SPEC)
    out.update(copy.deepcopy(overrides))
    return out


@pytest.fixture
def store(pg_store):
    return pg_store


def make_skill(store, *, name="Kỹ năng A", owner=OWNER, tenant=TENANT,
               visibility="personal", org_unit_id=None, skill_type="transform") -> dict:
    return skills.create_skill(
        store, tenant, skill_type=skill_type, name=name, actor_sub=owner,
        visibility=visibility, org_unit_id=org_unit_id)


def make_org_unit(store, *, tenant=TENANT, slug="ke-toan", head_sub="an.boss") -> str:
    unit_id = f"ou_{slug.replace('-', '')}"
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO org_units (id, tenant_id, slug, name, head_sub) "
               "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
            (unit_id, tenant, slug, slug.title(), head_sub))
    return unit_id


# ── Create / read ────────────────────────────────────────────────────────────

class TestCreate:
    def test_new_skill_is_a_personal_draft_owned_by_its_author(self, store):
        row = make_skill(store)
        assert row["status"] == "draft"
        assert row["visibility"] == "personal"
        assert row["owner_sub"] == OWNER
        assert row["skill_id"].startswith("skl_")
        assert row["current_version"] is None

    def test_returns_exactly_the_contract_fields(self, store):
        """The ``Skill`` schema declares ``additionalProperties: false`` — an extra key
        here is a contract break at the API boundary."""
        row = make_skill(store)
        assert set(row) == {
            "skill_id", "skill_type", "name", "description", "owner_sub", "org_unit",
            "visibility", "status", "current_version", "current_version_id",
            "replaced_by", "based_on", "forked_from_version", "created_at",
            "updated_at",
        }

    def test_unknown_skill_type_is_a_validation_error_not_a_fk_crash(self, store):
        with pytest.raises(SkillValidationError, match="unknown skill_type"):
            make_skill(store, skill_type="does_not_exist")

    def test_unknown_org_unit_is_rejected(self, store):
        with pytest.raises(SkillValidationError, match="unknown org_unit_id"):
            make_skill(store, org_unit_id="ou_nope")

    def test_org_unit_of_another_tenant_is_rejected(self, store):
        unit = make_org_unit(store, tenant=OTHER_TENANT, slug="khac")
        with pytest.raises(SkillValidationError):
            make_skill(store, org_unit_id=unit)

    def test_empty_name_is_rejected(self, store):
        with pytest.raises(SkillValidationError, match="name"):
            make_skill(store, name="   ")

    def test_org_unit_is_resolved_into_the_contract_ref(self, store):
        unit = make_org_unit(store)
        row = make_skill(store, org_unit_id=unit)
        assert row["org_unit"] == {"id": unit, "slug": "ke-toan", "name": "Ke-Toan"}


class TestVisibilityScope:
    def test_another_tenant_sees_nothing(self, store):
        row = make_skill(store)
        with pytest.raises(SkillNotFound):
            skills.get_skill(store, OTHER_TENANT, row["skill_id"], actor_sub=OWNER)

    def test_a_stranger_cannot_see_a_personal_skill(self, store):
        row = make_skill(store)
        with pytest.raises(SkillNotFound):
            skills.get_skill(store, TENANT, row["skill_id"], actor_sub=STRANGER)

    def test_a_stranger_sees_a_tenant_wide_skill(self, store):
        row = make_skill(store)
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET visibility='tenant' WHERE id=%s",
                        (row["skill_id"],))
        assert skills.get_skill(store, TENANT, row["skill_id"],
                                actor_sub=STRANGER)["id"] == row["skill_id"]

    def test_department_skill_is_visible_to_the_unit_head_only(self, store):
        unit = make_org_unit(store, head_sub="an.boss")
        row = make_skill(store, org_unit_id=unit)
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET visibility='department' WHERE id=%s",
                        (row["skill_id"],))
        assert skills.get_skill(store, TENANT, row["skill_id"],
                                actor_sub="an.boss")["id"] == row["skill_id"]
        with pytest.raises(SkillNotFound):
            skills.get_skill(store, TENANT, row["skill_id"], actor_sub=STRANGER)

    def test_admin_sees_the_whole_tenant_but_not_another_one(self, store):
        row = make_skill(store)
        assert skills.get_skill(store, TENANT, row["skill_id"], actor_sub=STRANGER,
                                is_admin=True)["id"] == row["skill_id"]
        with pytest.raises(SkillNotFound):
            skills.get_skill(store, OTHER_TENANT, row["skill_id"],
                             actor_sub=STRANGER, is_admin=True)

    def test_a_stranger_cannot_write_someone_elses_skill(self, store):
        row = make_skill(store)
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET visibility='tenant' WHERE id=%s",
                        (row["skill_id"],))
        with pytest.raises(PermissionError):
            skills.get_skill_for_write(store, TENANT, row["skill_id"],
                                       actor_sub=STRANGER)


class TestList:
    def test_page_shape_and_filters(self, store):
        make_skill(store, name="Đối soát MB")
        make_skill(store, name="Tổng hợp doanh thu")
        page = skills.list_skills(store, TENANT, actor_sub=OWNER)
        assert set(page) == {"items", "next_cursor", "has_more"}
        assert page["has_more"] is False
        assert page["next_cursor"] is None
        assert len(page["items"]) == 2

        filtered = skills.list_skills(store, TENANT, actor_sub=OWNER, q="đối soát")
        assert [i["name"] for i in filtered["items"]] == ["Đối soát MB"]

    def test_cursor_walks_every_row_exactly_once(self, store):
        made = {make_skill(store, name=f"KN {i}")["skill_id"] for i in range(5)}
        seen: set[str] = set()
        cursor = None
        for _ in range(10):
            page = skills.list_skills(store, TENANT, actor_sub=OWNER, limit=2,
                                      cursor=cursor)
            seen.update(i["skill_id"] for i in page["items"])
            cursor = page["next_cursor"]
            if not page["has_more"]:
                break
        assert seen == made

    def test_malformed_cursor_is_a_validation_error(self, store):
        with pytest.raises(SkillValidationError, match="cursor"):
            skills.list_skills(store, TENANT, actor_sub=OWNER, cursor="!!not-base64!!")

    def test_wildcards_typed_by_a_user_stay_literal(self, store):
        make_skill(store, name="Báo cáo 100%")
        make_skill(store, name="Báo cáo thường")
        page = skills.list_skills(store, TENANT, actor_sub=OWNER, q="100%")
        assert [i["name"] for i in page["items"]] == ["Báo cáo 100%"]

    def test_usable_only_offers_published_skills_to_the_picker(self, store):
        draft = make_skill(store, name="Nháp")
        published = make_skill(store, name="Đã publish")
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET status='published' WHERE id=%s",
                        (published["skill_id"],))
        page = skills.list_skills(store, TENANT, actor_sub=OWNER, usable_only=True)
        ids = [i["skill_id"] for i in page["items"]]
        assert ids == [published["skill_id"]]
        assert draft["skill_id"] not in ids

    def test_limit_outside_the_bound_is_rejected(self, store):
        with pytest.raises(SkillValidationError, match="limit"):
            skills.list_skills(store, TENANT, actor_sub=OWNER, limit=0)
        with pytest.raises(SkillValidationError, match="limit"):
            skills.list_skills(store, TENANT, actor_sub=OWNER, limit=10_000)

    def test_unknown_status_filter_is_rejected(self, store):
        with pytest.raises(SkillValidationError, match="status"):
            skills.list_skills(store, TENANT, actor_sub=OWNER, status="whatever")


class TestUpdate:
    def test_metadata_patch(self, store):
        row = make_skill(store)
        updated = skills.update_skill(store, TENANT, row["skill_id"],
                                      actor_sub=OWNER, name="Tên mới",
                                      description=" mô tả ")
        assert updated["name"] == "Tên mới"
        assert updated["description"] == "mô tả"

    def test_widening_the_scope_through_a_patch_is_refused(self, store):
        """Sharing beyond personal is the PUBLISH decision (and its approver gate);
        a metadata patch must not be a side door around it."""
        row = make_skill(store)
        with pytest.raises(SkillConflict, match="publish"):
            skills.update_skill(store, TENANT, row["skill_id"], actor_sub=OWNER,
                                visibility="tenant")

    def test_narrowing_the_scope_is_allowed(self, store):
        row = make_skill(store, visibility="tenant")
        assert skills.update_skill(store, TENANT, row["skill_id"], actor_sub=OWNER,
                                   visibility="personal")["visibility"] == "personal"

    def test_empty_patch_is_rejected(self, store):
        row = make_skill(store)
        with pytest.raises(SkillValidationError, match="nothing to update"):
            skills.update_skill(store, TENANT, row["skill_id"], actor_sub=OWNER)

    def test_a_stranger_cannot_patch(self, store):
        row = make_skill(store)
        with pytest.raises((PermissionError, SkillNotFound)):
            skills.update_skill(store, TENANT, row["skill_id"], actor_sub=STRANGER,
                                name="Chiếm")


# ── Versions ─────────────────────────────────────────────────────────────────

class TestVersions:
    def test_first_capture_is_1_0_0(self, store):
        row = make_skill(store)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)
        assert version["version"] == "1.0.0"
        assert version["version_id"].startswith("skv_")
        assert set(version) == {"version_id", "skill_id", "version", "definition_hash",
                                "gate_signature", "changelog", "published_by",
                                "published_at"}
        assert version["gate_signature"] is None

    def test_capture_is_idempotent_by_content(self, store):
        row = make_skill(store)
        first = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                      actor_sub=OWNER)
        again = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                      actor_sub=OWNER)
        assert again["version_id"] == first["version_id"]
        assert len(skills.list_versions(store, TENANT, row["skill_id"],
                                        actor_sub=OWNER)) == 1

    def test_bump_follows_the_diff(self, store):
        row = make_skill(store)
        skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                              actor_sub=OWNER)
        patched = spec()
        patched["operations"][0]["params"]["expected_parts"] = 6
        assert skills.create_version(store, TENANT, row["skill_id"], spec=patched,
                                     actor_sub=OWNER)["version"] == "1.0.1"
        breaking = spec(outputs=[{"name": "other", "type": "table", "schema": {}}])
        breaking["operations"][0]["params"]["expected_parts"] = 7
        assert skills.create_version(store, TENANT, row["skill_id"], spec=breaking,
                                     actor_sub=OWNER)["version"] == "2.0.0"

    def test_an_explicit_bump_cannot_lower_the_floor(self, store):
        row = make_skill(store)
        skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                              actor_sub=OWNER)
        breaking = spec(outputs=[{"name": "other", "type": "table", "schema": {}}])
        # asking for a patch on a breaking change still yields the major floor
        assert skills.create_version(store, TENANT, row["skill_id"], spec=breaking,
                                     actor_sub=OWNER, bump="patch")["version"] == "2.0.0"

    def test_an_explicit_bump_may_raise_the_floor(self, store):
        row = make_skill(store)
        skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                              actor_sub=OWNER)
        patched = spec()
        patched["operations"][0]["params"]["expected_parts"] = 6  # patch floor
        assert skills.create_version(store, TENANT, row["skill_id"], spec=patched,
                                     actor_sub=OWNER, bump="minor")["version"] == "1.1.0"

    def test_an_unknown_bump_is_rejected(self, store):
        row = make_skill(store)
        with pytest.raises(SkillValidationError, match="bump"):
            skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                  actor_sub=OWNER, bump="huge")

    def test_invalid_spec_carries_structured_errors(self, store):
        row = make_skill(store)
        with pytest.raises(SkillValidationError) as caught:
            skills.create_version(store, TENANT, row["skill_id"],
                                  spec={"name": "thiếu hết"}, actor_sub=OWNER)
        assert caught.value.errors, "the canonical validator's findings must survive"

    def test_capture_sends_the_skill_back_to_draft(self, store):
        row = make_skill(store)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)
        skills.mark_tested(store, TENANT, row["skill_id"], version=version["version"],
                           signature=gate_signature(spec()), actor_sub=OWNER)
        edited = spec()
        edited["operations"][0]["params"]["expected_parts"] = 9
        skills.create_version(store, TENANT, row["skill_id"], spec=edited,
                              actor_sub=OWNER)
        assert skills.get_skill(store, TENANT, row["skill_id"],
                                actor_sub=OWNER)["status"] == "draft"

    def test_versions_are_listed_newest_first_by_semver(self, store):
        row = make_skill(store)
        skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                              actor_sub=OWNER)
        with store._conn() as c:
            # Force the 1.10.0 / 1.9.0 pair a string sort gets wrong.
            store._exec(c, "UPDATE skill_versions SET version='1.9.0' WHERE skill_id=%s",
                        (row["skill_id"],))
        bumped = spec()
        bumped["operations"][0]["params"]["expected_parts"] = 3
        skills.create_version(store, TENANT, row["skill_id"], spec=bumped,
                              actor_sub=OWNER)
        with store._conn() as c:
            store._exec(c, "UPDATE skill_versions SET version='1.10.0' "
                           "WHERE skill_id=%s AND version='1.9.1'", (row["skill_id"],))
        listed = [v["version"] for v in skills.list_versions(
            store, TENANT, row["skill_id"], actor_sub=OWNER)]
        assert listed[0] == "1.10.0"

    def test_unknown_version_is_not_found(self, store):
        row = make_skill(store)
        with pytest.raises(SkillNotFound):
            skills.get_version_row(store, TENANT, row["skill_id"], "9.9.9")


class TestTestedGate:
    def _prepared(self, store):
        row = make_skill(store)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)
        return row["skill_id"], version["version"]

    def test_a_matching_signature_opens_the_gate(self, store):
        skill_id, version = self._prepared(store)
        result = skills.mark_tested(store, TENANT, skill_id, version=version,
                                    signature=gate_signature(spec()), actor_sub=OWNER)
        assert result["status"] == "tested"
        stored = skills.get_version_row(store, TENANT, skill_id, version)
        assert stored["gate_signature"] == gate_signature(spec())
        assert skills.get_skill(store, TENANT, skill_id,
                                actor_sub=OWNER)["status"] == "tested"

    def test_a_signature_from_another_chain_is_refused(self, store):
        """The gate is VERIFIED, not trusted: a green verdict for a different
        op-chain must not unlock publish."""
        skill_id, version = self._prepared(store)
        other = spec()
        other["operations"][0]["params"]["expected_parts"] = 99
        with pytest.raises(SkillConflict, match="gate signature"):
            skills.mark_tested(store, TENANT, skill_id, version=version,
                               signature=gate_signature(other), actor_sub=OWNER)
        assert skills.get_version_row(store, TENANT, skill_id,
                                      version)["gate_signature"] is None

    def test_malformed_version_is_rejected(self, store):
        skill_id, _ = self._prepared(store)
        with pytest.raises(SkillValidationError, match="version"):
            skills.mark_tested(store, TENANT, skill_id, version="latest",
                               signature="x", actor_sub=OWNER)


class TestDelete:
    def test_a_never_published_draft_is_deleted(self, store):
        row = make_skill(store)
        skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                              actor_sub=OWNER)
        assert skills.delete_draft(store, TENANT, row["skill_id"],
                                   actor_sub=OWNER)["deleted"] is True
        with pytest.raises(SkillNotFound):
            skills.get_skill(store, TENANT, row["skill_id"], actor_sub=OWNER)

    def test_a_published_skill_is_never_hard_deleted(self, store):
        row = make_skill(store)
        version = skills.create_version(store, TENANT, row["skill_id"], spec=spec(),
                                        actor_sub=OWNER)
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET status='published', "
                           "current_version_id=%s WHERE id=%s",
                        (version["version_id"], row["skill_id"]))
        with pytest.raises(SkillConflict):
            skills.delete_draft(store, TENANT, row["skill_id"], actor_sub=OWNER)
