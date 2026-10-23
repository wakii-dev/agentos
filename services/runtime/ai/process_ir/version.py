"""Teach-session compose version + the v1/v2 door guard (spec teach-compose-v2 R-14, D-13, D-20).

Harness component: **Governance** (a tenant switch decides which composer a NEW session
gets; every compose door then follows the session, never the switch) + **Validation**
(a session the running code cannot compose is refused by name, never composed wrong).

The contract (D-13 / D-20):

* ``team_sessions.data.compose_version`` ∈ {``"v1"``, ``"v2"``, ``"v3"``} is stamped ONCE, when the
  session is created (:func:`stamp_new_session`). A missing key is ``"v1"`` — every session
  created before this module existed keeps the v1 composer.
* The tenant flag :data:`FLAG_COMPOSE_V2` (``admin_flags.FEATURE_FLAGS``, toggled through the
  audited ``PUT /admin/tenant-flags`` + the admin "Cờ tính năng" screen) decides the version
  of NEW sessions only: ON ⇒ ``"v3"`` (the teaching loop, D-30; a stamped ``"v2"`` session
  keeps the one-shot v2 path until it closes). OFF / unset / unreadable ⇒ ``"v1"`` (fail-safe OFF, like
  ``intake.from_example``). A stamped session never re-reads the flag: turning the flag off
  sends new sessions to v1 at once while an open v2 draft keeps composing with v2 (moving it
  to v1 mid-way would mix two contracts — silent-wrong).
* Every v1 compose door (``POST /propose``, the chat ``build_team`` tool, the analysis
  re-ground) asks :func:`is_v1` / :func:`v1_compose_refusal` first, so a v2 session never
  reaches ``team_compose.compose_team_from_analysis``. A version this code does not know
  (a newer image wrote it) is refused with :data:`REFUSAL_CODE`.
* The v2 composer is reached only through :func:`propose_v2_entry` — the D-20 entry point
  ``process_ir.compose.propose_v2`` imported lazily. Until that module ships, the v2 branch
  raises :class:`ComposeVersionUnsupported` (named, resolvable) instead of composing.
* A ``"v3"`` session (:func:`is_lesson`) is a teaching lesson (D-29/D-30): its plan phase IS
  ``propose_v2`` (so :func:`v2_propose_for` serves it), and from the skills phase on every
  chat turn and every ``/teach/{id}/lesson`` door goes through the skill loop.

Pure data + one lazy flag read; no LLM.
"""
from __future__ import annotations

import importlib
import logging
from typing import Any, Callable

logger = logging.getLogger("agentos.runtime.ai.process_ir.version")

#: The session-blob key carrying the version (D-20).
COMPOSE_VERSION_KEY = "compose_version"
COMPOSE_V1 = "v1"
COMPOSE_V2 = "v2"
#: The teaching loop (D-30): plan = ``propose_v2``, then skills → wiring → exam.
COMPOSE_V3 = "v3"
#: Versions this code can compose. Anything else on a session is refused, never guessed.
KNOWN_VERSIONS: frozenset[str] = frozenset({COMPOSE_V1, COMPOSE_V2, COMPOSE_V3})
#: Versions whose plan is composed by the D-20 ``propose_v2`` entry point.
_PROPOSE_V2_VERSIONS: frozenset[str] = frozenset({COMPOSE_V2, COMPOSE_V3})
#: The tenant flag (registered in ``services.runtime.admin_flags.FEATURE_FLAGS``).
FLAG_COMPOSE_V2 = "teach.compose_v2"
#: The refusal code (D-13): a session whose version this image cannot compose.
REFUSAL_CODE = "COMPOSE_VERSION_UNSUPPORTED"
#: The D-20 v2 entry point (written by T-8): ``propose_v2(session, *, tenant_id, locale)``.
V2_COMPOSE_MODULE = "services.runtime.ai.process_ir.compose"
V2_PROPOSE_FN = "propose_v2"


class ComposeVersionUnsupported(RuntimeError):
    """This code cannot compose the session's version — refused by name (D-13).

    ``version`` is the session's stamped version (``"?"`` for a non-string value);
    ``code`` is always :data:`REFUSAL_CODE`."""

    code = REFUSAL_CODE

    def __init__(self, version: str, reason: str) -> None:
        super().__init__(f"{REFUSAL_CODE}: compose_version={version!r} — {reason}")
        self.version = version
        self.reason = reason


def session_compose_version(session: dict[str, Any] | None) -> str:
    """The session's stamped version; a missing / ``None`` key is ``"v1"`` (D-13).

    Raises :class:`ComposeVersionUnsupported` for any other value (an unknown version, or a
    non-string) — a door must refuse it rather than pick a composer for it."""
    raw = (session or {}).get(COMPOSE_VERSION_KEY)
    if raw is None:
        return COMPOSE_V1
    if isinstance(raw, str) and raw in KNOWN_VERSIONS:
        return raw
    shown = raw if isinstance(raw, str) else "?"
    raise ComposeVersionUnsupported(shown, "unknown compose version on the session")


def is_v1(session: dict[str, Any] | None) -> bool:
    """True iff the v1 composer may touch this session (stamped v1 or unstamped).

    Never raises: an unknown version is simply not v1 (the caller then leaves it alone)."""
    try:
        return session_compose_version(session) == COMPOSE_V1
    except ComposeVersionUnsupported:
        return False


def is_lesson(session: dict[str, Any] | None) -> bool:
    """True iff ``session`` is a v3 teaching lesson (D-30). Never raises."""
    try:
        return session_compose_version(session) == COMPOSE_V3
    except ComposeVersionUnsupported:
        return False


def v1_compose_refusal(session: dict[str, Any] | None) -> dict[str, Any] | None:
    """``None`` when a v1 door may compose ``session``; else a tool-result error dict.

    Used by the chat ``build_team`` tool: a v2 (or unknown-version) session is never built by
    the v1 composer there — the v2 compose/clarify path owns it (D-20)."""
    if is_v1(session):
        return None
    version = (session or {}).get(COMPOSE_VERSION_KEY)
    return {
        "error": REFUSAL_CODE,
        "compose_version": version if isinstance(version, str) else "?",
        "message_vi": "Bản nháp này dùng bộ soạn quy trình mới; dựng đội bằng nút "
                      "“Đề xuất đội” của bản nháp thay vì công cụ này.",
    }


def compose_version_for_new_session(tenant_id: str, *,
                                    read_override: Callable[[str, str], bool | None]) -> str:
    """The version a NEW session of ``tenant_id`` gets: ``"v3"`` iff the tenant flag is ON (D-30).

    ``read_override(flag_key, tenant_id)`` returns the tenant's override or ``None``; an
    unset override falls to the registry default (OFF). ANY error reading the flag ⇒ ``"v1"``
    (fail-safe: the new composer is opt-in and must never switch on because the config table
    is briefly unreachable)."""
    try:
        override = read_override(FLAG_COMPOSE_V2, tenant_id)
        if override is None:
            from services.runtime.admin_flags import get_flag

            flag = get_flag(FLAG_COMPOSE_V2)
            override = bool(flag.default_resolver()) if flag is not None else False
    except Exception:  # noqa: BLE001 - opt-in flag: a read failure is OFF, never a crash
        logger.warning("compose_version: flag read failed for %s; new session is v1",
                       tenant_id, exc_info=True)
        return COMPOSE_V1
    return COMPOSE_V3 if override else COMPOSE_V1


def stamp_new_session(store: Any, session_id: str, tenant_id: str) -> str:
    """Stamp ``compose_version`` on a JUST-created session (once; D-13) and return it.

    The two creation doors (``POST /teach/from-requirement`` and the Portal chat teach
    opener) call this right after ``create_session``. A crash between the two writes leaves
    the session unstamped = v1, the safe default. The flag is read through the API's ONE
    tenant-override reader (lazy import: only the API process creates sessions)."""
    from services.api.config_flags import _tenant_flag_override

    version = compose_version_for_new_session(tenant_id, read_override=_tenant_flag_override)
    store.update(session_id, **{COMPOSE_VERSION_KEY: version})
    return version


def propose_v2_entry() -> Callable[..., dict[str, Any]]:
    """The D-20 v2 propose function, imported lazily.

    Raises :class:`ComposeVersionUnsupported` when the v2 composer module is not installed
    in this image (or lacks ``propose_v2``). Any OTHER import failure inside that module is a
    real defect and propagates (fail-loud) — it is not disguised as "unsupported"."""
    try:
        module = importlib.import_module(V2_COMPOSE_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != V2_COMPOSE_MODULE:
            raise
        raise ComposeVersionUnsupported(COMPOSE_V2, "the v2 composer is not installed") from exc
    fn = getattr(module, V2_PROPOSE_FN, None)
    if not callable(fn):
        raise ComposeVersionUnsupported(COMPOSE_V2, f"{V2_PROPOSE_FN} is not available")
    return fn


def v2_propose_for(session: dict[str, Any] | None) -> Callable[..., dict[str, Any]]:
    """The v2 propose function for a v2 session or the plan phase of a v3 lesson (D-30):
    validates the stamp (an unknown version raises :class:`ComposeVersionUnsupported`) then
    resolves :func:`propose_v2_entry`. Refuses a v1 session — calling v2 on it would be the
    mirror-image contract mix."""
    version = session_compose_version(session)
    if version not in _PROPOSE_V2_VERSIONS:
        raise ComposeVersionUnsupported(version, "only a v2/v3 session is composed by v2")
    return propose_v2_entry()


__all__ = [
    "COMPOSE_V1", "COMPOSE_V2", "COMPOSE_V3", "COMPOSE_VERSION_KEY", "ComposeVersionUnsupported",
    "FLAG_COMPOSE_V2", "KNOWN_VERSIONS", "REFUSAL_CODE", "compose_version_for_new_session",
    "is_lesson", "is_v1", "propose_v2_entry", "session_compose_version", "stamp_new_session", "v2_propose_for",
    "v1_compose_refusal",
]
