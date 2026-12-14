"""Catalog pin enforcement for refreshed MCP tools: the engine's tool_catalog verdict
decides ``enabled`` in enforce; off keeps the legacy refresh untouched."""
from __future__ import annotations

import json
import logging
import math

from prometheus_client import Counter

from . import guard_plane_data
from .guard_plane_client import DataSegment, GuardPlaneError, catalog_decision

logger = logging.getLogger("agentos.runtime.ai.guard.guard_plane_catalog")

CATALOG_SURFACE = "mcp_catalog"
CATALOG_HOOK = "tool_catalog"
_BATCH = 256

_FALLBACKS = Counter(
    "agentos_guard_plane_catalog_fallback",
    "Refreshed tools with no Guard Plane verdict, by code",
    ["code"],
)


def catalog_mode() -> str:
    from services.api.config import settings

    return settings.guard_plane_catalog_mode


def _fallback(code: str, tools: int = 1) -> None:
    _FALLBACKS.labels(code=code).inc(tools)
    logger.warning(
        "guard plane catalog refresh had no verdict: code=%s tools=%d", code, tools
    )


def _tool_text(row) -> str:
    return json.dumps(
        {
            "name": row["tool_name"],
            "description": row["description"] or "",
            "inputSchema": row["input_schema"],
            "outputSchema": row["output_schema"],
            "annotations": row["annotations"],
            "_meta": row.get("guard_plane_meta"),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def snapshot(cur, tenant_id: str, rows: list[dict]) -> dict[tuple[str, str], tuple]:
    """``(enabled, guard_plane_pin, text)`` of the refreshed tools before the upsert.

    A tool that was enabled with a pin and whose definition is unchanged stays
    enabled on no verdict; a new, unpinned, disabled or changed one stays disabled.
    """
    if catalog_mode() != "enforce":
        return {}
    wanted = {(row["server_key"], row["tool_name"]) for row in rows}
    if not wanted:
        return {}
    from services.runtime.tools.mcp_schema_ddl import TABLE_SERVER_TOOLS

    cur.execute(
        f"SELECT server_key, tool_name, enabled, guard_plane_pin, description, "
        f"input_schema, output_schema, annotations, guard_plane_meta FROM {TABLE_SERVER_TOOLS} "
        "WHERE tenant_id = %s",
        (tenant_id,),
    )
    return {
        (row["server_key"], row["tool_name"]): (
            row["enabled"], row["guard_plane_pin"], _tool_text(row))
        for row in cur.fetchall()
        if (row["server_key"], row["tool_name"]) in wanted
    }


def _stored(cur, tenant_id: str, kept: list[dict]) -> list[dict]:
    from services.runtime.tools.mcp_schema_ddl import TABLE_SERVER_TOOLS

    cur.execute(
        f"SELECT server_key, tool_name, description, input_schema, output_schema, "
        f"annotations, guard_plane_pin, guard_plane_meta FROM {TABLE_SERVER_TOOLS} "
        "WHERE tenant_id = %s",
        (tenant_id,),
    )
    by_key = {(row["server_key"], row["tool_name"]): row for row in cur.fetchall()}
    return [by_key[(row["server_key"], row["tool_name"])] for row in kept
            if (row["server_key"], row["tool_name"]) in by_key]


def _batches(rows: list[dict]) -> list[list[dict]]:
    return [rows[start:start + _BATCH] for start in range(0, len(rows), _BATCH)]


def _json_safe(value):
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode("utf-8").replace("\x00", "\ufffd")
    if isinstance(value, float) and not math.isfinite(value):
        return repr(value)
    if isinstance(value, dict):
        return {_json_safe(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _meta_json(meta) -> str | None:
    """JSON text Postgres accepts as jsonb: NUL and lone surrogates replaced, non-finite numbers as repr."""
    if meta is None:
        return None
    return json.dumps(_json_safe(meta), ensure_ascii=False, separators=(",", ":"))


def _store_meta(cur, tenant_id: str, kept: list[dict]) -> None:
    """Write the raw upstream ``_meta`` the refresh hashes; enforce only."""
    from services.runtime.tools.mcp_schema_ddl import TABLE_SERVER_TOOLS

    for row in kept:
        cur.execute(
            f"UPDATE {TABLE_SERVER_TOOLS} SET guard_plane_meta = %s::jsonb "
            "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s",
            (_meta_json(row.get("_meta")), tenant_id, row["server_key"], row["tool_name"]),
        )


def _decisions(rows: list[dict], on_fail=_fallback) -> list[dict[str, object] | None] | None:
    """One verdict map per batch, keyed by the row's index in its request; a failed
    batch is None, and the whole list is None when no engine is configured."""
    try:
        client = guard_plane_data.get_client()
    except Exception as exc:  # noqa: BLE001 - no verdict takes the fallback
        on_fail(type(exc).__name__, len(rows))
        return None
    if client is None:
        on_fail("no_url", len(rows))
        return None
    batches: list[dict[str, object] | None] = []
    for batch in _batches(rows):
        segments = [
            DataSegment(id=str(i), text=_tool_text(row), source=row["server_key"])
            for i, row in enumerate(batch)
        ]
        try:
            verdict = client.check_data(
                surface=CATALOG_SURFACE, hook=CATALOG_HOOK, segments=segments, tainted=False
            )
        except GuardPlaneError as exc:
            on_fail(exc.code, len(batch))
            batches.append(None)
            continue
        except Exception as exc:  # noqa: BLE001 - no verdict takes the fallback
            on_fail(type(exc).__name__, len(batch))
            batches.append(None)
            continue
        batches.append({result.id: result for result in verdict.segments})
    return batches


def _disable(cur, tenant_id: str, row) -> None:
    from services.runtime.tools.mcp_schema_ddl import TABLE_SERVER_TOOLS

    cur.execute(
        f"UPDATE {TABLE_SERVER_TOOLS} SET enabled = FALSE "
        "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s",
        (tenant_id, row["server_key"], row["tool_name"]),
    )


def _no_verdict(cur, tenant_id: str, row, before: dict) -> None:
    """No verdict leaves a tool disabled unless it was enabled, pinned and unchanged.

    Departs from patch 0007 by owner decision (R6 F1): a changed definition must
    not stay enabled just because the engine gave no verdict.
    """
    was = before.get((row["server_key"], row["tool_name"]))
    if was is not None and was[0] and was[1] and was[2] == _tool_text(row):
        return
    _disable(cur, tenant_id, row)


def quarantine(cur, tenant_id: str, kept: list[dict], before: dict) -> None:
    """Disable every refreshed tool whose catalog decision is not ``keep``.

    Runs in the refresh's transaction: the upsert's ``enabled = TRUE`` is overwritten
    before commit, so no other session sees a quarantined tool as enabled. A tool
    with no verdict takes the pre-refresh snapshot's rule.
    """
    if catalog_mode() != "enforce" or not kept:
        return
    _store_meta(cur, tenant_id, kept)
    rows = _stored(cur, tenant_id, kept)
    if not rows:
        return
    batches = _decisions(rows)
    if batches is None:
        for row in rows:
            _no_verdict(cur, tenant_id, row, before)
        return
    for batch, results in zip(_batches(rows), batches):
        for i, row in enumerate(batch):
            if results is None:
                _no_verdict(cur, tenant_id, row, before)
                continue
            result = results.get(str(i))
            if result is None:
                _fallback("bad_response")
                _no_verdict(cur, tenant_id, row, before)
                continue
            try:
                decision = catalog_decision(row["guard_plane_pin"], result)
            except GuardPlaneError as exc:
                _fallback(exc.code)
                _no_verdict(cur, tenant_id, row, before)
                continue
            if decision != "keep":
                logger.warning(
                    "guard plane catalog quarantined %s.%s: %s hash=%s",
                    row["server_key"], row["tool_name"], decision,
                    result.catalog_hash or "-",
                )
                _disable(cur, tenant_id, row)


def approve(conn, *, tenant_id: str, server_key: str, tool_name: str, actor: str) -> dict:
    """Pin the stored definition's current engine hash and enable the tool."""
    from services.runtime.tools.mcp_catalog_sync import (
        CatalogError,
        _tool_row,
        invalidate_catalog,
        tool_view,
    )
    from services.runtime.tools.mcp_schema_ddl import TABLE_SERVER_TOOLS

    if catalog_mode() != "enforce":
        raise CatalogError("catalog_mode_off", "Catalog enforce đang tắt.")
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT 1 FROM {TABLE_SERVER_TOOLS} WHERE tenant_id = %s "
            "AND server_key = %s AND tool_name = %s FOR UPDATE",
            (tenant_id, server_key, tool_name),
        )
        row = _tool_row(cur, tenant_id, server_key, tool_name)

        def _unavailable(code: str, what: str = "verdict") -> CatalogError:
            logger.warning(
                "guard plane catalog approve failed for %s.%s: code=%s",
                server_key, tool_name, code,
            )
            return CatalogError(
                "guard_plane_unavailable", f"Guard Plane không trả {what} ({code})."
            )

        failed: dict[str, str] = {}
        batches = _decisions(
            [row], on_fail=lambda code, tools: failed.__setitem__("code", code)
        )
        if batches is None or batches[0] is None:
            raise _unavailable(failed.get("code", "no_url"))
        result = batches[0].get("0")
        if result is None:
            raise _unavailable("bad_response")
        try:
            # The stored pin is ignored because a differing one would turn a timeout or scan_incomplete segment into "changed".
            decision = catalog_decision(None, result)
        except GuardPlaneError as exc:
            raise _unavailable(exc.code) from exc
        if decision != "new":
            if decision == "blocked":
                raise CatalogError(
                    "description_blocked",
                    "Mô tả công cụ bị chặn: blocked by Guard Plane; hãy đổi mô tả.",
                )
            raise _unavailable("invalid_tool", "hash")
        cur.execute(
            f"UPDATE {TABLE_SERVER_TOOLS} SET guard_plane_pin = %s, enabled = TRUE, "
            "updated_at = NOW(), updated_by = %s "
            "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s RETURNING *",
            (result.catalog_hash, actor, tenant_id, server_key, tool_name),
        )
        updated = cur.fetchone()
    conn.commit()
    invalidate_catalog()
    return tool_view(updated)
