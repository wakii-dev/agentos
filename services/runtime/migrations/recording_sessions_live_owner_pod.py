"""Migration: ``recording_sessions_live.owner_pod`` — owner api-pod address.

Owner-pod WS routing (spec recording-owner-pod-ws-routing). A live recording's
pooled browser context is bound to the ``chromium.connect()`` connection of the
api pod that handled ``/start``; the Playwright run-server closes that context
when the connection drops, so it is NOT re-attachable from another api pod. With
api replicas > 1 and no session affinity, the ``/stream`` WebSocket (and
``/stop`` / ``/discard``) can land on a DIFFERENT pod than the owner — which then
has no live session and closes the socket, so the browser preview never streams.

This additive column stores the OWNING pod's in-cluster address (``"<podIP>:8000"``,
from the downward API ``AGENTOPS_POD_IP``). A non-owning pod reads it and
reverse-proxies the request straight to the owner pod IP (bypassing the Service
load-balancer). The original ``recording_sessions_live`` migration could not carry
it because pod identity (downward API) was not yet wired.

Nullable (legacy rows + the pre-downward-API fallback leave it NULL → the route
degrades to local-only behaviour, never a hard failure). Idempotent
(``ADD COLUMN IF NOT EXISTS``); wired into ``migrations/__init__._apply_all``
right after the base ``recording_sessions_live`` table is created.
"""
from __future__ import annotations

POSTGRES_DDL = [
    "ALTER TABLE recording_sessions_live ADD COLUMN IF NOT EXISTS owner_pod TEXT",
]


def apply_postgres(conn) -> None:
    """Apply the owner_pod column to recording_sessions_live. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
