"""Reusable JSON-schema fragments for requirement analysis."""

from typing import Any

from ._op_grounding import OPERATORS, RULE_TYPES
from ._rule_compilers import NORMALIZERS, RULE_FUNCTIONS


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
                "website, different fixed_params) share one recording_group. When the "
                "same download is repeated once per item, use ONE source with `iterate`."
            ),
        },
        # device_recording only: the site address (origin) the person named. Data for the
        # structural fold (``_device_map._plain_group_key``); kept only when the person
        # wrote that host (``_analysis_grounding``) — never inferred.
        "target_url": {
            "type": "string",
            "description": "device_recording only: the website address the user gave, if any.",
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


#: Whether the result is SENT to people as a message (spec teach-recorded-workflow-e2e
#: R-2 / R-15, D-3 row 7). A step exists only when the person asked for it: the composer
#: adds the notify step only for ``requested: true``, and the analyzer keeps that only when
#: ``quote`` is found in the person's text (``_analysis_grounding.ground_analysis``).
NOTIFY_PROPERTY: dict[str, Any] = {
    "type": "object",
    "required": ["requested"],
    "properties": {
        "requested": {
            "type": "boolean",
            "description": (
                "true ONLY when the user asks for the result to be sent / announced to "
                "people as a message (FPT Chat, chat, tin nhắn). Producing a report file "
                "is NOT a message. A message is never a system_actions item."
            ),
        },
        "quote": {"type": "string",
                  "description": "The user's exact words asking for the message."},
        "recipients": {
            "type": "array", "items": {"type": "string"},
            "description": "Email addresses of OTHER people to message, exactly as written.",
        },
    },
}

#: ONE schema for a ``human_gates[]`` item: an approval the user ASKED for carries the
#: words asking for it — a read-only process gets no approval the user did not name.
HUMAN_GATE_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["role", "trigger", "required_action"],
    "properties": {
        "role": {"type": "string"},
        "trigger": {"type": "string"},
        "required_action": {"type": "string"},
        "quote": {"type": "string",
                  "description": "The user's exact words asking for this approval."},
    },
}

#: What each ``detailed_operations[].kind`` means (a schema description, not an example).
OPERATION_KIND_DESCRIPTION = (
    "merge = put several tables together (append rows, or add columns from one table to "
    "another by a key); reconcile = compare TWO lists to find what matches, differs or "
    "exists on one side only; transform = filter / clean / derive / reshape (wide → long) "
    "columns of ONE table; "
    "detect = flag rows of ONE table that break a check; fetch = read a source; report = "
    "the deliverable."
)

#: R-9: a rule the user stated too vaguely to run is asked back, never guessed.
OPEN_QUESTION_PROPERTY: dict[str, Any] = {
    "type": "string",
    "description": (
        "Only when this rule cannot be applied without asking the user (a vague term "
        "with no column, value or threshold): the question to ask. The rule is then NOT "
        "built until the user answers. Omit when the rule is concrete."
    ),
}


#: The structured evidence of a RULE op (transform / detect): what the rule reads and
#: compares with, in the person's or the data's own words. The op grounding gate
#: (``_op_grounding``) builds the rule only when every column and value here is found;
#: otherwise the person is asked (R-9). Vocabularies (and the per-type requirement taxonomy
#: ``RULE_REQUIREMENTS``) are owned by the gate — one list, imported here.
RULE_EVIDENCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["type"],
    "properties": {
        "type": {"type": "string", "enum": list(RULE_TYPES)},
        "columns": {
            "type": "array", "items": {"type": "string"},
            "description": "The columns the rule reads, exactly as written in the data or by "
                           "the user. Empty only for a whole-row dedupe / drop_empty. unpivot: "
                           "the identifier columns kept as they are on every output row.",
        },
        "operator": {"type": "string", "enum": list(OPERATORS)},
        "values": {
            "type": "array", "items": {"type": "string"},
            "description": "The values / thresholds compared with, exactly as the user wrote "
                           "them (or another column's name; RUN_DATE = the day of the run). "
                           "Never a value the user did not state.",
        },
        "keep": {
            "type": "boolean",
            "description": "filter only: true = keep the rows that match, false = remove them.",
        },
        "group_by": {
            "type": "array", "items": {"type": "string"},
            "description": "aggregate only: the columns the rows are grouped by.",
        },
        "function": {
            "type": "string", "enum": list(RULE_FUNCTIONS),
            "description": "aggregate: how each measure column is combined; derive: how the "
                           "two operands are combined.",
        },
        "as": {
            "type": "string",
            "description": "aggregate / derive only: the name of the column the rule creates.",
        },
        "normalizers": {
            "type": "array", "items": {"type": "string", "enum": sorted(NORMALIZERS)},
            "description": "normalize only: what is done to the values of the columns.",
        },
        "value_columns": {
            "type": "array", "items": {"type": "string"},
            "description": "unpivot only: the columns turned into rows (a table whose columns "
                           "each hold one value of the same thing — a date, a month, a "
                           "measure — becomes one row per such column). Omit = every column "
                           "that is not in columns.",
        },
        "var_name": {
            "type": "string",
            "description": "unpivot only: the name of the created column holding the original "
                           "column header, as the user names it.",
        },
        "value_name": {
            "type": "string",
            "description": "unpivot only: the name of the created column holding the cell "
                           "value, as the user names it.",
        },
    },
}

#: ONE schema for a ``detailed_operations[]`` item, shared by every writer of an analysis.
OPERATION_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["kind", "description", "quote"],
    "properties": {
        "kind": {
            "type": "string",
            "enum": ["merge", "transform", "reconcile", "detect", "report", "fetch", "extract"],
            "description": OPERATION_KIND_DESCRIPTION,
        },
        "quote": {
            "type": "string",
            "description": "The user's exact words asking for this operation (a phrase copied "
                           "from their text). An operation the user did not ask for has none "
                           "and is not built.",
        },
        "rule": {**RULE_EVIDENCE_SCHEMA,
                 "description": "transform / detect only: what the rule reads and compares."},
        "open_question": OPEN_QUESTION_PROPERTY,
        "description": {"type": "string"},
        "params_sketch": {
            "type": "object",
            "description": (
                "Concrete params for the kind: merge{mode,expected_parts,dedupe_key}, "
                "transform{rules:[{type,...}]}, reconcile{left_ref,right_ref,key}, "
                "detect{checks}, report{format,columns}, fetch{source}, "
                "extract{fields:[{name,type,instruction}]}. "
                "Predicates are 'expr: <expression>'."
            ),
        },
        "source_br": {"type": "array", "items": {"type": "string"}},
        "applies_to": {
            "type": "string",
            "description": (
                "Optional: the exact name of the ONE data source this operation prepares "
                "before the sources are combined (a filter / clean-up on that file only). "
                "Omit when it works on the combined data."
            ),
        },
        "produces": {
            "type": "array", "items": {"type": "string"},
            "description": (
                "Exact column names this operation creates, removes rows on, or keys on "
                "(as written in the data). Optional."
            ),
        },
    },
}
