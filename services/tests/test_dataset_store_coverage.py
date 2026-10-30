import asyncio
from contextlib import nullcontext
from datetime import datetime, timezone

import pytest

from services.runtime.activities import dataset_store as dataset_store_module
from services.runtime.specs.fetch_receipt_output import receipt_outputs


def _receipt(start: str, end: str) -> dict:
    return {
        "completed": True,
        "pagination_complete": True,
        "date_param_keys": ["date_from", "date_to"],
        "date_params": {"date_from": start, "date_to": end},
        "requested_date_params": {"date_from": start, "date_to": end},
    }


def test_multi_day_fetch_without_per_row_business_date_fails(monkeypatch):
    async def fake_register(*_args, **_kwargs):
        return {"dataset_id": "dataset-1", "portal": "portal-1",
                "business_date_map": {"param": "as_of_date"}}

    monkeypatch.setattr(dataset_store_module, "dataset_register", fake_register)
    config = {
        "coverage_mode": "run_input_range",
        "business_date_param": "as_of_date",
    }
    # A real run always carries its non-default tenant (``vars.chain``); without it
    # build_fetch_envelope fails closed on the tenant BEFORE the date rule is reached.
    with pytest.raises(ValueError, match="DATASET_BUSINESS_DATE_AMBIGUOUS"):
        asyncio.run(dataset_store_module.dataset_store(
            {"run_id": "run-1", "task_id": "sink", "inputs": {},
             "vars": {"chain": "tenant-a"}},
            _step_config=config, rows=[{"id": "A"}],
            fetch_receipt=_receipt("2026-09-01", "2026-09-03"),
        ))


def test_receipt_output_propagates_single_source_or_upstream_receipt():
    receipt = _receipt("2026-09-01", "2026-09-01")
    assert receipt_outputs({"fetch_receipts": {"op": receipt}}, {}) == {
        "fetch_receipt": receipt,
    }
    assert receipt_outputs({}, {"_fetch_receipt": receipt}) == {
        "fetch_receipt": receipt,
    }


def test_multiple_local_receipts_cannot_be_replaced_by_one_upstream_receipt():
    receipt = _receipt("2026-09-01", "2026-09-01")
    receipts = {"first": receipt, "second": receipt}
    assert receipt_outputs({"fetch_receipts": receipts}, {"_fetch_receipt": receipt}) == {
        "fetch_receipts": receipts,
    }


def test_recording_fetch_receipt_reports_parameters_actually_sent_to_replay(monkeypatch):
    import pandas as pd

    from services.runtime.activities import recording_fetch
    from services.runtime.specs import artifact_data

    class Store:
        def _conn(self):
            return nullcontext(object())

        def _fetchone(self, _connection, sql, _params):
            if "skill_recordings" in sql:
                return {"recorded_steps": [
                    {"value": "{{runtime.date_from}}", "date_format": "yyyy-MM-dd"},
                    {"value": "{{runtime.date_to}}", "date_format": "yyyy-MM-dd"},
                ]}
            return {"started_at": datetime(2026, 9, 4, tzinfo=timezone.utc)}

        def _now(self):
            return datetime(2026, 9, 4, tzinfo=timezone.utc)

    sent = {}

    async def replay(ctx, **kwargs):
        job = recording_fetch._build_recording_job(
            ctx, kwargs["session_key"], kwargs["recording_id"], kwargs.get("dynamic_params"),
        )
        sent.update(job.dynamic_params)
        return {"evidence": {"downloads": [{"artifact_id": 1, "filename": "x.csv"}]}}

    monkeypatch.setattr(recording_fetch, "fetch_via_recording", replay)
    monkeypatch.setattr(
        artifact_data, "load_download_frame", lambda *_args, **_kwargs: pd.DataFrame([{"id": 1}]),
    )
    spec = {"skill_id": "fetcher", "operations": [{
        "id": "fetch", "kind": "fetch",
        "params": {
            "source": "recording", "access_method": "browser_recording",
            "recording_id": "rec-1",
            "dynamic_params": {"date_from": "2026-09-01", "date_to": "2026-09-03"},
        },
    }]}
    inputs = {
        "_run_chain": "tenant-a", "date_from": "2026-09-02", "date_to": "2026-09-03",
        "_session_worker_map": {"portal": "fetcher"},
    }
    resolved = asyncio.run(recording_fetch.resolve_browser_recording_fetch_data(
        spec, {}, run_id="run-1", task_id="fetch", inputs=inputs, store=Store(),
    ))
    receipt = resolved["fetch_receipts"]["fetch"]
    assert receipt["date_params"] == {key: sent[key] for key in ("date_from", "date_to")}
    assert receipt["date_params"]["date_from"] == "2026-09-02"
    assert receipt["requested_date_params"]["date_from"] == "2026-09-02"


def test_receipt_reports_saved_fixed_date_actually_sent_so_coverage_rejects_it(monkeypatch):
    """#1619: a recording whose saved param schema pins ``date_from`` replays the pinned
    date, not the run's. The receipt must say so (single source: the replay request) so
    ``coverage_range`` refuses to certify the run's period — reverting the receipt to the
    run inputs reports 09-02 as fetched and the coverage silently passes."""
    import pandas as pd

    from services.runtime.activities import recording_fetch
    from services.runtime.activities.source_coverage import coverage_range
    from services.runtime.specs import artifact_data

    steps = [
        {"value": "{{runtime.date_from}}", "date_format": "yyyy-MM-dd"},
        {"value": "{{runtime.date_to}}", "date_format": "yyyy-MM-dd"},
    ]

    class Store:
        def _conn(self):
            return nullcontext(object())

        def _fetchone(self, _connection, sql, _params):
            if "dynamic_param_config" in sql:
                return {"dynamic_param_config": [
                    {"key": "date_from", "mode": "fixed", "value": "2026-09-01"},
                ], "recorded_steps": steps}
            if "skill_recordings" in sql:
                return {"recorded_steps": steps}
            return {"started_at": datetime(2026, 9, 4, tzinfo=timezone.utc)}

        def _now(self):
            return datetime(2026, 9, 4, tzinfo=timezone.utc)

    sent = {}

    async def replay(ctx, **kwargs):
        job = recording_fetch._build_recording_job(
            ctx, kwargs["session_key"], kwargs["recording_id"], kwargs.get("dynamic_params"),
        )
        sent.update(job.dynamic_params)
        return {"evidence": {"downloads": [{"artifact_id": 1, "filename": "x.csv"}]}}

    monkeypatch.setattr(recording_fetch, "fetch_via_recording", replay)
    monkeypatch.setattr(
        artifact_data, "load_download_frame", lambda *_args, **_kwargs: pd.DataFrame([{"id": 1}]),
    )
    spec = {"skill_id": "fetcher", "operations": [{
        "id": "fetch", "kind": "fetch",
        "params": {"source": "recording", "access_method": "browser_recording",
                   "recording_id": "rec-1"},
    }]}
    inputs = {
        "_run_chain": "tenant-a", "date_from": "2026-09-02", "date_to": "2026-09-03",
        "_session_worker_map": {"portal": "fetcher"},
    }
    resolved = asyncio.run(recording_fetch.resolve_browser_recording_fetch_data(
        spec, {}, run_id="run-1", task_id="fetch", inputs=inputs, store=Store(),
    ))
    receipt = resolved["fetch_receipts"]["fetch"]
    assert sent["date_from"] == "2026-09-01"
    assert receipt["date_params"] == {"date_from": "2026-09-01", "date_to": "2026-09-03"}
    assert receipt["requested_date_params"]["date_from"] == "2026-09-02"
    with pytest.raises(ValueError, match="SOURCE_DATE_MODE_MISMATCH"):
        coverage_range({"coverage_mode": "run_input_range"}, receipt)


def test_mode_b_replay_receives_trial_date_inputs(monkeypatch):
    from services.runtime.activities import recording_fetch
    from services.runtime.ai.trial_recording import _replay_recording_fetch

    captured = {}

    async def resolve(_spec, _fetch, **kwargs):
        captured.update(kwargs["inputs"])
        return {"fetch_data": {"fetch": [{"id": 1}]}}

    monkeypatch.setattr(recording_fetch, "resolve_browser_recording_fetch_data", resolve)
    skill = {"skill_spec": {"skill_id": "fetcher", "operations": [{
        "id": "fetch", "kind": "fetch",
        "params": {
            "source": "recording", "access_method": "browser_recording",
            "recording_id": "rec-real-1",
        },
    }]}}
    data, failure = _replay_recording_fetch(
        skill, run_id="trial-1", tenant_id="tenant-a",
        session_worker_map={"portal": "fetcher"}, store=object(),
        runtime_inputs={"date_from": "2026-09-01", "date_to": "2026-09-03"},
    )
    assert failure is None
    assert data == {"fetch": [{"id": 1}]}
    assert captured["date_from"] == "2026-09-01"
    assert captured["date_to"] == "2026-09-03"


def test_capped_test_run_preview_never_claims_complete_coverage(monkeypatch):
    from services.runtime.ai import trial_recording
    from services.runtime.specs import artifact_data

    class Store:
        reads = 0

        def _conn(self):
            return nullcontext(object())

        def _fetchone(self, _connection, _sql, _params):
            self.reads += 1
            return {
                "recorded_steps": [
                    {"value": "{{runtime.date_from}}", "date_format": "yyyy-MM-dd"},
                    {"value": "{{runtime.date_to}}", "date_format": "yyyy-MM-dd"},
                ],
                "test_result": {
                    "status": "success", "started_at": "2026-09-04T00:00:00Z",
                    "dynamic_params": {
                        "date_from": "2026-09-01", "date_to": "2026-09-03",
                    },
                    "downloads": [{"minio_key": "trial/x.csv"}],
                },
            }

    monkeypatch.setattr(
        artifact_data, "resolve_download_data",
        lambda *_args, **_kwargs: range(trial_recording._TRIAL_FETCH_SAMPLE_ROWS),
    )
    store = Store()
    payload = trial_recording._test_run_fetch_data(store, [{
        "id": "fetch", "params": {"recording_id": "rec-real-1"},
    }], "tenant-a")
    data, receipts = trial_recording.split_replay_payload(payload)
    assert store.reads == 1
    assert len(data["fetch"]) == trial_recording._TRIAL_FETCH_SAMPLE_ROWS
    assert receipts["fetch"]["pagination_complete"] is False
