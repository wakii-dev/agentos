"""Sent is not done until the destination says so: the ``confirm`` half of ``folder_transfer``
(spec ``cowork-folder-transfer`` R-12, D-26…D-28). Mixed into ``folder_transfer._Transfer``.

Harness mapping (rules G0): **Validation** over **Orchestration**. An unconfirmed file is not
in the destination's records, so asking again is always safe, and so is sending again a file
the destination says it never got. That answers what a lost upload answer leaves open:

    uploaded | uncertain ── confirm ──► confirmed (then moved)
                               ├──────► never received ⇒ pending, under a new wire id
                               ├──────► file refused   ⇒ failed
                               └──────► no answer      ⇒ stays as it is, asked again later
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from ..devices import file_transfers as ledger
from . import folder_transfer_plan as planning
from ._db_uow import activity_connection
from .folder_transfer_refusal import NOT_CONFIRMED, NOT_RECEIVED, Refused

logger = logging.getLogger("agentos.runtime.activities.folder_transfer")

#: Waits before the same file is asked about again in one pass.
CONFIRM_DELAYS_S = (5, 20)
#: After the walk: how often, and for how long, the files still without an answer are asked
#: about. Then they are reported, and the next run asks again.
CONFIRM_EVERY_SECONDS = 60.0
CONFIRM_WAIT_SECONDS = 30 * 60
#: Sends of one file the destination keeps saying it never got.
SENDS = 3


class ConfirmMixin:
    """Needs ``plan``, ``tools``, ``store``, ``ctx``, ``run_id``, ``_deliver``, ``_late``,
    ``_result``, ``_mark``, ``_queue_move``, ``_assert_running``."""

    async def _send(self: Any, row: dict, stop: str | None) -> tuple[str, str | None]:
        """``(state, code)`` of one file, or :class:`Refused`."""
        if self.plan.confirm is None:
            return await self._deliver(row, stop)
        for _ in range(SENDS):
            state, code = await self._deliver(row, stop)
            with activity_connection(self.ctx, self.store) as connection:
                # As the ledger has it now: a later pass must not take it for an unsent file.
                row.update(ledger.current(self.store, connection,
                                          transfer_id=row["transfer_id"]))
            if state in (ledger.CONFIRMED, ledger.MOVED):
                return state, code
            if row["state"] not in (ledger.UPLOADED, ledger.UNCERTAIN):
                continue  # another attempt moved it on: take it from there
            if not row["receipt"]:  # sent before the step had a ``confirm``: nothing to ask with
                raise Refused("uncertain")
            if await self._confirm(row, stop):
                return ledger.CONFIRMED, None
        raise Refused(NOT_RECEIVED, outside=True)

    async def _confirm(self: Any, row: dict, stop: str | None = None) -> bool:
        """True = taken. False = the row changed (never received, or another attempt moved
        it): deliver it as it now stands."""
        unanswered = False
        for delay in (*CONFIRM_DELAYS_S, None):
            if self._late() or stop == "destination_down":
                raise Refused(NOT_CONFIRMED)
            with activity_connection(self.ctx, self.store) as connection:
                self._assert_running(connection)
            try:
                await self.tools.confirm(row)
            except Refused as refused:
                if refused.code == NOT_RECEIVED:
                    self._reopen(row, ledger.PENDING, refused.code)
                    return False
                if refused.final and not self._reopen(row, ledger.FAILED, refused.code):
                    return False
                # Some systems refuse a second confirmation of a file they took: after a lost
                # answer that says nothing about this person's right.
                refused.stop = refused.stop and not unanswered
                unanswered = unanswered or refused.outside
                if delay is None or not refused.outside:
                    raise
            else:
                self._mark(row, ledger.CONFIRMED, None)
                return True
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    def _reopen(self: Any, row: dict, state: str, code: str) -> bool:
        """False: another attempt moved the file first; ``row`` is what it made of it."""
        with activity_connection(self.ctx, self.store) as connection:
            now = ledger.reopen(self.store, connection, row, run_id=self.run_id, state=state,
                                error_code=code)
            row.update(now or ledger.current(self.store, connection,
                                             transfer_id=row["transfer_id"]))
            connection.commit()
        return now is not None

    async def _finish_confirms(self: Any, waiting: dict[str, dict]) -> None:
        """Ask again about the files that got no answer, while the moves of the others run."""
        try:  # a file to send again waits for the laptop: not past this limit either
            async with asyncio.timeout(CONFIRM_WAIT_SECONDS) as limit:
                await self._ask_again(waiting)
        except TimeoutError:
            if not limit.expired():
                raise
            logger.info("folder_transfer run=%s unconfirmed=%d", self.run_id, len(waiting))

    async def _ask_again(self: Any, waiting: dict[str, dict]) -> None:
        until = time.monotonic() + CONFIRM_WAIT_SECONDS
        while waiting and time.monotonic() < until and not self._late():
            await asyncio.sleep(CONFIRM_EVERY_SECONDS)
            for key, row in list(waiting.items()):
                if time.monotonic() >= until or self._late():
                    return
                try:
                    state, code = await self._send(row, None)
                except Refused as refused:
                    if refused.code == NOT_CONFIRMED and refused.outside:
                        continue
                    if refused.code not in ("busy", NOT_CONFIRMED):
                        self._mark(row, ledger.FAILED, refused.code)
                    self._result(key, planning.FAILED, refused.code, refused)
                else:
                    self._result(key, planning.DONE, code)
                    if state != ledger.MOVED:
                        self._queue_move(key, row)
                del waiting[key]


__all__ = ["CONFIRM_DELAYS_S", "CONFIRM_EVERY_SECONDS", "CONFIRM_WAIT_SECONDS", "ConfirmMixin",
           "SENDS"]
