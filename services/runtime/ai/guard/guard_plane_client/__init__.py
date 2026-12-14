"""Client for the Guardian check API; stdlib and httpx only, so it can be vendored."""

from __future__ import annotations

from .client_catalog import catalog_decision
from .client_escape import CONFUSABLE_FOLDS, escape_closing_tag
from .client_shadow import Shadow, log, warn
from .client_transport import (
    MAX_READ_TIMEOUT_S,
    TIMEOUT_MARGIN_S,
    GuardPlaneClient,
    _segment_result,
)
from .client_wire import (
    DataSegment,
    DataVerdict,
    GuardPlaneError,
    Isolation,
    ScanStamp,
    SegmentResult,
    Transform,
    Verdict,
)

__all__ = [
    "CONFUSABLE_FOLDS",
    "MAX_READ_TIMEOUT_S",
    "TIMEOUT_MARGIN_S",
    "DataSegment",
    "DataVerdict",
    "GuardPlaneClient",
    "GuardPlaneError",
    "Isolation",
    "ScanStamp",
    "SegmentResult",
    "Shadow",
    "Transform",
    "Verdict",
    "_segment_result",
    "catalog_decision",
    "escape_closing_tag",
    "log",
    "warn",
]
