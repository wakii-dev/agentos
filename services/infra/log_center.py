"""Ship api / worker logs to the company Log Center (Elasticsearch) — spec
``agentos-log-center-shipping`` (#1865, option A).

Harness component (rules G0): **Observability**. The ONE logging setup for both
services (:func:`configure_logging`) keeps today's stdout format and — only when
``AGENTOS_LOG_CENTER_ENABLED=true`` — attaches :class:`LogCenterHandler`, which works
like an ICT Serilog Elasticsearch sink:

* ``emit()`` never waits on the network: it captures a small dict and ``put_nowait``\\ s
  it on a BOUNDED queue; a full queue drops the record and counts it.
* a daemon thread batches (size / interval), redacts, renders ECS-shaped documents and
  posts them to ``<url>/_bulk`` with op ``create`` (``logs-*`` may be a data stream),
  with a timeout and exponential backoff + jitter; a batch it cannot deliver is dropped
  and counted — the app never blocks or crashes on the Log Center.
* enabled but misconfigured ⇒ ONE ERROR line, ``agentos_log_center_state{state=
  "misconfigured"}`` = 1 and shipping stays OFF (degrade-to-resolvable, no crashloop).

No-leak (rules G5/G6): every message goes through the credential masker
(``tools/secret_patterns`` — the commit gate's pattern set) and the platform Redactor's
regex layer (contact / identifier data) before it leaves the pod; an exception ships
its TYPE only (``log_redaction.redacted_cause`` rule, TD-0149), never a traceback; the
``Authorization`` value is only ever a request header, never logged.
"""
from __future__ import annotations

import json
import logging
import queue
import random
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from .metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY, LOG_CENTER_RECORDS, LOG_CENTER_STATE

_LOG = logging.getLogger("agentos.log_center")

#: The stdout format both services used before this module (unchanged).
LOG_FORMAT = "%(asctime)s | %(name)s | %(levelname)s | %(message)s"

QUEUE_MAX = 10_000            # records buffered before new ones are dropped (counted)
HTTP_TIMEOUT_S = 5.0          # per bulk request
MAX_ATTEMPTS = 3              # per batch (429 / 5xx / network error are retried)
BACKOFF_BASE_S = 0.5          # 0.5 s × 2^n + jitter
MESSAGE_MAX_CHARS = 8192      # a longer message is cut (never ship a whole payload)
WARN_EVERY_S = 60.0           # the shipper's own failure warning, at most once a minute

_MASK = "[REDACTED]"
_WITHHELD = "[message withheld: redaction failed]"
_DATE_TOKENS = ("{0:yyyy.MM.dd}", "{yyyy.MM.dd}")
_SKIP_LOGGERS = ("httpx", "httpcore", "agentos.log_center")
_STATES = ("disabled", "misconfigured", "active")
_ID_MAX = 128

#: ``(url, body, headers) -> (status_code, response_body)``; raises on a network error.
Transport = Callable[[str, bytes, dict[str, str]], tuple[int, bytes]]


def _set_state(state: str) -> None:
    for name in _STATES:
        LOG_CENTER_STATE.labels(state=name).set(1 if name == state else 0)


def index_for(pattern: str, when: datetime) -> str:
    """``pattern`` with its date token (``{yyyy.MM.dd}`` / Serilog ``{0:yyyy.MM.dd}``)
    replaced by ``when``'s UTC date."""
    day = when.astimezone(UTC).strftime("%Y.%m.%d")
    for token in _DATE_TOKENS:
        pattern = pattern.replace(token, day)
    return pattern


# ── Redaction (reuses the platform's two maskers; imported lazily — no import cycle) ──

_redactor: Any = None
_policy: Any = None


def scrub(text: str) -> str:
    """``text`` with credential-shaped spans and contact / identifier data masked.

    Fail-CLOSED: if the redactor raises, the message is withheld, never shipped raw."""
    global _redactor, _policy
    try:
        from ..runtime.tools.secret_patterns import mask_secret_patterns

        if _redactor is None:
            from ..runtime.ai.redactor import RedactionPolicy, Redactor

            _policy = RedactionPolicy(domain="platform", feature="log_center.shipping",
                                      mask_identity=True, mask_names=False,
                                      use_presidio_ner=False)
            _redactor = Redactor()
        masked, _token_map = _redactor.redact(mask_secret_patterns(text, _MASK), _policy)
        return str(masked)
    except Exception:  # noqa: BLE001 - fail-closed: an unredacted line never leaves the pod
        return _WITHHELD


def _bounded_id(value: Any) -> str | None:
    if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value):
        return str(value)[:_ID_MAX]
    return None


def _current_trace() -> tuple[str | None, str | None]:
    """The calling thread's OTel trace / span id (hex), when a valid span is active."""
    try:
        from opentelemetry import trace
    except ImportError:  # pragma: no cover - opentelemetry-api is a runtime dep
        return None, None
    ctx = trace.get_current_span().get_span_context()
    if not ctx.is_valid:
        return None, None
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")


def capture(record: logging.LogRecord) -> dict[str, Any]:
    """The fields of ``record`` to ship, taken on the LOGGING thread (cheap: no redaction,
    no I/O). The message is bounded here so the queue's memory is bounded too."""
    try:
        message = record.getMessage()
    except Exception:  # noqa: BLE001 - a bad %-format must not break the app's logging
        message = str(record.msg)
    trace_id, span_id = _current_trace()
    exc_type = record.exc_info[0] if record.exc_info else None
    return {
        "created": record.created,
        "level": record.levelname,
        "logger": record.name,
        "message": message[:MESSAGE_MAX_CHARS],
        "trace_id": trace_id,
        "span_id": span_id,
        "run_id": _bounded_id(getattr(record, "run_id", None)),
        "tenant_id": _bounded_id(getattr(record, "tenant_id", None)),
        "error_type": exc_type.__name__ if exc_type else None,
    }


def to_ecs(item: dict[str, Any], *, service: str, environment: str, host: str) -> dict:
    """One ECS-shaped document (redacted) for a captured record."""
    when = datetime.fromtimestamp(item["created"], tz=UTC)
    doc: dict[str, Any] = {
        "@timestamp": when.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "log": {"level": item["level"], "logger": item["logger"]},
        "message": scrub(item["message"]),
        "service": {"name": service, "environment": environment},
        "host": {"name": host},
    }
    if item.get("trace_id"):
        doc["trace"] = {"id": item["trace_id"]}
        doc["span"] = {"id": item["span_id"]}
    if item.get("error_type"):
        doc["error"] = {"type": item["error_type"]}
    for key in ("run_id", "tenant_id"):
        if item.get(key):
            doc[key] = item[key]
    return doc


def httpx_transport(timeout_s: float = HTTP_TIMEOUT_S) -> Transport:
    """The default transport: one pooled ``httpx.Client`` (timeout, no redirects) with the
    shared external-call metrics (G5)."""
    import httpx

    client = httpx.Client(timeout=timeout_s, follow_redirects=False)

    def send(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        started, status = time.monotonic(), "error"
        try:
            resp = client.post(url, content=body, headers=headers)
            status = "ok" if resp.status_code < 300 else "error"
            return resp.status_code, resp.content
        finally:
            EXTERNAL_CALLS.labels(service="log_center", operation="bulk", status=status).inc()
            EXTERNAL_LATENCY.labels(service="log_center", operation="bulk").observe(
                time.monotonic() - started)

    return send


def _item_error(result: dict) -> str:
    """Status, type and reason of a rejected bulk item, capped; a value preview is cut off."""
    error = result.get("error")
    if not isinstance(error, dict):
        return "status %s" % result.get("status")
    reason = str(error.get("reason")).split("Preview of field's value", 1)[0].strip()
    return ("status %s %s: %s" % (result.get("status"), error.get("type"), reason))[:300]


class _ShipperThreadFilter(logging.Filter):
    """Drops records the shipper thread itself causes (httpx request lines) so shipping
    neither feeds back into the queue nor floods stdout every flush."""

    def __init__(self, handler: LogCenterHandler) -> None:
        super().__init__()
        self._handler = handler

    def filter(self, record: logging.LogRecord) -> bool:
        return record.thread != self._handler.shipper_ident


class LogCenterHandler(logging.Handler):
    """Bounded-queue handler + one background shipper thread (see the module docstring)."""

    def __init__(self, *, service: str, url: str, index: str, auth: str,
                 batch_size: int, flush_seconds: float, environment: str = "",
                 transport: Transport | None = None, queue_max: int = QUEUE_MAX,
                 backoff_base_s: float = BACKOFF_BASE_S) -> None:
        super().__init__(level=logging.NOTSET)
        self._service = service
        self._environment = environment
        self._host = socket.gethostname()
        self._index = index
        self._bulk_url = url.rstrip("/") + "/_bulk"
        self._headers = {"Authorization": auth, "Content-Type": "application/x-ndjson"}
        self._batch_size = max(1, int(batch_size))
        self._flush_s = max(0.01, float(flush_seconds))
        self._backoff_s = backoff_base_s
        self._transport = transport or httpx_transport()
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=queue_max)
        self._stop = threading.Event()
        self._last_warn = 0.0
        self._thread = threading.Thread(target=self._run, name="log-center-shipper",
                                        daemon=True)
        self._filter = _ShipperThreadFilter(self)
        logging.getLogger("httpx").addFilter(self._filter)
        self._thread.start()

    def __repr__(self) -> str:  # never show the Authorization header
        return f"<LogCenterHandler service={self._service} index={self._index}>"

    @property
    def shipper_ident(self) -> int | None:
        return self._thread.ident

    # ── logging thread ──
    def emit(self, record: logging.LogRecord) -> None:
        name = record.name
        if record.thread == self._thread.ident or any(
                name == p or name.startswith(p + ".") for p in _SKIP_LOGGERS):
            return
        try:
            item = capture(record)
        except Exception:  # noqa: BLE001 - logging must never raise into the app
            LOG_CENTER_RECORDS.labels(outcome="dropped_error").inc()
            return
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            LOG_CENTER_RECORDS.labels(outcome="dropped_overflow").inc()

    def close(self) -> None:
        """Stop the shipper after one last bounded drain (``logging.shutdown`` calls this)."""
        if not self._stop.is_set():
            self._stop.set()
            self._thread.join(timeout=HTTP_TIMEOUT_S + self._flush_s + 1.0)
            logging.getLogger("httpx").removeFilter(self._filter)
        super().close()

    # ── shipper thread ──
    def _run(self) -> None:
        while not self._stop.is_set():
            batch = self._collect(block=True)
            if batch:
                self._ship(batch, attempts=MAX_ATTEMPTS)
        final = self._collect(block=False)  # one last batch on shutdown, single attempt
        if final:
            self._ship(final, attempts=1)

    def _collect(self, *, block: bool) -> list[dict[str, Any]]:
        batch: list[dict[str, Any]] = []
        deadline = time.monotonic() + self._flush_s
        while len(batch) < self._batch_size:
            try:
                if not block:
                    batch.append(self._queue.get_nowait())
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._stop.is_set():
                    break
                batch.append(self._queue.get(timeout=remaining))
            except queue.Empty:
                break
        return batch

    def _body(self, batch: list[dict[str, Any]]) -> bytes:
        lines: list[str] = []
        for item in batch:
            when = datetime.fromtimestamp(item["created"], tz=UTC)
            lines.append(json.dumps({"create": {"_index": index_for(self._index, when)}}))
            lines.append(json.dumps(to_ecs(item, service=self._service,
                                           environment=self._environment, host=self._host),
                                    ensure_ascii=False, default=str))
        return ("\n".join(lines) + "\n").encode("utf-8")

    def _ship(self, batch: list[dict[str, Any]], *, attempts: int) -> None:
        try:
            body = self._body(batch)
        except Exception as exc:  # noqa: BLE001 - a render bug drops the batch, counted
            self._warn("render failed: %s" % type(exc).__name__)
            LOG_CENTER_RECORDS.labels(outcome="dropped_error").inc(len(batch))
            return
        reason = "unknown"
        for attempt in range(attempts):
            try:
                status, resp = self._transport(self._bulk_url, body, self._headers)
            except Exception as exc:  # noqa: BLE001 - network errors are retried, then counted
                reason = type(exc).__name__
            else:
                if 200 <= status < 300:
                    self._count_items(resp, len(batch))
                    return
                reason = "HTTP %d" % status
                if status != 429 and status < 500:
                    break  # 401/403/404/400 — retrying will not help
            if attempt + 1 < attempts:
                delay = self._backoff_s * (2 ** attempt) * (1 + random.random())  # noqa: S311
                if self._stop.wait(delay):
                    break
        self._warn("bulk failed (%s); dropped %d records" % (reason, len(batch)))
        LOG_CENTER_RECORDS.labels(outcome="dropped_error").inc(len(batch))

    def _count_items(self, resp: bytes, n: int) -> None:
        try:
            parsed = json.loads(resp or b"{}")
        except ValueError:
            parsed = {}
        if not isinstance(parsed, dict) or not parsed.get("errors"):
            LOG_CENTER_RECORDS.labels(outcome="shipped").inc(n)
            return
        results = [next(iter(it.values()), {}) or {} for it in parsed.get("items") or []
                   if isinstance(it, dict)]
        failed = [r for r in results if int(r.get("status", 200)) >= 300]
        rejected = len(failed)
        if rejected:
            self._warn("Log Center rejected %d of %d records (%s)"
                       % (rejected, n, _item_error(failed[0])))
            LOG_CENTER_RECORDS.labels(outcome="rejected").inc(rejected)
        LOG_CENTER_RECORDS.labels(outcome="shipped").inc(n - rejected)

    def _warn(self, text: str) -> None:
        now = time.monotonic()
        if now - self._last_warn >= WARN_EVERY_S:
            self._last_warn = now
            _LOG.warning("log center shipping: %s", text)


def _config_problems(cfg: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    url = str(cfg.get("url") or "")
    parts = urlsplit(url)
    if not url:
        problems.append("AGENTOS_LOG_CENTER_URL is empty")
    elif parts.scheme not in ("http", "https") or not parts.hostname:
        problems.append("AGENTOS_LOG_CENTER_URL is not an http(s) URL")
    elif parts.username or parts.password:
        problems.append("AGENTOS_LOG_CENTER_URL must not carry credentials "
                        "(use AGENTOS_LOG_CENTER_AUTH)")
    if not cfg.get("auth"):
        problems.append("AGENTOS_LOG_CENTER_AUTH is empty")
    return problems


def install_log_center(service: str, *, settings: dict[str, Any] | None = None,
                       transport: Transport | None = None) -> LogCenterHandler | None:
    """Attach the Log Center handler to the root logger when enabled and valid; else
    ``None`` (disabled, or misconfigured ⇒ one ERROR + metric). Idempotent."""
    from ..api.config_infra import get_deploy_environment, get_log_center_settings

    root = logging.getLogger()
    for existing in root.handlers:
        if isinstance(existing, LogCenterHandler):
            return existing
    cfg = settings if settings is not None else get_log_center_settings()
    if not cfg.get("enabled"):
        _set_state("disabled")
        return None
    problems = _config_problems(cfg)
    if problems:
        _LOG.error("log center shipping is ENABLED but misconfigured (%s) — staying OFF",
                   "; ".join(problems))
        _set_state("misconfigured")
        return None
    handler = LogCenterHandler(
        service=service, url=str(cfg["url"]), auth=str(cfg["auth"]),
        index=str(cfg.get("index") or f"logs-agentos-{service}-{{yyyy.MM.dd}}"),
        batch_size=int(cfg.get("batch_size") or 200),
        flush_seconds=float(cfg.get("flush_seconds") or 2.0),
        environment=get_deploy_environment(), transport=transport)
    root.addHandler(handler)
    _set_state("active")
    _LOG.info("log center shipping on: service=%s index=%s", service, handler._index)
    return handler


def configure_logging(service: str) -> LogCenterHandler | None:
    """THE logging setup for the api and the worker: stdout as before + Log Center."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    return install_log_center(service)


__all__ = ["LOG_FORMAT", "LogCenterHandler", "capture", "configure_logging",
           "httpx_transport", "index_for", "install_log_center", "scrub", "to_ecs"]
