"""The outside system of a ``folder_transfer`` step, seen through its tools: ask for a link,
and (when the step declares ``confirm``) tell it to take a file that was sent (spec
``cowork-folder-transfer`` D-12, D-24, D-26…D-28).

Harness mapping (rules G0): **Tool**. Both calls go through ``mcp_call`` on the step's one
server, share one pace, and never store or quote an answer: it holds the link.
"""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..refs import walk_path
from ..run_faults import NEEDS_PERSON, classify
from ..tools.mcp_aegis_result import system_message
from .folder_transfer_refusal import (
    REFUSED_PREFIX, Refused, checked_link, clean_words, confirm_refusal, link_refusal,
    refused_answer,
    system_answer,
)
from .mcp_call import IDEMPOTENCY_NONE, McpCallActivityError, _redact, mcp_call

#: A system that counts calls per minute said "too many": one minute starts its count over.
#: The count may be shared by everyone who uses it, so this step's own pace cannot prevent it:
#: the same call waits (a little apart from the others') and is no failure of the file.
RATE_LIMIT_WAIT_S = 60
RATE_LIMIT_JITTER_S = 15
RATE_LIMIT_TRIES = 10
#: A receipt value is an id the destination made, never a document.
_RECEIPT_CHARS = 512


@dataclass(frozen=True)
class Confirm:
    """The step's ``confirm``: which tool, and what to tell it about one file."""

    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)
    #: ``{argument: column of the file's row}``, as for the link.
    argument_fields: dict[str, str] = field(default_factory=dict)
    #: ``{argument: path in the link tool's answer}``, e.g. the file id.
    receipt_fields: dict[str, str] = field(default_factory=dict)
    #: The system's codes that mean "this file never reached me".
    not_received_codes: frozenset[str] = frozenset()


class DestinationTools:
    """One attempt's calls. ``plan``: ``folder_transfer_plan.Plan``."""

    def __init__(self, ctx: dict, plan: Any, *, run_id: str, step_id: str,
                 tenant: str, hosts: list[str], late: Callable[[], bool]) -> None:
        self.ctx, self.plan, self.tenant, self.hosts = ctx, plan, tenant, hosts
        self.run_id, self.step_id = run_id, step_id
        self.next_call_at, self.late = 0.0, late

    async def link(self, file: dict, *, forms: bool) -> tuple[dict, dict | None]:
        """``(external_upload, receipt)`` for one file. ``forms``: the machine can send one."""
        output, refusal = await self._call(
            self.plan.tool, self.plan.arguments_for(file), link_refusal)
        if refusal is not None:  # raised here: see ``_call``
            raise refusal
        said = refused_answer(output, frozenset())
        if said is not None:  # nothing was sent yet: there is nothing to confirm
            named = said.code.startswith(REFUSED_PREFIX)
            raise Refused(said.code if named else "link_invalid", said=self._words(output))
        link = checked_link(output, self.plan, hosts=self.hosts, forms=forms)
        return link, self._receipt(output) if self.plan.confirm else None

    async def confirm(self, file: dict) -> None:
        """Return = the destination has taken the file; else :class:`Refused`."""
        rules = self.plan.confirm
        output, refusal = await self._call(
            rules.tool, {**self.plan.arguments_for(file, rules), **file["receipt"]},
            lambda exc: confirm_refusal(exc, rules.not_received_codes))
        refusal = refusal or refused_answer(output, rules.not_received_codes)
        if refusal is not None:
            refusal.said = refusal.said or self._words(output)
            refusal.sent = not refusal.final
            raise refusal

    def _words(self, output: Any) -> str:
        """What the system says in an answer or an error text, safe to show (``clean_words``)."""
        text = output.get("message") if isinstance(output, dict) else output
        return clean_words(text, lambda plain: _redact({"m": plain}, self.tenant).get("m"))

    def _receipt(self, output: Any) -> dict[str, str | int]:
        """Kept as the tool gave it. A path that leads to the link is refused: the receipt is
        stored."""
        out = {}
        for argument, path in self.plan.confirm.receipt_fields.items():
            value = walk_path(output, path.split("."))
            if isinstance(value, bool) or not isinstance(value, (str, int)) \
                    or not 0 < len(str(value)) <= _RECEIPT_CHARS \
                    or "://" in str(value):
                raise Refused("link_invalid")
            out[argument] = value
        return out

    async def _pace(self) -> None:
        wait = self.next_call_at - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self.next_call_at = time.monotonic() + 60 / self.plan.rate_per_minute

    async def _call(self, tool: str, arguments: dict, refusal_of: Any
                    ) -> tuple[Any, Refused | None]:
        """The tool's answer, or why there is none. The refusal is returned, not raised: an
        error's chain is written to the workflow history, and a tool's error text can quote
        its answer, i.e. the link."""
        for last in range(RATE_LIMIT_TRIES - 1, -1, -1):
            answer, refusal, limited = await self._call_once(tool, arguments, refusal_of)
            if not limited or not last or self.late():
                break
            self.next_call_at = time.monotonic() + RATE_LIMIT_WAIT_S + random.uniform(
                0, RATE_LIMIT_JITTER_S)
        return answer, refusal

    async def _call_once(self, tool: str, arguments: dict, refusal_of: Any
                         ) -> tuple[Any, Refused | None, bool]:
        await self._pace()
        try:
            # The step's own id, no idempotency key: a link is for one try, a confirmation may
            # be repeated, and a call that failed for one file must not hold the next one
            # (`run_faults`, own step).
            answer = await mcp_call(
                self.ctx, server=self.plan.server, tool=tool, arguments=arguments,
                run_id=self.run_id, step_id=self.step_id, idempotency=IDEMPOTENCY_NONE,
                compiled_effects="write", store_output=False)
        except McpCallActivityError as exc:
            if classify(exc.reason, exc.code) == NEEDS_PERSON and not exc.non_retryable:
                raise  # parked on a sign-in: the step waits, the ledger remembers
            limited = system_answer(exc)[0] == 429 or exc.code == "upstream_rate_limited"
            refusal = refusal_of(exc)
            if not refusal.outside:  # else it is about the system, not the file
                # ``approver_sso`` words a 403 itself and keeps the system's words beside it.
                refusal.said = self._words(system_message(str(exc))
                                           or getattr(exc.__cause__, "system_words", ""))
            return None, refusal, limited
        return answer["output"], None, False


__all__ = ["Confirm", "DestinationTools", "RATE_LIMIT_WAIT_S"]
