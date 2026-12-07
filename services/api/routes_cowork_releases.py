"""``/cowork/releases`` — latest RAI Cowork version + download link from App Center.

Spec ``cowork-appcenter-distribution`` R-4/R-5 (§Design 3). App Center is the only
source; this module maps HTTP to ``_cowork_appcenter`` and back, nothing else.

No ``/api`` prefix on the decorators: the ingress rewrites ``/api(/|$)(.*)`` to
``/$2`` (rules P3.3). Both routes are default-DENY behind ``devices.link`` — the same
self-service permission the Devices page (where the download card lives) and the
Cowork host already hold.

Errors keep the platform's ``{"detail": …}`` envelope (api-contract §4) with a
machine-readable ``detail.code`` so the Portal and the app can branch without reading
prose: 400 ``cowork_release_bad_platform`` / ``cowork_release_bad_version_id`` ·
409 ``cowork_release_version_not_latest`` (link asked for a version that is no longer
the latest) · 503 ``cowork_release_not_configured`` · 502 ``cowork_release_source_failed`` /
``cowork_release_link_rejected``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from . import _cowork_appcenter as appcenter
from ._device_permissions import DEVICES_LINK
from .auth import Principal, require_permission

logger = logging.getLogger("agentos.api.routes_cowork_releases")

router = APIRouter(tags=["cowork-releases"])

_SEMVER_PATTERN = r"^\d{1,9}\.\d{1,9}\.\d{1,9}$"


def _http_error(exc: appcenter.CoworkReleaseError) -> HTTPException:
    if exc.status >= 500:
        logger.warning("cowork releases: %s (%s)", exc.code, exc.message)
    return HTTPException(exc.status, detail={"code": exc.code, "message": exc.message},
                         headers={"Cache-Control": "no-store"})


@router.get("/cowork/releases/latest")
async def cowork_release_latest(
    response: Response,
    platform: str = Query(..., max_length=16),
    current_version: str | None = Query(None, pattern=_SEMVER_PATTERN),
    current_code: int | None = Query(None, ge=0, le=2_147_483_647),
    _p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """The newest version App Center holds for ``platform`` and whether the caller's
    build (``current_code``, else ``current_version``) is older than it."""
    try:
        target = appcenter.resolve_target(platform)
        latest = await appcenter.fetch_latest(
            target, current_version=current_version, current_code=current_code)
        available = appcenter.update_available(
            latest, current_version=current_version, current_code=current_code)
    except appcenter.CoworkReleaseError as exc:
        raise _http_error(exc) from exc
    response.headers["Cache-Control"] = "private, max-age=0"
    return {
        "platform": platform,
        "version_id": latest.version_id if latest else None,
        "version": latest.version if latest else None,
        "version_code": latest.version_code if latest else None,
        "release_notes": latest.release_notes if latest else None,
        "is_force": bool(latest and latest.is_force),
        "show_popup": appcenter.show_popup(latest),
        "update_available": available,
    }


@router.get("/cowork/releases/{version_id}/download-link")
async def cowork_release_download_link(
    version_id: str,
    response: Response,
    platform: str = Query(..., max_length=16),
    _p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """A freshly signed download link for ``version_id`` — fetched on click, never
    cached (``Cache-Control: no-store``), never logged."""
    try:
        appcenter.validate_version_id(version_id)
        target = appcenter.resolve_target(platform)
        url = await appcenter.fetch_download_link(target, version_id)
    except appcenter.CoworkReleaseError as exc:
        raise _http_error(exc) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"url": url}
