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

Platform rows (Wave L, config ``platform_rows``), decided BEFORE the cover and only for a
row that calls no MCP tool and that no library definition answers:

* **dropped** — the reviewed binding says ``no_step`` (the reviewer found no work for the
  platform: navigation only, or a duplicate of the workflow's final result step), or the
  row's system + type is a conversational surface (``surface_systems``: answered there,
  guarded, never a workflow step): no step, the row and the reason go to the mapping
  report (never a silent drop); a workflow left with no step is not generated;
* **platform** — a row of an activity-backed skill type (``activity_types``), or a row of a
  mapped type on a platform channel (``channel_types``: channel -> {row type: skill type}),
  becomes the platform's own activity step (``activity_graph.ACTIVITY_BY_SKILL_TYPE`` — the
  dataset store/read the composer emits), its config keys ``TODO_AUTHOR`` for the author.
"""
from __future__ import annotations

from services.runtime.ai._mcp_compose import NOTIFY_CONFIG
from services.runtime.ai.activity_graph import ACTIVITY_BY_SKILL_TYPE

NOTIFY = "notify"
NOTIFY_ACTIVITY = ACTIVITY_BY_SKILL_TYPE["notify"]
DROPPED, PLATFORM = "dropped", "platform"
PLATFORM_ROWS = "platform_rows"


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


def platform_row(row: dict, reviewed: dict | None, channels: list, answered: bool,
                 cfg: dict, error: type[Exception]) -> tuple[str, str] | None:
    """``(DROPPED, reason)`` / ``(PLATFORM, skill type)`` for a row the platform handles
    itself (module docstring), else ``None``. ``channels``: the row system's
    ``[(channel, kind)]``; ``answered``: a library definition answers the row's keys."""
    rule = cfg.get(PLATFORM_ROWS) or {}
    if reviewed and reviewed.get(rule.get("no_step_field") or "no_step"):
        if reviewed.get("tools") or not str(reviewed.get("note") or "").strip():
            raise error(f"{row['wf']}#{row['tt']}: a no_step binding needs tools = {{}} and "
                        "the reviewer's note")
        return DROPPED, " ".join(str(reviewed["note"]).split())
    if answered or (reviewed and reviewed.get("tools")):
        return None
    surface = ((rule.get("surface_systems") or {}).get(row["system"]) or {}).get(row["type"])
    if surface:
        return DROPPED, (f"trả lời trên bề mặt hội thoại {surface} (guard vào/ra, có trích "
                         "dẫn) — không phải bước workflow")
    kind = row["type"] if row["type"] in (rule.get("activity_types") or ()) else None
    for channel, _ in channels:
        kind = kind or ((rule.get("channel_types") or {}).get(channel) or {}).get(row["type"])
    if kind is None:
        return None
    if kind not in ACTIVITY_BY_SKILL_TYPE or kind == NOTIFY:
        raise error(f"config {PLATFORM_ROWS}: {kind!r} is not a platform activity skill type "
                    f"({sorted(set(ACTIVITY_BY_SKILL_TYPE) - {NOTIFY})})")
    return PLATFORM, kind


def platform_steps(row: dict, catalog, answered: bool, cfg: dict, prev: str | None,
                   src: str, rec0: dict, error: type[Exception], marker: str) -> list | None:
    """``[(step, mapping record)]`` of a platform row (``[]`` when dropped), else ``None``
    — the row goes through the cover. ``catalog``: ``dwf_catalog`` (reviewed binding +
    the system's channels)."""
    channels = catalog.SYSTEM_MAP.get(row["system"], [])
    found = platform_row(row, catalog.reviewed(row), channels, answered, cfg, error)
    if found is None:
        # a row on a channel still waiting for its system keeps the reason in its records
        pending = (cfg.get(PLATFORM_ROWS) or {}).get("pending_channels") or {}
        reasons = [pending[ch] for ch, _ in channels if ch in pending]
        if reasons:
            rec0["pending"] = "; ".join(reasons)
        return None
    status, what = found
    tt = int(row["tt"])
    rec = {**rec0, "keys": rec0["row_keys"], "part": None, "status": status, "ref": None,
           "uncovered": [], "servers": {}, "reason": what if status == DROPPED else None}
    if status == DROPPED:
        rec["dropped"] = True
        return [(None, rec)]
    shape = ((cfg.get(PLATFORM_ROWS) or {}).get("activity_config") or {}).get(what) or {}
    step = {"title": row["skill"], "depends_on": [prev] if prev else [],
            "source_ref": f"{src}#{tt}", "id": f"s{tt:02d}_{what}", "type": "activity",
            "activity": ACTIVITY_BY_SKILL_TYPE[what],
            "inputs": {k: marker for k in shape.get("inputs") or []},
            "config": {k: marker for k in shape.get("config") or []}}
    return [(step, {**rec, "skill_type": what})]


__all__ = ["DROPPED", "NOTIFY", "NOTIFY_ACTIVITY", "PLATFORM", "cover", "notify_channel",
           "notify_step", "part_ids", "platform_row", "platform_steps"]
