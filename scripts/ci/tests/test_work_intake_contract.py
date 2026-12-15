#!/usr/bin/env python3
"""Đăng ký Oshin số contract pins (spec work-intake R-6, R-25, R-7 / RV2-2; task T-4).

The OWNERS of the Phiếu 6 RÕ field list and of the ask-back question are the JSON Schemas
``contracts/schemas/work-intake-six-clear.schema.json`` and
``work-intake-ask-back-question.schema.json``. The code generators cannot follow a
cross-file ``$ref`` out of the OpenAPI document, so ``agentos-core.yaml`` restates both.
These tests make the restatement a checked mirror, not a second source: each goes red
when one side moves alone.

Pure-python: no Postgres, no app import. Run:
    .venv/bin/python -m pytest scripts/ci/tests/test_work_intake_contract.py -q -n 0 -p no:cacheprovider
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "contracts" / "openapi" / "agentos-core.yaml"
SCHEMAS = ROOT / "contracts" / "schemas"
SIX = SCHEMAS / "work-intake-six-clear.schema.json"
ASK = SCHEMAS / "work-intake-ask-back-question.schema.json"

#: owner $defs name -> OpenAPI component name (the spec names SixRoField / AskBackQuestion).
_RENAME = {"WorkIntakeSixClearField": "SixRoField"}
_SIX_DEFS = ("WorkIntakeSixClearFieldId", "WorkIntakeSixClearState", "WorkIntakeFlowGroup",
             "WorkIntakeSixClearField")


@pytest.fixture(scope="module")
def components() -> dict:
    return yaml.safe_load(CORE.read_text(encoding="utf-8"))["components"]["schemas"]


def _as_openapi(node):
    """The owner fragment as the OpenAPI mirror must read: JSON-Schema-only keys dropped,
    every ``#/$defs/X`` (local or cross-file) pointed at ``#/components/schemas/X``."""
    if isinstance(node, list):
        return [_as_openapi(x) for x in node]
    if not isinstance(node, dict):
        return node
    out = {k: _as_openapi(v) for k, v in node.items()
           if k not in ("title", "$schema", "$id", "$defs")}
    if "$ref" in out:
        name = out["$ref"].split("#/$defs/", 1)[1]
        out["$ref"] = f"#/components/schemas/{_RENAME.get(name, name)}"
    return out


@pytest.mark.parametrize("def_name", _SIX_DEFS)
def test_six_clear_mirror_equals_owner(components, def_name):
    owner = json.loads(SIX.read_text(encoding="utf-8"))["$defs"][def_name]
    assert components[_RENAME.get(def_name, def_name)] == _as_openapi(owner)


def test_six_clear_root_mirror_equals_owner(components):
    # The owner's ROOT (the form object {fields: [...]}) is mirrored too, not only its $defs.
    owner = json.loads(SIX.read_text(encoding="utf-8"))
    assert components["WorkIntakeSixClear"] == _as_openapi(owner)


def _refs_to(node, target: str, path: str = ""):
    """Yield the path of every node in ``node`` that carries ``$ref: target``."""
    if isinstance(node, dict):
        if node.get("$ref") == target:
            yield path
        for k, v in node.items():
            yield from _refs_to(v, target, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _refs_to(v, target, f"{path}/{i}")


def test_api_uses_only_the_owner_root_shape_of_the_form():
    # P2-1: one shape for Phiếu 6 RÕ. A field may appear only inside the root mirror; every
    # API use of the form (detail.six_ro, the PUT six-clear answer) is the root object, never
    # a bare array of fields.
    doc = yaml.safe_load(CORE.read_text(encoding="utf-8"))
    field_refs = set(_refs_to(doc, "#/components/schemas/SixRoField"))
    assert field_refs == {"/components/schemas/WorkIntakeSixClear/properties/fields/items"}
    root = "#/components/schemas/WorkIntakeSixClear"
    detail = doc["components"]["schemas"]["WorkIntakeDetail"]["properties"]["six_ro"]
    assert detail == {"$ref": root}
    put = doc["paths"]["/work-intake/{intake_id}/six-clear"]["put"]["responses"]["200"]
    assert put["content"]["application/json"]["schema"] == {"$ref": root}


def test_ask_back_question_mirror_equals_owner(components):
    owner = json.loads(ASK.read_text(encoding="utf-8"))
    assert components["AskBackQuestion"] == _as_openapi(owner)


def test_six_clear_has_exactly_the_15_keys_of_the_spec():
    keys = json.loads(SIX.read_text(encoding="utf-8"))["$defs"]["WorkIntakeSixClearFieldId"]["enum"]
    groups = [k.split(".")[0] for k in keys]
    assert len(keys) == len(set(keys)) == 15  # OQ-1: 15, not 13
    assert [groups.count(g) for g in ("problem", "goal", "deadline", "output", "owner",
                                      "budget")] == [4, 3, 2, 2, 3, 1]


def test_teacher_and_pic_accounts_are_set_only_by_the_team_patch(components):
    # RV2-2 / R-7: teacher_sub / pic_sub grant read access, so only the manage PATCH may
    # carry them — never a submitter body (story, answers, create, ...).
    writers = {name for name, schema in components.items()
               if {"teacher_sub", "pic_sub"} & set((schema or {}).get("properties", {}))}
    assert writers == {"WorkIntake", "WorkIntakePatch"}  # WorkIntake = the response row
    assert "teacher_sub" not in json.dumps(components["WorkIntakeStory"])
