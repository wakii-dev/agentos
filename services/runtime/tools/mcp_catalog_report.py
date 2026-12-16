"""Result of one MCP catalog refresh."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RefreshReport:
    tenant_id: str
    seen: int = 0
    upserted: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    #: Write tools the upstream now annotates read: kept WRITE until an admin decides.
    label_drift: list[str] = field(default_factory=list)
    #: Tools the Guard Plane holds (``enforce``) or would hold (``monitor``) until an admin
    #: approves: ``{name, reason, description, definition_hash}``.
    quarantined: list[dict[str, str]] = field(default_factory=list)
    #: Per-server ``tools/list`` failures (``transport='aegis'``): reported, never fatal.
    per_server_errors: list[dict[str, str]] = field(default_factory=list)

    def merge(self, other: RefreshReport) -> None:
        self.seen += other.seen
        for name in ("upserted", "disabled", "skipped", "label_drift", "quarantined",
                     "per_server_errors"):
            getattr(self, name).extend(getattr(other, name))

    def as_dict(self) -> dict[str, Any]:
        return {"tenant_id": self.tenant_id, "seen": self.seen, "upserted": self.upserted,
                "disabled": self.disabled, "skipped": self.skipped,
                "label_drift": self.label_drift, "quarantined": self.quarantined,
                "per_server_errors": self.per_server_errors}
