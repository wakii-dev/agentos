"""Generic report input normalization, capabilities, and deterministic rendering."""

from .capabilities import (
    Capability,
    DeliveryRequest,
    normalize_deliverables,
    report_format_picker_options,
    supported_formats,
    supported_format_options,
)
from .contracts import RenderedDelivery

__all__ = [
    "Capability",
    "DeliveryRequest",
    "RenderedDelivery",
    "normalize_deliverables",
    "report_format_picker_options",
    "supported_formats",
    "supported_format_options",
]
