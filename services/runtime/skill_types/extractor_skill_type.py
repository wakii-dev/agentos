"""Registration payload for the structured-field extractor skill_type."""


def register_extractor(register, delegation_level) -> None:
    register(
        "extractor",
        display_name="Trích xuất trường dữ liệu",
        description="Đọc một tài liệu văn bản và điền JSON theo các trường do người dùng cấu hình",
        delegation_level=delegation_level,
        execution_mode="llm",
        category="transform",
        config_schema={
            "type": "object",
            "required": ["fields"],
            "properties": {"fields": {
                "type": "array", "minItems": 1,
                "items": {
                    "type": "object", "required": ["name", "type", "instruction"],
                    "properties": {
                        "name": {"type": "string", "maxLength": 128},
                        "label": {"type": "string"},
                        "type": {"type": "string", "enum": ["string", "number", "integer", "boolean",
                                                            "date", "datetime", "enum", "code"]},
                        # maxLength mirrors the Settings default (extract_max_*), which is the
                        # operational SoT enforced at build/execute; kept in lock-step with the
                        # params_extract JSON schema so the three gates agree.
                        "instruction": {"type": "string", "maxLength": 500},
                        "options": {"type": "array", "minItems": 1, "uniqueItems": True,
                                    "items": {"type": "string", "minLength": 1}},
                        "cross_check": {"type": "boolean"},
                        "pattern": {"type": "string", "minLength": 1, "maxLength": 200},
                    },
                    "additionalProperties": False,
                },
            }},
            "additionalProperties": False,
        },
        input_schema={"type": "object", "properties": {"content_kind": {"const": "document"}}},
        output_schema={
            "type": "object", "required": ["data", "evidence"],
            "properties": {"data": {"type": "object"}, "evidence": {"type": "object"}},
        },
    )
