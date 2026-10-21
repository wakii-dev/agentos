"""``check_rule`` — the teach chat's rule tool (spec ``teach-recorded-workflow-e2e`` R-9, Q6).

The person states a rule in words; the assistant (Tím) proposes ONE operation for it and
calls this tool. The tool does NOT change the draft:

* ``operation`` given ⇒ :func:`teach_rule_check.check_rule` on the sample file (the
  deterministic check + dry run). ``ready`` ⇒ the assistant shows the before/after counts
  and the affected rows and asks the person to confirm; only then is the op applied
  through the existing requirement-change door (``apply_requirement_change``, the
  spec-validated canonical path). A failed check ⇒ ``ask`` with the named reason.
* ``question`` given (the sentence is ambiguous: which column, which value) ⇒ ``ask``.
* Each ``ask`` counts toward :data:`MAX_CLARIFY` per (skill, sentence), stored on the
  session (``rule_clarify``). At the limit the rule is recorded in ``rule_gaps`` as "chưa
  biểu diễn được" and the tool answers ``gap`` — the assistant stops asking (no endless
  loop, no per-case op invented to make it pass; rules §13.3).

Harness mapping (rules §0): **Validation** (the check), **Governance/HITL** (the person
confirms the measured effect), **Context** (the real sample rows). The tool runs inside the
``teams_chat`` conversational surface, so the turn is already guarded in and out
(``chat_worker_guard``); its result carries sample rows and is redacted with the turn's
token map before the model sees it (``chat_worker_tools.PII_BEARING_TOOLS``).
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

from .teach_rule_check import RULE_KINDS, check_rule

logger = logging.getLogger("agentos.runtime.ai.teach_rule_tool")

#: Ask-backs per rule (spec R-9: "max 3 turns"); one more miss records the gap.
MAX_CLARIFY = 3
#: Session keys (top-level draft blob keys — ``TeamsSessionStore.update`` merges them).
CLARIFY_KEY = "rule_clarify"
GAPS_KEY = "rule_gaps"
_MAX_GAPS = 50

_REASON_VI = {
    "kind_unsupported": "quy tắc phải là một bước lọc/biến đổi, thêm cột hoặc cộng gộp trên một bảng",
    "op_invalid": "bước đề xuất chưa đúng định dạng",
    "column_missing": "file mẫu không có cột",
    "op_failed": "chạy thử trên file mẫu bị lỗi",
    "result_empty": "áp quy tắc thì không còn dòng nào",
    "no_effect": "quy tắc không làm thay đổi dòng nào của file mẫu",
}

CHECK_RULE_TOOL: dict[str, Any] = {
    "name": "check_rule",
    "description": (
        "Kiểm MỘT quy tắc người dùng nói bằng lời trước khi áp vào kỹ năng. Gửi câu gốc "
        "của người dùng (sentence) + MỘT operation (kind transform / derive_column / "
        "aggregate, kèm params) cho skill_id. Công cụ kiểm tất định (op hợp lệ, cột có "
        "trong file mẫu, kết quả không rỗng, có thay đổi) rồi chạy khô trên file mẫu: trả "
        "số dòng trước/sau và tối đa 3 dòng bị ảnh hưởng. Nếu câu còn mơ hồ (cột nào, "
        "giá trị nào) gửi question thay cho operation. status=ready ⇒ cho người dùng xem "
        "số liệu và CHỜ họ đồng ý rồi mới áp bằng apply_requirement_change; status=ask ⇒ "
        "hỏi lại đúng một câu; status=gap ⇒ báo quy tắc chưa biểu diễn được, KHÔNG hỏi thêm."
    ),
    "input_schema": {
        "type": "object",
        "required": ["skill_id", "sentence"],
        "properties": {
            "skill_id": {"type": "string"},
            "sentence": {"type": "string", "description": "Câu quy tắc NGUYÊN VĂN của người dùng"},
            "operation": {"type": "object", "description": "MỘT operation {kind, params}"},
            "question": {"type": "string", "description": "Câu hỏi lại khi quy tắc còn mơ hồ"},
            "sample": {"type": "string",
                       "description": "Tên file mẫu / mã ô tải lên khi có nhiều file"},
        },
    },
}


def _norm(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _rule_key(skill_id: str, sentence: str) -> str:
    return hashlib.sha256(f"{skill_id}\x1f{_norm(sentence)}".encode()).hexdigest()[:16]


def _sample_frames(sess: dict[str, Any]) -> tuple[list[Any], dict[str, Any]]:
    """The session's uploaded sample rows: one frame per slot + alias (slot id, filename)
    → frame — the SAME reader the team trial uses (``_teams_trial_fixtures``)."""
    from services.api._teams_trial_fixtures import _slot_frames_and_index
    from services.api._v2_setup_derive import _slot_map

    return _slot_frames_and_index(_slot_map(sess))


def pick_sample(sess: dict[str, Any], op: dict[str, Any] | None,
                name: str | None) -> tuple[Any | None, str]:
    """``(frame, "")`` or ``(None, why)``. A named sample wins; else the ONE sample whose
    header holds every column the op reads (evidence, never position)."""
    from .intake_column_check import referenced_columns

    frames, by_alias = _sample_frames(sess)
    if name:
        frame = by_alias.get(str(name))
        return (frame, "") if frame is not None else (None, f"không có file mẫu «{name}»")
    if not frames:
        return None, "phiên chưa có file mẫu nào có dữ liệu"
    if len(frames) == 1:
        return frames[0], ""
    need = referenced_columns(op or {})
    fits = [f for f in frames if need and need <= set(map(str, f.columns))]
    if len(fits) == 1:
        return fits[0], ""
    return None, "có nhiều file mẫu — hãy hỏi người dùng quy tắc áp lên file nào"


def _record(store: Any, session_id: str, tenant_id: str, sess: dict[str, Any], key: str,
            *, sentence: str, skill_id: str, reason: str) -> tuple[int, bool]:
    """Count one ask-back; at :data:`MAX_CLARIFY` record the gap. → ``(count, gap?)``."""
    counts = dict(sess.get(CLARIFY_KEY) or {})
    count = int(counts.get(key) or 0) + 1
    counts[key] = count
    patch: dict[str, Any] = {CLARIFY_KEY: counts}
    gap = count > MAX_CLARIFY       # MAX_CLARIFY questions asked, still not deterministic
    if gap:
        gaps = [g for g in (sess.get(GAPS_KEY) or []) if isinstance(g, dict)]
        if not any(g.get("key") == key for g in gaps):
            gaps.append({"key": key, "skill_id": skill_id, "sentence": sentence[:500],
                         "reason": reason, "status": "chưa biểu diễn được",
                         "at": datetime.now(timezone.utc).isoformat()})
        patch[GAPS_KEY] = gaps[-_MAX_GAPS:]
    store.update(session_id, expect_tenant=tenant_id, **patch)
    return count, gap


def exec_check_rule(tool_input: dict[str, Any], *, session_id: str,
                    tenant_id: str) -> dict[str, Any]:
    """Executor (``executor(tool_input, *, session_id, tenant_id) -> dict`` contract)."""
    from services.api._teams_spec import find_skill_spec
    from services.api.teams_session_store import get_teams_session_store

    skill_id = str(tool_input.get("skill_id") or "").strip()
    sentence = str(tool_input.get("sentence") or "").strip()
    op = tool_input.get("operation")
    if not skill_id or not sentence:
        return {"error": "RULE_INPUT_INVALID", "message_vi": "Thiếu skill_id hoặc câu quy tắc."}
    store = get_teams_session_store()
    sess = store.get_scoped(session_id, tenant_id)
    if not sess:
        return {"error": "SESSION_NOT_FOUND", "message_vi": "Không tìm thấy phiên tạo đội."}
    if find_skill_spec(sess, skill_id) is None:
        return {"error": "SPEC_NOT_FOUND", "message_vi": "Không tìm thấy đặc tả kỹ năng."}
    key = _rule_key(skill_id, sentence)
    if any(isinstance(g, dict) and g.get("key") == key for g in sess.get(GAPS_KEY) or []):
        return {"status": "gap", "message_vi": "Quy tắc này đã được ghi là chưa biểu diễn "
                "được — báo người dùng, không hỏi thêm."}
    question = str(tool_input.get("question") or "").strip()
    if isinstance(op, dict) and not question:
        frame, why = pick_sample(sess, op, tool_input.get("sample"))
        if frame is None:
            reason, detail, result = "sample", why, {}
        else:
            check = check_rule(op, frame)
            if check.ok:
                return {"status": "ready", "rule_key": key, "sentence": sentence,
                        "operation": {**op, "description": op.get("description") or sentence},
                        **check.to_dict(),
                        "message_vi": (f"Chạy khô trên file mẫu: {check.rows_before} → "
                                       f"{check.rows_after} dòng. Cho người dùng xem và chờ "
                                       "họ đồng ý trước khi áp.")}
            reason, detail, result = (check.reason or "op_failed"), check.detail, check.to_dict()
    else:
        reason, detail, result = "ambiguous", question or "quy tắc còn mơ hồ", {}
    count, gap = _record(store, session_id, tenant_id, sess, key, sentence=sentence,
                         skill_id=skill_id, reason=reason)
    if gap:
        logger.info("rule gap recorded (session=%s skill=%s reason=%s)", session_id,
                    skill_id, reason)
        return {"status": "gap", "reason": reason, "attempt": count, **result,
                "message_vi": f"Sau {MAX_CLARIFY} lần hỏi lại quy tắc vẫn chưa tất định — đã ghi lại là "
                              "«chưa biểu diễn được». Báo người dùng, không hỏi thêm."}
    return {"status": "ask", "reason": reason, "detail": detail, "attempt": count,
            "max_attempts": MAX_CLARIFY, **result,
            "message_vi": (f"Chưa áp được: {_REASON_VI.get(reason, detail)}. Hỏi lại người "
                           "dùng đúng MỘT câu cụ thể (cột nào, giá trị nào).")}


RULE_TOOLS: list[dict[str, Any]] = [CHECK_RULE_TOOL]
RULE_TOOL_EXECUTORS = {"check_rule": exec_check_rule}

__all__ = ["CHECK_RULE_TOOL", "CLARIFY_KEY", "GAPS_KEY", "MAX_CLARIFY", "RULE_KINDS",
           "RULE_TOOLS", "RULE_TOOL_EXECUTORS", "exec_check_rule", "pick_sample"]
