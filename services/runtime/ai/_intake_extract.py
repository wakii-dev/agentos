"""Build the canonical structured-extraction operation parameters."""
from typing import Any


def build_extract_params(fields: Any) -> tuple[list[dict[str, Any]] | None, str | None]:
    from services.api.config import settings
    from services.runtime.ai.extraction_contract import validate_field_config
    from services.runtime.operations.base import OperationError

    try:
        return validate_field_config(fields, limits=settings), None
    except OperationError as exc:
        return None, f"Bước trích xuất chưa hợp lệ: {exc}"
