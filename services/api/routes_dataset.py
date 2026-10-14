"""Dataset config-time verify endpoint (spec dataset-persist-activity DT-7).

Thin lane: exposes the pure ``validate_dataset_sample`` verifier so the dataset_sink
config form can 2-way verify a sample frame against the persist config BEFORE activation
(natural_key unique/non-null, business_date parses, column signature). Auth-required
(deny-by-default). No side effects — pure validation.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .auth import Principal, current_principal, require_permission, tenant_of
from services.runtime.dataset_sample_validate import validate_dataset_sample

logger = logging.getLogger("agentops.api.routes_dataset")

router = APIRouter(prefix="/v1/datasets", tags=["datasets"])


class DatasetCatalogItem(BaseModel):
    dataset_id: str
    portal: str
    columns_raw: list[str]


class DatasetCatalogResponse(BaseModel):
    datasets: list[DatasetCatalogItem]


def _get_store():
    """Late import keeps the route importable while app.py assembles routers."""
    from .app import get_store
    return get_store()


@router.get("/catalog", response_model=DatasetCatalogResponse)
async def list_dataset_catalog(
    p: Principal = Depends(require_permission("datasets.raw_read")),
) -> DatasetCatalogResponse:
    """List selectable datasets for exactly the authenticated principal's tenant.

    Tenant is server-authoritative and deliberately absent from both request and
    response. The endpoint exposes picker metadata only, never policy/owner/raw rows.
    """
    tenant = tenant_of(p)
    store = _get_store()
    with store._conn() as conn:
        from services.runtime.activities._db_read import use_domain_reader_role
        use_domain_reader_role(conn, store)
        try:
            rows = store._fetchall(conn,
                "SELECT dataset_id, portal, columns_raw FROM domain.dataset_catalog "
                "WHERE tenant = ? ORDER BY portal, dataset_id", (tenant,))
        finally:
            store._exec(conn, "RESET ROLE")
    return DatasetCatalogResponse(datasets=[
        DatasetCatalogItem(
            dataset_id=str(row["dataset_id"]),
            portal=str(row["portal"]),
            columns_raw=list(row.get("columns_raw") or []),
        )
        for row in rows
    ])


class DatasetSampleValidateBody(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    natural_key: list[str] = Field(default_factory=list)
    business_date_field: str | None = None
    business_date_param: str | None = None
    date_format: str | None = None
    timezone: str = "Asia/Ho_Chi_Minh"


@router.post("/validate-sample")
async def validate_sample(
    body: DatasetSampleValidateBody, p: Principal = Depends(current_principal)
) -> dict:
    """Config-time 2-way verify of a dataset_sink config against a sample frame.

    Returns ``{ok, issues, column_signature, columns}`` — see
    ``validate_dataset_sample``. Pure/deterministic; no persistence.
    """
    return validate_dataset_sample(
        body.rows,
        natural_key=body.natural_key,
        business_date_field=body.business_date_field,
        business_date_param=body.business_date_param,
        date_format=body.date_format,
        timezone=body.timezone,
    )
