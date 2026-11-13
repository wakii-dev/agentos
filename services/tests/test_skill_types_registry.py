"""Tests for Worker Type Config Schema Registry (D1/D6)."""
import pytest


#: The platform skill types (TD-0311). All 17 register in skill_types/__init__ — the
#: ONE registration point (#1606); ``extractor`` / ``dataset_sink`` / ``dataset_source``
#: via split-out registrars it calls (file-size guardrail), never as a side effect of
#: importing ``services.runtime.activities``.
EXPECTED_SKILL_TYPES = {
    "form_upload",
    "transform", "fetch", "reconcile", "detect",
    "report", "mapping", "approval", "action", "notify",
    "narrative", "sentinel", "evaluator", "db_insert",
    "extractor", "dataset_sink", "dataset_source",
}


def test_registry_has_17_types():
    from services.runtime.skill_types import list_skill_types
    types = list_skill_types()
    assert len(types) == len(EXPECTED_SKILL_TYPES) == 17
    assert {t["type_id"] for t in types} == EXPECTED_SKILL_TYPES


def test_registry_is_complete_without_importing_activities():
    """#1606: importing ``services.runtime.skill_types`` ALONE must yield all 17 — no
    import-order dependence. A fresh interpreter, so no earlier test's import can mask
    it. RED if a skill_type registers as an import side effect of another package (the
    old ``activities/__init__`` registration gave 15 here)."""
    import json
    import subprocess
    import sys
    from pathlib import Path

    code = (
        "import json, sys\n"
        "import services.runtime.skill_types as st\n"
        "print(json.dumps({'ids': sorted(st._SKILL_TYPES),\n"
        "  'activities_loaded': 'services.runtime.activities' in sys.modules}))\n"
    )
    repo_root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, "-c", code], cwd=repo_root, check=True,
                         capture_output=True, text=True, timeout=120)
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["activities_loaded"] is False, "precondition: activities must not be imported"
    assert set(got["ids"]) == EXPECTED_SKILL_TYPES


def test_handoff_adds_an_op_and_a_step_type_not_a_skill_type():
    """digital-worker-factory T-6 / ADR-0093: ``workflow_call`` is an op of ``action``
    (compiled to step type ``handoff``) — the skill-type count stays 17. RED if the op
    leaves ``action`` or someone registers ``handoff`` as an 18th skill type."""
    from services.runtime.skill_types import list_skill_types, op_family, skill_type_for_op
    from services.runtime.specs.step_vocab import EXECUTABLE_STEP_TYPES

    assert op_family("action") == frozenset({"tool_call", "workflow_call"})
    assert skill_type_for_op("workflow_call") == "action"
    assert "handoff" in EXECUTABLE_STEP_TYPES
    assert "handoff" not in {t["type_id"] for t in list_skill_types()}
    assert len(list_skill_types()) == 17


def test_get_type_returns_schema():
    from services.runtime.skill_types import get_skill_type
    t = get_skill_type("transform")
    assert t["display_name"] == "Chuẩn hoá dữ liệu"
    assert "properties" in t["config_schema"]
    assert "filters" in t["config_schema"]["properties"]


def test_get_config_schema_returns_json_schema():
    from services.runtime.skill_types import get_config_schema
    schema = get_config_schema("reconcile")
    assert schema["type"] == "object"
    assert "tolerance" in schema["properties"]
    assert "classification_rules" in schema["properties"]


def test_get_type_unknown_raises():
    from services.runtime.skill_types import get_skill_type
    with pytest.raises(KeyError, match="not registered"):
        get_skill_type("nonexistent_type")


def test_bi_transformer_requires_config():
    from services.domain.tax_reconciliation.transformers.bi_transformer import BiTransformer
    with pytest.raises(ValueError, match="requires config dict"):
        BiTransformer()


def test_bi_transformer_accepts_config():
    from services.domain.tax_reconciliation.transformers.bi_transformer import BiTransformer
    config = {
        "filters": [{"column": "TenSP", "match": "contains_all", "values": ["test"], "action": "exclude"}],
        "group_columns": ["Col1"],
        "sum_columns": ["Amount"],
        "encoding": "utf-8",
        "separator": ",",
    }
    t = BiTransformer(config=config)
    assert t.filters == config["filters"]
    assert t.group_columns == ["Col1"]
    assert t.encoding == "utf-8"


def test_reconciler_requires_config_or_chain():
    from services.domain.tax_reconciliation.reconciler import TaxReconciler
    with pytest.raises(ValueError, match="requires either config dict or chain"):
        TaxReconciler()


def test_reconciler_accepts_config_dict():
    from services.domain.tax_reconciliation.reconciler import TaxReconciler
    config = {
        "DS_KyHieuHD": {"integrated_suffixes": ["MDA"], "portal_suffixes": ["MDC"]},
        "tolerance": {"CL_DT": 50, "CL_VAT": 50, "CL_TT": 50},
    }
    r = TaxReconciler(config=config)
    assert r.config["tolerance"]["CL_DT"] == 50


def test_workflow_step_has_config_field():
    from services.runtime.dsl import WorkflowStep
    step = WorkflowStep(
        id="test_step",
        type="transform",
        config={"filters": [], "encoding": "utf-8"},
    )
    assert step.config == {"filters": [], "encoding": "utf-8"}


def test_workflow_step_config_defaults_empty():
    from services.runtime.dsl import WorkflowStep
    step = WorkflowStep(id="test_step", type="transform")
    assert step.config == {}


@pytest.fixture
def api_client(pg_store):
    """Create test client with dev auth, backed by the real-PG ``pg_store``."""
    import os
    from unittest.mock import patch
    with patch.dict(os.environ, {"AGENTOS_DB_URL": pg_store.dsn,
                                  "AGENTOS_DEV_AUTH": "1"}, clear=False):
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        # Bind the app singleton to the fixture's isolated PgStore (same cloned DB).
        app_mod._store = pg_store
        from fastapi.testclient import TestClient
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
        token = resp.json().get("access_token", "")
        c.headers["Authorization"] = f"Bearer {token}"
        return c


def test_api_list_skill_types(api_client):
    resp = api_client.get("/skill-types")
    assert resp.status_code == 200
    data = resp.json()
    assert {t["type_id"] for t in data} == EXPECTED_SKILL_TYPES
    assert all("config_schema" in t for t in data)


def test_api_get_config_schema(api_client):
    resp = api_client.get("/skill-types/transform/config-schema")
    assert resp.status_code == 200
    schema = resp.json()
    assert schema["type"] == "object"
    assert "filters" in schema["properties"]


def test_api_get_config_schema_404(api_client):
    resp = api_client.get("/skill-types/nonexistent/config-schema")
    assert resp.status_code == 404


# ── CASAN WS 1.5 — Delegation Level Tests ────────────────────────────────────


def test_delegation_level_has_six_members():
    from services.runtime.skill_types import DelegationLevel
    assert len(list(DelegationLevel)) == 6


def test_all_registered_types_have_delegation_level():
    from services.runtime.skill_types import DelegationLevel, list_skill_types
    for t in list_skill_types():
        assert "delegation_level" in t
        assert isinstance(t["delegation_level"], DelegationLevel)


def test_l3_and_above_require_human_default_true():
    from services.runtime.workers.delegation_hint import requires_human_approval
    # L0-L2 should NOT require human approval
    assert requires_human_approval("fetch") is False
    assert requires_human_approval("detect") is False
    assert requires_human_approval("mapping") is False
    assert requires_human_approval("reconcile") is False
    # L3+ SHOULD require human approval
    assert requires_human_approval("transform") is True
    assert requires_human_approval("report") is True
    assert requires_human_approval("action") is True
    assert requires_human_approval("sentinel") is True
    assert requires_human_approval("evaluator") is True


def test_get_delegation_level_returns_correct_values():
    from services.runtime.skill_types import DelegationLevel, get_delegation_level
    assert get_delegation_level("fetch") == DelegationLevel.L0
    assert get_delegation_level("narrative") == DelegationLevel.L1
    assert get_delegation_level("reconcile") == DelegationLevel.L2
    assert get_delegation_level("transform") == DelegationLevel.L3
    assert get_delegation_level("sentinel") == DelegationLevel.L4
