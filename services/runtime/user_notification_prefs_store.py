"""Per-user notification channel preferences — read/write helpers.

Backs the personal ``/settings`` page's notification-channel toggles. Four
booleans per user: ``in_app`` / ``email`` / ``teams`` / ``zalo``, keyed by the
caller's identity (``Principal.username``).

Stored in a dedicated ``user_notification_prefs`` table (username PK + 4 boolean
columns + ``updated_at``) so it is cheap to read/write and trivially per-user. A
new table (rather than the generic ``tenant_config`` KV store) is correct here:
these are SELF prefs keyed by user, not tenant config.

FAIL-SAFE: a missing row → in-code defaults (:data:`DEFAULT_PREFS` — ``in_app``
on, others off). A store fault on READ degrades to those defaults (never raises);
WRITE faults surface to the caller (the route maps them to 503) so a user is
never told a save succeeded when it did not.

Booleans are persisted as native Postgres BOOLEAN and coerced back to ``bool``
on read.
"""
from __future__ import annotations

import logging
from typing import Any

from ._store_base import now_iso

logger = logging.getLogger("agentops.runtime.user_notification_prefs_store")

CHANNELS = ("in_app", "email", "teams", "zalo")

# Fail-safe defaults: in-app on, every external channel off (least surprising,
# least noisy — a user opts IN to email/Teams/Zalo).
DEFAULT_PREFS: dict[str, bool] = {
    "in_app": True,
    "email": False,
    "teams": False,
    "zalo": False,
}

# DB-layer errors we tolerate ONLY on read (table absent pre-migration). Narrowed
# from a bare ``except Exception`` so genuine bugs still surface.
_db_error_types: list[type[BaseException]] = []
try:  # psycopg (Postgres) — present for the real store.
    import psycopg as _psycopg

    _db_error_types.append(_psycopg.Error)
except ImportError:  # pragma: no cover - psycopg is a hard dependency in prod
    pass
_DB_ERRORS: tuple[type[BaseException], ...] = tuple(_db_error_types)


def get_prefs(store: Any, username: str) -> dict[str, bool]:
    """Return the user's channel prefs, or :data:`DEFAULT_PREFS` if none saved.

    Tolerates the table being absent (pre-migration) and any DB-layer read fault
    by returning the defaults — the personal settings page must always render."""
    sql = (
        "SELECT in_app, email, teams, zalo FROM user_notification_prefs "
        "WHERE username = %s"
    )
    try:
        with store._conn() as c:
            row = store._fetchone(c, sql, (username,))
    except _DB_ERRORS as exc:
        logger.debug("user_notification_prefs: read fault for %s → defaults: %s",
                     username, exc)
        return dict(DEFAULT_PREFS)
    if not row:
        return dict(DEFAULT_PREFS)
    data = dict(row)
    return {ch: bool(data.get(ch)) for ch in CHANNELS}


def set_prefs(store: Any, username: str, prefs: dict[str, bool]) -> None:
    """Idempotent upsert of the four channel booleans for ``username``.

    Raises on a real store fault (the route maps it to 503) — no silent success.
    """
    now = now_iso()
    # Bind Python bool, NOT 0/1: the Postgres columns are BOOLEAN and psycopg3 does
    # NOT implicitly cast int→boolean ("column is of type boolean but expression is
    # of type integer").
    values = tuple(bool(prefs.get(ch, DEFAULT_PREFS[ch])) for ch in CHANNELS)
    sql = (
        "INSERT INTO user_notification_prefs "
        "(username, in_app, email, teams, zalo, updated_at) "
        "VALUES (%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (username) DO UPDATE SET "
        "in_app=EXCLUDED.in_app, email=EXCLUDED.email, teams=EXCLUDED.teams, "
        "zalo=EXCLUDED.zalo, updated_at=EXCLUDED.updated_at"
    )
    with store._conn() as c:
        store._exec(c, sql, (username, *values, now))
