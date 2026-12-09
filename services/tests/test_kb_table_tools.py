"""T-14 of ``docs/specs/kb-harness-wave-3.html`` — the four GENERIC table tools (R-6).

Red-when-reverted map (each class fails if its half of R-6 is reverted):

* ``TestRegistration`` — the four descriptors are registered through the ONE built-in
  path, read-only, ``low``/``L0``, no HITL, and the ``tool_catalog`` seed sees them.
  Drop the registration and the model is shown tools that do not exist.
* ``TestGenericNotPerCase`` — the descriptors carry no use-case vocabulary and the
  same four tools answer a table that has nothing to do with travel. Hardcode one
  table and this class fails (§0 "no per-case").
* ``TestRateTotalContract`` — **the key contract**: ``tbl_rate_total`` cannot reach a
  database, so a rate must come from ``tbl_lookup``. Give the handler a ``conn`` and
  this class fails.
* ``TestSchemaGate`` — arguments are validated against the REGISTERED schema before a
  handler runs; a smuggled identity key is dropped.
* ``TestDateSpan`` — inclusive counting + thresholds-as-data.
* ``TestLookup`` (real PG) — verbatim value + citation, accent-folded match,
  ambiguity returns candidates instead of electing a row.
* ``TestDescribe`` (real PG) — axes come from the rows the reader may SEE, so a
  quarantined table offers no coordinates.

Fixtures are synthetic and PII-clean; the two Vietnamese labels are TEST data (§3.2
allows a use-case word in a fixture, never in a production identifier — every
``table_key`` below is a generic ``tbl_*``).
"""
from __future__ import annotations

import jsonschema
import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import table_verify as tv
from services.runtime.tools import kb_table_tools as kt
from services.runtime.tools.builtin_tools import register_builtin_tools
from services.runtime.tools.registry import ToolRegistry

TENANT = "fptshop"

#: Source text the gate verifies cells against (synthetic, two different domains so
#: "generic" is demonstrated and not asserted).
SOURCE_RATE = ("Cấp 4 Nhóm 3 từ 31 ngày 150.000\n"
               "Cấp 4 Nhóm 1 từ 31 ngày 200.000")
SOURCE_SHIFT = "Ca đêm Bậc 2 45.000\nCa ngày Bậc 2 30.000"


@pytest.fixture()
def registry() -> ToolRegistry:
    """A FRESH registry with the real built-in registrations (never the singleton)."""
    reg = ToolRegistry()
    register_builtin_tools(reg)
    return reg


def _verdict(grid, source: str):
    return tv.verify_grid(grid, source_text=source, grid_source=tv.GRID_SOURCE_RAW)


def _collection(conn, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (name, tenant_id, source_type) "
                    "VALUES (%s, %s, 'manual') RETURNING id",
                    (f"t14-{tenant}-tools", tenant))
        return int(cur.fetchone()["id"])


def _seed(conn, *, table_key: str, rows: list[dict], source: str, grid,
          title: str = "Bảng định mức", measure: str = "rate", unit: str = "VNĐ/ngày",
          tenant: str = TENANT) -> int:
    """One published (or gate-held) table, written through the REAL store."""
    return tv.upsert_table(
        conn, tenant, table_key=table_key, title=title,
        verdict=_verdict(grid, source), measure=measure, unit=unit,
        axes=[{"key": "cap", "values": ["Cấp 4"]}], rows=rows, source_hash=table_key)


_RATE_ROWS = [
    {"keys": {"cap": "Cấp 4", "nhom": "Nhóm 3"}, "value_text": "150.000",
     "evidence_span": "Cấp 4 Nhóm 3 từ 31 ngày 150.000", "row_ord": 0},
    {"keys": {"cap": "Cấp 4", "nhom": "Nhóm 1"}, "value_text": "200.000",
     "evidence_span": "Cấp 4 Nhóm 1 từ 31 ngày 200.000", "row_ord": 1},
]
_SHIFT_ROWS = [
    {"keys": {"ca": "Ca đêm", "bac": "Bậc 2"}, "value_text": "45.000",
     "evidence_span": "Ca đêm Bậc 2 45.000", "row_ord": 0},
]


# ── registration + genericity ────────────────────────────────────────────────


class TestRegistration:
    """The four tools exist on the ONE registration path, read-only and ungated."""

    def test_all_four_are_registered_as_read_only_l0_without_hitl(self, registry):
        for name in ("tbl_describe", "tbl_lookup", "tbl_date_span", "tbl_rate_total"):
            descriptor = registry.lookup(name)
            assert descriptor is not None, f"{name} is not registered"
            assert descriptor.risk_level == "low"
            assert descriptor.delegation_level == "L0"
            # v3 has no ``requires_confirmation`` facet yet (the MCP branch adds it); HITL
            # is derived from the level, and L0 + low is below every approval gate.
            assert getattr(descriptor, "requires_confirmation", False) is False, \
                "a read tool needs no HITL"
            assert callable(descriptor.handler)

    def test_every_descriptor_validates_against_the_mcp_schema(self, registry):
        for name in kt.TOOL_NAMES:
            registry.lookup(name).validate()  # raises on a malformed descriptor

    def test_the_tool_catalog_seed_sees_them(self):
        """The catalogue derives from the live registrations — so an admin screen and
        ``/tools`` cannot disagree with this module."""
        from services.runtime.tools.tool_catalog_seed import tool_seed_rows

        rows = {r["name"]: r for r in tool_seed_rows()}
        for name in kt.TOOL_NAMES:
            assert rows[name]["risk_level"] == "low"
            assert rows[name]["delegation_level"] == "L0"

    def test_handlers_map_one_to_one_with_the_descriptors(self, registry):
        assert set(kt.HANDLERS) == set(kt.TOOL_NAMES)
        for name, handler in kt.HANDLERS.items():
            assert registry.lookup(name).handler is handler


class TestGenericNotPerCase:
    """No tool knows what a travel allowance is (§0: fix at the generic tier)."""

    def test_no_descriptor_names_a_use_case(self, registry):
        banned = ("công tác", "cong tac", "travel", "phụ cấp", "227")
        for name in kt.TOOL_NAMES:
            text = (registry.lookup(name).description + " "
                    + str(registry.lookup(name).input_schema)).lower()
            for word in banned:
                assert word not in text, f"{name} hardcodes the use case {word!r}"

    def test_the_input_schemas_take_a_table_key_not_a_table_name(self, registry):
        for name in ("tbl_describe", "tbl_lookup"):
            props = registry.lookup(name).input_schema["properties"]
            assert "table_key" in props, "a tool addresses ANY table by key"


# ── the key contract ─────────────────────────────────────────────────────────


class TestRateTotalContract:
    """R-6's load-bearing rule: ``tbl_rate_total`` KHÔNG tự tra rate."""

    def test_rate_is_required_by_the_schema(self, registry):
        schema = registry.lookup("tbl_rate_total").input_schema
        assert "rate" in schema["required"] and "quantity" in schema["required"]
        with pytest.raises(jsonschema.ValidationError):
            kt.validate_arguments("tbl_rate_total", {"quantity": 35}, registry)

    def test_the_handler_cannot_reach_a_database(self):
        """It takes no ``conn`` — so there is no code path from this tool to a rate.
        This is the structural half of the contract: remove it (hand the handler a
        conn and let it look a rate up) and every total stops being traceable."""
        import inspect

        params = inspect.signature(kt.tbl_rate_total).parameters
        assert "conn" not in params and "tenant_id" not in params
        assert "tbl_rate_total" in kt.DB_FREE_TOOLS

    def test_a_conn_pushed_in_anyway_is_dropped_not_honoured(self):
        out = kt.tbl_rate_total(rate=150000, quantity=2, conn=object(), tenant_id="x")
        assert out["total"] == 300000

    def test_it_multiplies_the_number_it_was_given(self):
        out = kt.tbl_rate_total(rate=150000, quantity=35, unit="VNĐ/ngày")
        assert out["total"] == 150000 * 35
        assert "150000 × 35" in out["formula"], "the formula is auditable"
        assert out["capped"] is False

    def test_a_cap_clamps_and_says_so(self):
        out = kt.tbl_rate_total(rate=150000, quantity=35, cap=5_000_000)
        assert (out["total"], out["capped"]) == (5_000_000, True)
        assert out["formula"].startswith("min(")

    def test_a_non_numeric_rate_fails_loud_naming_the_lookup(self):
        with pytest.raises(ValueError, match="tbl_lookup"):
            kt.tbl_rate_total(rate="một trăm năm mươi nghìn", quantity=2)

    def test_a_negative_input_is_refused(self):
        with pytest.raises(ValueError):
            kt.tbl_rate_total(rate=-1, quantity=2)

    def test_the_result_matches_its_declared_output_schema(self, registry):
        kt.validate_result("tbl_rate_total",
                           kt.tbl_rate_total(rate=1000, quantity=3), registry)


# ── kb_calc (#2835): the generic calculator over provenanced operands ─────────


def _op(value, source="passage", chunk_id=11, span=None):
    """One operand as the planner fills it from the code-built menu (synthetic)."""
    return {"value": value, "source": source,
            "chunk_id": chunk_id if source == "passage" else None,
            "span": span or f"mức {value}"}


def _ref(name):
    return {"ref": name}


def _node(op, *args):
    return {"op": op, "args": list(args)}


class TestKbCalc:
    """``kb_calc`` covers sum / difference / percent uplift / step rule with ONE tool,
    and refuses anything it cannot trace. RED when the evaluator is reverted, when an
    operator leaks outside the closed set, or when provenance stops being required."""

    @pytest.mark.parametrize("expr, operands, total", [
        # step rule from prose: 12 + floor(7 / 5) × 1 (7 = the asker's years)
        (_node("+", _ref("base"), _node("*", _node("floor", _node(
            "/", _ref("years"), _ref("step"))), _ref("extra"))),
         {"base": _op(12), "years": _op(7, "question", span="làm 7 năm"),
          "step": _op(5), "extra": _op(1, span="một ngày")}, 13),
        # difference: 17 − 13
        (_node("-", _ref("a"), _ref("b")), {"a": _op(17), "b": _op(13)}, 4),
        # percent uplift: 1200 + 30% of 1200 (synthetic figures throughout)
        (_node("+", _ref("rate"), _node("%", _ref("rate"), _ref("pct"))),
         {"rate": _op(1200), "pct": _op(30, span="cộng thêm 30%")}, 1560),
        # amount × count from the question
        (_node("*", _ref("amt"), _ref("n")),
         {"amt": _op(7100), "n": _op(2, "question", span="2 lần")}, 14200),
        (_node("*", _ref("rate"), _ref("days")),
         {"rate": _op(450, "lookup", span="Hạng X 450"),
          "days": _op(3, "question", span="3 ngày")}, 1350),
    ])
    def test_it_computes_the_generic_shapes(self, registry, expr, operands, total):
        kt.validate_arguments("kb_calc", {"expr": expr, "operands": operands}, registry)
        out = kt.kb_calc(expr=expr, operands=operands)
        assert out["total"] == total
        assert out["formula"].endswith(f"= {total}"), "the formula is auditable"
        kt.validate_result("kb_calc", out, registry)

    def test_it_is_db_free_by_contract(self):
        import inspect

        params = inspect.signature(kt.kb_calc).parameters
        assert "conn" not in params and "tenant_id" not in params
        assert "kb_calc" in kt.DB_FREE_TOOLS and kt.HANDLERS["kb_calc"] is kt.kb_calc

    def test_the_model_needs_only_the_expression(self, registry):
        schema = registry.lookup("kb_calc").input_schema
        assert schema["required"] == ["expr"], "operands are filled by code, not the model"

    @pytest.mark.parametrize("expr, operands, why", [
        (_node("^", _ref("a"), _ref("b")), {"a": _op(2), "b": _op(3)}, "không thuộc"),
        (_node("+", _ref("a"), _ref("b")),
         {"a": _op(2), "b": {"value": 3, "source": "passage", "span": "3"}}, "chunk_id"),
        (_node("+", _ref("a"), _ref("b")), {"a": _op(2), "b": _op(3, span=" ")}, "span"),
        (_node("+", _ref("a"), _ref("zz")), {"a": _op(2)}, "không có trong operands"),
        (_node("+", _ref("a"), _ref("b")),
         {"a": _op(2), "b": {**_op(3), "source": "guess"}}, "source"),
        (_node("/", _ref("a"), _ref("z")), {"a": _op(2), "z": _op(0)}, "chia cho 0"),
        (_ref("a"), {"a": _op(2)}, "không có phép tính"),
        (_node("-", _ref("a")), {"a": _op(2)}, "đối số"),
    ])
    def test_invalid_input_is_refused_and_counted(self, expr, operands, why):
        before = kt.KB_TOOL_CALLS.labels(tool="kb_calc",
                                         outcome=kt.OUTCOME_INVALID)._value.get()
        with pytest.raises(ValueError, match=why):
            kt.kb_calc(expr=expr, operands=operands)
        after = kt.KB_TOOL_CALLS.labels(tool="kb_calc", outcome=kt.OUTCOME_INVALID)._value.get()
        assert after == before + 1

    def test_more_than_eight_operators_is_refused(self):
        expr = _ref("a")
        for _ in range(9):
            expr = _node("+", expr, _ref("a"))
        with pytest.raises(ValueError, match="vượt 8"):
            kt.kb_calc(expr=expr, operands={"a": _op(1)})

    def test_eight_operators_is_still_allowed(self):
        expr = _ref("a")
        for _ in range(8):
            expr = _node("+", expr, _ref("a"))
        assert kt.kb_calc(expr=expr, operands={"a": _op(1)})["total"] == 9


# ── schema gate + identity ───────────────────────────────────────────────────


class TestSchemaGate:
    """Arguments are validated against the REGISTERED schema, before any handler."""

    @pytest.mark.parametrize("name, args", [
        ("tbl_describe", {"table_key": "tbl_a"}),
        ("tbl_lookup", {"table_key": "tbl_a", "keys": {"cap": "Cấp 4"}}),
        ("tbl_lookup", {"table_key": "tbl_a", "keys": {"cap": "4"}, "match": "contains"}),
        ("tbl_date_span", {"from_date": "2025-09-01", "to_date": "2025-09-02"}),
        ("tbl_rate_total", {"rate": 1, "quantity": 2}),
    ])
    def test_a_valid_call_passes(self, registry, name, args):
        kt.validate_arguments(name, args, registry)

    @pytest.mark.parametrize("name, args, why", [
        ("tbl_describe", {}, "table_key missing"),
        ("tbl_describe", {"table_key": "t", "extra": 1}, "additionalProperties"),
        ("tbl_lookup", {"table_key": "t"}, "keys missing"),
        ("tbl_lookup", {"table_key": "t", "keys": {"cap": 4}}, "key value not a string"),
        ("tbl_lookup", {"table_key": "t", "keys": {"a": "b"}, "match": "fuzzy"}, "enum"),
        ("tbl_date_span", {"from_date": "2025-09-01"}, "to_date missing"),
        ("tbl_rate_total", {"rate": -1, "quantity": 1}, "minimum"),
        ("tbl_rate_total", {"rate": 1, "quantity": 1, "tenant_id": "x"},
         "identity may not be model-filled"),
        ("kb_calc", {}, "expr missing"),
        ("kb_calc", {"expr": {}, "operands": {"a": {"value": 1, "source": "x", "span": "1"}}},
         "operand source outside the enum"),
        ("kb_calc", {"expr": {}, "rate": 1}, "additionalProperties"),
    ])
    def test_an_invalid_call_is_refused(self, registry, name, args, why):
        with pytest.raises(jsonschema.ValidationError):
            kt.validate_arguments(name, args, registry)

    def test_an_unknown_tool_is_a_keyerror(self, registry):
        with pytest.raises(KeyError):
            kt.validate_arguments("tbl_invent", {}, registry)

    def test_identity_keys_in_the_input_are_dropped_and_logged(self, caplog):
        with caplog.at_level("WARNING"):
            kt.tbl_date_span(from_date="2025-09-01", to_date="2025-09-01",
                             tenant_id="other-tenant")
        assert "ignored caller-supplied key" in caplog.text

    def test_a_db_tool_without_a_conn_fails_closed(self):
        with pytest.raises(TypeError):
            kt.tbl_lookup(table_key="tbl_a", keys={"cap": "Cấp 4"})

    def test_a_db_tool_without_a_tenant_fails_closed(self):
        with pytest.raises(ValueError):
            kt.tbl_lookup(conn=object(), tenant_id="", table_key="t", keys={"a": "b"})


class TestDateSpan:
    """Inclusive counting, thresholds as DATA."""

    def test_both_ends_are_counted(self):
        out = kt.tbl_date_span(from_date="2025-09-01", to_date="2025-09-02")
        assert out["days"] == 2
        assert "tính cả hai đầu" in out["explain"], "the rule is stated, not implied"

    def test_one_day_is_one_day(self):
        assert kt.tbl_date_span(from_date="2025-09-01", to_date="2025-09-01")["days"] == 1

    def test_the_bucket_comes_from_the_callers_thresholds(self):
        thresholds = [{"label": "Dưới 31 ngày", "min_days": 0, "max_days": 30},
                      {"label": "Từ 31 ngày trở lên", "min_days": 31}]
        assert kt.tbl_date_span(from_date="2025-09-01", to_date="2025-10-05",
                                thresholds=thresholds)["bucket"] == "Từ 31 ngày trở lên"
        assert kt.tbl_date_span(from_date="2025-09-01", to_date="2025-09-10",
                                thresholds=thresholds)["bucket"] == "Dưới 31 ngày"

    def test_a_table_with_different_thresholds_needs_no_new_code(self):
        """The same tool buckets a shift table: thresholds are data (§0)."""
        out = kt.tbl_date_span(from_date="2025-09-01", to_date="2025-09-03",
                               thresholds=[{"label": "Ngắn", "min_days": 1, "max_days": 7}])
        assert out["bucket"] == "Ngắn"

    def test_no_threshold_matches_so_the_bucket_is_null_not_guessed(self):
        out = kt.tbl_date_span(from_date="2025-09-01", to_date="2025-09-02",
                               thresholds=[{"label": "Dài", "min_days": 31}])
        assert out["bucket"] is None

    def test_a_reversed_range_is_refused(self):
        with pytest.raises(ValueError):
            kt.tbl_date_span(from_date="2025-10-05", to_date="2025-09-01")

    def test_a_malformed_date_is_refused(self):
        with pytest.raises(ValueError, match="YYYY-MM-DD"):
            kt.tbl_date_span(from_date="01/09/2025", to_date="2025-09-02")


# ── real PG: the reader half ─────────────────────────────────────────────────


class TestLookup:
    """``tbl_lookup`` over the REAL store, through ``table_verify.served_rows``."""

    def test_a_published_row_returns_its_verbatim_value_and_citation(self, registry):
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_a", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]])
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_a",
                                keys={"cap": "Cấp 4", "nhom": "Nhóm 3"})
        assert out["found"] is True
        assert out["value_text"] == "150.000", "VERBATIM, not reformatted"
        assert out["value_num"] == 150000.0
        assert out["unit"] == "VNĐ/ngày"
        assert out["citation"]["table_key"] == "tbl_t14_a"
        assert out["citation"]["evidence_span"].startswith("Cấp 4 Nhóm 3")
        assert out["ambiguous"] is False
        kt.validate_result("tbl_lookup", out, registry)

    def test_an_accent_free_query_matches_through_keys_folded(self):
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_b", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]])
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_b",
                                keys={"cap": "cap 4", "nhom": "nhom 3"})
        assert (out["found"], out["value_text"]) == (True, "150.000")

    def test_an_underspecified_coordinate_asks_back_instead_of_electing_a_row(self):
        """Two rows share ``cap``. Electing the first would answer 150.000 to a
        question about Nhóm 1 — the exact silent-wrong R-6 forbids."""
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_c", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]])
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_c",
                                keys={"cap": "Cấp 4"})
        assert out["found"] is False
        assert out["ambiguous"] is True
        assert len(out["candidates"]) == 2
        assert any("Nhóm 1" in c for c in out["candidates"])
        assert out["value_text"] is None, "no number may leave an ambiguous lookup"

    def test_a_missing_coordinate_is_not_found_and_not_ambiguous(self):
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_d", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]])
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_d",
                                keys={"cap": "Cấp 9", "nhom": "Nhóm 3"})
        assert (out["found"], out["ambiguous"], out["citation"]) == (False, False, None)

    def test_a_quarantined_table_serves_nothing(self):
        """The gate's verdict is the only thing that decides serving."""
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_e", rows=_RATE_ROWS, source="4",
                  grid=[["4", "4", "4", "4", "4", "4"]])
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_e",
                                keys={"cap": "Cấp 4", "nhom": "Nhóm 3"})
        assert out["found"] is False

    def test_another_tenants_table_is_invisible(self):
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_f", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]], tenant="long_chau")
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_f",
                                keys={"cap": "Cấp 4", "nhom": "Nhóm 3"})
        assert out["found"] is False, "the tenant predicate is SQL, not a Python filter"

    def test_the_same_tool_reads_a_table_from_another_domain(self):
        """Genericity, measured: no code knows about shifts either."""
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_g", rows=_SHIFT_ROWS, source=SOURCE_SHIFT,
                  grid=[["Ca đêm", "Bậc 2", "45.000"]], title="Phụ cấp ca",
                  unit="VNĐ/ca")
            out = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_g",
                                keys={"ca": "Ca đêm", "bac": "Bậc 2"})
        assert (out["found"], out["value_num"], out["unit"]) == (True, 45000.0, "VNĐ/ca")

    def test_contains_mode_matches_a_fragment_exact_mode_does_not(self):
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_h", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]])
            loose = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_h",
                                  keys={"cap": "4", "nhom": "3"}, match="contains")
            strict = kt.tbl_lookup(conn=conn, tenant_id=TENANT, table_key="tbl_t14_h",
                                   keys={"cap": "cap 4", "nhom": "nhom 3"}, match="exact")
        assert loose["found"] is True
        assert strict["found"] is False, "exact compares raw text, accents included"

    def test_an_unknown_match_mode_is_refused(self):
        with pytest.raises(ValueError):
            kt.tbl_lookup(conn=object(), tenant_id=TENANT, table_key="t",
                          keys={"a": "b"}, match="fuzzy")

    def test_an_empty_keys_dict_is_refused(self):
        with pytest.raises(ValueError):
            kt.tbl_lookup(conn=object(), tenant_id=TENANT, table_key="t", keys={})


class TestDescribe:
    """``tbl_describe`` publishes the axes a planner may use — and only those."""

    def test_axes_and_values_come_from_the_rows_served(self, registry):
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_i", rows=_RATE_ROWS, source=SOURCE_RATE,
                  grid=[["Cấp 4", "Nhóm 3", "150.000"]])
            out = kt.tbl_describe(conn=conn, tenant_id=TENANT, table_key="tbl_t14_i")
        assert out["row_count"] == 2
        assert out["unit"] == "VNĐ/ngày"
        axes = {a["key"]: a["values"] for a in out["axes"]}
        assert axes["cap"] == ["Cấp 4"], "a value appears once"
        assert set(axes["nhom"]) == {"Nhóm 3", "Nhóm 1"}
        assert out["truncated"] is False
        kt.validate_result("tbl_describe", out, registry)

    def test_a_held_table_offers_no_coordinates(self):
        """Axes from ``kb_table.axes`` would advertise coordinates the reader may not
        see; derived from served rows, a quarantined table describes as empty."""
        with kb_connection() as conn:
            _seed(conn, table_key="tbl_t14_j", rows=_RATE_ROWS, source="4",
                  grid=[["4", "4", "4", "4", "4", "4"]])
            out = kt.tbl_describe(conn=conn, tenant_id=TENANT, table_key="tbl_t14_j")
        assert (out["axes"], out["row_count"]) == ([], 0)

    def test_an_unknown_table_describes_as_empty_rather_than_raising(self):
        with kb_connection() as conn:
            out = kt.tbl_describe(conn=conn, tenant_id=TENANT,
                                  table_key="tbl-does-not-exist")
        assert out["row_count"] == 0 and out["title"] == ""


class TestIngestWiring:
    """The DAG hole T-14 closed: ingest actually WRITES ``kb_table`` (R-1/R-6).

    The full chain (real PDF → ``kb_table`` → ``served_rows`` → ``tbl_lookup``) is
    traced by ``tmp/w3_t14_e2e_trace.py``; these are the unit guards around the
    producer→store seam, including the two degrade rules a regression test caught.
    """

    def test_a_non_pdf_upload_reads_no_tables_and_does_not_raise(self):
        """A ``.md`` / ``.docx`` upload has no grid. Before this gate the lane raised
        ``OcrUnavailable`` and failed the WHOLE document (caught by
        ``test_kb_ingest_retrieve``)."""
        from services.runtime.knowledge import table_ingest

        assert table_ingest.read_tables(b"# Quy dinh\n\nmot hai ba", "a.md") == ()
        assert table_ingest.read_tables(b"", "") == ()

    def test_a_corrupt_pdf_degrades_to_no_tables_instead_of_failing_the_document(
            self, caplog):
        """Tables are an enrichment: a PyMuPDF fault must leave the upload ready
        without them (loudly logged), never drop the document."""
        from services.runtime.knowledge import table_ingest

        with caplog.at_level("ERROR"):
            assert table_ingest.read_tables(b"%PDF-1.7\nnot really a pdf", "x.pdf") == ()
        assert "WITHOUT them" in caplog.text, "the degrade is loud, not silent"

    def test_the_lane_is_chosen_by_content_not_by_file_name(self):
        """A PDF body named ``.bin`` still yields tables; markdown named ``.pdf``
        does not — the check is the magic bytes PyMuPDF itself needs."""
        from services.runtime.knowledge import table_ingest

        assert table_ingest.PDF_MAGIC == b"%PDF-"
        assert table_ingest.read_tables(b"# not a pdf", "report.pdf") == ()

    def test_persist_writes_through_the_gate_and_counts_what_it_wrote(self):
        """``persist_tables`` cannot publish a table the gate held: the status comes
        from each table's own verdict."""
        import pathlib

        from services.runtime.knowledge import table_ingest

        pdf = pathlib.Path("tmp/w3_t10_doc227.pdf")
        if not pdf.exists():
            pytest.skip("needs tmp/w3_t10_doc227.pdf (T-10's local read-only copy)")
        tables = table_ingest.read_tables(pdf.read_bytes(), "doc227.pdf")
        assert tables, "the real document has tables"
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO kb_document (collection_id, content, title) "
                            "VALUES (%s, 'x', 'T14 wiring') RETURNING id",
                            (_collection(conn),))
                document_id = int(cur.fetchone()["id"])
            counts = table_ingest.persist_tables(
                conn, TENANT, document_id=document_id, tables=tables,
                doc_title="T14 wiring")
            rows = tv.served_rows(conn, TENANT, limit=500)
        assert counts["tables"] == len(tables)
        assert counts["published"] + counts["quarantined"] == counts["tables"]
        assert counts["rows"] > 0
        assert rows, "a published table serves rows to the tool layer"

    def test_clearing_a_document_drops_its_tables_before_its_sections(self):
        """Red when reverted: ``kb_table.section_id`` is ON DELETE NO ACTION, so once
        ingest WRITES tables a re-ingest of a table document dies on
        ``kb_table_section_id_fkey`` in ``doc_ingest.clear_partial``. Reproduced on
        the real document before the fix (``tmp/w3_t14_reingest_probe.py``)."""
        from services.runtime.knowledge import table_ingest
        from services.runtime.knowledge.doc_ingest import clear_partial

        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO kb_document (collection_id, content, title) "
                            "VALUES (%s, 'x', 'T14 fk') RETURNING id", (_collection(conn),))
                document_id = int(cur.fetchone()["id"])
                cur.execute(
                    "INSERT INTO kb_section (document_id, tenant_id, section_path, "
                    "content_hash, ord) VALUES (%s, %s, 'Phụ lục 01', 'h', 0) RETURNING id",
                    (document_id, TENANT))
                section_id = int(cur.fetchone()["id"])
            tv.upsert_table(
                conn, TENANT,
                table_key=f"tbl-{document_id}-p1-0", title="Phụ lục 01",
                verdict=_verdict([["Cấp 4", "Nhóm 3", "150.000"]], SOURCE_RATE),
                section_id=section_id, rows=_RATE_ROWS, source_hash="h")
            clear_partial(conn, document_id)   # must not raise
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) AS n FROM kb_table WHERE table_key = %s",
                            (f"tbl-{document_id}-p1-0",))
                left = int(cur.fetchone()["n"])
                cur.execute("SELECT count(*) AS n FROM kb_section WHERE document_id = %s",
                            (document_id,))
                sections_left = int(cur.fetchone()["n"])
        assert (left, sections_left) == (0, 0), "children first, then the sections"

    def test_a_table_parked_without_a_section_is_also_cleared(self):
        """The key convention is the second matcher, so a ``section_id`` NULL table
        from an earlier parse cannot survive a re-ingest as a stale row."""
        from services.runtime.knowledge import table_ingest

        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO kb_document (collection_id, content, title) "
                            "VALUES (%s, 'x', 'T14 orphan') RETURNING id",
                            (_collection(conn),))
                document_id = int(cur.fetchone()["id"])
            tv.upsert_table(
                conn, TENANT, table_key=f"tbl-{document_id}-p9-0", title="No section",
                verdict=_verdict([["Cấp 4", "Nhóm 3", "150.000"]], SOURCE_RATE),
                section_id=None, rows=_RATE_ROWS, source_hash="h")
            with conn.cursor() as cur:
                table_ingest.clear_document_tables(cur, document_id)
                cur.execute("SELECT count(*) AS n FROM kb_table WHERE table_key = %s",
                            (f"tbl-{document_id}-p9-0",))
                left = int(cur.fetchone()["n"])
        assert left == 0

    def test_the_table_key_carries_the_document_so_a_reingest_updates(self):
        from services.runtime.knowledge import table_explode

        key = table_explode.make_table_key("324", page=5, index=2)
        assert key == "tbl-324-p5-2", "same document+page+index ⇒ same key ⇒ UPSERT"

    def test_ingest_document_accepts_source_bytes(self):
        """The one new parameter on the production ingest entry point."""
        import inspect

        from services.runtime.knowledge.ingest import KnowledgeIngestor

        params = inspect.signature(KnowledgeIngestor.ingest_document).parameters
        assert "source_bytes" in params
        assert params["source_bytes"].default is None, "callers without bytes are unaffected"

    def test_the_ingest_activity_passes_the_bytes_it_already_downloaded(self):
        """Grep-level guard: the activity has the file in memory, so the wiring must
        not re-download it."""
        import pathlib

        source = pathlib.Path("services/runtime/activities/kb_ingest.py").read_text()
        assert "source_bytes=content" in source


class TestMetrics:
    """``agentos_kb_tool_*`` carries a number per execution (R-6)."""

    def _value(self, tool: str, outcome: str) -> float:
        return kt.KB_TOOL_CALLS.labels(tool=tool, outcome=outcome)._value.get()

    def test_an_execution_increments_its_tool_outcome_series(self):
        before = self._value("tbl_rate_total", kt.OUTCOME_OK)
        kt.tbl_rate_total(rate=1000, quantity=2)
        assert self._value("tbl_rate_total", kt.OUTCOME_OK) == before + 1

    def test_an_invalid_input_is_counted_separately(self):
        before = self._value("tbl_date_span", kt.OUTCOME_INVALID)
        with pytest.raises(ValueError):
            kt.tbl_date_span(from_date="nope", to_date="2025-01-01")
        assert self._value("tbl_date_span", kt.OUTCOME_INVALID) == before + 1

    def test_the_planner_counter_exists_once(self):
        """ONE definition: v3 declares the series once in ``knowledge.metrics_extra``
        (kb-v2-port T-3) and this module imports it. The planner side (T-11) pins its
        own import of the same object."""
        from services.runtime.knowledge import metrics_extra

        assert kt.KB_TOOL_PLANNER is metrics_extra.KB_TOOL_PLANNER
        assert kt.KB_TOOL_CALLS is metrics_extra.KB_TOOL_CALLS
