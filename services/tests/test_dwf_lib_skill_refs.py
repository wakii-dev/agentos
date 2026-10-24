"""Factory T-0a / R-19 / R-20 — a workflow step USES a library definition.

Real PostgreSQL, real loader: the library pack installs definitions; a worker pack
references ``skill_id@version`` + params; publish records ``skill_refs`` and
``skills/dependents`` finds the usage. Red when skill_refs stop being written,
when params can change the op-chain, or when a deprecated definition can be bound.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.skills import dependents, lifecycle
from services.runtime.workflow_versions import PublishRefused
from services.runtime.workflow_versions.publish import derive_skill_refs
from services.runtime.workforce_seed import PackValidationError, seed_worker_pack
from services.runtime.workforce_seed.skill_library import library_row_id
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    LIB_SKILL, MAINTAINER, OTHER_TENANT, TENANT, WRITE_SKILL, fetch, install_library,
    library_pack, library_spec, store, worker_pack_v2,
)

ROW = library_row_id(LIB_SKILL, TENANT)


def _install_library(store, **kw):
    return install_library(store, **kw)


def test_one_definition_lands_in_every_tenant_with_the_same_id_version_and_hash(store):
    summary = _install_library(store, tenants=(TENANT, OTHER_TENANT))
    assert [i["tenant_id"] for i in summary["instances"]] == [TENANT, OTHER_TENANT]
    rows = fetch(store, "SELECT s.id, s.tenant_id, s.visibility, s.status, v.version, "
                        "v.definition_hash, v.spec_json->>'skill_id' AS logical "
                        "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                        "WHERE v.spec_json->>'skill_id' = %s ORDER BY s.tenant_id",
                 (LIB_SKILL,))
    assert {r["tenant_id"] for r in rows} == {TENANT, OTHER_TENANT}
    assert len({r["definition_hash"] for r in rows}) == 1
    assert {(r["logical"], r["version"], r["visibility"], r["status"]) for r in rows} == {
        (LIB_SKILL, "1.0.0", "ho", "published")}


def test_library_install_is_idempotent(store):
    first = _install_library(store)
    second = _install_library(store)
    assert first["instances"][0]["skills"] == second["instances"][0]["skills"]
    assert second["instances"][0]["published"] == []  # nothing new to publish
    assert len(fetch(store, "SELECT 1 FROM skill_versions WHERE skill_id=%s", (ROW,))) == 1


def test_without_a_maintainer_the_definition_stays_tested_and_cannot_be_bound(store):
    install_library(store, publish=False)  # trial passed, no maintainer review
    assert fetch(store, "SELECT status FROM skills WHERE id=%s", (ROW,))[0]["status"] == "tested"
    with pytest.raises(PackValidationError, match="not a published definition"):
        seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)


def test_publish_records_skill_refs_and_dependents_find_the_usage(store):
    _install_library(store)
    summary = seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)
    assert summary["skill_refs"] == 4  # 2 workflows × (read + write usage)
    refs = fetch(store, "SELECT workflow_id, skill_refs FROM workflow_versions "
                        "WHERE workflow_id LIKE 'wf_dwf_lib_%%' ORDER BY workflow_id")
    write_row = library_row_id(WRITE_SKILL, TENANT)
    assert [r["skill_refs"] for r in refs] == [[
        {"skill_id": ROW, "version": "1.0.0", "ref": f"{LIB_SKILL}@1.0.0"},
        {"skill_id": write_row, "version": "1.0.0", "ref": f"{WRITE_SKILL}@1.0.0"}]] * 2
    users = {d["workflow_id"] for d in dependents.skill_dependents(store, TENANT, ROW)}
    assert users == {"wf_dwf_lib_main", "wf_dwf_lib_second"}


def test_params_fill_declared_inputs_and_the_step_compiles_to_the_mcp_call(store):
    _install_library(store)
    seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)
    definition = fetch(store, "SELECT definition_json FROM workflows WHERE id=%s",
                       ("wf_dwf_lib_main",))[0]["definition_json"]
    step = definition["steps"][0]
    assert step["activity"] == "mcp_call" and step["inputs"]["tool"] == "leave_balance"
    assert step["inputs"]["arguments"] == {"employee_id": "${initiator}"}


def test_a_param_that_is_not_a_declared_input_is_refused(store):
    _install_library(store)
    with pytest.raises(PackValidationError, match="not inputs declared"):
        seed_worker_pack(store, worker_pack_v2(params={"tool": "drop_everything"}),
                         tenant_id=TENANT)


def test_a_deprecated_definition_blocks_new_use_but_not_an_installed_one(store):
    _install_library(store)
    seed_worker_pack(store, worker_pack_v2(second=False), tenant_id=TENANT)
    lifecycle.deprecate_skill(store, TENANT, ROW, reason="thay bằng bản mới",
                              actor_sub=MAINTAINER, is_admin=True)
    # the same installed version re-seeds (old usage keeps running) …
    seed_worker_pack(store, worker_pack_v2(second=False), tenant_id=TENANT)
    # … a NEW usage is refused
    with pytest.raises(PackValidationError, match="deprecated"):
        seed_worker_pack(store, worker_pack_v2(second=False, wf_suffix="_new"),
                         tenant_id=TENANT)


def test_same_version_with_a_different_definition_is_refused(store):
    _install_library(store)
    edited = library_spec()
    edited["mission"] = "Một mô tả khác."
    with pytest.raises(PackValidationError, match="DIFFERENT definition"):
        seed_worker_pack(store, library_pack(spec=edited), owner_sub=MAINTAINER)


def test_a_breaking_change_needs_a_new_skill_id(store):
    _install_library(store)
    with pytest.raises(PackValidationError, match="NEW skill_id"):
        seed_worker_pack(store, library_pack(version="1.1.0",
                                             spec=library_spec(inputs_type="integer")),
                         owner_sub=MAINTAINER)


def test_a_compatible_new_version_publishes_and_offers_the_upgrade(store):
    _install_library(store)
    seed_worker_pack(store, worker_pack_v2(second=False), tenant_id=TENANT)
    spec = library_spec()
    spec["operations"][0]["description"] = "Đọc qua MCP (bản vá)."
    install_library(store, version="1.0.1", spec=spec)
    proposals = dependents.open_proposals(store, TENANT, dep_id=ROW)
    assert [(p["target_id"], p["from_version"], p["to_version"]) for p in proposals] == [
        ("wf_dwf_lib_main", "1.0.0", "1.0.1")]


def test_every_publish_derives_skill_refs_from_the_definition():
    definition = {"steps": [
        {"id": "a", "config": {"skill_ref": {"skill_id": LIB_SKILL, "version": "1.0.0",
                                             "row_id": ROW}}},
        {"id": "b", "type": "approval"}]}
    assert derive_skill_refs(definition) == [
        {"skill_id": ROW, "version": "1.0.0", "ref": f"{LIB_SKILL}@1.0.0"}]


def test_a_malformed_skill_ref_refuses_the_publish():
    broken = {"steps": [{"id": "a", "config": {"skill_ref": {"skill_id": LIB_SKILL}}}]}
    with pytest.raises(PublishRefused) as exc:
        derive_skill_refs(broken)
    assert exc.value.reason == "skill_ref_malformed"


def test_a_step_cannot_both_reference_and_embed(store):
    _install_library(store)
    pack = worker_pack_v2(second=False)
    pack["workflows"][0]["definition"]["steps"][0]["config"] = {
        "skill_spec": copy.deepcopy(library_spec())}
    with pytest.raises(PackValidationError, match="not both"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_a_definition_without_a_recorded_trial_is_never_published(store):
    """The pack never claims a passed trial: without ``mark_tested`` the maintainer
    seed leaves the definition a draft (and nothing can bind to it)."""
    install_library(store, tested=False)
    seed_worker_pack(store, library_pack(), maintainer_sub=MAINTAINER)
    assert fetch(store, "SELECT status FROM skills WHERE id=%s", (ROW,))[0]["status"] == "draft"


def test_a_pack_cannot_deprecate_a_definition(store):
    pack = library_pack()
    pack["skills"][0]["status"] = "deprecated"
    with pytest.raises(PackValidationError, match="deprecate_skill"):
        seed_worker_pack(store, pack)


def test_entry_declarations_must_match_the_spec(store):
    pack = library_pack()
    pack["skills"][0]["tools"] = ["something_else"]
    with pytest.raises(PackValidationError, match="not the tools"):
        seed_worker_pack(store, pack)


def test_the_loader_shapes_validate_against_the_worker_pack_contract():
    """Boundary shape: what this slice's loader consumes is exactly what A-schema's
    ``contracts/schemas/worker-pack.schema.json`` admits (library + v2 worker)."""
    import json
    from pathlib import Path

    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    schemas = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
    pack_schema = json.loads((schemas / "worker-pack.schema.json").read_text())
    skill_schema = json.loads((schemas / "skill-spec.schema.json").read_text())
    registry = Registry().with_resources(
        (doc["$id"], Resource.from_contents(doc)) for doc in (pack_schema, skill_schema))
    validator = Draft202012Validator(pack_schema, registry=registry)
    for document in (library_pack(), worker_pack_v2()):
        errors = sorted(validator.iter_errors(document), key=lambda e: list(e.path))
        assert errors == [], [f"{list(e.path)}: {e.message[:120]}" for e in errors]
