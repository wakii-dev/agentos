"""Remote Browser worker.

Queue-driven Playwright worker that consumes ``browser.fetch`` jobs using
SessionVault-managed cookies/state.

Mode selection is controlled by ``AGENTOS_BROWSER_MODE``:

* ``mock`` (default in CI/tests): builds a deterministic stub
  :class:`EvidenceBundle` without launching a browser. Keeps the
  existing guardrail tests deterministic.
* ``real``: launches headless Chromium via Playwright, navigates to
  ``job.url`` after seeding cookies from the SessionVault payload,
  runs the ``extract`` selectors, captures screenshot/DOM/network log
  and uploads each artifact to MinIO. Returns the artifact ids in the
  evidence bundle.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

from .browser_worker_artifacts import RecordingReplayError, _MinIOArtifactWriter

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat()


@dataclass
class FetchJob:
    job_id: str
    url: str
    auth_key: str
    extract: dict
    actor: str | None = None
    roles: list[str] = field(default_factory=list)
    task_id: str | None = None
    run_id: str | None = None
    tenant_id: str | None = None
    access_method: str | None = None  # 'browser_recording' | 'manual_steps'
    recording_id: str | None = None
    dynamic_params: dict | None = None
    worker_id: str | None = None  # required for recording-replay session read (R-03)
    on_behalf_of: str | None = None  # BYOT O-5: the person this run acts for


@dataclass
class EvidenceBundle:
    """Structured evidence captured by a browser fetch.

    Artifact ids resolve via the ``/artifacts/{id}/download`` endpoint
    (which proxies to MinIO when ``AGENTOS_S3_ENDPOINT`` is configured).
    For mock-mode runs the artifact ids are ``None`` but the inline
    snapshots are still populated for tests.
    """

    correlation_id: str
    timestamp: str
    screenshot_artifact_id: int | None = None
    dom_artifact_id: int | None = None
    network_log_artifact_id: int | None = None
    # Inline payloads (used by mock-mode tests; cleared in real mode where
    # the upload already happened).
    screenshot: str | None = None
    dom_snapshot: str | None = None
    network_log: list[dict] = field(default_factory=list)
    action_log: list[dict] = field(default_factory=list)
    # Files downloaded during the fetch, surfaced so a downstream step can
    # resolve each via GET /artifacts/{artifact_id}/download.
    downloads: list[dict] = field(default_factory=list)
    screenshots: list[dict] = field(default_factory=list)  # replay screenshot steps (R-2)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BrowserWorker:
    """In-process worker invoked directly by :class:`FetchWorker`.

    The ``store`` is optional; when provided, real-mode evidence is uploaded
    to MinIO and registered as run artifacts so ``GET /runs/{id}`` resolves
    the artifact ids.

    Cross-process correlation: propagates correlation_id via WebSocket header
    on connection, attaches to all log/span emissions. On finish, POSTs to
    /api/internal/worker-invocations/{invocation_id}/finish.
    """

    def __init__(self, vault, store=None, correlation_id: str | None = None) -> None:
        self.vault = vault
        self.store = store
        self.queue: asyncio.Queue[FetchJob] = asyncio.Queue()
        from services.api.config import (
            get_api_base,
            get_browser_mode,
            get_browser_worker_token,
        )
        self.mode = get_browser_mode()
        self.correlation_id = correlation_id
        self._internal_token = get_browser_worker_token()
        self._api_base = get_api_base()

    async def submit(self, job: FetchJob) -> None:
        await self.queue.put(job)

    async def run_forever(self) -> None:  # pragma: no cover - integration
        while True:
            job = await self.queue.get()
            try:
                await self._handle(job)
            except Exception as exc:
                logger.exception("BrowserWorker job %s failed: %s", job.job_id, exc)

    async def _handle(self, job: FetchJob) -> dict[str, Any]:
        correlation_id = job.task_id or job.job_id

        # Recording-based replay path (R-03 cutover): a taught worker reads its
        # bound login session through the authenticated API endpoint (service
        # principal), NOT the vault directly. The worker↔session binding is the
        # authority. (Real-mode tax-reconciliation still reads the vault
        # directly — that cutover is tracked separately.)
        if job.access_method == "browser_recording" and job.recording_id:
            if self.store is None:
                return {"job_id": job.job_id, "ok": False, "error": "recording mode requires store"}
            if not job.worker_id:
                return {"job_id": job.job_id, "ok": False, "error": "recording replay requires worker_id", "mode": "recording"}
            from .runtime_session_client import fetch_session, RuntimeSessionError
            import httpx
            try:
                # Stage 3I: job.tenant_id is the run's chain — selects the per-chain
                # runtime credential for the tenant-scoped read. job.on_behalf_of
                # (BYOT O-5) is the person the run acts for; the API refuses a session
                # owned by anyone else. Run the BLOCKING httpx.post off the event loop
                # (on the loop it starves it → ConnectTimeout under memory pressure).
                payload = await asyncio.to_thread(
                    fetch_session, job.auth_key, job.worker_id, job.tenant_id,
                    job.on_behalf_of)
                # Prefer the endpoint's normalized {cookies,origins}; else the raw payload.
                session_payload = payload.get("storage_state") or payload.get("session") or {}
            except RuntimeSessionError as exc:
                # Missing/expired/forbidden, or (BYOT O-5) owned by somebody other than
                # the person this run acts for — ONE shared mapper carries the hint.
                from .session_runner_gate import session_unavailable_result
                return session_unavailable_result(job.job_id, exc)
            except (httpx.HTTPError, OSError, RuntimeError, ValueError) as exc:
                # Network/Keycloak/config failure (httpx/socket, missing secret → RuntimeError,
                # bad body → ValueError) → clean job error, not an opaque 500. TD-0513:
                # programming errors (TypeError/AttributeError/KeyError) propagate.
                logger.exception("runtime session fetch errored (%s): %s", job.job_id, exc)
                return {"job_id": job.job_id, "ok": False, "mode": "recording",
                        "error": "session fetch failed", "code": "SESSION_FETCH_ERROR"}
            try:
                evidence = await self._fetch_via_recording(job, session_payload, correlation_id)
            except RecordingReplayError as exc:
                # Fail-loud (TD-0162): the replay reported status=='failed'. Return a
                # classified failure (NOT a success-looking bundle) carrying the reason
                # + failing step so the caller / run gate sees the real outcome.
                logger.warning("recording replay failed loud (%s): %s", job.job_id, exc.reason)
                return {"job_id": job.job_id, "ok": False, "mode": "recording",
                        "code": "REPLAY_FAILED", "error": exc.reason,
                        "failed_step_seq": exc.failed_step_seq}
            except Exception as exc:
                logger.exception("recording replay failed (%s): %s", job.job_id, exc)
                return {"job_id": job.job_id, "ok": False, "error": str(exc), "mode": "recording"}
            return {"job_id": job.job_id, "ok": True, "mode": "recording", "evidence": evidence.to_dict()}

        # Real / mock modes read the vault directly (RBAC + audit enforced there).
        session_state = self.vault.get(
            job.auth_key,
            actor=job.actor,
            roles=job.roles,
            task_id=job.task_id or job.job_id,
            action="fetch_invoice",
            tenant_id=job.tenant_id,
        )
        if session_state is None:
            return {"job_id": job.job_id, "ok": False, "error": "session not found"}

        if self.mode == "real":
            try:
                evidence = await self._fetch_real(job, session_state, correlation_id)
            except Exception as exc:
                logger.exception("real-mode fetch failed (%s): %s", job.job_id, exc)
                return {"job_id": job.job_id, "ok": False, "error": str(exc),
                        "mode": "real"}
            return {"job_id": job.job_id, "ok": True, "mode": "real",
                    "evidence": evidence.to_dict()}

        # Mock mode — deterministic stub used by guardrail tests.
        evidence = EvidenceBundle(
            correlation_id=correlation_id,
            timestamp=_now_iso(),
            dom_snapshot=f"<html><body data-url=\"{job.url}\"></body></html>",
            network_log=[{"method": "GET", "url": job.url, "status": 200}],
            action_log=[{"action": "fetch", "extract": job.extract}],
        )
        return {"job_id": job.job_id, "ok": True, "mode": "mock",
                "evidence": evidence.to_dict()}

    async def _post_progress(self, invocation_id: str, progress: dict) -> None:
        """POST progress event to API internal endpoint."""
        if not self._internal_token or not invocation_id:
            return
        try:
            import urllib.request
            import urllib.error

            url = f"{self._api_base}/api/internal/worker-invocations/{invocation_id}/progress"
            data = json.dumps(progress).encode()
            req = urllib.request.Request(
                url, data=data, method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._internal_token}",
                    "X-Correlation-Id": self.correlation_id or "",
                },
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception as exc:
            logger.warning("progress callback failed: %s", exc)

    async def _post_finish(
        self, invocation_id: str, output: dict, evidence_refs: list[str] | None = None
    ) -> None:
        """POST finish event to API internal endpoint."""
        if not self._internal_token or not invocation_id:
            return
        try:
            import urllib.request

            url = f"{self._api_base}/api/internal/worker-invocations/{invocation_id}/finish"
            data = json.dumps({
                "output": output,
                "evidence_refs": evidence_refs or [],
                "correlation_id": self.correlation_id or "",
            }).encode()
            req = urllib.request.Request(
                url, data=data, method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._internal_token}",
                    "X-Correlation-Id": self.correlation_id or "",
                },
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception as exc:
            logger.warning("finish callback failed: %s", exc)

    async def _fetch_via_recording(
        self,
        job: FetchJob,
        session_payload: dict,
        correlation_id: str,
    ) -> EvidenceBundle:
        """Replay a browser recording to fetch evidence.

        ``session_payload`` is the decrypted session dict from the runtime
        session endpoint (R-03), containing at least ``cookies``.
        """
        from playwright.async_api import async_playwright
        from .replay_engine import replay
        from .session_state import extract_storage_state, has_state

        payload = session_payload if isinstance(session_payload, dict) else {}
        # FULL storage_state (cookies + localStorage/origins). An OIDC SPA portal keeps
        # its auth token in localStorage, so a cookies-only context never authenticates
        # the replay (it lands on the login page → first post-login selector fails).
        storage_state = extract_storage_state(payload)

        # R-11: run's tenant AND login identity = recording owner (job.worker_id, grant_for):
        # no caller (incl. a direct fetch_via_recording step) replays it on another's login.
        with self.store._conn() as c:
            row = self.store._fetchone(
                c, "SELECT recorded_steps, session_phase_end FROM skill_recordings WHERE id=%s AND tenant_id=%s AND skill_id=%s",
                (job.recording_id, job.tenant_id, job.worker_id))
        if not row or not job.tenant_id:
            raise RuntimeError(f"Recording {job.recording_id} not found for the run's tenant")
        rowd = dict(row)
        steps = rowd.get("recorded_steps")
        if isinstance(steps, str):
            steps = json.loads(steps)
        # Skip the recorded login phase (incl. the single-use OIDC callback) so the
        # replay starts already authenticated on the app via the injected storage_state.
        session_phase_end = int(rowd.get("session_phase_end") or 0)

        writer = _MinIOArtifactWriter(store=self.store, run_id=job.run_id, tenant_id=job.tenant_id)

        async with async_playwright() as p:
            # Run-path replay on the browser pool when isolation is ON (spec
            # browser-record-multiuser-isolation, T-7) — replay Chromium runs on the
            # pool instead of crammed into the Temporal worker pod (N concurrent runs
            # no longer fight for one pod's memory). Stays ACTIVITY-side (this is
            # inside run_skill_spec), so Temporal determinism is untouched (R-10).
            # Fail-safe: a pool-connect failure falls back to an in-process launch.
            from .browser_pool_client import acquire_browser
            browser, _pooled = await acquire_browser(p)
            try:
                ctx_kwargs = {"viewport": {"width": 1280, "height": 720}}
                if has_state(storage_state):
                    ctx_kwargs["storage_state"] = storage_state
                from services.runtime.browser_context_opts import apply_tls_opts
                context = await browser.new_context(**apply_tls_opts(ctx_kwargs))
                page = await context.new_page()
                result = await replay(
                    page, steps,
                    session_cookies=None,
                    session_phase_end=session_phase_end,
                    dynamic_params=job.dynamic_params or {},
                    minio_writer=writer,
                    invocation_id=correlation_id,
                    # Package 2B: key the worker's typed session verdict (a mid-replay
                    # login bounce) to the session it actually replayed as.
                    session_key=job.auth_key,
                )
                screenshot = await page.screenshot(full_page=True)
            finally:
                await browser.close()

        # TD-0162: fail LOUD on a failed replay — do NOT dress a failed run up as a
        # success bundle. Surface the classified reason (replay status / selector
        # string; NO secrets) + failing step so the _handle boundary maps it to
        # ok:False / code:REPLAY_FAILED instead of returning success-looking evidence.
        if result.status == "failed":
            reason = result.error or f"replay failed at step {result.failed_step_seq}"
            raise RecordingReplayError(reason, failed_step_seq=result.failed_step_seq)

        screenshot_id = writer.upload(name=f"recording_screenshot_{correlation_id}", body=screenshot, content_type="image/png")
        # Surface downloaded files (GET /artifacts/{artifact_id}/download; result.downloads
        # keeps the artifact id under "minio_key") — skip a failed upload (None is dead
        # evidence, already logged by the writer) — and the screenshot steps' PNG refs
        # ({name, filename, ref, size_bytes, sha256}; failure shots carry no ref).
        downloads = [
            {"filename": d["filename"], "artifact_id": d["minio_key"], "size_bytes": d.get("size_bytes", 0)}
            for d in result.downloads
            if d.get("minio_key") is not None
        ]
        return EvidenceBundle(
            correlation_id=correlation_id,
            timestamp=_now_iso(),
            screenshot_artifact_id=screenshot_id,
            action_log=[{"action": "replay", "status": result.status, "steps_completed": result.steps_completed}],
            downloads=downloads,
            screenshots=[s for s in getattr(result, "screenshots", None) or [] if s.get("ref")],
        )

    async def _fetch_real(
        self,
        job: FetchJob,
        session_state: bytes,
        correlation_id: str,
    ) -> EvidenceBundle:  # pragma: no cover - exercised via kubectl smoke
        from playwright.async_api import async_playwright  # type: ignore

        network: list[dict] = []
        action_log: list[dict] = [{"action": "navigate", "url": job.url, "at": _now_iso()}]

        try:
            payload = json.loads(session_state.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        cookies = payload.get("cookies") or []

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                from services.runtime.browser_context_opts import apply_tls_opts
                context = await browser.new_context(**apply_tls_opts())
                if cookies:
                    try:
                        await context.add_cookies(cookies)
                    except Exception as exc:
                        logger.warning("add_cookies failed: %s", exc)
                page = await context.new_page()
                page.on("response", lambda resp: network.append({
                    "method": resp.request.method,
                    "url": resp.url,
                    "status": resp.status,
                }))
                resp = await page.goto(job.url, wait_until="domcontentloaded", timeout=30000)
                if resp is not None:
                    action_log.append({"action": "load", "status": resp.status})

                extracted: dict[str, Any] = {}
                for name, selector in (job.extract or {}).items():
                    try:
                        if isinstance(selector, str) and selector.startswith("text="):
                            extracted[name] = await page.locator(selector).first.inner_text(timeout=2000)
                        elif isinstance(selector, str):
                            extracted[name] = await page.locator(selector).first.inner_text(timeout=2000)
                    except Exception as exc:
                        extracted[name] = f"<extract failed: {exc}>"
                action_log.append({"action": "extract", "result": extracted})

                screenshot = await page.screenshot(full_page=True)
                dom = await page.content()
            finally:
                await browser.close()

        writer = _MinIOArtifactWriter(store=self.store, run_id=job.run_id, tenant_id=job.tenant_id)
        screenshot_id = writer.upload(
            name=f"browser_screenshot_{correlation_id}",
            body=screenshot,
            content_type="image/png",
        )
        dom_id = writer.upload(
            name=f"browser_dom_{correlation_id}",
            body=dom.encode("utf-8"),
            content_type="text/html",
        )
        netlog_id = writer.upload(
            name=f"browser_network_{correlation_id}",
            body=json.dumps(network).encode("utf-8"),
            content_type="application/json",
        )

        return EvidenceBundle(
            correlation_id=correlation_id,
            timestamp=_now_iso(),
            screenshot_artifact_id=screenshot_id,
            dom_artifact_id=dom_id,
            network_log_artifact_id=netlog_id,
            screenshot=None if screenshot_id else "<uploaded inline omitted>",
            dom_snapshot=None if dom_id else dom[:512],
            network_log=network if netlog_id is None else [],
            action_log=action_log,
        )


    # ── 02L-C: Login session harness ──────────────────────────────────────────

    async def start_login_session(self, url: str, session_name: str) -> dict[str, Any]:
        """Launch browser for user-assisted login (real) or return stub (mock)."""
        if self.mode != "real":
            return {"session_name": session_name, "mode": "mock",
                    "cookies": [], "localStorage": {}}

        from playwright.async_api import async_playwright  # type: ignore

        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=False)
                from services.runtime.browser_context_opts import apply_tls_opts
                context = await browser.new_context(**apply_tls_opts())
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded")
                # Wait for user to complete login — pause until manually resumed
                await page.pause()
                state = await self.capture_session_state(context)
                await browser.close()
        except Exception as exc:
            logger.error("start_login_session failed: %s", exc)
            raise RuntimeError(f"Browser login session failed: {exc}") from exc
        return {"session_name": session_name, "mode": "real", **json.loads(state)}

    async def capture_session_state(self, context: Any) -> bytes:
        """Extract cookies + localStorage from browser context as JSON bytes."""
        cookies = await context.cookies()
        # localStorage extraction via page evaluation
        local_storage: dict[str, Any] = {}
        for page in context.pages:
            try:
                ls = await page.evaluate("() => Object.assign({}, localStorage)")
                local_storage.update(ls)
            except Exception:
                pass
        payload = {"cookies": cookies, "localStorage": local_storage}
        return json.dumps(payload).encode("utf-8")


# --- Container entrypoint: browser-server POOL launcher --------------------------
# This module is invoked as the browser-worker pod's entrypoint. Historically it ran
# the in-process asyncio-queue consumer (`BrowserWorker.run_forever()` below) — but
# that consumer was RETIRED: no Service, no port, no remote caller could feed it. The
# live architecture is the Playwright `run-server` POOL the API ``chromium.connect()``s
# to per session (spec browser-record-multiuser-isolation, T-3 / browser_pool_client).
#
# Why this is a thin tini+exec launcher (NOT just an image CMD): on company CI the
# shared oneclick Helm overlay deploys this pod with
#   command: ["/bin/sh","-c","python -m services.runtime.browser_worker"]
# A `command:` REPLACES the image ENTRYPOINT (`/usr/bin/tini --`), DROPPING the zombie
# reaper. `run-server` does not wait() the chromium children it spawns, so without an
# init they accumulate as `[chrome-headless] <defunct>` and degrade launches (lag). We
# cannot change that shared overlay from our repo — so we re-introduce tini HERE,
# explicitly, and exec the official server. `tini -s` (subreaper) reaps descendants
# even when tini is not literally PID1 (the `sh -c` wrapper may keep PID1).
# See docs/specs/browser-worker-deploy-codeside-fix.html.

# Fail-safe literals — must match infra/helm/agentos-worker values.yaml
# (browserWorker.serverPort / maxClients). Used only if the settings import below
# fails, so the pool still serves on a config hiccup at boot.
_DEFAULT_POOL_PORT = 9333
_DEFAULT_POOL_MAX_CLIENTS = 16


def _pool_run_server_argv() -> list[str]:
    """Build the ``playwright run-server`` argv from settings (fail-safe to literals)."""
    port = _DEFAULT_POOL_PORT
    max_clients = _DEFAULT_POOL_MAX_CLIENTS
    try:  # config import is heavy + env-dependent; never let it block the launch
        from services.api.config import settings

        port = int(getattr(settings, "browser_pool_server_port", port) or port)
        max_clients = int(
            getattr(settings, "browser_pool_max_clients", max_clients) or max_clients
        )
    except Exception:  # noqa: BLE001 - boot-time robustness, defaults are valid
        logger.warning("pool launcher: settings import failed, using default port/clients")
    return [
        "playwright",
        "run-server",
        "--host",
        "0.0.0.0",
        "--port",
        str(port),
        "--max-clients",
        str(max_clients),
    ]


def _exec_browser_server() -> None:  # pragma: no cover - container entrypoint
    """Replace this process with ``tini -s -- playwright run-server`` (browser pool)."""
    import shutil
    import sys

    # Configure a stdout handler so the exec breadcrumb below actually surfaces in
    # `kubectl logs` — without it the module logger has no handler and the INFO line
    # is dropped, leaving DevOps no in-log confirmation that tini wraps run-server.
    # basicConfig is a no-op if logging was already configured. Then flush BEFORE
    # execvp (which replaces the process and discards any buffered output).
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)

    argv = _pool_run_server_argv()
    tini = shutil.which("tini") or "/usr/bin/tini"
    if os.path.exists(tini):
        logger.info("browser-worker entrypoint: exec %s -s -- %s", tini, " ".join(argv))
        sys.stdout.flush()
        sys.stderr.flush()
        os.execvp(tini, [tini, "-s", "--", *argv])
    else:
        # tini absent (should not happen in the fixed image) — still serve; reaping
        # degrades gracefully (k8s restarts the pod on OOM, run-server is restartable).
        logger.warning("browser-worker entrypoint: tini not found, exec run-server directly")
        sys.stdout.flush()
        sys.stderr.flush()
        os.execvp(argv[0], argv)


async def main() -> None:  # pragma: no cover - retired in-process consumer
    """RETIRED queue-consumer entrypoint. Kept only for reference / back-compat; the
    pod entrypoint is now :func:`_exec_browser_server`. No Service ever fed this."""
    from pathlib import Path
    from .session_vault import SessionVault

    vault = SessionVault(Path("/var/lib/agentos/session-vault"))
    await BrowserWorker(vault).run_forever()


if __name__ == "__main__":  # pragma: no cover
    _exec_browser_server()
