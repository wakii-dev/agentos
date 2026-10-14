"""Transient-fault classification for the ONE guard model call (TD-0326).

(Ledger row is **TD-0326**. The stage brief called this "TD-0333", but that id
belongs to an unrelated transcript-memo debt owned by another agent — see
``docs/_handoff/kb-alpha-release-stage-1-G-done.md``.)

The guard gets a single chance at a verdict: one failed model call becomes a
fail-closed "Em đang bận xíu" on the turn the user is waiting for (R-11, §4.5).
Measured on the real endpoint (stage-1-E, ``ai_invocations``): **100 % of guard
failures are the cold-load / connect class** — 46 ``ConnectTimeout`` + 22
``ReadTimeout`` against 24 347 successes, zero parse or policy errors.

B 2026-10-13 approved **one** bounded retry, restricted to the *transient
connection* class, and explicitly **NOT** for timeouts:

* **connection** — connect refused/unreachable, the peer reset or closed the
  connection, or a ``502``/``503`` from the endpoint. These fail in
  milliseconds, so one retry costs ~nothing and recovers the turn.  → RETRY once.
* **timeout** — ``ConnectTimeout`` / ``ReadTimeout`` / … and ``504``. These already
  consumed the whole ``guard_timeout_s`` budget; retrying would DOUBLE a 10 s wait
  on an end-user surface, and the alpha symptom was exactly a timeout while the
  local model was being swapped in.  → NEVER retry, fail closed immediately.

**Why the exception chain and not the message.**
:meth:`services.runtime.ai.llm_service.LLMService.complete` collapses every
transport fault into ``LLMUnavailableError`` — but it raises it ``from last_exc``,
so the real ``httpx`` error is carried STRUCTURALLY on ``__cause__``. This module
reads that chain and never ``str(exc)`` (a message is not a contract, and
``llm_service`` needed no change for this). The boundary is pinned by
``test_guard_retry::test_the_gateway_carries_the_transport_cause_structurally``.

Classification uses only httpx's *documented public* hierarchy (Context7
``encode/httpx`` ``docs/exceptions.md``, verified 2026-10-13 against the installed
0.28.1 — the latest stable): ``TimeoutException`` and ``NetworkError`` are disjoint
siblings under ``TransportError``, which is exactly the cut B asked for. (httpx's
own ``HTTPTransport(retries=…)`` was considered and rejected: it retries
``ConnectTimeout`` too — banned here — and it is a client-wide setting owned by
``llm_openai_compat``, so it would silently change every LLM call, not the guard's.)
"""
from __future__ import annotations

import httpx

from ..llm_errors import BreakerOpenError

#: How deep to walk ``__cause__``. The real chain is 1–2 links
#: (``LLMUnavailableError`` → the httpx error); the bound + the id-set stop a
#: pathological or self-referential chain from spinning.
_MAX_CAUSE_DEPTH = 6

#: Endpoint statuses meaning "this backend is momentarily gone — try once more".
#: ``504`` (gateway TIMEOUT) and ``429`` (rate limit, where a retry makes it worse)
#: are deliberately ABSENT. Note the gateway ALSO retries these statuses itself
#: (``llm_service._RETRYABLE_STATUSES``), so in practice the guard's retry is the
#: one that covers the connection class the gateway classifies as non-retryable.
RETRY_STATUSES = frozenset({502, 503})

#: ``agentops_guard_errors_total`` codes for the retry (bounded label values).
#: ``ATTEMPT`` = a connection-class fault was retried; ``RECOVERED`` = that retry
#: produced a usable response, i.e. a turn that today would have been refused.
CODE_RETRY_ATTEMPT = "retry_connection"
CODE_RETRY_RECOVERED = "retry_recovered"


def _chain(exc: BaseException) -> list[BaseException]:
    """``[exc, exc.__cause__, …]`` — bounded, cycle-safe."""
    links: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and len(links) < _MAX_CAUSE_DEPTH and id(cur) not in seen:
        seen.add(id(cur))
        links.append(cur)
        cur = cur.__cause__
    return links


def status_of(exc: BaseException) -> int | None:
    """HTTP status carried by ``exc``, or ``None``.

    Reads the SAME two shapes ``llm_service._is_retryable`` does — a direct
    ``status_code`` (anthropic ``APIStatusError``) or ``response.status_code``
    (``httpx.HTTPStatusError``, which has no direct attribute) — so the guard and
    the gateway can never disagree about what status a fault carried."""
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        if response is not None:
            status = getattr(response, "status_code", None)
    if status is None:
        return None
    try:
        return int(status)
    except (TypeError, ValueError):  # a non-numeric status is not a status
        return None


def is_transient_connection(exc: BaseException | None) -> bool:
    """True iff ``exc`` (or anything on its ``__cause__`` chain) is the transient
    CONNECTION class that is safe + cheap to retry once.

    DENY wins over ALLOW, and the denials are checked first:

    * a **timeout** anywhere in the chain ⇒ ``False`` — the budget is already spent
      (B 2026-10-13: never double a 10 s wait);
    * a **breaker-open** ⇒ ``False`` — the breaker is open precisely to stop
      hammering a dead endpoint, so a retry would defeat it.

    Then ALLOW: an ``httpx.NetworkError`` (connect refused/unreachable, read/write
    reset, close error), a ``RemoteProtocolError`` (server closed the connection
    mid-exchange), or a ``502``/``503`` from the endpoint.

    The allow list is a positive WHITELIST, so both denied classes are already
    excluded by default (``TimeoutException`` is a *sibling* of ``NetworkError``,
    not a subclass, and ``BreakerOpenError`` is neither). The explicit denies are
    the ordering guarantee that keeps that true if the whitelist is ever broadened —
    widening it to, say, ``TransportError`` must not silently start retrying
    timeouts. ``test_guard_retry::test_a_timeout_denies_even_when_the_chain_carries
    _a_retryable_signal`` is the tripwire.
    """
    if exc is None:
        return False
    links = _chain(exc)

    if any(isinstance(link, httpx.TimeoutException) for link in links):
        return False
    if any(isinstance(link, BreakerOpenError) for link in links):
        return False

    if any(isinstance(link, (httpx.NetworkError, httpx.RemoteProtocolError))
           for link in links):
        return True
    return any(status_of(link) in RETRY_STATUSES for link in links)


__all__ = [
    "CODE_RETRY_ATTEMPT",
    "CODE_RETRY_RECOVERED",
    "RETRY_STATUSES",
    "is_transient_connection",
    "status_of",
]
