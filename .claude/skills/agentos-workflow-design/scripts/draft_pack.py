#!/usr/bin/env python3
"""Brief → draft worker pack (spec agentos-process-design-skill R-3).

    draft_pack.py --brief brief.json --out tmp/process-design/<slug>/pack.json [--repo .]

The draft is the target pack as shipped (a new pack: a skeleton) with ONE workflow
replaced or added, built only from what the repo already ships: library skills
(``skill_ref``), steps or inputs copied from a shipped workflow (``copy_from``), pack
tables (checked to exist, never copied: a table belongs to the one pack that ships it)
and MCP server declarations found in the shipped packs. A step the brief marks
``need`` (nothing can do it yet) is left out of the definition and becomes a
``declared_gaps`` entry; its dependents wait on its own dependencies instead. A brief that
names a skill, step, input or table the repo does not have is refused (exit 4) — nothing
is invented. ``scripts/pack_lint.py`` and ``scripts/wf_readiness.py --pack`` judge the
draft; this script does not grade it.

Stdlib only; writes only ``--out``. Exit 0 · 4 bad brief / unknown reference.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
from _repo import (  # noqa: E402
    BriefError,
    Repo,
    complete_brief,
    load_view,
    strip_tenant,
    tables_in,
    validate_brief,
)

DRAFT_NOTE = "Pack nháp của skill agentos-workflow-design (spec {slug}); không ship, không cài."
#: ``kind`` of a brief trigger → the pack trigger; only chat needs no extra field. The other
#: kinds need fields only the author knows, so they become a ``structure`` gap.
TRIGGER_FIELDS = {"ticket": "server, tool, query", "schedule": "cron", "handoff": "from"}


class DraftError(ValueError):
    pass


def _bump_minor(version: str) -> str:
    major, minor, *_ = (version.split(".") + ["0", "0"])[:3]
    return f"{major}.{int(minor) + 1}.0"


def _skill_step(repo: Repo, step: dict, deps: list[str]) -> dict:
    sid = strip_tenant(step["skill_id"])
    lib = repo.skills.get(sid)
    if lib is None:
        raise DraftError(
            f"step {step['id']}: skill {sid!r} is not in the library on disk "
            "(similar.py skills to find one, or mark the step kind=need)"
        )
    out = {
        "id": step["id"],
        "depends_on": deps,
        "title": step["title"],
        "type": "ai_generated",
        "skill_ref": {"skill_id": sid, "version": step.get("version") or lib["version"]},
        "params": step.get("params") or {},
    }
    if step.get("guard"):
        out["guard"] = step["guard"]
    return out


def _copied_step(repo: Repo, step: dict, deps: list[str]) -> dict:
    src = repo.step(step["copy_from"])
    if src is None:
        raise DraftError(f"step {step['id']}: copy_from {step['copy_from']!r} not found")
    out = _renamed(copy.deepcopy(src), step.get("rename") or {})
    out.update({"id": step["id"], "depends_on": deps, "title": step["title"]})
    for key in OVERRIDABLE:
        if key in step:
            out[key] = copy.deepcopy(step[key])
    return out


#: keys of a step the brief may set on a copied or replaced step
OVERRIDABLE = ("params", "guard", "inputs", "for_each")
_REF = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)(?=\.)")


def _renamed(step: dict, rename: dict[str, str]) -> dict:
    """``rename`` {source step id: draft step id} applied to every reference of the copied
    step (``${x.…}``, guards, for_each), so a step copied from another workflow points at
    this workflow's steps."""
    if not rename:
        return step
    text = json.dumps(step, ensure_ascii=False)
    text = _REF.sub(lambda m: rename.get(m.group(1), m.group(1)), text)
    return json.loads(text)


def _step_refs(step: dict, names: set[str]) -> set[str]:
    """Step ids (among ``names``) a step reads in its params, inputs, for_each or guard."""
    body = {k: v for k, v in step.items() if k in OVERRIDABLE}
    return {m for m in _REF.findall(json.dumps(body, ensure_ascii=False)) if m in names}


def _approval_step(brief: dict, step: dict, deps: list[str]) -> dict:
    out = {
        "id": step["id"],
        "depends_on": deps,
        "type": "approval",
        "title": step["title"],
        "approver_role": step["approver_role"],
        "payload": {
            "title": brief["name"],
            "summary": step.get("approval_summary") or step["title"],
        },
    }
    if step.get("guard"):
        out["guard"] = step["guard"]
    return out


def _plan(repo: Repo, brief: dict) -> list[tuple[str, dict]]:
    """Final step order as ``(origin, step)``: ``brief`` steps, plus with ``base=keep`` the
    shipped steps the brief does not replace or remove (origin ``kept``)."""
    if brief.get("base") != "keep":
        return [("brief", s) for s in brief["steps"]]
    shipped = repo.steps(brief["wf_id"])
    if not shipped:
        raise DraftError(f"base=keep: {brief['wf_id']} is not shipped (list the whole workflow)")
    have = {s["id"] for s in shipped}
    if unknown := sorted(set(brief.get("remove") or []) - have):
        raise DraftError(f"remove: {unknown} are not steps of the shipped {brief['wf_id']}")
    mine = {s["id"]: s for s in brief["steps"]}
    plan = [
        ("brief", mine[s["id"]]) if s["id"] in mine else ("kept", s)
        for s in shipped
        if s["id"] not in set(brief.get("remove") or [])
    ]
    for step in brief["steps"]:
        if step["id"] in have:
            continue
        at = len(plan)
        if step.get("after"):
            ids = [s["id"] for _, s in plan]
            if step["after"] not in ids:
                raise DraftError(f"step {step['id']}: after {step['after']!r} is not in the draft")
            at = ids.index(step["after"]) + 1
            while at < len(plan) and plan[at][1].get("after") == step["after"]:
                at += 1  # several steps after the same one keep the brief's order
        plan.insert(at, ("brief", step))
    return plan


def _raw_deps(repo: Repo, brief: dict, origin: str, step: dict, previous: str | None):
    """Dependencies before rewiring: given > the copy source's > the shipped step's (a
    replacement keeps its place) > the step before it."""
    if origin == "kept" or "depends_on" in step:
        return list(step.get("depends_on") or [])
    if step.get("copy_from") and (src := repo.step(step["copy_from"])):
        return list(src.get("depends_on") or [])
    if brief.get("base") == "keep" and (old := repo.step(f"{brief['wf_id']}.{step['id']}")):
        return list(old.get("depends_on") or [])
    return [previous] if previous else []


def build_steps(repo: Repo, brief: dict) -> tuple[list[dict], list[dict]]:
    """``(definition steps, declared gaps)`` in final order. A step that waits on a ``need``
    or removed step waits on that step's own dependencies instead (in any order); a
    dependency that is in no step of the draft is refused — never left dangling."""
    plan, raw, previous = _plan(repo, brief), {}, None
    for origin, step in plan:
        raw[step["id"]] = _raw_deps(repo, brief, origin, step, previous)
        previous = step["id"]
    removed = {
        s["id"]: list(s.get("depends_on") or [])
        for s in repo.steps(brief["wf_id"])
        if s["id"] in set(brief.get("remove") or [])
    }
    dropped = {s["id"]: raw[s["id"]] for o, s in plan if o == "brief" and s["kind"] == "need"}
    dropped.update(removed)

    def resolve(deps: list[str], seen: frozenset = frozenset()) -> list[str]:
        out: list[str] = []
        for d in deps:
            if d in seen:
                raise DraftError(f"dependency cycle through {d!r}")
            for x in resolve(dropped[d], seen | {d}) if d in dropped else [d]:
                if x not in out:
                    out.append(x)
        return out

    steps, gaps = [], []
    for origin, step in plan:
        deps = resolve(raw[step["id"]])
        if origin == "kept":
            steps.append({**copy.deepcopy(step), "depends_on": deps})
        elif step["kind"] == "need":
            need = step["need"]
            gaps.append(
                {
                    "kind": need["kind"],
                    "owner": need["owner"],
                    "text": f"Bước {step['id']} ({step['title']}): {need['text']}",
                }
            )
        elif step["kind"] == "approval":
            steps.append(_approval_step(brief, step, deps))
        elif step.get("copy_from"):
            steps.append(_copied_step(repo, step, deps))
        else:
            steps.append(_skill_step(repo, step, deps))
    built = {s["id"] for s in steps}
    for s in steps:
        if dangling := [d for d in s["depends_on"] if d not in built]:
            raise DraftError(
                f"step {s['id']}: depends on {dangling}, which no step of the draft "
                "is: give depends_on in the brief (or copy those steps too)"
            )
    # a step that READS a step of a source workflow the draft does not have would be
    # skipped or fail at run time (a guard on a missing step is silently false): refuse
    sources = {brief["wf_id"]} | {
        s["copy_from"].rpartition(".")[0] for _, s in plan if s.get("copy_from")
    }
    foreign = {x["id"] for wf in sources for x in repo.steps(wf)} - built
    for s in steps:
        if dangling := sorted(_step_refs(s, foreign)):
            raise DraftError(
                f"step {s['id']}: reads step(s) {dangling} that the draft does not have: "
                "rename them (rename: {old: new}), override params/inputs/guard, or copy "
                "those steps too"
            )
    return steps, gaps


def build_inputs(repo: Repo, brief: dict) -> list[dict]:
    """The brief's inputs; with ``base=keep`` the shipped inputs, the brief's replacing or
    adding by name. A copied input keeps the source's keys as they are."""
    out: list[dict] = []
    if brief.get("base") == "keep":
        wf = repo.workflows.get(brief["wf_id"]) or {}
        out = copy.deepcopy((wf.get("definition") or {}).get("inputs") or [])
    for item in brief.get("inputs") or []:
        base = {}
        if item.get("copy_from"):
            base = copy.deepcopy(repo.input(item["copy_from"]) or {})
            if not base:
                raise DraftError(f"input {item['name']}: copy_from {item['copy_from']!r} not found")
        else:
            base = next((copy.deepcopy(i) for i in out if i.get("name") == item["name"]), {})
        own = {k: v for k, v in item.items() if k != "copy_from"}
        merged = {**base, **own}
        if not base:
            merged.setdefault("advanced", False)
        names = [i.get("name") for i in out]
        if item["name"] in names:
            out[names.index(item["name"])] = merged
        else:
            out.append(merged)
    return out


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(x) if x.isdigit() else 0 for x in (version.split(".") + ["0", "0"])[:3])


def _intent(brief: dict, existing: dict | None) -> dict:
    """The brief's sentences; else the shipped workflow's intent; else only the name, which
    the schema refuses — pack_lint then names the gap (owner B), nothing is made up."""
    if brief.get("intent_examples"):
        old = (existing or {}).get("intent") or {}
        return {
            "examples": brief["intent_examples"],
            "negative_examples": old.get("negative_examples") or [],
        }
    if existing and existing.get("intent"):
        return copy.deepcopy(existing["intent"])
    return {"examples": [brief["name"]], "negative_examples": []}


def _triggers(brief: dict, existing: dict | None) -> list[dict] | None:
    """The shipped triggers when they already start the workflow the way the brief says
    (they carry the fields only the author knows); ``None`` = build from the brief."""
    old = (existing or {}).get("triggers") or []
    if any(t.get("kind") == brief["trigger"]["kind"] for t in old):
        return copy.deepcopy(old)
    if brief.get("base") == "keep" and old:
        # a redesign keeps how the shipped workflow starts; a different kind in the brief is
        # a QUESTION on the spec page (AUTO-TRIGGER), not a gap invented for the author
        return copy.deepcopy(old)
    return None


def _definition(brief: dict, existing: dict | None, version: str, inputs, steps) -> dict:
    """Inputs and steps rebuilt from the brief; every other key of a shipped definition
    (``result_steps``, ``mcp_server_strategies``, ``form`` …) kept, so the draft never
    silently drops behaviour the brief does not talk about (AD-5)."""
    old = copy.deepcopy((existing or {}).get("definition") or {})
    out = {
        **old,
        "workflow_id": old.get("workflow_id") or brief["wf_id"],  # source edits keep it
        "name": brief["name"],
        "domain": brief["domain"],
        "tenant_timezone": old.get("tenant_timezone", "Asia/Ho_Chi_Minh"),
        "inputs": inputs,
        "steps": steps,
    }
    if "version" in old:
        out["version"] = version
    return out


def build_pack(repo: Repo, brief: dict, ci_version: str | None = None) -> dict:
    """``ci_version``: the version running on CI (``GET /workflows/<wf_id>.<tenant>``); the
    draft goes above the higher of it and the pack's, and a CI ahead of the pack is a gap."""
    steps, gaps = build_steps(repo, brief)
    trigger = brief["trigger"]
    existing = repo.workflows.get(brief["wf_id"])
    triggers = _triggers(brief, existing)
    if triggers is None and trigger["kind"] in TRIGGER_FIELDS:
        gaps.append(
            {
                "kind": "structure",
                "owner": "builder",
                "text": f"Trigger {trigger['kind']} cần {TRIGGER_FIELDS[trigger['kind']]}"
                f" ({trigger.get('note') or 'chưa có trong brief'}); bản nháp chạy "
                "bằng chat.",
            }
        )
    base = repo.packs.get(brief["pack_id"])
    if existing and repo.wf_pack.get(brief["wf_id"]) != brief["pack_id"]:
        raise DraftError(
            f"{brief['wf_id']} is shipped by pack {repo.wf_pack[brief['wf_id']]!r}, "
            f"not {brief['pack_id']!r} (one workflow id, one pack)"
        )
    kept = {k: copy.deepcopy(v) for k, v in (existing or {}).items() if k != "declared_gaps"}
    shipped_version = existing["version"] if existing else None
    top = max([v for v in (shipped_version, ci_version) if v] or ["0.0.0"], key=_version_key)
    version = _bump_minor(top) if (existing or ci_version) else "0.1.0"
    if ci_version and _version_key(ci_version) > _version_key(shipped_version or "0.0.0"):
        gaps.append(
            {
                "kind": "structure",
                "owner": "builder",
                "text": f"CI chạy {ci_version}, pack trong repo mới {shipped_version or 'chưa có'}"
                ": dựng trên CI từ GET /workflows/<id>/source (mới hơn pack) và chép về pack.",
            }
        )
    workflow = {
        **kept,
        "id": brief["wf_id"],
        "name": brief["name"],
        "version": version,
        "status": kept.get("status", "tested"),
        "domain": brief["domain"],
        "description": brief["description"],
        "data_purpose": brief["data_purpose"],
        "data_classes": brief["data_classes"],
        "intent": _intent(brief, existing),
        "triggers": triggers or [{"kind": "chat"}],
        "definition": _definition(brief, existing, version, build_inputs(repo, brief), steps),
    }
    if gaps:
        workflow["declared_gaps"] = gaps
    tables = sorted(set(brief.get("tables") or []) | tables_in(workflow))
    if repo.tables_known and (missing := [t for t in tables if t not in repo.tables]):
        raise DraftError(
            f"table(s) not shipped in any pack: {missing} (mark the step need "
            "kind=data, or name an existing table)"
        )
    servers = sorted(
        {
            repo.skills[s["skill_ref"]["skill_id"]].get("mcp_server")
            for s in steps
            if s.get("skill_ref")
            and repo.skills.get(s["skill_ref"]["skill_id"], {}).get("mcp_server")
        }
    )
    shipped = ((base or {}).get("deployment") or {}).get("tenants")
    if shipped is not None and not set(brief["tenants"]) <= set(shipped):
        raise DraftError(
            f"pack {brief['pack_id']} ships to tenants {sorted(shipped)}, the brief "
            f"says {sorted(brief['tenants'])}: fix the brief or choose a new pack"
        )
    if base:
        pack = {k: copy.deepcopy(v) for k, v in base.items() if k != "workflows"}
        declared = {s["server_key"] for s in pack.get("mcp_servers") or []}
        pack.setdefault("mcp_servers", []).extend(
            copy.deepcopy(repo.servers[k])
            for k in servers
            if k not in declared and k in repo.servers
        )
    else:
        pack = {
            "pack_id": brief["pack_id"],
            "pack_version": "0.1.0",
            "schema": 2,
            "deployment": {"kind": "ho_shared", "tenants": brief["tenants"]},
            "intent_labels": [f"workflow:{brief['wf_id']}"],
            "worker": brief.get("worker")
            or {"worker_id": "wk_" + brief["pack_id"].replace("-", "_")},
            "mcp_servers": [copy.deepcopy(repo.servers[k]) for k in servers if k in repo.servers],
        }
        if not brief.get("worker"):
            gaps.append(
                {
                    "kind": "structure",
                    "owner": "builder",
                    "text": "Pack mới chưa có khối worker (tên nhân viên số, chủ sở hữu, "
                    "mức uỷ quyền).",
                }
            )
            workflow["declared_gaps"] = gaps
    pack["_comment"] = [DRAFT_NOTE.format(slug=brief["slug"])]
    scope = (pack.get("deployment") or {}).get("workflow_tenants")
    if isinstance(scope, dict):  # the pack scopes each workflow: this one runs for the brief's
        scope[brief["wf_id"]] = sorted(brief["tenants"])
    if f"workflow:{brief['wf_id']}" not in pack.setdefault("intent_labels", []):
        pack["intent_labels"].append(f"workflow:{brief['wf_id']}")
    others = (base or {}).get("workflows") or []
    if any(w["id"] == brief["wf_id"] for w in others):
        pack["workflows"] = [
            workflow if w["id"] == brief["wf_id"] else copy.deepcopy(w) for w in others
        ]
    else:
        pack["workflows"] = [copy.deepcopy(w) for w in others] + [workflow]
    return pack


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument(
        "--api", type=Path, metavar="WORK", help="work folder filled by collect.py (no repo needed)"
    )
    ap.add_argument("--brief", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--ci-workflow",
        type=Path,
        help="saved answer of agentos-api GET /workflows/<wf_id>.<tenant> (version)",
    )
    a = ap.parse_args(argv)
    try:
        repo = load_view(a.repo, a.api)
        raw = json.loads(a.brief.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("base") == "keep":
            if why := repo.unread.get(str(raw.get("wf_id"))):  # before the brief is judged
                raise DraftError(
                    f"base=keep: {raw['wf_id']} is on CI but its source cannot be read "
                    f"({why}). It cannot be edited from this account: ask its owner or the "
                    "tenant admin, or design a new workflow and put the choice as the first "
                    "question on the page"
                )
        brief = validate_brief(complete_brief(repo, raw))
        ci_version = None
        if a.ci_workflow:
            doc = json.loads(a.ci_workflow.read_text(encoding="utf-8"))
            if not isinstance(doc, dict) or not isinstance(doc.get("version"), str):
                raise ValueError(f"{a.ci_workflow}: not a workflow answer (no version)")
            ci_version = doc["version"]
        pack = build_pack(repo, brief, ci_version)
    except BriefError as exc:
        print(
            json.dumps(
                {"problems": exc.problems, "questions": exc.questions}, ensure_ascii=False, indent=1
            ),
            file=sys.stderr,
        )
        return 4
    except (DraftError, OSError, ValueError, KeyError) as exc:
        print(f"draft_pack: {exc}", file=sys.stderr)
        return 4
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    wf = next(w for w in pack["workflows"] if w["id"] == brief["wf_id"])
    print(
        json.dumps(
            {
                "out": str(a.out),
                "workflow": wf["id"],
                "version": wf["version"],
                "ci_version": ci_version,
                "steps": len(wf["definition"]["steps"]),
                "declared_gaps": len(wf.get("declared_gaps") or []),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
