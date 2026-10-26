"""Factory GOV2 — data-class LLM guard: personal data runs only on a self-hosted tier.

* ``config_llm.tier_is_self_hosted`` is THE classification (openai_compat + internal host);
* ``data_classes`` classifies a workflow's declared classes (unknown ⇒ personal, fail-closed);
* publish: a personal-data workflow with an LLM step on an external tier is refused by the
  ``set_published`` hook, with a reason, metric and audit; on a self-hosted tier it publishes;
* run: inside a run scope the gateway refuses BEFORE anything is sent; no scope (KB, FAQ
  ``kb_derive``) ⇒ untouched.
"""
from __future__ import annotations

import copy

import pytest

from services.api.config_llm import endpoint_is_internal, tier_is_self_hosted
from services.runtime import data_classes as dc
from services.runtime.ai import llm_data_class_guard as guard
from services.runtime.workflow_versions import PublishRefused, set_published
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    TENANT, fetch, install_library, store, worker_pack_v2,
)

WF = "wf_dwf_lib_main"
LLM_STEP = {"id": "s9_summary", "type": "ai_generated", "title": "Tóm tắt", "depends_on": [],
            "config": {"skill_spec": {"skill_id": "sk_sum", "operations": [
                {"id": "op_sum", "kind": "llm_generate",
                 "params": {"prompt": "Tóm tắt ${x}", "model_tier": "light"}}]}}}


def _external(monkeypatch, tier: str = "LIGHT") -> None:
    monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "anthropic")


def _self_hosted(monkeypatch, tier: str = "LIGHT", url: str = "http://10.1.2.3:8000/v1") -> None:
    monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "openai_compat")
    monkeypatch.setenv(f"LLM_BASE_URL_{tier}", url)


# ── classification ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("url,internal", [
    ("http://localhost:11434/v1", True), ("http://127.0.0.1:8000/v1", True),
    ("http://10.206.1.5:8090/v1", True), ("http://192.168.1.9/v1", True),
    ("http://agentos-vllm.agentos-infra.svc.cluster.local:8000/v1", True),
    ("http://vllm:8000/v1", True), ("http://[::ffff:10.0.0.1]:80/v1", True),
    ("https://mkp-api.fptcloud.com/v1", False), ("https://api.openai.com/v1", False),
    ("http://169.254.169.254/v1", False), ("http://8.8.8.8/v1", False), ("", False),
    ("not a url", False),
])
def test_an_endpoint_is_internal_only_by_the_platform_rule(url, internal):
    assert endpoint_is_internal(url) is internal


def test_a_listed_company_host_counts_as_internal(monkeypatch):
    monkeypatch.setenv("LLM_SELF_HOSTED_HOSTS", "llm.corp-gpu.example, .gpu.example")
    assert endpoint_is_internal("https://llm.corp-gpu.example/v1")
    assert endpoint_is_internal("https://a.gpu.example/v1")
    assert not endpoint_is_internal("https://evilgpu.example/v1")


def test_a_tier_is_self_hosted_only_on_openai_compat_and_an_internal_host(monkeypatch):
    _external(monkeypatch)
    assert not tier_is_self_hosted("light")
    _self_hosted(monkeypatch, url="https://mkp-api.fptcloud.com/v1")
    assert not tier_is_self_hosted("light")  # openai_compat alone is not enough
    _self_hosted(monkeypatch)
    assert tier_is_self_hosted("light")
    monkeypatch.delenv("LLM_PROVIDER_FAQ", raising=False)
    assert not tier_is_self_hosted("faq")  # explicit tier without env: never assumed


def test_an_unknown_class_is_personal_and_business_only_is_not():
    assert dc.personal_classes(["fund_report", "sales_data"]) == []
    assert dc.personal_classes(["fund_report", "brand_new_class"]) == ["brand_new_class"]
    assert dc.category_of(["fund_report", "health_data", "order"]) == dc.SENSITIVE
    assert dc.category_of([]) == dc.UNCLASSIFIED


def test_every_class_the_shipped_packs_declare_is_classified():
    """A class added to a pack must be reviewed here (else it silently lands in personal)."""
    import glob
    import json

    seen: set[str] = set()
    for path in glob.glob("services/runtime/workforce_seed/packs/**/*.json", recursive=True):
        with open(path, encoding="utf-8") as fh:
            pack = json.load(fh)
        workflows = pack.get("workflows") if isinstance(pack, dict) else None
        for wf in workflows if isinstance(workflows, list) else []:
            if isinstance(wf, dict):
                seen.update(wf.get("data_classes") or [])
    assert seen and seen <= set(dc.CLASS_CATEGORY), sorted(seen - set(dc.CLASS_CATEGORY))


# ── publish ──────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _audit_into_the_test_db(request, monkeypatch):
    if "store" in request.fixturenames:
        store = request.getfixturevalue("store")
        monkeypatch.setattr(guard, "_audit_store", lambda: store)


def _seed(store, classes):
    install_library(store)
    pack = worker_pack_v2(second=False)
    pack["workflows"][0]["data_classes"] = classes
    seed_worker_pack(store, pack, tenant_id=TENANT)
    return fetch(store, "SELECT definition_json, data_classes FROM workflows WHERE id=%s",
                 (WF,))[0]


def _publish(store, definition):
    with store._conn() as conn:
        set_published(conn.cursor(), WF, tenant_id=TENANT, definition=definition,
                      actor="t", source="test")


def _refusals(stage: str, tier: str) -> float:
    return guard.REFUSALS.labels(stage=stage, tier=tier)._value.get()


def test_the_loader_writes_the_declared_classes_on_the_workflow_row(store):
    row = _seed(store, ["health_data", "employee_personal_data"])
    assert row["data_classes"] == ["employee_personal_data", "health_data"]
    assert "data_classes" not in row["definition_json"]  # the definition hash is unchanged


def test_publish_refuses_a_personal_workflow_with_an_llm_step_on_an_external_tier(
        store, monkeypatch):
    _external(monkeypatch)
    row = _seed(store, ["health_data"])
    definition = copy.deepcopy(row["definition_json"])
    definition["steps"].append(copy.deepcopy(LLM_STEP))
    before = _refusals("publish", "light")
    with pytest.raises(PublishRefused) as exc:
        _publish(store, definition)
    assert exc.value.reason == guard.HOOK_NAME
    assert "health_data" in str(exc.value) and "s9_summary/op_sum" in str(exc.value)
    assert _refusals("publish", "light") == before + 1
    audit = fetch(store, "SELECT payload_json FROM audit_events WHERE event_type=%s "
                         "ORDER BY id DESC LIMIT 1", (guard.AUDIT_EVENT,))[0]["payload_json"]
    assert audit["stage"] == "publish" and audit["personal_classes"] == ["health_data"]
    assert audit["uses"] == [{"step_id": "s9_summary", "op_id": "op_sum",
                              "kind": "llm_generate", "tier": "light"}]


def test_the_same_workflow_publishes_on_a_self_hosted_tier(store, monkeypatch):
    _self_hosted(monkeypatch)
    row = _seed(store, ["health_data"])
    definition = copy.deepcopy(row["definition_json"])
    definition["steps"].append(copy.deepcopy(LLM_STEP))
    _publish(store, definition)
    assert fetch(store, "SELECT status FROM workflows WHERE id=%s", (WF,))[0]["status"] \
        == "published"


def test_a_business_only_workflow_is_not_this_gates_business(store, monkeypatch):
    _external(monkeypatch)
    row = _seed(store, ["fund_report"])
    definition = copy.deepcopy(row["definition_json"])
    definition["steps"].append(copy.deepcopy(LLM_STEP))
    _publish(store, definition)  # no raise


def test_a_definition_level_declaration_counts_too(store, monkeypatch):
    _external(monkeypatch)
    row = _seed(store, [])
    definition = copy.deepcopy(row["definition_json"])
    definition["steps"].append(copy.deepcopy(LLM_STEP))
    definition["data_classes"] = ["payroll"]
    with pytest.raises(PublishRefused):
        _publish(store, definition)


def test_llm_uses_names_every_llm_op_kind_with_the_gateway_tier(monkeypatch):
    definition = {"steps": [{"id": "a", "config": {"skill_spec": {"operations": [
        {"id": "x", "kind": "extract", "params": {}},
        {"id": "r", "kind": "read_ref", "params": {"content_kind": "document"}},
        {"id": "t", "kind": "read_ref", "params": {"content_kind": "table"}},
        {"id": "m", "kind": "merge", "params": {}}]}}}]}
    assert [(u["op_id"], u["tier"]) for u in guard.llm_uses(definition, None)] == [
        ("x", "standard"), ("r", "vision")]


# ── run time ─────────────────────────────────────────────────────────────────


class _NoNetwork:
    sent = 0


def _service(monkeypatch):
    from services.runtime.ai import llm_service

    def _send(*_a, **_k):
        _NoNetwork.sent += 1
        return "ok", {"input_tokens": 1, "output_tokens": 1}, None

    monkeypatch.setattr(llm_service.LLMService, "_invoke_anthropic", _send)
    monkeypatch.setattr(llm_service.LLMService, "_invoke_openai_compat", _send)
    monkeypatch.setattr(llm_service.LLMService, "_audit", lambda *a, **k: None)
    return llm_service.LLMService(api_key="test")


def test_a_run_of_personal_data_refuses_an_external_call_before_sending(store, monkeypatch):
    _external(monkeypatch)
    svc = _service(monkeypatch)
    sent = _NoNetwork.sent
    before = _refusals("run", "light")
    with guard.scope("run_x", TENANT, WF, ["social_insurance"]):
        with pytest.raises(guard.DataClassTierRefused, match="social_insurance"):
            svc.complete(feature="summary", system_prompt="", user_prompt="hi",
                         model_tier="light")
    assert _NoNetwork.sent == sent  # nothing reached any provider
    assert _refusals("run", "light") == before + 1
    audit = fetch(store, "SELECT tenant_id, payload_json FROM audit_events WHERE event_type=%s",
                  (guard.AUDIT_EVENT,))
    assert [(a["tenant_id"], a["payload_json"]["stage"], a["payload_json"]["tier"])
            for a in audit] == [(TENANT, "run", "light")]


def test_a_run_of_personal_data_calls_a_self_hosted_tier(monkeypatch):
    _self_hosted(monkeypatch)
    svc = _service(monkeypatch)
    with guard.scope("run_x", TENANT, WF, ["social_insurance"]):
        assert svc.complete(feature="summary", system_prompt="", user_prompt="hi",
                            model_tier="light").text == "ok"


def test_outside_a_workflow_run_nothing_changes(monkeypatch):
    """KB chat / FAQ generation (kb_derive, ADR-0084) have no run scope: untouched."""
    _external(monkeypatch)
    svc = _service(monkeypatch)
    assert guard.current_scope() is None
    assert svc.complete(feature="kb_derive", system_prompt="", user_prompt="hi",
                        model_tier="light").text == "ok"


def test_the_step_executor_binds_the_runs_declared_classes(store, monkeypatch):
    row = _seed(store, ["health_data"])
    assert row  # seeded
    run_id = store.create_run(WF, "", {"chain": TENANT}, "/tmp/ws")
    assert guard.run_classes(store, run_id) == (WF, ["health_data"])
    with guard.run_scope(store, run_id, TENANT) as bound:
        assert bound.classes == ("health_data",) and guard.current_scope() is bound
    assert guard.current_scope() is None
    assert guard.run_classes(store, "run_missing") == ("", [])


def test_every_llm_call_of_a_step_runs_inside_the_runs_scope(store, monkeypatch):
    """Wiring: ``execute_skill_spec_step_detailed`` (both engines) opens the run scope."""
    import asyncio

    from services.runtime.specs import interpreter, run_skill_spec_exec

    _seed(store, ["payroll"])
    run_id = store.create_run(WF, "", {"chain": TENANT}, "/tmp/ws")
    seen = []

    async def _run(self, spec, inputs, **kw):
        seen.append(guard.current_scope())
        raise RuntimeError("stop after the scope check")

    monkeypatch.setattr(interpreter.Interpreter, "run_skill_spec", _run)
    with pytest.raises(RuntimeError, match="stop after"):
        asyncio.run(run_skill_spec_exec.execute_skill_spec_step_detailed(
            {"skill_id": "sk", "operations": []}, {}, run_id=run_id, step_id="s1",
            store=store, tenant_id=TENANT))
    assert seen and seen[0].classes == ("payroll",) and seen[0].run_id == run_id


def test_a_correction_rerun_without_persistence_still_binds_the_runs_classes(store,
                                                                            monkeypatch):
    """Senior review 2026-10-25: ``persist=False`` (the correction re-run of a REAL run,
    ``resolution_backend``) passed no store to ``run_scope`` ⇒ no classes ⇒ the tier check
    skipped every LLM call of the re-run."""
    import asyncio

    from services.runtime.specs import interpreter, run_skill_spec_exec

    _seed(store, ["payroll"])
    run_id = store.create_run(WF, "", {"chain": TENANT}, "/tmp/ws")
    seen = []

    async def _run(self, spec, inputs, **kw):
        seen.append(guard.current_scope())
        raise RuntimeError("stop after the scope check")

    monkeypatch.setattr(interpreter.Interpreter, "run_skill_spec", _run)
    with pytest.raises(RuntimeError, match="stop after"):
        asyncio.run(run_skill_spec_exec.execute_skill_spec_step_detailed(
            {"skill_id": "sk", "operations": []}, {}, run_id=run_id, step_id="s1",
            store=store, tenant_id=TENANT, persist=False))
    assert seen and seen[0].classes == ("payroll",)


def test_publish_sees_the_tenants_tier_override(store, monkeypatch):
    """``llm.feature_tier.<feature>`` can move an op to an external tier: publish sees it."""
    from services.runtime.tenant_config_store import set_value

    _self_hosted(monkeypatch, "STANDARD")
    _external(monkeypatch, "LIGHT")
    row = _seed(store, ["health_data"])
    definition = copy.deepcopy(row["definition_json"])
    definition["steps"].append({"id": "s9_x", "type": "ai_generated", "depends_on": [],
                                "config": {"skill_spec": {"operations": [
                                    {"id": "op_x", "kind": "extract", "params": {}}]}}})
    _publish(store, definition)  # extract_fields → standard (self-hosted): allowed
    set_value(store, TENANT, "llm.feature_tier.extract_fields", "light")
    with pytest.raises(PublishRefused, match="tier light"):
        _publish(store, definition)


def test_an_opt_in_feature_counts_its_dedicated_tier():
    uses = guard.llm_uses({"steps": [{"id": "a", "config": {"skill_spec": {"operations": [
        {"id": "g", "kind": "llm_generate", "params": {"prompt": "x", "feature": "kb_derive"}}]}}}]},
        None)
    assert [u["tier"] for u in uses] == ["light", "faq"]


def test_the_guard_is_a_default_publish_gate_in_every_process():
    """No caller (api, worker, seed CLI) can publish without it: ``set_published`` loads it."""
    import subprocess
    import sys
    from pathlib import Path

    code = ("from services.runtime.workflow_versions import published as p; "
            "p._load_default_hooks(); print(','.join(p.pre_publish_hooks()))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parents[2], timeout=120)
    assert guard.HOOK_NAME in out.stdout.strip().split(","), out.stderr[-2000:]
