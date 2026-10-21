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
        "access_method": {
            "type": "string",
            "description": (
                "How an input is read. upload = the operator uploads a file; api = a REST "
                "endpoint; portal = a web UI replayed by the server; device_recording = the "
                "person's OWN browser on their machine replays a recording made in Cowork "
                "(open a website, log in — captcha allowed — and download a file). One "
                "device_recording source = one machine step. mcp = read a company system "
                "through a READ tool of the catalog (Công cụ MCP): set `tool` to its exact name."
            ),
        },
        # access_method=mcp only (spec mcp-enablement R-4). Checked against the tenant's
        # allowed tools by ``ai/mcp_tool_choice`` — a name outside it refuses the build.
        "tool": {
            "type": "string",
            "description": "mcp only: the exact catalog name, e.g. mcp:<server>.<tool>.",
        },
        "arguments": {
            "type": "object",
            "description": (
                "mcp only: literal argument values the user stated. Omit the rest — the run "
                "form asks for them."
            ),
        },
        # device_recording only (``_device_source`` repairs both deterministically).
        "fixed_params": {
            "type": "object",
            "additionalProperties": {"type": "string"},
            "description": (
                "device_recording only: values FIXED for this step that differ between "
                "steps replaying the same recording (one source per value set), e.g. "
                "{\"account_code\": \"0101\"}."
            ),
        },
        "recording_group": {
            "type": "string",
            "description": (
                "device_recording only: sources that replay the SAME recording (same "
                "website, different fixed_params) share one recording_group."
            ),
        },
        # device_recording only (spec teach-recorded-workflow-e2e R-2 / R-7): the SAME
        # download repeated once per item ⇒ ONE map step over a list that is data
        # (``_device_map``) — never one source per item.
        "iterate": {
            "type": "object",
            "required": ["key", "values"],
            "properties": {
                "key": {"type": "string", "description": "The form field that changes per item."},
                "label": {"type": "string", "description": "What one item is, e.g. Chi nhánh."},
                "values": {
                    "type": "array", "maxItems": 50,
                    "items": {"type": "object", "required": ["value"], "properties": {
                        "label": {"type": "string"}, "value": {"type": "string"}}},
                },
            },
            "description": (
                "device_recording only: the user does the SAME thing on the same website "
                "once for each of several items (accounts, branches, warehouses…), each "
                "with its own login. Give the changing field and the items the user named. "
                "Use this instead of one source per item."
            ),
        },
        "params": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["key", "label", "type"],
                "properties": {
                    "key": {"type": "string"},
                    "label": {"type": "string"},
                    "type": {"type": "string", "enum": [
                        "text", "number", "integer", "date", "datetime", "boolean"]},
                    "format": {"type": "string", "description": "e.g. dd/MM/yyyy"},
                    "range": {"type": "string", "enum": ["start", "end"],
                              "description": "The start / end of a period (from–to dates)."},
                },
            },
            "description": (
                "device_recording only: values typed into the recorded form that change "
                "from run to run (e.g. a from–to date range). Omit fixed values."
            ),
        },
        **OUTPUT_INTENT_PROPERTIES,
        "description": {"type": "string"},
    },
}


#: The column ROLE a structured rule-check measures. A role names WHAT the number means,
#: never a column name — the real column is picked out of the sampled header at synthesis
#: time (``_synth_params.detect_predicate_from_rule``), so a rule can never reference a
#: column the files do not have. SoT shared by the tool schema (below) and the synthesizer.
#:
#: ``amount_diff`` is the reconciliation threshold ("report differences above X"): the
#: number flows into ``reconcile.tolerance`` and the check step then keeps whatever the
#: reconcile did not call a match. The others measure ONE column of the frame at hand.
CHECK_COLUMN_ROLES: tuple[str, ...] = ("amount_diff", "amount", "date", "count")

#: Comparison verbs a check may carry. Spelled as words (not symbols) so the model cannot
#: smuggle an expression fragment into a field the composer turns into a predicate.
CHECK_OPS: tuple[str, ...] = ("gt", "gte", "lt", "lte", "eq", "ne")

#: The STRUCTURED form of a threshold the user stated in words ("chênh lệch > 1.000 đồng").
#: Optional: a rule without it keeps today's behaviour (the check step stays a scaffold and
#: the activate gate blocks with NEEDS_REFINEMENT) — the gate is never weakened, it is given
#: a deterministic way to be satisfied. Prose is NEVER parsed for the number; the model that
#: already read the sentence fills these fields.
BUSINESS_RULE_CHECK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["column_role", "op", "value"],
    "properties": {
        "column_role": {
            "type": "string",
            "enum": list(CHECK_COLUMN_ROLES),
            "description": (
                "What the number measures. amount_diff = the DIFFERENCE between two "
                "reconciled sources (the reconciliation tolerance). amount / count = that "
                "column of the data at this step. date is accepted but carries no numeric "
                "reading, so it stays unrefined."
            ),
        },
        "op": {
            "type": "string",
            "enum": list(CHECK_OPS),
            "description": "How the column is compared to value: gt = strictly greater, etc.",
        },
        "value": {"type": "number", "description": "The threshold itself, as a plain number."},
        "unit": {"type": "string", "description": "Display only (e.g. VNĐ) — never computed on."},
    },
}


#: ONE schema for a ``system_actions[]`` item (spec mcp-enablement R-4): a change the process
#: WRITES into a company system through a WRITE tool of the catalog. Shared by every writer
#: of an analysis, like the two item schemas above. The composer places each one after a
#: human approval (``ai/_mcp_compose``) — the activate gate refuses a write without one.
#: R-8: a system with NO write tool is written by submitting its web form, replayed from a
#: Cowork recording on the person's machine (``access_method: device_recording``, no tool).
SYSTEM_ACTION_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["description"],
    "properties": {
        "access_method": {
            "type": "string",
            "enum": ["mcp", "device_recording"],
            "description": (
                "mcp (default): through a catalog WRITE tool. device_recording: the system "
                "has no tool — the person submits its web form on their machine (recorded "
                "once on Cowork)."
            ),
        },
        "tool": {
            "type": "string",
            "description": (
                "mcp only: exact catalog name of a WRITE tool (Công cụ MCP), mcp:<server>.<tool>."
            ),
        },
        "name": {"type": "string", "description": "device_recording only: the form's name."},
        "description": {"type": "string", "description": "What is written, in the user's words."},
        "arguments": {
            "type": "object",
            "description": "mcp only: literal argument values the user stated. Omit the rest.",
        },
        "target_url": {
            "type": "string",
            "description": "device_recording only: address of the web form, if the user gave it.",
        },
        "fixed_params": {
            "type": "object",
            "additionalProperties": {"type": "string"},
            "description": "device_recording only: values typed into the form that are fixed.",
        },
    },
}

SYSTEM_ACTIONS_PROPERTY: dict[str, Any] = {
    "type": "array",
    "items": SYSTEM_ACTION_ITEM_SCHEMA,
    "description": (
        "Writes into a company system (create/update a record, open a ticket) done through a "
        "catalog WRITE tool, or by submitting the system's web form on the person's machine "
        "(device_recording) when it has no tool. Empty when the process writes nothing."
    ),
}


#: ONE schema for a ``business_rules[]`` item, shared by EVERY tool that writes an analysis
#: (``job_analyzer.submit_analysis`` and the chat/refine ``submit_refined_analysis``) — the
#: same one-item-schema discipline ``DATA_SOURCE_ITEM_SCHEMA`` enforces, for the same reason:
#: a writer whose schema cannot express ``check`` leaves the threshold in prose, and the
#: composer then has nothing deterministic to build the check step from (G-5, 2026-10-18).
BUSINESS_RULE_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["id", "condition", "action", "priority"],
    "properties": {
        "id": {"type": "string"},
        "condition": {"type": "string"},
        "action": {"type": "string"},
        "priority": {"type": "integer", "minimum": 1, "maximum": 5},
        # OPTIONAL (not in `required`) for back-compat: every existing analysis omits it and
        # every consumer reads it defensively.
        "check": BUSINESS_RULE_CHECK_SCHEMA,
    },
}
