"""PostgreSQL trace: catalog-owned dates survive writer config drift."""
import asyncio
import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from services.runtime.activities._db_uow import transaction_sandbox
from services.runtime.activities.dataset_read import dataset_read
from services.runtime.activities.dataset_register import dataset_register
from services.runtime.activities.dataset_store import dataset_store
from services.runtime.activities.source_coverage import build_recording_receipt
from services.runtime.store import Store


@pytest.mark.parametrize("rows", [[], [{"review_key": "A"}]])
def test_previous_day_reuses_catalog_timezone_and_parameter(rows):
    store = Store(db_url=os.environ["AGENTOPS_DB_URL"])
    tenant, portal = "coverage-review", f"portal_{uuid4().hex}"
    with transaction_sandbox(store) as uow:
        store._exec(
            uow.connection,
            "INSERT INTO portal_catalog (source_system, display_name, login_url, tenant_id) "
            "VALUES (?, ?, ?, ?)",
            (portal, "Coverage review", "https://coverage.test.invalid", tenant),
        )
        ctx = {"store": store, "activity_uow": uow, "run_id": f"review-{uuid4().hex}",
               "task_id": "sink", "inputs": {}, "vars": {"chain": tenant}}
        canonical = {"portal": portal, "natural_key": ["review_key"],
                     "schema_columns": ["review_key"], "business_date_param": "catalog_day",
                     "coverage_mode": "previous_day", "timezone": "Asia/Ho_Chi_Minh"}
        registered = asyncio.run(dataset_register(ctx, _step_config=canonical, rows=[]))
        receipt = build_recording_receipt(
            recording_id="review-daily", param_keys=[], dynamic_params={},
            reference_at="2026-09-05T17:30:00Z",
        )
        stored = asyncio.run(dataset_store(
            ctx, _step_config={**canonical, "timezone": "UTC",
                               "business_date_param": "edited_day"},
            rows=rows, fetch_receipt=receipt,
        ))
        assert stored["dataset_id"] == registered["dataset_id"]
        assert stored["business_date_range"] == ["2026-09-05", "2026-09-05"]
        assert stored["daily_coverage"][0]["rows_fetched"] == len(rows)
        assert ctx["inputs"]["catalog_day"].isoformat() == "2026-09-05"
        # dataset_read resolves its id through the RD-11 dataset_ref discriminated
        # union; the runtime id is supplied as the upstream-wired kwarg (as the DAG
        # builder does via ${persist.dataset_id}). This is the real persist→read path.
        read_config = {"dataset_ref": {"mode": "upstream", "from_step": "sink"}}
        result = asyncio.run(dataset_read(
            {**ctx, "now": datetime(2026, 9, 5, 12, tzinfo=timezone.utc)},
            _step_config=read_config, dataset_id=stored["dataset_id"], period="today",
        ))
        assert result["period_start"] == "2026-09-05"
        assert result["covered_dates_count"] == 1
        assert result["rows_read"] == len(rows)
        with pytest.raises(ValueError, match="DATASET_PERIOD_INCOMPLETE"):
            asyncio.run(dataset_read(
                {**ctx, "now": datetime(2026, 9, 4, 12, tzinfo=timezone.utc)},
                _step_config=read_config, dataset_id=stored["dataset_id"], period="today",
            ))
