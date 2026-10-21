"""Prometheus telemetry for a DEGRADED workbook-sheet inventory on the intake path (TD-0184).

The sheet inventory (``intake_spec.sample_columns[slot].sheets``) is what makes the builder
ask the user which sheet to read (``sheet_choice``) instead of silently reading the FIRST
sheet. A malformed spec used to look exactly like "no workbook" (``{}``), switching that
governance gate off without a trace. Every such degrade now logs a WARNING and counts here.
Labels are a closed enum (session / tenant / filename belong in logs, not metric labels).
"""
from __future__ import annotations

import logging

from prometheus_client import Counter

logger = logging.getLogger("agentos.api.intake_sheet_metrics")

#: ``sample_columns`` exists but is not an object.
MALFORMED_SAMPLE_COLUMNS = "malformed_sample_columns"
#: One slot (or its ``sheets``) has the wrong shape — that slot's inventory is skipped.
MALFORMED_SLOT = "malformed_slot"
#: The slot-level inventory was missing/malformed and was recovered from its file entries.
RECOVERED_FROM_FILE = "recovered_from_file"
#: A workbook sheet named by the intake could not be read for dry-run grounding.
SHEET_UNREADABLE = "sheet_unreadable"
DEGRADE_REASONS = (MALFORMED_SAMPLE_COLUMNS, MALFORMED_SLOT, RECOVERED_FROM_FILE, SHEET_UNREADABLE)

INTAKE_SHEET_INVENTORY_DEGRADED = Counter(
    "agentos_intake_sheet_inventory_degraded_total",
    "Intake workbook sheet inventories that were malformed, recovered or unreadable",
    ["reason"],
)


def record_sheet_inventory_degraded(reason: str) -> None:
    """Count one degrade. Telemetry never breaks the intake flow."""
    if reason not in DEGRADE_REASONS:
        logger.warning("intake sheet metric rejected unknown reason: %s", reason)
        return
    try:
        INTAKE_SHEET_INVENTORY_DEGRADED.labels(reason=reason).inc()
    except Exception as exc:  # noqa: BLE001 - telemetry must never break intake
        logger.warning("intake sheet metric write failed (%s): %s", reason, exc)


__all__ = [
    "DEGRADE_REASONS",
    "INTAKE_SHEET_INVENTORY_DEGRADED",
    "MALFORMED_SAMPLE_COLUMNS",
    "MALFORMED_SLOT",
    "RECOVERED_FROM_FILE",
    "SHEET_UNREADABLE",
    "record_sheet_inventory_degraded",
]
