"""Worker pack contract (spec digital-worker-factory T-1 schema part — R-2, R-13, R-19).

``contracts/schemas/worker-pack.schema.json`` is the ONE pack format. These tests pin:

* both shipped v1 packs still validate (backward compatibility, R-2);
* a v2 worker pack (many workflows, skill steps as ``skill_ref`` + ``params``) and a
  v2 library pack (``skills[]``) validate;
* the shapes that must be rejected are rejected — a v2 step embedding ``skill_spec``
  (R-19), a secret-looking field on an MCP server (packs never carry secrets, R-13),
  a malformed ``skill_id@version`` pin, a v2 pack missing ``schema``, too few intent
  examples (R-7), an unknown token strategy;
* every object in the schema states ``additionalProperties`` explicitly, so the
  generated Python neither drops fields silently nor lets unknown ones through;
* the generated Python client accepts the same documents (producer == consumer).

Pure validation with the real ``jsonschema`` library — no DB, no model.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "contracts" / "schemas"
PACK_SCHEMA = SCHEMA_DIR / "worker-pack.schema.json"
SKILL_SPEC_SCHEMA = SCHEMA_DIR / "skill-spec.schema.json"
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
GENERATED_PY = ROOT / "contracts" / "generated" / "python" / "schemas.py"

V1_PACKS = ("hr-leave-request.json", "device-sample.json")


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    pack, skill = _load(PACK_SCHEMA), _load(SKILL_SPEC_SCHEMA)
    registry = Registry().with_resources(
        (doc["$id"], Resource.from_contents(doc)) for doc in (pack, skill))
    Draft202012Validator.check_schema(pack)
    return Draft202012Validator(pack, registry=registry)


def _library_spec() -> dict[str, Any]:
    return {
        "skill_id": "get_issue", "name": "Đọc ticket", "skill_type": "fetch",
        "inputs": [{"name": "issue_key", "type": "string"}],
        "outputs": [{"name": "issue", "type": "object"}],
        "operations": [{"id": "read", "kind": "fetch", "params": {
            "source": "mcp", "server": "jira-confluence", "tool": "jira_get_issue",
            "arguments": {"issue_key": "${issue_key}"}}}],
        "version": 1,
    }


def _v2_pack() -> dict[str, Any]:
    return {
        "pack_id": "sample-worker", "pack_version": "2.0.0", "schema": 2,
        "tenant_id": "long_chau",
        "deployment": {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]},
        "requested_by": "business.team", "built_by": "factory.team",
        "worker": {"worker_id": "wk_sample_v2", "display_name": "An Mẫu",
                   "owner_sub": "00000000-0000-0000-0000-000000000000",
                   "delegation_level": 3, "version": "1.0.0"},
        "mcp_servers": [{"server_key": "jira-confluence",
                         "token_strategy": "skill_owner_secret",
                         "credential_headers": ["X-Jira-Token", "X-Confluence-Token"],
                         "allow_tools": ["jira_get_issue", "jira_add_comment"]}],
        "workflows": [{
            "id": "wf_sample_triage", "name": "Phân loại mẫu", "version": "1.0.0",
            "status": "published", "source_ref": "Template!Sheet:ROW-1",
            "data_purpose": "Phân loại ticket hỗ trợ", "data_classes": ["order"],
            "intent": {"examples": [f"câu ví dụ {i}" for i in range(8)],
                       "negative_examples": [f"câu âm {i}" for i in range(3)]},
            "triggers": [{"kind": "chat"},
                         {"kind": "schedule", "cron": "0 8 * * *",
                          "time_zone": "Asia/Ho_Chi_Minh"},
                         {"kind": "handoff", "from": "wf_sample_intake"},
                         {"kind": "ticket", "server": "jira-confluence",
                          "tool": "jira_search", "query": "project = SAMPLE",
                          "interval_s": 180}],
            "golden": "golden/sample/triage.jsonl",
            "definition": {
                "tenant_timezone": "Asia/Ho_Chi_Minh",
                "steps": [
                    {"id": "read_ticket", "type": "ai_generated",
                     "skill_ref": {"skill_id": "get_issue", "version": "1.2.0"},
                     "params": {"issue_key": "${ticket.key}"}, "depends_on": []},
                    {"id": "approve", "type": "approval", "depends_on": ["read_ticket"],
                     "approver_role": "ams.lead", "payload": {"summary": "Duyệt"}},
                ]},
        }],
        "intent_labels": ["workflow:wf_sample_triage"],
    }


def _library_pack() -> dict[str, Any]:
    return {
        "pack_id": "library-jira", "pack_version": "1.0.0", "schema": 2,
        "skills": [{
            "skill_id": "get_issue", "version": "1.2.0", "status": "published",
            "owner": "skill.library", "mcp_server": "jira-confluence",
            "tools": ["jira_get_issue"], "credential": "required",
            "delegation_level": "L1",
            "parameters": [{"name": "issue_key", "required": True}],
            "spec": _library_spec(),
        }],
    }


def _errors(validator: Draft202012Validator, doc: dict[str, Any]) -> list[str]:
    return [e.message for e in validator.iter_errors(doc)]


@pytest.mark.parametrize("name", V1_PACKS)
def test_shipped_v1_pack_still_validates(validator, name):
    assert _errors(validator, _load(PACK_DIR / name)) == []


def test_v2_worker_pack_validates(validator):
    assert _errors(validator, _v2_pack()) == []


def test_v2_library_pack_validates(validator):
    assert _errors(validator, _library_pack()) == []


def _embed_skill_spec(doc):
    step = doc["workflows"][0]["definition"]["steps"][0]
    step["config"] = {"skill_spec": _library_spec()}


def _secret_on_server(doc):
    doc["mcp_servers"][0]["token"] = "placeholder-not-a-real-value"


def _bad_pin(doc):
    doc["workflows"][0]["definition"]["steps"][0]["skill_ref"] = {
        "skill_id": "get_issue", "version": "1"}


def _missing_schema(doc):
    doc.pop("schema")


def _few_examples(doc):
    doc["workflows"][0]["intent"]["examples"] = ["chỉ một câu"]


def _unknown_token_strategy(doc):
    doc["mcp_servers"][0]["token_strategy"] = "shared_service_account"


def _ticket_trigger_with_cursor(doc):
    doc["workflows"][0]["triggers"][3]["cursor"] = "2026-10-24T00:00:00Z"


def _ticket_trigger_bad_interval(doc):
    doc["workflows"][0]["triggers"][3]["interval_s"] = 30


def _ticket_trigger_without_query(doc):
    doc["workflows"][0]["triggers"][3].pop("query")


def _malformed_credential_header(doc):
    doc["mcp_servers"][0]["credential_headers"] = ["X Jira Token"]


def _credential_header_with_value(doc):
    doc["mcp_servers"][0]["credential_headers"] = {"X-Jira-Token": "secret"}


def _too_many_credential_headers(doc):
    doc["mcp_servers"][0]["credential_headers"] = [f"X-H{i}" for i in range(5)]


def _base_url_on_v2_server(doc):
    doc["mcp_servers"][0]["base_url"] = "http://mcp-mock.agentos.svc.cluster.local:8000"


def _aegis_server_without_transport(doc):
    doc["mcp_servers"][0]["aegis_server"] = "jira"


def _aegis_server_bad_key(doc):
    doc["mcp_servers"][0].update(transport="aegis", aegis_server="Jira/x")


def _v2_with_v1_workflow(doc):
    doc["workflow"] = {"id": "wf_x", "definition": {"steps": [{"id": "a"}]}}


#: spec hr-07b-econtract-signing-reminder R-21: a pack-level web portal (pack_portals).
_PORTAL = {"source_system": "econtract_fpt_com", "display_name": "eContract FPT",
           "login_url": "https://econtract.fpt.com/app/",
           "success_pattern": "econtract\\.fpt\\.com/app/(?!login)", "entities": ["HNI"]}


def _with_portal(doc, **over):
    doc["portals"] = [{**copy.deepcopy(_PORTAL), **over}]


def _portal_http(doc):
    _with_portal(doc, login_url="http://econtract.fpt.com/app/")


def _portal_bad_slug(doc):
    _with_portal(doc, source_system="eContract-FPT")


def _portal_extra_key(doc):
    _with_portal(doc, base_url="https://econtract.fpt.com/")


def _portal_without_pattern(doc):
    _with_portal(doc)
    doc["portals"][0].pop("success_pattern")


def _portal_empty_name(doc):
    _with_portal(doc, display_name="")


#: Provenance fields of spec wf-readiness R-5 (all optional, fail-soft): a table and a
#: file input say where their sample comes from; `declared_gaps` is the one channel for a
#: gap the pack cannot infer. Owner = a team/role, never a person.
_TABLE = {"name": "reason_codes", "version": "1.0.0", "provenance": "real",
          "owner": "hr.c-and-b", "columns": [{"name": "code", "type": "string"}],
          "rows": [{"code": "D02"}]}
_FILE_INPUT = {"name": "payroll_file", "type": "file", "label": "Tệp lương",
               "required": True, "provenance": "synthetic", "owner": "hr.c-and-b"}
_GAP = {"kind": "structure", "owner": "data_owner",
        "text": "Cấu trúc file thật chưa có — đang dùng mẫu synthetic",
        "ref": "docs/integrations/inside-hr-api-requests.md"}


def _with_provenance(doc):
    doc["tables"] = [copy.deepcopy(_TABLE)]
    doc["workflows"][0]["definition"]["inputs"] = [copy.deepcopy(_FILE_INPUT)]
    doc["workflows"][0]["declared_gaps"] = [copy.deepcopy(_GAP)]


def _table_bogus_provenance(doc):
    _with_provenance(doc)
    doc["tables"][0]["provenance"] = "bogus"


def _table_empty_owner(doc):
    _with_provenance(doc)
    doc["tables"][0]["owner"] = ""


def _file_input_bogus_provenance(doc):
    _with_provenance(doc)
    doc["workflows"][0]["definition"]["inputs"][0]["provenance"] = "guessed"


def _gap_unknown_owner(doc):
    _with_provenance(doc)
    doc["workflows"][0]["declared_gaps"][0]["owner"] = "someone"


def _gap_unknown_kind(doc):
    _with_provenance(doc)
    doc["workflows"][0]["declared_gaps"][0]["kind"] = "wish"


def _gap_without_text(doc):
    _with_provenance(doc)
    doc["workflows"][0]["declared_gaps"][0].pop("text")


def _gap_extra_key(doc):
    _with_provenance(doc)
    doc["workflows"][0]["declared_gaps"][0]["assignee"] = "a person"


INVALID = {
    "v2_step_embeds_skill_spec": _embed_skill_spec,
    "secret_field_on_mcp_server": _secret_on_server,
    "skill_ref_version_not_semver": _bad_pin,
    "v2_pack_without_schema_key": _missing_schema,
    "intent_below_minimum_examples": _few_examples,
    "unknown_token_strategy": _unknown_token_strategy,
    "v2_pack_mixing_v1_workflow": _v2_with_v1_workflow,
    "ticket_trigger_carries_cursor": _ticket_trigger_with_cursor,
    "ticket_trigger_interval_out_of_range": _ticket_trigger_bad_interval,
    "ticket_trigger_without_query": _ticket_trigger_without_query,
    "credential_header_malformed_name": _malformed_credential_header,
    "credential_headers_carry_values": _credential_header_with_value,
    "credential_headers_over_max": _too_many_credential_headers,
    "base_url_on_v2_server": _base_url_on_v2_server,
    "aegis_server_without_transport": _aegis_server_without_transport,
    "aegis_server_outside_key_grammar": _aegis_server_bad_key,
    "table_provenance_outside_enum": _table_bogus_provenance,
    "table_owner_empty": _table_empty_owner,
    "file_input_provenance_outside_enum": _file_input_bogus_provenance,
    "declared_gap_owner_outside_set": _gap_unknown_owner,
    "declared_gap_kind_outside_set": _gap_unknown_kind,
    "declared_gap_without_text": _gap_without_text,
    "declared_gap_extra_key": _gap_extra_key,
    "portal_login_url_not_https": _portal_http,
    "portal_source_system_not_a_slug": _portal_bad_slug,
    "portal_extra_key": _portal_extra_key,
    "portal_without_success_pattern": _portal_without_pattern,
    "portal_empty_display_name": _portal_empty_name,
}


@pytest.mark.parametrize("case", sorted(INVALID))
def test_invalid_v2_pack_is_rejected(validator, case):
    doc = _v2_pack()
    INVALID[case](doc)
    assert _errors(validator, doc), f"{case} should be rejected"


def test_provenance_fields_and_declared_gaps_validate(validator, generated):
    """R-5: a table with `provenance: real` + an owner, a file input with the same two
    fields, and a `declared_gaps[]` entry all validate — in the schema and in the
    generated Python (producer == consumer). Absent stays valid (every shipped pack)."""
    doc = _v2_pack()
    _with_provenance(doc)
    assert _errors(validator, doc) == []
    model = generated.WorkerPack.model_validate(copy.deepcopy(doc))
    dumped = model.model_dump(by_alias=True, exclude_none=True, mode="json")
    assert dumped["tables"][0]["provenance"] == "real"
    assert dumped["tables"][0]["owner"] == "hr.c-and-b"
    assert dumped["workflows"][0]["definition"]["inputs"][0]["provenance"] == "synthetic"
    assert dumped["workflows"][0]["definition"]["inputs"][0]["type"] == "file"
    assert dumped["workflows"][0]["declared_gaps"] == [_GAP]


def test_aegis_server_on_an_aegis_server_validates(validator):
    """access-request-chat-self-service R-21: an aegis server may name the aegis key it is
    served at (``jira-requester-read`` → aegis ``jira``)."""
    doc = _v2_pack()
    doc["mcp_servers"][0].update(transport="aegis", aegis_server="jira")
    assert _errors(validator, doc) == []


def test_pack_portals_validate_in_schema_generated_python_and_loader(validator, generated):
    """hr-07b R-21: a pack-level ``portals[]`` entry validates in the contract, survives the
    generated Python (producer == consumer) and passes the loader's own check; the shipped
    HR pack (which declares one) validates too. The schema's slug pattern IS the loader's."""
    from services.runtime.workforce_seed.pack_portals import SLUG_PATTERN, check_portals

    doc = _v2_pack()
    _with_portal(doc)
    assert _errors(validator, doc) == []
    model = generated.WorkerPack.model_validate(copy.deepcopy(doc))
    dumped = model.model_dump(by_alias=True, exclude_none=True, mode="json")
    assert dumped["portals"] == [_PORTAL]
    assert check_portals(dumped["portals"], "portals")[0]["host"] == "econtract.fpt.com"
    assert _errors(validator, _load(PACK_DIR / "hr-h5-labor-contract-review.json")) == []
    portal_def = _load(PACK_SCHEMA)["$defs"]["WorkerPackPortal"]
    assert portal_def["properties"]["source_system"]["pattern"] == SLUG_PATTERN.pattern


def test_library_skill_needs_a_skill_spec(validator):
    doc = _library_pack()
    doc["skills"][0]["spec"].pop("operations")
    assert _errors(validator, doc)


def test_credential_header_rule_matches_the_hub_rule():
    """One rule, two readers: the schema mirrors ``credential_header_rules`` (the data the
    admin form also reads); the reserved-name check stays in ``check_credential_headers``."""
    from services.runtime.tools.mcp_credentials_resolve import credential_header_rules

    rules = credential_header_rules()
    defs = _load(PACK_SCHEMA)["$defs"]
    headers = defs["WorkerPackV2McpServer"]["properties"]["credential_headers"]
    assert defs["WorkerPackCredentialHeader"]["pattern"] == rules["pattern"]
    assert headers["maxItems"] == rules["max"]


def test_token_strategy_enum_matches_the_db_vocabulary():
    from services.runtime.tools.mcp_schema_ddl import TOKEN_STRATEGIES

    strategies = _load(PACK_SCHEMA)["$defs"]["WorkerPackTokenStrategy"]["enum"]
    assert set(strategies) == set(TOKEN_STRATEGIES)
    assert len(strategies) == len(TOKEN_STRATEGIES)


def test_mail_worker_token_strategy_passes_schema_lint(validator):
    from scripts._pack_lint_checks import check_schema

    pack = _load(PACK_DIR / "mail-worker.json")
    findings = check_schema(pack, SimpleNamespace(validator=validator))
    assert [finding for finding in findings if finding.where.endswith(".token_strategy")] == []


def _walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def test_every_object_states_additional_properties():
    missing = [sorted(n["properties"]) for n in _walk(_load(PACK_SCHEMA))
               if "additionalProperties" not in n]
    assert missing == []


@pytest.fixture(scope="module")
def generated():
    spec = importlib.util.spec_from_file_location("agentos_contracts_dwf_schemas", GENERATED_PY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("doc_name", ["v1_hr", "v1_device", "v2", "library"])
def test_generated_python_accepts_same_documents(generated, doc_name):
    docs = {"v1_hr": lambda: _load(PACK_DIR / V1_PACKS[0]),
            "v1_device": lambda: _load(PACK_DIR / V1_PACKS[1]),
            "v2": _v2_pack, "library": _library_pack}
    model = generated.WorkerPack.model_validate(docs[doc_name]())
    assert model.root.pack_id.root


def test_generated_python_keeps_non_skill_step_fields(generated):
    doc = _v2_pack()
    model = generated.WorkerPack.model_validate(copy.deepcopy(doc))
    dumped = model.model_dump(by_alias=True, exclude_none=True, mode="json")
    approve = dumped["workflows"][0]["definition"]["steps"][1]
    assert approve["approver_role"] == "ams.lead"
    assert dumped["schema"] == 2
