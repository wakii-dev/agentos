"""Transaction-scoped access to one ``team_sessions`` row — MR394 Stage 18 / 3B.

Why this module exists (TD-0086)
--------------------------------
``TeamsSessionStore._conn()`` opens a FRESH connection per call, so the pre-3B
public methods each ran in their own transaction: ``get()`` then ``update()``
could never hold one lock across the read and the write, and no amount of
composing the two could produce a compare-and-set. The lock therefore needs a
transaction-scoped API of its own, added BEFORE the CAS — that is
:class:`LockedSession` plus ``TeamsSessionStore.locked_session``.

Shape
-----
``locked_session`` opens one connection (psycopg 3, ``autocommit=False``), runs

    SELECT data FROM team_sessions WHERE id = %s [AND tenant_id = %s] FOR UPDATE

and yields a :class:`LockedSession` holding the freshly-read blob and the live
cursor. Every write the caller performs goes through :meth:`LockedSession.merge`,
so it runs on the SAME connection inside the SAME transaction while the row lock
is held. Leaving the block commits; raising rolls back — the documented psycopg 3
connection-context behaviour, which is why a fail-loud transition cannot leave a
partial write behind.

``FOR UPDATE`` (not ``SKIP LOCKED``) is deliberate: a competing start must WAIT
for the winner and then observe its committed generation, which is what makes
latest-start-wins total. ``SKIP LOCKED`` would let the second start silently read
a stale generation and mint a duplicate revision. Under Read Committed a blocked
``FOR UPDATE`` re-evaluates its predicate after acquiring the lock, so the blob
handed to the caller is the winner's post-commit row; PostgreSQL's own guidance is
that an actual UPDATE must be performed while the lock is held, and every
transition here does exactly that.
"""
from __future__ import annotations

from typing import Any


class LockedSession:
    """One ``team_sessions`` row, locked, plus the cursor that locked it.

    Not constructed directly — ``TeamsSessionStore.locked_session`` yields it.
    ``data`` is the blob as of the locking ``SELECT``; ``merge`` writes through the
    same cursor so no second connection can interleave.
    """

    __slots__ = ("session_id", "tenant_id", "data", "_cursor")

    def __init__(
        self,
        *,
        session_id: str,
        tenant_id: str | None,
        data: dict[str, Any],
        cursor: Any,
    ) -> None:
        self.session_id = session_id
        self.tenant_id = tenant_id
        self.data = data
        self._cursor = cursor

    def merge(
        self,
        patch: dict[str, Any],
        *,
        expect_generation: int | None = None,
        expect_run_id: str | None = None,
    ) -> int:
        """Top-level shallow-merge ``patch`` into the locked row → affected rowcount.

        The predicate always carries ``id``, and ``tenant_id`` whenever the lock was
        taken with one (closing TD-0083 for every write that reaches PostgreSQL
        through a transition). When ``expect_generation``/``expect_run_id`` are given
        the statement becomes the completion COMPARE-AND-SET: the JSONB authority is
        compared as JSONB (``data->'trial_generation' = to_jsonb(%s::bigint)``) rather
        than cast to int, so a corrupt stored value can only fail to match — it can
        never raise a cast error from inside the predicate. A rowcount of 0 is
        returned, never swallowed; the caller decides whether that means *missing* or
        *stale*.

        The compare-and-set is ALL-OR-NOTHING (senior review [P1]): passing only one of
        the two expectations is refused instead of emitting half a predicate, so no
        caller can degrade the CAS to "generation only" (or "run id only") by omitting
        an argument.
        """
        from psycopg.types.json import Json

        from .teams_trial_state import ContradictoryTrialWriteError

        if (expect_generation is None) != (expect_run_id is None):
            raise ContradictoryTrialWriteError(
                "a compare-and-set needs BOTH the expected generation and the expected "
                f"active run id (got generation={expect_generation!r}, "
                f"run_id={expect_run_id!r}) — half a predicate is not a compare-and-set"
            )

        sql = "UPDATE team_sessions SET data = data || %s::jsonb, updated_at = NOW() WHERE id = %s"
        params: list[Any] = [Json(patch), self.session_id]
        if self.tenant_id is not None:
            sql += " AND tenant_id = %s"
            params.append(self.tenant_id)
        if expect_generation is not None:
            # Literal key names — never interpolated. Compared AS JSONB so a corrupt
            # stored value cannot raise a cast error from inside the predicate.
            sql += " AND data->'trial_generation' = to_jsonb(%s::bigint)"
            params.append(expect_generation)
        if expect_run_id is not None:
            sql += " AND data->>'active_trial_run_id' = %s"
            params.append(expect_run_id)
        self._cursor.execute(sql, tuple(params))
        return int(self._cursor.rowcount)


__all__ = ["LockedSession"]
