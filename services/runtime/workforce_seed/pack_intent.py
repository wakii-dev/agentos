"""Write a pack's AUTHORED intent examples into the gateway corpus (factory R-7).

Harness component: **Context**. A pack author writes ``workflows[].intent.examples``
(the phrases people really use); they land as ``origin='seed'``,
``source_ref='pack:<pack_id>'`` rows through ``intent.events.upsert_example`` — the
ONE writer of ``intent_example`` — embedded by ``intent.router.embed`` (same model
and prefix as a chat turn). The GENERATED rows (name + description templates) are
``set_published``'s post-commit half; the two sources coexist (registry R-3).

Re-seeding replaces the pack's rows for that workflow, so an edited phrase never
keeps routing. Negative examples are NOT written: they only score margins (R-3).
Rows for a workflow that is not published are harmless — the router only scores
labels in ``context.allowed_labels``, which requires ``status='published'``.

Degrade-to-resolvable (rules §0 inv. 4): a failure here never undoes an install;
it is a metric + ERROR log, and the workflow keeps its generated examples.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from .pack_v2 import intent_examples

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_intent")


def pack_source_ref(pack_id: str) -> str:
    return f"pack:{pack_id}"


def write_pack_examples(conn: Any, *, pack_id: str, tenant_id: str,
                        workflows: list[dict], embed: Callable | None = None) -> int:
    """Replace the pack's ``workflow:<id>`` examples in ``tenant_id``; returns rows written."""
    from ..intent import events, router
    from ..intent.examples import ORIGIN_SEED
    from ..intent.schema_ddl import TABLE_EXAMPLE

    embed_fn = embed or router.embed
    ref = pack_source_ref(pack_id)
    written = 0
    for workflow in workflows:
        label = f"workflow:{workflow['id']}"
        texts = intent_examples(workflow)
        with conn.cursor() as cur:
            cur.execute(
                f"DELETE FROM {TABLE_EXAMPLE} WHERE tenant_id=%s AND source_ref=%s "
                "AND label=%s AND owner_sub IS NULL AND NOT (text = ANY(%s::text[]))",
                (tenant_id, ref, label, list(texts)))
        conn.commit()
        for text in texts:
            events.upsert_example(conn, tenant_id=tenant_id, label=label, text=text,
                                  embedding=list(embed_fn(text)), origin=ORIGIN_SEED,
                                  owner_sub=None, source_ref=ref)
            written += 1
    return written


def write_pack_examples_safely(connection: Callable[[], Any], **kwargs: Any) -> int | None:
    """Install-path wrapper: own connection, never raises (metered + logged)."""
    from ..intent.examples import INTENT_EXAMPLES_ERRORS, INTENT_EXAMPLES_WRITTEN

    try:
        with connection() as conn:
            written = write_pack_examples(conn, **kwargs)
    except Exception as exc:  # noqa: BLE001 — degrade-to-resolvable, see module doc
        INTENT_EXAMPLES_ERRORS.labels(stage="pack").inc()
        logger.error("pack intent examples for %s (tenant %s) not written: %s",
                     kwargs.get("pack_id"), kwargs.get("tenant_id"), exc)
        return None
    INTENT_EXAMPLES_WRITTEN.labels(source="pack").inc(written)
    return written


__all__ = ["pack_source_ref", "write_pack_examples", "write_pack_examples_safely"]
