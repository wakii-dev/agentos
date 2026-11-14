"""Spec ``docs/specs/derive-date-format.html`` — date format for free-expression derives.

Covers T-3 (engine primitives), T-5 (boundary parse + refusals + R-3 no special path),
T-6 (sampling datetime flags) and T-7 (builder carries the user-declared formats).

The invariant under test throughout: a date column is parsed ONCE at the boundary with the
format the USER (or the file) supplies — the code never guesses, and a missing/wrong format
fails LOUD instead of producing a silently wrong column.
"""
from __future__ import annotations

import asyncio
import datetime as dt

import pandas as pd
import pytest

from services.api._intake_sampling import _column_datetime_meta, merge_sample_columns
from services.runtime.datetime_util import coerce_scalar, parse_series
from services.runtime.ai._intake_build_transforms import _build_transform_op
from services.runtime.operations import derive_column as dc
from services.runtime.operations._derive_dates import (
    MissingDateFormats,
    date_columns_in_expr,
    prepare_date_columns,
)
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import SAFE_FUNCTIONS, ExprEngine, check_expr

TEXT_FRAME = pd.DataFrame(
    {"ts": ["07/03/2026 22:30:00", "01/01/2026 08:00:00"], "amt": ["1,000", "2,000"]}
)
REAL_FRAME = pd.DataFrame({"ts": pd.to_datetime(["2026-03-07 22:30", "2026-01-01 08:00"])})


# ══════════════════════════════════════════════════════════════════════════════
# T-3 — engine primitives (R-2)
# ══════════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def row_ctx() -> dict:
    row = {
        "ts_start": dt.datetime(2026, 3, 7, 22, 30),
        "ts_end": dt.datetime(2026, 3, 8, 6, 15),
        # A column named like a bare helper WOULD be, proving the dt_ prefix rule.
        "hour": "SHADOW",
        "txt": "07/03/2026 22:30",
    }
    return {"col": row, **row}


def _ev(expr: str, ctx: dict):
    return ExprEngine().evaluate(expr, ctx)


def test_components_and_iso_weekday(row_ctx):
    assert _ev("dt_hour(col['ts_start'])", row_ctx) == 22
    assert _ev("dt_minute(col['ts_start'])", row_ctx) == 30
    assert _ev("dt_year(col['ts_start'])", row_ctx) == 2026
    # ISO weekday: 2026-03-07 is a Saturday → 6 (Mon=1 … Sun=7)
    assert _ev("dt_weekday(col['ts_start'])", row_ctx) == 6


def test_column_named_like_a_helper_does_not_shadow_it(row_ctx):
    """simpleeval resolves names (columns) BEFORE functions — hence the dt_ prefix rule."""
    assert _ev("dt_hour(ts_start)", row_ctx) == 22


def test_duration_arithmetic_and_deadline(row_ctx):
    assert round(_ev("dt_minutes_between(col['ts_start'], col['ts_end'])", row_ctx), 1) == 465.0
    assert _ev("dt_hours_between(col['ts_start'], col['ts_end'])", row_ctx) == pytest.approx(7.75)
    assert _ev("dt_at_time(dt_add_days(col['ts_start'], 1), 10, 0, 0)", row_ctx) == dt.datetime(
        2026, 3, 8, 10, 0
    )


def test_classification_crossing_midnight(row_ctx):
    assert _ev("'Dem' if dt_hour(col['ts_start']) >= 22 else 'Ngay'", row_ctx) == "Dem"
    assert _ev("'Dem' if dt_hour(col['ts_end']) >= 22 else 'Ngay'", row_ctx) == "Ngay"


def test_comparisons_are_none_safe(row_ctx):
    assert _ev("dt_le(col['ts_start'], col['ts_end'])", row_ctx) is True
    assert _ev("dt_gt(col['ts_start'], col['ts_end'])", row_ctx) is False
    # A missing moment must branch, never raise.
    assert _ev("dt_le(null, col['ts_end'])", row_ctx) is False
    assert _ev("dt_hour(null)", row_ctx) is None
    assert _ev("dt_text(null, 'dd/MM/yyyy')", row_ctx) == ""


def test_nat_is_missing_at_the_public_datetime_primitive_boundary():
    assert coerce_scalar(pd.NaT) is None
    assert _ev("dt_hour(value)", {"value": pd.NaT}) is None
    assert _ev("dt_days_between(start, end)", {"start": pd.NaT, "end": pd.NaT}) is None


def test_text_render_uses_explicit_format(row_ctx):
    assert _ev("dt_text(col['ts_end'], 'dd/MM/yyyy HH:mm')", row_ctx) == "08/03/2026 06:15"


def test_expression_never_guesses_a_text_date(row_ctx):
    """A raw text date is NOT parsed inside the expression — that is the boundary's job."""
    assert _ev("dt_hour(col['txt'])", row_ctx) is None


@pytest.mark.parametrize(
    "forbidden",
    ["col['ts_start'].hour", "(col['ts_end'] - col['ts_start']).total_seconds()"],
)
def test_sandbox_still_refuses_datetime_attribute_access(row_ctx, forbidden):
    with pytest.raises(Exception):
        _ev(forbidden, row_ctx)


def test_vocabulary_is_prefixed_and_check_expr_accepts_it():
    dt_names = [name for name in SAFE_FUNCTIONS if name.startswith("dt_")]
    assert len(dt_names) >= 18
    # No bare-noun helper may be added (a column of the same name would shadow it).
    for name in SAFE_FUNCTIONS:
        assert name not in {"hour", "minute", "second", "year", "month", "day", "weekday"}
    check_expr("dt_minutes_between(col['a'], col['b'])")


# ══════════════════════════════════════════════════════════════════════════════
# T-5 — boundary parse, refusals, and no datetime-specific large-file path
# ══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("dt_hour(col['Thời gian vào'])", ["Thời gian vào"]),
        ("dt_minutes_between(a, b)", ["a", "b"]),
        ("dt_at_time(dt_add_days(col['x'], 1), 10, 0, 0)", ["x"]),
        ("num(col['amount']) - num(col['fee'])", []),  # no dt_* call → not a date derive
        ("dt_hour(null)", []),
        ("not an expression ((", []),
    ],
)
def test_date_columns_in_expr(expr, expected):
    assert date_columns_in_expr(expr) == expected


def test_text_column_parsed_once_with_declared_format_without_mutating_caller():
    out = prepare_date_columns(TEXT_FRAME, ["dt_hour(col['ts'])"], {"ts": "dd/MM/yyyy HH:mm:ss"})
    assert pd.api.types.is_datetime64_any_dtype(out["ts"])
    assert list(out["ts"].dt.hour) == [22, 8]
    assert not pd.api.types.is_datetime64_any_dtype(TEXT_FRAME["ts"])


def test_real_date_column_needs_no_format():
    assert prepare_date_columns(REAL_FRAME, ["dt_hour(col['ts'])"], None) is REAL_FRAME


def test_object_backed_excel_dates_need_no_format():
    frame = pd.DataFrame({
        "ts": pd.Series(
            [dt.datetime(2026, 3, 7, 22, 30), dt.date(2026, 1, 1), None],
            dtype=object,
        )
    })
    assert prepare_date_columns(frame, ["dt_hour(col['ts'])"], None) is frame
    out = _run_derive(
        {"derivations": [{"as": "gio", "expr": "dt_hour(col['ts'])"}]},
        frame,
    )
    assert out["gio"].iloc[0] == 22
    assert out["gio"].iloc[1] == 0
    assert pd.isna(out["gio"].iloc[2])


def test_mixed_real_date_and_text_remains_text_and_requires_format():
    frame = pd.DataFrame({
        "ts": pd.Series(
            [dt.datetime(2026, 3, 7, 22, 30), "07/03/2026 08:00:00", None],
            dtype=object,
        )
    })
    with pytest.raises(MissingDateFormats) as excinfo:
        prepare_date_columns(frame, ["dt_hour(col['ts'])"], None)
    assert excinfo.value.columns == ["ts"]


@pytest.mark.parametrize(
    ("formats", "missing"),
    [
        (None, ["Bat_dau", "Ket_thuc"]),
        ({"Bat_dau": "dd/MM/yyyy HH:mm:ss"}, ["Ket_thuc"]),
    ],
)
def test_duration_requires_format_for_every_text_date_column(formats, missing):
    frame = pd.DataFrame({
        "Bat_dau": ["07/03/2026 22:30:00", None],
        "Ket_thuc": ["07/03/2026 23:00:00", None],
    })
    with pytest.raises(MissingDateFormats) as excinfo:
        prepare_date_columns(
            frame,
            ["dt_minutes_between(col['Bat_dau'], col['Ket_thuc'])"],
            formats,
        )
    assert excinfo.value.columns == missing


def test_missing_format_refuses_with_machine_readable_columns():
    with pytest.raises(MissingDateFormats) as excinfo:
        prepare_date_columns(TEXT_FRAME, ["dt_hour(col['ts'])"], None)
    assert excinfo.value.columns == ["ts"]
    assert "định dạng ngày" in str(excinfo.value)


def test_wrong_format_refuses_naming_column_and_format():
    with pytest.raises(OperationError) as excinfo:
        prepare_date_columns(TEXT_FRAME, ["dt_hour(col['ts'])"], {"ts": "yyyy-MM-dd"})
    assert not isinstance(excinfo.value, MissingDateFormats)
    assert "yyyy-MM-dd" in str(excinfo.value) and "ts" in str(excinfo.value)


def test_wrong_format_with_blank_row_still_refuses_fail_loud():
    """A blank is missing input, not a successful parse that can mask a wrong format."""
    # Mirrors the E2E regression: ISO-like text plus a declared slash-based format parses
    # zero actual values; the blank row must not make that look partially successful.
    frame = pd.DataFrame({"ts": ["2026-03-07 22:30:00", None]})
    parsed = parse_series(frame["ts"], "mm/dd/yyyy hh:mm:ss")
    assert (parsed.failed, parsed.total, parsed.all_failed) == (1, 1, True)
    with pytest.raises(OperationError, match="mm/dd/yyyy hh:mm:ss"):
        prepare_date_columns(
            frame,
            ["dt_hour(col['ts'])"],
            {"ts": "mm/dd/yyyy hh:mm:ss"},
        )


def test_all_blank_column_is_missing_input_not_wrong_format():
    parsed = parse_series(pd.Series([None, ""]), "dd/MM/yyyy HH:mm:ss")
    assert (parsed.failed, parsed.total, parsed.all_failed) == (0, 0, False)


def test_non_date_derive_is_untouched():
    assert prepare_date_columns(TEXT_FRAME, ["num(col['amt']) * 2"], None) is TEXT_FRAME


def _run_derive(params: dict, frame: pd.DataFrame) -> pd.DataFrame:
    return asyncio.run(dc.execute(params, frame, OpContext(expr=ExprEngine())))


def test_op_end_to_end_text_with_format():
    out = _run_derive(
        {
            "derivations": [{"as": "gio", "expr": "dt_hour(col['ts'])"}],
            "column_formats": {"ts": "dd/MM/yyyy HH:mm:ss"},
        },
        TEXT_FRAME,
    )
    assert list(out["gio"]) == [22, 8]


def test_op_end_to_end_real_date_without_format():
    out = _run_derive({"derivations": [{"as": "gio", "expr": "dt_hour(col['ts'])"}]}, REAL_FRAME)
    assert list(out["gio"]) == [22, 8]


def test_composed_date_classification_keeps_null_row_without_aborting_batch():
    frame = pd.DataFrame({"ts": ["07/03/2026 22:30:00", "", "01/01/2026 08:00:00"]})
    out = _run_derive(
        {
            "derivations": [
                {"as": "ca", "expr": "'Dem' if dt_hour(col['ts']) >= 22 else 'Ngay'"}
            ],
            "column_formats": {"ts": "dd/MM/yyyy HH:mm:ss"},
        },
        frame,
    )
    assert out["ca"].iloc[0] == "Dem"
    assert pd.isna(out["ca"].iloc[1])
    assert out["ca"].iloc[2] == "Ngay"


def test_composed_date_duration_keeps_null_row_without_aborting_batch():
    frame = pd.DataFrame(
        {
            "a": ["07/03/2026 22:30:00", ""],
            "b": ["07/03/2026 23:00:00", "08/03/2026 01:00:00"],
        }
    )
    out = _run_derive(
        {
            "derivations": [
                {"as": "minutes", "expr": "round(dt_minutes_between(col['a'], col['b']), 2)"}
            ],
            "column_formats": {
                "a": "dd/MM/yyyy HH:mm:ss",
                "b": "dd/MM/yyyy HH:mm:ss",
            },
        },
        frame,
    )
    assert out["minutes"].iloc[0] == 30.0
    assert pd.isna(out["minutes"].iloc[1])


def test_null_date_does_not_hide_unrelated_authoring_type_error():
    frame = pd.DataFrame({"ts": [""], "amount": [1]})
    with pytest.raises(OperationError, match="TypeError"):
        _run_derive(
            {
                "derivations": [
                    {
                        "as": "bad",
                        "expr": "(dt_hour(col['ts']), col['amount'] + 'x')[1]",
                    }
                ],
                "column_formats": {"ts": "dd/MM/yyyy HH:mm:ss"},
            },
            frame,
        )


def test_op_refuses_when_format_missing():
    with pytest.raises(MissingDateFormats) as excinfo:
        _run_derive({"derivations": [{"as": "gio", "expr": "dt_hour(col['ts'])"}]}, TEXT_FRAME)
    assert excinfo.value.columns == ["ts"]


def test_source_date_column_keeps_original_text_in_output():
    """R-8 fidelity: a column the derive only READS via ``dt_*`` must keep its ORIGINAL text
    in the output — the boundary parse is eval-only, not an output mutation. Otherwise the
    source ``31/07/2026 21:35:59`` would export as ``2026-07-31T21:35:59`` (datetime64 ISO)."""
    frame = pd.DataFrame({"Requested time": ["31/07/2026 21:35:59", "01/01/2026 23:00:00"]})
    out = _run_derive(
        {
            "derivations": [
                {"as": "Ca", "expr": "'Dem' if dt_hour(col['Requested time']) >= 22 else 'Ngay'"}
            ],
            "column_formats": {"Requested time": "dd/MM/yyyy HH:mm:ss"},
        },
        frame,
    )
    assert list(out["Ca"]) == ["Ngay", "Dem"]  # 21:35 → Ngay (<22), 23:00 → Dem
    # Source column NOT converted to datetime64 — stays the exact original text.
    assert not pd.api.types.is_datetime64_any_dtype(out["Requested time"])
    assert list(out["Requested time"]) == ["31/07/2026 21:35:59", "01/01/2026 23:00:00"]


def test_chaining_still_sees_parsed_moment_despite_text_preservation():
    """Eval still runs on parsed moments (chaining + dt_* unaffected): a later derivation
    reads an earlier derived column while the date column is preserved as text in output."""
    frame = pd.DataFrame({"ts": ["07/03/2026 22:30:00", "01/01/2026 08:00:00"]})
    out = _run_derive(
        {
            "derivations": [
                {"as": "gio", "expr": "dt_hour(col['ts'])"},
                {"as": "khung", "expr": "'khuya' if col['gio'] >= 22 else 'sang'"},
            ],
            "column_formats": {"ts": "dd/MM/yyyy HH:mm:ss"},
        },
        frame,
    )
    assert list(out["gio"]) == [22, 8]
    assert list(out["khung"]) == ["khuya", "sang"]
    assert list(out["ts"]) == ["07/03/2026 22:30:00", "01/01/2026 08:00:00"]  # text preserved


def test_explicit_overwrite_of_date_column_is_respected():
    """Restoration protects only READ-only columns: if the user explicitly targets the SAME
    column as an output (``as == source``), the computed value wins (not restored to text)."""
    frame = pd.DataFrame({"ts": ["07/03/2026 22:30:00"]})
    out = _run_derive(
        {
            "derivations": [{"as": "ts", "expr": "dt_hour(col['ts'])"}],
            "column_formats": {"ts": "dd/MM/yyyy HH:mm:ss"},
        },
        frame,
    )
    assert list(out["ts"]) == [22]


def test_real_excel_date_column_unchanged_by_restore():
    """A real Excel-date column (R-6) is already datetime64 and never parsed — restoration is
    a harmless no-op; it stays a moment (the user's file already carried a real date)."""
    out = _run_derive(
        {"derivations": [{"as": "gio", "expr": "dt_hour(col['ts'])"}]}, REAL_FRAME
    )
    assert list(out["gio"]) == [22, 8]
    assert pd.api.types.is_datetime64_any_dtype(out["ts"])


def test_no_datetime_specific_large_file_branch():
    """R-3: time formulas use the SAME large-file policy as any other free expression."""
    import inspect

    from services.runtime.operations import _chunked_ops

    derive_src = inspect.getsource(dc)
    chunk_src = inspect.getsource(_chunked_ops)
    for marker in ("_VEC_DATETIME", "_vectorised_dt", "dt_diff", "dt_part", "dt_at_time"):
        assert marker not in derive_src, f"datetime special case leaked into derive_column: {marker}"
        assert marker not in chunk_src, f"datetime special case leaked into _chunked_ops: {marker}"


# ══════════════════════════════════════════════════════════════════════════════
# T-6 — sampling flags real date columns (R-6)
# ══════════════════════════════════════════════════════════════════════════════

def test_column_meta_flags_only_real_date_columns():
    frame = pd.DataFrame(
        {
            "ngay_that": pd.to_datetime(["2026-03-07", "2026-01-01"]),
            "ngay_chu": ["07/03/2026", "01/01/2026"],
            "so": [1, 2],
        }
    )
    assert _column_datetime_meta(frame) == {"ngay_that": {"is_datetime": True}}


def test_column_meta_flags_object_backed_real_dates_but_never_date_text():
    frame = pd.DataFrame({
        "object_dates": pd.Series(
            [dt.datetime(2026, 3, 7), dt.date(2026, 1, 1), None], dtype=object
        ),
        "mixed": pd.Series(
            [dt.datetime(2026, 3, 7), "01/01/2026", None], dtype=object
        ),
        "iso_text": ["2026-03-07", "2026-01-01", None],
        "all_missing": pd.Series([None, None, None], dtype=object),
    })
    assert _column_datetime_meta(frame) == {"object_dates": {"is_datetime": True}}


def test_column_meta_degrades_safely():
    assert _column_datetime_meta("not a frame") == {}


def test_slot_merge_lifts_flags_and_keeps_them_across_uploads():
    spec = merge_sample_columns(
        None,
        "intake:src",
        {
            "filename": "a.xlsx",
            "columns": ["ngay_that", "so"],
            "column_meta": {"ngay_that": {"is_datetime": True}},
        },
    )
    slot = spec["sample_columns"]["intake:src"]
    assert slot["column_meta"] == {"ngay_that": {"is_datetime": True}}

    # A later text-only upload must not erase what the first file established.
    spec2 = merge_sample_columns(spec, "intake:src", {"filename": "b.csv", "columns": ["ngay_chu"]})
    slot2 = spec2["sample_columns"]["intake:src"]
    assert slot2["column_meta"] == {"ngay_that": {"is_datetime": True}}
    assert slot2["columns"] == ["ngay_that", "so", "ngay_chu"]


# ══════════════════════════════════════════════════════════════════════════════
# T-7 — the builder carries the user-declared formats (R-8), not the LLM hint
# ══════════════════════════════════════════════════════════════════════════════

def test_builder_carries_trimmed_formats_and_drops_blanks_and_hint():
    op, issue = _build_transform_op(
        "d1",
        "derive",
        {
            "field": "SoPhut",
            "expr": "dt_minutes_between(col['vao'], col['ra'])",
            "date_columns": ["vao", "ra"],  # LLM detection = UI hint only
            "column_formats": {"vao": " dd/MM/yyyy HH:mm:ss ", "ra": ""},
        },
        ["src"],
    )
    assert issue is None
    assert op["params"]["column_formats"] == {"vao": "dd/MM/yyyy HH:mm:ss"}
    assert "date_columns" not in op["params"]


def test_builder_omits_formats_when_none_given():
    op, _ = _build_transform_op("d2", "derive", {"field": "X", "expr": "num(col['a']) + 1"}, ["src"])
    assert "column_formats" not in op["params"]


def test_op_schema_accepts_formats_and_rejects_a_bad_shape():
    from services.runtime.ai._skill_factory import op_to_skill
    from services.runtime.specs.validator import validate_skill_spec

    op, _ = _build_transform_op(
        "d3",
        "derive",
        {
            "field": "gio",
            "expr": "dt_hour(col['ts'])",
            "column_formats": {"ts": "dd/MM/yyyy HH:mm:ss"},
        },
        ["src"],
    )
    spec, _node = op_to_skill(
        "an_test",
        dict(op, input_ref="src"),
        skill_type="transform",
        op_label="derive",
        mission="t",
        node_desc="t",
        input_refs=["src"],
    )
    assert validate_skill_spec(spec).ok

    bad_op = dict(spec["operations"][0])
    bad_op["params"] = {**bad_op["params"], "column_formats": {"ts": 5}}
    bad_spec = {**spec, "operations": [bad_op]}
    assert not validate_skill_spec(bad_spec).ok


def test_extractor_teaches_detection_without_format_authority():
    import inspect

    from services.runtime.ai import intake_schema_defs
    from services.runtime.ai._intake_extractor_prompt import _SYSTEM_PROMPT

    assert "date_columns" in _SYSTEM_PROMPT
    assert "never from you" in _SYSTEM_PROMPT
    assert "date_columns" in inspect.getsource(intake_schema_defs)


# ══════════════════════════════════════════════════════════════════════════════
# R-9 — build-tier rewrite of forbidden datetime idioms → dt_* (semantics-preserving)
# ══════════════════════════════════════════════════════════════════════════════

from services.runtime.specs.expr_datetime_rewrite import rewrite_datetime_idioms as _rw


@pytest.mark.parametrize(
    ("src", "want"),
    [
        ("col['Requested time'].hour > 8", "dt_hour(col['Requested time']) > 8"),
        ("(col['b'] - col['a']).total_seconds() / 60", "dt_seconds_between(col['a'], col['b']) / 60"),
        ("col['x'].normalize()", "dt_at_time(col['x'], 0, 0, 0)"),
        ("col['x'].replace(hour=10, minute=0, second=0)", "dt_at_time(col['x'], 10, 0, 0)"),
        (
            "col['x'].normalize() + __import__('pandas').Timedelta(days=1, hours=10)",
            "dt_add(dt_at_time(col['x'], 0, 0, 0), days=1, hours=10)",
        ),
    ],
)
def test_rewrite_maps_forbidden_idioms(src, want):
    got = _rw(src)
    assert got == want
    for banned in (".hour", "total_seconds", "__import__", ".normalize", ".replace"):
        assert banned not in got


def test_rewrite_leaves_unmappable_and_is_idempotent():
    # .weekday() is deliberately NOT mapped (Mon=0 vs ISO Mon=1 + None-safety) → fail-loud.
    assert _rw("col['x'].weekday()") == "col['x'].weekday()"
    # already-safe expression is untouched.
    assert _rw("dt_hour(col['x'])") == "dt_hour(col['x'])"
    # broken syntax returned unchanged (engine reports the real error).
    assert _rw("col['x'].hour ((") == "col['x'].hour (("


def test_rewritten_expressions_run_with_original_semantics():
    e = ExprEngine()
    row = {"a": dt.datetime(2026, 3, 7, 9, 0, 0), "b": dt.datetime(2026, 3, 7, 9, 5, 30)}
    ctx = {"col": row, **row}
    assert e.evaluate(_rw("(col['b'] - col['a']).total_seconds() / 60"), ctx) == 5.5
    assert e.evaluate(_rw("'Ngay' if col['a'].hour >= 8 else 'Dem'"), ctx) == "Ngay"
    assert e.evaluate(
        _rw("col['a'].normalize() + __import__('pandas').Timedelta(days=1, hours=10)"), ctx
    ) == dt.datetime(2026, 3, 8, 10, 0, 0)
    assert e.evaluate(_rw("col['a'].replace(hour=23, minute=59, second=59)"), ctx) == dt.datetime(
        2026, 3, 7, 23, 59, 59
    )


def test_builder_rewrites_derive_expression():
    """The build stores the safe dt_* form, so the persisted op is runnable (R-9)."""
    op, issue = _build_transform_op(
        "d1",
        "derive",
        {"field": "Ca", "expr": "'Dem' if col['Requested time'].hour >= 22 else 'Ngay'",
         "date_columns": ["Requested time"]},
        ["src"],
    )
    assert issue is None
    built_expr = op["params"]["derivations"][0]["expr"]
    assert "dt_hour(col['Requested time'])" in built_expr
    assert ".hour" not in built_expr


def test_replace_partial_is_left_for_failloud_not_silently_shifted():
    """R-9 semantics: a PARTIAL ``.replace`` keeps the clock fields it is not given, which
    ``dt_at_time`` cannot express (it zeroes them). Only the FULL hour+minute+second triple
    maps; anything partial/extra is left UNCHANGED for the sandbox to reject — never a
    silently shifted moment."""
    for src in (
        "col['x'].replace(hour=10)",                                    # keeps minute/second
        "col['x'].replace(minute=0)",                                   # keeps hour → would go midnight
        "col['x'].replace(second=0)",                                   # keeps hour/minute
        "col['x'].replace(hour=1, minute=2, second=3, microsecond=0)",  # extra keyword
    ):
        got = _rw(src)
        assert "dt_at_time" not in got, f"partial replace silently mapped: {src} → {got}"
        assert ".replace(" in got
    # The full triple is the ONLY semantics-preserving rewrite.
    assert _rw("col['x'].replace(hour=1, minute=2, second=3)") == "dt_at_time(col['x'], 1, 2, 3)"


def test_partial_replace_preserves_other_fields_when_run_via_sandbox():
    """A lone ``.replace(hour=…)`` must NOT be rewritten into a minute/second-zeroing form;
    left unmapped, the sandbox rejects the attribute call loudly (fail-loud, no wrong value)."""
    e = ExprEngine()
    row = {"a": dt.datetime(2026, 3, 7, 9, 42, 17)}
    ctx = {"col": row, **row}
    with pytest.raises(Exception):
        e.evaluate(_rw("col['a'].replace(hour=23)"), ctx)


def test_trial_error_meta_surfaces_missing_date_formats():
    """R-7 / OQ-1 producer: the trial error envelope carries the machine-readable column
    list from ``MissingDateFormats`` so the FE can name the exact column(s) needing a format.
    A plain OperationError carries NO such key (no false positive)."""
    from services.runtime.specs.trial import _error_meta

    meta = _error_meta(MissingDateFormats("thiếu định dạng", ["ts", "ra"], kind="derive_column"))
    assert meta["missing_date_formats"] == ["ts", "ra"]
    assert meta["error_code"] == "derive_column"

    plain = _error_meta(OperationError("boom", kind="derive_column"))
    assert "missing_date_formats" not in plain


def test_missing_date_formats_is_operation_error_so_trial_catches_it():
    """The trial runner catches ``OperationError``; MissingDateFormats MUST be a subclass so
    a missing-format refusal is surfaced (not an uncaught crash)."""
    assert issubclass(MissingDateFormats, OperationError)


# ══════════════════════════════════════════════════════════════════════════════
# R-10 — format tokens: case-insensitive, month/minute by position
# ══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    ("fmt", "want"),
    [
        ("dd/mm/yyyy hh:mm:ss", "%d/%m/%Y %H:%M:%S"),  # all lower → still correct
        ("dd/MM/yyyy HH:mm:ss", "%d/%m/%Y %H:%M:%S"),  # canonical case
        ("dd/mm/yyyy", "%d/%m/%Y"),                    # date only → mm = month
        ("HH:mm:ss", "%H:%M:%S"),                      # time only → mm = minute
        ("yyyy-MM-dd", "%Y-%m-%d"),
        ("%d/%m/%Y", "%d/%m/%Y"),                      # strftime passes through
    ],
)
def test_format_tokens_case_and_position(fmt, want):
    from services.runtime.datetime_util import friendly_to_strftime

    assert friendly_to_strftime(fmt) == want


def test_lowercase_format_parses_correctly_end_to_end():
    """The user's lowercase 'dd/mm/yyyy hh:mm:ss' must parse month/hour correctly."""
    out = prepare_date_columns(
        pd.DataFrame({"ts": ["07/03/2026 22:30:00"]}),
        ["dt_hour(col['ts'])", "dt_month(col['ts'])"],
        {"ts": "dd/mm/yyyy hh:mm:ss"},
    )
    assert out["ts"].iloc[0] == pd.Timestamp("2026-03-07 22:30:00")


def test_blank_format_is_rejected_not_defaulted():
    from services.runtime.datetime_util import friendly_to_strftime

    with pytest.raises(ValueError):
        friendly_to_strftime("")


# ── #1874: declared ISO-8601 column format (API payloads, real OMS shape) ─────────────

_OMS_ISO = pd.Series([
    "2023-08-15T07:58:57.723201",        # no fraction digits fixed, no offset
    "2023-08-15T07:59:33",               # no fraction
    "2023-08-15T07:59:33.155623+00:00",  # explicit UTC offset
    "2023-08-15T09:00:00+07:00",         # VN offset → normalised to UTC
    "",                                  # blank = missing, not a failure
])


def test_parse_series_iso8601_reads_every_real_oms_shape():
    result = parse_series(_OMS_ISO, "ISO8601")
    assert result.failed == 0 and result.total == 4
    got = result.series.tolist()
    assert got[0] == pd.Timestamp("2023-08-15 07:58:57.723201")
    assert got[1] == pd.Timestamp("2023-08-15 07:59:33")
    assert got[2] == pd.Timestamp("2023-08-15 07:59:33.155623")
    assert got[3] == pd.Timestamp("2023-08-15 02:00:00")
    assert pd.isna(got[4])
    assert result.series.dt.tz is None


def test_parse_series_iso8601_is_case_insensitive_and_still_fails_loud():
    assert parse_series(_OMS_ISO, "iso8601").failed == 0
    bad = parse_series(pd.Series(["15/08/2023", "not a date"]), "ISO8601")
    assert bad.all_failed


def test_derive_column_with_declared_iso8601_renders_vn_time():
    frame = pd.DataFrame({"createdDate": ["2023-08-15T07:58:57.723201", "2023-08-15T07:59:33"]})
    out = _run_derive({
        "column_formats": {"createdDate": "ISO8601"},
        "derivations": [{"as": "at", "expr": "dt_text(dt_add(createdDate, hours=7), 'dd/MM/yyyy HH:mm:ss')"}],
    }, frame)
    assert out["at"].tolist() == ["15/08/2023 14:58:57", "15/08/2023 14:59:33"]


# ── #2061 review N1: an offset-less ISO value never inherits a neighbour's offset ───────────
@pytest.mark.parametrize("order", [
    ["10:00", "10:00+07:00", "10:00", "10:00Z", "10:00"],
    ["10:00+07:00", "10:00", "10:00Z", "10:00", "10:00-05:30"],
    ["10:00", "10:00", "10:00+07:00"],
    ["10:00Z", "10:00+07:00", "10:00"],
])
def test_parse_series_iso8601_reads_each_value_by_its_own_offset(order):
    """pandas 2.3.3 (format="ISO8601", utc=True) lets an offset-less value take the offset of
    the nearest offset-bearing value above it; the declared ISO-8601 column must read every
    value on its own: an offset converted exactly, none = UTC (red when reverted)."""
    expected = {"10:00": "10:00", "10:00Z": "10:00", "10:00+07:00": "03:00",
                "10:00-05:30": "15:30"}
    values = pd.Series([f"2026-11-13T{v[:5]}:00{v[5:]}" for v in order])
    result = parse_series(values, "ISO8601")
    assert result.failed == 0
    assert [t.strftime("%H:%M") for t in result.series] == [expected[v] for v in order]


def test_an_hours_only_offset_is_an_offset_and_a_bare_date_is_not():
    """#2061 review 3 F2: ``+07`` (hours only) is an offset — the offset-less value after it
    must not inherit it; a bare date ``2026-11-04`` ends in ``-04`` but carries no offset."""
    values = pd.Series(["2026-11-13T10:00:00+07", "2026-11-13T10:00:00", "2026-11-13",
                        "2026-11-13T10:00:00"])
    result = parse_series(values, "ISO8601")
    assert [t.strftime("%d %H:%M") for t in result.series] == [
        "13 03:00", "13 10:00", "13 00:00", "13 10:00"]


@pytest.mark.parametrize("odd", ["2026-11-13T10:00:00 +07:00", "2026-11-13T10:00:00+07:00:00",
                                 " 2026-11-13T10:00:00+07:00 "])
def test_no_spelling_of_an_offset_leaks_into_an_offset_less_neighbour(odd):
    """#2061 review 4 N1: pandas reads ``… +07:00`` (space) as offset-bearing; a value the
    offset rule does not classify is parsed ALONE, so its neighbour keeps the UTC reading."""
    from services.runtime.datetime_util import parse_iso8601_utc

    out = parse_iso8601_utc(pd.Series([odd, "2026-11-13T10:00:00", odd, "2026-11-13T10:00:00"]))
    assert [None if pd.isna(t) else t.strftime("%H:%M") for t in out][1::2] == ["10:00", "10:00"]
    if "+07:00:00" not in odd:
        assert out.iloc[0].strftime("%H:%M") == "03:00"


def test_the_offset_rule_matches_what_pandas_parses():
    """#2061 review 4 N3: a lower-case ``z`` is no offset (pandas cannot read it); blanks around
    a value do not change its class."""
    from services.runtime.datetime_util import ISO_OFFSET_RE, parse_iso8601_utc

    assert not ISO_OFFSET_RE.search("2026-11-13T10:00:00z")
    assert pd.isna(parse_iso8601_utc(pd.Series(["2026-11-13T10:00:00z"])).iloc[0])
    assert ISO_OFFSET_RE.search(" 2026-11-13T10:00:00Z ".strip())
    assert not ISO_OFFSET_RE.search("2026-11-13")


def test_the_reconcile_time_column_reads_each_value_by_its_own_offset():
    from services.runtime.operations._time_window_match import _parse_times

    frame = pd.DataFrame({"t": ["2026-11-13T10:00:00", "2026-11-13T10:00:00+07:00",
                                "2026-11-13T10:00:00"]})
    assert [t.strftime("%H:%M") for t in _parse_times(frame, "t", "left")] == [
        "10:00", "03:00", "10:00"]


def test_datetime_values_are_parsed_in_bulk_not_one_by_one(monkeypatch):
    """Review #2061 final P2: a column of real datetimes (e.g. Excel cells) must not fall to
    the per-value path — same result as before, zero single-value parses."""
    import datetime as dt

    import pandas as pd

    from services.runtime import datetime_util as du

    calls = []
    monkeypatch.setattr(du, "_one_iso8601_utc", lambda v: calls.append(v) or pd.NaT)
    naive = pd.Series([dt.datetime(2026, 11, 4, 10, 0), pd.Timestamp("2026-11-04 11:00")])
    aware = pd.Series([pd.Timestamp("2026-11-04T10:00:00+07:00"), dt.datetime(2026, 11, 4, 10, 0)],
                      dtype=object)
    typed = pd.to_datetime(pd.Series(["2026-11-04 10:00", "2026-11-04 12:00"]))
    assert list(du.parse_iso8601_utc(naive).dt.strftime("%H:%M")) == ["10:00", "11:00"]
    assert list(du.parse_iso8601_utc(aware).dt.strftime("%H:%M")) == ["03:00", "10:00"]
    assert list(du.parse_iso8601_utc(typed).dt.strftime("%H:%M")) == ["10:00", "12:00"]
    assert calls == []
