"""Schema: tax.reconcile_bi_cqt input/output v1."""
from __future__ import annotations

from pydantic import BaseModel

from services.runtime.schemas import schema


@schema("tax.reconcile_bi_cqt.input.v1")
class ReconcileBiCqtInputV1(BaseModel):
    run_id: str
    task_id: str
    cqt_path: str
    bi_path: str
    column_map: dict[str, str] | None = None


@schema("tax.reconcile_bi_cqt.output.v1")
class ReconcileBiCqtOutputV1(BaseModel):
    run_id: str
    task_id: str
    matched_count: int = 0
    unmatched_count: int = 0
    total_flagged: int = 0
    report_path: str | None = None
