"""Focused contract tests for the generic period-dataset read activity."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta

import pandas as pd
import pytest


class FakeStore:
    def __init__(self, *, catalog=None, rows=None, reader_role=True,
                 run_started_at=None, covered_dates=None):
        self.catalog = catalog
        self.rows = rows or []
        self.reader_role = reader_role
        self.run_started_at = run_started_at
        self.covered_dates = covered_dates
        self.executed = []

    @contextmanager
    def _conn(self):
        yield self

    def _fetchone(self, _connection, sql, _params):
        if "FROM runs" in sql:
            return {"started_at": self.run_started_at} if self.run_started_at else None
        if "pg_roles" in sql:
            return {"ok": 1} if self.reader_role else None
        if "dataset_catalog" in sql:
            return self.catalog
        raise AssertionError(sql)

    def _fetchall(self, _connection, sql, params):
        if "dataset_date_coverage" in sql:
            start, end = params[-2:]
            dates = self.covered_dates
            if dates is None:
                dates = [
                    start + timedelta(days=offset)
                    for offset in range((end - start).days + 1)
                ]
            return [{"business_date": value} for value in dates]
        assert "DISTINCT ON" in sql
        assert "WHERE status = 'active'" in sql
        assert "business_date BETWEEN" in sql
        self.query_params = params
        return self.rows

    def _exec(self, _connection, sql, params=None):
        self.executed.append((sql, params))

    def _json(self, value):
        return value

    def _now(self):
        return datetime(2026, 9, 9)


def _catalog(*, columns=None, pii_policy=None):
    return {
        "dataset_id": "frt:portal:id",
        "tenant": "frt",
        "columns_raw": columns or ["reference", "amount"],
        "business_date_map": {"timezone": "Asia/Ho_Chi_Minh"},
        "pii_policy": pii_policy,
    }


def _ctx(store):
    from services.runtime.activities._db_uow import ActivityUnitOfWork
    return {
        "store": store,
        "activity_uow": ActivityUnitOfWork(store),
        "vars": {"chain": "frt"},
        "run_id": "run-1",
        "initiator": "accountant",
        "now": date(2026, 9, 9),
    }


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("today", (date(2026, 9, 9), date(2026, 9, 9))),
        ("week_prev", (date(2026, 8, 31), date(2026, 9, 6))),
        ("wtd", (date(2026, 9, 7), date(2026, 9, 9))),
        ("mtd", (date(2026, 9, 1), date(2026, 9, 9))),
        ("month_prev", (date(2026, 8, 1), date(2026, 8, 31))),
        ("ytd", (date(2026, 1, 1), date(2026, 9, 9))),
    ],
)
def test_period_table(period, expected):
    from services.runtime.activities.dataset_period import resolve_dataset_period
    assert resolve_dataset_period(period, date(2026, 9, 9), max_lookback_days=365) == expected


def test_period_rejects_unknown_and_excessive_lookback():
    from services.runtime.activities.dataset_period import resolve_dataset_period
    with pytest.raises(ValueError, match="invalid period"):
        resolve_dataset_period("year", date(2026, 9, 9), max_lookback_days=365)
    with pytest.raises(ValueError, match="lookback"):
        resolve_dataset_period("ytd", date(2026, 9, 9), max_lookback_days=30)


@pytest.mark.asyncio
async def test_read_flattens_catalog_columns_and_orders_rows():
    from services.runtime.activities.dataset_read import dataset_read
    store = FakeStore(
        catalog=_catalog(),
        rows=[{
            "business_date": date(2026, 9, 8),
            "natural_key": "R1",
            "payload": {"amount": 12, "reference": "R1", "ignored": "x"},
        }],
    )
    result = await dataset_read(
        _ctx(store),
        _step_config={
            "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
            "period": "mtd",
        },
    )
    assert isinstance(result["frame"], pd.DataFrame)
    assert result["frame"].columns.tolist() == [
        "reference", "amount", "business_date", "natural_key",
    ]
    assert result["frame"].iloc[0].to_dict()["amount"] == 12
    assert result["rows_read"] == 1
    assert result["business_dates_present"] == ["2026-09-08"]
    assert result["expected_dates_count"] == 9
    assert result["covered_dates_count"] == 9
    assert result["missing_dates"] == []
    assert store.query_params == (
        "frt", "frt:portal:id", date(2026, 9, 1), date(2026, 9, 9),
    )
    assert any("audit_events" in sql for sql, _ in store.executed)


@pytest.mark.asyncio
async def test_read_upstream_runtime_id_and_empty_frame():
    from services.runtime.activities.dataset_read import dataset_read
    store = FakeStore(catalog=_catalog())
    result = await dataset_read(
        _ctx(store), dataset_id="frt:portal:id",
        _step_config={
            "dataset_ref": {"mode": "upstream", "from_step": "persist"},
            "period": "today",
        },
    )
    assert result["frame"].empty
    assert result["frame"].columns.tolist()[-2:] == ["business_date", "natural_key"]


@pytest.mark.asyncio
async def test_read_fails_before_payload_query_when_a_calendar_date_is_missing():
    from services.runtime.activities.dataset_read import dataset_read

    store = FakeStore(
        catalog=_catalog(),
        covered_dates=[date(2026, 9, 7), date(2026, 9, 9)],
    )
    with pytest.raises(ValueError, match="DATASET_PERIOD_INCOMPLETE") as error:
        await dataset_read(
            _ctx(store),
            _step_config={
                "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
                "period": "wtd",
            },
        )
    assert '"missing_dates":["2026-09-08"]' in str(error.value)
    assert any("dataset.read_refused" in str(params) for _, params in store.executed)
    assert not hasattr(store, "query_params")


@pytest.mark.asyncio
async def test_read_masks_only_declared_pii_and_preserves_null():
    from services.runtime.ai.redactor import register_finance_policies
    from services.runtime.activities.dataset_read import dataset_read
    register_finance_policies()
    store = FakeStore(
        catalog=_catalog(
            columns=["customer", "amount", "nullable"],
            pii_policy={
                "columns": ["customer", "nullable"],
                "domain": "finance", "feature": "r2_sample",
            },
        ),
        rows=[{
            "business_date": date(2026, 9, 9), "natural_key": "K",
            "payload": {"customer": "Nguyen Van An", "amount": 10, "nullable": None},
        }],
    )
    result = await dataset_read(
        _ctx(store),
        _step_config={
            "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
            "period": "today",
        },
    )
    row = result["frame"].iloc[0]
    assert row["customer"] == "***"
    assert row["amount"] == 10
    assert row["nullable"] is None
    assert result["redaction_applied"] is True


@pytest.mark.asyncio
async def test_read_uses_canonical_policy_for_user_selected_pii_columns():
    from services.runtime.activities.dataset_read import dataset_read

    store = FakeStore(
        catalog=_catalog(
            columns=["customer", "amount"],
            pii_policy={"columns": ["customer"]},
        ),
        rows=[{
            "business_date": date(2026, 9, 9), "natural_key": "K",
            "payload": {"customer": "Nguyen Van An", "amount": 10},
        }],
    )
    result = await dataset_read(
        _ctx(store),
        _step_config={
            "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
            "period": "today",
        },
    )

    assert result["redaction_applied"] is True
    assert result["frame"].iloc[0]["customer"] == "***"


@pytest.mark.asyncio
async def test_read_pii_fails_closed_for_unknown_policy_and_nested_cell():
    from services.runtime.activities.dataset_read import dataset_read
    config = {
        "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
        "period": "today",
    }
    unknown = FakeStore(catalog=_catalog(
        pii_policy={"columns": ["reference"], "domain": "none", "feature": "none"}
    ))
    with pytest.raises(ValueError, match="cannot be resolved"):
        await dataset_read(_ctx(unknown), _step_config=config)

    nested = FakeStore(
        catalog=_catalog(pii_policy={
            "columns": ["reference"], "domain": "finance", "feature": "r2_sample",
        }),
        rows=[{
            "business_date": date(2026, 9, 9), "natural_key": "K",
            "payload": {"reference": {"nested": "secret"}, "amount": 1},
        }],
    )
    from services.runtime.ai.redactor import register_finance_policies
    register_finance_policies()
    with pytest.raises(ValueError, match="unsupported dict"):
        await dataset_read(_ctx(nested), _step_config=config)


@pytest.mark.asyncio
async def test_read_fails_closed_without_domain_reader_role():
    from services.runtime.activities.dataset_read import dataset_read
    store = FakeStore(catalog=_catalog(), reader_role=False)
    with pytest.raises(RuntimeError, match="not provisioned"):
        await dataset_read(
            _ctx(store),
            _step_config={
                "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
                "period": "today",
            },
        )


@pytest.mark.asyncio
async def test_read_uses_immutable_run_timestamp_when_ctx_now_absent():
    from services.runtime.activities.dataset_read import dataset_read
    store = FakeStore(
        catalog=_catalog(),
        run_started_at=datetime.fromisoformat("2026-09-09T23:30:00+00:00"),
    )
    ctx = _ctx(store)
    ctx.pop("now")
    result = await dataset_read(
        ctx,
        _step_config={
            "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
            "period": "today",
        },
    )
    # 23:30 UTC is already 2026-09-10 in Asia/Ho_Chi_Minh.
    assert result["period_start"] == "2026-09-10"
    assert result["period_end"] == "2026-09-10"


@pytest.mark.asyncio
async def test_read_fails_closed_without_immutable_as_of():
    from services.runtime.activities.dataset_read import dataset_read
    store = FakeStore(catalog=_catalog())
    ctx = _ctx(store)
    ctx.pop("now")
    with pytest.raises(ValueError, match="immutable as-of"):
        await dataset_read(
            ctx,
            _step_config={
                "dataset_ref": {"mode": "catalog", "dataset_id": "frt:portal:id"},
                "period": "today",
            },
        )


def test_dataset_source_skill_type_is_ingest_l3():
    import services.runtime.activities  # noqa: F401 - registers activity skill_types
    from services.runtime.skill_types import DelegationLevel, get_skill_type
    skill_type = get_skill_type("dataset_source")
    assert skill_type["category"] == "ingest"
    assert skill_type["delegation_level"] is DelegationLevel.L3
    assert "year" not in skill_type["config_schema"]["properties"]["period"]["enum"]


def test_lookback_setting_reads_exact_environment_name(monkeypatch):
    from services.api.config import Settings
    monkeypatch.setenv("DATASET_READ_MAX_LOOKBACK", "42")
    assert Settings().dataset_read_max_lookback == 42
