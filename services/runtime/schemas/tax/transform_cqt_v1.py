"""Schema: tax.transform_cqt input/output v1."""
from __future__ import annotations

from pydantic import BaseModel

from services.runtime.schemas import schema


@schema("tax.transform_cqt.input.v1")
class TransformCqtInputV1(BaseModel):
    run_id: str
    task_id: str
    source_files: list[str]
    entity: str | None = None


@schema("tax.transform_cqt.output.v1")
class TransformCqtOutputV1(BaseModel):
    run_id: str
    task_id: str
    transformed_path: str
    row_count: int = 0
    warnings: list[str] | None = None
