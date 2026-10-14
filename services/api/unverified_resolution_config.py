"""Validated, fail-safe bounds for the ER-3 resolution API."""
from pydantic import Field
from pydantic_settings import BaseSettings


class UnverifiedResolutionSettings(BaseSettings):
    questions_per_run_max: int = Field(default=200, ge=1, le=200,
                                          validation_alias="AGENTOPS_UNVERIFIED_QUESTIONS_RUN_MAX")
    page_size_max: int = Field(default=100, ge=1, le=500,
                               validation_alias="AGENTOPS_UNVERIFIED_PAGE_SIZE_MAX")
    answers_per_batch_max: int = Field(default=50, ge=1, le=500,
                                      validation_alias="AGENTOPS_UNVERIFIED_ANSWERS_BATCH_MAX")
    post_rate_per_minute: int = Field(default=30, ge=1, le=10_000,
                                      validation_alias="AGENTOPS_UNVERIFIED_POST_RATE_RPM")
    post_rate_burst: int = Field(default=5, ge=0, le=1_000,
                                 validation_alias="AGENTOPS_UNVERIFIED_POST_RATE_BURST")
    resolution_attempts_max: int = Field(default=3, ge=1, le=20,
                                         validation_alias="AGENTOPS_UNVERIFIED_ATTEMPTS_MAX")
    resolution_concurrency_max: int = Field(default=1, ge=1, le=10,
                                            validation_alias="AGENTOPS_UNVERIFIED_CONCURRENCY_MAX")
    idempotency_window_seconds: int = Field(
        default=86_400, ge=60, le=2_592_000,
        validation_alias="AGENTOPS_UNVERIFIED_IDEMPOTENCY_WINDOW_SECONDS",
    )


settings = UnverifiedResolutionSettings()
