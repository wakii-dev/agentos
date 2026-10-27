"""Intent examples for the MCP tools a tenant may use (spec mcp-enablement R-7).

Harness component: **Context**. The chat router only scores a label it has examples for
(``intent/examples.py``: "a freshly activated workflow was unreachable from chat"); the
same holds for ``action:mcp:<server>.<tool>``. This writes those examples from the tool's
own DESCRIPTION (catalog data, ``mcp_tool_choice``) through deterministic templates — the
same discipline, writer (``intent.events.upsert_example`` via ``intent.examples._write``)
and embedder as workflow examples. Rows are tenant-wide and tagged
``source_ref = tool:<name>`` so a refresh replaces exactly one tool's rows; a tool the
tenant may no longer use loses them.

Who calls it: the catalog writers (admin refresh / allow-list / label override) through
:func:`refresh_tool_examples_safely`, which never fails the admin action it follows.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Mapping

from .mcp_tool_choice import McpToolView

logger = logging.getLogger("agentos.runtime.ai.mcp_tool_examples")

#: Phrasing classes. ``{d}`` is the tool description's first sentence, lower-cased.
#: The read side carries the listing verbs too: without them "liệt kê đơn … đã gửi" sat
#: nearer a write tool's "nộp đơn …" than the read tool that lists those records.
READ_TEMPLATES: tuple[str, ...] = (
    "{d}", "xem {d}", "tra cứu {d}", "cho em xem {d}", "kiểm tra {d}", "em muốn biết {d}",
    "liệt kê {d}", "cho em danh sách {d}",
)
WRITE_TEMPLATES: tuple[str, ...] = ("{d}", "{d} giúp em", "em muốn {d}", "làm giúp em: {d}")
FOLDED_TEMPLATES: dict[str, tuple[str, ...]] = {
    "read": ("{f}", "xem {f}", "tra cuu {f}", "liet ke {f}"), "write": ("{f}", "{f} giup em"),
}
_SOURCE_PREFIX = "tool:"


def tool_example_texts(view: McpToolView) -> tuple[str, ...]:
    """Example turns for one tool (PURE, deterministic, de-duplicated)."""
    from services.runtime.intent.examples import _first_sentence

    from .kb_scope import fold

    sentence = _first_sentence(view.description)
    if not sentence:
        return ()
    lowered = sentence[0].lower() + sentence[1:]
    side = "read" if view.effects == "read" else "write"
    texts = [t.format(d=lowered) for t in (READ_TEMPLATES if side == "read" else WRITE_TEMPLATES)]
    texts += [t.format(f=fold(lowered)) for t in FOLDED_TEMPLATES[side]]
    return tuple(dict.fromkeys(texts))


def refresh_tool_examples(
    conn: Any, *, tenant_id: str, tools: Mapping[str, McpToolView],
    embed: Callable[[str], Any] | None = None,
) -> dict[str, int]:
    """Replace the tenant's ``action:mcp:*`` examples with ones for ``tools`` (its allowed
    set — :func:`mcp_tool_choice.tenant_mcp_tools`)."""
    from services.runtime.intent import router
    from services.runtime.intent.examples import (
        INTENT_EXAMPLES_WRITTEN, ORIGIN_GENERATED, _write,
    )
    from services.runtime.intent.schema_ddl import TABLE_EXAMPLE

    wanted = {(_SOURCE_PREFIX + name, f"action:{name}", text)
              for name in tools for text in tool_example_texts(tools[name])}
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT source_ref, label, text FROM {TABLE_EXAMPLE} WHERE tenant_id = %s "
            "AND origin = %s AND owner_sub IS NULL AND source_ref LIKE %s",
            (tenant_id, ORIGIN_GENERATED, _SOURCE_PREFIX + "%"))
        have = {(str(r["source_ref"]), str(r["label"]), str(r["text"])) for r in cur.fetchall()}
        # Only the DIFFERENCE is written: a row whose (tool, label, text) is unchanged keeps
        # its embedding. Re-embedding every tool of the tenant on every admin catalog write
        # took ~2-3 min per write on kind with 36 systems (E2E-4: a header PATCH 130-220 s,
        # "Làm mới danh mục" past the Portal's wait) — the texts are deterministic, so an
        # unchanged text has an unchanged embedding (same pinned embedder).
        stale = sorted(have - wanted)
        for source_ref, label, text in stale:
            cur.execute(
                f"DELETE FROM {TABLE_EXAMPLE} WHERE tenant_id = %s AND origin = %s "
                "AND owner_sub IS NULL AND source_ref = %s AND label = %s AND text = %s",
                (tenant_id, ORIGIN_GENERATED, source_ref, label, text))
    conn.commit()
    removed, written = len(stale), 0
    for source_ref, label, text in sorted(wanted - have):
        written += _write(conn, tenant_id=tenant_id, rows=[(label, text)],
                          origin=ORIGIN_GENERATED, source_ref=source_ref,
                          embed=embed or router.embed)
    INTENT_EXAMPLES_WRITTEN.labels(source="mcp_tool").inc(written)
    return {"removed": removed, "written": written}


def refresh_tool_examples_safely(*, tenant_id: str,
                                 connection: Callable[[], Any]) -> dict[str, int] | None:
    """Catalog-writer wrapper: opens its own connection, never raises, always counts a miss
    (degrade-to-resolvable: a tool without examples is still reachable by a pinned label)."""
    from services.runtime.intent.examples import INTENT_EXAMPLES_ERRORS

    from .mcp_tool_choice import tenant_mcp_tools

    try:
        with connection() as conn:
            return refresh_tool_examples(conn, tenant_id=tenant_id,
                                         tools=tenant_mcp_tools(conn, tenant_id))
    except Exception as exc:  # noqa: BLE001 — see docstring; metered + logged
        INTENT_EXAMPLES_ERRORS.labels(stage="tool_refresh").inc()
        logger.error("tool intent examples (tenant %s) not written: %s", tenant_id, exc)
        return None


__all__ = ["READ_TEMPLATES", "WRITE_TEMPLATES", "refresh_tool_examples",
           "refresh_tool_examples_safely", "tool_example_texts"]
