"""INC-06.1 2.4.0 (NTSALES-7089, aegis MR !464): the carrier read moves to BE Helpdesk lc-carrier-status-read
getCarrierDeliveryStatus(orderCode) — the API picks the newest booking and its carrier itself.

Pinned: skill outputs == fixture output_schema keys == aegis response.select keys (lc-carrier-read's + statusNote, same
order); the only input is the order code; s02c asks no providerId any more; statusNote is shown after the carrier status.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests.test_ams_2025_inc061_aegis import _steps

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tools" / "mcp_mock" / "fixtures" / "lc-carrier-status-read.json"
LIB = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "library-lc.json"
SELECT = ["partner", "deliveryId", "merchantOrderId", "status", "statusNote", "subStatus", "service", "timeline"]


def test_the_boundary_contract():
    lib = json.loads(LIB.read_text("utf-8"))
    sk = next(s for s in lib["skills"] if s["skill_id"] == "mcp_lc_carrier_status_read_get_carrier_delivery_status")
    assert (sk["mcp_server"], sk["tools"], sk["delegation_level"]) == ("lc-carrier-status-read",
                                                                       ["getCarrierDeliveryStatus"], "L0")
    assert [o["name"] for o in sk["spec"]["outputs"]] == SELECT
    assert sk["spec"]["operations"][0]["params"]["arguments"] == {"orderCode": "${order_code}"}
    tool = json.loads(FIX.read_text("utf-8"))["tools"][0]
    assert list(tool["output_schema"]["properties"]) == SELECT
    assert tool["fixture_by_argument"] == "orderCode" and all(len(k) == 23 for k in tool["fixture_overrides"])


def test_the_workflow_reads_by_order_code_and_shows_the_note():
    st = _steps()
    assert st["s02d_get_carrier_delivery"]["params"] == {"order_code": "${lookup.order_code}"}
    lookup = next(d for d in st["s02c_carrier_lookup"]["params"]["derivations"] if d["as"] == "carrier_lookup")
    assert "provider_id" not in lookup["expr"] and "order_code" in lookup["expr"]
    lines = next(d for d in st["s03c_ticket_text"]["params"]["derivations"] if d["as"] == "order_lines")
    assert "car_note" in lines["expr"]


def test_a_newer_booking_than_rsa_is_not_compared():
    """Rà !970: the API reads the NEWEST booking; when its deliveryId is not the one RSA points at, the carrier
    status is not compared (Monitor checks by hand) instead of comparing the wrong delivery."""
    cfacts = next(d for d in _steps()["s02b_compare_facts"]["params"]["derivations"] if d["as"] == "cfacts")
    assert "map_value('deliveryId', m['cr'])" in cfacts["expr"] and "map_value('delivery_id', k)" in cfacts["expr"]
