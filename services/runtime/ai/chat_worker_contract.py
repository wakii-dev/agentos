"""Shared chat-skill tool contracts and turn state.

Kept separate from executor wiring so ``chat_worker_tools.py`` stays below the
500-line source guardrail while the loop and executors share one contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


BUILD_TEAM_TOOL: dict[str, Any] = {
    "name": "build_team",
    "description": (
        "Dựng đội AI từ phân tích nghiệp vụ hiện tại: chọn kỹ năng phù hợp và thiết "
        "kế phối hợp rồi hiển thị live trên canvas. Chỉ gọi sau khi đã ghi nhận "
        "phân tích bằng submit_refined_analysis."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "reply": {
                "type": "string",
                "description": "Câu tóm tắt tiếng Việt về đội vừa dựng",
            },
        },
    },
}

#: The same tool for a compose-v2 session only (teach-compose-v2 R-9): the v1 chat keeps
#: :data:`BUILD_TEAM_TOOL` byte-for-byte (MR !25 default-safety); a v2 draft also lets the
#: model name the open question this turn answers (``element_id``).
BUILD_TEAM_TOOL_V2: dict[str, Any] = {
    **BUILD_TEAM_TOOL,
    "description": BUILD_TEAM_TOOL["description"] + (
        " Bản nháp có open_questions (soạn quy trình v2): khi người dùng trả lời một câu "
        "hỏi đó, gọi build_team với element_id của câu hỏi — câu trả lời là chính lời "
        "người dùng, không diễn đạt lại."),
    "input_schema": {
        "type": "object",
        "properties": {
            **BUILD_TEAM_TOOL["input_schema"]["properties"],
            "element_id": {
                "type": "string",
                "description": "element_id của câu hỏi trong open_questions mà lượt này "
                               "trả lời (chỉ bản nháp soạn quy trình v2)",
            },
        },
    },
}

APPLY_REQUIREMENT_CHANGE_TOOL: dict[str, Any] = {
    "name": "apply_requirement_change",
    "description": (
        "Đồng bộ nguyên tử một thay đổi YÊU CẦU vào phân tích và công thức thực thi. "
        "Sao chép intake/operations từ get_current_draft, chỉ đổi phần user yêu cầu. "
        "Phải gửi edit cho mọi lane đang có; thiếu lane sẽ fail-loud, không ghi một phần."
    ),
    "input_schema": {
        "type": "object",
        "required": ["analysis"],
        "properties": {
            "analysis": {"type": "object"},
            "intake_transform_edits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["transform_index", "transform"],
                    "properties": {
                        "transform_index": {"type": "integer"},
                        "transform": {"type": "object"},
                    },
                },
            },
            "skill_operation_edits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["skill_id", "operations"],
                    "properties": {
                        "skill_id": {"type": "string"},
                        "operations": {
                            "type": "array",
                            "items": {"type": "object"},
                        },
                    },
                },
            },
            "reply": {"type": "string"},
        },
    },
}

TOOL_SUMMARY_VI: dict[str, str] = {
    "list_skill_types": "Tra cứu loại kỹ năng của nền tảng",
    "list_capabilities": "Tra cứu danh mục năng lực",
    "list_workers": "Tra cứu đội ngũ nhân viên số có sẵn",
    "list_tools": "Tra cứu công cụ MCP",
    "list_portals": "Tra cứu cổng dữ liệu",
    "get_current_draft": "Đọc bản nháp đội hiện tại",
    "apply_draft_operations": "Áp thay đổi lên bản nháp đội",
    "edit_skill_operations": "Cập nhật các bước xử lý của kỹ năng",
    "apply_requirement_change": "Đồng bộ yêu cầu và công thức thực thi",
    "submit_refined_analysis": "Cập nhật phân tích nghiệp vụ",
    "build_team": "Dựng đội AI từ phân tích nghiệp vụ",
    "check_rule": "Kiểm và chạy khô quy tắc trên file mẫu",
}

@dataclass
class TurnState:
    user_message: str = ""
    phase: str = ""
    actor: str = ""
    actor_email: str = ""   # the person's address — recipient policy of a refine (CMP-17)
    analysis_changed: bool = False
    analysis: dict[str, Any] | None = None
    analysis_snapshot: dict[str, Any] | None = None
    tool_reply: str = ""
    draft_events: list[dict[str, Any]] = field(default_factory=list)
    mutation_receipts: list[dict[str, Any]] = field(default_factory=list)
    # Last outcome per action/target: same-target retries can recover, while a
    # different failed target cannot be hidden by a later success.
    mutation_outcomes: dict[tuple[str, str], bool] = field(default_factory=dict)
    # O-1b / R-6: the activation gate's verdict for the LAST committed mutation, computed
    # once by ``_chat_contract_feedback.attach_contract_feedback``. The loop reads it to
    # append a deterministic caveat, so a draft the gate will refuse can never be presented
    # as ready — the same server-authored authority as ``mutation_outcomes`` above.
    contract_verdict: dict[str, Any] | None = None
    # R-3 (teach-unpivot-honest-build): the reply of a build_team round, written by the
    # server from the PERSISTED team (``chat_build_summary.record_build``) — never the
    # model's ``reply`` input, which it composes before the tool runs.
    build_summary: str = ""


def mutation_target(name: str, tool_input: dict[str, Any]) -> str:
    if name == "edit_skill_operations":
        return str(tool_input.get("skill_id") or "").strip() or "?"
    if name == "submit_refined_analysis":
        return "analysis"
    if name == "apply_requirement_change":
        return "requirement"
    return "team"


__all__ = [
    "APPLY_REQUIREMENT_CHANGE_TOOL", "BUILD_TEAM_TOOL", "BUILD_TEAM_TOOL_V2", "TOOL_SUMMARY_VI",
    "TurnState", "mutation_target",
]
