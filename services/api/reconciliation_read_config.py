"""Environment-backed bounds for the ER-2 reconciliation read endpoint."""
from pydantic import Field
from pydantic_settings import BaseSettings


class ReconciliationReadSettings(BaseSettings):
    page_size_max: int = Field(
        default=200, ge=1, le=1000,
        validation_alias="AGENTOPS_RECONCILIATION_PAGE_SIZE_MAX",
    )
    inline_max_rows: int = Field(
        default=1_000, ge=0, le=100_000,
        validation_alias="AGENTOPS_RECONCILIATION_INLINE_MAX_ROWS",
    )


settings = ReconciliationReadSettings()
