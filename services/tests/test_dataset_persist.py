"""Tests for the period-dataset ingest path (spec: dataset-persist-activity).

Covers dataset_register (register-or-get) + dataset_persist (versioned idempotent
upsert). PG-only (infra rule): runs against AGENTOPS_DB_URL. The composite FK to
portal_catalog is exercised in the kind E2E (DT-8); these unit tests create the two
domain tables from the migration's core DDL (no FK) so activity behaviour is isolated.

Generic proof (D-2): the SAME activities persist two datasets with completely different
columns using only config — no code branch, no per-use-case name.
"""
from __future__ import annotations

import os
import asyncio
import importlib
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import pytest


def test_json_safe_checksum_normalizes_nested_and_numpy_nonfinite_values():
    import numpy as np

    from services.runtime.activities.dataset_persist import _canonical_checksum

    dirty = {"amounts": [float("nan"), {"ratio": np.float32("inf")}], "count": np.int64(3)}
    clean = {"amounts": [None, {"ratio": None}], "count": 3}
    assert _canonical_checksum(dirty) == _canonical_checksum(clean)


def test_nonfinite_natural_key_fails_loud_after_json_normalization():
    from services.runtime.activities.dataset_persist import _natural_key_value

    with pytest.raises(ValueError, match="null/empty"):
        _natural_key_value({"id": float("nan")}, ["id"])


def test_business_date_converts_aware_datetime_to_catalog_timezone():
    from services.runtime.activities.dataset_persist import _parse_business_date

    source = datetime(2026, 9, 1, 17, 30, tzinfo=timezone.utc)
    assert _parse_business_date(
        source, None, "Asia/Ho_Chi_Minh",
    ).isoformat() == "2026-09-02"
    assert _parse_business_date(
        source.isoformat(), None, "Asia/Ho_Chi_Minh",
    ).isoformat() == "2026-09-02"


def test_business_date_rejects_unknown_timezone():
    from services.runtime.activities.dataset_persist import _parse_business_date

    with pytest.raises(ValueError, match="unknown business_date timezone"):
        _parse_business_date("2026-09-01", None, "Mars/Olympus_Mons")


def test_empty_fetch_uses_approved_sample_columns_for_dataset_identity():
    from services.runtime.activities.dataset_register import _column_signature

    empty_signature = _column_signature([], ["id", "business_day"])
    populated_signature = _column_signature([{"id": "A", "business_day": "2026-09-01"}])
    assert empty_signature == populated_signature
    with pytest.raises(ValueError, match="DATASET_SCHEMA_UNAVAILABLE"):
        _column_signature([], None)


def test_fetch_envelope_uses_requested_range_and_never_observed_rows():
    from services.runtime.activities.dataset_completeness import build_fetch_envelope

    ctx = {
        "run_id": "run-1", "task_id": "store-1", "vars": {"chain": "frt"},
        "inputs": {"_inputs": {"date_range": {
            "from": "2026-09-01", "to": "2026-09-03",
        }}},
    }
    receipt = {
        "completed": True, "pagination_complete": True,
        "date_param_keys": ["date_from", "date_to"],
        "date_params": {"date_from": "2026-09-01", "date_to": "2026-09-03"},
        "requested_date_params": {"date_from": "2026-09-01", "date_to": "2026-09-03"},
    }
    envelope = build_fetch_envelope(
        ctx, {"coverage_mode": "run_input_range"}, dataset_id="d", portal="p",
        fetch_receipt=receipt,
    )
    assert envelope["requested_start"].isoformat() == "2026-09-01"
    assert envelope["requested_end"].isoformat() == "2026-09-03"

    ctx["inputs"] = {"rows": [{"business_date": "2026-09-02"}]}
    with pytest.raises(ValueError, match="completed fetch receipt is required"):
        build_fetch_envelope(
            ctx, {"coverage_mode": "run_input_range"}, dataset_id="d", portal="p",
            fetch_receipt={},
        )


def test_sample_validation_rejects_unknown_timezone_for_as_of_mode():
    from services.runtime.dataset_sample_validate import validate_dataset_sample

    result = validate_dataset_sample(
        [{"id": "A"}],
        natural_key=["id"],
        business_date_param="as_of_date",
        timezone="Mars/Olympus_Mons",
    )

    assert result["ok"] is False
    assert [issue["code"] for issue in result["issues"]] == [
        "business_date_timezone_invalid"
    ]


class _PortalStore:
    def __init__(self, rows):
        self.rows = rows

    def _fetchall(self, connection, sql, params):
        assert "portal_catalog" in sql
        assert params == ("fptshop",)
        return self.rows


def test_portal_identity_resolves_by_registered_key_or_login_host():
    from services.runtime.activities.dataset_register import _resolve_portal_key
    store = _PortalStore([{
        "source_system": "report_frt", "display_name": "Report FRT",
        "login_url": "https://report.frt.vn/login",
    }])
    assert _resolve_portal_key(store, object(), "fptshop", "report_frt", None) == "report_frt"
    assert _resolve_portal_key(
        store, object(), "fptshop", "Báo cáo yêu cầu dịch vụ FRT",
        "https://report.frt.vn/report/ict/serviceRequestReport",
    ) == "report_frt"


def test_unknown_portal_identity_fails_before_dataset_insert():
    from services.runtime.activities.dataset_register import _resolve_portal_key
    store = _PortalStore([])
    with pytest.raises(ValueError, match="chưa được liên kết"):
        _resolve_portal_key(store, object(), "fptshop", "Nguồn mới", "https://unknown.test/report")
    with pytest.raises(ValueError, match="chưa được liên kết"):
        _resolve_portal_key(store, object(), "fptshop", "Nguồn mới", "javascript://report.frt.vn")


def test_portal_identity_preserves_canonical_key_and_rejects_conflicting_signals():
    from services.runtime.activities.dataset_register import _resolve_portal_key
    store = _PortalStore([
        {"source_system": "Report_FRT", "display_name": "Báo cáo FRT",
         "login_url": "https://report.frt.vn/login"},
        {"source_system": "other", "display_name": "Nguồn khác",
         "login_url": "https://other.frt.vn/login"},
    ])
    assert _resolve_portal_key(
        store, object(), "fptshop", "report_frt", None,
    ) == "Report_FRT"
    with pytest.raises(ValueError, match="hai portal khác nhau"):
        _resolve_portal_key(
            store, object(), "fptshop", "Báo cáo FRT", "https://other.frt.vn/report",
        )


def test_case_insensitive_duplicate_portal_keys_fail_loud():
    from services.runtime.activities.dataset_register import _resolve_portal_key
    store = _PortalStore([
        {"source_system": "Report", "display_name": "A", "login_url": "https://a.test"},
        {"source_system": "report", "display_name": "B", "login_url": "https://b.test"},
    ])
    with pytest.raises(ValueError, match="mã portal khớp nhiều"):
        _resolve_portal_key(store, object(), "fptshop", "REPORT", None)


@pytest.fixture(scope="module")
def pg_store():
    from services.runtime.store import Store
    db_url = os.environ.get("AGENTOPS_DB_URL", "postgresql://localhost/agentops_test")
    store = Store(db_url=db_url)
    with store._conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT 1")
    return store


def _seed_portal(store, tenant, source_system):
    """Best-effort seed a portal_catalog row so the dataset_catalog FK is satisfied on a
    fully-migrated template DB. On a non-migrated DB (no portal_catalog / no FK) the
    insert fails harmlessly and is swallowed — the tests still run (no FK to satisfy)."""
    with store._conn() as c:
        try:
            with c.cursor() as cur:
                cur.execute(
                    "INSERT INTO portal_catalog "
                    "(source_system, display_name, login_url, tenant_id) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (source_system, source_system.title(),
                     f"https://{source_system}.test.invalid/login", tenant),
                )
            c.commit()
        except Exception:
            c.rollback()


@pytest.fixture(scope="module")
def dataset_tables(pg_store):
    """Ensure domain.dataset_catalog + partitioned domain.period_dataset_records exist
    (idempotent — the migrated template already has them WITH the FK) and seed the
    portals the tests register against so the FK is satisfied."""
    from services.runtime.migrations.domain_period_dataset import POSTGRES_DDL
    from services.runtime.migrations.dataset_completeness import apply_postgres
    with pg_store._conn() as c:
        with c.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS domain")
            for ddl in POSTGRES_DDL:
                cur.execute(ddl)
        c.commit()
        apply_postgres(c)
    _seed_portal(pg_store, "frt", "zalopay")
    _seed_portal(pg_store, "frt", "synthetic2")
    yield pg_store
    with pg_store._conn() as c:
        with c.cursor() as cur:
            cur.execute("DELETE FROM domain.dataset_date_coverage WHERE tenant_id = 'frt'")
            cur.execute("DELETE FROM domain.dataset_fetch_runs WHERE tenant_id = 'frt'")
            cur.execute("TRUNCATE TABLE domain.period_dataset_records")
            cur.execute("DELETE FROM domain.dataset_catalog WHERE tenant = 'frt'")
        c.commit()


def _ctx(store, tenant="frt", run_id=None, inputs=None):
    resolved_run_id = run_id or f"run_{uuid.uuid4().hex[:8]}"
    return {
        "store": store,
        "run_id": resolved_run_id,
        "task_id": f"persist_{uuid.uuid4().hex[:8]}",
        "vars": {"chain": tenant},
        "inputs": inputs or {},
        "initiator": "tester@fpt.com",
    }


async def _register(store, *, portal, natural_key, rows, ctx=None,
                    business_date_field=None, business_date_param=None, date_format=None):
    from services.runtime.activities.dataset_register import dataset_register
    cfg = {"portal": portal, "natural_key": natural_key}
    if business_date_field:
        cfg["business_date_field"] = business_date_field
    if business_date_param:
        cfg["business_date_param"] = business_date_param
    if date_format:
        cfg["date_format"] = date_format
    return await dataset_register(ctx or _ctx(store), _step_config=cfg, rows=rows)


async def _persist(store, *, dataset_id, rows, ctx=None, dedupe="fail",
                   requested_start=None, requested_end=None, fetch_id=None):
    from services.runtime.activities.dataset_persist import dataset_persist
    ctx = ctx or _ctx(store)
    with store._conn() as connection:
        catalog = store._fetchone(
            connection,
            "SELECT tenant, portal FROM domain.dataset_catalog WHERE dataset_id = ?",
            (dataset_id,),
        )
    date_values = sorted(
        str(value)[:10] for row in rows if isinstance(row, dict) for value in row.values()
        if isinstance(value, str) and len(value) >= 10 and value[4:5] == "-" and value[7:8] == "-"
    )
    param_values = [
        str(value)[:10] for value in (ctx.get("inputs") or {}).values()
        if isinstance(value, str) and len(value) >= 10 and value[4:5] == "-"
    ]
    fallback = (date_values or param_values or ["2026-08-16"])
    envelope = {
        "fetch_id": fetch_id or uuid.uuid4().hex,
        "tenant_id": (catalog or {}).get("tenant") or ctx.get("vars", {}).get("chain"),
        "dataset_id": dataset_id,
        "portal": (catalog or {}).get("portal") or "zalopay",
        "workflow_id": None,
        "run_id": ctx["run_id"],
        "step_id": ctx["task_id"],
        "requested_start": datetime.fromisoformat(requested_start or fallback[0]).date(),
        "requested_end": datetime.fromisoformat(requested_end or fallback[-1]).date(),
    }
    return await dataset_persist(
        ctx, _step_config={"dedupe_in_batch": dedupe}, rows=rows,
        dataset_id=dataset_id, fetch_envelope=envelope,
    )


# ── dataset_register ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_register_creates_then_reuses(dataset_tables):
    store = dataset_tables
    rows = [{"shop_id": "S1", "txn_date": "2026-08-01", "amount": 10}]
    r1 = await _register(store, portal="zalopay", natural_key=["shop_id"], rows=rows,
                         business_date_field="txn_date", date_format="yyyy-MM-dd")
    assert r1["created"] is True
    r2 = await _register(store, portal="zalopay", natural_key=["shop_id"], rows=rows,
                         business_date_field="txn_date", date_format="yyyy-MM-dd")
    assert r2["created"] is False
    assert r1["dataset_id"] == r2["dataset_id"]
    assert r1["dataset_id"].startswith("frt:zalopay:")


@pytest.mark.asyncio
async def test_register_new_columns_new_dataset(dataset_tables):
    store = dataset_tables
    a = await _register(store, portal="zalopay", natural_key=["shop_id"],
                        rows=[{"shop_id": "S1", "txn_date": "2026-08-01"}],
                        business_date_field="txn_date", date_format="yyyy-MM-dd")
    b = await _register(store, portal="zalopay", natural_key=["ref"],
                        rows=[{"ref": "R1", "day": "2026-08-01", "gross": 5}],
                        business_date_field="day", date_format="yyyy-MM-dd")
    assert a["dataset_id"] != b["dataset_id"]  # different column signature → different dataset


@pytest.mark.asyncio
async def test_register_rejects_default_tenant(dataset_tables):
    store = dataset_tables
    ctx = _ctx(store, tenant="default")
    with pytest.raises(ValueError, match="tenant"):
        await _register(store, portal="zalopay", natural_key=["shop_id"],
                        rows=[{"shop_id": "S1", "txn_date": "2026-08-01"}], ctx=ctx,
                        business_date_field="txn_date", date_format="yyyy-MM-dd")


@pytest.mark.asyncio
async def test_register_rejects_invalid_catalog_definition(dataset_tables):
    store = dataset_tables
    rows = [{"shop_id": "S1", "txn_date": "2026-08-01"}]
    with pytest.raises(ValueError, match="natural_key"):
        await _register(store, portal="zalopay", natural_key="shop_id", rows=rows,
                        business_date_field="txn_date")
    with pytest.raises(ValueError, match="natural_key"):
        await _register(store, portal="zalopay", natural_key=["missing"], rows=rows,
                        business_date_field="txn_date")
    with pytest.raises(ValueError, match="exactly one"):
        await _register(store, portal="zalopay", natural_key=["shop_id"], rows=rows,
                        business_date_field="txn_date", business_date_param="as_of")


# ── dataset_persist: versioning ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_persist_insert_noop_version(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "S9", "txn_date": "2026-08-10", "amount": 100}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    did = reg["dataset_id"]
    frame = [{"shop_id": "S9", "txn_date": "2026-08-10", "amount": 100}]

    r1 = await _persist(store, dataset_id=did, rows=frame)
    assert (r1["rows_inserted"], r1["rows_updated"], r1["rows_noop"]) == (1, 0, 0)

    # Same frame again → no-op (idempotent, D-6).
    r2 = await _persist(store, dataset_id=did, rows=frame)
    assert (r2["rows_inserted"], r2["rows_updated"], r2["rows_noop"]) == (0, 0, 1)

    # Changed value → version bump (restatement, D-7).
    r3 = await _persist(store, dataset_id=did, rows=[{"shop_id": "S9", "txn_date": "2026-08-10", "amount": 999}])
    assert (r3["rows_inserted"], r3["rows_updated"], r3["rows_noop"]) == (0, 1, 0)
    assert r3["version_bumped"] == 1

    # Two versions retained.
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT version, payload FROM domain.period_dataset_records "
               "WHERE dataset_id = ? AND natural_key = 'S9' ORDER BY version",
            (did,))
    assert [r["version"] for r in rows] == [1, 2]


@pytest.mark.asyncio
async def test_persist_normalizes_non_finite_payload_values_to_json_null(dataset_tables):
    store = dataset_tables
    reg = await _register(
        store,
        portal="zalopay",
        natural_key=["shop_id"],
        rows=[{"shop_id": "NAN", "txn_date": "2026-08-10", "amount": None}],
        business_date_field="txn_date",
        date_format="yyyy-MM-dd",
    )

    await _persist(
        store,
        dataset_id=reg["dataset_id"],
        rows=[{
            "shop_id": "NAN",
            "txn_date": "2026-08-10",
            "amount": float("nan"),
            "ratio": float("inf"),
        }],
    )

    with store._conn() as connection:
        row = store._fetchone(
            connection,
            "SELECT payload FROM domain.period_dataset_records "
            "WHERE dataset_id = ? AND natural_key = 'NAN'",
            (reg["dataset_id"],),
        )
    assert row["payload"]["amount"] is None
    assert row["payload"]["ratio"] is None


@pytest.mark.asyncio
async def test_persist_default_pii_completion_resolves_seeded_platform_policy(dataset_tables):
    """D-14 production default path: the UI supplies only PII column names (no
    domain/feature). ``complete_dataset_pii_policy`` attaches the canonical
    platform/period_dataset policy, which MUST resolve from the seeded redaction store
    — otherwise every PII-scoped dataset would fail closed at persist. This exercises
    the DEFAULT completion (no ``register_finance_policies``, no explicit scope), which
    the finance-scoped tests do not cover."""
    from services.runtime.activities.dataset_register import dataset_register
    store = dataset_tables
    # Distinct column names → unique column_signature → forces CREATE (not REUSE of a
    # sibling test's zalopay dataset), so the PII policy we pass is actually stored
    # (D-21: REUSE keeps the catalog master definition and ignores a re-declared PII).
    rows = [{"pii_shop": "PII1", "pii_day": "2026-08-12", "pii_amount": 42}]
    reg = await dataset_register(
        _ctx(store),
        _step_config={
            "portal": "zalopay",
            "natural_key": ["pii_shop"],
            "business_date_field": "pii_day",
            "date_format": "yyyy-MM-dd",
            "pii_policy": {"columns": ["pii_amount"]},  # columns only → default completion
        },
        rows=rows,
    )
    assert reg["created"] is True
    # Would raise "does not resolve — fail-closed" if platform/period_dataset were
    # missing from the seed; a clean receipt proves the default policy resolved.
    receipt = await _persist(store, dataset_id=reg["dataset_id"], rows=rows)
    assert receipt["pii_columns"] == ["pii_amount"]
    assert receipt["rows_inserted"] == 1


@pytest.mark.asyncio
async def test_concurrent_first_write_is_serialized(dataset_tables, monkeypatch):
    """Removing the advisory lock makes the two first writers race on version=1."""
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "RACE", "txn_date": "2026-08-20"}],
                          business_date_field="txn_date")
    frame = [{"shop_id": "RACE", "txn_date": "2026-08-20", "amount": 1}]
    persist_module = importlib.import_module("services.runtime.activities.dataset_persist")
    original_lock = persist_module._lock_version_key
    rendezvous = threading.Barrier(2)

    def synchronized_lock(*args):
        rendezvous.wait(timeout=10)
        return original_lock(*args)

    monkeypatch.setattr(persist_module, "_lock_version_key", synchronized_lock)

    def write_once():
        return asyncio.run(_persist(store, dataset_id=reg["dataset_id"], rows=frame))

    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = [future.result(timeout=20) for future in
                    (pool.submit(write_once), pool.submit(write_once))]
    assert sorted((r["rows_inserted"], r["rows_noop"]) for r in receipts) == [(0, 1), (1, 0)]
    with store._conn() as connection:
        count = store._fetchone(
            connection,
            "SELECT count(*) AS n FROM domain.period_dataset_records "
            "WHERE dataset_id = ? AND natural_key = ?",
            (reg["dataset_id"], "RACE"),
        )
    assert count["n"] == 1


@pytest.mark.asyncio
async def test_persist_invariant_rows_accounting(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "A", "txn_date": "2026-08-11"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    did = reg["dataset_id"]
    frame = [{"shop_id": "A", "txn_date": "2026-08-11", "v": 1},
             {"shop_id": "B", "txn_date": "2026-08-11", "v": 2}]
    r = await _persist(store, dataset_id=did, rows=frame)
    assert r["rows_in"] == (
        r["rows_inserted"] + r["rows_updated"] + r["rows_noop"]
        + r["rows_deduped"]
    )
    assert r["rows_in"] == 2


@pytest.mark.asyncio
async def test_persist_records_zero_row_coverage_for_a_requested_gap_day(dataset_tables):
    store = dataset_tables
    rows = [
        {"shop_id": "GAP-A", "txn_date": "2026-08-21"},
        {"shop_id": "GAP-B", "txn_date": "2026-08-23"},
    ]
    reg = await _register(
        store, portal="zalopay", natural_key=["shop_id"], rows=rows,
        business_date_field="txn_date", date_format="yyyy-MM-dd",
    )
    receipt = await _persist(store, dataset_id=reg["dataset_id"], rows=rows)
    assert receipt["expected_dates_count"] == 3
    assert [item["rows_fetched"] for item in receipt["daily_coverage"]] == [1, 0, 1]


@pytest.mark.asyncio
async def test_persist_retry_returns_committed_receipt_without_duplicate_coverage(dataset_tables):
    store = dataset_tables
    rows = [{"shop_id": "RETRY", "txn_date": "2026-08-24"}]
    ctx = _ctx(store)
    reg = await _register(
        store, portal="zalopay", natural_key=["shop_id"], rows=rows, ctx=ctx,
        business_date_field="txn_date", date_format="yyyy-MM-dd",
    )
    fetch_id = uuid.uuid4().hex
    first = await _persist(
        store, dataset_id=reg["dataset_id"], rows=rows, ctx=ctx, fetch_id=fetch_id,
    )
    second = await _persist(
        store, dataset_id=reg["dataset_id"], rows=rows, ctx=ctx, fetch_id=fetch_id,
    )
    assert second == first
    with store._conn() as connection:
        count = store._fetchone(
            connection,
            "SELECT count(*) AS n FROM domain.dataset_date_coverage WHERE fetch_id = ?",
            (fetch_id,),
        )
    assert count["n"] == 1


# ── dataset_persist: dedupe in-batch (D-19) ────────────────────────────────────

@pytest.mark.asyncio
async def test_persist_dedupe_fail(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "D", "txn_date": "2026-08-12"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    did = reg["dataset_id"]
    dup = [{"shop_id": "D", "txn_date": "2026-08-12", "v": 1},
           {"shop_id": "D", "txn_date": "2026-08-12", "v": 2}]
    with pytest.raises(ValueError, match="duplicated within the batch"):
        await _persist(store, dataset_id=did, rows=dup, dedupe="fail")


@pytest.mark.asyncio
async def test_persist_dedupe_keep_last(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "E", "txn_date": "2026-08-13"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    did = reg["dataset_id"]
    dup = [{"shop_id": "E", "txn_date": "2026-08-13", "v": 1},
           {"shop_id": "E", "txn_date": "2026-08-13", "v": 2}]
    r = await _persist(store, dataset_id=did, rows=dup, dedupe="keep_last")
    assert r["rows_inserted"] == 1
    assert r["rows_in"] == (
        r["rows_inserted"] + r["rows_updated"] + r["rows_noop"]
        + r["rows_deduped"]
    )
    assert r["rows_deduped"] == 1
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT payload FROM domain.period_dataset_records "
               "WHERE dataset_id = ? AND natural_key = 'E'", (did,))
    assert row["payload"]["v"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("policy", ["fail", "keep_first", "keep_last"])
async def test_same_natural_key_on_different_dates_is_not_a_duplicate(dataset_tables, policy):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "MULTI", "txn_date": "2026-08-17"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    rows = [
        {"shop_id": "MULTI", "txn_date": "2026-08-17", "v": 1},
        {"shop_id": "MULTI", "txn_date": "2026-08-18", "v": 2},
    ]
    receipt = await _persist(store, dataset_id=reg["dataset_id"], rows=rows, dedupe=policy)
    assert receipt["rows_inserted"] + receipt["rows_noop"] == 2
    assert receipt["rows_deduped"] == 0


# ── dataset_persist: fail-loud (D-10) ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_persist_fail_loud_missing_key(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "F", "txn_date": "2026-08-14"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    did = reg["dataset_id"]
    with pytest.raises(ValueError, match="natural_key column"):
        await _persist(store, dataset_id=did, rows=[{"txn_date": "2026-08-14"}])  # no shop_id


@pytest.mark.asyncio
async def test_persist_fail_loud_null_key(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "G", "txn_date": "2026-08-15"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    did = reg["dataset_id"]
    with pytest.raises(ValueError, match="null/empty"):
        await _persist(store, dataset_id=did, rows=[{"shop_id": "", "txn_date": "2026-08-15"}])


@pytest.mark.asyncio
async def test_persist_missing_catalog(dataset_tables):
    store = dataset_tables
    with pytest.raises(ValueError, match="not in catalog"):
        await _persist(store, dataset_id="frt:zalopay:doesnotexist", rows=[{"shop_id": "X"}])


@pytest.mark.asyncio
@pytest.mark.parametrize("vars_value", [{}, {"chain": None}, {"chain": "default"}])
async def test_persist_rejects_missing_or_default_run_tenant(dataset_tables, vars_value):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "TENANT", "txn_date": "2026-08-19"}],
                          business_date_field="txn_date")
    ctx = _ctx(store)
    ctx["vars"] = vars_value
    with pytest.raises(ValueError, match="tenant"):
        await _persist(store, dataset_id=reg["dataset_id"],
                       rows=[{"shop_id": "TENANT", "txn_date": "2026-08-19"}], ctx=ctx)


@pytest.mark.asyncio
async def test_persist_empty_frame_noop(dataset_tables):
    store = dataset_tables
    reg = await _register(store, portal="zalopay", natural_key=["shop_id"],
                          rows=[{"shop_id": "H", "txn_date": "2026-08-16"}],
                          business_date_field="txn_date", date_format="yyyy-MM-dd")
    r = await _persist(store, dataset_id=reg["dataset_id"], rows=[])
    assert r["rows_in"] == 0 and r["source"] == "portal"
    assert r["daily_coverage"] == [{
        "business_date": "2026-08-16", "rows_fetched": 0,
        "rows_inserted": 0, "rows_updated": 0, "rows_noop": 0, "rows_deduped": 0,
    }]


# ── business_date via as-of param (D-8 branch b) ────────────────────────────────

@pytest.mark.asyncio
async def test_persist_business_date_from_param(dataset_tables):
    store = dataset_tables
    # File has NO date column — business_date comes from the batch as-of run input.
    rows = [{"ref": "K1", "gross": 10}]
    ctx = _ctx(store, inputs={"as_of_date": "2026-09-01"})
    reg = await _register(store, portal="zalopay", natural_key=["ref"], rows=rows,
                          business_date_param="as_of_date", ctx=ctx)
    r = await _persist(store, dataset_id=reg["dataset_id"], rows=rows, ctx=ctx)
    assert r["rows_inserted"] == 1
    assert r["business_date_range"] == ["2026-09-01", "2026-09-01"]


# ── GENERIC proof (D-2): second dataset, different columns, only config differs ─

@pytest.mark.asyncio
async def test_generic_second_dataset_no_code_change(dataset_tables):
    store = dataset_tables
    # Dataset #2: completely different shape (composite key, different date column).
    rows = [{"branch": "B1", "seller": "U1", "period": "2026-07-05", "net": 42}]
    reg = await _register(store, portal="synthetic2", natural_key=["branch", "seller"],
                          rows=rows, business_date_field="period", date_format="yyyy-MM-dd")
    r = await _persist(store, dataset_id=reg["dataset_id"], rows=rows)
    assert r["rows_inserted"] == 1
    # Composite natural_key stored joined with the unit separator.
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT natural_key, payload FROM domain.period_dataset_records "
               "WHERE dataset_id = ?", (reg["dataset_id"],))
    assert row["natural_key"] == "B1\x1fU1"
    assert row["payload"]["net"] == 42


# ── DT-7 config-time verify (pure, no PG) ──────────────────────────────────────

def test_validate_sample_ok():
    from services.runtime.dataset_sample_validate import validate_dataset_sample
    rows = [{"shop_id": "S1", "txn_date": "2026-08-01"}, {"shop_id": "S2", "txn_date": "2026-08-02"}]
    r = validate_dataset_sample(rows, natural_key=["shop_id"],
                                business_date_field="txn_date", date_format="yyyy-MM-dd")
    assert r["ok"] is True and r["issues"] == [] and r["column_signature"]


def test_validate_sample_duplicate_and_null_key():
    from services.runtime.dataset_sample_validate import validate_dataset_sample
    rows = [{"shop_id": "S1", "txn_date": "2026-08-01"},
            {"shop_id": "S1", "txn_date": "2026-08-01"},
            {"shop_id": "", "txn_date": "2026-08-03"}]
    r = validate_dataset_sample(rows, natural_key=["shop_id"],
                                business_date_field="txn_date", date_format="yyyy-MM-dd")
    codes = {i["code"] for i in r["issues"]}
    assert r["ok"] is False
    assert "natural_key_duplicate" in codes and "natural_key_null" in codes


def test_validate_sample_allows_same_natural_key_on_different_business_dates():
    from services.runtime.dataset_sample_validate import validate_dataset_sample

    result = validate_dataset_sample(
        [
            {"shop_id": "S1", "txn_date": "2026-08-01"},
            {"shop_id": "S1", "txn_date": "2026-08-02"},
        ],
        natural_key=["shop_id"],
        business_date_field="txn_date",
        date_format="yyyy-MM-dd",
    )

    assert result["ok"] is True
    assert result["issues"] == []


def test_validate_sample_reuses_runtime_nonfinite_key_normalization():
    from services.runtime.dataset_sample_validate import validate_dataset_sample

    result = validate_dataset_sample(
        [{"shop_id": float("nan")}],
        natural_key=["shop_id"],
        business_date_param="as_of_date",
    )

    assert result["ok"] is False
    assert {issue["code"] for issue in result["issues"]} == {"natural_key_null"}


def test_validate_sample_bad_date_and_missing_column():
    from services.runtime.dataset_sample_validate import validate_dataset_sample
    rows = [{"shop_id": "S1", "txn_date": "not-a-date"}]
    r = validate_dataset_sample(rows, natural_key=["shop_id", "missing"],
                                business_date_field="txn_date", date_format="yyyy-MM-dd")
    codes = {i["code"] for i in r["issues"]}
    assert "natural_key_missing_column" in codes and "business_date_unparseable" in codes


def test_validate_sample_business_date_source_rules():
    from services.runtime.dataset_sample_validate import validate_dataset_sample
    rows = [{"shop_id": "S1"}]
    both = validate_dataset_sample(rows, natural_key=["shop_id"],
                                   business_date_field="d", business_date_param="p")
    none = validate_dataset_sample(rows, natural_key=["shop_id"])
    assert "business_date_ambiguous" in {i["code"] for i in both["issues"]}
    assert "business_date_missing" in {i["code"] for i in none["issues"]}


# ── DT-5 PII scope resolution (pure, no PG) ─────────────────────────────────────

def test_pii_scope_none_and_columns():
    from services.runtime.activities.dataset_persist import _resolve_pii_scope
    assert _resolve_pii_scope(None, [{"a": 1}]) == []
    assert _resolve_pii_scope({"columns": ["email"]}, [{"email": "x@y.z"}]) == ["email"]
    assert _resolve_pii_scope({
        "columns": ["email"], "domain": "finance", "feature": "r2_sample",
    }, [{"email": "x@y.z", "a": 1}]) == ["email"]


def test_pii_scope_does_not_complete_explicit_malformed_policy():
    from services.runtime.activities.dataset_persist import _resolve_pii_scope

    with pytest.raises(ValueError, match="domain/feature"):
        _resolve_pii_scope(
            {"columns": ["email"], "domain": None}, [{"email": "x@y.z"}],
        )
    with pytest.raises(ValueError, match="list of strings"):
        _resolve_pii_scope({"columns": [123]}, [{123: "sensitive"}])


def test_pii_scope_fail_closed():
    from services.runtime.activities.dataset_persist import _resolve_pii_scope
    import pytest as _pt
    with _pt.raises(ValueError):
        _resolve_pii_scope("notdict", [{"a": 1}])
    with _pt.raises(ValueError):
        _resolve_pii_scope({"columns": "email"}, [{"email": 1}])
    with _pt.raises(ValueError, match="absent from"):
        _resolve_pii_scope({"columns": ["email"], "domain": "finance", "feature": "r2_sample"},
                           [{"a": 1}])
    with _pt.raises(ValueError, match="row 1"):
        _resolve_pii_scope({"columns": ["email"], "domain": "finance", "feature": "r2_sample"},
                           [{"email": "x@y.z"}, {"other": 1}])
    with _pt.raises(ValueError, match="both domain and feature"):
        _resolve_pii_scope({"columns": ["email"], "domain": "finance"}, [{"email": "x@y.z"}])
    with _pt.raises(ValueError):  # unknown redaction policy → fail-closed
        _resolve_pii_scope({"columns": ["email"], "domain": "nope", "feature": "nope"},
                           [{"email": "x@y.z"}])
