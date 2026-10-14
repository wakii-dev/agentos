"""Domain Pack SDK — core base class.

A DomainPack encapsulates all domain-specific logic for a vertical:
templates, detectors, transformers, reports, redactor config, RBAC roles.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DomainPack:
    """Base class for all domain packs."""

    name: str
    version: str
    vertical: str
    description: str = ""
    redactor: dict[str, Any] = field(default_factory=dict)
    templates: list[dict[str, Any]] = field(default_factory=list)
    detectors: list[dict[str, Any]] = field(default_factory=list)
    transformers: list[dict[str, Any]] = field(default_factory=list)
    reports: list[dict[str, Any]] = field(default_factory=list)
    rbac_roles: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "vertical": self.vertical,
            "description": self.description,
            "redactor": self.redactor,
            "templates": self.templates,
            "detectors": self.detectors,
            "transformers": self.transformers,
            "reports": self.reports,
            "rbac_roles": self.rbac_roles,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DomainPack:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
