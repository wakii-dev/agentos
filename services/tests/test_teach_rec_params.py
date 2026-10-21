"""Typed recording parameters — the ONE validator (spec teach-recorded-workflow-e2e
R-5 / D-5, contract ``contracts/schemas/recording-param-schema.schema.json``).

Pure (no DB): every rule of the D-5 table, the four modes, relative dates resolved in
the schedule's zone, the legacy shape still read, binds substituted into steps, the
run-form inputs derived from the schema, the chat card vocabulary, and the HTTP mirror
pinned to the JSON Schema owner. Each test is red when its rule is removed.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from services.runtime import recording_params as rp

ROOT = Path(__file__).resolve().parents[2]
STEPS = [{"seq": s, "action": "input", "value": ""} for s in (1, 3, 7, 8, 9)]


def _param(**over) -> dict:
    base = {"key": "x", "label": "X", "type": "text", "required": True, "mode": "runtime",
            "bind": {"step_seq": 3, "field": "value"}}
    return {**base, **over}


def _schema(*params, **extra) -> dict:
    return {"schema_version": 2, "params": list(params), **extra}


def _errors(schema, steps=STEPS) -> list[dict]:
    with pytest.raises(rp.ParamSchemaError) as info:
        rp.validate_schema(schema, steps=steps)
    return info.value.field_errors()


DATE_RANGE = _schema(
    _param(key="date_from", label="Từ ngày", type="date", format="dd/MM/yyyy",
           mode="relative", default={"relative": rp.LAST_MONTH_START},
           bind={"step_seq": 7, "field": "value"}),
    _param(key="date_to", label="Đến ngày", type="date", format="dd/MM/yyyy",
           mode="relative", default={"relative": rp.LAST_MONTH_END},
           bind={"step_seq": 8, "field": "value"}),
)


# ── D-5 table: one server-side check per type ────────────────────────────────

@pytest.mark.parametrize("param, value, reason", [
    (_param(type="text"), "a" * 513, "max"),
    (_param(type="text"), "bad\x07bell", "format"),
    (_param(type="number", min=0, max=10), "10.5", "max"),
    (_param(type="number"), True, "type"),
    (_param(type="integer"), "1.5", "type"),
    (_param(type="integer", min=2), 1, "min"),
    (_param(type="date", format="dd/MM/yyyy"), "2026-13-01", "format"),
    (_param(type="datetime"), "yesterday", "format"),
    (_param(type="enum", enum_values=["HN", "DN"]), "HCM", "enum"),
    (_param(type="boolean"), "yes", "type"),
])
def test_a_bad_value_is_refused_with_its_key_and_reason(param, value, reason):
    with pytest.raises(rp.ParamInvalid) as info:
        rp.validate_params(_schema(param), {"x": value})
    assert (info.value.code, info.value.key, info.value.reason) == (
        "param_invalid", "x", reason)


@pytest.mark.parametrize("param, value, typed", [
    (_param(type="number"), "2.50", 2.5),
    (_param(type="integer", min=1, max=5), "3", 3),
    (_param(type="date", format="dd/MM/yyyy"), "01/09/2026", "2026-09-01"),
    (_param(type="date"), date(2026, 9, 1), "2026-09-01"),
    (_param(type="datetime", format="dd/MM/yyyy HH:mm"), "01/09/2026 08:05",
     "2026-09-01T08:05:00"),
    (_param(type="enum", enum_values=["HN", "DN"]), "DN", "DN"),
    (_param(type="boolean"), "TRUE", True),
])
def test_a_good_value_is_typed_iso_for_dates(param, value, typed):
    assert rp.validate_params(_schema(param), {"x": value}) == {"x": typed}


def test_a_missing_required_value_is_param_missing_not_a_guess():
    with pytest.raises(rp.ParamInvalid) as info:
        rp.validate_params(_schema(_param(mode="iterate")), {})
    assert (info.value.code, info.value.reason) == ("param_missing", "required")
    assert rp.validate_params(_schema(_param(required=False)), {}) == {}


def test_fixed_always_wins_over_a_supplied_value():
    schema = _schema(_param(mode="fixed", default="HN"))
    assert rp.validate_params(schema, {"x": "DN"}) == {"x": "HN"}


# ── relative dates: Q2 "last month", resolved in the schedule's zone ─────────

def test_relative_last_month_previews_the_previous_month_for_a_november_firing():
    # 2026-11-02 18:00 UTC is already 3 Nov 01:00 in Ho Chi Minh — the zone decides.
    fire = datetime(2026, 11, 2, 18, 0, tzinfo=timezone.utc)
    typed = rp.validate_params(DATE_RANGE, {}, now=fire, tz="Asia/Ho_Chi_Minh")
    assert typed == {"date_from": "2026-10-01", "date_to": "2026-10-31"}
    assert rp.render_values(DATE_RANGE, typed) == {
        "date_from": "01/10/2026", "date_to": "31/10/2026"}


def test_relative_is_resolved_in_the_zone_not_in_utc():
    late = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)  # 1 Dec in HCM
    schema = _schema(_param(type="date", mode="relative", default={"relative": "D0"}))
    assert rp.validate_params(schema, {}, now=late, tz="Asia/Ho_Chi_Minh") == {
        "x": "2026-12-01"}
    assert rp.validate_params(schema, {}, now=late) == {"x": "2026-11-30"}


def test_a_schedule_descriptor_supplied_as_the_value_is_resolved_too():
    schema = _schema(_param(type="date", mode="runtime"))
    got = rp.validate_params(schema, {"x": {"relative": "D-1", "format": None}},
                             now=date(2026, 9, 2))
    assert got == {"x": "2026-09-01"}


# ── strict schema validation (the PUT boundary) ──────────────────────────────

def test_a_valid_schema_comes_back_canonical():
    canonical = rp.validate_schema(DATE_RANGE, steps=STEPS)
    assert canonical["schema_version"] == 2
    assert set(canonical["params"][0]) == {
        "key", "label", "type", "format", "enum_values", "required", "mode", "default",
        "min", "max", "bind", "check"}


@pytest.mark.parametrize("param, field, reason", [
    (_param(type="enum", enum_values=[]), "enum_values", "enum"),
    (_param(type="color"), "type", "type"),
    (_param(key="Từ_ngày"), "key", "format"),
    (_param(type="date", format="%Y"), "format", "format"),
    (_param(type="datetime", format="dd/MM/yyyy hh:mm a"), "format", "format"),
    (_param(type="integer", min=5, max=1), "min", "min"),
    (_param(type="integer", default=99, max=10), "default", "max"),
    (_param(type="text", mode="relative", default={"relative": "M-1:SOM"}), "default",
     "relative"),
    (_param(type="date", mode="relative", default={"relative": "LAST_MONTH"}), "default",
     "relative"),
    (_param(mode="fixed"), "default", "required"),
    (_param(bind=None), "bind", "bind"),
])
def test_a_bad_param_is_named_by_field_and_reason(param, field, reason):
    [err] = _errors(_schema(param))
    assert (err["type"], err["key"], err["loc"][-1], err["reason"]) == (
        "param_invalid", param["key"], field, reason)


def test_every_failure_is_reported_at_once():
    errs = _errors(_schema(_param(), _param(type="enum")))
    assert [(e["key"], e["reason"]) for e in errs] == [("x", "duplicate"), ("x", "enum")]


def test_a_bind_or_check_to_a_missing_step_is_recording_invalid():
    errs = _errors(_schema(_param(bind={"step_seq": 42, "field": "value"}),
                           _param(key="acct", check={"step_seq": 99, "op": "equals"},
                                  bind=None)))
    assert [(e["type"], e["reason"]) for e in errs] == [
        ("recording_invalid", "bind"), ("recording_invalid", "check")]


def test_expectations_are_checked_too():
    errs = _errors(_schema(_param(), expectations={"file_kind": "docx",
                                                   "row_range": {"min": 5, "max": 1}}))
    assert {e["loc"][-1] for e in errs} == {"file_kind", "row_range"}
    ok = rp.validate_schema(_schema(_param(), expectations={
        "file_kind": "xlsx", "required_columns": ["Số HĐ"], "row_range": {"min": 1, "max": None},
        "account_check": True}), steps=STEPS)
    assert ok["expectations"]["file_kind"] == "xlsx"


# ── legacy shape still read; the hash pins evidence ──────────────────────────

def test_a_legacy_v1_config_is_upgraded_in_memory_with_its_bind():
    steps = [{"seq": 4, "action": "input", "value": "{{runtime.from_Date}}",
              "date_format": "dd/MM/yyyy"}]
    schema = rp.normalize_schema(
        [{"key": "branch", "mode": "fixed", "value": "HN"},
         {"key": "from_Date", "mode": "relative", "relative": "mtd"}, "q"], steps=steps)
    by_key = {p["key"]: p for p in schema["params"]}
    assert [p["key"] for p in schema["params"]] == ["branch", "from_Date", "q"]
    assert by_key["branch"]["default"] == "HN" and by_key["branch"]["mode"] == "fixed"
    assert by_key["from_Date"]["type"] == "date"
    assert by_key["from_Date"]["format"] == "dd/MM/yyyy"
    assert by_key["from_Date"]["default"] == {"relative": "MTD"}
    assert by_key["from_Date"]["bind"] == {"step_seq": 4, "field": "value"}


def test_legacy_resolution_is_unchanged_and_v2_resolves_through_the_one_validator():
    legacy = rp.resolve_param_config([{"key": "q", "mode": "runtime"}], {"q": "x", "extra": 7})
    assert legacy == {"q": "x", "extra": "7"}
    v2 = rp.resolve_param_config(DATE_RANGE, {"extra": "y"}, now=date(2026, 11, 3))
    assert v2 == {"extra": "y", "date_from": "01/10/2026", "date_to": "31/10/2026"}
    with pytest.raises(rp.RecordingParamError):  # ParamInvalid is one, for old callers
        rp.resolve_param_config(_schema(_param(mode="iterate")), {})


def test_the_param_schema_hash_moves_with_any_change():
    a = rp.param_schema_hash(DATE_RANGE)
    assert a == rp.param_schema_hash(json.loads(json.dumps(DATE_RANGE)))
    changed = json.loads(json.dumps(DATE_RANGE))
    changed["params"][0]["format"] = "yyyy-MM-dd"
    assert rp.param_schema_hash(changed) != a


# ── binds: the value lands in the bound step ─────────────────────────────────

def test_apply_binds_substitutes_placeholders_or_the_whole_field():
    steps = [{"seq": 7, "action": "input", "value": "01/09/2026"},
             {"seq": 8, "action": "navigate", "value": "x",
              "url": "https://p.test/r?to={{runtime.date_to}}"}]
    schema = _schema(
        _param(key="date_from", type="date", bind={"step_seq": 7, "field": "value"}),
        _param(key="date_to", type="date", bind={"step_seq": 8, "field": "url"}))
    out = rp.apply_binds(steps, schema, {"date_from": "01/10/2026", "date_to": "31/10/2026"})
    assert out[0]["value"] == "01/10/2026"
    assert out[1]["url"] == "https://p.test/r?to=31/10/2026" and out[1]["value"] == "x"
    assert steps[0]["value"] == "01/09/2026"  # never mutated


# ── one source: run form, schedule, chat form card ───────────────────────────

def test_workflow_inputs_come_from_the_schema_runtime_and_relative_only():
    schema = _schema(
        DATE_RANGE["params"][0],
        _param(key="branch", type="enum", enum_values=["HN"], mode="iterate"),
        _param(key="limit", type="integer", min=1, max=9, default=3),
        _param(key="site", mode="fixed", default="a"))
    inputs = {i["name"]: i for i in rp.workflow_inputs(schema)}
    assert set(inputs) == {"date_from", "limit"}
    assert inputs["date_from"]["type"] == "date"
    assert inputs["date_from"]["default"] == {"relative": "M-1:SOM", "format": "dd/MM/yyyy"}
    assert (inputs["limit"]["min"], inputs["limit"]["max"], inputs["limit"]["default"]) == (
        1, 9, 3)


def test_the_run_form_reads_a_device_recordings_typed_schema():
    from services.runtime.ai.spec_inputs import enrich_inputs_with_recording_params

    definition = {"steps": [{"config": {"skill_spec": {"skill_id": "s", "operations": [
        {"id": "f", "kind": "fetch", "params": {
            "source": "recording", "access_method": "device_recording",
            "recording_id": "rec_1"}}]}}}]}
    row = {"recorded_steps": STEPS, "dynamic_param_config": DATE_RANGE}
    got = enrich_inputs_with_recording_params(definition, [], lambda *_: row)
    assert [(i["name"], i["type"]) for i in got] == [("date_from", "date"), ("date_to", "date")]
    # a bare steps list (legacy loader) still derives from placeholders
    legacy = enrich_inputs_with_recording_params(
        definition, [], lambda *_: [{"seq": 1, "action": "input",
                                     "value": "{{runtime.date_from}}"}])
    assert [i["name"] for i in legacy] == ["date_from"]


def test_the_chat_form_vocabulary_has_every_param_type():
    from services.runtime.ai.chat_card_schema import FIELD_TYPES

    assert set(rp.PARAM_TYPES) <= set(FIELD_TYPES)


# ── run_result card (D-12) ───────────────────────────────────────────────────

def _run_result(**over) -> dict:
    card = {"card": "run_result", "run_id": "run_1",
            "numbers": {"counts": {"match": 88, "mismatch": 4},
                        "rules": [{"rule_id": "E2", "label": "bỏ huỷ", "rows_before": 105,
                                   "rows_after": 99}]},
            "narrative": "Khớp 88 dòng.", "narrative_status": "verified",
            "artifacts": [{"name": "ket-qua.xlsx", "object_key": "runs/run_1/out.xlsx"}]}
    return {**card, **over}


def test_a_run_result_card_validates_on_both_sides():
    jsonschema = pytest.importorskip("jsonschema")
    from services.runtime.ai.chat_card_schema import chat_card_schema, validate_card

    for card in (_run_result(), _run_result(narrative=None, narrative_status="held")):
        validate_card(card)
        jsonschema.validate(instance=card, schema=chat_card_schema())


def test_unverified_narrative_never_rides_a_run_result_card():
    jsonschema = pytest.importorskip("jsonschema")
    from services.runtime.ai.chat_card_schema import (
        CardSchemaError, chat_card_schema, validate_card,
    )

    held = _run_result(narrative_status="held")
    with pytest.raises(CardSchemaError):
        validate_card(held)
    # S1-I (spec D-19): the published union states the rule but cannot encode it — JSON
    # Schema ``if/then`` breaks the Rust generator (typify) and split branches rename
    # every generated ChatCard type; the producer (validate_card) is the enforcement.
    published = chat_card_schema()
    assert '"if"' not in json.dumps(published)
    [branch] = [b for b in published["oneOf"]
                if b["properties"]["card"]["enum"] == ["run_result"]]
    assert "verified" in branch["properties"]["narrative"]["description"]
    jsonschema.validate(instance=_run_result(narrative_status="verified"), schema=published)


# ── the HTTP mirror is the JSON Schema owner, field for field ────────────────

def _strip(node):
    if isinstance(node, dict):
        return {k: _strip(v) for k, v in node.items()
                if k not in ("description", "title", "$id", "$schema", "$defs")}
    if isinstance(node, list):
        return [_strip(v) for v in node]
    return node


def _resolve(node, defs: dict, prefix: str):
    if isinstance(node, dict):
        if "$ref" in node:
            return _resolve(defs[node["$ref"].removeprefix(prefix)], defs, prefix)
        return {k: _resolve(v, defs, prefix) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, defs, prefix) for v in node]
    return node


def _norm(node):
    """Spelling differences that mean the same thing: ``const`` ≡ one-value ``enum``,
    ``oneOf`` ≡ ``anyOf`` over disjoint branches (object vs null)."""
    if isinstance(node, dict):
        out = {("anyOf" if k == "oneOf" else k): _norm(v) for k, v in node.items()}
        if "const" in out:
            out["enum"] = [out.pop("const")]
            out.setdefault("type", "integer")
        return out
    if isinstance(node, list):
        return [_norm(v) for v in node]
    return node


def test_the_openapi_recording_param_schema_mirrors_the_json_schema_owner():
    yaml = pytest.importorskip("yaml")
    owner = json.loads((ROOT / "contracts/schemas/recording-param-schema.schema.json")
                       .read_text(encoding="utf-8"))
    api = yaml.safe_load((ROOT / "contracts/openapi/agentos-core.yaml")
                         .read_text(encoding="utf-8"))["components"]["schemas"]
    owner_doc = _norm(_strip(_resolve(owner, owner["$defs"], "#/$defs/")))
    api_doc = _norm(_strip(_resolve(api["RecordingParamSchema"], api, "#/components/schemas/")))
    assert api_doc == owner_doc


def test_the_validator_vocabulary_is_the_contract_vocabulary():
    owner = json.loads((ROOT / "contracts/schemas/recording-param-schema.schema.json")
                       .read_text(encoding="utf-8"))["$defs"]
    assert tuple(owner["RecordingParamType"]["enum"]) == rp.PARAM_TYPES
    assert tuple(owner["RecordingParamMode"]["enum"]) == rp.PARAM_MODES


def test_the_validator_key_pattern_is_the_contract_pattern_and_keeps_legacy_keys():
    """S1-I (spec D-19): a legacy placeholder key such as ``from_Date`` is read by
    GET (normalize_schema) — the validator and both contract copies must accept it, or
    the GET body breaks the closed ``RecordingParamsView`` and a GET->PUT round-trip of
    an untouched legacy schema is refused."""
    yaml = pytest.importorskip("yaml")
    from services.runtime import recording_param_checks as checks

    owner = json.loads((ROOT / "contracts/schemas/recording-param-schema.schema.json")
                       .read_text(encoding="utf-8"))["$defs"]["RecordingParam"]
    api = yaml.safe_load((ROOT / "contracts/openapi/agentos-core.yaml")
                         .read_text(encoding="utf-8"))["components"]["schemas"]
    assert owner["properties"]["key"]["pattern"] == checks.KEY_RE.pattern
    assert api["RecordingParam"]["properties"]["key"]["pattern"] == checks.KEY_RE.pattern
    steps = [{"seq": 4, "action": "input", "value": "{{runtime.from_Date}}",
              "date_format": "dd/MM/yyyy"}]
    legacy = rp.normalize_schema(
        [{"key": "from_Date", "mode": "relative", "relative": "mtd"}], steps=steps)
    assert rp.validate_schema(legacy, steps=steps)["params"][0]["key"] == "from_Date"
    for bad in ("1from", "from-date", "_x", "x" * 65):
        schema = json.loads(json.dumps(legacy))
        schema["params"][0]["key"] = bad
        with pytest.raises(rp.ParamSchemaError):
            rp.validate_schema(schema, steps=steps)
