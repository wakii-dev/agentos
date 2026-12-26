"""TENANT — composite identity 4 tầng (tk_22a7848e3a / D1, PLAN v2.1 mục 0).

Mapping chốt bởi B: client_id = org_id (1 client = 1 org = NDA boundary).
Composite: (client_id=org_id, project_id=repo, bot_id=orca session, room_id).

Mọi endpoint tenant-scoped dùng `tenant_scope` để trả composite + mọi query
filter theo org_id — DENY chéo-tenant là 403/empty, không bao giờ ghép."""
from __future__ import annotations

from typing import Any


def tenant_of(org_id: str) -> str:
    """client_id ≡ org_id (mapping chốt B 26/12) — hàm nhận diện 1 chỗ để
    nếu sau này client tách khỏi org thì chỉ sửa đây."""
    return org_id


def composite(org_id: str, project_id: str | None = None,
              bot_id: str | None = None, room_id: str | None = None) -> dict[str, Any]:
    """Composite identity 4 tầng cho response/API."""
    return {
        "clientId": tenant_of(org_id),
        "projectId": project_id,
        "botId": bot_id,
        "roomId": room_id,
    }


class CrossTenantDenied(PermissionError):
    """(D1) DENY chéo-tenant — caller chuyển thành 403/empty."""


def tenant_scope(request_org_id: str, claims_org: str | None = None,
                 project_id: str | None = None, bot_id: str | None = None,
                 room_id: str | None = None) -> dict[str, Any]:
    """Assert requester đúng tenant + trả composite. DENY khi lệch tenant."""
    if claims_org is not None and claims_org != request_org_id:
        raise CrossTenantDenied(f"cross-tenant DENY: {claims_org} != {request_org_id}")
    return composite(request_org_id, project_id, bot_id, room_id)
