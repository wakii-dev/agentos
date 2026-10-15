"""Tests for ``services.runtime.ai.intake_schema`` (spec teams-new-intake-mapping-layer).

Covers, per the task brief:
  * VALID   — make_empty() + example() validate clean; tool-schema is well-formed.
  * INVALID — missing required keys, bad enums, wrong types, cross-field cron rule.
  * ROUND-TRIP — example() → validate → JSON dump/load → validate again (stable).
  * BACK-COMPAT (optional fields) — older/simpler extractions that omit OPTIONAL
    fields (match / sessions / cron) still validate; an unknown ADDITIVE field
    from a newer extractor does not break the validator.
  * MappedProposal — schema + the map-or-refuse coherence invariants (R-07).

All deterministic, no I/O.
"""
from __future__ import annotations

import copy
import json

import jsonschema
import pytest

from services.runtime.ai.intake_schema import (
    INTAKE_SCHEMA,
    INTAKE_TOOL_SCHEMA,
    KNOWN_OP_KINDS,
    MAPPED_PROPOSAL_SCHEMA,
    TRANSFORM_OP_TO_PRIMITIVE,
    TRANSFORM_OPS,
    example,
    example_mapped_proposal,
    is_buildable_transform,
    make_empty,
    validate_intake,
    validate_mapped_proposal,
)

# ── VALID ───────────────────────────────────────────────────────────────────


def test_make_empty_is_valid():
    assert validate_intake(make_empty()) == []


def test_example_is_valid():
    assert validate_intake(example()) == []


def test_example_returns_fresh_copy_each_call():
    a = example()
    a["goal"] = "MUTATED"
    a["sources"].append({"x": 1})
    b = example()
    assert b["goal"] != "MUTATED"
    assert all("x" not in s for s in b["sources"])


def test_make_empty_returns_fresh_copy_each_call():
    a = make_empty()
    a["sources"].append({"name": "x"})
    b = make_empty()
    assert b["sources"] == []


def test_intake_schema_itself_is_a_valid_draft7_schema():
    # The schema we ship must itself be a legal Draft-07 schema.
    jsonschema.Draft7Validator.check_schema(INTAKE_SCHEMA)
    jsonschema.Draft7Validator.check_schema(MAPPED_PROPOSAL_SCHEMA)


def test_tool_schema_wraps_intake_schema():
    assert INTAKE_TOOL_SCHEMA["name"] == "submit_intake"
    assert INTAKE_TOOL_SCHEMA["input_schema"] is INTAKE_SCHEMA


# ── INVALID ─────────────────────────────────────────────────────────────────


def test_non_dict_is_invalid():
    errs = validate_intake(["not", "a", "dict"])
    assert errs and "must be an object" in errs[0]


def test_missing_required_top_level_key():
    d = make_empty()
    del d["goal"]
    errs = validate_intake(d)
    assert any("goal" in e for e in errs)


def test_missing_schedule_is_invalid():
    d = make_empty()
    del d["schedule"]
    errs = validate_intake(d)
    assert any("schedule" in e for e in errs)


def test_bad_source_kind_enum_is_invalid():
    d = make_empty()
    d["sources"] = [
        {"name": "x", "kind": "ftp", "auth": "none", "role": "input", "description": "d"},
    ]
    errs = validate_intake(d)
    assert any("kind" in e for e in errs)


def test_bad_source_role_enum_is_invalid():
    d = make_empty()
    d["sources"] = [
        {"name": "x", "kind": "file", "auth": "none", "role": "sink", "description": "d"},
    ]
    errs = validate_intake(d)
    assert any("role" in e for e in errs)


def test_source_missing_required_field_is_invalid():
    d = make_empty()
    # missing "role" and "description"
    d["sources"] = [{"name": "x", "kind": "file", "auth": "none"}]
    errs = validate_intake(d)
    assert errs  # at least one violation named


def test_bad_transform_op_enum_is_invalid():
    d = make_empty()
    d["transforms"] = [{"op": "explode", "params": {}, "description": "d"}]
    errs = validate_intake(d)
    assert any("op" in e for e in errs)


def test_wrong_type_for_sources_is_invalid():
    d = make_empty()
    d["sources"] = {"not": "an array"}
    errs = validate_intake(d)
    assert any("sources" in e for e in errs)


def test_bad_schedule_mode_enum_is_invalid():
    d = make_empty()
    d["schedule"] = {"mode": "hourly"}
    errs = validate_intake(d)
    assert any("schedule" in e and "mode" in e for e in errs)


def test_validate_returns_all_errors_not_just_first():
    # Two independent violations → both must surface (fail-loud, R-01).
    d = make_empty()
    del d["goal"]
    d["schedule"] = {"mode": "hourly"}
    errs = validate_intake(d)
    assert any("goal" in e for e in errs)
    assert any("mode" in e for e in errs)


def test_errors_are_deterministic_and_sorted():
    d = make_empty()
    del d["goal"]
    d["schedule"] = {"mode": "hourly"}
    assert validate_intake(copy.deepcopy(d)) == validate_intake(copy.deepcopy(d))
    errs = validate_intake(d)
    assert errs == sorted(errs)


# ── Cross-field cron invariant ──────────────────────────────────────────────


def test_cron_mode_requires_cron_string():
    d = make_empty()
    d["schedule"] = {"mode": "cron"}  # no cron expression
    errs = validate_intake(d)
    assert any("cron" in e for e in errs)


def test_cron_mode_with_blank_cron_is_invalid():
    d = make_empty()
    d["schedule"] = {"mode": "cron", "cron": "   "}
    errs = validate_intake(d)
    assert any("cron" in e for e in errs)


def test_cron_mode_with_valid_cron_is_valid():
    d = make_empty()
    d["schedule"] = {"mode": "cron", "cron": "0 9 1 * *"}
    assert validate_intake(d) == []


def test_manual_mode_with_stray_cron_is_invalid():
    d = make_empty()
    d["schedule"] = {"mode": "manual", "cron": "0 9 1 * *"}
    errs = validate_intake(d)
    assert any("cron" in e for e in errs)


# ── ROUND-TRIP ──────────────────────────────────────────────────────────────


def test_round_trip_through_json_is_stable():
    original = example()
    assert validate_intake(original) == []
    reloaded = json.loads(json.dumps(original))
    assert validate_intake(reloaded) == []
    # The structure survives the JSON round-trip unchanged.
    assert reloaded == original


def test_mapped_proposal_round_trip_through_json_is_stable():
    original = example_mapped_proposal()
    assert validate_mapped_proposal(original) == []
    reloaded = json.loads(json.dumps(original))
    assert validate_mapped_proposal(reloaded) == []
    assert reloaded == original


# ── BACK-COMPAT (optional fields) ───────────────────────────────────────────


def test_omitting_optional_sessions_is_valid():
    # An intake with only file/folder sources has no sessions key at all.
    d = make_empty()
    del d["sessions"]
    d["sources"] = [
        {"name": "f", "kind": "file", "auth": "none", "role": "input", "description": "d"},
    ]
    assert validate_intake(d) == []


def test_omitting_optional_source_match_is_valid():
    d = make_empty()
    d["sources"] = [
        # no "match" glob → still valid
        {"name": "f", "kind": "file", "auth": "none", "role": "input", "description": "d"},
    ]
    assert validate_intake(d) == []


def test_omitting_optional_cron_in_manual_mode_is_valid():
    d = make_empty()
    d["schedule"] = {"mode": "manual"}  # no cron → fine
    assert validate_intake(d) == []


def test_unknown_additive_top_level_field_does_not_break():
    # A newer extractor adds a field; an older validator must tolerate it.
    d = make_empty()
    d["confidence"] = 0.7
    d["__extractor_version__"] = "2.0"
    assert validate_intake(d) == []


def test_unknown_additive_field_inside_source_does_not_break():
    d = make_empty()
    d["sources"] = [
        {
            "name": "f", "kind": "file", "auth": "none", "role": "input",
            "description": "d", "sample_columns": ["a", "b"],  # newer field
        },
    ]
    assert validate_intake(d) == []


def test_unknown_additive_field_inside_transform_does_not_break():
    d = make_empty()
    d["transforms"] = [
        {"op": "join", "params": {"on": ["k"]}, "description": "d", "confidence": 0.9},
    ]
    assert validate_intake(d) == []


# ── R-01 mechanical gate — forbidden composer keys (never a graph/workers) ───


def test_top_level_composer_keys_are_rejected():
    # additionalProperties is permissive, but the COMPOSER vocabulary is reserved:
    # an intake smuggling skills/edges/graph must fail loud (R-01), not validate.
    d = example()
    d["skills"] = [{"id": "a1", "type": "fetch"}]
    d["edges"] = [["a1", "a2"]]
    errs = validate_intake(d)
    assert any(e.startswith("skills:") and "forbidden composer key" in e for e in errs)
    assert any(e.startswith("edges:") and "forbidden composer key" in e for e in errs)


def test_composer_key_inside_section_item_is_rejected():
    d = example()
    d["transforms"][0]["steps"] = [{"op": "fetch"}]
    d["sources"][0]["graph"] = {"nodes": []}
    errs = validate_intake(d)
    assert any(e.startswith("transforms[0].steps:") for e in errs)
    assert any(e.startswith("sources[0].graph:") for e in errs)


def test_benign_additive_top_level_field_still_validates():
    # The gate must NOT break additive evolution — only the reserved names fail.
    d = example()
    d["notes"] = "một ghi chú bổ sung"
    assert validate_intake(d) == []


# ── Primitive catalogs / map-or-refuse helper ───────────────────────────────


def test_pivot_is_now_buildable_via_pivot_op():
    # pivot is BUILT (the ``pivot`` run-time op) → the mapper builds it, not refuses.
    assert "pivot" in TRANSFORM_OPS
    assert is_buildable_transform("pivot") is True
    assert TRANSFORM_OP_TO_PRIMITIVE["pivot"] == "pivot"


def test_derive_is_now_buildable_via_derive_column_op():
    # derive is BUILT (the ``derive_column`` op — the đối-soát DERIVE-before-filter
    # step). The SoT must build it, matching the mapper — never two sources of truth.
    assert "derive" in TRANSFORM_OPS
    assert is_buildable_transform("derive") is True
    assert TRANSFORM_OP_TO_PRIMITIVE["derive"] == "derive_column"


def test_buildable_transforms_map_to_real_registered_ops():
    for verb, op in TRANSFORM_OP_TO_PRIMITIVE.items():
        if op is not None:
            # A verb may only claim an op the registry actually has (honesty gate).
            assert op in KNOWN_OP_KINDS, f"{verb}→{op} not in registry"


def test_core_recon_verbs_are_buildable():
    # derive/pivot are now buildable too (the đối-soát domain needs both).
    for verb in ("join", "group", "filter", "reconcile", "merge", "derive", "pivot"):
        assert is_buildable_transform(verb), f"{verb} should be buildable"


def test_unknown_transform_verb_is_not_buildable():
    assert is_buildable_transform("teleport") is False


# ── MappedProposal validation ───────────────────────────────────────────────


def test_example_mapped_proposal_is_valid():
    assert validate_mapped_proposal(example_mapped_proposal()) == []


def test_mapped_proposal_non_dict_is_invalid():
    errs = validate_mapped_proposal([1, 2, 3])
    assert errs and "must be an object" in errs[0]


def test_mapped_proposal_missing_required_keys_is_invalid():
    errs = validate_mapped_proposal({"mapped": []})
    assert any("unmapped" in e for e in errs)
    assert any("readiness" in e for e in errs)


def test_mapped_entry_bad_primitive_kind_enum_is_invalid():
    p = example_mapped_proposal()
    p["mapped"][0]["primitive_kind"] = "graph"  # not a primitive kind
    errs = validate_mapped_proposal(p)
    assert any("primitive_kind" in e for e in errs)


def test_mapped_entry_confidence_out_of_range_is_invalid():
    p = example_mapped_proposal()
    p["mapped"][0]["confidence"] = 1.5
    errs = validate_mapped_proposal(p)
    assert any("confidence" in e for e in errs)


def test_readiness_must_be_false_when_unmapped_present():
    p = example_mapped_proposal()
    p["unmapped"] = [
        {"requirement": "pivot the data", "reason": "pivot op not built", "needs_capability": "pivot"},
    ]
    p["readiness"] = {"ok": True, "issues": []}  # contradictory
    errs = validate_mapped_proposal(p)
    assert any("readiness.ok" in e for e in errs)


def test_readiness_false_with_unmapped_is_valid():
    p = example_mapped_proposal()
    p["unmapped"] = [
        {"requirement": "pivot the data", "reason": "pivot op not built", "needs_capability": "pivot"},
    ]
    p["readiness"] = {"ok": False, "issues": ["Phần 'pivot' chưa hỗ trợ — đã gửi yêu cầu."]}
    assert validate_mapped_proposal(p) == []


def test_unknown_mapped_entry_must_have_zero_confidence():
    p = example_mapped_proposal()
    p["mapped"].append(
        {
            "element_ref": "transforms[9]",
            "primitive_kind": "transform",
            "primitive": "",
            "confidence": 0.4,  # contradictory with unknown=true
            "rationale": "pivot không dựng được",
            "unknown": True,
        }
    )
    # keep coherence: a real unmapped seed + readiness false
    p["unmapped"] = [
        {"requirement": "pivot", "reason": "not built", "needs_capability": "pivot"},
    ]
    p["readiness"] = {"ok": False, "issues": ["pivot chưa hỗ trợ"]}
    errs = validate_mapped_proposal(p)
    assert any("confidence" in e and "unknown" in e for e in errs)


def test_unknown_mapped_entry_with_zero_confidence_is_valid():
    p = example_mapped_proposal()
    p["mapped"].append(
        {
            "element_ref": "transforms[9]",
            "primitive_kind": "transform",
            "primitive": "",
            "confidence": 0.0,
            "rationale": "pivot không dựng được — cần capability mới",
            "unknown": True,
        }
    )
    p["unmapped"] = [
        {"requirement": "pivot", "reason": "pivot op not built", "needs_capability": "pivot"},
    ]
    p["readiness"] = {"ok": False, "issues": ["pivot chưa hỗ trợ"]}
    assert validate_mapped_proposal(p) == []


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
