"""T-41 — the ETL plan, the naming contract and the canonical rendering.

These need no database: they guard the layers that decide *what* moves rather than
*how*. The end-to-end behaviour against real PostgreSQL lives in
``test_etl_v2_migration.py``.

The first test is the important one: it is the boundary gate between the plan and
``contracts/naming-map.json``. Without it, a rename landing in the contract (or an
entity added to the plan with the wrong destination name) would be discovered during
a cutover instead of in CI.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import decimal

import pytest

from services.runtime.etl_v2 import naming, report
from services.runtime.etl_v2.plan import GROUPS, PLAN, spec_by_entity, specs_for
from services.runtime.etl_v2.schema import NOW_DEFAULT, Column
from services.runtime.etl_v2.source_sample import EXPECTED_DESTINATION_ROWS, SAMPLE
from services.runtime.etl_v2.source_schema import MINIMAL_DDL, required_source_columns
from services.runtime.etl_v2.spec import DerivedId, EntitySpec
from services.runtime.etl_v2.translate import (
    NULL_TOKEN,
    TranslateError,
    canonical_row,
    canonical_value,
    translate_row,
)


# ── the plan ↔ contract boundary ─────────────────────────────────────────────


def test_plan_agrees_with_the_naming_contract():
    """Every table, column and enum translation matches contracts/naming-map.json.

    RED when: a plan entry writes a name the contract maps differently, writes a
    column the contract drops, or forgets an enum translation the contract declares
    (which is how ``active`` would reach a v3 CHECK that only accepts ``published``).
    """
    assert naming.verify_plan_against_contract(PLAN) == []


def test_contract_exemptions_are_declared_and_justified():
    """The only divergences are the 1→2 projection, each with a written reason."""
    exempt = {s.entity: s for s in PLAN if s.contract_overrides or s.contract_table_override}
    assert set(exempt) == {"skills"}, "a new contract exemption needs review"
    skills = exempt["skills"]
    # The exempted columns are derived, not listed: exactly the ones whose mapping
    # diverges from the contract (or that the contract drops) may be exempt — no
    # more (a stale exemption) and no fewer (an undeclared divergence).
    mapped = {**skills.column_map, **skills.optional_column_map}
    dropped = naming.dropped_columns()
    diverging = {
        column
        for column, destination in mapped.items()
        if destination != naming.dest_column(skills.src_table, column)
        or f"{skills.src_table}.{column}" in dropped
    }
    assert set(skills.contract_overrides) == diverging
    assert len(diverging) == 3, "a new divergence in the projection needs review"
    for column, reason in skills.contract_overrides.items():
        assert len(reason) > 60, f"{column}: an exemption needs a real reason"
    assert "projection" in skills.contract_table_override


def test_a_stale_exemption_is_reported():
    """An exemption that no longer exempts anything must fail, not pass silently."""
    spec = dataclasses.replace(
        spec_by_entity("workflows"), contract_overrides={"name": "no longer diverges"}
    )
    problems = naming.verify_plan_against_contract([spec])
    assert any("stale exemption" in p for p in problems), problems


def test_dropped_column_is_not_written_to_workers():
    """The contract's dropped column is read to infer a job role, never carried.

    OQ-22 / ADR-0058 §6. Taken from the contract rather than named here, so the test
    follows the contract if a second dropped column is ever added.
    """
    roster = spec_by_entity("workers")
    dropped = {
        entry.split(".", 1)[1]
        for entry in naming.dropped_columns()
        if entry.split(".", 1)[0] == roster.src_table
    }
    assert dropped, "the contract declares at least one dropped source column"
    for column in dropped:
        assert column not in roster.column_map
        assert column not in roster.optional_column_map


# ── plan shape ───────────────────────────────────────────────────────────────


def test_plan_covers_the_five_groups_adr_0069_scopes():
    assert {s.group for s in PLAN} == set(GROUPS)
    for group in GROUPS:
        assert specs_for((group,)), f"group {group} has no entities"
    assert [s.entity for s in specs_for(("identity",))][0] == "tenants", "tenants first"


def test_unknown_group_is_refused():
    with pytest.raises(ValueError, match="unknown ETL group"):
        specs_for(("nope",))
    with pytest.raises(ValueError, match="unknown ETL entity"):
        spec_by_entity("nope")


def test_parents_precede_children():
    """Destination FKs are real, so plan order has to be dependency order."""
    position = {s.entity: i for i, s in enumerate(PLAN)}
    for child, parent in [
        ("user_domain_assignments", "domains"),
        ("workflow_versions", "workflows"),
        ("skill_recordings", "skills"),
        ("kb_document", "kb_collection"),
        ("kb_section", "kb_document"),
        ("kb_faq", "kb_section"),
        ("run_steps", "runs"),
        ("runs", "workflows"),
    ]:
        assert position[parent] < position[child], f"{parent} must precede {child}"


def test_a_column_fed_from_two_places_is_refused():
    """Order-dependent rows are the silent-wrong class rules §0 forbids."""
    with pytest.raises(ValueError, match="more than one"):
        EntitySpec(
            entity="x", group="identity", src_table="t", dst_table="t", key=("id",),
            column_map={"id": "id", "a": "shared"},
            constants={"shared": "boom"},
        )


def test_a_key_that_is_never_written_is_refused():
    with pytest.raises(ValueError, match="never\n?\\s*written|never written"):
        EntitySpec(
            entity="x", group="identity", src_table="t", dst_table="t",
            key=("missing",), column_map={"id": "id"},
        )


def test_derived_id_is_pure_and_prefixed():
    """Re-running must derive the SAME id, or the upsert would insert a duplicate."""
    derived = DerivedId(column="id", prefix="ou_", parts=("slug",))
    first = derived.derive({"slug": "tax-team"})
    assert first == derived.derive({"slug": "tax-team", "name": "irrelevant"})
    assert first != derived.derive({"slug": "treasury-team"})
    assert first.startswith("ou_") and len(first) == 19


# ── translation ──────────────────────────────────────────────────────────────


def _columns(**overrides) -> dict[str, Column]:
    base = {
        "id": Column("id", "text", True, False, None),
        "status": Column("status", "text", True, False, "'draft'::text"),
        "note": Column("note", "text", True, False, "''::text"),
        "when": Column("when", "timestamp with time zone", True, False, "now()"),
        "loose": Column("loose", "text", False, False, None),
    }
    base.update(overrides)
    return base


def _spec(**kwargs) -> EntitySpec:
    defaults = dict(
        entity="x", group="identity", src_table="t", dst_table="t", key=("id",),
        column_map={"id": "id"},
    )
    defaults.update(kwargs)
    return EntitySpec(**defaults)


def test_not_null_column_takes_the_destination_default():
    spec = _spec(optional_column_map={"note": "note", "when": "when"})
    out = translate_row(
        spec, {"id": "a", "note": None, "when": None},
        present_src_columns=frozenset({"id", "note", "when"}),
        dst_columns=_columns(),
    )
    assert out["note"] == ""
    # Deterministic sentinel, NOT wall-clock: a re-runnable job must translate the
    # same source row to the same destination row every time.
    assert out["when"] == _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)


def test_nullable_column_keeps_the_source_null():
    spec = _spec(optional_column_map={"loose": "loose"})
    out = translate_row(
        spec, {"id": "a", "loose": None},
        present_src_columns=frozenset({"id", "loose"}), dst_columns=_columns(),
    )
    assert out["loose"] is None


def test_not_null_without_a_usable_default_is_refused():
    """The ETL will not invent a value — it asks the plan to declare one."""
    spec = _spec(optional_column_map={"hard": "hard"})
    columns = _columns(hard=Column("hard", "text", True, False, None))
    with pytest.raises(TranslateError, match="null_fill"):
        translate_row(
            spec, {"id": "a", "hard": None},
            present_src_columns=frozenset({"id", "hard"}), dst_columns=columns,
        )
    # … and a declared null_fill satisfies it.
    out = translate_row(
        _spec(optional_column_map={"hard": "hard"}, null_fill={"hard": "declared"}),
        {"id": "a", "hard": None},
        present_src_columns=frozenset({"id", "hard"}), dst_columns=columns,
    )
    assert out["hard"] == "declared"


def test_absent_optional_source_column_is_skipped_not_nulled():
    """v2 grew by ALTER TABLE; a column it never got must leave the v3 default."""
    spec = _spec(optional_column_map={"note": "note"})
    out = translate_row(
        spec, {"id": "a"}, present_src_columns=frozenset({"id"}), dst_columns=_columns()
    )
    assert "note" not in out


def test_generated_destination_column_is_refused():
    from services.runtime.etl_v2.schema import SchemaError

    spec = _spec(optional_column_map={"note": "note"})
    columns = _columns(note=Column("note", "integer", True, True, None))
    with pytest.raises(SchemaError, match="GENERATED"):
        translate_row(
            spec, {"id": "a", "note": None},
            present_src_columns=frozenset({"id", "note"}), dst_columns=columns,
        )


def test_required_source_column_missing_is_named():
    with pytest.raises(TranslateError, match="t.id"):
        translate_row(
            _spec(), {}, present_src_columns=frozenset({"id"}), dst_columns=_columns()
        )


# ── canonical rendering (what the checksum hashes) ───────────────────────────


def test_null_never_collides_with_a_plausible_string():
    assert canonical_value(None) == NULL_TOKEN
    assert canonical_value("") != canonical_value(None)
    assert canonical_value("None") != canonical_value(None)
    assert "\x00" not in canonical_value(None), "a NUL byte is unstorable in PG text"


def test_equal_content_renders_equally_across_types():
    naive = _dt.datetime(2026, 1, 2, 3, 4, 5)
    aware = _dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)
    assert canonical_value(naive) == canonical_value(aware)
    other_zone = aware.astimezone(_dt.timezone(_dt.timedelta(hours=7)))
    assert canonical_value(other_zone) == canonical_value(aware)
    # JSON key order is not content.
    assert canonical_value({"a": 1, "b": 2}) == canonical_value({"b": 2, "a": 1})
    assert canonical_value(decimal.Decimal("1.50")) == canonical_value(decimal.Decimal("1.5"))
    assert canonical_value(True) == "true"


def test_canonical_row_is_column_ordered_and_name_qualified():
    row = {"a": 1, "b": None}
    assert canonical_row(row, ("a", "b")) != canonical_row(row, ("b", "a"))
    # A value moving between columns must change the rendering.
    assert canonical_row({"a": 1, "b": 2}, ("a", "b")) != canonical_row(
        {"a": 2, "b": 1}, ("a", "b")
    )


def test_column_default_parsing():
    assert Column("c", "text", True, False, "''::text").default_value() == ""
    assert Column("c", "text", True, False, "'ready'::text").default_value() == "ready"
    assert Column("c", "integer", True, False, "100").default_value() == 100
    assert Column("c", "boolean", True, False, "true").default_value() is True
    assert Column("c", "jsonb", True, False, "'[]'::jsonb").default_value() == []
    assert Column("c", "timestamp with time zone", True, False, "now()").default_value() is NOW_DEFAULT
    serial = Column("c", "bigint", True, False, "nextval('x_id_seq'::regclass)")
    assert serial.is_serial is True and serial.default_value() is None
    assert Column("c", "text", True, False, "some_function()").default_value() is None


# ── the declared source contract ─────────────────────────────────────────────


def test_source_fixture_declares_every_table_the_plan_reads():
    declared = {s.src_table for s in PLAN}
    in_ddl = {
        line.split("CREATE TABLE IF NOT EXISTS ")[1].split(" (")[0].strip()
        for statement in MINIMAL_DDL
        for line in statement.splitlines()
        if "CREATE TABLE IF NOT EXISTS" in line
    }
    assert declared <= in_ddl, f"source DDL is missing {declared - in_ddl}"
    assert set(SAMPLE) <= in_ddl


def test_required_source_columns_come_from_the_plan():
    required = required_source_columns(PLAN)
    workers = spec_by_entity("workers")
    assert set(workers.column_map) <= set(required[workers.src_table])
    # An optional column is, by definition, not required.
    assert "retry_policy" not in required[workers.src_table]


def test_sample_covers_every_entity_the_plan_moves():
    assert set(EXPECTED_DESTINATION_ROWS) == {s.entity for s in PLAN}


# ── the report ───────────────────────────────────────────────────────────────


def _recon(entity: str, ok: bool):
    from services.runtime.etl_v2.reconcile import EntityReconciliation

    out = EntityReconciliation(entity=entity, group="identity", src_table=entity,
                               dst_table=entity, src_rows=2, expected_keys=2,
                               dst_rows=2 if ok else 1,
                               expected_digest="a" * 64,
                               actual_digest=("a" if ok else "b") * 64)
    if not ok:
        out.problems.append("row count: expected 2 destination row(s) but it holds 1")
    return out


def test_report_verdict_and_markdown_agree():
    from services.runtime.etl_v2.engine import EntityResult

    started = _dt.datetime(2026, 10, 1, tzinfo=_dt.timezone.utc)
    body = report.build(
        started_at=started, finished_at=started + _dt.timedelta(seconds=5),
        groups=("identity",), window_days=90, cutoff=started, dry_run=False,
        incremental=False, role={"role": "agentos", "bypasses_rls": True},
        results=[EntityResult(entity="tenants", group="identity",
                              src_table="tenants", dst_table="tenants", read=2)],
        reconciliations=[_recon("tenants", ok=True)], objects=None,
    )
    assert body["verdict"] == {"ok": True, "failed_entities": [], "certifiable": True}
    assert "**Verdict: PASS**" in report.render_markdown(body)

    failed = report.build(
        started_at=started, finished_at=started, groups=("identity",), window_days=90,
        cutoff=started, dry_run=False, incremental=False,
        role={"role": "agentos", "bypasses_rls": True}, results=[],
        reconciliations=[_recon("tenants", ok=False)], objects=None,
    )
    assert failed["verdict"]["ok"] is False
    assert failed["verdict"]["failed_entities"] == ["tenants"]
    markdown = report.render_markdown(failed)
    assert "**Verdict: FAIL**" in markdown
    assert "Mismatches (cutover blockers)" in markdown


def test_dry_run_is_never_certifiable():
    """A pass that wrote nothing must not be presentable as cutover evidence."""
    started = _dt.datetime(2026, 10, 1, tzinfo=_dt.timezone.utc)
    body = report.build(
        started_at=started, finished_at=started, groups=GROUPS, window_days=90,
        cutoff=started, dry_run=True, incremental=False,
        role={"role": "agentos", "bypasses_rls": True}, results=[],
        reconciliations=[], objects=None,
    )
    assert body["verdict"]["ok"] is True
    assert body["verdict"]["certifiable"] is False
    assert "DRY RUN" in report.render_markdown(body)


# ── AD-S4-5: no KB entity may leave a vanished v2 row silently live ───────────


def test_every_kb_entity_retires_vanished_rows_or_declares_why_none_vanish():
    undecided = [s.entity for s in PLAN
                 if s.group == "knowledge" and not s.retire and not s.append_only]
    assert undecided == [], (
        "a KB entity whose v2 rows can vanish must declare retire=(col, value) (soft "
        "delete, served rows filter on it) or append_only='<why none vanish>'")
    with pytest.raises(ValueError, match="exclusive"):
        dataclasses.replace(spec_by_entity("kb_chunk"), append_only="x")
