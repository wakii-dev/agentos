"""The chat ``build_team`` door for compose-v2 sessions (spec teach-compose-v2 R-9, R-14, D-20).

Split out of ``chat_worker_tools`` (500-LOC guardrail): the v1 executor hands every session
that is not v1 to :func:`exec_build_team_v2` before the v1 composer is reached.

* ``element_id`` in the tool input (or ``answer: true``) ⇒ the person's message of THIS
  turn is the answer to an open IR question ⇒ ``process_ir.clarify.answer_v2`` (IR patch →
  re-validate → recompose). The answer text is the person's own sanitized words
  (``TurnState.user_message``), never the model's paraphrase.
* otherwise ⇒ the D-20 v2 propose entry (``version.v2_propose_for``).
* an unknown compose version ⇒ the refusal of ``version.v1_compose_refusal``.

The turn already passed the ``teams_chat`` input guard (``chat_worker_guard.guard_input_frame``)
and its final reply passes the output guard — this module adds no new conversational
surface. The tool result carries ids / reasons / counts only (no customer text), so it needs
no redaction on its way back to the model.
"""
from __future__ import annotations

import logging
from typing import Any

from .process_ir.clarify import ClarifyError, answer_v2
from .process_ir.version import (
    REFUSAL_CODE,
    ComposeVersionUnsupported,
    is_v1,
    session_compose_version,
    v1_compose_refusal,
    v2_propose_for,
)

logger = logging.getLogger("agentos.runtime.ai.chat_worker_v2")


def _receipt(result: dict[str, Any], *, action: str, before: int, after: int,
             fields: list[str]) -> dict[str, Any] | None:
    """The committed mutation's receipt: the composer's own when it returns one, else one
    read from the durable ``draft_version`` move (no move ⇒ nothing was committed)."""
    given = result.get("mutation_receipt")
    if isinstance(given, dict):
        return given
    if after <= before:
        return None
    return {"action_id": f"{action}_v{after}", "action": action, "target": "team",
            "changed": True, "changed_fields": fields, "before_version": before,
            "after_version": after, "validation": "ok"}


def exec_build_team_v2(tool_input: dict[str, Any], sess: dict[str, Any], *, store: Any,
                       state: Any) -> tuple[dict[str, Any], bool]:
    """``build_team`` on a non-v1 session → ``(tool_result, is_error)`` (module docstring)."""
    from services.api.errors import AppException

    from .chat_worker_tools import _audit_mutation, _queue_receipt

    try:
        session_compose_version(sess)
    except ComposeVersionUnsupported:
        return v1_compose_refusal(sess) or {"error": REFUSAL_CODE}, True
    session_id, tenant_id = str(sess.get("session_id") or ""), str(sess.get("tenant_id") or "")
    element_id = str(tool_input.get("element_id") or "").strip() or None
    answering = element_id is not None or tool_input.get("answer") is True
    before = store.draft_version(session_id)   # the row's version (what update() bumps)
    try:
        if answering:
            result = answer_v2(sess, element_id=element_id, text=state.user_message,
                               tenant_id=tenant_id, locale="vi", actor=state.actor)
        else:
            result = v2_propose_for(sess)(sess, tenant_id=tenant_id, locale="vi")
    except ClarifyError as exc:
        return {"error": exc.code, "message_vi": exc.message_vi}, True
    except AppException as exc:   # the composer's named refusal (stale draft, not runnable…)
        issue = (exc.errors or [None])[0]
        return {"error": getattr(issue, "code", None) or str(exc),
                "message_vi": exc.safe_detail}, True
    except ComposeVersionUnsupported as exc:
        return {"error": REFUSAL_CODE, "compose_version": exc.version,
                "message_vi": "Bộ soạn quy trình mới chưa sẵn sàng trên máy chủ này."}, True
    action = "answer_question" if answering else "build_team"
    receipt = _receipt(result, action=action, before=before,
                       after=store.draft_version(session_id),
                       fields=["team_proposal", "current_graph", "skill_specs"])
    if receipt is None:
        return {"error": "DRAFT_NO_CHANGE",   # e.g. an idempotent re-propose (same request)
                "message_vi": "Bản nháp đã là đội mới nhất — không có gì thay đổi."}, True
    clarify = result.get("clarify") if isinstance(result.get("clarify"), dict) else None
    _audit_mutation(tenant_id, session_id, state.actor, f"chat_{action}_v2",
                    state.phase or "propose", before_state={"version": before},
                    after_state={"version": receipt["after_version"], "via": "chat",
                                 "outcome": (clarify or {}).get("outcome")})
    state.tool_reply = str(tool_input.get("reply") or "")
    out: dict[str, Any] = {"ok": True, "applied": "answer" if answering else "team",
                           "skill_count": len(result.get("skills") or []),
                           "version": receipt["after_version"],
                           "mutation_receipt": _queue_receipt(state, _Receipt(receipt))}
    if clarify:
        out["clarify"] = clarify
        if clarify.get("outcome") == "gap":
            out["message_vi"] = ("Đã hỏi đủ số lần cho phần này mà vẫn chưa rõ — đã ghi là "
                                 "«chưa biểu diễn được». Báo người dùng, không hỏi thêm.")
    return out, False


class _Receipt:
    """Adapter so ``chat_worker_tools._queue_receipt`` (expects ``to_dict`` /
    ``after_version`` / ``action_id``) queues a receipt dict unchanged."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data
        self.after_version = data["after_version"]
        self.action_id = data["action_id"]

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data)


__all__ = ["exec_build_team_v2", "is_v1"]
