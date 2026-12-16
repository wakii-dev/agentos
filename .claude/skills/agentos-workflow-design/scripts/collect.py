#!/usr/bin/env python3
"""Phase A from any folder: read what AgentOS already has, through its API (spec
agentos-process-design-skill R-15). Read-only: GET calls only.

    collect.py --work ./process-design/<slug> [--wf-id wf_x] [--q "từ khoá …"] [--models 5]
               [--profile ci]

Saves in the work folder, for ``_api_repo.load`` and the other scripts:
``catalog.json`` (``GET /skill-catalog``: skills by category, usable + blockers, systems — for
the profile's tenant) · ``tools.json`` (``GET /tools``: the output
fields AgentOS declares per MCP tool) · ``workflows.json`` (every workflow the profile sees) ·
``sources/<wf>.json`` (``GET /workflows/<wf>.<tenant>/source``: the target, when it runs on
CI, and the ``--models`` workflows closest to the request) · ``collect.json`` (what was read,
when, for which tenant; whether the target exists).

Exit 0 · 4 the API refused or failed (the message says why; nothing is guessed).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _api import ApiError, call  # noqa: E402
from _api_repo import CATALOG, LISTING, META, SOURCES  # noqa: E402
from _repo import strip_tenant, tokens  # noqa: E402
from _tool_fields import TOOLS, declared  # noqa: E402

PAGE = 100


def _listing(profile: str | None) -> list[dict]:
    items, page = [], 1
    while True:
        doc = call("GET", "/workflows", query={"page": page, "page_size": PAGE}, profile=profile)
        batch = doc.get("items") or []
        items += batch
        if len(batch) < PAGE or len(items) >= int(doc.get("total") or 0):
            return items
        page += 1


def _rank(listed: list[dict], words: set[str], skip: str | None, top: int) -> list[str]:
    scored = []
    for w in listed:
        if w["wf_id"] == skip:
            continue
        theirs = tokens(w.get("name"), w.get("description"))
        union = words | theirs
        score = len(words & theirs) / len(union) if union else 0.0
        if score:
            scored.append((-score, w["wf_id"]))
    return [wf for _, wf in sorted(scored)[:top]]


def _source(wf_id: str, tenant: str, profile: str | None, out: Path) -> bool:
    try:
        src = call("GET", f"/workflows/{wf_id}.{tenant}/source", profile=profile)
    except ApiError as exc:
        if exc.status == 404:
            return False
        raise
    (out / f"{wf_id}.json").write_text(
        json.dumps(src, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return True


def _handoff_targets(srcdir: Path, read: set[str]) -> list[str]:
    """Sub-processes the read workflows hand over to (``workflow_handoff`` steps with a fixed
    ``target_workflow``), not read yet: the plan draws them under the main flow."""
    out: list[str] = []
    for wf in sorted(read):
        path = srcdir / f"{wf}.json"
        if not path.is_file():
            continue
        steps = (json.loads(path.read_text(encoding="utf-8")).get("definition") or {}).get("steps")
        for s in steps or []:
            if (s.get("skill_ref") or {}).get("skill_id") != "workflow_handoff":
                continue
            to = strip_tenant(str((s.get("params") or {}).get("target_workflow") or ""))
            if to and "${" not in to and to not in read and to not in out:
                out.append(to)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", type=Path, required=True, help="work folder of this design")
    ap.add_argument("--wf-id", help="the workflow to change or create (wf_…, no tenant)")
    ap.add_argument("--q", default="", help="words of the request, to find model workflows")
    ap.add_argument("--models", type=int, default=5)
    ap.add_argument("--profile", help="agentos-api profile (default: its own default)")
    a = ap.parse_args(argv)
    work, srcdir = a.work, a.work / SOURCES
    srcdir.mkdir(parents=True, exist_ok=True)
    try:
        catalog = call("GET", "/skill-catalog", profile=a.profile)
        tenant = str(catalog["tenant_id"])
        (work / CATALOG).write_text(
            json.dumps(catalog, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        tools = call("GET", "/tools", profile=a.profile)
        fields = declared(tools["tools"])  # another shape is an error, never "no tools"
        (work / TOOLS).write_text(json.dumps(fields, ensure_ascii=False) + "\n", encoding="utf-8")
        raw = _listing(a.profile)
        (work / LISTING).write_text(json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")
        listed = [
            {
                "wf_id": strip_tenant(str(w.get("id") or w.get("workflow_id") or "")),
                "name": w.get("name"),
                "description": w.get("description"),
                "version": w.get("version"),
            }
            for w in raw
        ]
        target = strip_tenant(a.wf_id) if a.wf_id else None
        exists = bool(target) and _source(target, tenant, a.profile, srcdir)
        triggers, rows = {}, {}
        if exists:
            row = call("GET", f"/workflows/{target}.{tenant}", profile=a.profile)
            triggers[target] = (
                row.get("triggers") or (row.get("definition") or {}).get("triggers") or []
            )
            rows[target] = {
                k: row.get(k) for k in ("name", "description", "domain", "data_classes")
            }
        me = next((w for w in listed if w["wf_id"] == target), {})
        words = tokens(a.q, me.get("name"), me.get("description"))
        models = _rank(listed, words, target, a.models)
        fetched = [m for m in models if _source(m, tenant, a.profile, srcdir)]
        read = {*fetched, *([target] if exists else [])}
        subs = [s for s in _handoff_targets(srcdir, read) if _source(s, tenant, a.profile, srcdir)]
    except (ApiError, KeyError, ValueError) as exc:
        print(f"collect: {exc}", file=sys.stderr)
        return 4
    meta = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tenant": tenant,
        "environment": catalog.get("environment"),
        "target": target,
        "target_exists": exists,
        "models": fetched,
        "subprocesses": subs,
        "listed": listed,
        "triggers": triggers,
        "rows": rows,
        "query": a.q,
    }
    (work / META).write_text(
        json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    skills = sum(len(c.get("skills") or []) for c in catalog.get("categories") or [])
    print(
        json.dumps(
            {
                "work": str(work),
                "tenant": tenant,
                "environment": catalog.get("environment"),
                "skills": skills,
                "systems": len(catalog.get("systems") or []),
                "tools": len(fields),
                "workflows": len(listed),
                "target": target,
                "target_exists": exists,
                "models": fetched,
                "subprocesses": subs,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
