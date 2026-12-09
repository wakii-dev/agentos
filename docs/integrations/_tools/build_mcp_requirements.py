#!/usr/bin/env python3
"""Build the MCP requirements that B sends to the internal system teams.

ADR-0095 (B, 2026-10-26): at FRT every MCP call to an internal system goes through aegis
(the platform team's AI gateway). The ask to each system owner is therefore "register the
system on aegis (kong-routes MR or MCP server on Nacos), then give AgentOS the aegis URL
for ci / uat / prod"; the tool tables are the tools AgentOS needs exposed there. The sheet
"Môi trường" keeps its importer contract: ``base_url`` = the aegis URL of that system.

    .venv/bin/python docs/integrations/_tools/build_mcp_requirements.py [--out-dir DIR]

Outputs (default ``docs/integrations/``): ``mcp-requirements.xlsx`` (the fillable workbook)
and ``mcp-requirements.html`` (same content, for reading). The teams fill the grey cells;
``scripts/import_mcp_endpoints.py`` reads the sheet "Môi trường" back (sheet contract
``mcp_endpoint_sheet.py``, shared with the importer).

Every fact is DERIVED, nothing is typed per system here:
  * systems + tools + levels: ``docs/specs/_tools/dwf_catalog.py`` (SERVERS, PROVIDERS, EXTERNAL,
    PLANNED — a planned internal server is asked of its team with the reason in the notes;
    ZONE — an ``external`` server is listed in its own section "Hệ thống ngoài (qua MCP
    gateway ngoài)", never as an ask to an internal team);
  * which tools are needed: the library definitions ``packs/library-*.json`` (+ the
    ``allow_tools`` of shipped worker packs); which workflows use them: worker packs + drafts;
  * input/output schema, read/write, idempotency, tenant scope: the tool contracts
    ``tools/mcp_mock/fixtures/<server>.json``;
  * wording, open questions, deferral reasons: ``mcp_requirements_content.json`` (data).

Deterministic: same inputs ⇒ byte-identical files (sorted rows, fixed zip timestamps).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CATALOG_DIR = ROOT / "docs" / "specs" / "_tools"
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
CONTRACT_DIR = ROOT / "tools" / "mcp_mock" / "fixtures"
CONTENT = HERE / "mcp_requirements_content.json"
OUT_DIR = ROOT / "docs" / "integrations"
XLSX_NAME, HTML_NAME = "mcp-requirements.xlsx", "mcp-requirements.html"

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:  # builder run from anywhere in the repo
    sys.path.insert(0, str(_ROOT))

from services.runtime.workforce_seed.skill_library import spec_targets  # noqa: E402


for p in (CATALOG_DIR, HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import dwf_catalog as cat  # noqa: E402
import mcp_endpoint_sheet as sheet  # noqa: E402

LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")
#: Priority of a system by how many workflows depend on it (documented thresholds).
PRIORITY_BANDS = ((10, "Cao"), (3, "Trung bình"), (1, "Thấp"))
PRIORITY_NONE = "Chuẩn bị sẵn (chưa có workflow)"
#: Data-class cues, matched (case-insensitive) on the catalog level/inputs/outputs of the
#: tools a system serves and on the ``data_classes`` of the workflows using them.
DATA_CLASS_CUES = (
    ("Cá nhân", ("pii", "personal", "phone", "employee_id", "customer")),
    ("Sức khoẻ", ("health", "vaccin", "dose", "tiêm")),
    ("Tài chính", ("amount", "payment", "payroll", "lương", "fund", "voucher", "refund",
                   "points", "accounting")),
)
DRY_RUN_CUE = "chạy thử"
#: Display names of the tenant codes used in the catalog's tenant hint.
TENANT_LABELS = (("cả hai", "FPT Shop + Long Châu"), ("long_chau", "Long Châu"),
                 ("fptshop", "FPT Shop"))


@dataclass
class Tool:
    server: str
    name: str
    effect: str                     #: read | write
    level: str
    idempotency: str
    inputs: list[dict]              #: [{name, type, required, meaning, scope, bind}]
    outputs: list[dict]             #: [{name, type}]
    outputs_detail: str
    dry_run: bool
    workflows: list[str]
    via_alias: str = ""
    example: dict = field(default_factory=dict)
    planned: str = ""               #: catalog PLANNED reason (the system's MCP is still to be built)
    #: tools whose output names this one as the download tool (the platform calls it itself)
    implicit_of: list[str] = field(default_factory=list)

    @property
    def tenant_scope(self) -> list[str]:
        return [i["name"] for i in self.inputs if i["scope"]]


@dataclass
class System:
    key: str
    name: str
    tenant: str
    auth: str
    data_classes: str
    tools: list[Tool]
    workflows: list[str]
    workers: list[str]
    priority: str


@dataclass
class Model:
    content: dict
    systems: list[System]
    deferred: list[dict]            #: [{server, tool, effect, level, reason}]
    questions: list[dict]
    env_rows: list[dict]
    #: S3i-gen: catalog ZONE "external" servers — official third-party APIs reached through
    #: the SEPARATE external MCP gateway (spec mcp-external-gateway); never an ask to an
    #: internal team. [Tool]
    external: list = field(default_factory=list)


# ── inputs ───────────────────────────────────────────────────────────────────────────
def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _contracts() -> dict[tuple[str, str], dict]:
    out = {}
    for path in sorted(CONTRACT_DIR.glob("*.json")):
        doc = _load(path)
        for tool in doc.get("tools", []):
            out[(doc["server_key"], tool["name"])] = tool
    return out


def _library() -> dict[tuple[str, str], list[dict]]:
    """(server, tool) → every library skill version calling it."""
    lib: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for path in sorted(PACK_DIR.glob("library-*.json")):
        for skill in _load(path).get("skills", []):
            # literal skill: its server × tools; bound skill (``${server}``/``${tool}`` +
            # allowed_targets, spec ams-log-trace-multi-chain AD-4): every listed pair
            pairs = ([(skill["mcp_server"], tool) for tool in skill.get("tools") or []]
                     if skill.get("mcp_server") else spec_targets(skill.get("spec") or {}))
            for key in pairs:
                lib[key].append(skill)
    return lib


def _workflow_use(lib: dict) -> dict[tuple[str, str], set[str]]:
    """(server, tool) → workflow ids, from finished worker packs ∪ drafts (one pack id)."""
    # literal skill: one key, as before (the last of its tools); a bound skill (no
    # mcp_server, allowed_targets — ams-log-trace-multi-chain AD-4): every listed pair
    skill_tool: dict[str, set[tuple[str, str]]] = {}
    for key, skills in lib.items():
        for s in skills:
            if s.get("mcp_server"):
                skill_tool[s["skill_id"]] = {key}
            else:
                skill_tool.setdefault(s["skill_id"], set()).add(key)
    use: dict[tuple[str, str], set[str]] = defaultdict(set)
    paths = sorted(PACK_DIR.glob("*.json")) + sorted((PACK_DIR / "drafts").glob("*.json"))
    for path in paths:
        if path.name.startswith("library-"):
            continue
        pack = _load(path)
        flows = pack.get("workflows") or ([pack["workflow"]] if pack.get("workflow") else [])
        covered: set[tuple[str, str]] = set()
        for wf in flows:
            for step in (wf.get("definition") or {}).get("steps", []):
                for key in skill_tool.get((step.get("skill_ref") or {}).get("skill_id"), ()):
                    use[key].add(wf["id"])
                    covered.add(key)
        for srv in pack.get("mcp_servers", []):     # inline pack skills (no library ref)
            if srv.get("transport"):  # dialled direct (aegis, mcp-aegis-inside): no gateway ask
                continue
            for tool in srv.get("allow_tools", []):
                key = (srv["server_key"], tool)
                if key not in covered:
                    use[key].update(wf["id"] for wf in flows)
    return use


def _worker_of_workflow() -> dict[str, str]:
    out: dict[str, str] = {}
    shipped: dict[str, str] = {}  # pack_id → the worker's name in the finished pack
    for path in sorted(PACK_DIR.glob("*.json")) + sorted((PACK_DIR / "drafts").glob("*.json")):
        pack = _load(path)
        if path.name.startswith("library-") or not pack.get("worker"):
            continue
        name = pack["worker"].get("display_name") or pack["pack_id"]
        # a draft-only workflow (held by the overlay, deploy:false) keeps the name the
        # finished pack gives its worker, not the draft's stale one
        name = shipped.setdefault(pack["pack_id"], name)
        for wf in pack.get("workflows") or ([pack["workflow"]] if pack.get("workflow") else []):
            out.setdefault(wf["id"], name)
    return out


def _workflow_classes() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in sorted(PACK_DIR.glob("*.json")) + sorted((PACK_DIR / "drafts").glob("*.json")):
        pack = _load(path)
        for wf in pack.get("workflows") or ([pack["workflow"]] if pack.get("workflow") else []):
            out.setdefault(wf["id"], []).extend(wf.get("data_classes") or [])
    return out


def aliases() -> dict[str, list[str]]:
    """Only catalog servers that actually dispatch can share an alias."""
    return {"rsa-by-project": ["rsa-ecom", "rsa-ict", "rsa-pharmacy", "rsa-vaccine"]}


# ── derivation ───────────────────────────────────────────────────────────────────────
def _level(*levels: str) -> str:
    found = [lv[:2] for lv in levels if lv and lv[:2] in LEVELS]
    return max(found, key=LEVELS.index) if found else "?"


def _type(prop: dict) -> str:
    if "enum" in prop:
        return "enum(" + " | ".join(str(v) for v in prop["enum"]) + ")"
    base = prop.get("type", "any")
    if isinstance(base, list):
        base = " | ".join(str(b) for b in base)
    return f"{base}({prop['format']})" if prop.get("format") else base


def _sample(name: str, prop: dict):
    if "enum" in prop:
        return prop["enum"][0]
    kind, fmt = prop.get("type"), prop.get("format")
    if kind == "integer":
        return prop.get("minimum", 1)
    if kind == "array":
        return []
    if kind == "object":
        return {}
    if fmt == "date":
        return "2026-01-15"
    if fmt == "date-time":
        return "2026-01-15T08:00:00+07:00"
    if fmt == "email":
        return "user@mock.example"
    return f"SAMPLE-{name.upper()}"


def _inputs(contract: dict, skills: list[dict]) -> list[dict]:
    meaning: dict[str, str] = {}
    for skill in skills:
        for item in skill.get("parameters", []) + skill.get("spec", {}).get("inputs", []):
            if item.get("description"):
                meaning.setdefault(item["name"], item["description"])
    schema = contract.get("input_schema") or {}
    required = set(schema.get("required") or [])
    return [{"name": name, "type": _type(prop), "required": name in required,
             "meaning": meaning.get(name) or prop.get("description", ""),
             "scope": bool(prop.get("x-agentos-tenant-scope")),
             "bind": prop.get("x-agentos-bind", "")}
            for name, prop in sorted((schema.get("properties") or {}).items())]


def _outputs(contract: dict) -> list[dict]:
    props = (contract.get("output_schema") or {}).get("properties") or {}
    return [{"name": n, "type": _type(p)} for n, p in sorted(props.items())]


def _example(contract: dict, inputs: list[dict]) -> dict:
    props = (contract.get("input_schema") or {}).get("properties") or {}
    args = {i["name"]: _sample(i["name"], props[i["name"]])
            for i in inputs if i["required"] or i["scope"]}
    return {"name": contract["name"], "arguments": args}


def _auth(token: str) -> str:
    low = token.lower()
    modes = []
    if any(c in low for c in ("user", "pat", "skill_owner")):
        modes.append("PAT cá nhân của người sở hữu kỹ năng")
    if "client_credentials" in low:
        modes.append("service token chỉ đọc (job theo lịch / sau duyệt)")
    return " + ".join(modes) or token


def download_tools(schema) -> set[str]:
    """Download tools an output schema names (``x-agentos-download-tool``): the platform calls
    them by itself when the tool returns a file ref, so no definition lists them."""
    found: set[str] = set()
    if isinstance(schema, dict):
        if schema.get("x-agentos-download-tool"):
            found.add(schema["x-agentos-download-tool"])
        for v in schema.values():
            found |= download_tools(v)
    elif isinstance(schema, list):
        for v in schema:
            found |= download_tools(v)
    return found


def _data_classes(tools: list[Tool], catalog_tools: dict, wf_classes: dict) -> str:
    text = " ".join(" ".join(str(x) for x in catalog_tools.get((t.server, t.name), ())[2:])
                    for t in tools)
    text += " " + " ".join(c for t in tools for wf in t.workflows for c in wf_classes.get(wf, []))
    low = text.lower()
    found = [label for label, cues in DATA_CLASS_CUES if any(c in low for c in cues)]
    return ", ".join(found) or "Nội bộ"


def _tenant(hint: str) -> str:
    for code, label in TENANT_LABELS:
        hint = hint.replace(code, label)
    return hint


def _priority(n_workflows: int) -> str:
    return next((label for floor, label in PRIORITY_BANDS if n_workflows >= floor),
                PRIORITY_NONE)


def build_model() -> Model:
    content = _load(CONTENT)
    reasons = content["deferred_reasons"]
    contracts, lib = _contracts(), _library()
    use, owner, wf_classes = _workflow_use(lib), _worker_of_workflow(), _workflow_classes()
    alias = aliases()
    catalog_tools = {(s[0], t[0]): t for s in cat.SERVERS for t in s[4]}
    pack_tools = {k for k in use if k not in lib}
    needed = set(lib) | pack_tools
    unknown = sorted(k for k in needed if k not in catalog_tools or k not in contracts)
    if unknown:
        sys.exit(f"tools without a catalog entry or a contract fixture: {unknown[:8]}")

    # alias rows expand to every target system (each must serve the same contract)
    rows: dict[tuple[str, str], tuple[set[str], str]] = {}
    for key in sorted(needed):
        targets = alias.get(key[0])
        for srv in targets or [key[0]]:
            wfs, via = rows.get((srv, key[1]), (set(), ""))
            rows[(srv, key[1])] = (wfs | use.get(key, set()), via or (key[0] if targets else ""))
    direct_rows = set(rows)
    # A download-only tool still inherits the workflows that need its output
    # ref. A direct caller takes precedence over the implicit-only marker.
    implicit: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (srv, name), (wfs, via) in sorted(rows.items()):
        contract = contracts.get((srv, name)) or contracts[(via, name)]
        for dl in sorted(download_tools(contract.get("output_schema") or {})):
            if (srv, dl) in catalog_tools and (srv, dl) in contracts:
                if (srv, dl) not in direct_rows:
                    implicit[(srv, dl)].add(name)
                more = rows.get((srv, dl), (set(), ""))
                rows[(srv, dl)] = (more[0] | wfs, more[1])

    deferred, tools_by_srv, external = [], defaultdict(list), []
    for key, tup in sorted(catalog_tools.items()):
        srv, name = key
        if srv in alias:
            continue
        effect, level = tup[1], tup[2]
        reason = (reasons["agentos_provided"] if srv in cat.PROVIDERS else
                  reasons["human_only"] if level.startswith("L4") else
                  None if key in rows else reasons["unused"])
        if reason:
            deferred.append({"server": srv, "tool": name, "effect": effect,
                             "level": level.split(" ")[0], "reason": reason})
            continue
        contract = contracts.get(key) or contracts[(rows[key][1], name)]
        skills = lib.get(key, []) + lib.get((rows[key][1], name), [])
        inputs = _inputs(contract, skills)
        target = external if getattr(cat, "ZONE", {}).get(srv) == "external" else tools_by_srv[srv]
        target.append(Tool(
            server=srv, name=name, effect=contract.get("effects", effect),
            level=_level(level, contract.get("delegation_level", ""),
                         *(s.get("delegation_level", "") for s in skills)),
            idempotency=contract.get("idempotency", "none"), inputs=inputs,
            outputs=_outputs(contract), outputs_detail=tup[4],
            dry_run=DRY_RUN_CUE in tup[3], workflows=sorted(rows[key][0]),
            via_alias=rows[key][1], example=_example(contract, inputs),
            planned=str(getattr(cat, "PLANNED", {}).get(srv) or ""),
            implicit_of=sorted(implicit.get(key, ()))))
    for key, (label, rw, note) in sorted(cat.EXTERNAL.items()):
        deferred.append({"server": key, "tool": f"{label} — {note}", "effect": rw,
                         "level": "—", "reason": reasons["external"]})

    systems = []
    for srv, tools in tools_by_srv.items():
        _key, name, tenant, token, _t = cat.SERVER_INDEX[srv]
        wfs = sorted({w for t in tools for w in t.workflows})
        confirmed = {w for t in tools for w in use.get((srv, t.name), ())}
        possible = {w for t in tools if t.via_alias for w in use.get((t.via_alias, t.name), ())}
        # Shared RSA routes depend on the ticket at runtime. Attribute known
        # direct use to its server and keep the unresolved routes visible.
        priority = _priority(len(confirmed if possible else wfs))
        if possible - confirmed:
            priority = (f"{priority} · còn tuyến RSA chưa xác định" if confirmed
                        else "Chờ xác định tuyến RSA")
        systems.append(System(
            key=srv, name=name, tenant=_tenant(tenant), auth=_auth(token),
            data_classes=_data_classes([t for t in tools if not t.implicit_of],
                                       catalog_tools, wf_classes), tools=tools,
            workflows=wfs, workers=sorted({owner[w] for w in wfs if w in owner}),
            priority=priority))
    systems.sort(key=lambda s: (-len(s.workflows), s.key))
    keys = {s.key for s in systems}
    questions = [q for q in content["questions"] if q["server"] == "*" or q["server"] in keys]
    env_rows = [{"server_key": s.key, "environment": env}
                for s in systems for env in sheet.ENVIRONMENTS]
    return Model(content=content, systems=systems, deferred=deferred, questions=questions,
                 env_rows=env_rows, external=external)


def totals(model: Model) -> dict:
    tools = [t for s in model.systems for t in s.tools]
    return {"systems": len(model.systems), "tools": len(tools),
            "reads": sum(t.effect == "read" for t in tools),
            "writes": sum(t.effect == "write" for t in tools),
            "deferred": len(model.deferred), "external": len(model.external),
            "workflows": len({w for t in tools for w in t.workflows})}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)
    from _mcp_req_html import write_html
    from _mcp_req_xlsx import write_xlsx

    model = build_model()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_xlsx(model, totals(model), args.out_dir / XLSX_NAME)
    write_html(model, totals(model), args.out_dir / HTML_NAME)
    print(json.dumps(totals(model), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
