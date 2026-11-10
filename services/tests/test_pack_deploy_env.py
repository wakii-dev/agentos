"""#1852 — ``${deploy.env}``: a pack reads the deployment environment as DATA (pure)."""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed import pack_deploy
from services.runtime.workforce_seed.pack_v2 import PackShapeError


def _pack(expr: str, trigger_query: str | None = None) -> dict:
    wf = {"id": "wf_x", "definition": {"workflow_id": "wf_x",
                                       "steps": [{"id": "s1", "expr": expr}]}}
    if trigger_query is not None:
        wf["triggers"] = [{"kind": "ticket", "server": "jira", "tool": "jira_search",
                          "query": trigger_query}]
    return {"pack_id": "p", "worker": {"worker_id": "w"}, "workflows": [wf]}


@pytest.mark.parametrize("raw,tier", [
    ("ci", "ci"), (" CI ", "ci"), ("prod", "production"), ("production", "production"),
    ("uat", "staging"), ("staging", "staging"), ("dev", "development"),
])
def test_deploy_params_uses_the_one_tier_vocabulary(raw, tier):
    assert pack_deploy.deploy_params(raw) == {"env": tier}


@pytest.mark.parametrize("raw", ["producton", "", None])
def test_unknown_environment_binds_the_unknown_tier(raw):
    """Stage 2 (#1852): an unrecognised AGENTOS_ENVIRONMENT binds ``unknown`` — never
    another tier; the pack's own data decides (no ``unknown`` registry row ⇒ fail loud)."""
    assert pack_deploy.deploy_params(raw) == {"env": "unknown"}


def test_deploy_view_binds_definition_and_triggers_without_mutating():
    pack = _pack("r['env'] == '${deploy.env}'", "project = X AND env = ${deploy.env}")
    view = pack_deploy.deploy_view(pack, {"env": "production"})
    wf = view["workflows"][0]
    assert wf["definition"]["steps"][0]["expr"] == "r['env'] == 'production'"
    assert wf["triggers"][0]["query"] == "project = X AND env = production"
    assert "${deploy.env}" in pack["workflows"][0]["definition"]["steps"][0]["expr"]


def test_deploy_view_same_pack_differs_per_deployment():
    pack = _pack("'${deploy.env}'")
    ci = pack_deploy.deploy_view(pack, pack_deploy.deploy_params("ci"))
    prod = pack_deploy.deploy_view(pack, pack_deploy.deploy_params("production"))
    assert ci["workflows"][0]["definition"]["steps"][0]["expr"] == "'ci'"
    assert prod["workflows"][0]["definition"]["steps"][0]["expr"] == "'production'"


def test_pack_without_reference_is_returned_as_is():
    pack = _pack("'${tenant.log_env}'")
    assert pack_deploy.deploy_view(pack, {}) is pack


def test_reference_in_unknown_environment_binds_unknown():
    view = pack_deploy.deploy_view(_pack("'${deploy.env}'"), pack_deploy.deploy_params("typo"))
    assert view["workflows"][0]["definition"]["steps"][0]["expr"] == "'unknown'"


def test_a_missing_parameter_value_fails_loud():
    with pytest.raises(PackShapeError, match="has no value"):
        pack_deploy.deploy_view(_pack("'${deploy.env}'"), {})


def test_unknown_parameter_name_refused_at_load():
    pack_deploy.check_deploy_refs(_pack("'${deploy.env}'"))
    with pytest.raises(PackShapeError, match="unknown deployment parameter"):
        pack_deploy.check_deploy_refs(_pack("'${deploy.region}'"))


def test_current_deploy_params_reads_the_config_owner(monkeypatch):
    monkeypatch.setenv("AGENTOS_ENVIRONMENT", "ci")
    assert pack_deploy.current_deploy_params() == {"env": "ci"}
    monkeypatch.setenv("AGENTOS_ENVIRONMENT", "prod")
    assert pack_deploy.current_deploy_params() == {"env": "production"}


def test_deploy_view_returns_a_library_pack_unchanged():
    """#1864: seed_worker_pack binds ${deploy.*} for EVERY pack before branching on its
    kind; a library pack has no workflows, so deploy_view must not ask for them (on CI a
    changed library failed to sync with 'a worker pack needs workflows')."""
    from services.runtime.workforce_seed import pack_deploy

    library = {"pack_id": "library-x", "pack_version": "1.0.0", "schema": 2,
               "skills": [{"skill_id": "s", "version": "1.0.0"}]}
    assert pack_deploy.deploy_view(library, {"env": "ci"}) is library
