"""Factory T-0b / R-20 — library review and the deprecate → upgrade-proposal flow.

* publishing a shared library definition (visibility ``ho``) without a
  skill-library maintainer review is a 409 (``SkillConflict``);
* deprecating a definition with a replacement offers EVERY workflow that uses it
  one upgrade proposal; old usages keep their pin.
"""
from __future__ import annotations

import pytest

from services.api._skill_permissions import SKILL_PERMISSIONS
from services.runtime.skills import SkillConflict, dependents, lifecycle
from services.runtime.workforce_seed import seed_worker_pack
from services.runtime.workforce_seed.skill_library import library_row_id
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    LIB_SKILL, MAINTAINER, TENANT, fetch, install_library, store, worker_pack_v2,
)

ROW = library_row_id(LIB_SKILL, TENANT)


def test_a_library_definition_needs_the_maintainer_review(store):
    install_library(store, publish=False)  # trial passed, not published
    with pytest.raises(SkillConflict, match="maintainer"):
        lifecycle.publish_skill(store, TENANT, ROW, version="1.0.0", actor_sub="builder.x",
                                visibility="ho", is_admin=True, is_approver=True)
    out = lifecycle.publish_skill(store, TENANT, ROW, version="1.0.0", actor_sub=MAINTAINER,
                                  visibility="ho", is_admin=True, is_approver=True,
                                  is_library_maintainer=True)
    assert out["status"] == "published"


def test_the_review_permission_is_admin_floor_by_default():
    spec = SKILL_PERMISSIONS["skill.library.publish"]
    assert spec.admin_floor and spec.roles == ("platform.admin",) and not spec.open_to_all


def _replacement(store) -> str:
    """A second published library definition to point the deprecation at."""
    install_library(store, skill_id="sk_demo_read_balance_v2")
    return library_row_id("sk_demo_read_balance_v2", TENANT)


def test_deprecate_offers_one_proposal_per_workflow_that_uses_it(store):
    install_library(store)
    seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)  # 2 workflows use it
    replacement = _replacement(store)
    out = lifecycle.deprecate_skill(store, TENANT, ROW, reason="có bản thay thế",
                                    actor_sub=MAINTAINER, replaced_by=replacement,
                                    is_admin=True)
    proposals = dependents.open_proposals(store, TENANT, dep_id=ROW)
    assert sorted(p["target_id"] for p in proposals) == ["wf_dwf_lib_main",
                                                         "wf_dwf_lib_second"]
    assert {p["to_version"] for p in proposals} == {f"{replacement}@1.0.0"}
    assert len(out["upgrade_proposals"]) == 2
    # idempotent: deprecating again does not duplicate the offers
    lifecycle.deprecate_skill(store, TENANT, ROW, reason="lần nữa", actor_sub=MAINTAINER,
                              replaced_by=replacement, is_admin=True)
    assert len(dependents.open_proposals(store, TENANT, dep_id=ROW)) == 2
    # old usages keep their pin
    pins = fetch(store, "SELECT skill_refs FROM workflow_versions WHERE workflow_id=%s",
                 ("wf_dwf_lib_main",))
    assert pins[0]["skill_refs"][0]["skill_id"] == ROW


def test_deprecate_without_a_replacement_offers_nothing(store):
    install_library(store)
    seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)
    out = lifecycle.deprecate_skill(store, TENANT, ROW, reason="ngừng dùng",
                                    actor_sub=MAINTAINER, is_admin=True)
    assert out["upgrade_proposals"] == []
