"""Request contracts and pre-LLM validation used only by the portal-v2 setup facade."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DeriveBody(BaseModel):
    input_slots: list[str] = Field(default_factory=list)
    expected_slot: str = ""
    locale: str = "vi"
    intake: dict | None = None


class DescribeColumnsBody(BaseModel):
    input_slots: list[str] = Field(default_factory=list)
    expected_slot: str = ""
    locale: str = "vi"


class BuildFromColumnsBody(DescribeColumnsBody):
    columns: list[dict] = Field(default_factory=list)
    output_config: dict[str, Any] | None = None


class ApplyFixBody(BaseModel):
    cluster_id: str
    params: dict | None = None


def missing_example_data(inputs: list[dict], expected: dict) -> dict | None:
    """Fail before the LLM when a resumed v2 draft has no usable persisted samples."""
    if not inputs:
        return {"ok": False, "error": "MISSING_INPUT_SAMPLE",
                "message_vi": "Không tìm thấy dữ liệu đầu vào đã lưu. Hãy quay lại bước 2 và tải dữ liệu."}
    if not expected.get("columns"):
        return {"ok": False, "error": "MISSING_EXPECTED_SAMPLE",
                "message_vi": "Không tìm thấy file kết quả mong muốn đã lưu. Hãy quay lại bước 2 và kiểm tra dữ liệu."}
    return None


__all__ = ["ApplyFixBody", "BuildFromColumnsBody", "DeriveBody", "DescribeColumnsBody",
           "missing_example_data"]
