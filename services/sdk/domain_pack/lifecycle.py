"""Domain Pack SDK — lifecycle management.

States: draft → testing → review → publish.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PackState(str, Enum):
    DRAFT = "draft"
    TESTING = "testing"
    REVIEW = "review"
    PUBLISHED = "published"


_TRANSITIONS: dict[PackState, list[PackState]] = {
    PackState.DRAFT: [PackState.TESTING],
    PackState.TESTING: [PackState.REVIEW, PackState.DRAFT],
    PackState.REVIEW: [PackState.PUBLISHED, PackState.DRAFT],
    PackState.PUBLISHED: [PackState.DRAFT],  # unpublish
}


class InvalidTransitionError(Exception):
    pass


@dataclass
class PackLifecycle:
    """Tracks lifecycle state of a domain pack."""

    pack_name: str
    state: PackState = PackState.DRAFT
    history: list[dict[str, Any]] = field(default_factory=list)

    def transition(self, target: PackState | str) -> None:
        target = PackState(target)
        allowed = _TRANSITIONS.get(self.state, [])
        if target not in allowed:
            raise InvalidTransitionError(
                f"Cannot transition from {self.state.value} to {target.value}. "
                f"Allowed: {[s.value for s in allowed]}"
            )
        self.history.append({
            "from": self.state.value,
            "to": target.value,
            "timestamp": time.time(),
        })
        self.state = target

    def can_transition(self, target: PackState | str) -> bool:
        target = PackState(target)
        return target in _TRANSITIONS.get(self.state, [])
