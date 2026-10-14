"""Unit tests for GoalsStore CRUD + realized-point ingestion (R-07, R-08).

Runs against a real PostgreSQL store (the ``pg_store`` fidelity lane). Proves
validation, tenant-scoped get, append-only point recording + denormalized
status update, and the series.
"""
from __future__ import annotations

import pytest

from services.runtime.analytics import GoalsStore, ObjectiveValidationError


@pytest.fixture
def store(pg_store):
    """Real ``PgStore`` on an isolated cloned PG DB (was: per-test SQLite file)."""
    return pg_store


def _body(**over):
    b = {
        "title": "Reduce escalation_rate",
        "metric_key": "escalation_rate",
        "direction": "decrease",
        "baseline_value": 0.4,
        "baseline_at": "2026-01-01T00:00:00+00:00",
        "target_value": 0.2,
        "horizon_date": "2026-07-01",
        "domain": "finance",
    }
    b.update(over)
    return b


def test_create_and_get_tenant_scoped(store):
    gs = GoalsStore(store)
    obj = gs.create(workspace="fptshop", created_by="u", payload=_body())
    assert obj["objective_id"].startswith("obj_")
    # same tenant can fetch.
    assert gs.get(objective_id=obj["objective_id"], workspace="fptshop") is not None
    # different tenant gets None (isolation).
    assert gs.get(objective_id=obj["objective_id"], workspace="long_chau") is None


def test_validation_rejects_bad_direction(store):
    gs = GoalsStore(store)
    with pytest.raises(ObjectiveValidationError) as exc:
        gs.create(workspace="fptshop", created_by="u",
                  payload=_body(direction="decrease", target_value=0.5))
    assert exc.value.field == "target_value"


def test_validation_rejects_horizon_before_baseline(store):
    gs = GoalsStore(store)
    with pytest.raises(ObjectiveValidationError) as exc:
        gs.create(workspace="fptshop", created_by="u",
                  payload=_body(horizon_date="2025-06-01"))
    assert exc.value.field == "horizon_date"


def test_record_point_updates_status_and_series(store):
    gs = GoalsStore(store)
    obj = gs.create(workspace="fptshop", created_by="u", payload=_body())
    oid = obj["objective_id"]
    # record a realized point on the expected line at the midpoint → on_track.
    res = gs.record_point(objective_id=oid, workspace="fptshop",
                          realized_value=0.3, observed_at="2026-04-01T00:00:00+00:00")
    assert res is not None
    assert res["status"] in ("on_track", "at_risk", "off_track")
    series = gs.series(objective_id=oid, workspace="fptshop")
    assert len(series) == 1
    assert series[0]["realized_value"] == 0.3
    # the denormalized objective status reflects the latest point.
    refreshed = gs.get(objective_id=oid, workspace="fptshop")
    assert refreshed["status"] == res["status"]


def test_record_point_rejects_other_tenant(store):
    gs = GoalsStore(store)
    obj = gs.create(workspace="fptshop", created_by="u", payload=_body())
    assert gs.record_point(objective_id=obj["objective_id"], workspace="long_chau",
                           realized_value=0.3) is None


def test_update_objective(store):
    gs = GoalsStore(store)
    obj = gs.create(workspace="fptshop", created_by="u", payload=_body())
    updated = gs.update(objective_id=obj["objective_id"], workspace="fptshop",
                        payload={"title": "New title"})
    assert updated["title"] == "New title"
    # cross-tenant update is a no-op (None).
    assert gs.update(objective_id=obj["objective_id"], workspace="long_chau",
                     payload={"title": "hax"}) is None
