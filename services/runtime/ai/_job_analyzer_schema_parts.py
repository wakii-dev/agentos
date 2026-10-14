"""Reusable JSON-schema fragments for requirement analysis."""

from typing import Any


OUTPUT_INTENT_PROPERTIES: dict[str, dict[str, Any]] = {
    # Keep format open-ended: unsupported requests must reach Propose unchanged.
    "format": {"type": "string"},
    "channel": {
        "type": "string", "enum": ["inline", "download"],
        "description": "Output delivery only. Omit for input sources, including uploaded files.",
    },
    "filename": {"type": "string"},
    "language": {"type": "string", "enum": ["vi", "en"]},
}

