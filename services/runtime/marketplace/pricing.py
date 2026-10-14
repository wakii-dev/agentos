"""Marketplace pricing models — WS 4.2.

5 models: free, one_time, subscription, usage, revenue_share.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Protocol


class PricingModel(Protocol):
    def calculate_charge(self, install: dict[str, Any], period: str, usage_metrics: dict[str, Any]) -> Decimal: ...


class FreePricing:
    def calculate_charge(self, install: dict[str, Any], period: str, usage_metrics: dict[str, Any]) -> Decimal:
        return Decimal("0")


class OneTimePricing:
    def calculate_charge(self, install: dict[str, Any], period: str, usage_metrics: dict[str, Any]) -> Decimal:
        if install.get("charged"):
            return Decimal("0")
        return Decimal(str(install.get("price", "0")))


class SubscriptionPricing:
    def calculate_charge(self, install: dict[str, Any], period: str, usage_metrics: dict[str, Any]) -> Decimal:
        return Decimal(str(install.get("price", "0")))


class UsagePricing:
    def calculate_charge(self, install: dict[str, Any], period: str, usage_metrics: dict[str, Any]) -> Decimal:
        price_per_unit = Decimal(str(install.get("price", "0")))
        units = Decimal(str(usage_metrics.get("units", "0")))
        return price_per_unit * units


class RevenueSharePricing:
    def calculate_charge(self, install: dict[str, Any], period: str, usage_metrics: dict[str, Any]) -> Decimal:
        share_pct = Decimal(str(install.get("price", "10")))
        revenue = Decimal(str(usage_metrics.get("revenue", "0")))
        return (share_pct / Decimal("100")) * revenue


PRICING_MODELS: dict[str, PricingModel] = {
    "free": FreePricing(),
    "one_time": OneTimePricing(),
    "subscription": SubscriptionPricing(),
    "usage": UsagePricing(),
    "revenue_share": RevenueSharePricing(),
}


def get_pricing_model(model_name: str) -> PricingModel:
    if model_name not in PRICING_MODELS:
        raise ValueError(f"Unknown pricing model: {model_name}")
    return PRICING_MODELS[model_name]
