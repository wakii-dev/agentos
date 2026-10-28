"""How the KB golden runner TALKS to ``/kb/chat`` — SSE reading + the ROPC client.

Split out of :mod:`.kb_golden_run` (at its 500-LOC budget, rules §6.2) when a second
transport arrived (TD-1201): :mod:`.kb_golden_transport_bff` logs in through the BFF
(OIDC, session cookie, CSRF) where the realm refuses the direct grant this module's
:class:`KbChatClient` uses. Both speak the SAME :meth:`KbChatClient.ask` contract and
fold frames with the SAME :func:`collect_turn`, so the sampler, the record shape and
the scorer cannot tell which transport produced a run. ``kb_golden_run`` re-exports
every public name here, so ``from .kb_golden_run import KbChatClient`` keeps working.

A transport differs from the ROPC client in exactly four hooks, nothing else:
:meth:`KbChatClient.token` (log in), :meth:`~KbChatClient._auth_headers` (what proves
the identity on a turn), :meth:`~KbChatClient._chat_url` and
:meth:`~KbChatClient._forget` (drop a credential the server rejected with 401) — plus
:meth:`~KbChatClient.preflight` (what the kill-switch pre-flight reads with).
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from typing import Any

import httpx

from .kb_eval_auth import login_with_retry
from .kb_golden_quota import (
    MAX_QUOTA_RETRIES,
    QUOTA_RETRY_FALLBACK_S,
    QUOTA_STATUS,
    UserPacer,
    retry_after_s,
)

_TERMINAL_EVENTS = frozenset({"done", "error"})


# ── SSE ──────────────────────────────────────────────────────────────────────


def parse_sse_lines(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield ``(event, data)`` from raw SSE lines.

    A pure generator over lines so it is unit-testable without a server. Follows
    the wire format the API emits (``event:`` then ``data:``, frames separated by
    a blank line): the event name is remembered until its ``data:`` arrives, a
    frame without a name defaults to ``message``, and undecodable JSON surfaces
    as a synthetic ``error`` rather than being swallowed.
    """
    event = ""
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line:
            event = ""
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if field == "event":
            event = value.strip()
        elif field == "data":
            try:
                payload = json.loads(value) if value else {}
            except json.JSONDecodeError as exc:
                yield "error", {"error": "SSE_DECODE_FAILED", "detail": str(exc),
                                "raw": value[:200]}
                event = ""
                continue
            yield (event or "message"), payload
            event = ""


def collect_turn(frames: Iterable[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Fold one turn's frames into the observed record. ``delta`` text is concatenated
    as a fallback reply: a stream that dies before ``done`` still shows what the user
    saw, which makes such a turn diagnosable instead of just "missing"."""
    deltas: list[str] = []
    observed: dict[str, Any] = {"rewrite": None, "tool_calls": [], "done": None,
                                "error": None}
    for event, data in frames:
        if event == "delta":
            deltas.append(str(data.get("text") or ""))
        elif event == "rewrite":
            observed["rewrite"] = data.get("standalone_question")
        elif event == "tool_call":
            observed["tool_calls"].append(data.get("name"))
        elif event == "done":
            observed["done"] = data
        elif event == "error":
            observed["error"] = data
    observed["stream_text"] = "".join(deltas)
    return observed


# ── client ───────────────────────────────────────────────────────────────────


class KbChatClient:
    """Thin async client for ``/auth/login`` + ``/kb/chat`` (SSE). ``min_interval_s``
    paces requests per user under the server quota (default 0 = unpaced, as the load
    test / release check expect; the golden CLI passes ``DEFAULT_MIN_INTERVAL_S``)."""

    def __init__(self, client: httpx.AsyncClient, base_url: str, password: str,
                 *, min_interval_s: float = 0.0):
        self._client = client
        self._base = base_url.rstrip("/")
        self._password = password
        self._tokens: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._pacer = UserPacer(min_interval_s)

    async def token(self, username: str) -> str:
        async with self._lock:
            cached = self._tokens.get(username)
            if cached:
                return cached
            response = await login_with_retry(
                self._client.post, f"{self._base}/auth/login",
                {"username": username, "password": self._password})
            response.raise_for_status()
            body = response.json()
            token = body.get("access_token") or body.get("token")
            if not token:
                raise RuntimeError(f"login for {username} returned no token")
            self._tokens[username] = token
            return token

    # ── the transport hooks (see the module docstring) ──

    async def _auth_headers(self, username: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {await self.token(username)}"}

    def _chat_url(self) -> str:
        return f"{self._base}/kb/chat"

    def _forget(self, username: str) -> None:
        self._tokens.pop(username, None)

    def preflight(self) -> tuple[Any, str, Callable[[str], Awaitable[str]]]:
        """``(http, api base, token)`` for ``kb_golden_switch.assert_answering``."""
        return self._client, self._base, self.token

    # ── one turn ──

    async def ask(self, username: str, message: str, *,
                  conversation_id: str | None) -> dict[str, Any]:
        """One turn: paced under the per-user quota, retried on a 429.

        Up to :data:`MAX_QUOTA_RETRIES` extra attempts, each waiting what the server
        asked for (:func:`retry_after_s`); the LAST attempt's record is returned, so a
        turn still throttled keeps its 429 ("quota", not "quality"). A 401 drops the
        cached credential and logs in again once: a run outlives one access token."""
        observed: dict[str, Any] = {}
        for attempt in range(MAX_QUOTA_RETRIES + 1):
            await self._pacer.wait(username)
            observed = await self._ask_once(username, message,
                                            conversation_id=conversation_id)
            error = observed.get("error") or {}
            if error.get("status") == 401 and attempt == 0:
                self._forget(username)
                continue
            if error.get("status") != QUOTA_STATUS or attempt == MAX_QUOTA_RETRIES:
                return observed
            wait_s = float(error.get("retry_after") or QUOTA_RETRY_FALLBACK_S)
            print(f"[run] {QUOTA_STATUS} for {username}: waiting {wait_s:.1f}s "
                  f"(retry {attempt + 1}/{MAX_QUOTA_RETRIES})", file=sys.stderr)
            await asyncio.sleep(wait_s)
        return observed

    async def _ask_once(self, username: str, message: str, *,
                        conversation_id: str | None) -> dict[str, Any]:
        """One HTTP exchange. Returns the observed record plus wall-clock latency."""
        headers = {**(await self._auth_headers(username)),
                   "Accept": "text/event-stream"}
        body: dict[str, Any] = {"message": message}
        if conversation_id:
            body["conversation_id"] = conversation_id
        started = time.perf_counter()
        frames: list[tuple[str, dict[str, Any]]] = []
        async with self._client.stream("POST", self._chat_url(),
                                       headers=headers, json=body) as response:
            if response.status_code >= 300:
                await response.aread()
                error = {"error": "HTTP_ERROR", "status": response.status_code,
                         "detail": response.text[:300]}
                if response.status_code == QUOTA_STATUS:
                    error["retry_after"] = retry_after_s(response)
                return {"done": None, "error": error,
                        "rewrite": None, "tool_calls": [], "stream_text": "",
                        "latency_s": round(time.perf_counter() - started, 3)}
            buffer: list[str] = []
            async for line in response.aiter_lines():
                buffer.append(line)
                if line == "":
                    frames.extend(parse_sse_lines(buffer))
                    buffer.clear()
                    if frames and frames[-1][0] in _TERMINAL_EVENTS:
                        break
            if buffer:
                frames.extend(parse_sse_lines([*buffer, ""]))
        observed = collect_turn(frames)
        observed["latency_s"] = round(time.perf_counter() - started, 3)
        return observed


__all__ = ["KbChatClient", "collect_turn", "parse_sse_lines"]
