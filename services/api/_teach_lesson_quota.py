"""The quota policy of ``POST /teach/{id}/chat``, keyed by what the session IS
(spec teach-compose-v2 OQ-RF1-1, B 2026-10-23).

Harness component: **Governance** (who may spend how much model work is tenant data, enforced
at the one chat door) + **Observability** (budget use / refusals are metered).

Two budgets, one door — chosen by the session, never by the client:

* **plain chat** (every v1 / v2 session): the rolling-hour turn quota of AC-8.3, unchanged —
  ``teams_chat_session_limit_per_hour`` per session and ``teams_chat_user_limit_per_hour`` per
  user, through the shared tenant limiter;
* **a v3 lesson** (``process_ir.version.is_lesson`` — every phase, plan included): NOT under the
  turn quota (R-28: a lesson has no turn ceiling). Its guard is a TOKEN budget per sitting
  (``teach_lesson_settings``: tenant admin data, env-seeded): the model tokens the lesson's
  turns spent, counted at the gateway's one door (``llm_metrics_obs.usage_scope``) and summed
  in the shared limiter store (``add_tenant_usage``) under an idle window — a sitting ends
  ``idle_timeout_min`` minutes after its last turn and the next turn starts with the whole
  budget again (pause and resume). A turn that finds the sitting's budget spent is refused
  with the named ``429 LESSON_TOKEN_BUDGET_EXCEEDED`` + a Vietnamese message saying what
  happened and how to continue; nothing of that turn is stored. The check runs BEFORE a turn
  and the charge AFTER it, so one turn can overrun the budget by at most its own spend.
"""
from __future__ import annotations

import logging
from typing import Any, Iterator, Mapping

from fastapi import HTTPException
from prometheus_client import Counter, Histogram

from ..runtime import teach_lesson_settings as lesson_settings
from ..runtime.ai.llm_metrics_obs import UsageMeter, usage_scope
from ..runtime.ai.process_ir.version import is_lesson
from ._teams_rate_limit import add_tenant_usage, check_tenant_limit, peek_tenant_usage

logger = logging.getLogger("agentos.api.teach_lesson_quota")

#: The named refusal of a spent lesson budget (HTTP 429).
LESSON_BUDGET_EXCEEDED = "LESSON_TOKEN_BUDGET_EXCEEDED"

LESSON_BUDGET_TOKENS = Counter(
    "agentos_teach_lesson_budget_tokens_total",
    "Model tokens charged to teach-lesson budgets (OQ-RF1-1)")
LESSON_BUDGET_EXCEEDED_TOTAL = Counter(
    "agentos_teach_lesson_budget_exceeded_total",
    "Lesson chat turns refused because the sitting's token budget was spent")
LESSON_BUDGET_USED_RATIO = Histogram(
    "agentos_teach_lesson_budget_used_ratio",
    "Share of the sitting's token budget used after each lesson turn",
    buckets=(0.1, 0.25, 0.5, 0.75, 0.9, 1.0, 1.5))


def _usage_key(session_id: str) -> str:
    return f"lesson_tokens:{session_id}"


def _settings_store() -> Any:
    from .app import get_store
    return get_store()


def _budget(tenant_id: str) -> tuple[int, int]:
    """``(token budget, idle timeout in seconds)`` of ``tenant_id``'s lessons."""
    store = _settings_store()
    budget = lesson_settings.effective(store, tenant_id, lesson_settings.TOKEN_BUDGET)
    idle_min = lesson_settings.effective(store, tenant_id, lesson_settings.IDLE_TIMEOUT_MIN)
    return budget, idle_min * 60


def _vi_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _budget_refusal(used: int, budget: int, idle_s: int) -> HTTPException:
    idle_min = idle_s // 60
    message = (f"Bài dạy này đã dùng hết hạn mức {_vi_int(budget)} token của lượt dạy hiện tại "
               f"(đã dùng {_vi_int(used)}). Bài dạy vẫn được giữ nguyên: anh/chị nghỉ {idle_min} "
               "phút rồi dạy tiếp, hoặc nhờ quản trị viên nâng “Hạn mức token mỗi lượt dạy” "
               "trong Cài đặt → Ngân sách bài dạy.")
    return HTTPException(429, {
        "error": LESSON_BUDGET_EXCEEDED, "code": LESSON_BUDGET_EXCEEDED,
        "message_vi": message, "detail": message,
        "used_tokens": used, "budget_tokens": budget, "idle_timeout_min": idle_min})


def check_chat_quota(sess: Mapping[str, Any], *, tenant_id: str, session_id: str,
                     username: str, session_limit: int, user_limit: int) -> bool:
    """Refuse the turn (``HTTPException`` 429) when its budget is spent; ``True`` = the turn
    is a lesson turn (wrap its events with :func:`metered`), ``False`` = plain chat."""
    if is_lesson(dict(sess)):
        budget, idle_s = _budget(tenant_id)
        used = peek_tenant_usage(tenant_id, _usage_key(session_id), idle_s)
        if used >= budget:
            LESSON_BUDGET_EXCEEDED_TOTAL.inc()
            raise _budget_refusal(used, budget, idle_s)
        return True
    if not check_tenant_limit(tenant_id, f"chat:{session_id}", session_limit, 3600):
        raise HTTPException(429, {"error": "RATE_LIMITED",
                                  "detail": f"chat limit exceeded ({session_limit}/session/hr)"})
    if not check_tenant_limit(tenant_id, f"chat_user:{username}", user_limit, 3600):
        raise HTTPException(429, {"error": "RATE_LIMITED",
                                  "detail": f"chat limit exceeded ({user_limit}/user/hr)"})
    return False


def _charge(tenant_id: str, session_id: str, tokens: int) -> None:
    """Add a finished turn's tokens to its sitting (restarting the idle window). Never
    raises: the turn already happened; a store problem is logged, not turned into a 500."""
    try:
        budget, idle_s = _budget(tenant_id)
        total = add_tenant_usage(tenant_id, _usage_key(session_id), tokens, idle_s)
        LESSON_BUDGET_TOKENS.inc(tokens)
        LESSON_BUDGET_USED_RATIO.observe(total / budget if budget else 0.0)
    except Exception:  # noqa: BLE001 — accounting after the fact must not break the stream
        logger.exception("lesson budget: charging %s tokens to %s failed", tokens, session_id)


def metered(events: Iterator[dict[str, Any]], *, tenant_id: str,
            session_id: str) -> Iterator[dict[str, Any]]:
    """``events`` with every model call of the turn charged to the lesson's sitting.

    Each ``next()`` runs inside its own :func:`usage_scope` (the route drives the generator
    one ``asyncio.to_thread(next)`` at a time, so a scope may not span two of them); the
    charge happens once, when the stream ends, is closed, or fails."""
    meter = UsageMeter()
    try:
        while True:
            with usage_scope(meter):
                try:
                    event = next(events)
                except StopIteration:
                    return
            yield event
    finally:
        close = getattr(events, "close", None)
        if close is not None:
            close()
        _charge(tenant_id, session_id, meter.tokens)


__all__ = ["LESSON_BUDGET_EXCEEDED", "check_chat_quota", "metered"]
