"""``dataset_sink`` skill_type registration (spec dataset-persist-activity DT-2).

Extracted from ``skill_types/__init__`` for the file-size guardrail (mirrors
``extractor_skill_type.register_extractor``). Category ``output`` / execution_mode
``deterministic`` / L3 — same facets as ``db_insert`` but a SEPARATE skill_type with
its OWN config_schema (persist params), so it never pollutes db_insert's form/validate
(1 job = 1 skill_type). SkillType ≠ op-kind: it carries NO interpreter op, so it stays
out of ``SKILL_TYPE_OP_FAMILY`` / ``operation_kinds.schema.json``.
"""
from __future__ import annotations

from typing import Any, Callable


def register_dataset_sink(register_skill_type: Callable[..., Any], delegation_level: Any) -> None:
    register_skill_type(
        "dataset_sink",
        display_name="Lưu vào kho dữ liệu kỳ",
        description=(
            "Ghi một khung dữ liệu vào kho dataset theo kỳ, idempotent + versioned "
            "(giữ lịch sử restatement). Nguồn duy nhất là portal; khóa chống trùng theo "
            "natural_key + business_date. Không transform/aggregate — chỉ GHI."
        ),
        delegation_level=delegation_level,
        execution_mode="deterministic",
        category="output",
        config_schema={
            "type": "object",
            "required": ["natural_key", "coverage_mode"],
            "properties": {
                "natural_key": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "Cột định danh 1 dòng (hỗ trợ khóa ghép nhiều cột).",
                },
                "business_date_field": {
                    "type": ["string", "null"],
                    "description": "Cột ngày per-row. Dùng ĐÚNG 1 trong business_date_field / business_date_param.",
                },
                "business_date_param": {
                    "type": ["string", "null"],
                    "description": "Tên run-input as-of date của lô (khi file không có cột ngày).",
                },
                "date_format": {
                    "type": "string",
                    "description": "Format ngày (whitelist relative_date) khi dùng business_date_field.",
                },
                "timezone": {
                    "type": "string",
                    "default": "Asia/Ho_Chi_Minh",
                    "description": "Timezone để cắt datetime→date.",
                },
                "dedupe_in_batch": {
                    "type": "string",
                    "enum": ["keep_first", "keep_last", "fail"],
                    "default": "fail",
                    "description": "Xử lý natural_key trùng trong CÙNG lô.",
                },
                "pii_policy": {
                    "type": ["object", "null"],
                    "description": "Scope cột PII của dataset (dùng lúc CREATE dataset). Persist honor, không tự redact.",
                },
                "schema_columns": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "Cột sample do server xác nhận; dùng khi fetch thành công 0 dòng.",
                },
                "coverage_mode": {
                    "type": "string",
                    "enum": ["run_input_range", "previous_day"],
                    "description": "Nguồn xác định khoảng ngày đã fetch; không có giá trị mặc định.",
                },
            },
        },
        input_schema={
            "type": "object",
            "properties": {
                "rows": {"type": "array", "description": "Frame (list row dict) từ bước trước."},
                "dataset_id": {"type": "string", "description": "Từ dataset_register (bước đứng trước)."},
                "fetch_receipt": {"type": "object", "description": "Receipt hoàn tất do fetch adapter tạo."},
            },
        },
        output_schema={
            "type": "object",
            "properties": {
                "dataset_id": {"type": "string"},
                "rows_in": {"type": "integer"},
                "rows_inserted": {"type": "integer"},
                "rows_updated": {"type": "integer"},
                "rows_noop": {"type": "integer"},
                "rows_deduped": {"type": "integer"},
                "version_bumped": {"type": "integer"},
                "fetch_id": {"type": "string"},
                "expected_dates_count": {"type": "integer"},
                "covered_dates_count": {"type": "integer"},
                "daily_coverage": {"type": "array"},
                "source": {"type": "string"},
            },
        },
    )
