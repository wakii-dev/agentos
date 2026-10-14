"""Tests for the intake-lane wiring of the ``unpivot`` op (TD-0023).

Covers ONLY the wiring introduced in this batch (not the runtime op itself — that has
its own suite ``test_op_unpivot.py``, not the FE picker — that's TD-0022):

- ``intake_schema.TRANSFORM_OPS`` + ``TRANSFORM_OP_TO_PRIMITIVE``: the verb "unpivot"
  is offered to the extractor + maps to the run-time ``unpivot`` op.
- ``intake_mapper._map_transform``: an "unpivot" transform emits a rationale + gets a
  buildable ``transform``-primitive mapping.
- ``_intake_build_transforms._build_transform_op``: builds a well-formed ``unpivot`` op
  from picker params, including the ``value_vars`` auto-default.
- ``intake_column_check`` referenced/produced columns for ``unpivot``.
- ``_synth_params.synthesize_op_params("unpivot")``: default scaffold.
- ``persona_registry.PERSONA_BY_OP["unpivot"]``: named teammate.
"""

from services.runtime.ai import intake_mapper
from services.runtime.ai._intake_build_transforms import _build_transform_op
from services.runtime.ai._synth_params import synthesize_op_params
from services.runtime.ai.intake_column_check import (
    referenced_columns,
    produced_columns,
)
from services.runtime.ai.intake_schema import (
    TRANSFORM_OPS,
    TRANSFORM_OP_TO_PRIMITIVE,
    is_buildable_transform,
)
from services.runtime.ai.persona_registry import PERSONA_BY_OP, resolve_persona


# ── intake_schema surface ─────────────────────────────────────────────────────

def test_transform_ops_includes_unpivot():
    assert "unpivot" in TRANSFORM_OPS


def test_transform_op_to_primitive_maps_unpivot_to_unpivot():
    assert TRANSFORM_OP_TO_PRIMITIVE.get("unpivot") == "unpivot"


def test_is_buildable_transform_unpivot():
    assert is_buildable_transform("unpivot") is True


# ── intake_mapper ─────────────────────────────────────────────────────────────

def test_map_transform_unpivot_yields_transform_primitive_and_high_confidence():
    entry, unmapped = intake_mapper._map_transform(
        0, {"op": "unpivot", "description": "Bung 7 cột lịch tuần thành hàng dọc"}
    )
    assert unmapped is None
    assert entry["primitive_kind"] == "transform"
    assert entry["primitive"] == "unpivot"
    assert entry["unknown"] is False
    assert entry["confidence"] >= 0.8
    assert "unpivot" in entry["rationale"]


def test_op_kind_to_agent_type_maps_unpivot_to_transform():
    # Cluster-agent-type picker: any transform verb that lowers to a ``transform``-family
    # primitive picks the ``transform`` archetype.
    assert intake_mapper._OP_KIND_TO_AGENT_TYPE["unpivot"] == "transform"


# ── _intake_build_transforms._build_transform_op ──────────────────────────────

def test_build_unpivot_op_with_full_picker_params():
    op, issue = _build_transform_op(
        "op_unpivot_0",
        "unpivot",
        {
            "id_vars": ["Mã NV"],
            "value_vars": ["Thứ 2 06/07/2026", "Thứ 3 07/07/2026"],
            "var_name": "Ngày",
            "value_name": "Ca",
            "dropna": True,
        },
        ["source_lich"],
    )
    assert issue is None
    assert op == {
        "id": "op_unpivot_0",
        "kind": "unpivot",
        "params": {
            "id_vars": ["Mã NV"],
            "value_vars": ["Thứ 2 06/07/2026", "Thứ 3 07/07/2026"],
            "var_name": "Ngày",
            "value_name": "Ca",
            "dropna": True,
        },
        "input_ref": "source_lich",
    }


def test_build_unpivot_op_omits_value_vars_when_picker_uses_auto():
    # "Auto" (every non-id column) is the natural default. When the picker doesn't list
    # value_vars, the op's own default kicks in — so the op params should NOT carry an
    # empty ``value_vars: []`` (which would fail-closed as "no columns to melt").
    op, issue = _build_transform_op(
        "op_unpivot_1",
        "unpivot",
        {"id_vars": ["Mã NV"], "var_name": "Ngày", "value_name": "Ca"},
        ["source_lich"],
    )
    assert issue is None
    assert "value_vars" not in op["params"]
    assert op["params"]["id_vars"] == ["Mã NV"]


def test_build_unpivot_op_accepts_alt_param_spellings():
    # A picker (or an LLM extractor) may spell ``var_name``/``value_name`` as ``var_col``
    # / ``value_col`` — accepted, canonicalised to the op's ``var_name``/``value_name``.
    op, issue = _build_transform_op(
        "op_unpivot_2",
        "unpivot",
        {"id_vars": ["Mã NV"], "var_col": "Ngày", "value_col": "Ca"},
        ["source_lich"],
    )
    assert issue is None
    assert op["params"]["var_name"] == "Ngày"
    assert op["params"]["value_name"] == "Ca"


def test_build_unpivot_op_scalar_id_vars_coerced_to_list():
    op, issue = _build_transform_op(
        "op_unpivot_3", "unpivot", {"id_vars": "Mã NV"}, ["source"],
    )
    assert issue is None
    assert op["params"]["id_vars"] == ["Mã NV"]


def test_build_unpivot_op_dropna_only_forwards_bool():
    # A non-bool ``dropna`` (e.g. the string "true") is DROPPED at build time so the op
    # falls back to its own default — never silently reinterpreted.
    op, issue = _build_transform_op(
        "op_unpivot_4",
        "unpivot",
        {"id_vars": ["k"], "dropna": "true"},
        ["src"],
    )
    assert issue is None
    assert "dropna" not in op["params"]


# ── intake_column_check ──────────────────────────────────────────────────────

def test_referenced_columns_for_unpivot_covers_id_vars_and_value_vars():
    cols = referenced_columns({
        "kind": "unpivot",
        "params": {
            "id_vars": ["Mã NV"],
            "value_vars": ["Thứ 2 06/07/2026", "Thứ 3 07/07/2026"],
            "var_name": "Ngày",  # OUTPUT column — must NOT be reported as a reference
            "value_name": "Ca",  # OUTPUT column — must NOT be reported as a reference
        },
    })
    assert cols == {"Mã NV", "Thứ 2 06/07/2026", "Thứ 3 07/07/2026"}


def test_referenced_columns_for_melt_alias():
    # "melt" is accepted as an alias (the pandas idiom + a common LLM spelling).
    cols = referenced_columns({
        "kind": "melt", "params": {"id_vars": ["a"], "value_vars": ["b", "c"]},
    })
    assert cols == {"a", "b", "c"}


def test_produced_columns_for_unpivot_covers_id_var_and_output_names():
    produced = produced_columns({
        "kind": "unpivot",
        "params": {"id_vars": ["Mã NV"], "var_name": "Ngày", "value_name": "Ca"},
    })
    assert produced == {"Mã NV", "Ngày", "Ca"}


def test_produced_columns_for_unpivot_defaults_when_names_absent():
    # Absent ``var_name``/``value_name`` → the op's own defaults surface so downstream
    # column-thread checks match (``variable`` / ``value``).
    produced = produced_columns({"kind": "unpivot", "params": {"id_vars": ["k"]}})
    assert produced == {"k", "variable", "value"}


# ── _synth_params ────────────────────────────────────────────────────────────

def test_synthesize_op_params_unpivot_default_scaffold():
    params = synthesize_op_params("unpivot")
    # A scaffold the user refines in Đặc tả — id_vars empty (needs picker fill), var/value
    # defaults so a partial refinement still validates schema. ``dropna`` on to match the
    # weekly-schedule "blank cell means no shift" semantic.
    assert params == {
        "id_vars": [],
        "var_name": "variable",
        "value_name": "value",
        "dropna": True,
    }


# ── persona_registry ────────────────────────────────────────────────────────

def test_persona_by_op_names_unpivot_agent():
    assert PERSONA_BY_OP.get("unpivot") == "An Bung Bảng"


def test_resolve_persona_prefers_op_over_archetype_for_unpivot():
    # An agent carrying archetype=transform + op_kind=unpivot should surface as
    # "An Bung Bảng" (the op-specific persona), NOT the archetype fallback "An Chuẩn Hoá".
    assert resolve_persona("transform", op_kind="unpivot") == "An Bung Bảng"
