"""Marketplace API routes — WS 4.2."""
from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from services.api.auth import Principal, current_principal, tenant_of
from services.api.errors import canonical_errors, workflow_problem
from services.time_utils import utc_now_iso
from .marketplace_store import MarketplaceStore, get_store

logger = logging.getLogger(__name__)
# No ``/api`` in the prefix: the ingress strips it (rules §5.6, TD-0561).
router = APIRouter(prefix="/marketplace", tags=["marketplace"])


def _listing_or_404(store: Any, listing_id: str) -> dict[str, Any]:
    """The listing, or the canonical ``LISTING_NOT_FOUND`` problem (one place for every
    route that names a listing — #1703)."""
    listing = store.get_listing(listing_id)
    if not listing:
        raise workflow_problem(
            "LISTING_NOT_FOUND",
            detail="Không tìm thấy mẫu này — có thể đã bị thu hồi.",
            detail_en="This template was not found — it may have been withdrawn.",
            resolution="Quay lại danh sách mẫu và chọn một mẫu khác.",
            resolution_en="Go back to the template list and pick another one.",
            scope="marketplace_listing", phase="read", resource_id=listing_id,
            phase_label="Mở mẫu", phase_label_en="Open template",
        )
    return listing


class PublishRequest(BaseModel):
    pack_id: str
    version: str
    name: str
    description: str = ""
    vertical: str
    region_code: str = "vn"
    pricing_model: str = "free"
    price: float = 0.0


class InstallRequest(BaseModel):
    version: str | None = None
    config_overrides: dict[str, Any] = Field(default_factory=dict)


class ReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = ""


@router.get("/listings")
async def list_listings(
    vertical: str | None = None, pricing_model: str | None = None,
    min_rating: float | None = None, search: str | None = None,
    status: str = "published", limit: int = Query(default=50, le=100), offset: int = 0,
    store: MarketplaceStore = Depends(get_store), _p: Principal = Depends(current_principal),
) -> dict[str, Any]:
    results = store.list_listings(vertical=vertical, pricing_model=pricing_model, min_rating=min_rating, search=search, status=status, limit=limit, offset=offset)
    return {"listings": results, "count": len(results)}


@router.get("/listings/{listing_id}")
@canonical_errors("LISTING_NOT_FOUND")
async def get_listing(listing_id: str, store: MarketplaceStore = Depends(get_store), _p: Principal = Depends(current_principal)) -> dict[str, Any]:
    listing = _listing_or_404(store, listing_id)
    reviews = store.get_reviews(listing_id)
    return {**listing, "reviews": reviews}


@router.post("/listings", status_code=201)
async def publish_listing(req: PublishRequest, store: MarketplaceStore = Depends(get_store), p: Principal = Depends(current_principal)) -> dict[str, Any]:
    listing = {
        "id": str(uuid.uuid4()), "publisher_id": p.username, "pack_id": req.pack_id,
        "version": req.version, "name": req.name, "description": req.description,
        "vertical": req.vertical, "region_code": req.region_code,
        "pricing_model": req.pricing_model, "price": req.price,
        "status": "pending_review", "ratings_avg": 0, "ratings_count": 0,
        "install_count": 0, "fpt_verified": False,
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
    }
    store.create_listing(listing)
    return listing


@router.post("/listings/{listing_id}/install", status_code=201)
@canonical_errors("LISTING_NOT_FOUND")
async def install_listing(listing_id: str, req: InstallRequest, store: MarketplaceStore = Depends(get_store), p: Principal = Depends(current_principal)) -> dict[str, Any]:
    listing = _listing_or_404(store, listing_id)
    if listing["status"] != "published":
        raise HTTPException(400, "Listing not published")
    tenant_id = tenant_of(p)  # fail-closed: installs are tenant-scoped (NOT NULL in Pg)
    if store.get_install(tenant_id, listing_id):
        raise HTTPException(409, "Already installed")
    install = {"id": str(uuid.uuid4()), "tenant_id": tenant_id, "listing_id": listing_id, "version": req.version or listing["version"], "installed_at": utc_now_iso(), "config_overrides": req.config_overrides, "auto_update": True}
    store.create_install(install)
    store.increment_install_count(listing_id)
    return install


@router.post("/listings/{listing_id}/review", status_code=201)
@canonical_errors("LISTING_NOT_FOUND")
async def review_listing(listing_id: str, req: ReviewRequest, store: MarketplaceStore = Depends(get_store), p: Principal = Depends(current_principal)) -> dict[str, Any]:
    _listing_or_404(store, listing_id)
    tenant_id = tenant_of(p)  # fail-closed: reviews are tenant-scoped (NOT NULL in Pg)
    if not store.get_install(tenant_id, listing_id):
        raise HTTPException(403, "Must install before reviewing")
    if store.get_review(tenant_id, listing_id):
        raise HTTPException(409, "Already reviewed")
    review = {"id": str(uuid.uuid4()), "listing_id": listing_id, "tenant_id": tenant_id, "rating": req.rating, "comment": req.comment, "created_at": utc_now_iso()}
    store.create_review(review)
    store.update_ratings(listing_id)
    return review


@router.get("/discovery")
async def discovery(store: MarketplaceStore = Depends(get_store), _p: Principal = Depends(current_principal)) -> dict[str, Any]:
    all_listings = store.list_listings(status="published", limit=200, offset=0)
    all_installs = store.list_all_installs()
    from services.runtime.marketplace.discovery import get_featured, get_top_rated, get_trending
    return {"featured": get_featured(all_listings), "top_rated": get_top_rated(all_listings), "trending": get_trending(all_listings, all_installs)}


@router.post("/admin/listings/{listing_id}/verify", status_code=200)
@canonical_errors("LISTING_NOT_FOUND")
async def verify_listing(listing_id: str, store: MarketplaceStore = Depends(get_store), p: Principal = Depends(current_principal)) -> dict[str, Any]:
    if not p.is_admin:
        raise HTTPException(403, "Admin role required")
    _listing_or_404(store, listing_id)
    store.set_verified(listing_id, True, p.username)
    return {"listing_id": listing_id, "fpt_verified": True, "verified_by": p.username}


@router.delete("/admin/listings/{listing_id}/verify", status_code=200)
@canonical_errors("LISTING_NOT_FOUND")
async def revoke_verification(listing_id: str, store: MarketplaceStore = Depends(get_store), p: Principal = Depends(current_principal)) -> dict[str, Any]:
    if not p.is_admin:
        raise HTTPException(403, "Admin role required")
    _listing_or_404(store, listing_id)
    store.set_verified(listing_id, False, p.username)
    return {"listing_id": listing_id, "fpt_verified": False, "revoked_by": p.username}
