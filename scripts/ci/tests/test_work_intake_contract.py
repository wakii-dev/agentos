#!/usr/bin/env python3
"""Đăng ký Oshin số contract pins (spec work-intake R-6, R-25, R-7 / RV2-2; task T-4).

The OWNERS of the Phiếu 6 RÕ field list and of the ask-back question are the JSON Schemas
``contracts/schemas/work-intake-six-clear.schema.json`` and
``work-intake-ask-back-question.schema.json``; the story shape is owned by
``services/runtime/work_intake/story_schema.py`` and published (dumped) as
``work-intake-story.schema.json`` (decision D-ONE SOURCE; the dump itself is pinned by
``services/tests/test_contracts_owned_dumps.py``). The code generators cannot follow a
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
STORY = SCHEMAS / "work-intake-story.schema.json"  # a dump of story_schema.py (dump-owned.py)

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
    result = put["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    assert doc["components"]["schemas"][result]["properties"]["six_ro"] == {"$ref": root}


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


# ── story (D-ONE SOURCE) and the round-2 decisions D2/D4/D5/D6/D9 ────────────────────────

def _story_owner() -> dict:
    return json.loads(STORY.read_text(encoding="utf-8"))


def test_story_root_mirror_equals_owner(components):
    # The OpenAPI WorkIntakeStory was an open `additionalProperties: true` placeholder; the
    # FE types must come from the real closed shape, so the mirror is pinned to the owner.
    assert components["WorkIntakeStory"] == _as_openapi(_story_owner())


@pytest.mark.parametrize("def_name", sorted(json.loads(
    STORY.read_text(encoding="utf-8"))["$defs"]))
def test_story_defs_mirror_equals_owner(components, def_name):
    assert components[def_name] == _as_openapi(_story_owner()["$defs"][def_name])


def test_story_published_file_is_the_dump_of_its_owner():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_wi_story_schema", ROOT / "services" / "runtime" / "work_intake" / "story_schema.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert _story_owner() == module.story_schema()


def test_settings_publish_the_eleven_places_and_typed_checklist_keys(components):
    # D2: where_vocab carries the 11 step places of the story ("other" = "Khác"); D3: the
    # checklist keys are the owner's enum, so the FE cannot drift (volume_n vs volume_count).
    where = components["WorkIntakeSettings"]["properties"]["where_vocab"]["items"]
    assert where == {"$ref": "#/components/schemas/WorkIntakeStepWhere"}
    places = _story_owner()["$defs"]["WorkIntakeStepWhere"]["enum"]
    assert len(places) == 11 and places[-1] == "other"
    key = components["WorkIntakeChecklistItem"]["properties"]["key"]
    assert key == {"$ref": "#/components/schemas/WorkIntakeChecklistKey"}


def test_settings_publish_the_approve_lanes(components):
    # D37 (review-s3 F-3): the approve form reads `approve_lanes` (work_intake.APPROVE_LANES);
    # required, typed by the lane enum, next to `lanes` (filters, display).
    settings = components["WorkIntakeSettings"]
    assert "approve_lanes" in settings["required"] and "lanes" in settings["required"]
    assert settings["properties"]["approve_lanes"]["items"] == {
        "$ref": "#/components/schemas/WorkIntakeLane"}


def test_settings_publish_the_teach_bridge_flag(components):
    # D43 (T-33): the Portal hides "Bắt đầu dạy việc" from this required boolean (default false).
    settings = components["WorkIntakeSettings"]
    assert "teach_bridge_enabled" in settings["required"]
    prop = settings["properties"]["teach_bridge_enabled"]
    assert prop["type"] == "boolean" and "D43" in prop["description"]


def test_story_put_carries_title_and_workplace_mode(components):
    # D4: {story, title?, workplace_mode?, workplace_chain?, expected_revision} (chain: #3322).
    put = components["WorkIntakeStoryPut"]
    assert set(put["properties"]) == {"story", "title", "workplace_mode", "workplace_chain",
                                      "expected_revision"}
    assert put["required"] == ["story", "expected_revision"]
    assert put["properties"]["workplace_mode"] == {
        "$ref": "#/components/schemas/WorkIntakeWorkplaceMode"}


def test_missing_file_notes_is_one_object_keyed_by_step(components):
    # D6: {step_key: note}, the same shape where it is read and where it is written.
    ref = {"$ref": "#/components/schemas/WorkIntakeMissingFileNotes"}
    assert components["WorkIntakeAskBack"]["properties"]["missing_file_notes"] == ref
    assert components["WorkIntakeAnswersPut"]["properties"]["missing_file_notes"] == ref
    notes = components["WorkIntakeMissingFileNotes"]
    step_key = _story_owner()["$defs"]["WorkIntakeStoryStep"]["properties"]["key"]["pattern"]
    assert notes["type"] == "object" and notes["propertyNames"]["pattern"] == step_key
    assert notes["additionalProperties"]["type"] == "string"


def _resolve(doc: dict, schema: dict) -> dict:
    while "$ref" in schema:
        schema = doc["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    return schema


def test_every_revision_write_returns_the_new_revision():
    # D5: a write guarded by expected_revision (and the owner reply, which moves need_info
    # back to triaging) answers with the new revision — the WorkIntake row, or a result
    # object carrying `revision` / `intake`.
    doc = yaml.safe_load(CORE.read_text(encoding="utf-8"))
    checked = []
    for path, item in doc["paths"].items():
        if not path.startswith("/work-intake"):
            continue
        for method, op in item.items():
            if method not in ("post", "put", "patch") or "requestBody" not in op:
                continue
            body = next(iter(op["requestBody"]["content"].values()))["schema"]
            if "expected_revision" not in _resolve(doc, body).get("properties", {}) \
                    and op["operationId"] != "create_work_intake_reply":
                continue
            ok = next(r for code, r in op["responses"].items() if str(code).startswith("2"))
            schema = next(iter(ok["content"].values()))["schema"]
            props = _resolve(doc, schema).get("properties", {})
            assert "revision" in props or props.get("intake") == {
                "$ref": "#/components/schemas/WorkIntake"}, (path, method)
            checked.append(op["operationId"])
    assert {"put_work_intake_story", "put_work_intake_answers", "put_work_intake_six_clear",
            "ask_work_intake", "submit_work_intake", "create_work_intake_reply"} <= set(checked)


def test_the_file_doors_bump_and_return_the_revision():
    # D34 (review N-1): a file is part of the ticket — upload answers {attachments, revision},
    # delete answers {revision} (no more 204), so a stale PUT /story after a file is a 409.
    doc = yaml.safe_load(CORE.read_text(encoding="utf-8"))
    upload = doc["paths"]["/work-intake/{intake_id}/attachments"]["post"]["responses"]
    delete = doc["paths"]["/work-intake/{intake_id}/attachments/{attachment_id}"]["delete"]
    assert "204" not in delete["responses"]
    up = _resolve(doc, upload["201"]["content"]["application/json"]["schema"])
    gone = _resolve(doc, delete["responses"]["200"]["content"]["application/json"]["schema"])
    assert up["required"] == ["attachments", "revision"]
    assert up["properties"]["attachments"]["items"] == {
        "$ref": "#/components/schemas/WorkIntakeAttachment"}
    assert gone["required"] == ["revision"] and set(gone["properties"]) == {"revision"}
    for result in (up, gone):
        assert result["properties"]["revision"] == {"type": "integer", "minimum": 1}


def test_allow_other_means_the_last_option_is_the_open_one(components):
    # D9: one meaning in the owner and its mirror (the bank and T-17 follow it).
    owner = json.loads(ASK.read_text(encoding="utf-8"))["properties"]
    for props in (owner, components["AskBackQuestion"]["properties"]):
        assert "LAST option" in props["allow_other"]["description"]
        assert "LAST option" in props["options"]["description"]


def _vocab():
    """``migrations/_status_vocab.py`` (stdlib-only: loaded by path, no app import) — the
    owner of every DB CHECK vocabulary."""
    import importlib.util

    path = ROOT / "services" / "runtime" / "migrations" / "_status_vocab.py"
    spec = importlib.util.spec_from_file_location("_wi_status_vocab", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


#: (table, column) of the owner → the OpenAPI enum that publishes it (``None`` = the column
#: is not on the wire). Every column of the work-intake tables must be classified here.
_VOCAB_ON_WIRE = {
    ("work_intake", "workplace_mode"): ("WorkIntakeWorkplaceMode",),
    ("work_intake", "status"): ("WorkIntakeStatus",),
    ("work_intake", "lane"): ("WorkIntakeLane",),
    ("work_intake_events", "actor_kind"): ("WorkIntakeEvent", "actor_kind"),
    ("work_intake_events", "kind"): ("WorkIntakeEvent", "kind"),
    ("work_intake_attachments", "role"): ("WorkIntakeAttachmentRole",),
    ("work_intake_attachments", "status"): None,  # internal: removed / expired rows
}


def test_every_work_intake_vocabulary_is_the_published_enum(components):
    # D26: a value added to the owner (e.g. event kind ``updated``, D22) is published in the
    # contract enum the clients are generated from — one side moving alone is red.
    vocab = _vocab().VOCAB
    columns = {(t, c) for t in vocab if t.startswith("work_intake") for c in vocab[t]}
    assert columns == set(_VOCAB_ON_WIRE)
    for (table, column), where in _VOCAB_ON_WIRE.items():
        if where is None:
            continue
        node = components[where[0]]
        enum = node["properties"][where[1]]["enum"] if len(where) == 2 else node["enum"]
        assert tuple(enum) == vocab[table][column].values, (table, column)
    assert "updated" in components["WorkIntakeEvent"]["properties"]["kind"]["enum"]
