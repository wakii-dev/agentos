"""Temporal worker entrypoint for the AgentOS runtime."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from datetime import timedelta
from typing import Any

from .activities.table_cells import read_table_cells
from .worker_activities import all_activities

logger = logging.getLogger("agentos.worker")

#: In-flight end-of-run summaries (kept referenced so the executor futures are not
#: garbage-collected before they finish).
_SUMMARY_FUTURES: set[Any] = set()


def _finalize_run_summary(run_id: str) -> None:
    """Thread body of the end-of-run hook. Never raises: the run's status is already
    written, and ``GET /runs/{id}/summary`` recomputes a summary the hook missed."""
    try:
        from .run_summary import finalize

        finalize(run_id)
    except Exception:  # noqa: BLE001 - best-effort hook; the GET route is the backstop
        logger.warning("run summary hook failed (run=%s)", run_id, exc_info=True)


def _with_run_summary(set_run_status: Any) -> Any:
    """The ``set_run_status`` activity + the end-of-run hooks (spec teach-recorded-workflow-e2e
    D-12, R-14; access-request-chat-self-service R-12; hr-07b R-19). Registered under the
    SAME activity name, so the workflow body (``workflow.py``) and its replay history are
    unchanged. Each hook runs on a worker thread AFTER the status write returns, so a slow
    read or send can never delay or fail the run's terminal write: the summary, the chat
    result, and the FChat alert of a failed scheduled run (``run_failure_alert``).
    """
    from temporalio import activity

    from . import run_failure_alert
    from .ai import kb_run_message
    from .run_summary import SUMMARY_STATUSES

    @activity.defn(name="set_run_status")
    async def set_run_status_and_summarize(
        run_id: str, status: str, outputs: dict | None = None, error: str | None = None,
    ) -> dict:
        result = await set_run_status(run_id, status, outputs, error)
        hooks = ([_finalize_run_summary] if status in SUMMARY_STATUSES else []) + (
            [kb_run_message.run_end_hook] if status in kb_run_message.RESULT_STATUSES else []) + (
            [run_failure_alert.run_end_hook] if status in run_failure_alert.FAILED_STATUSES else [])
        for hook in hooks:  # + the run's result back into the chat it came from (R-12)
            future = asyncio.get_running_loop().run_in_executor(None, hook, run_id)
            _SUMMARY_FUTURES.add(future)
            future.add_done_callback(_SUMMARY_FUTURES.discard)
        return result

    return set_run_status_and_summarize


def _install_shutdown_signals() -> asyncio.Event:
    """Return an Event set on SIGTERM / SIGINT (TD-0278).

    THIS is what makes ``graceful_shutdown_timeout`` reachable at all. The
    Deployment runs the worker via ``command: ["python", "-m", ...]``, which
    REPLACES the image's tini ENTRYPOINT — so python is **PID 1**, and the kernel
    does not apply default signal dispositions to PID 1: a SIGTERM with no handler
    installed is simply IGNORED. An HPA scale-down / rollout therefore did nothing
    for ``terminationGracePeriodSeconds`` and then SIGKILLed the pod mid-activity
    (the KB-ingest symptom in the ledger). With a handler, SIGTERM sets this event,
    the workers drain (see ``_serve_until_shutdown``), and in-flight activities get
    their graceful window.

    ``loop.add_signal_handler`` is the asyncio-safe path (POSIX). Windows'
    ProactorEventLoop raises ``NotImplementedError``, so fall back to
    ``signal.signal`` + ``call_soon_threadsafe`` (dev parity only — the worker
    ships on Linux).
    """
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is None:  # pragma: no cover - platform without the signal
            continue
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # pragma: no cover - Windows only
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    return stop


async def _serve_until_shutdown(workers: list[Any], background: list[Any]) -> None:
    """Run every worker until SIGTERM/SIGINT, then drain them gracefully.

    Uses the SDK's recommended ``async with worker`` pattern (Context7:
    ``temporalio/worker/_worker.py`` — ``__aenter__`` runs the poller in a task,
    ``__aexit__`` awaits ``shutdown()``), which on shutdown notifies activities of
    the graceful period, waits ``graceful_shutdown_timeout``, then cancels whatever
    is left. ``background`` holds non-worker coroutines (the resolution dispatcher);
    they are cancelled after the workers have drained.

    Caveat, deliberately accepted: ``shutdown()`` waits for activities to finish,
    and our CPU/LLM-bound activities do their work in ``asyncio.to_thread`` (a
    thread cannot be cancelled), so a drain can take as long as the activity. The
    pod's ``terminationGracePeriodSeconds`` (chart: 330s) is sized above
    ``graceful_shutdown_timeout`` (300s) so the kubelet's SIGKILL is the backstop,
    not the normal path.
    """
    stop = _install_shutdown_signals()
    tasks = [asyncio.create_task(coro) for coro in background]
    try:
        async with contextlib.AsyncExitStack() as stack:
            for worker in workers:
                await stack.enter_async_context(worker)
            await stop.wait()
            logger.info(
                "Shutdown signal received — draining %d Temporal worker(s)", len(workers))
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    logger.info("Temporal worker(s) drained; exiting")


def _start_health_server_thread(client_ref: list) -> None:
    """Serve the liveness/readiness ``/health`` endpoint on :9101 from a DEDICATED
    OS THREAD (not the worker's asyncio loop).

    Root cause this fixes (UC10 Stage-4 live RCA): ``/health`` used to be an aiohttp
    coroutine sharing the SINGLE worker event loop with the Temporal worker and every
    activity coroutine. A real-volume data activity (e.g. a 35MB FAF001 CSV pandas
    parse) is CPU-bound and — even offloaded via ``asyncio.to_thread`` — contends for
    the GIL with, and stalls, that single loop; the slow startup (DB migrations behind
    an advisory lock + the heavy import prewarm) blocks it too. ``/health`` then could
    not answer within the probe timeout → kubelet SIGKILLed the pod (exit 137) → a
    restart loop that also raced the migration advisory lock (exit-1 crashes).

    A dedicated thread with a ``ThreadingHTTPServer`` answers ``/health`` independently
    of the asyncio loop AND of ``all_activities`` running on the main thread:
    pandas/numpy/IO release the GIL in short slices, so the health thread always gets a
    slice to reply within the timeout. Liveness now reflects "the process is alive",
    not "the event loop is momentarily free". Daemon thread → dies with the process.
    """
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - stdlib handler API
            if self.path == "/health":
                ready = bool(client_ref and client_ref[0] is not None)
                body = b"ok" if ready else b"temporal client not connected"
                self.send_response(200 if ready else 503)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args):  # silence per-request access logging noise
            return

    server = ThreadingHTTPServer(("0.0.0.0", 9101), _Handler)
    threading.Thread(
        target=server.serve_forever, name="health-probe", daemon=True).start()
    logger.info("Health probe (dedicated thread) listening on :9101")


async def _connect_temporal_with_retry(
    client_cls: Any,
    host: str,
    namespace: str,
    *,
    attempts: int = 8,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
):
    """Connect the Temporal client with bounded, jittered backoff (P1-C async twin).

    ``Client.connect`` raises ``RuntimeError`` when the Temporal frontend is
    unreachable (the same shared-infra OOM / restart window that hits Postgres also
    hits Temporal). Without this, a Temporal-not-yet-ready window crash-loops the
    worker on boot. Mirrors :func:`store_boot.store_with_retry` (same bounded
    exponential schedule + ``jittered_delay`` formula — repo convention / CLAUDE.md
    §4.1), but ``await``s ``asyncio.sleep`` since the connect is async. After
    ``attempts`` are exhausted the last error propagates (fail-loud, no infinite
    hang).
    """
    from .store_boot import jittered_delay

    delay = base_delay
    for attempt in range(1, attempts + 1):
        try:
            from services.runtime.perf.payload_codec import build_data_converter
            return await client_cls.connect(
                host, namespace=namespace, data_converter=build_data_converter())
        except RuntimeError as exc:
            if attempt == attempts:
                logger.error(
                    "Temporal unreachable after %d attempts — giving up: %s",
                    attempts, exc,
                )
                raise
            jittered = jittered_delay(delay)
            logger.warning(
                "Temporal not ready (attempt %d/%d): %s — retrying in %.2fs",
                attempt, attempts, exc, jittered,
            )
            await asyncio.sleep(jittered)
            delay = min(max_delay, delay * 2)
    raise RuntimeError("unreachable")  # pragma: no cover


def _start_metrics_endpoint() -> None:
    """Expose this worker's Prometheus registry, if an operator configured a port (TD-0128).

    The worker owns most of the session-probe and TLS-policy counters, and until now none of
    them could be scraped: only the API serves ``/metrics``. Disabled unless
    ``AGENTOS_WORKER_METRICS_PORT`` is set — see ``get_worker_metrics_port`` for why the
    default is "expose nothing", and for the security properties of the endpoint when it IS
    enabled (unauthenticated by scrape convention, cluster-internal only, bounded labels).

    Never fatal: a worker that cannot publish metrics must still process workflows.
    """
    from services.api.config import get_worker_metrics_port

    port = get_worker_metrics_port()
    if not port:
        logger.info("worker metrics endpoint disabled (AGENTOS_WORKER_METRICS_PORT unset)")
        return
    try:
        from prometheus_client import start_http_server

        start_http_server(port)
        # Register the KB derive series at boot so it scrapes as 0 before the first
        # derivation (kb-faq-admin-restore R-7). Imported HERE, outside the Temporal
        # workflow sandbox: a module-level import in an activity module is re-imported
        # during workflow validation, where prometheus_client's urllib use is restricted.
        from services.runtime.knowledge import metrics_extra  # noqa: F401
    except ImportError:
        logger.warning("prometheus_client is unavailable — worker metrics not exposed")
    except OSError as exc:
        logger.error("worker metrics endpoint could not bind port %s: %s", port, exc)
    else:
        logger.info(
            "worker metrics endpoint listening on :%s (unauthenticated by scrape "
            "convention — keep it cluster-internal)", port,
        )


async def main() -> None:
    from temporalio.client import Client
    from temporalio.worker import Worker
    from .store import Store
    from .store_boot import store_with_retry
    from .worker_resolution_runtime import (
        configure_worker_resolution, run_resolution_dispatcher,
    )

    _start_metrics_endpoint()

    # ensure activities are registered (side-effect imports)
    from . import activities  # noqa: F401
    from .workflow import (
        RunWorkflow,
        ScheduledRunWorkflow,
        approval_is_terminal,
        create_scheduled_run,
        emit_pre_action_audit,
        finish_approval_step,
        governance_decide,
        load_workflow_def,
        record_approval_step,
        record_governed_approval_step,
        run_skill_spec,
        set_run_status,
    )
    from .resolution_workflow import RESOLUTION_ACTIVITIES, RESOLUTION_WORKFLOWS
    # KB document ingest (kb-policy-chatbot T-6): durable envelope around kb_ingest_document.
    from .kb_ingest_workflow import KB_INGEST_WORKFLOWS
    # KB multisource sync (spec T-15/T-16): stages changes, then a KbIngestWorkflow child each.
    from .kb_sync_workflow import KB_SYNC_WORKFLOWS
    # KB derive-only (kb-harness-wave-3 R-18/T-21): re-runs ONLY derive for a document whose
    # text an OCR approval released (ingest skipped it while in `ocr_review`).
    from .kb_derive_workflow import KB_DERIVE_WORKFLOWS
    # KB lifecycle daily job (spec kb-doc-faq-lifecycle D-8): schedule kb-lifecycle-daily.
    from .kb_lifecycle_daily_workflow import KB_LIFECYCLE_WORKFLOWS
    from .activities.kb_lifecycle import KB_LIFECYCLE_ACTIVITIES, arm_kb_lifecycle_job
    from .vendor_oauth_workflow import VENDOR_OAUTH_WORKFLOWS  # AD-ORCH-1: ext-zone steps
    from .tools.vendor_oauth_worker import VENDOR_OAUTH_ACTIVITIES
    # Digital-worker factory T-5/T-6: ticket-trigger poll workflow + the activities that
    # mint spawned runs (ticket, handoff) exactly once and mark them dispatched.
    from .activities.handoff import start_handoff_run
    from .activities.step_row import record_step_row_activity  # for_each parent row (P1-1)
    from .triggers.spawn import mark_spawns_dispatched
    from .triggers.ticket_poll import poll_ticket_trigger
    from .triggers.workflows import TRIGGER_WORKFLOWS
    # C-portal integration (mcp-enabler R-6): daily owner-credential expiry + reminder.
    from .triggers.daily_jobs import DAILY_JOB_ACTIVITIES, arm_daily_jobs
    # stage-0c-wire: declared pack triggers armed iff published (boot backstop).
    from .triggers.arming import reconcile_all_triggers
    # TD-1963: periodic refresh of agentos_intent_examples_missing (worker /metrics).
    from .intent.coverage_job import COVERAGE_ACTIVITIES, arm_coverage_job
    from .intent.coverage_workflow import COVERAGE_WORKFLOWS
    from .intent.reeval_job import REEVAL_ACTIVITIES, arm_reeval_job  # T-22 bake-off clock
    from .intent.reeval_workflow import REEVAL_WORKFLOWS

    from services.api.config import (
        get_price_crawler_max_concurrent_activities,
        get_price_crawler_queue_enabled,
        get_price_crawler_task_queue,
        get_temporal_host,
        get_temporal_namespace,
        get_worker_fetch_max_concurrent_activities,
        get_worker_fetch_queue_enabled,
        get_worker_fetch_task_queue,
        get_worker_max_concurrent_activities,
        get_worker_max_concurrent_workflow_tasks,
    )
    from services.api.config_flags_extra import get_worker_graceful_shutdown_timeout_s

    from .workflow import _FETCH_ACTIVITIES, _PRICE_CRAWLER_ACTIVITIES

    host = get_temporal_host(default="localhost:7233")
    namespace = get_temporal_namespace()
    logger.info("Connecting Temporal client at %s/%s", host, namespace)
    client = await _connect_temporal_with_retry(Client, host, namespace)

    client_ref: list = [client]
    worker_store = store_with_retry(store_factory=Store)
    resolution_repository = configure_worker_resolution(worker_store)

    # UC10 Stage-4: bring /health up on a DEDICATED THREAD the moment the Temporal
    # client is connected — BEFORE the slow all_activities() (DB migrations behind an
    # advisory lock + heavy-import prewarm) and independent of the worker event loop —
    # so neither a slow startup nor a CPU-bound transform can starve liveness into a
    # SIGKILL (exit-137) restart loop. See _start_health_server_thread for the RCA.
    _start_health_server_thread(client_ref)

    # Hazard-4: explicit concurrency bounds. The SDK default is 100 concurrent
    # activities — a burst could spawn ~100 worker invocations at once (memory /
    # DB-connection pressure). Cap it via Settings (config-driven, env-tunable).
    max_acts = get_worker_max_concurrent_activities()
    max_wf_tasks = get_worker_max_concurrent_workflow_tasks()

    # TD-0278: the SDK default `timedelta()` cancels outstanding activities IMMEDIATELY on
    # shutdown (an HPA scale-down killed a running KB ingest). A graceful window NOTIFIES, waits,
    # then cancels; config-driven, tuned with terminationGracePeriodSeconds (chart default 330s).
    grace = timedelta(seconds=get_worker_graceful_shutdown_timeout_s())

    # Task-queue split (Hazard-4): when enabled, a SECOND worker also serves the
    # long external fetch activities on a dedicated queue (see fetch worker below).
    #
    # IMPORTANT — the default worker keeps registering ALL activities (fetch
    # included), even when the split is on. The split is only "consumer-side" so
    # far: the workflow body still dispatches every step (fetch steps included) to
    # ``agentos-default`` because routing fetch steps to the fetch queue
    # (``execute_activity(..., task_queue=fetch_queue)``) is a determinism-sensitive
    # change deferred as a recorded follow-up (spec §MR-G Pass 7). If the default
    # worker EXCLUDED fetch activities while the body still routed them here, those
    # activities would be UNHANDLED on both queues → every tax/BI/einvoice run would
    # stall until ``start_to_close_timeout`` then fail. So enabling the flag is a
    # true no-op (idle second worker) until the routing follow-up lands, exactly as
    # documented — NOT a half-wired state that breaks fetch runs.
    fetch_split = get_worker_fetch_queue_enabled()
    fetch_queue = get_worker_fetch_task_queue()

    worker = Worker(
        client,
        task_queue="agentos-default",
        workflows=[RunWorkflow, ScheduledRunWorkflow, *RESOLUTION_WORKFLOWS,
                   *KB_INGEST_WORKFLOWS, *KB_SYNC_WORKFLOWS,
                   *KB_DERIVE_WORKFLOWS, *TRIGGER_WORKFLOWS, *COVERAGE_WORKFLOWS,
                   *REEVAL_WORKFLOWS, *KB_LIFECYCLE_WORKFLOWS, *VENDOR_OAUTH_WORKFLOWS],
        activities=all_activities(store=worker_store) + [
            load_workflow_def,
            record_approval_step,
            record_governed_approval_step,
            approval_is_terminal,
            _with_run_summary(set_run_status),
            finish_approval_step,
            run_skill_spec, read_table_cells,
            create_scheduled_run,
            governance_decide,
            emit_pre_action_audit,
            poll_ticket_trigger,
            mark_spawns_dispatched,
            start_handoff_run, record_step_row_activity,
            *DAILY_JOB_ACTIVITIES,
            *COVERAGE_ACTIVITIES,
            *REEVAL_ACTIVITIES,
            *RESOLUTION_ACTIVITIES, *KB_LIFECYCLE_ACTIVITIES, *VENDOR_OAUTH_ACTIVITIES,
        ],
        max_concurrent_activities=max_acts,
        max_concurrent_workflow_tasks=max_wf_tasks,
        graceful_shutdown_timeout=grace,
    )
    logger.info(
        "Worker started on task_queue=agentos-default "
        "(max_concurrent_activities=%d, max_concurrent_workflow_tasks=%d, "
        "fetch_split=%s, graceful_shutdown=%ss)",
        max_acts, max_wf_tasks, fetch_split, int(grace.total_seconds()),
    )

    # Arm the daily platform jobs (idempotent create-or-update of a deterministic id;
    # the per-day claim in ``scheduled_job_days`` makes a double firing a no-op).
    try:
        logger.info("daily job schedules armed: %s", await arm_daily_jobs(client))
    except Exception as exc:  # noqa: BLE001 - a Temporal blip must not stop the worker;
        # logged at ERROR so the missing schedule is visible (re-armed on next boot).
        logger.error("arming daily job schedules failed: %s", exc)
    try:
        logger.info("intent coverage schedule armed: %s", await arm_coverage_job(client))
    except Exception as exc:  # noqa: BLE001 - same rule as the daily jobs above
        logger.error("arming the intent coverage schedule failed: %s", exc)
    try:
        logger.info("intent bake-off re-eval schedule armed: %s", await arm_reeval_job(client))
    except Exception as exc:  # noqa: BLE001 - same rule as the daily jobs above
        logger.error("arming the intent bake-off re-eval schedule failed: %s", exc)
    try:  # cron + time zone are DATA (kb_lifecycle_setting), re-read on every boot
        logger.info("kb lifecycle schedule armed: %s", await arm_kb_lifecycle_job(client))
    except Exception as exc:  # noqa: BLE001 - same rule as the daily jobs above
        logger.error("arming the kb lifecycle schedule failed: %s", exc)
    try:  # a publish with Temporal unreachable is armed here (degrade-to-resolvable)
        logger.info("pack triggers reconciled: %d workflow(s)",
                    len(await reconcile_all_triggers(client, worker_store)))
    except Exception as exc:  # noqa: BLE001 - same rule as the daily jobs above
        logger.error("reconciling pack triggers failed: %s", exc)

    # The /health server runs in its own daemon thread (started above), so the
    # asyncio runners are just the Temporal worker(s) + the resolution dispatcher.
    workers = [worker]
    background = [run_resolution_dispatcher(resolution_repository, client)]

    if fetch_split:
        # Hazard-4 task-queue isolation: a SECOND worker that consumes ONLY the
        # long (up-to-2h) external fetch activities on a dedicated queue, so a slow
        # portal fetch can never starve the 30s control-plane activities on the
        # default queue. NOTE (recorded follow-up, spec §MR-G): this stands up the
        # consumer; the activate/workflow side must still ROUTE fetch steps to
        # ``fetch_queue`` (an ``execute_activity(..., task_queue=fetch_queue)`` in
        # the workflow body — a determinism-sensitive change) for the split to take
        # effect end-to-end. Until that lands, NO work is dispatched to this queue
        # (the body routes everything to ``agentos-default``, which still serves
        # fetch activities) — so this second worker idles harmlessly and fetch runs
        # are unaffected.
        fetch_max_acts = get_worker_fetch_max_concurrent_activities()
        fetch_worker = Worker(
            client,
            task_queue=fetch_queue,
            activities=all_activities(
                name_filter=lambda n: n in _FETCH_ACTIVITIES, store=worker_store),
            max_concurrent_activities=fetch_max_acts,
            graceful_shutdown_timeout=grace,
        )
        logger.info(
            "Fetch worker started on task_queue=%s (max_concurrent_activities=%d)",
            fetch_queue, fetch_max_acts,
        )
        workers.append(fetch_worker)

    # W5 T-5.1 price-intelligence task-queue isolation: a dedicated worker that
    # serves ONLY ``fetch_competitor_prices`` on its own queue
    # (``agentos-price-crawler``), so a slow / rate-limited competitor crawl can
    # never starve the finance fetch queue or the control-plane queue. The default
    # worker keeps registering the activity too (so a run routed to the default
    # queue is still served) — this stands up the isolated consumer. SAME no-op
    # caveat as the fetch split until the body routes price steps here.
    price_split = get_price_crawler_queue_enabled()
    if price_split:
        price_queue = get_price_crawler_task_queue()
        price_max_acts = get_price_crawler_max_concurrent_activities()
        price_worker = Worker(
            client,
            task_queue=price_queue,
            activities=all_activities(
                name_filter=lambda n: n in _PRICE_CRAWLER_ACTIVITIES,
                store=worker_store),
            max_concurrent_activities=price_max_acts,
            graceful_shutdown_timeout=grace,
        )
        logger.info(
            "Price-crawler worker started on task_queue=%s "
            "(max_concurrent_activities=%d)",
            price_queue, price_max_acts,
        )
        workers.append(price_worker)

    await _serve_until_shutdown(workers, background)


if __name__ == "__main__":
    from services.infra.log_center import configure_logging

    configure_logging("worker")  # stdout + Log Center when enabled (#1865)
    asyncio.run(main())
