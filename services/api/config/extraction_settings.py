"""Environment-backed limits for structured field extraction."""
try:
    from pydantic_settings import BaseSettings
    from pydantic import Field
except ImportError:  # pragma: no cover
    BaseSettings = object  # type: ignore
    def Field(**kw):  # type: ignore
        return kw.get("default")


class ExtractionSettings(BaseSettings):  # type: ignore[misc]
    # Generic passthrough-object ceiling. Kept in this focused settings mixin so
    # the already oversized config.py remains a facade rather than growing again.
    doc_limit_binary_bytes: int = Field(
        default=512 * 1024 * 1024,
        validation_alias="AGENTOS_DOC_LIMIT_BINARY_BYTES",
    )
    extract_max_input_tokens: int = Field(default=50_000, validation_alias="AGENTOS_EXTRACT_MAX_INPUT_TOKENS")
    extract_max_output_tokens: int = Field(default=4_096, validation_alias="AGENTOS_EXTRACT_MAX_OUTPUT_TOKENS")
    # #3082 (spec ams-w1-stable-rule-detect OQ-2): days a remembered extract answer is
    # served for a byte-identical model input; 0 turns the memo off everywhere.
    extract_memo_ttl_days: int = Field(default=30, validation_alias="AGENTOS_EXTRACT_MEMO_TTL_DAYS")
    extract_max_fields: int = Field(default=50, validation_alias="AGENTOS_EXTRACT_MAX_FIELDS")
    extract_max_field_name_chars: int = Field(default=128, validation_alias="AGENTOS_EXTRACT_MAX_FIELD_NAME_CHARS")
    extract_max_instruction_chars: int = Field(default=500, validation_alias="AGENTOS_EXTRACT_MAX_INSTRUCTION_CHARS")
