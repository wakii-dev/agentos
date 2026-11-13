"""Big-bang v2 → v3: turn a v2 workflow row into a v3 worker pack (spec v3-v2-parity).

Generic by construction (rules §3.2): nothing here knows a use case. The routing of a
workflow to its digital worker is DATA (``workforce_seed/v2_mapping.json``); the output
is the same pack shape ``loader.seed_worker_pack`` already installs (Golden 2), so the
canonical seed path is reused instead of a second writer.

What changes per step (ADR-0058: persona lives on the worker, a skill has no person name):

* ``config.agent_spec`` → ``config.skill_spec`` with ``agent_id``→``skill_id`` and
  ``archetype``→``skill_type`` (contracts/naming-map.json);
* the per-node persona ("An Bảo") is dropped — the step/skill is titled by WHAT it does,
  taken from its own mission, never invented;
* the canvas node label follows the same title.

Fail-loud (§0): an activity v3 does not register, or a workflow no rule routes, is
reported with the reason — never guessed into a pack.
"""
from __future__ import annotations

import ast
import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAPPING_PATH = Path(__file__).resolve().parent.parent / "v2_mapping.json"

#: v2 per-node persona titles: "An Bảo", "An Đối Soát", "Người duyệt"…
_PERSONA = re.compile(r"^(An|Người)\s+\S", re.UNICODE)
_TITLE_MAX = 60


@dataclass
class Outcome:
    """What happened to one v2 workflow."""

    workflow_id: str
    name: str
    status: str                      # "pack" | "skipped" | "rejected"
    reason: str = ""
    worker_id: str = ""
    pack: dict[str, Any] | None = None
    problems: list[str] = field(default_factory=list)


def load_mapping(path: Path = MAPPING_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _matches(rule: dict, *, tenant: str, domain: str, name: str, status: str) -> bool:
    if "tenant" in rule and rule["tenant"] != tenant:
        return False
    if "domain_in" in rule and domain not in rule["domain_in"]:
        return False
    if "status_in" in rule and status not in rule["status_in"]:
        return False
    if "name_regex" in rule and not re.search(rule["name_regex"], name or ""):
        return False
    return True


def skip_reason(mapping: dict, *, tenant: str, domain: str, name: str, status: str) -> str | None:
    for rule in mapping.get("skip", []):
        if _matches(rule, tenant=tenant, domain=domain, name=name, status=status):
            return rule["why"]
    if not (name or "").strip():
        return "workflow không có tên"
    return None


def route_worker(mapping: dict, *, tenant: str, domain: str, name: str) -> dict | None:
    for rule in mapping.get("workers", []):
        if _matches(rule, tenant=tenant, domain=domain, name=name, status="active"):
            return rule
    return None


def business_title(step: dict, spec: dict | None) -> str:
    """The step's title by what it does — from its own mission/description, else its id."""
    title = str(step.get("title") or "").strip()
    if title and not _PERSONA.match(title) and title != (spec or {}).get("name"):
        return title[:_TITLE_MAX]
    for text in ((spec or {}).get("mission"), step.get("description")):
        sentence = re.split(r"(?<=[.!?])\s", str(text or "").strip())[0].strip().rstrip(".")
        if sentence:
            return sentence[:_TITLE_MAX]
    return re.sub(r"[_\-]+", " ", str(step.get("id") or "bước")).strip().capitalize()[:_TITLE_MAX]


def _apply_enums(spec: dict, enums: dict) -> None:
    """``"inputs[].source": {"agent": "skill"}`` ⇒ rename that value in every element."""
    for path, table in enums.items():
        if path.startswith("_") or "[]." not in path:
            continue
        array, key = path.split("[].", 1)
        for item in spec.get(array) or []:
            if isinstance(item, dict) and item.get(key) in table:
                item[key] = table[item[key]]


class _DictGet(ast.NodeTransformer):
    """`{...}.get(x, d)` → `map_value(x, {...}, d)`: the v3 derive vocabulary forbids
    attribute calls (strict_vocabulary) but v2 saved specs before that gate existed."""

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "get" and isinstance(f.value, ast.Dict) and 1 <= len(node.args) <= 2:
            args = [node.args[0], f.value, *(node.args[1:] or [ast.Constant(None)])]
            return ast.Call(func=ast.Name("map_value", ast.Load()), args=args, keywords=[])
        return node


def rewrite_expr(text: str) -> str:
    if ".get(" not in text:
        return text
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return text  # leave it; the v3 validator reports it
    return ast.unparse(ast.fix_missing_locations(_DictGet().visit(tree)))


def _rewrite_exprs(node: Any) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "expr" and isinstance(value, str):
                node[key] = rewrite_expr(value)
            else:
                _rewrite_exprs(value)
    elif isinstance(node, list):
        for item in node:
            _rewrite_exprs(item)


def convert_skill_spec(spec: dict, title: str, enums: dict | None = None) -> dict:
    out = copy.deepcopy(spec)
    _apply_enums(out, enums or {})
    _rewrite_exprs(out.get("operations"))
    out["skill_id"] = out.pop("agent_id", None) or out.get("skill_id")
    if "archetype" in out:
        out["skill_type"] = out.pop("archetype")
    out["name"] = title
    return out


def convert_definition(definition: dict, *, workflow_id: str, known_activities: set[str],
                       enums: dict | None = None) -> tuple[dict, list[str]]:
    """v2 definition → v3 definition. Returns (definition, problems)."""
    d = copy.deepcopy(definition)
    d["workflow_id"] = workflow_id
    problems: list[str] = []
    titles: dict[str, str] = {}
    for step in d.get("steps") or []:
        config = step.get("config") or {}
        spec = config.pop("agent_spec", None)
        title = business_title(step, spec)
        if spec is not None:
            config["skill_spec"] = convert_skill_spec(spec, title, enums)
            step["config"] = config
        activity = step.get("activity")
        if activity and activity not in known_activities:
            problems.append(f"step {step.get('id')!r}: activity {activity!r} không có trên v3")
        step["title"] = title
        titles[str(step.get("id"))] = title
    for node in d.get("nodes") or []:
        title = titles.get(str(node.get("id")))
        if title and isinstance(node.get("data"), dict):
            node["data"]["label"] = node["data"]["title"] = title
    return d, problems


def _pack_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def build_pack(row: dict, worker: dict, definition: dict) -> dict:
    """One pack = the owning worker + one workflow (loader installs one workflow per pack;
    the worker upsert is idempotent, so N packs with the same worker = one worker)."""
    wid = str(row["id"])
    return {
        "pack_id": _pack_id(f"v2-{row['tenant_id']}-{wid}"),
        "pack_version": "1.0.0",
        "tenant_id": row["tenant_id"],
        "_comment": f"Sinh tự động từ v2 workflow {wid} (big-bang v3-v2-parity). Không sửa tay — sửa v2_mapping.json rồi sinh lại.",
        "worker": {
            "worker_id": worker["worker_id"], "display_name": worker["display_name"],
            "description": worker["description"], "owner_role": worker["owner_role"],
            "visibility": "tenant", "workplace": "cluster", "delegation_level": 2,
            "status": "active", "risk_level": "normal", "version": "1.0.0",
        },
        "workflow": {
            "id": wid, "name": row["name"], "description": row.get("description") or "",
            "domain": row.get("domain") or "", "version": "1.0.0", "visibility": "tenant",
            "status": "published", "owner_role": worker["owner_role"], "definition": definition,
        },
    }


def convert_row(row: dict, mapping: dict, known_activities: set[str]) -> Outcome:
    tenant, domain = str(row.get("tenant_id") or ""), str(row.get("domain") or "")
    name, status = str(row.get("name") or ""), str(row.get("status") or "")
    out = Outcome(workflow_id=str(row["id"]), name=name, status="skipped")
    why = skip_reason(mapping, tenant=tenant, domain=domain, name=name, status=status)
    if why:
        out.reason = why
        return out
    worker = route_worker(mapping, tenant=tenant, domain=domain, name=name)
    if worker is None:
        out.status, out.reason = "rejected", f"không luật nào gán nhân viên số cho ({tenant}, {domain})"
        return out
    definition, problems = convert_definition(row.get("definition_json") or {},
                                              workflow_id=out.workflow_id, known_activities=known_activities,
                                              enums=mapping.get("skill_spec_enum_values"))
    out.worker_id = worker["worker_id"]
    if problems:
        out.status, out.reason, out.problems = "rejected", "dùng activity không tồn tại trên v3", problems
        return out
    out.status, out.pack = "pack", build_pack(row, worker, definition)
    return out


def dedupe(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Same (tenant, name) twice ⇒ keep the most recently updated, report the rest."""
    best: dict[tuple, dict] = {}
    for row in rows:
        key = (row.get("tenant_id"), (row.get("name") or "").strip().lower())
        if key not in best or str(row.get("updated_at") or "") > str(best[key].get("updated_at") or ""):
            best[key] = row
    keep_ids = {id(r) for r in best.values()}
    return [r for r in rows if id(r) in keep_ids], [r for r in rows if id(r) not in keep_ids]



# ── One decision for every consumer (scripts/v2_import.py AND the v2→v3 ETL, TD-1206) ──

def validate_definition(definition: dict) -> list[str]:
    """Every converted skill spec through the v3 validator (fail-loud, never guessed)."""
    from services.runtime.specs.validator import validate_skill_spec

    errors: list[str] = []
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("skill_spec")
        if spec is None:
            continue
        result = validate_skill_spec(spec)
        errors += [f"step {step.get('id')!r}: {e.path} {e.message}" for e in result.errors]
    return errors


def known_activities() -> set[str]:
    """The activities v3 registers — the ONLY set a converted step may name."""
    from services.runtime.activities import REGISTRY

    return set(REGISTRY)


def classify_workflows(rows: list[dict], *, mapping: dict | None = None,
                       activities: set[str] | None = None) -> list[Outcome]:
    """Every v2 workflow row → ONE outcome: ``pack`` (converts cleanly and passes the v3
    validator), ``skipped`` (archived / duplicate name / skip rule) or ``rejected``.

    The single place that decides which v2 workflow becomes a v3 workflow: the pack
    script installs the ``pack`` outcomes, the ETL migrates exactly those rows with
    ``outcome.pack["workflow"]["definition"]`` as their definition. No second path.
    """
    mapping = mapping if mapping is not None else load_mapping()
    activities = activities if activities is not None else known_activities()
    rows = [dict(r) for r in rows]
    for row in rows:
        if isinstance(row.get("definition_json"), str):
            row["definition_json"] = json.loads(row["definition_json"])
    active = [r for r in rows if r.get("status") != "archived"]
    kept, dupes = dedupe(active)
    outcomes = [convert_row(r, mapping, activities) for r in kept]
    outcomes += [Outcome(str(r["id"]), r.get("name") or "", "skipped",
                         "bản trùng tên (giữ bản cập nhật mới nhất)") for r in dupes]
    outcomes += [Outcome(str(r["id"]), r.get("name") or "", "skipped", "đã lưu trữ trên v2")
                 for r in rows if r.get("status") == "archived"]
    for o in outcomes:
        if o.status == "pack":
            o.problems = validate_definition(o.pack["workflow"]["definition"])
            if o.problems:
                o.status, o.reason = "rejected", "skill spec không qua validator v3"
    return outcomes


def convert_version(definition: dict, *, workflow_id: str, mapping: dict | None = None,
                    activities: set[str] | None = None) -> tuple[dict, list[str]]:
    """A published v2 version's definition through the SAME conversion + validator."""
    mapping = mapping if mapping is not None else load_mapping()
    activities = activities if activities is not None else known_activities()
    if isinstance(definition, str):
        definition = json.loads(definition)
    converted, problems = convert_definition(
        definition or {}, workflow_id=workflow_id, known_activities=activities,
        enums=mapping.get("skill_spec_enum_values"))
    return converted, problems + validate_definition(converted)


def next_patch(labels) -> str:
    """The version label after every label in ``labels`` (``x.y.z`` → ``x.y.z+1``).

    Published versions are immutable, so a v2 version whose label v3 already uses for
    ANOTHER definition is appended after them, never written over (TD-1206)."""
    parsed = []
    for label in labels:
        parts = [int(p) if p.isdigit() else 0 for p in str(label).split(".")]
        parsed.append(tuple((parts + [0, 0, 0])[:3]))
    top = max(parsed) if parsed else (0, 0, 0)
    return f"{top[0]}.{top[1]}.{top[2] + 1}"

__all__ = ["Outcome", "build_pack", "business_title", "classify_workflows",
           "convert_definition", "convert_row", "convert_skill_spec", "convert_version",
           "dedupe", "known_activities", "load_mapping", "next_patch", "route_worker",
           "skip_reason", "validate_definition"]
