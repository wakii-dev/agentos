"""Golden-run pre-flight: refuse to run while a tenant's KB chatbot is paused (R-40, D-18).

Spec ``kb-doc-faq-lifecycle`` v2 T-15. With the kill switch OFF every turn comes back as
the fixed pause notice (verdict ``paused``), so a golden run would "measure" a wall of
notices and file it as a quality collapse. The runner therefore asks the SAME door an
employee's chat asks (``GET /kb/chat-switch/notice``, through the ingress, as the account
that will ask the conversations) before the first turn, and stops with a clear message.

Fail-loud both ways: an unreachable / refused notice read is an error too — a run whose
pre-condition could not be checked is not evidence. Split out of ``kb_golden_run`` (at its
500-LOC budget, rules §6.2).
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from services.runtime.migrations._kb_vocab import CHAT_SWITCH_ON

#: The notice route (``api/routes_kb_chat_switch``), relative to ``--base-url``.
NOTICE_PATH = "/kb/chat-switch/notice"
#: ``kb_chat_switch.state`` of a chatbot that answers (one vocabulary, ``_kb_vocab``).
STATE_ON = CHAT_SWITCH_ON


class ChatbotPaused(RuntimeError):
    """A tenant's switch is not ``on`` (or could not be read): the run must not start."""


async def assert_answering(
    http: Any, base_url: str, users: Mapping[str, str],
    token: Callable[[str], Awaitable[str]],
) -> None:
    """Raise :class:`ChatbotPaused` unless EVERY tenant in ``users`` (tenant → asking
    account) reads ``state == "on"``. ``token`` is the runner's own login (cached)."""
    base = base_url.rstrip("/")
    for tenant, username in sorted(users.items()):
        response = await http.get(f"{base}{NOTICE_PATH}", headers={
            "Authorization": f"Bearer {await token(username)}"})
        if response.status_code != 200:
            raise ChatbotPaused(
                f"cannot read the KB kill switch of tenant {tenant!r} as {username!r}: "
                f"HTTP {response.status_code} on {NOTICE_PATH} — refusing to run")
        state = str((response.json() or {}).get("state") or "")
        if state != STATE_ON:
            raise ChatbotPaused(
                f"the KB chatbot of tenant {tenant!r} is paused (kill switch state="
                f"{state or 'unknown'}): every turn would return the pause notice. Turn it "
                "back on (Quản trị KB → Cấu hình → Kill switch) before a golden run.")


__all__ = ["NOTICE_PATH", "STATE_ON", "ChatbotPaused", "assert_answering"]
