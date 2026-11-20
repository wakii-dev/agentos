"""Reusable JSON Schema definitions for browser recording steps and fetch config.

Stage 1 deliverable D0.1 — Worker Browser Recording (Phase A).
"""
from __future__ import annotations

#: A ``screenshot`` step's ``name`` (= ``replay.screenshot.NAME_PATTERN``, test-pinned).
SCREENSHOT_NAME_PATTERN = "^[a-z][a-z0-9-]{0,62}$"

#: One recorded selector (a step's ``selectors`` item; a ``screenshot`` ``mask`` item).
_SELECTOR_ITEM: dict = {
    "type": "object",
    "required": ["strategy", "value"],
    "properties": {
        "strategy": {
            "type": "string",
            "enum": ["data-testid", "aria-label", "role-name", "text", "css", "xpath"],
        },
        "value": {"type": "string"},
    },
}

RECORDED_STEP_SCHEMA: dict = {
    "type": "object",
    "required": ["seq", "action"],
    "properties": {
        "seq": {"type": "integer", "minimum": 0},
        "action": {
            "type": "string",
            "enum": ["navigate", "click", "input", "select", "wait", "download", "wait_manual", "new_page", "close_page", "hover", "__login_phase_end", "read_text",
                     "capture_page", "screenshot"],
        },
        "selectors": {"type": "array", "items": _SELECTOR_ITEM},
        "value": {"type": ["string", "null"]},
        "url": {"type": "string"},
        "filename_pattern": {"type": "string"},
        "timeout_seconds": {"type": "integer", "default": 30, "minimum": 1},
        "dynamic": {"type": "boolean", "default": False},
        "sensitive": {"type": "boolean", "default": False},
        "description_auto": {"type": "string"},
        "description_user": {"type": "string"},
        "page_index": {"type": "integer", "default": 0, "minimum": 0},
        # ``read_text`` (spec mcp-enablement R-8): the visible text of the selected element
        # is read back after a form submit and reported as this result field. Required on
        # a ``read_text`` step; the replay of a recorded action returns ``{field: text}``.
        "result_field": {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,63}$"},
        # ``capture_page`` (spec cowork-sheet-row-enrich H1): the replay saves the page's
        # HTML (``document.documentElement.outerHTML``) through the SAME download watcher
        # as ``download``; the server reads the numbers out of it with a page-reader
        # profile. Needs no selector. ``filename`` names the saved file (the extension
        # defaults it to ``page.html``) — a bare name: no separator, no leading dot.
        "filename": {"type": "string", "minLength": 1, "maxLength": 200,
                     "pattern": "^(?!\\.)[^/\\\\]+$"},
        # R-13 / AD-R13-1: the recorder's explicit "this step submits the form" marker (a
        # click on a submit-type control, or the default button an Enter in a form field
        # activates). A marked step after filling begins is state-changing: the machine
        # pauses for a signed confirmation before the EARLIEST state-changing step
        # (TD-0675, ``devices/write_commit_point.commit_point``).
        "submits": {"type": "boolean", "default": False},
        # TD-0675 (B 2026-10-21): set by the recorder on an ``input``/``select`` after
        # which the main frame committed a new document (a postback — the SAME url
        # included) before the next step was recorded. Such a field is itself a
        # state-changing step: the machine pauses before it
        # (``devices/write_commit_point.is_state_changing``).
        "navigates": {"type": "boolean", "default": False},
        # ``screenshot`` (spec recording-screenshot-evidence R-1): a PASSIVE step — the
        # server replay stores a PNG of the page and returns its ``minio://`` ref
        # (``replay/screenshot.py``). ``name`` = the image's slug (``<name>.png``; unique
        # per recording, checked on save + replay), ``scope`` = what is captured (absent ⇒
        # ``full_page``; ``element`` uses ``selectors``), ``mask`` = selectors covered by a
        # solid block. ``name`` is only constrained on a ``screenshot`` step.
        "name": {"type": "string"},
        "scope": {"type": "string", "enum": ["viewport", "full_page", "element"]},
        "mask": {"type": "array", "items": _SELECTOR_ITEM},
    },
    "allOf": [
        {"if": {"properties": {"action": {"const": "read_text"}}, "required": ["action"]},
         "then": {"required": ["result_field", "selectors"]}},
        {"if": {"properties": {"action": {"const": "screenshot"}}, "required": ["action"]},
         "then": {"required": ["name"],
                  "properties": {"name": {"pattern": SCREENSHOT_NAME_PATTERN}}}},
        {"if": {"properties": {"action": {"const": "screenshot"},
                               "scope": {"const": "element"}},
                "required": ["action", "scope"]},
         "then": {"required": ["selectors"], "properties": {"selectors": {"minItems": 1}}}},
    ],
}


def duplicate_screenshot_names(steps: list) -> list[str]:
    """Names used by more than one ``screenshot`` step (R-1: unique per recording — JSON
    Schema cannot say it, so a save path checks this beside ``RECORDED_STEPS_ARRAY_SCHEMA``)."""
    seen: set[str] = set()
    dup: list[str] = []
    for step in steps or []:
        if isinstance(step, dict) and step.get("action") == "screenshot":
            name = step.get("name")
            if name in seen and name not in dup:
                dup.append(name)
            seen.add(name)
    return dup

RECORDED_STEPS_ARRAY_SCHEMA: dict = {
    "type": "array",
    "items": RECORDED_STEP_SCHEMA,
}

FETCH_RECORDED_CONFIG_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "access_method": {
            "type": "string",
            # ``device_recording`` = the same taught recording, replayed in the person's
            # own browser through the Edge Gateway (spec tax-reconciliation-onboarding
            # R-5) instead of a server-side browser.
            "enum": ["browser_recording", "device_recording", "manual_steps", "rest_api"],
        },
        "recording_id": {"type": "string"},
        "dynamic_params": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
        "session_phase_end": {"type": "integer", "minimum": 0},
        # Name of the file a ``device_recording`` step downloads (e.g. ``bang-ke.xlsx``);
        # its suffix is the reader's format hint (``device_download.py``).
        "filename": {"type": "string", "minLength": 1, "maxLength": 200},
        "output": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["file", "json"]},
                "save_to": {"type": "string", "enum": ["minio", "return"]},
            },
        },
    },
}
