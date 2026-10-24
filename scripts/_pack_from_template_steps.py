"""Row → step parts for ``scripts/pack_from_template.py`` (factory T-2, stage S1b).

One template row may need several capabilities. The platform runs ONE MCP op per skill
(``ai/mcp_step.compile_mcp_step`` refuses more — "split it into separate skills") and a
``notify`` row is the platform's own ``notify_send`` ACTIVITY, never a library definition.
So a row is covered by consecutive PARTS, each one step:

* **mapped** — a library definition answering exactly the part's keys;
* **new** — a key no definition answers (one part per key: one op per skill);
* **notify** — a ``notify:<channel>`` key (``notify_channels`` in the config) → the
  canonical activity step the composer emits (``ai/_mcp_compose.NOTIFY_CONFIG`` sent by
  ``ai/activity_graph.ACTIVITY_BY_SKILL_TYPE["notify"]``): run owner only, so no approval;
  extras are added by a person later and gated at send time (``notify_send``, R-15).

Cover rule (deterministic): the row's whole key set if one definition answers it, else
greedily the definition with the most keys inside what is left (``match``'s own pick),
notify keys first taken out. Parts keep the row's key order (by each part's first key).
"""
from __future__ import annotations

from services.runtime.ai._mcp_compose import NOTIFY_CONFIG
from services.runtime.ai.activity_graph import ACTIVITY_BY_SKILL_TYPE

NOTIFY = "notify"
NOTIFY_ACTIVITY = ACTIVITY_BY_SKILL_TYPE["notify"]


def notify_channel(key: str, channels: dict, error: type[Exception]) -> str | None:
    """The channel of a ``notify:`` key from the config table, else ``None``. A channel
    the platform's notify step does not send on fails loud (reviewed data, not copied)."""
    channel = channels.get(key)
    if channel is None:
        return None
    if channel != NOTIFY_CONFIG["channel"]:
        raise error(f"notify_channels[{key!r}] = {channel!r}: the platform notify step "
                    f"sends on {NOTIFY_CONFIG['channel']!r} only")
    return channel


def cover(keys: list[str], library: list, match, statuses: tuple, channels: dict,
          error: type[Exception]) -> list[tuple[str, object, list[str]]]:
    """``[(status, definition | None, part keys)]`` covering ``keys`` (module docstring).
    ``statuses`` = ``(MAPPED, PARTIAL, NEW)`` of the builder."""
    mapped, partial, new = statuses
    notify = [k for k in keys if notify_channel(k, channels, error)]
    rest = [k for k in keys if k not in notify]
    parts: list[tuple[str, object, list[str]]] = [(NOTIFY, None, [k]) for k in notify]
    while rest:
        status, d, left = match(rest, library)
        if status == mapped:
            parts.append((mapped, d, list(rest)))
            break
        if status == partial:
            parts.append((mapped, d, [k for k in rest if k in d.keys]))
            rest = left
            continue
        parts += [(new, None, [k]) for k in rest]
        break
    order = {k: i for i, k in enumerate(keys)}
    return sorted(parts, key=lambda p: min(order[k] for k in p[2]))


def notify_step(base: dict, step_id: str, channel: str) -> dict:
    """The canonical notify activity step (same shape ``activity_graph`` compiles)."""
    return {**base, "id": step_id, "type": "activity", "activity": NOTIFY_ACTIVITY,
            "inputs": {}, "config": {**NOTIFY_CONFIG, "channel": channel}}


def part_ids(tt: int, n_parts: int) -> list[tuple[str, str]]:
    """``[(id prefix, source_ref suffix)]``: one part keeps ``s<TT>`` / ``#<TT>``; several
    are ``s<TT>a…`` / ``#<TT>.1…`` in order."""
    if n_parts == 1:
        return [(f"s{tt:02d}", f"{tt}")]
    if n_parts > 26:
        raise ValueError(f"row #{tt} needs {n_parts} parts (> 26)")
    return [(f"s{tt:02d}{chr(97 + i)}", f"{tt}.{i + 1}") for i in range(n_parts)]


__all__ = ["NOTIFY", "NOTIFY_ACTIVITY", "cover", "notify_channel", "notify_step", "part_ids"]
