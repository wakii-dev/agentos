"""Who a ``notify_send`` step addresses — the ``config.recipients`` token resolver
(issue #2048; ``notify`` skill type ``config_schema.recipients``).

Harness components: **Governance** (which person a message may reach) and **Context**
(the answer comes from the run, never from a guess). Generic: no workflow is named here.

``config.recipients`` is a list of tokens (absent or empty ⇒ ``["owner"]``, the original
behaviour):

* ``owner`` — ``run_owner(run, workflow)``: the person who started the run, else the
  workflow owner (a scheduled / handoff / ticket-poll run).
* ``initiator`` — ONLY the person who pressed run (``is_person_initiator``). A run that
  no person started yields nobody — it never falls back to the workflow owner.
* ``input:<field>`` — the run's input ``<field>``: a value with ``@`` is an e-mail
  address, otherwise a username looked up in the user directory. Empty / not a string ⇒
  nobody. An address that comes from run data is an **extra** (it is not the person who
  ran it): the caller applies the tenant recipient policy and the approval proof to it.

An unknown token raises ``ValueError("NOTIFY_RECIPIENT_INVALID: …")`` (permanent — the
step's config is wrong, a retry cannot fix it). This module is pure except for the
``directory`` callable the caller injects (the Keycloak lookup, run with no transaction
open).
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from ..run_owner import is_person_initiator, run_owner

OWNER = "owner"
INITIATOR = "initiator"
INPUT_PREFIX = "input:"
DEFAULT_TOKENS: tuple[str, ...] = (OWNER,)
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def parse_tokens(raw: Any) -> tuple[str, ...]:
    """The validated, de-duplicated tokens of ``config.recipients`` (order kept)."""
    if raw is None or raw == []:
        return DEFAULT_TOKENS
    if not isinstance(raw, (list, tuple)):
        raise ValueError(f"NOTIFY_RECIPIENT_INVALID: recipients must be a list of tokens, "
                         f"got {type(raw).__name__}")
    tokens: list[str] = []
    for item in raw:
        token = item.strip() if isinstance(item, str) else ""
        field = token[len(INPUT_PREFIX):] if token.startswith(INPUT_PREFIX) else None
        if token not in (OWNER, INITIATOR) and not (field and _FIELD.match(field)):
            raise ValueError(
                f"NOTIFY_RECIPIENT_INVALID: recipient token {item!r} is not one of "
                f"{OWNER!r}, {INITIATOR!r}, '{INPUT_PREFIX}<field>'")
        if token not in tokens:
            tokens.append(token)
    return tuple(tokens)


def _person(token: str, run: dict, workflow: dict | None) -> str:
    """The username behind an ``owner`` / ``initiator`` token (``""`` = nobody)."""
    if token == OWNER:
        return run_owner(run, workflow)
    if token == INITIATOR and is_person_initiator(run):
        return str(run.get("initiator") or "").strip()
    return ""


def person_usernames(tokens: tuple[str, ...], run: dict, workflow: dict | None) -> list[str]:
    """The distinct usernames the ``owner`` / ``initiator`` tokens name, in token order —
    the caller looks up each one's stored ``owner`` row (inside its transaction)."""
    names = (_person(t, run, workflow) for t in tokens if not t.startswith(INPUT_PREFIX))
    return list(dict.fromkeys(n for n in names if n))


def input_value(run: dict, field: str) -> str:
    """The run's input ``field`` as a stripped string (``""`` when absent / not a string).
    ``store.get_run`` parses ``inputs_json`` into ``inputs``; the raw column may be a
    dict or a JSON string — all three shapes are read."""
    raw = run.get("inputs")
    if not isinstance(raw, dict):
        raw = run.get("inputs_json")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    value = raw.get(field) if isinstance(raw, dict) else None
    return value.strip() if isinstance(value, str) else ""


def resolve_targets(tokens: tuple[str, ...], run: dict, workflow: dict | None, *,
                    stored: dict[str, str | None],
                    directory: Callable[[str], str | None]) -> tuple[list[str], list[str]]:
    """``(people, from_inputs)`` — lower-cased, de-duplicated, token order kept.

    ``people`` are the ``owner`` / ``initiator`` addresses (``stored[username]``, else
    ``directory(username)``); ``from_inputs`` the ``input:<field>`` addresses (extras)."""
    asked: dict[str, str | None] = {}

    def lookup(username: str) -> str | None:
        if username not in asked:
            asked[username] = directory(username)
        return asked[username]

    people: list[str] = []
    from_inputs: list[str] = []
    for token in tokens:
        if token.startswith(INPUT_PREFIX):
            value = input_value(run, token[len(INPUT_PREFIX):])
            email = value.lower() if "@" in value else (lookup(value) if value else None)
            if email:
                from_inputs.append(email)
            continue
        username = _person(token, run, workflow)
        email = (stored.get(username) or lookup(username)) if username else None
        if email:
            people.append(email.lower())
    return list(dict.fromkeys(people)), list(dict.fromkeys(from_inputs))


__all__ = ["DEFAULT_TOKENS", "INITIATOR", "INPUT_PREFIX", "OWNER", "input_value",
           "parse_tokens", "person_usernames", "resolve_targets"]
