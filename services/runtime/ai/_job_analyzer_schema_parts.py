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



#: ONE schema for a ``data_sources[]`` item, shared by EVERY tool that writes an analysis
#: (``job_analyzer.submit_analysis`` and the chat/refine ``submit_refined_analysis``).
#: Every consumer (``spec_inputs._is_generated_source``, ``intake_builder``,
#: ``team_compose``) honours ``role == "output"`` to keep a produced deliverable out of
#: the run-time inputs — so a writer whose schema cannot express ``role`` hands them a
#: report the user is then asked to UPLOAD (AD-5 E2E, 2026-10-18). Keep them on one dict.
DATA_SOURCE_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["name", "type", "description"],
    "properties": {
        "name": {"type": "string"},
        "type": {"type": "string", "enum": ["api", "file", "database"]},
        # role is OPTIONAL (not in `required`) for back-compat: old analyses and the mock
        # omit it and default to "input" in the consumer.
        "role": {
            "type": "string",
            "enum": ["input", "output"],
            "description": (
                "input = data the process CONSUMES (logged-in/fetched or uploaded). "
                "output = a deliverable the process PRODUCES (a result/report/export "
                "file handed to a person or a later phase). An output does NOT exist "
                "until the workflow runs, so it is NEVER fetched or uploaded as an input."
            ),
        },
        "access_method": {"type": "string"},
        **OUTPUT_INTENT_PROPERTIES,
        "description": {"type": "string"},
    },
}
