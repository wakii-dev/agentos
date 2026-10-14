"""Bounded post-action settle wait (TD-0034).

After a state-changing (nav/submit) click, a portal often kicks off an async
re-render / data-load before the NEXT recorded step's target exists. Without a
wait, the next selector resolves against the stale DOM and misses. This helper
gives replay a BOUNDED, best-effort settle:

  1. ``page.wait_for_load_state('load')`` — NEVER ``'networkidle'`` (a portal with
     long-poll / websockets never goes idle, so ``'networkidle'`` would hang the
     whole replay past any sane bound).
  2. a wait for a generic loading indicator to clear.

The TOTAL time is hard-capped (``_MAX_SETTLE_MS``, default 4s) and the helper
NEVER raises — a settle aid must not mask or replace the real step failure it
precedes (fail-loud stays WITH the step, not here).
"""
from __future__ import annotations

import time

#: Hard ceiling for the TOTAL settle budget. Even if a caller passes a larger
#: per-step timeout, settle never blocks the replay loop for more than this.
_MAX_SETTLE_MS = 4000

#: Generic, library-agnostic "still loading" indicators. The ARIA busy flag,
#: Ant Design's spinner, and the ARIA progressbar role cover the common portals
#: without any per-portal class hardcode.
_LOADING_INDICATORS = "[aria-busy=true], .ant-spin-spinning, [role=progressbar]"


async def settle_after_state_change(page, *, timeout_ms: int = _MAX_SETTLE_MS) -> None:
    """Wait — bounded, best-effort — for a page to settle after a state-changing click.

    Two bounded phases share ONE total budget (``min(timeout_ms, _MAX_SETTLE_MS)``):
      1. ``page.wait_for_load_state('load')`` — NEVER ``'networkidle'``.
      2. wait for a generic loading indicator (``_LOADING_INDICATORS``) to become
         hidden (Playwright treats a not-attached element as hidden, so this returns
         immediately when no spinner exists).

    NEVER raises: any Playwright timeout / teardown error is swallowed so the caller's
    own fail-loud path (at the real step) is never masked by a settle hiccup.
    """
    if page is None:
        return
    budget_ms = min(max(int(timeout_ms), 0), _MAX_SETTLE_MS)
    if budget_ms <= 0:
        return
    deadline = time.monotonic() + budget_ms / 1000.0

    def _remaining_ms() -> int:
        return int(max(0.0, deadline - time.monotonic()) * 1000)

    # Phase 1 — bounded load-state (NEVER networkidle).
    rem = _remaining_ms()
    if rem > 0:
        try:
            await page.wait_for_load_state("load", timeout=rem)
        except Exception:  # noqa: BLE001 - settle is best-effort, never fatal
            pass

    # Phase 2 — let a generic loading indicator clear within the remaining budget.
    rem = _remaining_ms()
    if rem > 0:
        try:
            await page.locator(_LOADING_INDICATORS).first.wait_for(
                state="hidden", timeout=rem
            )
        except Exception:  # noqa: BLE001 - spinner may be absent / already cleared
            pass
