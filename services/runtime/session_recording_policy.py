"""Derive a session's "logged in" success marker from the taught recording.

WHY THIS EXISTS
---------------
Before this module the ONE way a probe could conclude a session is ALIVE was a regex
typed by hand into ``portal_catalog.success_pattern`` and matched against the settled
URL. Nobody can know that regex in advance — it is the URL an *authenticated* user lands
on, which is only observable by logging in once. When it is wrong the failure is silent
and total: every LIVE session on that portal caps out at the settle ceiling and types as
``unknown``, the fail-closed gate refuses every run, and the operator signal blames the
browser pool.

Measured on CI 2026-07-28: ``report_frt`` carried ``signin-oidc|/home|dashboard``. The
authenticated landing page is ``https://report.frt.vn/report/ict/serviceRequestReport``,
which matches none of the three. Worse, the only token that *could* match —
``signin-oidc`` — names the transient OIDC callback, a hop that an already-authenticated
navigation skips entirely. So the pattern could only ever match while the session did NOT
yet exist. Every live session was refused; every dead one was correctly reported dead,
which is exactly why the fault read as "probing works, sessions are just broken".

The system already holds the right answer and no code read it. A taught recording stores
``session_phase_end`` — the seq of the first step AFTER login — and the replay engine
already treats ``seq >= session_phase_end`` as the post-login half
(``replay_engine.py``). The URL at that boundary is, by construction, "where you are once
you are logged in". This module turns that observation into a success marker.

SAFETY
------
This widens what counts as ALIVE, so every rule here fails toward *not* concluding alive:

* an auth-shaped boundary URL is REJECTED (``is_auth_context``) — otherwise a portal whose
  recording happens to pause on the OIDC callback would automatically recreate the very
  bug this module fixes, and do it silently;
* a root or near-empty path is REJECTED — ``/`` would match every URL on earth and turn
  the probe into a rubber stamp;
* the derived marker is a REGEX-ESCAPED LITERAL path, never a pattern fragment, and it is
  ANCHORED at a path-segment boundary — the probe matches with a bare ``re.search``, so an
  unanchored ``/app`` would also "prove life" on ``/apple`` or ``/app-session-expired``.
  A wrong derivation therefore yields ``unknown`` (refuse, ask a human), never a false
  ALIVE.

It is additive: the hint is OR-ed with whatever the catalog already had, so a portal that
works today keeps working and a curated pattern is never overwritten.
"""
from __future__ import annotations

import json
import logging
import re
from urllib.parse import urlsplit

from .session_probe_urls import is_auth_context

logger = logging.getLogger(__name__)

#: A derived path must carry at least one real segment beyond "/" before it may serve as
#: proof of life. ``/a`` is accepted (some portals really are that terse); ``/`` and ``""``
#: are not — they match everything.
_MIN_PATH_LEN = 2


def _steps_of(recorded_steps: object) -> list[dict]:
    """Normalise the stored recording payload to a list of step dicts.

    ``recorded_steps`` arrives as a JSON column that psycopg may hand back already decoded
    (``json``/``jsonb``) or as text, depending on the column type and row factory. Accept
    both rather than assuming one, and treat anything else as "no steps" — a malformed
    recording must degrade to "no hint", never raise into the probe path.
    """
    if isinstance(recorded_steps, str):
        try:
            recorded_steps = json.loads(recorded_steps)
        except (json.JSONDecodeError, TypeError):
            return []
    if not isinstance(recorded_steps, list):
        return []
    return [s for s in recorded_steps if isinstance(s, dict)]


def _url_of(step: dict) -> str | None:
    """The URL a step navigated to, across the shapes the recorder writes."""
    for key in ("url", "target_url"):
        value = step.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    params = step.get("params")
    if isinstance(params, dict):
        value = params.get("url")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _seq_of(step: dict) -> int:
    """A step's replay ``seq`` with the SAME fallback the replay engine uses
    (``step.get("seq", 0)``): a missing/non-int ``seq`` counts as 0, i.e. login-phase.

    Falling back to list position instead (an earlier draft did) would let a recording
    the replay engine treats as ENTIRELY login-phase still mint a success marker — the
    docstring promise "same predicate as the replay engine" must hold for the fallback
    too, and 0 fails toward "no hint".
    """
    seq = step.get("seq")
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else 0


def login_boundary_seq(recorded_steps: object) -> int:
    """``session_phase_end`` implied by a ``__login_phase_end`` marker, or ``0``.

    The marker is a row in the steps array; the column is an integer. One rule
    converts between them, used by every writer that ingests steps it did not
    renumber itself (the Cowork machine recording, ``POST /devices/recordings``):
    the boundary is the seq of the first step **after** the marker, which is
    exactly the predicate the replay engine reads (``seq >= session_phase_end``,
    see :func:`post_login_url`) and what the extension's ``replayStartIndex``
    computes on the machine (``apps/cowork-extension/src/steps.ts``).

    ``0`` means "no boundary" — replay everything — which is the safe direction
    to be wrong in: replaying a sign-in that already happened is visible and
    recoverable, while skipping real work is not. With several markers (a
    re-``detect`` can append one, TD-0217) the LAST one wins: the boundary is
    where login *ends*.
    """
    steps = _steps_of(recorded_steps)
    boundary = 0
    for step in sorted(steps, key=_seq_of):
        if step.get("action") == "__login_phase_end":
            boundary = _seq_of(step) + 1
    return boundary


def post_login_url(recorded_steps: object, session_phase_end: object) -> str | None:
    """The first URL the recording reaches at/after the login boundary, or ``None``.

    Uses the SAME boundary predicate as the replay engine (``seq >= session_phase_end``,
    missing ``seq`` counting as 0 — see :func:`_seq_of`) so the two can never disagree
    about where login ends. Steps are ordered by their recorded ``seq`` (stable, so a
    StepEditor-edited recording with gaps in ``seq`` keeps its intent).

    Returns ``None`` when there is no boundary (an unset/zero ``session_phase_end`` means
    the recording was never split into login/work phases, so nothing here is evidence of
    being past a login).
    """
    try:
        boundary = int(session_phase_end)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if boundary <= 0:
        return None
    steps = _steps_of(recorded_steps)
    if not steps:
        return None
    for step in sorted(steps, key=_seq_of):
        if _seq_of(step) < boundary:
            continue
        if step.get("action") == "__login_phase_end":
            # The boundary ANNOTATION itself, not a real navigation (replay_engine strips
            # it for the same reason). Keep scanning for the first real page.
            continue
        url = _url_of(step)
        if url:
            return url
    return None


def success_hint_from_recording(
    recorded_steps: object, session_phase_end: object, *, session_key: str = ""
) -> str | None:
    """A regex-escaped literal path that proves "logged in", or ``None``.

    ``None`` is the safe answer and is returned for every doubtful case: no boundary, no
    post-login URL, an unparseable or non-web URL, an auth-shaped URL, or a path too
    short to discriminate. See the module docstring for why each rejection matters.

    The marker is anchored at a path-segment boundary (``(?=[/?#]|$)``): the probe's
    matcher is a bare ``re.search`` over the settled URL, and an UNanchored ``/app``
    would also match ``/apple`` or ``/app-session-expired`` — pages a portal serves to
    the logged-OUT, which would turn the hint into a false proof of life.
    """
    url = post_login_url(recorded_steps, session_phase_end)
    if not url:
        return None
    if is_auth_context(url):
        # The recording's boundary landed inside the auth flow (a callback hop, or a
        # mis-set phase end). Deriving from it would mint exactly the broken marker this
        # module exists to replace, so refuse and leave the catalog in charge.
        logger.info(
            "session %s: recording boundary URL is auth-shaped → no success hint derived",
            session_key or "?",
        )
        return None
    try:
        path = urlsplit(url).path or ""
    except ValueError:
        return None
    if not path.startswith("/"):
        # Not a web page path (``about:blank`` → "blank", ``data:`` payloads, a bare
        # word). Deriving from it would mint a free-floating token that can match
        # anywhere in any URL, so refuse.
        logger.info(
            "session %s: recording boundary URL is not a web path → no success hint derived",
            session_key or "?",
        )
        return None
    path = path.rstrip("/") if path != "/" else path
    if len(path) < _MIN_PATH_LEN:
        logger.info(
            "session %s: recording boundary path %r is too broad → no success hint derived",
            session_key or "?", path,
        )
        return None
    return re.escape(path) + r"(?=[/?#]|$)"


def widen_success_pattern(pattern: str | None, hint: str | None) -> str | None:
    """OR ``hint`` into ``pattern``. Additive by construction — never replaces.

    A curated catalog pattern keeps working exactly as before and keeps precedence in the
    alternation; the hint only adds a page the operator never had to name. Returns the
    unchanged input when there is nothing to add, so callers can assign unconditionally.
    """
    if not hint:
        return pattern
    if not pattern or not pattern.strip():
        return hint
    if hint in pattern:
        return pattern
    return f"{pattern}|{hint}"


__all__ = [
    "login_boundary_seq",
    "post_login_url",
    "success_hint_from_recording",
    "widen_success_pattern",
]
