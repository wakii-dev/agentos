"""Router stub for `routes_mcp_credentials` (digital-worker-factory Stage 0C/R1).

Pre-registered by the orchestrator in ``_app_bootstrap.register_v3_routers`` so
parallel slices never edit the bootstrap at the same time; the owning slice fills
the routes (deny-by-default auth, no ``/api`` prefix — rules §5.6).
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
