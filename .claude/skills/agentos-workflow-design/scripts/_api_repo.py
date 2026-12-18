"""The repo view (``_repo.Repo``) built from what the AgentOS API answered, so the skill works
from ANY folder (spec agentos-process-design-skill R-15). ``collect.py`` saves the answers in
the work folder; this module turns them into the same ``Repo`` the rest of the skill reads:

* ``workflows`` — the source (``GET /workflows/<id>/source``) of the target and of the model
  workflows fetched, keyed by the id without the tenant suffix;
* ``skills`` — the live catalog (``GET /skill-catalog``), keyed by ``library_id``;
* ``servers`` — the catalog's systems;
* ``tables`` — unknown (``tables_known`` False): the server checks ``${table.*}`` at the dry
  run, the skill does not guess.

Pure file reading; no call here.
"""

from __future__ import annotations

import json
from pathlib import Path

from _repo import Repo, strip_tenant

CATALOG, LISTING, SOURCES, META = "catalog.json", "workflows.json", "sources", "collect.json"


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _skill(item: dict) -> dict:
    tools = item.get("tools") or []
    return {
        "skill_id": item["library_id"],
        "version": item.get("version"),
        "mcp_server": tools[0]["server_key"]
        if len({t["server_key"] for t in tools}) == 1
        else None,
        "credential": "required" if tools else "none",
        "tools": [t["tool"] for t in tools],
        "usable": item.get("usable"),
        "blockers": item.get("blockers") or [],
        "source": item.get("source"),
        "spec": {
            "skill_id": item["library_id"],
            "name": item.get("name"),
            "mission": item.get("mission"),
            "skill_type": item.get("skill_type"),
            "inputs": item.get("inputs") or [],
            "outputs": item.get("outputs") or [],
        },
    }


def load(work: Path) -> Repo:
    """A ``Repo`` from a work folder ``collect.py`` filled."""
    meta = _read(work / META)
    catalog = _read(work / CATALOG)
    repo = Repo(root=work, tables_known=False)
    repo.unread = {k: str(v.get("why") or "") for k, v in (meta.get("unread") or {}).items()}
    for c in catalog.get("categories") or []:
        for item in c.get("skills") or []:
            repo.skills.setdefault(item["library_id"], _skill(item))
    for s in catalog.get("systems") or []:
        repo.servers[s["server_key"]] = {
            "server_key": s["server_key"],
            "display_name": s.get("display_name"),
        }
    tenant = catalog.get("tenant_id")
    for path in sorted((work / SOURCES).glob("*.json")):
        src = _read(path)
        definition = src.get("definition") or {}
        wf_id = strip_tenant(str(src.get("workflow_id") or definition.get("workflow_id")))
        listed = next((w for w in meta.get("listed", []) if w["wf_id"] == wf_id), {})
        repo.workflows[wf_id] = {
            "id": wf_id,
            "name": definition.get("name") or listed.get("name") or wf_id,
            "description": listed.get("description") or "",
            "version": src.get("version"),
            "domain": definition.get("domain"),
            "triggers": definition.get("triggers") or meta.get("triggers", {}).get(wf_id) or [],
            "definition": definition,
            # workflow-level fields the source does not carry: the CI row's, else said plainly
            "data_classes": (meta.get("rows", {}).get(wf_id) or {}).get("data_classes") or [],
            "data_purpose": "Giữ như bản đang chạy trên CI (thiết kế không đổi mục đích xử lý).",
            "_source": {
                k: src.get(k)
                for k in ("version", "source_version", "source_origin", "stale", "workflow_id")
            },
        }
        pack_id = src.get("pack_id") or f"api-{tenant}"
        repo.wf_pack[wf_id] = pack_id
        repo.packs.setdefault(
            pack_id,
            {
                "pack_id": pack_id,
                "pack_version": "api",
                "schema": 2,
                "deployment": {"kind": "ho_shared", "tenants": [tenant]},
                "workflows": [],
            },
        )
    return repo


__all__ = ["CATALOG", "LISTING", "META", "SOURCES", "load"]
