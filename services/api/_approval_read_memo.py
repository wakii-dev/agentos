"""One approval card's name lookups share their reads (spec approval-picker-dropdown R-7 / R-11,
#3081).

Harness component: **Context**. A card that repeats its fields per shop (SR-05.1) opens the same
picker once per shop, and the name lookup of each opened field reads the card's definition, its
blackboard and the options source again. :func:`using` opens a memo for ONE ``attach_labels``
call; the readers decorated with :func:`memoized` / :func:`memoized_async` then answer a
read that has the same key from the memo, and a read already in flight is awaited, not repeated.
Outside the memo (every other caller, e.g. the picker's own ``/options`` route) the decorators are
pass-through: no result is kept between requests, so the picker never sees a stale list.

A memo lives for one call, one approver, one card: a key does not carry the token or the approver.
Generic: no input name, no workflow branch.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import json
from typing import Any, Awaitable, Callable, Iterator

_CURRENT: contextvars.ContextVar["ReadMemo | None"] = contextvars.ContextVar(
    "approval_read_memo", default=None)


class ReadMemo:
    def __init__(self) -> None:
        self._values: dict[Any, Any] = {}
        self._tasks: dict[Any, "asyncio.Future[Any]"] = {}

    def sync_once(self, key: Any, read: Callable[[], Any]) -> Any:
        """A finished read; an error is not kept (the next caller reads again)."""
        if key not in self._values:
            self._values[key] = read()
        return self._values[key]

    async def once(self, key: Any, read: Callable[[], Awaitable[Any]]) -> Any:
        """The read of ``key``, started by the first caller and shared (an error too). A caller
        that gives up (its own timeout) does not cancel the shared read for the others."""
        task = self._tasks.get(key)
        if task is None:
            task = self._tasks[key] = asyncio.ensure_future(read())
        return await asyncio.shield(task)

    async def close(self) -> None:
        """Stop what is still running and collect every outcome (no 'never retrieved' noise)."""
        for task in self._tasks.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)


@contextlib.contextmanager
def using(memo: ReadMemo) -> Iterator[ReadMemo]:
    token = _CURRENT.set(memo)
    try:
        yield memo
    finally:
        _CURRENT.reset(token)


def stable(value: Any) -> str:
    """A key part for a JSON-like value (a source entry, bound arguments)."""
    return json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)


def memoized(key_of: Callable[..., Any]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """A synchronous reader (it runs in a worker thread: the context follows ``to_thread``)."""
    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            memo = _CURRENT.get()
            if memo is None:
                return fn(*args, **kwargs)
            return memo.sync_once((fn.__name__, key_of(*args, **kwargs)),
                                  lambda: fn(*args, **kwargs))
        return wrapper
    return decorate


def memoized_async(key_of: Callable[..., Any]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            memo = _CURRENT.get()
            if memo is None:
                return await fn(*args, **kwargs)
            return await memo.once((fn.__name__, key_of(*args, **kwargs)),
                                   lambda: fn(*args, **kwargs))
        return wrapper
    return decorate


def card_key(_store: Any, appr: Any, *_a: Any, **_k: Any) -> Any:
    """``(store, appr)`` readers: one card is one (run, step)."""
    return (appr.get("run_id"), appr.get("step_id"))


def _edits(edits: Any) -> Any:
    return tuple(sorted((edits or {}).items()))


def board_key(_store: Any, run: Any, definition: Any, edits: Any = None) -> Any:
    # ``id(definition)``: the memoised ``_context`` hands every lookup the same object
    return (run.get("run_id"), id(definition), _edits(edits))


def bound_key(_store: Any, raw: Any, run: Any, definition: Any, edits: Any = None) -> Any:
    return (stable(raw), run.get("run_id"), id(definition), _edits(edits))


def source_key(_store: Any, raw: Any, *, tenant_id: str, query: str, worker_id: Any = None,
               bound: Any = None, **_k: Any) -> Any:
    """The options-source read: the entry, its bound arguments and the search text. The
    entry's own ``arguments`` are the templates ``bound`` already resolved (``district{s}`` reads
    ``district_3`` on shop 3), so they are left out: two shops that resolve to the same arguments
    are ONE read."""
    entry = {k: v for k, v in raw.items() if k != "arguments"} if isinstance(raw, dict) else raw
    return (stable(entry), tenant_id, query, worker_id, stable(bound or {}))


__all__ = ["ReadMemo", "bound_key", "board_key", "card_key", "memoized", "memoized_async",
           "source_key", "stable", "using"]
