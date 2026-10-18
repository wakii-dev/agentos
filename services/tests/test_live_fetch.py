"""Tests for live_fetch activities — mock clients, no real network."""
from __future__ import annotations

import json
import os
import socket
from urllib.parse import urlparse

import pytest
from pathlib import Path
from unittest.mock import patch, AsyncMock

from services.runtime.activities.live_fetch import (
    fetch_bi_source, fetch_cqt_sources, fetch_tax_sources, resolve_tax_inputs,
    _read_session_state,
)
from services.runtime.runtime_session_client import RuntimeSessionError


FAKE_SESSION_DICT = {"cookies": [{"name": "jwt", "value": "tok123"}]}
# Map every test session key to a per-portal fetch worker, as routes_runs injects
# at run-start. The activities read sessions via the service-principal endpoint
# (mocked here) — they no longer touch the vault.
_WORKER_MAP = {
    "cqt-sess": "automation_cqt_browser",
    "bi-sess": "automation_bi_browser",
    "einv-sess": "automation_einvoice_browser",
}


def _patch_fetch_session(session=FAKE_SESSION_DICT):
    """Patch the runtime session client at its source module (the activity
    imports it lazily, so the patch lands before name resolution)."""
    return patch(
        "services.runtime.runtime_session_client.fetch_session",
        return_value={"storage_state": {"cookies": session.get("cookies", []), "origins": []},
                      "session": session},
    )


def _s3_endpoint_reachable(timeout: float = 2.0) -> bool:
    """Probe the configured MinIO/S3 endpoint with a short TCP connect.

    The CQT-flow test triggers ``upload_to_s3`` after the mocked download
    completes. boto3 has no global timeout, so an unreachable endpoint
    (e.g. cluster MinIO from a developer laptop) blocks until pytest's
    own timeout fires. Gate the test on reachability so it runs in-cluster
    and skips cleanly elsewhere.
    """
    endpoint = os.environ.get(
        "AGENTOS_S3_ENDPOINT",
        "http://minio.ho-agentos-infra.svc.cluster.local:9000",
    )
    parsed = urlparse(endpoint)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not host:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


_S3_REACHABLE = _s3_endpoint_reachable()


@pytest.fixture
def ctx(tmp_path):
    return {
        "workspace": str(tmp_path / "ws"),
        "store": None,
        "inputs": {"_session_worker_map": dict(_WORKER_MAP), "_run_chain": "fptshop"},
    }


@pytest.mark.network
@pytest.mark.skipif(
    not _S3_REACHABLE,
    reason="MinIO/S3 endpoint not reachable — upload_to_s3() would block the boto3 connect attempt. Runs in-cluster only.",
)
@pytest.mark.asyncio
async def test_fetch_tax_sources_cqt(ctx, tmp_path):
    """CQT client exports files to workspace.

    Marked ``network`` because the activity calls ``upload_to_s3`` after the
    mocked CQT download completes; that uses real boto3 against the configured
    MinIO endpoint. CqtClient itself is mocked so the CQT portal is never hit.
    """
    with _patch_fetch_session(), \
         patch("services.domain.tax_reconciliation.cqt_client.CqtClient.export_hddt", new=AsyncMock(return_value=b"hddt")), \
         patch("services.domain.tax_reconciliation.cqt_client.CqtClient.export_mtt", new=AsyncMock(return_value=b"mtt")):
        result = await fetch_cqt_sources(
            ctx, run_id="run-1", actor="tester", roles=["finance.operator"], task_id="t1",
            date_range={"from": "01/01/2024", "to": "31/01/2024"},
            cqt_session_key="cqt-sess", workspace_dir=str(tmp_path / "ws"),
        )
    assert result["cqt_files"] is not None
    assert len(result["cqt_files"]) == 2


# ── R-03 cutover: sessions read via service principal, not the vault ─────────

@pytest.mark.asyncio
async def test_read_session_state_uses_bound_worker(ctx):
    """_read_session_state resolves the bound worker from the run's worker map and
    calls the runtime endpoint with (key, worker_id) — never the vault."""
    with patch("services.runtime.runtime_session_client.fetch_session",
               return_value={"session": FAKE_SESSION_DICT}) as fs:
        state = await _read_session_state(ctx, "cqt-sess")
    assert state == FAKE_SESSION_DICT
    # BYOT O-5: the read also names WHO the run acts for (4th arg). These ctxs name
    # nobody, so it is None — and the API then refuses to hand over anybody's session.
    # The positive case (an identity IS threaded) is pinned in test_tb_byot_resume.
    fs.assert_called_once_with("cqt-sess", "automation_cqt_browser", "fptshop", None)


@pytest.mark.asyncio
async def test_read_session_state_temporal_nested_inputs():
    """Temporal WorkerRuntime path: the run inputs (and thus the worker map) reach
    the activity nested under ``_inputs`` (worker._wrapped → ActivityAdapter),
    NOT at the top level. _read_session_state must still find the binding."""
    temporal_ctx = {
        "workspace": "/tmp/x",
        "run_id": "run-1",
        # Mirrors the worker-merged payload: step inputs at the top level plus
        # the full run inputs (carrying the worker map) under "_inputs".
        "inputs": {
            "cqt_session_key": "cqt-sess",
            "_inputs": {"_session_worker_map": dict(_WORKER_MAP), "_run_chain": "fptshop"},
            "_activity_name": "fetch_cqt_sources",
            "_adapter_type": "activity",
        },
    }
    with patch("services.runtime.runtime_session_client.fetch_session",
               return_value={"session": FAKE_SESSION_DICT}) as fs:
        state = await _read_session_state(temporal_ctx, "cqt-sess")
    assert state == FAKE_SESSION_DICT
    fs.assert_called_once_with("cqt-sess", "automation_cqt_browser", "fptshop", None)


@pytest.mark.asyncio
async def test_read_session_state_no_binding_raises(ctx):
    """A session with no bound worker (run-start binding missing) fails fast.

    Now a typed ``SessionNotBoundError`` (⊂ ``OperationError``) so Temporal marks it
    ``non_retryable`` and the run fails in seconds instead of retry-storming for
    minutes — same fast-fail the recording-fetch path got."""
    from services.runtime.operations.base import SessionNotBoundError
    with pytest.raises(SessionNotBoundError, match="no bound fetch worker"):
        await _read_session_state(ctx, "unmapped-sess")


@pytest.mark.asyncio
async def test_read_session_state_maps_runtime_error(ctx):
    """An endpoint 4xx (forbidden/expired) surfaces as a clean RuntimeError."""
    with patch("services.runtime.runtime_session_client.fetch_session",
               side_effect=RuntimeSessionError(403, "SESSION_FORBIDDEN")):
        with pytest.raises(RuntimeError, match="SESSION_FORBIDDEN"):
            await _read_session_state(ctx, "cqt-sess")


@pytest.mark.asyncio
async def test_bi_reads_via_service_principal(ctx, tmp_path):
    """BI fetch reads its session through the endpoint, not the vault."""
    ws = tmp_path / "ws"
    with patch("services.runtime.runtime_session_client.fetch_session",
               return_value={"session": FAKE_SESSION_DICT}) as fs, \
         patch("services.domain.tax_reconciliation.bi_client.BiClient.export_csv",
               new=AsyncMock(return_value=b"col1,col2\n1,2")), \
         patch("services.runtime.activities.live_fetch.upload_to_s3"):
        result = await fetch_bi_source(
            ctx, run_id="run-1", actor="tester", roles=["finance.operator"], task_id="t1",
            date_range={"from": "01/01/2024", "to": "31/01/2024"},
            bi_session_key="bi-sess", workspace_dir=str(ws),
        )
    fs.assert_called_once_with("bi-sess", "automation_bi_browser", "fptshop", None)
    assert result["bi_file"] is not None


@pytest.mark.asyncio
async def test_fetch_cqt_sources_reuses_existing_files(ctx, tmp_path):
    """On Temporal retry, CQT files already written to workspace are reused."""
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "cqt_hddt_0_01012024.xlsx").write_bytes(b"hddt")
    (ws / "cqt_mtt_0_01012024.xlsx").write_bytes(b"mtt")
    with patch("services.domain.tax_reconciliation.cqt_client.CqtClient.export_hddt") as hddt, \
         patch("services.domain.tax_reconciliation.cqt_client.CqtClient.export_mtt") as mtt:
        result = await fetch_cqt_sources(
            ctx, run_id="run-1", actor="tester", roles=["finance.operator"], task_id="t1",
            date_range={"from": "01/01/2024", "to": "31/01/2024"},
            cqt_session_key="cqt-sess", workspace_dir=str(ws),
        )
    hddt.assert_not_called()
    mtt.assert_not_called()
    assert len(result["cqt_files"]) == 2


@pytest.mark.asyncio
async def test_fetch_bi_source_reuses_existing_file(ctx, tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    bi = ws / "bi_faf001_01012024.csv"
    bi.write_bytes(b"data")
    with patch("services.domain.tax_reconciliation.bi_client.BiClient.export_csv") as export_csv:
        result = await fetch_bi_source(
            ctx, run_id="run-1", actor="tester", roles=["finance.operator"], task_id="t1",
            date_range={"from": "01/01/2024", "to": "31/01/2024"},
            bi_session_key="bi-sess", workspace_dir=str(ws),
        )
    export_csv.assert_not_called()
    assert result["bi_file"] == str(bi)


@pytest.mark.asyncio
async def test_fetch_tax_sources_no_session(ctx, tmp_path):
    """When no session keys provided, sources return None gracefully."""
    result = await fetch_tax_sources(
        ctx, run_id="run-2", actor="tester", roles=["finance.operator"], task_id="t2",
        date_range={"from": "01/01/2024", "to": "31/01/2024"},
        workspace_dir=str(tmp_path / "ws"),
    )
    assert result["cqt_files"] is None
    assert result["bi_file"] is None


@pytest.mark.asyncio
async def test_resolve_tax_inputs_uploaded_priority(ctx):
    """Uploaded files take priority over fetched."""
    inputs = {"cqt_files": ["/data/cqt.xlsx"], "bi_file": "/data/bi.csv"}
    fetched = {"cqt_files": ["/fetched/cqt.xlsx"], "bi_file": "/fetched/bi.csv"}

    result = await resolve_tax_inputs(ctx, run_id="run-3", inputs=inputs, fetched_sources=fetched)
    assert result["cqt_files"] == ["/data/cqt.xlsx"]
    assert result["bi_file"] == "/data/bi.csv"
    assert result["source"] == "uploaded"


@pytest.mark.asyncio
async def test_resolve_tax_inputs_fetched_fallback(ctx):
    """When no uploads, use fetched sources."""
    inputs = {}
    fetched = {"cqt_files": ["/fetched/cqt.xlsx"], "bi_file": "/fetched/bi.csv"}

    result = await resolve_tax_inputs(ctx, run_id="run-4", inputs=inputs, fetched_sources=fetched)
    assert result["cqt_files"] == ["/fetched/cqt.xlsx"]
    assert result["bi_file"] == "/fetched/bi.csv"
    assert result["source"] == "fetched"


@pytest.mark.asyncio
async def test_resolve_tax_inputs_empty(ctx):
    """When nothing available, returns empty lists."""
    result = await resolve_tax_inputs(ctx, run_id="run-5", inputs={}, fetched_sources={})
    assert result["cqt_files"] == []
    assert result["bi_file"] is None
    assert result["source"] == "fetched"
