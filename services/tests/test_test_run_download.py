"""Test-run download persistence + tenant/recording-scoped retrieval (#1).

A test-run is not a real run, so its downloads are persisted under a tenant +
recording scoped S3 key and retrieved via a prefix-validated streaming endpoint.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from services.api.routes_recording_library import (
    _TestRunArtifactWriter,
    _content_disposition,
    _valid_test_run_key,
)


def test_valid_key_under_tenant_recording_prefix():
    assert _valid_test_run_key(
        "tenants/fptshop/test-runs/rec1/abc123-DANH SACH.xlsx", "fptshop", "rec1") is True


def test_reject_cross_tenant_key():
    assert _valid_test_run_key(
        "tenants/long_chau/test-runs/rec1/abc-f.xlsx", "fptshop", "rec1") is False


def test_reject_cross_recording_key():
    assert _valid_test_run_key(
        "tenants/fptshop/test-runs/OTHER/abc-f.xlsx", "fptshop", "rec1") is False


def test_reject_traversal_and_empty():
    assert _valid_test_run_key("tenants/fptshop/test-runs/rec1/../../x", "fptshop", "rec1") is False
    assert _valid_test_run_key("", "fptshop", "rec1") is False
    assert _valid_test_run_key("runs/r1/browser/x", "fptshop", "rec1") is False


def test_writer_uploads_to_tenant_recording_key():
    mock_s3 = MagicMock()
    mock_s3.put_object.return_value = {}
    writer = _TestRunArtifactWriter(tenant_id="fptshop", recording_id="rec1")
    with patch("services.api.routes_recording_library._s3_client", return_value=mock_s3):
        key = writer.upload(name="DANH SÁCH HÓA ĐƠN.xlsx", body=b"x", content_type="application/octet-stream")
    assert key is not None
    assert key.startswith("tenants/fptshop/test-runs/rec1/"), key
    assert key.endswith("-DANH SÁCH HÓA ĐƠN.xlsx"), key
    # the returned key passes its own validation gate
    assert _valid_test_run_key(key, "fptshop", "rec1")
    assert mock_s3.put_object.call_args[1]["Key"] == key


def test_content_disposition_blocks_header_injection():
    # A quote in the (attacker-influenced) filename must not break out of the
    # quoted-string, and a CRLF must not survive into the header value.
    quote_break = _content_disposition('x".png')
    assert '"x.png"' in quote_break  # the raw " is stripped from the fallback
    assert 'x%22.png' in quote_break  # preserved (percent-encoded) in filename*

    crlf = _content_disposition("foo\r\nSet-Cookie: evil")
    assert "\r" not in crlf and "\n" not in crlf
    assert "%0D%0A" in crlf  # CRLF survives only percent-encoded


def test_content_disposition_preserves_unicode_name():
    cd = _content_disposition("DANH SÁCH HÓA ĐƠN.xlsx")
    # ASCII fallback present + RFC 5987 filename* carries the real unicode name
    assert 'filename="DANH S' in cd
    assert "filename*=UTF-8''" in cd
    assert "%C3%81" in cd  # the Á byte sequence, percent-encoded


def test_writer_returns_none_on_s3_failure():
    mock_s3 = MagicMock()
    mock_s3.put_object.side_effect = RuntimeError("minio down")
    writer = _TestRunArtifactWriter(tenant_id="fptshop", recording_id="rec1")
    with patch("services.api.routes_recording_library._s3_client", return_value=mock_s3):
        assert writer.upload(name="f.xlsx", body=b"x", content_type="application/octet-stream") is None


# ── Stale captured session → graceful failed result (regression: was 500) ──────


def _expired_session_setup(vault_error: PermissionError):
    """Wire a store whose recording references a session the vault rejects."""
    store = MagicMock()
    conn_cm = MagicMock()
    conn_cm.__enter__.return_value = "conn"
    conn_cm.__exit__.return_value = False
    store._conn.return_value = conn_cm
    store._fetchone.return_value = {"recorded_steps": "[]", "session_ref": "sess_stale"}
    vault = MagicMock()
    vault.get.side_effect = vault_error
    principal = MagicMock(username="lead@example.com", roles=["finance.tax_lead"],
                          kind="user", worker_id=None, is_admin=False)
    return store, vault, principal


def test_test_run_expired_session_returns_failed_not_500():
    """A captured session past its TTL must yield a clean failed ReplayResult with an
    actionable Vietnamese message — never an unhandled PermissionError → HTTP 500."""
    import asyncio
    from services.api.routes_recording_library import recording_test_run
    from services.api._recording_shared import TestRunBody

    store, vault, principal = _expired_session_setup(PermissionError("session expired"))
    with patch("services.api.routes_recording_library._get_store", return_value=store), \
         patch("services.api.routes_recording_library._get_vault", return_value=vault), \
         patch("services.api.routes_recording_library._vault_tenant", return_value="fptshop"):
        result = asyncio.run(
            recording_test_run("worker_x", "rec_x", TestRunBody(), p=principal)
        )
    assert result["status"] == "failed"
    assert "hết hạn" in result["error"]
    vault.get.assert_called_once()
    store.audit.assert_called_once()  # the stale-session run is still audited


def test_test_run_starts_async_job_returns_running():
    """A replay can take tens of minutes (slow portal), so the POST must NOT run it
    inline — it starts a background job and returns {status:'running', invocation_id}
    immediately, after persisting a 'running' placeholder to test_result."""
    import asyncio

    from services.api._recording_shared import TestRunBody
    from services.api.routes_recording_library import recording_test_run

    store = MagicMock()
    conn_cm = MagicMock()
    conn_cm.__enter__.return_value = "conn"
    conn_cm.__exit__.return_value = False
    store._conn.return_value = conn_cm
    # session_ref=None → no vault lookup → cookies=None → goes straight to the job
    store._fetchone.return_value = {"recorded_steps": "[]", "session_ref": None}
    store._json.side_effect = lambda v: v
    principal = MagicMock(username="lead@example.com", roles=["finance.tax_lead"],
                          kind="user", worker_id=None, is_admin=False)

    async def _noop(**kw):  # never launch a real browser in a unit test
        return None

    with patch("services.api.routes_recording_library._get_store", return_value=store), \
         patch("services.api.routes_recording_library._vault_tenant", return_value="fptshop"), \
         patch("services.api.routes_recording_library._run_replay_job", _noop):
        result = asyncio.run(recording_test_run(
            "worker_x", "rec_x",
            TestRunBody(dynamic_params={"date_from": "27/05/2026", "date_to": "03/06/2026"}),
            p=principal,
        ))

    assert result["status"] == "running"
    assert result["invocation_id"].startswith("inv_")
    assert "test-run/status" in result["poll_url"]
    # a running placeholder was written to test_result (so the poll endpoint sees it)
    wrote_running = any(
        "UPDATE skill_recordings SET test_result" in str(c.args[1])
        for c in store._exec.call_args_list
    )
    assert wrote_running, store._exec.call_args_list


def test_test_run_authz_denied_session_raises_403():
    """A non-expired PermissionError (tenant/owner mismatch) is a real authorization
    denial → 403, distinct from the stale-session failed-result path."""
    import asyncio
    from fastapi import HTTPException
    from services.api.routes_recording_library import recording_test_run
    from services.api._recording_shared import TestRunBody

    store, vault, principal = _expired_session_setup(PermissionError("tenant mismatch"))
    with patch("services.api.routes_recording_library._get_store", return_value=store), \
         patch("services.api.routes_recording_library._get_vault", return_value=vault), \
         patch("services.api.routes_recording_library._vault_tenant", return_value="fptshop"):
        try:
            asyncio.run(recording_test_run("worker_x", "rec_x", TestRunBody(), p=principal))
            assert False, "expected HTTPException(403)"
        except HTTPException as exc:
            assert exc.status_code == 403


# ── stale-"running" recovery (pod restart strands the row) ───────────────────
def test_is_stale_running_flags_old_running_but_not_fresh_or_terminal():
    from datetime import datetime, timedelta, timezone
    from services.api.routes_recording_library import _is_stale_running
    from services.api.config import settings

    floor = int(settings.replay_download_timeout_s)
    old = (datetime.now(timezone.utc) - timedelta(seconds=floor + 600)).isoformat()
    fresh = datetime.now(timezone.utc).isoformat()
    assert _is_stale_running({"status": "running", "started_at": old}) is True
    assert _is_stale_running({"status": "running", "started_at": fresh}) is False
    # a terminal result is never "stale", and a missing/garbage timestamp is not stale
    assert _is_stale_running({"status": "success", "started_at": old}) is False
    assert _is_stale_running({"status": "running"}) is False
    assert _is_stale_running({"status": "running", "started_at": "garbage"}) is False


# ── upload_ref: a screenshot step in a Studio test run (recording-screenshot-evidence R-2) ──


def test_writer_upload_ref_is_the_run_writers_contract_under_the_test_run_prefix():
    """A test run of a recording with a ``screenshot`` step calls ``upload_ref`` (the
    ``_MinIOArtifactWriter`` contract); without it the replay fails "no file store"."""
    from services.runtime.object_refs import parse_ref, require_tenant_ref

    mock_s3 = MagicMock()
    writer = _TestRunArtifactWriter(tenant_id="fptshop", recording_id="rec1")
    writer.bucket = "agentos-test-bucket"
    with patch("services.api.routes_recording_library._s3_client", return_value=mock_s3):
        ref = writer.upload_ref(name="grid.png", body=b"png", content_type="image/png")
    bucket, key = parse_ref(ref)
    assert bucket == "agentos-test-bucket" and key.endswith("-grid.png")
    require_tenant_ref(ref, "fptshop")
    assert _valid_test_run_key(key, "fptshop", "rec1")  # ``test-run/file`` can serve it
    assert mock_s3.put_object.call_args[1] == {
        "Bucket": "agentos-test-bucket", "Key": key, "Body": b"png", "ContentType": "image/png"}


def test_writer_upload_ref_fails_loud_where_upload_returns_none():
    writer = _TestRunArtifactWriter(tenant_id="fptshop", recording_id="rec1")
    writer.bucket = "agentos-test-bucket"
    down = MagicMock()
    down.put_object.side_effect = RuntimeError("minio down")
    with patch("services.api.routes_recording_library._s3_client", return_value=down):
        with pytest.raises(RuntimeError, match="minio down"):
            writer.upload_ref(name="grid.png", body=b"png", content_type="image/png")
    writer.bucket = ""
    with patch("services.api.routes_recording_library._s3_client", return_value=MagicMock()):
        with pytest.raises(RuntimeError, match="object store unavailable"):
            writer.upload_ref(name="grid.png", body=b"png", content_type="image/png")


def test_a_test_run_screenshot_step_stores_its_png_through_the_writer():
    """The replay ``screenshot`` dispatch with the TEST-RUN writer (not a fake uploader)."""
    import asyncio

    from services.runtime.replay.screenshot import take_screenshot

    page = MagicMock()

    async def _shot(**_kw):
        return b"PNG-bytes"

    page.screenshot = _shot
    mock_s3 = MagicMock()
    writer = _TestRunArtifactWriter(tenant_id="fptshop", recording_id="rec1")
    writer.bucket = "agentos-test-bucket"
    with patch("services.api.routes_recording_library._s3_client", return_value=mock_s3):
        entry = asyncio.run(take_screenshot(
            page, {"seq": 2, "action": "screenshot", "name": "grid"},
            minio_writer=writer, timeout_ms=1000, taken=[]))
    assert entry["filename"] == "grid.png" and entry["ref"].startswith("minio://agentos-test-bucket/")
    assert mock_s3.put_object.call_args[1]["Body"] == b"PNG-bytes"
