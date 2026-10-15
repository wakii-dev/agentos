"""Registration for the generic internal period-dataset source skill_type."""
from __future__ import annotations

from typing import Any, Callable


def register_dataset_source(register_skill_type: Callable[..., Any], delegation_level: Any) -> None:
    register_skill_type(
        "dataset_source",
        display_name="Đọc kho dữ liệu kỳ",
        description=(
            "Đọc một dataset nội bộ theo kỳ thành khung dữ liệu thô. "
            "Không nhóm, tính, đối soát hoặc dựng báo cáo."
        ),
        delegation_level=delegation_level,
        execution_mode="deterministic",
        category="ingest",
        config_schema={
            "type": "object",
            "required": ["dataset_ref", "period"],
            "properties": {
                "dataset_ref": {
                    "oneOf": [
                        {
                            "type": "object",
                            "required": ["mode", "from_step"],
                            "additionalProperties": False,
                            "properties": {
                                "mode": {"const": "upstream"},
                                "from_step": {"type": "string", "minLength": 1},
                            },
                        },
                        {
                            "type": "object",
                            "required": ["mode", "dataset_id"],
                            "additionalProperties": False,
                            "properties": {
                                "mode": {"const": "catalog"},
                                "dataset_id": {"type": "string", "minLength": 1},
                            },
                        },
                    ]
                },
                "period": {
                    "type": "string",
                    "enum": ["today", "week_prev", "wtd", "mtd", "month_prev", "ytd"],
                    "default": "today",
                },
            },
        },
        input_schema={
            "type": "object",
            "properties": {"dataset_id": {"type": "string"}},
        },
        output_schema={
            "type": "object",
            "properties": {
                "frame": {"type": "array"},
                "dataset_id": {"type": "string"},
                "period_start": {"type": "string"},
                "period_end": {"type": "string"},
                "rows_read": {"type": "integer"},
                "expected_dates_count": {"type": "integer"},
                "covered_dates_count": {"type": "integer"},
                "missing_dates": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
