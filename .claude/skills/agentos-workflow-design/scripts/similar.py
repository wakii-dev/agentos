#!/usr/bin/env python3
"""Find what a new process can reuse (spec agentos-process-design-skill R-2, R-3).

    similar.py workflows --brief brief.json [--ci-workflows page.json ...] [--top 5]
    similar.py skills --q "đọc hoá đơn điện tử" [--server lc-order-read] [--ci-skills page.json ...]

``workflows``: shipped workflows ranked by what they share with the brief (library skills,
MCP servers, pack tables, words of name + description); the brief's own wf_id is left out.
``--ci-workflows`` adds workflows that exist only on CI (pages of ``agentos-api GET
/workflows``), ranked by words only. ``skills``: library skills (repo, plus pages of
``GET /skills`` with ``--ci-skills``) matching the words, to pick ``skill_id`` for a step.
Stdlib only, read-only. Exit 0 · 4 bad input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
from _repo import (
    BriefError,
    Repo,
    complete_brief,
    load_view,
    strip_tenant,
    tables_in,
    tokens,
    validate_brief,
)  # noqa: E402

#: weight of one shared item of each kind (a shared skill says more than a shared word)
WEIGHTS = {"skills": 3.0, "servers": 2.0, "tables": 2.0}
WORD_WEIGHT = 10.0  # × Jaccard of the word sets


def _pages(paths: list[Path]) -> list[dict]:
    """Items of saved API pages: ``{items: [...]}`` or a bare list. Anything else (an
    ``agentos-api`` error view ``{http_status, ...}`` saved by ``>``) is refused, never read
    as an empty page."""
    out: list[dict] = []
    for path in paths:
        doc = json.loads(path.read_text(encoding="utf-8"))
        items = doc.get("items") if isinstance(doc, dict) else doc
        if not isinstance(items, list):
            raise ValueError(f"{path}: not an API page ({{items: [...]}}): {str(doc)[:200]}")
        out += items
    return out


def _catalog_items(path: Path) -> list[dict]:
    """Skills of a saved ``GET /skill-catalog`` answer; anything else is refused."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("categories"), list):
        raise ValueError(f"{path}: not a GET /skill-catalog answer")
    return [s for c in doc["categories"] for s in c.get("skills") or []]


def brief_features(repo: Repo, brief: dict) -> dict[str, set[str]]:
    skills: set[str] = set()
    tables = set(brief.get("tables") or []) | tables_in(brief)
    for item in brief.get("inputs") or []:
        if item.get("copy_from"):
            tables |= tables_in(repo.input(item["copy_from"]) or {})
    steps = list(brief.get("steps") or [])
    if brief.get("base") == "keep":  # a redesign is made of the shipped steps too
        steps += [
            {"title": s.get("title", ""), "copy_from": f"{brief['wf_id']}.{s['id']}"}
            for s in repo.steps(brief.get("wf_id", ""))
        ]
    for step in steps:
        if step.get("skill_id"):
            skills.add(strip_tenant(step["skill_id"]))
        elif step.get("copy_from") and (src := repo.step(step["copy_from"])):
            skills |= {src["skill_ref"]["skill_id"]} if src.get("skill_ref") else set()
            tables |= tables_in(src)
    servers = {
        repo.skills[s]["mcp_server"] for s in skills if repo.skills.get(s, {}).get("mcp_server")
    }
    servers |= {s["system"] for s in steps if s.get("system") in repo.servers}
    words = tokens(brief.get("name"), brief.get("description"), *(s.get("title") for s in steps))
    return {"skills": skills, "servers": servers, "tables": tables, "words": words}


def score(mine: dict[str, set[str]], theirs: dict[str, set[str]]) -> tuple[float, dict]:
    shared = {k: sorted(mine[k] & theirs[k]) for k in WEIGHTS}
    union = mine["words"] | theirs["words"]
    jaccard = len(mine["words"] & theirs["words"]) / len(union) if union else 0.0
    total = sum(WEIGHTS[k] * len(v) for k, v in shared.items()) + WORD_WEIGHT * jaccard
    return round(total, 2), {**shared, "word_overlap": round(jaccard, 3)}


def rank_workflows(repo: Repo, brief: dict, ci_items: list[dict], top: int) -> list[dict]:
    mine = brief_features(repo, brief)
    named = set(brief.get("references") or [])
    rows = []
    target = brief.get("wf_id")
    for wf_id in repo.workflows:
        total, why = score(mine, repo.features(wf_id))
        rows.append(
            {
                "wf_id": wf_id,
                "name": repo.workflows[wf_id].get("name"),
                "pack_id": repo.wf_pack[wf_id],
                "where": "repo",
                "score": total,
                "named_by_user": wf_id in named,
                "target": wf_id == target,
                "shared": why,
                "steps": [s["id"] for s in repo.steps(wf_id)],
            }
        )
    for item in ci_items:
        wf_id = strip_tenant(str(item.get("workflow_id") or item.get("id") or ""))
        if not wf_id or wf_id in repo.workflows:
            continue
        words = tokens(item.get("name"), item.get("description"))
        union = mine["words"] | words
        jac = len(mine["words"] & words) / len(union) if union else 0.0
        rows.append(
            {
                "wf_id": wf_id,
                "name": item.get("name"),
                "pack_id": None,
                "where": "ci",
                "score": round(WORD_WEIGHT * jac, 2),
                "named_by_user": wf_id in named,
                "target": wf_id == target,
                "shared": {"word_overlap": round(jac, 3)},
                "steps": [],
            }
        )
    # the workflow being redesigned first (its own steps are the closest model), then the
    # ones the user named, then by score
    rows.sort(key=lambda r: (not r["target"], not r["named_by_user"], -r["score"], r["wf_id"]))
    return rows[:top]


def search_skills(
    repo: Repo, query: str, server: str | None, ci_items: list[dict], top: int
) -> list[dict]:
    want = tokens(query)
    pool = {
        sid: {
            "skill_id": sid,
            "version": s.get("version"),
            "server": s.get("mcp_server"),
            "tools": s.get("tools") or [],
            "name": (s.get("spec") or {}).get("name"),
            "type": (s.get("spec") or {}).get("skill_type"),
            "where": "repo",
            "_text": (
                sid,
                json.dumps(s.get("tools")),
                s.get("mcp_server"),
                (s.get("spec") or {}).get("name"),
                (s.get("spec") or {}).get("mission"),
            ),
        }
        for sid, s in repo.skills.items()
    }
    for item in ci_items:
        if item.get("library_id"):  # a GET /skill-catalog item: live facts win
            lib = str(item["library_id"])
            pool[lib] = {
                "skill_id": lib,
                "version": item.get("version"),
                "server": next((x["server_key"] for x in item.get("tools") or []), None),
                "tools": [x["tool"] for x in item.get("tools") or []],
                "name": item.get("name"),
                "type": item.get("skill_type"),
                "where": "ci-catalog",
                "source": item.get("source"),
                "usable": item.get("usable"),
                "blockers": [b.get("code") for b in item.get("blockers") or []],
                "_text": (
                    lib,
                    item.get("name"),
                    item.get("mission"),
                    " ".join(x["tool"] for x in item.get("tools") or []),
                ),
            }
            continue
        sid = strip_tenant(str(item.get("skill_id") or ""))
        if sid and sid not in pool and item.get("status") in (None, "published"):
            pool[sid] = {
                "skill_id": sid,
                "version": item.get("current_version"),
                "server": None,
                "tools": [],
                "name": item.get("name"),
                "type": item.get("skill_type"),
                "where": "ci",
                "_text": (sid, item.get("name"), item.get("description")),
            }
    rows = []
    for row in pool.values():
        if server and row["server"] != server:
            continue
        hit = want & tokens(*row.pop("_text"))
        if hit or (server and not want):
            rows.append({**row, "matched": sorted(hit), "score": len(hit)})
    rows.sort(key=lambda r: (-r["score"], r["skill_id"]))
    return rows[:top]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", type=Path, default=Path("."), help="AgentOS repo root")
    ap.add_argument(
        "--api", type=Path, metavar="WORK", help="work folder filled by collect.py (no repo needed)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("workflows")
    w.add_argument("--brief", type=Path, required=True)
    w.add_argument("--ci-workflows", type=Path, action="append", default=[])
    w.add_argument("--top", type=int, default=5)
    s = sub.add_parser("skills")
    s.add_argument("--q", default="")
    s.add_argument("--server")
    s.add_argument("--ci-skills", type=Path, action="append", default=[])
    s.add_argument(
        "--ci-catalog",
        type=Path,
        help="saved answer of GET /skill-catalog (live source, usable, blockers)",
    )
    s.add_argument("--top", type=int, default=10)
    a = ap.parse_args(argv)
    try:
        repo = load_view(a.repo, a.api)
        if a.cmd == "workflows":
            # a brief still being written is enough to look for models (step 2 before 1 ends)
            raw = json.loads(a.brief.read_text(encoding="utf-8"))
            brief = validate_brief(complete_brief(repo, raw), partial=True)
            out = rank_workflows(repo, brief, _pages(a.ci_workflows), a.top)
        else:
            if not (a.q or a.server):
                ap.error("skills needs --q and/or --server")
            items = _pages(a.ci_skills)
            if a.ci_catalog:
                items += _catalog_items(a.ci_catalog)
            out = search_skills(repo, a.q, a.server, items, a.top)
    except BriefError as exc:
        print(
            json.dumps(
                {"problems": exc.problems, "questions": exc.questions}, ensure_ascii=False, indent=1
            ),
            file=sys.stderr,
        )
        return 4
    except (OSError, ValueError, KeyError) as exc:
        print(f"similar: {exc}", file=sys.stderr)
        return 4
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
