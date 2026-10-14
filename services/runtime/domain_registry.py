"""Domain Registry — runtime-discoverable registry of all platform domains.

Provides a pluggable registry (future: entry-points based discovery) with a
singleton instance for easy integration. Each domain declares its metadata
via DomainSpec.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class DomainSpec(BaseModel):
    """Metadata for a registered domain."""

    domain_id: Annotated[str, Field(min_length=1, description="Unique domain identifier")]
    name: Annotated[str, Field(min_length=1, description="Human-readable domain name")]
    owner_role: Annotated[str, Field(min_length=1, description="Role that owns this domain")]
    default_approver_role: Annotated[str, Field(min_length=1, description="Default role for approvals")]
    template_ids: Annotated[list[str], Field(default_factory=list, description="Associated template IDs")]


class DomainRegistry:
    """Registry of all platform domains. Singleton exported as `registry`."""

    def __init__(self) -> None:
        self._domains: dict[str, DomainSpec] = {}

    def register(
        self,
        domain_id: str,
        *,
        name: str,
        owner_role: str,
        default_approver_role: str,
        template_ids: list[str],
    ) -> None:
        """Register a domain. Overwrites if already registered."""
        spec = DomainSpec(
            domain_id=domain_id,
            name=name,
            owner_role=owner_role,
            default_approver_role=default_approver_role,
            template_ids=template_ids,
        )
        self._domains[domain_id] = spec
        logger.info("Registered domain: %s", domain_id)

    def lookup(self, domain_id: str) -> DomainSpec | None:
        """Lookup a domain by ID. Returns None if not found."""
        return self._domains.get(domain_id)

    def list_domains(self) -> list[DomainSpec]:
        """List all registered domains."""
        return list(self._domains.values())

    def load_from_templates(self, template_dir: Path) -> int:
        """Auto-discover domains from template JSON files in a directory.

        Each template must have a top-level 'domain' field. Returns count of
        domains registered. Raises NotImplementedError if conflicting
        registrations are detected (same domain_id, different owner_role).
        """
        count = 0
        for template_path in sorted(template_dir.glob("*.json")):
            try:
                data = json.loads(template_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Skipping invalid template %s: %s", template_path, exc)
                continue

            domain_id = data.get("domain")
            if not domain_id:
                continue

            existing = self._domains.get(domain_id)
            if existing and existing.owner_role != data.get("owner_role", existing.owner_role):
                raise NotImplementedError(
                    f"TBD: conflicting registration for domain '{domain_id}' — "
                    f"existing owner_role='{existing.owner_role}' vs "
                    f"template owner_role='{data.get('owner_role')}'. "
                    "Conflict resolution not yet implemented."
                )

            self.register(
                domain_id,
                name=data.get("name", domain_id),
                owner_role=data.get("owner_role", "platform_admin"),
                default_approver_role=data.get("default_approver_role", "manager"),
                template_ids=[data.get("id", template_path.stem)],
            )
            count += 1
        return count


registry = DomainRegistry()
