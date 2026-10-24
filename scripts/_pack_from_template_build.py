"""Pure build side of ``scripts/pack_from_template.py``: template rows -> pack v2 drafts.

No I/O except reading library packs, no DB, no LLM (factory spec T-2, R-21). Same
input ⇒ byte-identical output: workflows keep template order, steps follow TT, every
JSON object is written with sorted keys.

Mapping rule (R-21 — reuse first)
=================================
A template row has one or more definition keys (``gen-dwf-inventory.definition_keys``:
MCP family + tool, or skill type + verb phrase). A library definition answers EACH key it
declares in ``spec.provenance.library_key(s)`` (alternatives); an MCP definition without
that declaration answers the composite ``mcp:<family>.<tool>`` of the tools it calls. Then, per row:

* **mapped** — one published definition whose keys == the row's keys;
* **partial** — the definition with the most keys that are all in the row (never one
  calling a tool the reviewed binding did not approve); the uncovered keys go into a
  ``TODO_AUTHOR`` note (split the step or add a composite definition);
* **new** — nothing matches: ``skill_ref`` is the placeholder ``todo_new_skill@0.0.0``
  and ``params.TODO_NEW_SKILL`` describes the definition to build ("cần skill mới");
* **approval** / **human** — a platform ``approval`` step; a human-done row ("Người
  (agent chuẩn bị)…") is an approval with ``degrade_when_skipped`` (spec Design §T-2).

Markers ``TODO_AUTHOR`` / ``TODO_NEW_SKILL`` are what the author fills and what lint
(T-3, check 8) refuses — a draft is never seedable as is (and ``drafts/`` is not
discovered by the loader).
"""
from __future__ import annotations

import collections
import json
import re
from dataclasses import dataclass
from pathlib import Path

from _pack_from_template_source import CATALOG, INVENTORY

from services.runtime.tools.mcp_gate import ENFORCED_APPROVAL_GUARD

TODO_AUTHOR = "TODO_AUTHOR"
TODO_NEW_SKILL = "TODO_NEW_SKILL"
PLACEHOLDER_REF = {"skill_id": "todo_new_skill", "version": "0.0.0"}
TOKEN_STRATEGY = "skill_owner_secret"
PACK_VERSION = "0.1.0"
HUMAN_PREFIX = "Người ("  # "Người (agent chuẩn bị)": a person does it, the agent prepares
MAPPED, PARTIAL, NEW, APPROVAL, HUMAN = "mapped", "partial", "new", "approval", "human"

_ID = re.compile(r"[^a-z0-9]+")
_LEVEL = re.compile(r"^L([0-5])")
_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class BuildError(ValueError):
    """Template + library cannot be turned into packs deterministically."""


@dataclass(frozen=True)
class LibDef:
    skill_id: str
    version: str
    keys: frozenset
    credential: str
    required_params: tuple
    pack_id: str
    mcp_server: str = ""
    tools: tuple = ()


def _snake(text: str) -> str:
    return _ID.sub("_", text.lower()).strip("_")


def _semver_key(v: str) -> tuple:
    m = _SEMVER.match(v)
    if not m:
        raise BuildError(f"library version {v!r} is not major.minor.patch")
    return tuple(int(x) for x in m.groups())


def mcp_key(server: str, tool: str) -> str:
    return f"mcp:{INVENTORY.FAMILY.get(server, server)}.{tool}"


def entry_keys(entry: dict) -> list[frozenset]:
    """The key sets a definition ANSWERS. Declared ``provenance.library_key(s)`` are
    alternatives (one definition implementing several clustered phrases), so each is its
    own answer; an undeclared MCP definition answers the COMPOSITE of its tools' keys."""
    prov = (entry.get("spec") or {}).get("provenance") or {}
    declared = list(prov.get("library_keys") or [])
    if prov.get("library_key"):
        declared.append(prov["library_key"])
    if declared:
        return [frozenset({str(k)}) for k in sorted(set(map(str, declared)))]
    if entry.get("mcp_server") and entry.get("tools"):
        return [frozenset(mcp_key(entry["mcp_server"], t) for t in entry["tools"])]
    return []


def load_library(lib_dir: Path) -> list[LibDef]:
    """Published, keyed definitions of every ``library-*.json`` in ``lib_dir`` (sorted),
    validated by the ONE loader (an invalid library pack fails loud here)."""
    from services.runtime.workforce_seed.loader import load_pack

    out = []
    for path in sorted(lib_dir.glob("library-*.json")):
        pack = load_pack(str(path))
        for entry in pack.get("skills") or []:
            if entry.get("status", "published") != "published":
                continue
            answers = entry_keys(entry)
            required = tuple(sorted(str(p["name"]) for p in entry.get("parameters") or []
                                    if p.get("required") and "default" not in p))
            out += [LibDef(entry["skill_id"], entry["version"], keys,
                           str(entry.get("credential") or "none"), required,
                           str(pack["pack_id"]), str(entry.get("mcp_server") or ""),
                           tuple(sorted(entry.get("tools") or ()))) for keys in answers]
    return out


def _pick(cands: list[LibDef]) -> LibDef:
    # most keys, then lowest skill_id, then newest version — total order, deterministic
    return sorted(cands, key=lambda d: (-len(d.keys), d.skill_id,
                                        tuple(-x for x in _semver_key(d.version))))[0]


def match(keys: list[str], library: list[LibDef]) -> tuple[str, LibDef | None, list[str]]:
    """``(status, definition, uncovered keys)`` for one row's definition keys."""
    wanted = frozenset(keys)
    exact = [d for d in library if d.keys == wanted]
    if exact:
        return MAPPED, _pick(exact), []
    sub = [d for d in library if d.keys < wanted]
    if sub:
        best = _pick(sub)
        return PARTIAL, best, [k for k in keys if k not in best.keys]
    return NEW, None, list(keys)


def _level(text: str) -> str:
    m = _LEVEL.match(text or "")
    if not m:
        raise BuildError(f"delegation level {text!r} does not start with L0..L5")
    return f"L{m.group(1)}"


def _proposed_id(key: str) -> str:
    if key.startswith("mcp:"):
        fam, tool = key[4:].split(".", 1)
        return "sk_" + _snake(f"{fam}_{tool}")
    import hashlib

    kind = key.split(":", 1)[0]
    return f"sk_{_snake(kind)}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}"


def _row_kind(row: dict) -> str:
    if row["type"] == "approval":
        return APPROVAL
    if row["who"].startswith(HUMAN_PREFIX):
        return HUMAN
    return "skill"


def _approver_hint(who: str, hints: dict) -> str:
    """The template's free-text "Ai làm" → the pack's approver hint, through the config
    table (one place; keeps legacy tokens of the template out of pack data). Unmapped ⇒
    fail loud so a new value in the template is reviewed, not copied."""
    if who not in hints:
        raise BuildError(f"'Ai làm' value {who!r} has no entry in config approver_hints")
    return hints[who]


def _step(row: dict, prev: str | None, library: list[LibDef], src: str,
          hints: dict) -> tuple[dict, dict]:
    """``(step, mapping record)`` for one template row."""
    kind = _row_kind(row)
    keys = [k for k, _ in INVENTORY.definition_keys(row)]
    binding = CATALOG.bind(row)
    tt = int(row["tt"])
    base = {"title": row["skill"], "depends_on": [prev] if prev else [], "source_ref": src}
    rec = {"wf": row["wf"], "tt": tt, "worker": row["worker"], "keys": keys,
           "mcp": sorted(binding), "type": row["type"]}
    if kind in (APPROVAL, HUMAN):
        step = {**base, "id": f"s{tt:02d}_{'approval' if kind == APPROVAL else 'human_task'}",
                "type": "approval", "approver_role": TODO_AUTHOR,
                "payload": {"summary": row["skill"],
                            "approver_hint": _approver_hint(row["who"], hints)}}
        # The platform gate only counts a GUARDED approval as the gate of an L3+ write
        # (a guardless one was auto-approved by the pre-TD-1216 engine) — the same
        # always-true guard the build seam adds (tools/mcp_gate.govern_mcp_writes).
        step["guard"] = ENFORCED_APPROVAL_GUARD
        if kind == HUMAN:
            step["guard"] = TODO_AUTHOR
            step["degrade_when_skipped"] = {
                "reason": f"{TODO_AUTHOR}: một câu cho người dùng khi bước người làm bị bỏ qua"}
        rec.update(status=kind, ref=None, uncovered=[], servers={})
        return step, rec
    status, d, uncovered = match(keys, library)
    # the step is named after what it calls first: the referenced definition's key
    first = next((k for k in keys if d is not None and k in d.keys), keys[0])
    suffix = first[4:].split(".", 1)[1] if first.startswith("mcp:") else _snake(row["type"])
    step = {**base, "id": f"s{tt:02d}_{suffix}", "type": "ai_generated"}
    if d is None:
        step["skill_ref"] = dict(PLACEHOLDER_REF)
        step["params"] = {TODO_NEW_SKILL: {
            "definition_keys": keys, "proposed_skill_id": _proposed_id(first),
            "skill_type": row["type"],
            "mcp": {srv: sorted(tls) for srv, tls in sorted(binding.items())},
            "credential": "required" if binding else "none",
            **({"token_strategy": TOKEN_STRATEGY} if binding else {})}}
    else:
        if binding and d.credential != "required":
            raise BuildError(f"{row['wf']}#{tt}: library {d.skill_id}@{d.version} calls MCP "
                             "but does not declare credential: required")
        step["skill_ref"] = {"skill_id": d.skill_id, "version": d.version}
        params = {p: TODO_AUTHOR for p in d.required_params}
        if uncovered:
            params[TODO_AUTHOR] = ("bước còn dùng " + ", ".join(uncovered)
                                   + " — tách bước hoặc dùng định nghĩa gộp")
        step["params"] = params
    # Servers the step will really call: the definition's own (an RSA family definition
    # may sit on the alias server), plus the reviewed binding for keys it does not cover.
    servers: dict[str, set] = collections.defaultdict(set)
    if d is not None and d.mcp_server:
        servers[d.mcp_server].update(d.tools)
    for srv, tls in binding.items():
        servers[srv].update(t for t in tls if mcp_key(srv, t) in uncovered)
    rec.update(status=status, ref=None if d is None else f"{d.skill_id}@{d.version}",
               uncovered=uncovered, servers={k: sorted(v) for k, v in servers.items() if v})
    return step, rec


def _servers(records: list[dict]) -> list[dict]:
    tools: dict[str, set] = collections.defaultdict(set)
    for r in records:
        for srv, tls in r["servers"].items():
            tools[srv].update(tls)
    out = []
    for srv in sorted(tools):
        levels = [_level(CATALOG.TOOL_LEVEL[(srv, t)]) for t in tools[srv]]
        out.append({"server_key": srv, "display_name": CATALOG.SERVER_INDEX[srv][1],
                    "token_strategy": TOKEN_STRATEGY, "delegation_level": max(levels),
                    "allow_tools": sorted(tools[srv])})
    return out


def workflow_id(team: str, wf: str) -> str:
    body = _snake(wf.removeprefix("WF-"))
    return f"wf_{body}" if body.startswith(team.lower()) else f"wf_{team.lower()}_{body}"


#: A list bullet inside a (whitespace-collapsed) template cell: " - x", " -x", " • x".
_BULLET = re.compile(r"\s[-•*]\s?(?=\S)")


def _clean_cell(text: str) -> str:
    """One template cell as one line: list bullets → ", " (none right after a ":" or at
    the start), spaces collapsed, an empty cell ("None") → ""."""
    out = " ".join(str(text or "").split())
    if out == "None":
        return ""
    out = re.sub(r"^[-•*]\s*", "", out)
    out = _BULLET.sub(", ", out).replace(" :", ":").replace(":,", ":")
    return out.strip(" ,")


def describe_workflow(wf_name: str, rows: list[dict], text: dict | None,
                      trigger: str = "") -> str:
    """The workflow description, from TEMPLATE data only (the config says which columns).

    First sentence = what distinguishes this workflow — the use-case row's ``summary``
    columns (it becomes a generated intent example, ``intent.examples``), else — no
    use-case row, or one that only repeats the name — the workflow name and its own
    steps. Then the
    ``details`` columns (``label: text.``) and the trigger text. Never a constant: two
    workflows sharing a description is a :class:`BuildError` (``build_all``)."""
    # ";" inside a summary cell is a list separator, not a sentence end
    summary = " – ".join(p for p in (_clean_cell(x).replace(";", ",").rstrip(".;:, ")
                                     for x in (text or {}).get("summary") or []) if p)
    name = _clean_cell(wf_name).rstrip(".;:, ")
    if not summary or summary.casefold() == name.casefold():
        # nothing beyond the name ⇒ the name + its own steps (the name alone would add
        # no example beyond the name templates)
        steps = ", ".join(_clean_cell(r["skill"]) for r in rows if _clean_cell(r["skill"]))
        summary = f"{name}: {steps}" if steps else name
    parts = [summary.rstrip(".;:, ") + "."]
    for label, value in (text or {}).get("details") or []:
        value = _clean_cell(value)
        if value:
            parts.append(f"{label}: {value.rstrip('.;:, ')}.")
    if _clean_cell(trigger):
        parts.append(f"Kích hoạt: {_clean_cell(trigger).rstrip('.;:, ')}.")
    return " ".join(parts)


def build_pack(worker: dict, rows: list[dict], wf_tenants: dict, wf_trigger: dict,
               library: list[LibDef], slug: str, label: str,
               hints: dict, wf_text: dict | None = None) -> tuple[str, dict, list[dict]]:
    """``(file stem, pack, mapping records)`` for one worker."""
    from services.runtime.workers.persona_name import normalise_persona_name

    team, code = worker["team"], worker["code"]
    pack_id = f"{team.lower()}-{code.lower()}-{slug}"
    by_wf: dict[str, list[dict]] = collections.OrderedDict()
    for r in rows:
        by_wf.setdefault(r["wf"], []).append(r)
    workflows, records, tenants = [], [], set()
    for wf, wf_rows in by_wf.items():
        wf_rows = sorted(wf_rows, key=lambda r: int(r["tt"]))
        tts = [int(r["tt"]) for r in wf_rows]
        if len(set(tts)) != len(tts):
            raise BuildError(f"{wf}: duplicate TT {tts}")
        steps, prev = [], None
        src = f"{label}!Worker-Workflow-Skill:{wf}"
        for r in wf_rows:
            step, rec = _step(r, prev, library, f"{src}#{r['tt']}", hints)
            steps.append(step)
            records.append(rec)
            prev = step["id"]
        tenants.update(wf_tenants[wf])
        desc = describe_workflow(wf_rows[0]["wf_name"], wf_rows, (wf_text or {}).get(wf),
                                 wf_trigger.get(wf, ""))
        workflows.append({
            "id": workflow_id(team, wf), "name": wf_rows[0]["wf_name"], "description": desc,
            "domain": team.lower(), "version": "1.0.0", "status": "tested",
            "source_ref": src, "data_purpose": f"{TODO_AUTHOR}: mục đích xử lý dữ liệu (R-15)",
            "data_classes": [], "triggers": [{"kind": "chat"}],
            "definition": {"workflow_id": workflow_id(team, wf), "name": wf_rows[0]["wf_name"],
                           "domain": team.lower(), "tenant_timezone": "Asia/Ho_Chi_Minh",
                           "steps": steps}})
    pack = {
        "pack_id": pack_id, "pack_version": PACK_VERSION, "schema": 2,
        "requested_by": TODO_AUTHOR, "built_by": "scripts/pack_from_template.py",
        "_comment": [
            f"DRAFT generated from {label} by scripts/pack_from_template.py — do not "
            "hand-edit; regenerate. Not seeded (drafts/ is outside the loader's discovery).",
            f"{TODO_AUTHOR}: worker.owner_sub, approver_role, params, guards, data_purpose, "
            "intent (>=8/>=3), golden, schedule/ticket triggers — then lint (T-3).",
            f"{TODO_NEW_SKILL}: steps on todo_new_skill@0.0.0 need a library definition first.",
        ],
        "worker": {"worker_id": f"wk_{team.lower()}_{code.lower()}",
                   "display_name": normalise_persona_name(worker["name"]),
                   "description": worker["scope"] or worker["name"],
                   "owner_sub": TODO_AUTHOR, "visibility": "tenant", "workplace": "cluster",
                   "delegation_level": int(_level(worker["level"])[1]), "status": "active",
                   "version": "1.0.0"},
        "mcp_servers": _servers(records),
        "workflows": workflows,
        "intent_labels": [f"workflow:{w['id']}" for w in workflows],
    }
    tenants = sorted(tenants)
    if len(tenants) > 1:
        pack["deployment"] = {"kind": "ho_shared", "tenants": tenants}
    else:
        pack["tenant_id"] = tenants[0]
        pack["deployment"] = {"kind": "tenant"}
    return pack_id, pack, records


def build_all(data: dict, library: list[LibDef], cfg: dict) -> tuple[dict, list[dict]]:
    """``({stem: pack}, records)`` for every worker of every configured template."""
    slugs = cfg["slugs"]
    labels = {t["team"]: t["label"] for t in cfg["templates"]}
    by_worker = collections.defaultdict(list)
    for s in data["skills"]:
        by_worker[s["worker"]].append(s)
    packs, records = {}, []
    for w in data["workers"]:
        if w["code"] not in slugs:
            raise BuildError(f"worker {w['code']} has no English slug in config slugs")
        if not by_worker.get(w["code"]):
            raise BuildError(f"worker {w['code']} has no skill rows")
        stem, pack, recs = build_pack(w, by_worker[w["code"]], data["wf_tenants"],
                                      data["wf_trigger"], library, slugs[w["code"]],
                                      labels[w["team"]], cfg["approver_hints"],
                                      data.get("wf_text") or {})
        packs[stem] = pack
        for r in recs:
            r["pack"] = stem
        records += recs
    _check_distinct_descriptions(packs)
    return packs, records


def _check_distinct_descriptions(packs: dict) -> None:
    """Every generated workflow is described differently (its first sentence is an
    intent example — identical text routes nowhere). Fail loud, naming both."""
    seen: dict[str, str] = {}
    for stem, pack in sorted(packs.items()):
        for wf in pack["workflows"]:
            other = seen.setdefault(wf["description"], wf["id"])
            if other != wf["id"]:
                raise BuildError(f"workflows {other} and {wf['id']} ({stem}) share the "
                                 f"description {wf['description']!r} — add a distinguishing "
                                 "column to the template config 'description'")


def dump(pack: dict) -> str:
    return json.dumps(pack, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


__all__ = ["APPROVAL", "BuildError", "HUMAN", "LibDef", "MAPPED", "NEW", "PARTIAL",
           "PLACEHOLDER_REF", "TODO_AUTHOR", "TODO_NEW_SKILL", "build_all", "build_pack",
           "describe_workflow", "dump", "entry_keys", "load_library", "match",
           "workflow_id"]
