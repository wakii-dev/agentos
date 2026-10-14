"""P0 contracts (teams-wizard-coherence) — pure-Python, no DB.

Proves the four P0 contract requirements:
  (a) an op WITH `provenance` validates;
  (b) an op WITHOUT `provenance` still validates (backward-compat);
  (c) a keep_rows/drop_rows rule with `predicate` validates AND one with
      `conditions`+`match` validates (Q3 Depth-2), and the oneOf gate still
      requires exactly one form;
  (d) `intake_transforms_to_chain` + `analysis_to_chain` produce the SAME
      CanonicalOp shape from both entry-modes (Q1 no-branch foundation).

Plus the Q2 naming helper (`agent_name_for`) uniqueness/reuse behaviour.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.ai import persona_registry as pr
from services.runtime.ai.persona_registry import agent_name_for, resolve_persona
from services.runtime.ai.work_chain import (
    ENTRY_MODE_ANALYSIS,
    ENTRY_MODE_INTAKE,
    CanonicalOp,
    CanonicalOpChain,
    analysis_to_chain,
    intake_transforms_to_chain,
)
from services.runtime.specs.validator import validate_agent_spec

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_agent_spec.json"
_OP_SCHEMA_FILE = (
    Path(__file__).resolve().parents[1]
    / "runtime" / "specs" / "schemas" / "operation_kinds.schema.json"
)


@pytest.fixture
def an_khoa() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


# ── A schema-unit validator for a single `operation` against $defs/operation ──


def _operation_validator() -> Draft202012Validator:
    op_schema = json.loads(_OP_SCHEMA_FILE.read_text(encoding="utf-8"))
    registry: Registry = Registry().with_resource(
        op_schema["$id"], Resource.from_contents(op_schema)
    )
    return Draft202012Validator(
        {"$ref": f'{op_schema["$id"]}#/$defs/operation'}, registry=registry
    )


def _op_errors(op: dict) -> list[str]:
    return [e.message for e in _operation_validator().iter_errors(op)]


# ── (a)+(b) Op-level provenance (Q4): with AND without both validate ──────────


class TestProvenanceSchema:
    def test_op_with_provenance_validates(self):
        op = {
            "id": "op_p",
            "kind": "merge",
            "params": {"mode": "concat"},
            "provenance": {"intake_idx": 0, "entry_mode": "intake"},
        }
        assert _op_errors(op) == []

    def test_op_without_provenance_validates(self):
        op = {"id": "op_p", "kind": "merge", "params": {"mode": "concat"}}
        assert _op_errors(op) == []

    def test_provenance_is_open_for_additive_lineage_fields(self):
        # Left open (no additionalProperties) so P2/P4 can add lineage fields
        # (e.g. source op id) without a schema bump.
        op = {
            "id": "op_p",
            "kind": "merge",
            "params": {"mode": "concat"},
            "provenance": {"intake_idx": 2, "entry_mode": "analysis", "source_op_id": "T3"},
        }
        assert _op_errors(op) == []


class TestProvenanceFullSpec:
    """`validate_agent_spec` must accept ops WITH and WITHOUT provenance."""

    def test_full_spec_without_provenance_ok(self, an_khoa):
        assert validate_agent_spec(an_khoa).ok

    def test_full_spec_with_op_provenance_ok(self, an_khoa):
        an_khoa["operations"][0]["provenance"] = {"intake_idx": 0, "entry_mode": "intake"}
        result = validate_agent_spec(an_khoa)
        assert result.ok, [str(e) for e in result.errors]


# ── (c) Filter Depth-2 (Q3): predicate OR conditions; both valid; oneOf gate ──


class TestFilterDepth2Schema:
    def test_keep_rows_predicate_validates(self):
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {"rules": [{"type": "keep_rows", "predicate": "expr: CL != 0"}]},
        }
        assert _op_errors(op) == []

    def test_drop_rows_predicate_backward_compat(self):
        # The exact shape the golden an_khoa fixture ships — must stay valid.
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {"rules": [{"type": "drop_rows", "predicate": "expr: status == 'CANCELLED'"}]},
        }
        assert _op_errors(op) == []

    def test_keep_rows_conditions_validates(self):
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {
                "rules": [
                    {
                        "type": "keep_rows",
                        "match": "all",
                        "conditions": [{"column": "CL", "op": "!=", "value": 0}],
                    }
                ]
            },
        }
        assert _op_errors(op) == []

    def test_drop_rows_conditions_with_ci_and_text_op(self):
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {
                "rules": [
                    {
                        "type": "drop_rows",
                        "match": "any",
                        "conditions": [
                            {"column": "TenSP", "op": "contains", "value": "vật phẩm", "ci": True},
                            {"column": "TenSP", "op": "not_contains", "value": "cục nóng"},
                        ],
                    }
                ]
            },
        }
        assert _op_errors(op) == []

    def test_neither_predicate_nor_conditions_rejected(self):
        # oneOf gate: a row-filter rule MUST carry exactly one form.
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {"rules": [{"type": "keep_rows"}]},
        }
        assert _op_errors(op) != []

    def test_both_predicate_and_conditions_rejected(self):
        # oneOf is exclusive — ambiguous double-form is refused.
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {
                "rules": [
                    {
                        "type": "keep_rows",
                        "predicate": "expr: CL != 0",
                        "conditions": [{"column": "CL", "op": "!=", "value": 0}],
                    }
                ]
            },
        }
        assert _op_errors(op) != []

    def test_bad_condition_op_rejected(self):
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {
                "rules": [
                    {"type": "keep_rows", "conditions": [{"column": "CL", "op": "equals", "value": 0}]}
                ]
            },
        }
        assert _op_errors(op) != []

    def test_condition_requires_column_and_op(self):
        op = {
            "id": "op_f",
            "kind": "transform",
            "params": {"rules": [{"type": "keep_rows", "conditions": [{"op": "!="}]}]},
        }
        assert _op_errors(op) != []


class TestFilterDepth2FullSpec:
    def test_predicate_and_conditions_both_pass_full_validate(self, an_khoa):
        pred = copy.deepcopy(an_khoa)
        pred["operations"][1]["params"]["rules"] = [
            {"type": "keep_rows", "predicate": "expr: amount != 0"}
        ]
        assert validate_agent_spec(pred).ok, [str(e) for e in validate_agent_spec(pred).errors]

        cond = copy.deepcopy(an_khoa)
        cond["operations"][1]["params"]["rules"] = [
            {"type": "keep_rows", "match": "all", "conditions": [{"column": "amount", "op": "!=", "value": 0}]}
        ]
        result = validate_agent_spec(cond)
        assert result.ok, [str(e) for e in result.errors]


# ── (d) Canonical op-chain (Q1): both entry-modes → the SAME CanonicalOp shape ─

_CANONICAL_FIELDS = {"kind", "verb", "params", "description", "provenance"}


class TestCanonicalChainShapeParity:
    def test_both_mappers_yield_same_canonicalop_shape(self):
        intake = [
            {
                "op": "filter",
                "params": {"mode": "keep", "match": "all",
                           "conditions": [{"column": "CL", "op": "!=", "value": "0"}]},
                "description": "giữ dòng lệch",
            }
        ]
        analysis = {
            "detailed_operations": [
                {"kind": "transform", "description": "giữ dòng lệch",
                 "params_sketch": {"rules": [{"type": "keep_rows", "predicate": "expr: CL != 0"}]}}
            ]
        }
        ic = intake_transforms_to_chain(intake)
        ac = analysis_to_chain(analysis)

        assert isinstance(ic, CanonicalOpChain) and isinstance(ac, CanonicalOpChain)
        assert ic.entry_mode == ENTRY_MODE_INTAKE
        assert ac.entry_mode == ENTRY_MODE_ANALYSIS

        io, ao = ic.ops[0], ac.ops[0]
        # SAME dataclass type + SAME field set (the "same shape" contract).
        assert type(io) is CanonicalOp and type(ao) is CanonicalOp
        assert {f.name for f in dataclasses.fields(io)} == _CANONICAL_FIELDS
        assert {f.name for f in dataclasses.fields(ao)} == _CANONICAL_FIELDS

        # Convergent canonical kind: intake verb 'filter' → 'transform'; analysis kind
        # is already 'transform'. Both entry-modes land on the SAME run-time kind.
        assert io.kind == ao.kind == "transform"

        # Field-type parity.
        assert isinstance(io.params, dict) and isinstance(ao.params, dict)
        assert isinstance(io.description, str) and isinstance(ao.description, str)

        # Provenance shape parity (same keys, correct entry_mode, same index 0).
        assert set(io.provenance) == set(ao.provenance) == {"intake_idx", "entry_mode"}
        assert io.provenance["entry_mode"] == ENTRY_MODE_INTAKE
        assert ao.provenance["entry_mode"] == ENTRY_MODE_ANALYSIS
        assert io.provenance["intake_idx"] == ao.provenance["intake_idx"] == 0

    def test_intake_verb_to_runtime_kind_mapping(self):
        intake = [
            {"op": "join", "params": {}, "description": ""},
            {"op": "group", "params": {}, "description": ""},
            {"op": "derive", "params": {}, "description": ""},
            {"op": "reconcile", "params": {}, "description": ""},
            {"op": "pivot", "params": {}, "description": ""},
        ]
        kinds = [op.kind for op in intake_transforms_to_chain(intake).ops]
        assert kinds == ["merge", "aggregate", "derive_column", "reconcile", "pivot"]

    def test_unbuildable_verb_maps_to_none_kind_but_keeps_verb(self):
        chain = intake_transforms_to_chain([{"op": "teleport", "params": {}, "description": "x"}])
        assert chain.ops[0].kind is None
        assert chain.ops[0].verb == "teleport"

    def test_analysis_kind_passthrough(self):
        chain = analysis_to_chain({"detailed_operations": [{"kind": "reconcile", "description": "d"}]})
        assert chain.ops[0].kind == "reconcile"
        assert chain.ops[0].verb == "reconcile"
        assert chain.ops[0].params == {}  # missing params_sketch → empty dict

    def test_indices_increment_in_order(self):
        chain = intake_transforms_to_chain(
            [{"op": "join", "params": {}, "description": ""},
             {"op": "filter", "params": {}, "description": ""}]
        )
        assert [op.provenance["intake_idx"] for op in chain.ops] == [0, 1]

    @pytest.mark.parametrize("bad", [None, "x", 123, {}])
    def test_intake_mapper_degrades_gracefully(self, bad):
        chain = intake_transforms_to_chain(bad)  # type: ignore[arg-type]
        assert isinstance(chain, CanonicalOpChain) and chain.ops == []

    @pytest.mark.parametrize("bad", [{}, {"detailed_operations": None}, {"detailed_operations": "x"}])
    def test_analysis_mapper_degrades_gracefully(self, bad):
        chain = analysis_to_chain(bad)
        assert isinstance(chain, CanonicalOpChain) and chain.ops == []


# ── P6b: analysis_to_chain NORMALIZED mode (n_sources) — the relocated chain coherence ─


class TestAnalysisToChainNormalized:
    """P6b: with ``n_sources`` given, ``analysis_to_chain`` produces a COHERENT chain — the
    fan-in/coherence logic RELOCATED from ``team_compose`` into work_chain (the canonical-
    model home). Each op carries kind + the analyst's description (matched by kind) +
    provenance ``entry_mode='analysis'`` with a chain-position ``intake_idx``. The team
    structure is UNCHANGED — this only moved WHERE the chain is built."""

    def test_reconcile_is_the_single_fan_in_head(self):
        # Reconciliation intent (text marker) + 2 sources, no detailed sketch → the default
        # reconcile+detect chain, reconcile at the HEAD (the one fan-in).
        chain = analysis_to_chain({"summary": "Đối soát A với B theo mã", "detailed_operations": []}, n_sources=2)
        assert [o.kind for o in chain.ops] == ["reconcile", "detect"]
        assert chain.ops[0].kind == "reconcile"
        assert isinstance(chain, CanonicalOpChain) and chain.entry_mode == ENTRY_MODE_ANALYSIS

    def test_prepend_merge_when_two_sources_and_no_fan_in(self):
        a = {"detailed_operations": [
            {"kind": "transform", "description": "clean"},
            {"kind": "detect", "description": "chk"},
        ]}
        chain = analysis_to_chain(a, n_sources=2)
        assert [o.kind for o in chain.ops] == ["merge", "transform", "detect"]
        assert chain.ops[0].kind == "merge"  # fan-in head prepended so every source feeds in

    def test_single_source_drops_reconcile(self):
        a = {"summary": "đối soát", "detailed_operations": [{"kind": "reconcile", "description": "r"}]}
        chain = analysis_to_chain(a, n_sources=1)
        assert "reconcile" not in [o.kind for o in chain.ops]  # cannot reconcile one source

    def test_reconcile_drops_redundant_merge(self):
        a = {"detailed_operations": [{"kind": "merge", "description": "m"}, {"kind": "reconcile", "description": "r"}]}
        chain = analysis_to_chain(a, n_sources=2)
        assert [o.kind for o in chain.ops] == ["reconcile"]  # reconcile already fans the 2 in

    def test_never_empty_floor_is_transform(self):
        chain = analysis_to_chain({"detailed_operations": []}, n_sources=1)
        assert chain.ops and chain.ops[0].kind == "transform"

    def test_ops_carry_description_and_analysis_provenance(self):
        a = {"detailed_operations": [
            {"kind": "merge", "description": "Gộp nguồn", "source_br": ["BR-06"]},
            {"kind": "transform", "description": "Làm sạch"},
            {"kind": "detect", "description": "Phát hiện"},
        ]}
        chain = analysis_to_chain(a, n_sources=2)
        assert [o.kind for o in chain.ops] == ["merge", "transform", "detect"]
        for pos, o in enumerate(chain.ops):
            assert o.provenance["entry_mode"] == ENTRY_MODE_ANALYSIS
            assert o.provenance["intake_idx"] == pos  # chain position, not detailed index
        # Description matched by kind (the analyst's wording carried into the canonical op).
        assert chain.ops[0].description == "Gộp nguồn"
        assert chain.ops[1].description == "Làm sạch"

    def test_normalized_differs_from_passthrough_same_input(self):
        # The dual behavior: pass-through (n_sources=None) is raw 1:1; normalized injects
        # the coherent fan-in head — both still a CanonicalOpChain.
        a = {"detailed_operations": [
            {"kind": "transform", "description": "clean"},
            {"kind": "detect", "description": "chk"},
        ]}
        assert [o.kind for o in analysis_to_chain(a).ops] == ["transform", "detect"]
        assert [o.kind for o in analysis_to_chain(a, n_sources=2).ops] == ["merge", "transform", "detect"]

    def test_is_reconciliation_and_detailed_op_for_kind_helpers(self):
        from services.runtime.ai.work_chain import detailed_op_for_kind, is_reconciliation
        assert is_reconciliation({"summary": "đối soát X"}) is True
        assert is_reconciliation({"detailed_operations": [{"kind": "reconcile"}]}) is True
        assert is_reconciliation({"summary": "tổng hợp"}) is False
        a = {"detailed_operations": [{"kind": "merge", "description": "m", "source_br": ["BR-1"]}]}
        assert detailed_op_for_kind(a, "merge").get("source_br") == ["BR-1"]
        assert detailed_op_for_kind(a, "reconcile") == {}
        # A kind-match with an EMPTY description is NOT selected (matches the old
        # _op_description "first non-empty-description" rule that desc+source_br share).
        assert detailed_op_for_kind({"detailed_operations": [{"kind": "merge", "description": ""}]}, "merge") == {}


# ── Q2 naming helper: reuses resolve_persona SoT + unique within a team ───────


class TestAgentNameFor:
    def test_reuses_resolve_persona_base(self):
        assert agent_name_for(op_kind="reconcile", taken=set()) == resolve_persona(op_kind="reconcile")
        assert agent_name_for(op_kind="filter", taken=set()) == "An Lọc"

    def test_unique_within_team_via_numeric_suffix(self):
        taken: set[str] = set()
        n1 = agent_name_for(op_kind="filter", taken=taken)
        n2 = agent_name_for(op_kind="filter", taken=taken)
        n3 = agent_name_for(op_kind="filter", taken=taken)
        assert [n1, n2, n3] == ["An Lọc", "An Lọc 2", "An Lọc 3"]
        assert taken == {"An Lọc", "An Lọc 2", "An Lọc 3"}

    def test_context_anchored_names_stay_distinct(self):
        taken: set[str] = set()
        a = agent_name_for(op_kind="filter", context="CQT", taken=taken)
        b = agent_name_for(op_kind="filter", context="BI", taken=taken)
        assert a == "An Lọc (CQT)" and b == "An Lọc (BI)" and a != b

    def test_omitting_taken_uses_fresh_set(self):
        assert agent_name_for(op_kind="filter") == "An Lọc"

    def test_does_not_create_a_second_persona_table(self):
        # The helper resolves through the ONE registry — no parallel mapping.
        assert agent_name_for(archetype="fetch", taken=set()) == pr.PERSONA_BY_ARCHETYPE["fetch"]
