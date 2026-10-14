"""HR Performance domain pack — core configuration.

5-tier architecture for performance review workflows.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class HRPerformanceConfig:
    """Configuration for HR Performance review workflows."""

    chain_id: str = "hr_performance"
    display_name: str = "HR — Đánh giá hiệu suất"
    domain: str = "hr"
    config: dict[str, Any] = field(default_factory=dict)

    # Review thresholds
    rating_scale_max: int = 5
    min_goals_required: int = 3
    peer_review_min_count: int = 2

    def get_rules(self) -> dict[str, Any]:
        return {
            "rating_scale_max": self.rating_scale_max,
            "min_goals_required": self.min_goals_required,
            "peer_review_min_count": self.peer_review_min_count,
            **self.config,
        }
