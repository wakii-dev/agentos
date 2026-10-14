"""Typed, centralized policy for deterministic validation-harness features."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DiscrepancyClusterPolicy(BaseModel):
    """Generic ER-1 classifier thresholds; immutable and injectable in tests."""

    model_config = ConfigDict(frozen=True)

    ratio_min_observations: int = Field(default=3, ge=2)
    ratio_min_coverage: float = Field(default=0.60, gt=0.0, le=1.0)
    ratio_epsilon: float = Field(default=0.001, gt=0.0)
    ratio_min_effect: float = Field(default=0.001, gt=0.0)
    tolerance_min_observations: int = Field(default=3, ge=2)
    tolerance_band_multiplier: float = Field(default=2.0, gt=1.0)


DEFAULT_DISCREPANCY_CLUSTER_POLICY = DiscrepancyClusterPolicy()


__all__ = ["DEFAULT_DISCREPANCY_CLUSTER_POLICY", "DiscrepancyClusterPolicy"]
