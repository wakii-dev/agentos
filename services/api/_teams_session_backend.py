"""DSN validation for the team-session persistence owner — PostgreSQL or nothing.

MR394 Stage 18 / Package 3B. This module used to be the runtime FALLBACK SEAM:
``select_teams_session_backend`` returned the PostgreSQL store for a
``postgresql://``/``postgres://`` DSN and a process-local ``InMemoryTeamsSessionStore``
for anything else — including an EMPTY DSN. That fallback was silent, so a
misconfigured deployment served team drafts out of process memory and lost every
draft on restart without a single error line.

Package 3B removed it. There is one backend; an unusable DSN raises
:class:`NonPostgresTeamsStoreError` from :func:`require_postgres_dsn`, which
``TeamsSessionStore.__init__`` calls before it keeps the DSN. The in-memory double
still exists for tests that need one, but only in the test tree
(``services/tests/_teams_session_double.py``) — production cannot reach it, and no
production module constructs it (proved structurally by
``services/tests/test_teams_session_store_seams.py``).

Infrastructure steering: PostgreSQL only, no in-memory persistence, no
"for convenience" fallback, fail-safe config (production must crash on a missing
critical setting rather than degrade quietly).
"""
from __future__ import annotations


class NonPostgresTeamsStoreError(RuntimeError):
    """The configured DSN cannot back the team-session store.

    Raised at construction time. There is deliberately no degraded mode: a blank or
    non-PostgreSQL ``AGENTOPS_DB_URL`` is a configuration fault, and serving drafts
    from process memory would hide it until the data was already gone.
    """


def is_postgres_url(url: str) -> bool:
    """True when ``url`` is a PostgreSQL DSN the store can drive.

    Scheme match is case-sensitive, exactly as before 3B — the change is what
    happens on a miss, not what counts as a match.
    """
    return bool(url) and url.startswith(("postgresql://", "postgres://"))


def require_postgres_dsn(db_url: str | None) -> str:
    """Return ``db_url`` unchanged, or fail loud.

    The refusal message never echoes the DSN: it can carry an embedded password.
    """
    if not db_url or not is_postgres_url(db_url):
        raise NonPostgresTeamsStoreError(
            "the team-session store requires a postgresql:// (or postgres://) DSN; "
            "AGENTOPS_DB_URL is empty or uses another scheme. There is no in-memory "
            "fallback — configure PostgreSQL."
        )
    return db_url


__all__ = ["NonPostgresTeamsStoreError", "is_postgres_url", "require_postgres_dsn"]
