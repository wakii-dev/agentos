"""Tax-reconciliation chain resolution: tenant chain id ("long_chau") must map
to the domain ChainConfig ("longchau"), while domain ids pass through unchanged.
Guards the tenant↔domain naming gap (Keycloak `chain` claim uses an underscore).
"""
from __future__ import annotations

import pytest

from services.runtime.activities.tax import _resolve_chain


def test_tenant_long_chau_maps_to_domain_longchau():
    assert _resolve_chain("long_chau").chain_id == "longchau"


def test_domain_ids_pass_through_unchanged():
    assert _resolve_chain("longchau").chain_id == "longchau"
    assert _resolve_chain("fptshop").chain_id == "fptshop"


def test_unknown_chain_still_raises():
    with pytest.raises(ValueError):
        _resolve_chain("nonexistent_chain_xyz")
