"""ChainConfig ABC + ChainRegistry — ported from frtai-core chain.py.

Each business chain (FPTShop, LongChau, …) implements ChainConfig to provide:
- chain_id + display_name
- get_rules(workflow, segment) -> dict   (config dict from workflow step)
- get_theme() -> optional (returns None here; Excel theming is optional)

ChainRegistry auto-registers when a chain module is imported.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterator

logger = logging.getLogger("domain.tax_reconciliation.chain")


class EntityConfig:
    """Simple entity value object (MST + display name)."""

    def __init__(self, entity_id: str, mst: str, display_name: str) -> None:
        self.entity_id = entity_id
        self.mst = mst
        self.display_name = display_name

    def __repr__(self) -> str:  # pragma: no cover
        return f"EntityConfig(entity_id={self.entity_id!r}, mst={self.mst!r})"


class ChainConfig(ABC):
    """Abstract chain configuration.

    Subclasses MUST define class attributes:
        chain_id: str
        display_name: str

    Subclasses MUST implement:
        get_rules(workflow, segment) -> dict
    """

    chain_id: str = ""
    display_name: str = ""
    entities: tuple[EntityConfig, ...] = ()
    default_entity_id: str = ""
    # Env/code-default integration URLs (resolved at import per chain). The
    # ``*_for`` accessors below layer a per-tenant ``tenant_config`` override on top
    # (sot-closeout A1) so a tenant can point the chain at its own endpoint without
    # a redeploy; the class attributes remain the default.
    bi_url: str = ""
    tax_portal_url: str = ""

    def bi_url_for(self, tenant_id: str | None = None) -> str:
        """BI report URL for this chain, ``tenant_config``-overridable per tenant
        (``integration.<chain>_bi_url``) → the chain's env/code ``bi_url`` default."""
        from services.api.config_tunables import integration_url
        try:
            return integration_url(f"{self.chain_id}_bi", self.bi_url, tenant_id)
        except Exception:  # noqa: BLE001 - fail-safe: config read error → default
            return self.bi_url

    def tax_portal_url_for(self, tenant_id: str | None = None) -> str:
        """CQT (tax authority) portal URL for this chain, ``tenant_config``-overridable
        (``integration.cqt_url``) → the chain's env/code ``tax_portal_url`` default."""
        from services.api.config_tunables import integration_url
        try:
            return integration_url("cqt", self.tax_portal_url, tenant_id)
        except Exception:  # noqa: BLE001 - fail-safe: config read error → default
            return self.tax_portal_url

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        # Allow intermediate ABCs (those that still lack chain_id) to pass.
        if cls.chain_id and not cls.display_name:
            raise TypeError(f"{cls.__name__} must define `display_name`")

    def get_entity(self, entity_id: str | None = None) -> EntityConfig:
        eid = entity_id or self.default_entity_id
        for e in self.entities:
            if e.entity_id == eid:
                return e
        available = [e.entity_id for e in self.entities]
        raise ValueError(f"Entity '{eid}' not found. Available: {available}")

    def iter_entities(self, entity_id: str | None = None) -> Iterator[EntityConfig]:
        if entity_id:
            yield self.get_entity(entity_id)
        else:
            yield from self.entities

    def get_auth_dir(self) -> Path:
        path = Path.home() / ".frtai" / "auth" / self.chain_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_auth_file(self, system: str) -> Path:
        return self.get_auth_dir() / f"{system}_state.json"

    @abstractmethod
    def get_rules(self, workflow: str, segment: str = "default") -> dict:
        """Return rules dict for the given workflow + segment."""
        ...

    def get_theme(self, workflow: str = "", segment: str = "default") -> dict | None:
        """Return optional theme dict. Subclasses override for brand colors."""
        return None


class ChainRegistry:
    """Global singleton registry for ChainConfig instances."""

    _chains: dict[str, ChainConfig] = {}

    @classmethod
    def register(cls, chain: ChainConfig) -> None:
        if chain.chain_id in cls._chains:
            logger.warning("Chain '%s' already registered — overwriting.", chain.chain_id)
        cls._chains[chain.chain_id] = chain
        logger.debug("Registered chain: %s (%s)", chain.chain_id, chain.display_name)

    @classmethod
    def get(cls, chain_id: str) -> ChainConfig:
        if chain_id not in cls._chains:
            available = ", ".join(cls._chains.keys()) or "(none)"
            raise ValueError(
                f"Chain '{chain_id}' not registered. Available: {available}"
            )
        return cls._chains[chain_id]

    @classmethod
    def list_ids(cls) -> list[str]:
        return list(cls._chains.keys())

    @classmethod
    def clear(cls) -> None:
        """Clear all registrations (for tests only)."""
        cls._chains.clear()
