"""Capability Registry projection (spec capability-registry-orchestrator T-4, R-1, R-5).

Claims: the registry is a READ projection over the source tables (no second table),
it lists only what ``intent.context.allowed_labels`` lets the caller be routed to
(deny-by-default, one permission rule), it is tenant-scoped, workers/tools appear only
through a visible workflow/skill, and a shared definition carries its instances.
"""
from __future__ import annotations

import pytest

from services.runtime.capabilities import registry
from services.runtime.intent import context as intent_context
from services.tests._capability_support import (
    OTHER_TENANT, SKILL, SKILL_PRIVATE, STRANGER, TENANT, WF_FOREIGN, WF_PRIVATE,
    WF_SHARED, WF_WORKER, WORKER, Caller, seed_registry,
)


@pytest.fixture
def seeded(pg_conn):
    seed_registry(pg_conn)
    return pg_conn


def _ids(items, kind):
    return sorted(i["id"] for i in items if i["kind"] == kind)


def test_the_caller_sees_only_what_it_may_be_routed_to(seeded):
    items = registry.list_capabilities(seeded, Caller(), tenant_id=TENANT)
    assert _ids(items, "workflow") == sorted([WF_SHARED, WF_WORKER])
    assert WF_PRIVATE not in _ids(items, "workflow")      # another owner's personal row
    assert WF_FOREIGN not in _ids(items, "workflow")      # another tenant


def test_the_filter_is_allowed_labels_itself_not_a_second_rule(seeded, monkeypatch):
    """Drop one label from ``allowed_labels`` ⇒ the item disappears (red if the
    registry ever re-derived visibility on its own)."""
    real = intent_context.allowed_labels

    def narrowed(conn, principal, **kwargs):
        allowed = real(conn, principal, **kwargs)
        keep = tuple(lb for lb in allowed.labels if lb != f"workflow:{WF_SHARED}")
        return intent_context.AllowedLabels(labels=keep, titles=allowed.titles)

    monkeypatch.setattr(intent_context, "allowed_labels", narrowed)
    items = registry.list_capabilities(seeded, Caller(), tenant_id=TENANT)
    assert _ids(items, "workflow") == [WF_WORKER]


def test_a_principal_with_no_allowed_labels_sees_nothing(seeded, monkeypatch):
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    assert registry.list_capabilities(seeded, Caller(), tenant_id=TENANT) == []


def test_the_owner_of_a_personal_workflow_sees_it(seeded):
    items = registry.list_capabilities(seeded, Caller(STRANGER), tenant_id=TENANT)
    assert WF_PRIVATE in _ids(items, "workflow")
    assert WF_WORKER not in _ids(items, "workflow")


def test_tenants_are_isolated(seeded):
    items = registry.list_capabilities(seeded, Caller(tenant_id=OTHER_TENANT),
                                       tenant_id=OTHER_TENANT)
    assert _ids(items, "workflow") == [WF_FOREIGN]
    assert _ids(items, "skill") == [] and _ids(items, "tool") == []
    assert all(i["tenant_id"] == OTHER_TENANT for i in items)


def test_a_workflow_item_carries_its_running_version_and_typed_slots(seeded):
    from services.runtime.workflow_versions._common import definition_hash
    from services.tests._capability_support import definition

    item = next(i for i in registry.list_capabilities(seeded, Caller(), tenant_id=TENANT)
                if i["id"] == WF_SHARED)
    assert item["label"] == f"workflow:{WF_SHARED}"
    assert item["ref"] == f"{WF_SHARED}@1.0.0"
    assert item["version_hash"] == definition_hash(definition(WF_SHARED))
    assert item["inputs"] == [{"name": "period", "type": "date", "required": True},
                              {"name": "note", "type": "text", "required": False}]
    assert item["purpose"] == "Đối soát số liệu thử"
    assert item["owner_sub"] == STRANGER and item["status"] == "published"
    assert item["tools"] == ["inside/leave_balance"]


def test_a_worker_appears_only_through_a_visible_workflow(seeded):
    mine = registry.list_capabilities(seeded, Caller(), tenant_id=TENANT)
    worker = next(i for i in mine if i["kind"] == "worker")
    assert worker["id"] == WORKER and worker["workflows"] == [f"workflow:{WF_WORKER}"]
    assert worker["definition_ref"] == "pack:cap-pack/wk_cap"
    assert worker["instances"] == [{"tenant_id": TENANT, "id": WORKER}]
    theirs = registry.list_capabilities(seeded, Caller(STRANGER), tenant_id=TENANT)
    assert _ids(theirs, "worker") == []


def test_skills_are_filtered_per_row_and_tools_only_through_them(seeded):
    items = registry.list_capabilities(seeded, Caller(), tenant_id=TENANT)
    assert _ids(items, "skill") == [SKILL]               # personal skill of another owner hidden
    skill = next(i for i in items if i["kind"] == "skill")
    assert skill["definition_ref"] == "sk_cap_read" and skill["ref"] == f"{SKILL}@1.0.0"
    assert _ids(items, "tool") == ["inside/leave_balance"]  # unrelated_tool never listed
    tool = next(i for i in items if i["kind"] == "tool")
    assert tool["inputs"] == [{"name": "employee_id", "type": "string", "required": True}]
    assert SKILL_PRIVATE in _ids(registry.list_capabilities(
        seeded, Caller(STRANGER), tenant_id=TENANT), "skill")


def test_a_disabled_or_tenant_denied_tool_is_not_listed(seeded):
    with seeded.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET allow_tools='[]'::jsonb WHERE tenant_id=%s",
                    (TENANT,))
    seeded.commit()
    items = registry.list_capabilities(seeded, Caller(), tenant_id=TENANT)
    assert _ids(items, "tool") == []


def test_kinds_narrow_the_result_and_an_unknown_kind_fails_loud(seeded):
    items = registry.list_capabilities(seeded, Caller(), tenant_id=TENANT, kinds=["skill"])
    assert {i["kind"] for i in items} == {"skill"}
    with pytest.raises(ValueError):
        registry.list_capabilities(seeded, Caller(), tenant_id=TENANT, kinds=["agent"])  # naming-ignore: the v2 kind must be refused


def test_an_unpublished_workflow_leaves_the_registry(seeded):
    with seeded.cursor() as cur:
        cur.execute("UPDATE workflows SET status='deprecated' WHERE id=%s", (WF_SHARED,))
    seeded.commit()
    assert WF_SHARED not in _ids(
        registry.list_capabilities(seeded, Caller(), tenant_id=TENANT), "workflow")


def test_a_row_without_a_version_row_hashes_its_definition(seeded):
    rows = registry.published_workflows(seeded, tenant_id=TENANT, workflow_ids=[WF_SHARED])
    with seeded.cursor() as cur:
        cur.execute("UPDATE workflows SET current_version_id=NULL, version='9.9.9' "
                    "WHERE id=%s", (WF_SHARED,))
    seeded.commit()
    bare = registry.published_workflows(seeded, tenant_id=TENANT, workflow_ids=[WF_SHARED])
    assert registry.running_version(bare[0])["source"] == "row"
    assert registry.running_version(bare[0])["version_hash"] == \
        registry.running_version(rows[0])["version_hash"]
