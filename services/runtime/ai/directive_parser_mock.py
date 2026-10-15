"""Deterministic mock-mode parsing for directives (G5).

``LLM_MOCK=1`` bypasses the real LLM with keyword heuristics so tests and local
dev get stable, fast results. Covers both the graph-edit path (``_mock_parse``)
and the skill-spec edit path (``_mock_parse_spec``). Also hosts the shared
``_generate_suggestions`` and ``_finalize_spec_result`` helpers used by the LLM
path in ``directive_parser``.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from services.runtime.ai.directive_engine import compute_preview
from services.runtime.ai.directive_spec_edit import compute_spec_preview

# ── Cron validation ─────────────────────────────────────────────────────────

_CRON_RE = re.compile(r"^[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+$")

# ── NL → cron mapping (mock mode) ──────────────────────────────────────────

_NL_CRON_MAP: list[tuple[re.Pattern[str], str | None]] = [
    (re.compile(r"every\s+weekday\s+(at\s+)?7\s*am", re.I), "0 7 * * 1-5"),
    (re.compile(r"every\s+weekday", re.I), "0 9 * * 1-5"),
    (re.compile(r"(?:mỗi|hàng)\s+ngày\s+làm\s+việc", re.I), "0 9 * * 1-5"),
    (re.compile(r"daily\s+(at\s+)?(\d{1,2})\s*am", re.I), None),  # handled specially
    (re.compile(r"daily|hàng ngày|mỗi ngày", re.I), "0 0 * * *"),
    (re.compile(r"weekly\s+(on\s+)?monday", re.I), "0 9 * * 1"),
    (re.compile(r"weekly|hàng tuần|mỗi tuần", re.I), "0 9 * * 1"),
    (re.compile(r"hourly|mỗi giờ", re.I), "0 * * * *"),
]


def _nl_to_cron(text: str) -> str | None:
    """Convert simple NL schedule to cron. Returns None if no match."""
    m = re.search(r"daily\s+(?:at\s+)?(\d{1,2})\s*am", text, re.I)
    if m:
        return f"0 {m.group(1)} * * *"
    m = re.search(r"daily\s+(?:at\s+)?(\d{1,2})\s*pm", text, re.I)
    if m:
        return f"0 {int(m.group(1)) + 12} * * *"

    for pattern, cron in _NL_CRON_MAP:
        if cron is not None and pattern.search(text):
            return cron

    cron_match = re.search(r"cron\s+(.+)", text, re.I)
    if cron_match and _CRON_RE.match(cron_match.group(1).strip()):
        return cron_match.group(1).strip()

    return None


# ── Mock heuristic parser ───────────────────────────────────────────────────

# Vietnamese description → skill_type mapping
_VN_SKILL_TYPE_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"kiểm tra chất lượng|quality|validate|xác minh", re.I), "evaluator"),
    (re.compile(r"lấy dữ liệu|fetch|thu thập|truy xuất|kết nối", re.I), "fetch"),
    (re.compile(r"chuẩn hóa|transform|chuyển đổi|xử lý|làm sạch", re.I), "transform"),
    (re.compile(r"đối soát|reconcile|so khớp|kiểm tra chéo", re.I), "reconcile"),
    (re.compile(r"phát hiện|detect|cảnh báo|giám sát|anomal", re.I), "detect"),
    (re.compile(r"phê duyệt|approval|xác nhận|duyệt", re.I), "approval"),
    (re.compile(r"báo cáo|report|tổng hợp|thống kê", re.I), "report"),
    (re.compile(r"thông báo|notify|gửi tin|cập nhật|alert", re.I), "notify"),
    (re.compile(r"ánh xạ|mapping|ghép nối|map", re.I), "mapping"),
    (re.compile(r"hành động|action|thực thi|execute", re.I), "action"),
]


def _vn_to_skill_type(text: str) -> str:
    """Map Vietnamese description to a skill_type."""
    for pattern, skill_type in _VN_SKILL_TYPE_MAP:
        if pattern.search(text):
            return skill_type
    words = text.split()
    return words[0] if len(words) == 1 and words[0].isascii() else "transform"


def _fuzzy_match(hint: str | None, node_ids: list[str]) -> str | None:
    """Simple substring match for skill IDs."""
    if not hint:
        return None
    hint_lower = hint.lower()
    for nid in node_ids:
        if hint_lower in nid.lower() or nid.lower() in hint_lower:
            return nid
    return None


def _parse_value(s: str) -> Any:
    """Try to parse a string as int/float/bool, else return as string."""
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


def _generate_suggestions(operations: list[dict], current_graph: dict) -> list[str]:
    """Generate contextual follow-up suggestions based on operations performed."""
    if not operations:
        return [
            "Add a validation step",
            "Set a schedule for this workflow",
            "Add error handling",
        ]

    op_type = operations[0]["type"]
    by_type: dict[str, list[str]] = {
        "add_skill": [
            "Reorder it to be earlier in the workflow",
            "Set retry policy for the new step",
            "Add another step after it",
        ],
        "remove_skill": [
            "Add a replacement step",
            "Verify the workflow still works",
            "Update the schedule",
        ],
        "reorder": [
            "Add a validation step between them",
            "Set a condition for this step",
            "Update the schedule",
        ],
        "update_config": [
            "Update another config value",
            "Add error handling",
            "Set retry policy",
        ],
        "add_branch": [
            "Add a notification on the true branch",
            "Set timeout for the branch",
            "Add another condition",
        ],
        "update_schedule": [
            "Add a notification before each run",
            "Set a retry policy",
            "Add error handling",
        ],
    }
    return by_type.get(op_type, ["Add a step", "Set schedule", "Update config"])[:5]


def _build_mock_result(
    operations: list[dict],
    interpretation: str,
    clarification: str | None,
    current_graph: dict,
    directive: str,
) -> dict:
    """Build the final result dict for mock mode (graph scope)."""
    directive_id = str(uuid.uuid4())

    if clarification:
        return {
            "ok": True,
            "data": {
                "directive_id": directive_id,
                "interpretation": interpretation or "Unable to interpret directive",
                "operations": [],
                "changes": [],
                "preview_graph": current_graph,
                "validation_errors": [],
                "clarification_needed": clarification,
                "suggestions": ["Add a validation step", "Remove a skill", "Set schedule"],
            },
            "security_events": [],
        }

    preview = compute_preview(current_graph, operations)
    validation_errors = list(preview["validation_errors"])
    for op in operations:
        if op["type"] == "update_schedule":
            if not _CRON_RE.match(op.get("cron", "")):
                validation_errors.append(f"Invalid cron expression: {op.get('cron')}")

    return {
        "ok": True,
        "data": {
            "directive_id": directive_id,
            "interpretation": interpretation,
            "operations": operations,
            "changes": preview["changes"],
            "preview_graph": preview["preview_graph"],
            "validation_errors": validation_errors,
            "clarification_needed": None,
            "suggestions": _generate_suggestions(operations, current_graph),
        },
        "security_events": [],
    }


def _mock_parse(directive: str, current_graph: dict, scope: str, skill_id: str | None) -> dict:
    """Deterministic keyword-based parsing for mock mode (graph scope)."""
    d = directive.lower().strip()
    node_ids = [n["id"] for n in current_graph.get("nodes", [])]
    operations: list[dict] = []
    interpretation = ""
    clarification: str | None = None

    # reorder: "move/reorder X before/after Y" + Vietnamese
    m = re.search(r"(?:move|reorder|chuyển|dời|đưa|sắp xếp)\s+(\w+)\s+(?:after|before|sau|trước|lên trước|xuống sau)\s+(\w+)", d)
    if m:
        src_id = _fuzzy_match(m.group(1), node_ids)
        tgt_id = _fuzzy_match(m.group(2), node_ids)
        if src_id and tgt_id:
            operations = [{"type": "reorder", "skill_id": src_id, "new_position_after": tgt_id}]
            interpretation = f"Reorder {src_id} to be after {tgt_id}"
        else:
            clarification = "Please specify which skill to move and the target position"
        return _build_mock_result(operations, interpretation, clarification, current_graph, directive)

    # add_skill: "add step" + Vietnamese "thêm kỹ năng/bước" (the v2 vocabulary word
    # for a node is gone; v3 Vietnamese is "kỹ năng", so the alternation carries it
    # alongside the English "skill")
    m = re.search(r"(?:add|thêm)\s+(?:a\s+|an\s+|một\s+|1\s+)?(?:skill|kỹ năng|bước|step)?\s*(\w[\w\s]*?)(?:\s+(?:step|skill|kỹ năng|bước))?\s*(?:(?:after|sau)\s+(\w+))?$", d)
    if not m:
        m = re.search(r"(?:thêm|add)\s+(?:một\s+|1\s+)?(?:skill|kỹ năng|bước)?\s*(.+?)(?:\s+(?:sau|after)\s+(\w+))?$", d)
    if m:
        raw_skill_type = m.group(1).strip()
        after_hint = m.group(2) if m.lastindex and m.lastindex >= 2 else None
        skill_type = _vn_to_skill_type(raw_skill_type)
        insert_after = _fuzzy_match(after_hint, node_ids) if after_hint else (node_ids[-2] if len(node_ids) > 1 else node_ids[0] if node_ids else None)
        name = f"An {skill_type.capitalize()}"
        operations = [{"type": "add_skill", "skill": {"name": name, "skill_type": skill_type, "mission": f"{raw_skill_type}", "config": {}}, "insert_after": insert_after}]
        interpretation = f"Thêm kỹ năng {name} ({skill_type}) sau {insert_after}"
        return _build_mock_result(operations, interpretation, clarification, current_graph, directive)

    # remove_skill: "remove/delete/xóa/bỏ X"
    m = re.search(r"(?:remove|delete|xóa|bỏ|loại bỏ|gỡ)\s+(?:skill|kỹ năng|bước|step)?\s*(\w+)", d)
    if m:
        target = _fuzzy_match(m.group(1), node_ids)
        if target:
            operations = [{"type": "remove_skill", "skill_id": target, "reconnect": True}]
            interpretation = f"Xóa {target} và nối lại các edge"
        else:
            clarification = "Please specify which skill to remove"
        return _build_mock_result(operations, interpretation, clarification, current_graph, directive)

    # update_config: "set/change/update/đặt/sửa/cập nhật X to/= Y"
    m = re.search(r"(?:set|change|update|đặt|sửa|cập nhật|thay đổi)\s+(\S+)\s+(?:to|=|thành|là|bằng)\s+(.+)", d)
    if m:
        path = m.group(1)
        value: Any = _parse_value(m.group(2).strip())
        target_skill = skill_id or (node_ids[0] if node_ids else None)
        if target_skill:
            operations = [{"type": "update_config", "skill_id": target_skill, "path": path, "value": value}]
            interpretation = f"Cập nhật {path} = {value} trên {target_skill}"
        else:
            clarification = "Please specify which skill to update"
        return _build_mock_result(operations, interpretation, clarification, current_graph, directive)

    # add_branch: "if/when/nếu/khi CONDITION, do/thì A else/không thì B"
    m = re.search(r"(?:if|when|nếu|khi)\s+(.+?),?\s+(?:do\s+|then\s+|thì\s+)?(\w+)\s+(?:else|không thì|ngược lại)\s+(\w+)", d)
    if m:
        condition, true_t, false_t = m.group(1), m.group(2), m.group(3)
        from_skill = skill_id or (node_ids[-1] if node_ids else "start")
        operations = [{"type": "add_branch", "from_skill_id": from_skill, "condition": condition, "true_target": true_t, "false_target": false_t}]
        interpretation = f"Thêm nhánh: nếu {condition} thì {true_t} ngược lại {false_t}"
        return _build_mock_result(operations, interpretation, clarification, current_graph, directive)

    # update_schedule: "every weekday|daily|weekly|cron …" + Vietnamese
    cron = _nl_to_cron(d)
    if cron:
        operations = [{"type": "update_schedule", "cron": cron}]
        interpretation = f"Đặt lịch: {cron}"
        return _build_mock_result(operations, interpretation, clarification, current_graph, directive)

    clarification = "Please specify which skill or what change you'd like to make"
    return _build_mock_result(operations, interpretation, clarification, current_graph, directive)


# ── Spec-edit (shared by LLM + mock paths) ──────────────────────────────────


def _finalize_spec_result(
    operations: list[dict],
    interpretation: str,
    current_spec: dict,
    sec_events: list[str],
) -> dict:
    """Build the result dict for a spec-scoped edit (fail-closed validation).

    When the edit makes the spec invalid the preview keeps the ORIGINAL spec and
    surfaces the validator errors so the caller rejects the directive — a broken
    spec is never persisted.
    """
    preview = compute_spec_preview(current_spec, operations)
    return {
        "ok": True,
        "data": {
            "directive_id": str(uuid.uuid4()),
            "interpretation": interpretation,
            "operations": operations,
            "changes": preview["changes"],
            "preview_spec": preview["preview_spec"],
            "validation_errors": preview["validation_errors"],
            "clarification_needed": None,
            "suggestions": _generate_suggestions(operations, {}),
        },
        "security_events": sec_events,
    }


# JSON-ish literal: list/dict/quoted string → parse via json; else _parse_value.
def _parse_spec_value(raw: str) -> Any:
    import json
    s = raw.strip()
    if s and s[0] in "[{\"":
        try:
            return json.loads(s)
        except (ValueError, TypeError):
            pass
    return _parse_value(s)


# "set/change/update/đặt/sửa/cập nhật <spec path> to/=/thành <value>"
_SPEC_SET_RE = re.compile(
    r"(?:set|change|update|đặt|sửa|cập nhật|thay đổi)\s+(\S+)\s+(?:to|=|thành|là|bằng)\s+(.+)",
    re.I,
)


def _mock_parse_spec(directive: str, current_spec: dict) -> dict:
    """Deterministic spec-path editing for mock mode.

    Recognises "set <spec path> to <value>" and emits a single update_config
    operation, then runs the same fail-closed spec preview as the LLM path.
    """
    m = _SPEC_SET_RE.search(directive.strip())
    if not m:
        return {
            "ok": True,
            "data": {
                "directive_id": str(uuid.uuid4()),
                "interpretation": "",
                "operations": [],
                "changes": [],
                "preview_spec": current_spec,
                "validation_errors": [],
                "clarification_needed": "Please specify which spec field to change and the new value",
                "suggestions": _generate_suggestions([], {}),
            },
            "security_events": [],
        }
    path = m.group(1)
    value = _parse_spec_value(m.group(2))
    operations = [{"type": "update_config", "path": path, "value": value}]
    interpretation = f"Cập nhật {path} = {value}"
    return _finalize_spec_result(operations, interpretation, current_spec, [])
