"""Row-level part rules of ``scripts/pack_from_template.py`` (factory S3i-gen).

``_pack_from_template_steps.cover`` turns a row's definition keys into capability parts;
the rules here run right after it, before the workflow-level rules of
``_pack_from_template_parts.extend``. Every value comes from the config (rules §3.2):

* **logic rows** (``logic_rows``) — a row whose TYPE asks for logic (classify, watch an
  SLA, report, read a document) but whose reviewed binding is only MCP READS used to
  become the read alone, so the step title promised work no step did. Such a row keeps
  its reads and gains the configured logic parts of its type (``row_types[type]``: library
  definitions, in order); a type with none gains one "cần skill mới" part (its phrase key)
  — which becomes a person step (below), never a silent read;
* **split writes** (``split_writes``) — a write row whose own text names TWO changes on one
  system ("cập nhật … đúng, gỡ khỏi … sai": ``text_words``) gets its single-tool write
  part twice (one per side; the author binds each);
* **device rows** (``device_rows``) — a row on a system the catalog reaches only by
  replaying a recorded flow on the user's machine (channel ``ext``: no API at all) and
  with no reviewed MCP binding becomes the canonical machine step
  (``activity: edge_dispatch``, ``kind: replay_web``, ``ai/device_step`` retry policy) —
  in place of its "cần skill mới" part, or (a read row whose comparison IS mapped) before
  it. A recording only comes from a real user session, so the generator NEVER writes a
  ``recording_id``: the step declares ``recording.required`` + the reason, ``pack_lint``
  (``recording``) refuses a ``published`` workflow whose machine step is unbound and the
  pre-publish hook ``device_recording`` refuses to publish it;
* **person steps for missing capabilities** (``placeholder_rows``) — a "cần skill mới" part
  becomes a person step (approval + ``degrade_when_skipped``) carrying the STATED reason
  (the row's pending-channel reason, else "cần skill mới (<key>)"), so the workflow can
  install as ``tested`` while the mapping report still lists the key as library backlog;
* **file for a file-taking write** (``file_parts``) — a sink row whose MCP write takes a file
  ref gets the configured file part (rows → file) right before the write;
* **notify after the decision** (``notify_after_approval``) — a notify row that messages
  the person concerned (an audience of ``notify_audiences``) and sits right before an
  approval moves after it: nobody hears a result before it is decided.
"""
from __future__ import annotations

import re

from services.runtime.ai.device_step import ACTION_JOB_LEVEL, DEVICE_JOB_KIND, DEVICE_RETRY_POLICY

DEVICE = "device"
LOGIC_ROWS, SPLIT_WRITES, DEVICE_ROWS = "logic_rows", "split_writes", "device_rows"
PLACEHOLDER_ROWS, NOTIFY_AFTER = "placeholder_rows", "notify_after_approval"
FILE_PARTS = "file_parts"
_STOP = re.compile(r"[:→(].*$")  # gen-dwf-inventory.definition_keys's phrase rule


def phrase_key(row: dict) -> str:
    """The non-MCP definition key of ``row`` (``<type>:<first 4 words>``) — the key
    ``gen-dwf-inventory.definition_keys`` gives a row with no binding."""
    phrase = " ".join(_STOP.sub("", row["skill"]).strip().lower().split()[:4]) or row["type"]
    return f"{row['type']}:{phrase}"


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


#: Reviewed-binding key: the row also tells the run's owner on a configured channel.
NOTIFY_KEY = "notify"


def with_reviewed_notify(keys: list[str], reviewed: dict | None, channels: dict,
                         error: type[Exception]) -> list[str]:
    """Reviewed notify (binding ``notify: "<notify_channels key>"``, access-request-chat-
    self-service T-8 / R-13): a row whose template type is not ``notify`` but whose result
    the person who started the run must hear (e.g. "ghi kết quả" of a self-service request)
    also gets the platform notify step — the same ``notify:<channel>`` key a notify row
    carries, so ``cover`` makes it the canonical notify part. A key that is not a
    configured channel fails loud."""
    key = (reviewed or {}).get(NOTIFY_KEY)
    if key is None:
        return keys
    if not isinstance(key, str) or key not in channels:
        raise error(f"binding {NOTIFY_KEY!r} = {key!r}: not a key of config notify_channels "
                    f"{sorted(channels)}")
    return keys if key in keys else [*keys, key]


def pin_definitions(parts: list, reviewed: dict | None, definition, mcp_key) -> list:
    """Reviewed definition choice (binding ``definitions``: ``{"<server>.<tool>": skill_id}``):
    a part answering exactly that tool uses the named definition instead of the default
    pick (several definitions may answer one tool — e.g. by code vs by phone)."""
    chosen = (reviewed or {}).get("definitions") or {}
    if not chosen:
        return parts
    by_key = {mcp_key(*k.split(".", 1)): sid for k, sid in chosen.items()}
    out = []
    for status, d, keys in parts:
        sid = by_key.get(keys[0]) if len(keys) == 1 else None
        out.append((status, definition(sid), keys) if sid else (status, d, keys))
    return out


def logic_parts(parts: list, row: dict, cfg: dict, team: str, library: list, definition,
                statuses: tuple) -> list:
    """Logic rows (module doc). ``definition(skill_id)`` = the newest library entry;
    ``statuses`` = ``(MAPPED, NEW)``. Parts are ``(status, definition, keys)``."""
    mapped, new = statuses
    spec = cfg.get(LOGIC_ROWS) or {}
    types = spec.get("row_types") or {}
    rule = types.get(row["type"])
    # A row type is either ``[definitions]`` (the section's ``teams``) or
    # ``{"definitions": [...], "teams": [...]}`` — its own teams (spec ams-w1-02-aegis D-1).
    teams = rule.get("teams") if isinstance(rule, dict) else spec.get("teams")
    if (rule is None or (teams and team.lower() not in teams)
            or not parts or any(p[0] != mapped or p[1] is None or not p[1].mcp_server
                                for p in parts)):
        return parts
    from _pack_from_template_flow import _is_mcp_read

    if not all(_is_mcp_read(p[1]) for p in parts):
        return parts
    ids = rule.get("definitions") or [] if isinstance(rule, dict) else rule
    extra = [(mapped, definition(skill_id), []) for skill_id in ids]
    return [*parts, *(extra or [(new, None, [phrase_key(row)])])]


def split_writes(parts: list, row: dict, cfg: dict) -> list:
    """Split writes (module doc): the row's one MCP write part, twice."""
    spec = cfg.get(SPLIT_WRITES) or {}
    text = _norm(row["skill"])
    if (row["type"] not in set(spec.get("row_types") or [])
            or not any(_norm(w) in text for w in spec.get("text_words") or [])):
        return parts
    writes = [i for i, p in enumerate(parts) if p[1] is not None and p[1].mcp_server]
    if len(writes) != 1:
        return parts
    i = writes[0]
    return [*parts[:i + 1], parts[i], *parts[i + 1:]]


def file_parts(parts: list, row: dict, cfg: dict, definition, mapped: str) -> list:
    """File for a file-taking write (``file_parts``): a row of ``row_types`` whose MCP write
    takes a file REF (an input of ``ref_inputs``) gets ``definition`` (rows → a file) right
    before it — the write never uploads a file no step made."""
    spec = cfg.get(FILE_PARTS) or {}
    if row["type"] not in set(spec.get("row_types") or []):
        return parts
    refs = set(spec.get("ref_inputs") or [])
    at = next((i for i, p in enumerate(parts) if p[1] is not None and p[1].mcp_server
               and refs & {n for n, _t, _s in p[1].inputs}), None)
    if at is None:
        return parts
    return [*parts[:at], (mapped, definition(spec["definition"]), []), *parts[at:]]


def device_channel(row: dict, catalog, cfg: dict, binding: dict) -> str | None:
    """The no-API (``ext``) channel a row with no MCP binding replays on, else ``None``."""
    spec = cfg.get(DEVICE_ROWS) or {}
    if not spec or binding:
        return None
    skip = set(spec.get("exclude_channels") or [])
    return next((ch for ch, kind in catalog.SYSTEM_MAP.get(row["system"], [])
                 if kind == catalog.EXT and ch not in skip), None)


def device_parts(parts: list, row: dict, cfg: dict, new: str) -> list:
    """Device rows (module doc): the "cần skill mới" part becomes the machine step; a read
    row whose own parts are all mapped gets the machine step first."""
    spec = cfg.get(DEVICE_ROWS) or {}
    out = [(DEVICE, None, p[2]) if p[0] == new else p for p in parts]
    if not any(p[0] == DEVICE for p in out) and row["type"] in set(spec.get("read_types") or []):
        out.insert(0, (DEVICE, None, []))
    return out


def device_step(base: dict, prefix: str, row: dict, channel: str, cfg: dict) -> dict:
    """The canonical machine step (``packs/device-sample.json`` shape), recording unbound."""
    spec = cfg.get(DEVICE_ROWS) or {}
    sid = f"{prefix}_{spec.get('suffix') or DEVICE}"
    write = row["type"] in set(spec.get("write_types") or [])
    inputs = {"run_id": "${run_id}", "step_id": sid, "kind": DEVICE_JOB_KIND}
    if write:
        inputs["level"] = ACTION_JOB_LEVEL  # a recorded submit is a write (device_step R-8)
    return {**base, "id": sid, "type": "activity", "activity": "edge_dispatch",
            "outputs": list(spec.get("outputs") or ["object_key", "sha256", "bytes"]),
            "retry_policy": dict(DEVICE_RETRY_POLICY), "inputs": inputs,
            "recording": {"required": True, "system": row["system"], "channel": channel,
                          "effect": "write" if write else "read",
                          "reason": str(spec["reason"]).format(system=row["system"])}}


def placeholder_reason(row: dict, keys: list[str], pending: str | None, cfg: dict) -> str:
    spec = cfg.get(PLACEHOLDER_ROWS) or {}
    return pending or str(spec["reason"]).format(key=keys[0] if keys else phrase_key(row))


def placeholder_step(base: dict, prefix: str, row: dict, reason: str, cfg: dict,
                     marker: str, guard: str) -> dict:
    """A person does a step the library cannot do yet (module doc). ``guard``/role are the
    author's (``marker``); the reason is the template's / config's, never authored."""
    spec = cfg.get(PLACEHOLDER_ROWS) or {}
    return {**base, "id": f"{prefix}_human_task", "type": "approval", "approver_role": marker,
            "guard": guard,
            "payload": {"summary": f"{row['skill']} — {reason}",
                        "approver_hint": str(spec.get("approver_hint") or "")},
            "degrade_when_skipped": {"reason": str(spec["skipped"]).format(
                step=row["skill"], reason=reason)}}


def order_rows(rows: list[dict], cfg: dict) -> list[dict]:
    """Notify after the decision (module doc) — a stable move, ids keep their TT."""
    spec = cfg.get(NOTIFY_AFTER) or {}
    audiences = [_norm(a) for a in (cfg.get("notify_audiences") or {})]
    if not spec or not audiences:
        return rows
    out = list(rows)
    i = 0
    while i < len(out) - 1:
        row, nxt = out[i], out[i + 1]
        text = _norm(row["skill"])
        if (row["type"] in set(spec.get("row_types") or []) and nxt["type"] == "approval"
                and any(re.search(rf"(?<!\w){re.escape(a)}(?!\w)", text) for a in audiences)):
            out[i], out[i + 1] = nxt, row
            i += 2
            continue
        i += 1
    return out


__all__ = ["DEVICE", "pin_definitions", "device_channel", "device_parts", "file_parts", "device_step", "logic_parts",
           "order_rows", "phrase_key", "placeholder_reason", "placeholder_step",
           "split_writes"]
