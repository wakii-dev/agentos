"""The story shape of a work-intake ticket — the ONE owner (spec work-intake R-5).

:data:`STORY_SCHEMA` is what the server validates against (``story.validate_story``) AND
what is published as ``contracts/schemas/work-intake-story.schema.json`` by
``scripts/contracts/dump-owned.py`` (``make contracts-check`` fails when the two drift);
``contracts/openapi/agentos-core.yaml`` restates it as ``WorkIntakeStory`` (+ the
``$defs`` below), pinned equal by ``scripts/ci/tests/test_work_intake_contract.py``. The
Portal types come from the generated client — no second copy of the field names.

The closed vocabularies of the form live here too, because the schema is rendered from
them: step place (:data:`WHERE`, also ``GET /work-intake/settings`` ``where_vocab``),
e-mail mode, volume unit, run mode, and the 9 checklist keys.

STDLIB ONLY: ``dump-owned.py`` loads this file by path in the contracts toolchain venv.
"""
from __future__ import annotations

from typing import Any

#: Step place id → the label of the form (P:299, select "Làm ở đâu?"), in form order.
WHERE: dict[str, str] = {
    "internal_system": "Hệ thống nội bộ",
    "external_website": "Trang web bên ngoài",
    "excel_file": "File Excel",
    "shared_file": "File dùng chung (Google Sheet, OneDrive)",
    "email": "Email",
    "report_dashboard": "Báo cáo, dashboard",
    "marketplace_social": "Sàn TMĐT, mạng xã hội",
    "mobile_app": "Ứng dụng trên điện thoại",
    "pdf_document": "Tài liệu PDF",
    "paper_notebook": "Giấy, sổ tay",
    "other": "Khác",
}
#: The "other place" id ("Khác"): its typed ``system_name`` replaces the label (P:417).
WHERE_OTHER = "other"

#: Volume unit → (word of the form, runs per month) — P:368 ``PER``.
PER: dict[str, tuple[str, int]] = {"day": ("ngày", 26), "week": ("tuần", 4),
                                   "month": ("tháng", 1)}
#: Run mode → (chip label, whether the chip asks for a detail) — P:398 ``RUN``.
RUN_MODES: dict[str, tuple[str, bool]] = {
    "schedule": ("Tự động theo lịch", True),
    "on_new_data": ("Tự động khi có dữ liệu mới", True),
    "manual": ("Tôi bấm chạy khi cần (thủ công)", False),
    "other": ("Khác", True),
}
#: How an e-mail step uses e-mail (the "Email" chips of the WD table, P:300).
EMAIL_MODES: dict[str, str] = {"one_way": "Chỉ gửi đi (1 chiều)",
                               "two_way": "Gửi và nhận thư trả lời (2 chiều)"}
#: The 9 checklist items (NEED_ALL, P:290), in rail order (``story.checklist``).
CHECKLIST_KEYS: tuple[str, ...] = ("title", "steps", "input_files", "volume_count",
                                   "volume_minutes", "run_mode", "recipient", "pic",
                                   "go_live")

MAX_STEPS = 20
MAX_ACTIONS = 20
MAX_ACTION = 300
MAX_LINK = 2000
#: A step key: the stable id of a story step (attachments and notes refer to it).
STEP_KEY_PATTERN = "^[A-Za-z0-9_-]{1,64}$"

_TEXT = {"type": ["string", "null"], "maxLength": 300}
_NAME = {"type": ["string", "null"], "maxLength": 200}
_COUNT = {"type": ["number", "null"], "minimum": 0, "maximum": 100000}


def _nullable(name: str) -> dict[str, Any]:
    return {"oneOf": [{"$ref": f"#/$defs/{name}"}, {"type": "null"}]}


#: The story shape (spec §Design "story"). Every key optional: a draft fills it in step
#: by step; completeness is ``story.checklist``, not the schema.
STORY_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://agentos/contracts/work-intake-story.schema.json",
    "title": "WorkIntakeStory",
    "description": (
        "The structured story of a work-intake ticket (spec work-intake R-5): steps, pain, "
        "volume, run mode, go-live, recipient, pic_name / teacher_name as typed names "
        "(never accounts), pii_attested, extra. Closed shape (unknown key => 422); every "
        "key optional (completeness is the checklist, not the schema); an empty object for "
        "a new draft. OWNER: services/runtime/work_intake/story_schema.py (published by "
        "scripts/contracts/dump-owned.py; do not edit the JSON by hand). Stored redacted."),
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "steps": {"type": "array", "maxItems": MAX_STEPS,
                  "items": {"$ref": "#/$defs/WorkIntakeStoryStep"}},
        "pain": {"type": ["string", "null"], "maxLength": 1000,
                 "description": "The step that most often goes wrong or takes longest."},
        "volume": {"$ref": "#/$defs/WorkIntakeStoryVolume"},
        "run_mode": {"$ref": "#/$defs/WorkIntakeStoryRunMode"},
        "go_live": {"$ref": "#/$defs/WorkIntakeStoryGoLive"},
        "recipient": {**_TEXT, "description": "Who receives the result."},
        "pic_name": {**_NAME, "description": "Person in charge, as typed (not an account)."},
        "teacher_name": {**_NAME, "description": "Who will teach the job, as typed (not an "
                                                 "account)."},
        "pii_attested": {"type": "boolean",
                         "description": "The submitter confirms customer data in the sample "
                                        "files is masked (required before submit)."},
        "extra": {"type": ["string", "null"], "maxLength": 4000},
    },
    "$defs": {
        "WorkIntakeStoryStep": {
            "title": "WorkIntakeStoryStep",
            "description": "One step of the job. `key` is its stable id (attachments and "
                           "missing-file notes refer to it); unique within the story.",
            "type": "object", "additionalProperties": False, "required": ["key"],
            "properties": {
                "key": {"type": "string", "pattern": STEP_KEY_PATTERN},
                "where": _nullable("WorkIntakeStepWhere"),
                "system_name": {**_NAME, "description": "Name of the system / site / file; "
                                                        "for where=other the place itself."},
                "access_link": {"type": ["string", "null"], "maxLength": MAX_LINK,
                                "description": "http(s) link, no user-info; never fetched."},
                "email_mode": _nullable("WorkIntakeStepEmailMode"),
                "actions": {"type": "array", "maxItems": MAX_ACTIONS,
                            "items": {"type": "string", "maxLength": MAX_ACTION}},
                "have_after": {**_TEXT, "description": "What the person has in hand when "
                                                       "the step is done."},
            },
        },
        "WorkIntakeStepWhere": {
            "title": "WorkIntakeStepWhere",
            "description": "Where a step is done (the 11 places of the form, in form order). "
                           "`other` is the fixed value of 'Khác': the typed system_name "
                           "names the place.",
            "type": "string", "enum": list(WHERE),
        },
        "WorkIntakeStepEmailMode": {
            "title": "WorkIntakeStepEmailMode",
            "description": "For an e-mail step: one_way = only sends; two_way = sends and "
                           "reads the replies.",
            "type": "string", "enum": list(EMAIL_MODES),
        },
        "WorkIntakeStoryVolume": {
            "title": "WorkIntakeStoryVolume",
            "description": "n times per day|week|month, `minutes` each; hours per month = "
                           "n x minutes x {day 26, week 4, month 1} / 60 (computed, never "
                           "stored).",
            "type": "object", "additionalProperties": False,
            "properties": {"n": _COUNT, "per": _nullable("WorkIntakeVolumePer"),
                           "minutes": _COUNT},
        },
        "WorkIntakeVolumePer": {
            "title": "WorkIntakeVolumePer", "type": "string", "enum": list(PER),
        },
        "WorkIntakeStoryRunMode": {
            "title": "WorkIntakeStoryRunMode",
            "description": "How the job should run; `detail` = the schedule / condition "
                           "(not used by manual).",
            "type": "object", "additionalProperties": False,
            "properties": {"kind": _nullable("WorkIntakeRunModeKind"), "detail": _TEXT},
        },
        "WorkIntakeRunModeKind": {
            "title": "WorkIntakeRunModeKind", "type": "string", "enum": list(RUN_MODES),
        },
        "WorkIntakeStoryGoLive": {
            "title": "WorkIntakeStoryGoLive",
            "description": "Wanted go-live date (YYYY-MM-DD; required only in the office "
                           "mode) and why.",
            "type": "object", "additionalProperties": False,
            "properties": {"date": {"type": ["string", "null"]}, "why": _TEXT},
        },
        "WorkIntakeChecklistKey": {
            "title": "WorkIntakeChecklistKey",
            "description": "The 9 completeness items, in rail order (go_live is required "
                           "only in the office mode).",
            "type": "string", "enum": list(CHECKLIST_KEYS),
        },
    },
}


def story_schema() -> dict[str, Any]:
    """The published document (``dump-owned.py``) — the same object the server uses."""
    return STORY_SCHEMA


__all__ = [
    "CHECKLIST_KEYS", "EMAIL_MODES", "MAX_ACTION", "MAX_ACTIONS", "MAX_LINK", "MAX_STEPS",
    "PER", "RUN_MODES", "STEP_KEY_PATTERN", "STORY_SCHEMA", "WHERE", "WHERE_OTHER",
    "story_schema",
]
