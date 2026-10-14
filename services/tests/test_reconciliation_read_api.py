from __future__ import annotations

import asyncio

import pandas as pd
import pytest
from fastapi.routing import APIRoute

from services.api import reconciliation_read_service as reader
from services.api import routes_runs_reconciliation as routes
from services.api.auth import Principal
from services.runtime.reconciliation.cursor import InvalidCursor


def _row(row_id: str, status: str = "match", step_id: str = "s1") -> dict:
    return {
        "row_id": row_id, "step_id": step_id, "key": {"id": f"***{row_id}"},
        "status": status,
        "values": {"quantity": {"left": 1, "right": 1, "difference": 0}},
        "provenance": {"sources": [], "matched_count": 0, "date_range": None},
    }


def _projection(rows: list[dict], step_id: str = "s1") -> dict:
    group = {"row_count": len(rows), "measures": {}}
    return {
        "step_id": step_id, "status": "ready", "summary_json": {
            "totals": {}, "allocated": group,
            "unallocated": {"left": group, "right": group},
            "unexplained_diff": group,
        },
        "coverage_json": {"status": "unknown", "expected_periods": None,
                          "present_periods": [], "missing_periods": None},
        "rows_inline_json": rows, "rows_object_ref": None, "row_count": len(rows),
    }


def test_reader_pages_inline_rows_with_opaque_cursor():
    rows = [_row("1"), _row("2"), _row("3", "mismatch")]
    first, cursor = reader.read_page(
        [_projection(rows)], page_size=2, cursor=None,
        statuses=frozenset(), cursor_secret=b"secret",
    )
    assert [row.row_id for row in first] == ["1", "2"]
    assert cursor and "***" not in cursor
    second, next_cursor = reader.read_page(
        [_projection(rows)], page_size=2, cursor=cursor,
        statuses=frozenset(), cursor_secret=b"secret",
    )
    assert [row.row_id for row in second] == ["3"]
    assert next_cursor is None


def test_reader_streams_parquet_ref_and_never_returns_ref(monkeypatch):
    projection = _projection([])
    projection["rows_inline_json"] = None
    projection["rows_object_ref"] = {
        "__kind__": "agentops.table_ref/v1", "format": "parquet",
        "uri": "s3://private/rows.parquet", "rows": 1,
    }
    monkeypatch.setattr(reader, "iter_ref_batches", lambda ref: iter([pd.DataFrame([_row("7")])]))
    rows, cursor = reader.read_page(
        [projection], page_size=50, cursor=None,
        statuses=frozenset(), cursor_secret=b"secret",
    )
    assert rows[0].row_id == "7"
    assert cursor is None
    assert "uri" not in rows[0].model_dump_json()


def test_reader_rejects_non_parquet_object_ref():
    projection = _projection([])
    projection["rows_inline_json"] = None
    projection["rows_object_ref"] = {
        "__kind__": "agentops.table_ref/v1", "format": "pickle", "uri": "s3://private/x.pkl"
    }
    with pytest.raises(reader.ProjectionStorageError, match="Parquet"):
        reader.read_page([projection], page_size=50, cursor=None,
                         statuses=frozenset(), cursor_secret=b"secret")


def test_route_contract_has_both_permission_and_run_access_dependencies():
    route = next(r for r in routes.router.routes if isinstance(r, APIRoute))
    assert route.path == "/runs/{run_id}/reconciliation"
    labels = {getattr(dep.call, "__name__", "") for dep in route.dependant.dependencies}
    assert "dep" in labels  # require_permission("runs.read_details")
    assert "require_run_access" in labels


def test_route_returns_typed_not_available_without_leaking_storage(monkeypatch):
    principal = Principal("u", "u@example.test", "U", ["operator.finance"], [], tenant_id="tenant-a")
    monkeypatch.setattr(routes, "_get_store", lambda: type("Store", (), {
        "get_run": lambda self, run_id: {
            "id": run_id, "tenant_id": "tenant-a", "initiator": "u",
            "inputs": {"_execution_options": {}}
        }
    })())
    monkeypatch.setattr(routes, "_repository", lambda: type("Repo", (), {
        "list_for_run": lambda self, *args, **kwargs: []
    })())
    result = asyncio.run(routes.get_run_reconciliation(
        "run-1", step_id=None, cursor=None, page_size=50, status=None,
        principal=principal, _access="run-1"
    ))
    assert result.projection_status == "not_available"
    assert result.reason == "not_requested"
    assert "object" not in result.model_dump_json()


def test_route_uses_authoritative_run_tenant_for_admin_projection_read(monkeypatch):
    principal = Principal("admin", "admin@example.test", "Admin", ["platform.admin"], [])
    monkeypatch.setattr(routes, "_get_store", lambda: type("Store", (), {
        "get_run": lambda self, run_id: {
            "id": run_id, "tenant_id": "tenant-db", "inputs": {"chain": "stale-chain"}
        }
    })())
    captured = {}

    class Repo:
        def list_for_run(self, tenant_id, run_id, **kwargs):
            captured.update(tenant_id=tenant_id, run_id=run_id)
            return []

    monkeypatch.setattr(routes, "_repository", Repo)
    result = asyncio.run(routes.get_run_reconciliation(
        "run-1", step_id=None, cursor=None, page_size=50, status=None,
        principal=principal, _access="run-1",
    ))
    assert result.projection_status == "not_available"
    assert captured == {"tenant_id": "tenant-db", "run_id": "run-1"}


def test_tampered_cursor_is_rejected_by_reader():
    with pytest.raises(InvalidCursor):
        reader.read_page([_projection([_row("1")])], page_size=1, cursor="tampered",
                         statuses=frozenset(), cursor_secret=b"secret")
