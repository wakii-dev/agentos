"""Redacted rendering of exceptions for logs (TD-0149).

Infrastructure sinks — DB reads/writes, browser/proxy I/O, the remediation apply
transaction — can raise exceptions whose *message* embeds sensitive backend content.
A psycopg ``OperationalError`` names the host/port of the connection it failed to make;
a URL-bearing error can carry a query string, a fragment or a ``user:password@`` userinfo
component. Interpolating ``str(exc)`` / ``{exc}`` — or ``logger.exception`` (whose traceback
reprints the final ``Type: message`` line) — into a log record therefore risks leaking a
DSN, a signed URL or a token into logs that are shipped off-box.

This is the ONE renderer those sinks call, so the redaction rule lives in a single place:
a log line may name the exception *type* (safe, and enough to route an operator to the
failing class) plus a fixed, caller-supplied reason — never the raw message, never the
traceback.

Callers keep emitting the stable ``exception_type=<Name>`` token, so existing metric
``reason`` labels and log-assertion tests are unchanged.
"""
from __future__ import annotations


def redacted_cause(exc: BaseException) -> str:
    """The exception's TYPE name — safe to log — and nothing from its message.

    Returns e.g. ``"OperationalError"``. NEVER returns ``str(exc)``: the message may embed
    a DSN, a URL with credentials/query/fragment, or a token. ``type(exc).__name__`` is a
    non-empty ``str`` for every object, so this is total.
    """
    return type(exc).__name__


__all__ = ["redacted_cause"]
