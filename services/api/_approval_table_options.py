"""Approval-card choices taken from a PACK TABLE (spec ams-w1-auto-access-monitor R-20).

Thin re-export: the ONE table-source module is ``services.runtime.tools.table_options``
(spec ams-inc-15-1-aegis R-24 — the same source now serves workflow inputs on the run
form, chat slot filling and the hand-off input check). The approval card keeps the
LENIENT :func:`table_choices` (a reason, never a 500 — the card must still open).
"""
from __future__ import annotations

from services.runtime.tools.table_options import TABLE_KEY, is_table_source, table_choices

__all__ = ["TABLE_KEY", "is_table_source", "table_choices"]
