"""Deterministic record→replay→download→parse→DataFrame E2E in a REAL browser.

Proves the FULL fetch chain mechanically, with NO real credentials and NO live
portal: a local mock portal (loopback ``http.server``) serves a login form +
dashboard + a CSV export with a fixed payload, and a recorded-steps fixture
drives a REAL headless Chromium through it via the production ``replay()``
engine (the same code path ``BrowserWorker._fetch_via_recording`` runs).

What it asserts (the chain, end to end):

  1. record  — the recorded_steps fixture (navigate→input→click→navigate→download)
  2. replay  — ``replay()`` executes them against a real Playwright page and the
               mock portal; the login POST sets a session cookie, the dashboard
               loads, and the export link triggers a Playwright download captured
               via ``page.expect_download()``.
  3. download— the download fires with the expected filename and is persisted by
               the same ``minio_writer`` contract the real worker uses (here a
               local-dir writer so the saved bytes are inspectable without MinIO).
  4. parse   — the saved bytes equal the deterministic export payload AND parse
               (``pandas.read_csv``) to the expected DataFrame (sku/price rows).

Gating mirrors ``test_browser_worker_real.py``: marked ``@pytest.mark.real`` and
skipped unless ``AGENTOPS_BROWSER_MODE=real`` + Playwright is importable. Locally
(no browser / mode unset) it SKIPS; the parent runs it in the browser-worker pod
with ``AGENTOPS_BROWSER_MODE=real`` where a real Chromium is installed.
"""
from __future__ import annotations

import io
import os
from pathlib import Path

import pytest

from services.runtime.replay_engine import replay
from services.tests.fixtures.mock_portal import EXPORT_CSV_BYTES, start_mock_portal
from services.tests.fixtures.mock_portal_recording import build_recorded_steps


pytestmark = pytest.mark.real


class _LocalDirWriter:
    """MinIO-writer stand-in honoring the ``replay()`` ``minio_writer`` contract.

    ``replay()`` / ``_process_download`` call ``upload(name=, body=, content_type=)``
    and store the returned key under ``download["minio_key"]``. We write the bytes
    to a local dir keyed by ``name`` so the test can read the persisted artifact
    back and verify the bytes survived the full save path (Playwright download →
    ``download.path()`` → ``read_bytes()`` → writer). This is the same monkeypatch
    pattern the prompt describes (MinIO upload → local dir).
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.objects: dict[str, bytes] = {}

    def upload(self, *, name: str, body: bytes, content_type: str) -> str:
        # Use only the basename so a portal-supplied filename can't escape the dir.
        safe = Path(name).name or "download"
        dest = self.root / safe
        dest.write_bytes(body)
        key = str(dest)
        self.objects[key] = body
        return key


@pytest.mark.asyncio
async def test_record_replay_download_parse_dataframe(tmp_path):
    if os.environ.get("AGENTOPS_BROWSER_MODE", "mock").lower() != "real":
        pytest.skip("AGENTOPS_BROWSER_MODE != real")
    pytest.importorskip("playwright.async_api")
    pd = pytest.importorskip("pandas")
    from playwright.async_api import async_playwright

    portal = start_mock_portal()
    writer = _LocalDirWriter(tmp_path / "artifacts")
    try:
        steps = build_recorded_steps()
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                # accept_downloads is required for Playwright to expose the file
                # via download.path() / suggested_filename.
                context = await browser.new_context(accept_downloads=True)
                page = await context.new_page()
                result = await replay(
                    page,
                    steps,
                    # No seeded cookies: the recording logs in for real (POST
                    # /login sets the session cookie), proving the auth leg too.
                    dynamic_params={"base_url": portal.base_url},
                    minio_writer=writer,
                )
            finally:
                await browser.close()
    finally:
        portal.stop()

    # ── 1. replay ran every recorded step to success ──────────────────────────
    assert result.status == "success", f"replay failed: {result.error} (step {result.failed_step_seq})"
    assert result.steps_completed == len(steps)

    # ── 2. a download fired with the expected filename ────────────────────────
    assert len(result.downloads) == 1, f"expected exactly one download, got {result.downloads}"
    dl = result.downloads[0]
    assert dl["filename"] == "export.csv", dl
    assert dl["size_bytes"] == len(EXPORT_CSV_BYTES)
    # The writer persisted the file under a resolvable key (the local path here,
    # an artifact id in production).
    assert dl["minio_key"] is not None

    # ── 3. the PERSISTED bytes equal the deterministic export payload ─────────
    saved = Path(dl["minio_key"]).read_bytes()
    assert saved == EXPORT_CSV_BYTES, (saved, EXPORT_CSV_BYTES)

    # ── 4. the bytes parse to the expected DataFrame (sku/price rows) ─────────
    df = pd.read_csv(io.BytesIO(saved))
    assert list(df.columns) == ["sku", "price"]
    assert len(df) == 2
    assert df["sku"].tolist() == ["P001", "P002"]
    assert df["price"].tolist() == [100, 200]
