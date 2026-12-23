"""Shadow checks: replay each legacy guard verdict against the Guard Plane."""
from __future__ import annotations

import logging
import threading

from .engine import GuardVerdict
from .guard_plane_client import GuardPlaneClient, Shadow, Verdict
from .prompt import format_output_shown

# Donor skeleton: product surfaces were removed in the dead-code cleanup, so the
# shadow replays under this telemetry label until a caller passes its own surface.
_SHADOW_SURFACE = "kb_chat"

logger = logging.getLogger("agentos.runtime.ai.guard.shadow")

# Above the engine's largest deadline (2000 ms) plus its 50 ms grace; a timeout is no agreement.
_TIMEOUT_S = 2.1

_lock = threading.Lock()
_shadow: Shadow | None = None


def get_shadow() -> Shadow | None:
    """Build the shadow once, on first use, and only while a Guard Plane URL is set."""
    global _shadow
    from services.api.config import settings

    if not settings.guard_plane_url:
        return None
    if _shadow is None:
        with _lock:
            if _shadow is None:
                client = GuardPlaneClient(
                    settings.guard_plane_url, settings.guard_plane_token, timeout_s=_TIMEOUT_S
                )
                _shadow = Shadow(client, allow_rate=settings.guard_plane_shadow_allow_rate)
    return _shadow


def judged_output(text: str, shown: str | None) -> str:
    """The text the legacy output guard judges: the shown tail, then the new text."""
    ctx = format_output_shown(shown)
    return f"{ctx}\n\n{text}" if ctx else text


def shadow_check(
    check_id: str, hook: str, text: str, context: str | None, legacy: GuardVerdict,
    *, shown: str | None = None,
) -> None:
    """Submit the legacy verdict and the checked text to the Guard Plane shadow."""
    try:
        from . import guard_plane_input

        if hook == "input" and guard_plane_input.input_mode() == "enforce":
            return  # the verdict being shadowed already came from the Guard Plane
        if hook == "output" and guard_plane_input.output_mode() == "enforce":
            return  # the verdict being shadowed already came from the Guard Plane
        shadow = get_shadow()
        if shadow is None:
            return
        verdict = Verdict(legacy.action, legacy.category, legacy.direction, legacy.source,
                          legacy.policy_version, False)
        shadow.submit(check_id=check_id, surface=_SHADOW_SURFACE, hook=hook,
                      text=judged_output(text, shown), context=context, legacy=verdict)
    except Exception as exc:
        logger.warning("guard plane shadow failed: %s", type(exc).__name__)
