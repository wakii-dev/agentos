"""Run-stream event log — the durable side of ``GET /runs/{run_id}/events`` (spec
teach-recorded-workflow-e2e R-16 / D-13; review UI-1). Table:
``migrations/run_stream_events.py``.

Harness mapping (rules §0): **Orchestration** + **Observability**. Every envelope
published on a run topic (``sse_bus.publish_sync(topic_run_events(run_id), …)``, from
the API, the worker or ``Store.audit``) is first appended here and numbered by
``seq`` — monotonic and gapless per run, assigned by Postgres, identical on every API
replica and across restarts. The stream replays rows with ``seq > Last-Event-ID`` and
tails on the bus wake-up; the bus id (a per-pod counter) is never shown to a client.
It is not a second bus: the live wake-up still rides ``sse_bus`` (local + Redis), the
event itself is the row — a lost wake-up costs latency, never an event.

Ordering (race-safe): :func:`append` bumps the run's ``run_stream_seq`` counter with
``INSERT … ON CONFLICT DO UPDATE … RETURNING`` and inserts the row in the SAME
transaction; the counter-row lock serialises two writers of one run until commit, so
``seq`` order is commit order. The ``(run_id, seq)`` primary key backstops it.

Retention: :func:`purge_expired` (30 days), swept by ``services/api/devices_gc.py``.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.run_stream_events")

#: Run-stream envelopes that could not be made durable (the publish raised).
RUN_STREAM_PERSIST_ERRORS = Counter(
    "agentos_run_stream_persist_errors_total",
    "Run-stream envelopes whose durable append failed (the publish was refused)",
)

RETENTION_DAYS = 30
#: Upper bound of one replay read; the stream loops until it has caught up.
REPLAY_PAGE = 500
TOPIC_PREFIX = "runs:"
#: Global firehose topics share the prefix but are not one run's stream.
_NOT_A_RUN = frozenset({"global"})


def run_id_of(topic: str) -> str | None:
    """The run id of a run-scoped topic (``runs:<run_id>``), else ``None``."""
    if not topic.startswith(TOPIC_PREFIX):
        return None
    run_id = topic[len(TOPIC_PREFIX):]
    return run_id if run_id and run_id not in _NOT_A_RUN else None


def persist_for_topic(topic: str, envelope: dict[str, Any]) -> int | None:
    """The bus hook: append ``envelope`` when ``topic`` is one run's stream → its
    ``seq``; ``None`` for any other topic. A database fault is counted, logged and
    RE-RAISED — the publisher sees it fail (fail loud), never a silently lost frame."""
    run_id = run_id_of(topic)
    if run_id is None:
        return None
    from services.api.config import get_db_url

    try:
        return append(get_db_url(), run_id=run_id, envelope=envelope)
    except Exception:
        RUN_STREAM_PERSIST_ERRORS.inc()
        logger.warning("run stream: durable append failed (run=%s event=%s)",
                       run_id, envelope.get("event"), exc_info=True)
        raise


def append(dsn: str, *, run_id: str, envelope: dict[str, Any]) -> int:
    """Append one envelope to the run's log in its own transaction → its ``seq``.

    Raises on any database fault: the caller (the bus) counts it and propagates, so a
    frame that is not durable is never reported as published."""
    from psycopg.types.json import Json

    from services.runtime.db_pool import pooled_connection

    from services.runtime.tenant_stamp import inherited_tenant_params, inherited_tenant_sql

    # TD-1207: the frame's tenant, else its run's, else the head office — never ''.
    tenant = str(envelope.get("tenant") or "")
    body = json.loads(json.dumps(envelope, default=str))  # JSON-safe (dates, decimals)
    with pooled_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO run_stream_seq (run_id, last_seq) VALUES (%s, 1) "
                "ON CONFLICT (run_id) DO UPDATE SET last_seq = run_stream_seq.last_seq + 1 "
                "RETURNING last_seq", (run_id,))
            seq = int(_first(cur.fetchone()))
            cur.execute(
                "INSERT INTO run_stream_events (run_id, seq, tenant_id, event, envelope) "
                f"VALUES (%s, %s, {inherited_tenant_sql('runs', 'run_id')}, %s, %s)",
                (run_id, seq, *inherited_tenant_params(tenant, run_id),
                 str(envelope.get("event") or ""), Json(body)))
        conn.commit()
    return seq


def list_since(dsn: str, *, run_id: str, after_seq: int,
               limit: int = REPLAY_PAGE) -> list[dict[str, Any]]:
    """Rows of one run with ``seq > after_seq``, ascending → ``[{seq, envelope}]``."""
    from services.runtime.db_pool import pooled_connection

    with pooled_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT seq, envelope FROM run_stream_events WHERE run_id = %s AND seq > %s "
                "ORDER BY seq LIMIT %s", (run_id, int(after_seq), int(limit)))
            rows = cur.fetchall()
    return [{"seq": int(_col(r, "seq", 0)), "envelope": _col(r, "envelope", 1) or {}}
            for r in rows]


def purge_expired(conn: Any, *, now: datetime | None = None,
                  retention_days: int = RETENTION_DAYS) -> int:
    """Delete rows older than the retention window (every run) → rows deleted. The
    counters stay, so a purged ``seq`` is never handed out again."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM run_stream_events WHERE created_at < %s", (cutoff,))
        return int(cur.rowcount or 0)


def _first(row: Any) -> Any:
    return next(iter(row.values())) if isinstance(row, dict) else row[0]


def _col(row: Any, name: str, index: int) -> Any:
    return row[name] if isinstance(row, dict) else row[index]


__all__ = ["REPLAY_PAGE", "RETENTION_DAYS", "append", "list_since",
           "persist_for_topic", "purge_expired", "run_id_of"]
