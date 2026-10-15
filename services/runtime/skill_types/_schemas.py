"""Reusable JSON Schema definitions for browser recording steps and fetch config.

Stage 1 deliverable D0.1 — Worker Browser Recording (Phase A).
"""
from __future__ import annotations

RECORDED_STEP_SCHEMA: dict = {
    "type": "object",
    "required": ["seq", "action"],
    "properties": {
        "seq": {"type": "integer", "minimum": 0},
        "action": {
            "type": "string",
            "enum": ["navigate", "click", "input", "select", "wait", "download", "wait_manual", "new_page", "close_page", "hover", "__login_phase_end"],
        },
        "selectors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["strategy", "value"],
                "properties": {
                    "strategy": {
                        "type": "string",
                        "enum": ["data-testid", "aria-label", "role-name", "text", "css", "xpath"],
                    },
                    "value": {"type": "string"},
                },
            },
        },
        "value": {"type": ["string", "null"]},
        "url": {"type": "string"},
        "filename_pattern": {"type": "string"},
        "timeout_seconds": {"type": "integer", "default": 30, "minimum": 1},
        "dynamic": {"type": "boolean", "default": False},
        "sensitive": {"type": "boolean", "default": False},
        "description_auto": {"type": "string"},
        "description_user": {"type": "string"},
        "page_index": {"type": "integer", "default": 0, "minimum": 0},
    },
}

RECORDED_STEPS_ARRAY_SCHEMA: dict = {
    "type": "array",
    "items": RECORDED_STEP_SCHEMA,
}

FETCH_RECORDED_CONFIG_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "access_method": {
            "type": "string",
            "enum": ["browser_recording", "manual_steps", "rest_api"],
        },
        "recording_id": {"type": "string"},
        "dynamic_params": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
        "session_phase_end": {"type": "integer", "minimum": 0},
        "output": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["file", "json"]},
                "save_to": {"type": "string", "enum": ["minio", "return"]},
            },
        },
    },
}
