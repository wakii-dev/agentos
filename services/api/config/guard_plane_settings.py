"""Environment-backed settings for the Guard Plane shadow check."""
from __future__ import annotations

from typing import Literal

try:
    from pydantic import Field
except ImportError:  # pragma: no cover
    def Field(**kw):  # type: ignore
        return kw.get("default")

from services.api.config.dataset_settings import DatasetSettings


class GuardPlaneSettings(DatasetSettings):  # type: ignore[misc]
    """Shadow is off while the URL is empty; keeps these fields off the grandfathered config."""

    guard_plane_url: str = Field(default="", validation_alias="AGENTOS_GUARD_PLANE_URL")
    guard_plane_token: str = Field(
        default="", validation_alias="AGENTOS_GUARD_PLANE_TOKEN", repr=False
    )
    guard_plane_shadow_allow_rate: float = Field(
        default=0.0, validation_alias="AGENTOS_GUARD_PLANE_SHADOW_ALLOW_RATE", ge=0.0, le=1.0
    )
    guard_plane_data_mode: Literal["off", "monitor", "enforce"] = Field(
        default="off", validation_alias="AGENTOS_GUARD_PLANE_DATA_MODE"
    )
    guard_plane_memory_mode: Literal["off", "monitor", "enforce"] = Field(
        default="off", validation_alias="AGENTOS_GUARD_PLANE_MEMORY_MODE"
    )
    guard_plane_input_mode: Literal["off", "enforce"] = Field(
        default="off", validation_alias="AGENTOS_GUARD_PLANE_INPUT_MODE"
    )
    guard_plane_output_mode: Literal["off", "enforce"] = Field(
        default="off", validation_alias="AGENTOS_GUARD_PLANE_OUTPUT_MODE"
    )
    guard_plane_max_deadline_ms: int | None = Field(
        default=None, gt=0, validation_alias="AGENTOS_GUARD_PLANE_MAX_DEADLINE_MS"
    )
    guard_plane_catalog_mode: Literal["off", "monitor", "enforce"] = Field(
        default="off", validation_alias="AGENTOS_GUARD_PLANE_CATALOG_MODE"
    )
