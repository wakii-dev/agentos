"""Environment-backed settings for period-dataset activities."""
from __future__ import annotations

try:
    from pydantic import Field
except ImportError:  # pragma: no cover
    def Field(**kw):  # type: ignore
        return kw.get("default")

from services.api.config.kb_serving_settings import KbServingSettings


class DatasetSettings(KbServingSettings):  # type: ignore[misc]
    """Keep dataset limits off the grandfathered app-wide config module."""

    # Read/UX guard only; physical deletion remains owned by retention policy.
    dataset_read_max_lookback: int = Field(
        default=365, validation_alias="DATASET_READ_MAX_LOOKBACK", ge=0
    )
