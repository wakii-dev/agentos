"""Shared, read-only access to the repo for agentos-workflow-design (stdlib only).

One place that reads the shipped packs (worker workflows, library skills, pack tables,
MCP server declarations) and checks a brief against ``brief.schema.json``. Nothing here
writes, calls the network or imports the AgentOS runtime.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCHEMA_PATH = SKILL_DIR / "brief.schema.json"
PACKS_REL = Path("services/runtime/workforce_seed/packs")
TABLE_REF = re.compile(r"\$\{table\.([A-Za-z_][A-Za-z0-9_]*)\}")
#: CI ids carry the tenant after a dot (``mcp_x.long_chau``); the pack file does not.
TENANT_SUFFIX = re.compile(r"\.[a-z_]+$")
_STOP = {
    "cua",
    "cho",
    "the",
    "and",
    "voi",
    "khi",
    "tren",
    "theo",
    "mot",
    "cac",
    "nhung",
    "duoc",
    "khong",
    "trong",
    "hoac",
    "neu",
    "thi",
    "la",
    "va",
    "de",
    "tu",
    "den",
}


class BriefError(ValueError):
    """The brief does not satisfy the schema; ``questions`` are asked to the user."""

    def __init__(self, problems: list[str], questions: list[str]):
        super().__init__("; ".join(problems))
        self.problems, self.questions = problems, questions


def tables_in(obj: object) -> set[str]:
    """Pack tables an object reads: ``${table.<name>}`` and input options
    (``x-agentos-options-from.table``)."""
    found = set(TABLE_REF.findall(json.dumps(obj, ensure_ascii=False)))
    stack = [obj]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            src = item.get("x-agentos-options-from")
            if isinstance(src, dict) and isinstance(src.get("table"), str):
                found.add(src["table"])
            stack += list(item.values())
        elif isinstance(item, list):
            stack += item
    return found


def strip_tenant(skill_id: str) -> str:
    return TENANT_SUFFIX.sub("", skill_id) if "." in skill_id else skill_id


def tokens(*texts: object) -> set[str]:
    """Casefolded, accent-free words of ≥ 3 letters (Vietnamese text compares without marks)."""
    out: set[str] = set()
    for text in texts:
        norm = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "d")
        norm = "".join(c for c in norm if unicodedata.category(c) != "Mn").casefold()
        out |= {w for w in re.split(r"[^a-z0-9]+", norm) if len(w) >= 3 and w not in _STOP}
    return out


@dataclass
class Repo:
    root: Path
    workflows: dict[str, dict] = field(default_factory=dict)  # wf_id → workflow
    wf_pack: dict[str, str] = field(default_factory=dict)  # wf_id → pack_id
    packs: dict[str, dict] = field(default_factory=dict)  # pack_id → worker pack
    skills: dict[str, dict] = field(default_factory=dict)  # skill_id → library skill
    tables: dict[str, dict] = field(default_factory=dict)  # name → table definition
    servers: dict[str, dict] = field(default_factory=dict)  # server_key → declaration
    #: False when the view comes from the API (``_api_repo``): tables are then checked by the
    #: server's dry run, never refused here on a guess
    tables_known: bool = True
    #: API view only: wf_id → why its source could not be read (``collect.json`` ``unread``)
    unread: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, root: Path) -> Repo:
        repo = cls(root=root)
        pack_dir = root / PACKS_REL
        if not pack_dir.is_dir():
            raise FileNotFoundError(f"{pack_dir} not found: --repo must be the AgentOS root")
        for path in sorted(pack_dir.glob("*.json")):
            pack = json.loads(path.read_text(encoding="utf-8"))
            if path.name.startswith("library-"):
                for skill in pack.get("skills") or []:
                    repo.skills.setdefault(skill["skill_id"], {**skill, "_pack": pack["pack_id"]})
                continue
            repo.packs[pack["pack_id"]] = pack
            for wf in pack.get("workflows") or []:
                repo.workflows[wf["id"]] = wf
                repo.wf_pack[wf["id"]] = pack["pack_id"]
            for table in pack.get("tables") or []:
                repo.tables.setdefault(table["name"], table)
            for server in pack.get("mcp_servers") or []:
                repo.servers.setdefault(server["server_key"], server)
        return repo

    def steps(self, wf_id: str) -> list[dict]:
        return ((self.workflows.get(wf_id) or {}).get("definition") or {}).get("steps") or []

    def step(self, ref: str) -> dict | None:
        """``wf_x.s01_y`` → that step of the shipped workflow."""
        wf_id, _, step_id = ref.rpartition(".")  # a workflow id may carry dots
        return next((s for s in self.steps(wf_id) if s.get("id") == step_id), None)

    def input(self, ref: str) -> dict | None:
        """``wf_x.monitor`` → that input of the shipped workflow."""
        wf_id, _, name = ref.rpartition(".")
        inputs = ((self.workflows.get(wf_id) or {}).get("definition") or {}).get("inputs") or []
        return next((i for i in inputs if i.get("name") == name), None)

    def features(self, wf_id: str) -> dict[str, set[str]]:
        """What a workflow is made of: skills, MCP servers, tables, words."""
        wf = self.workflows[wf_id]
        skill_ids = {s["skill_ref"]["skill_id"] for s in self.steps(wf_id) if s.get("skill_ref")}
        servers = {
            self.skills[s]["mcp_server"]
            for s in skill_ids
            if self.skills.get(s, {}).get("mcp_server")
        }
        return {
            "skills": skill_ids,
            "servers": servers,
            "tables": tables_in(wf),
            "words": tokens(wf.get("name"), wf.get("description")),
        }


#: brief fields a redesign (``base=keep``) takes from the shipped workflow when absent
KEEP_DERIVED = (
    "name",
    "domain",
    "tenants",
    "pack_id",
    "description",
    "data_purpose",
    "data_classes",
    "trigger",
    "inputs",
)


def complete_brief(repo: Repo, brief: dict) -> dict:
    """With ``base=keep`` and a shipped ``wf_id``: absent fields of ``KEEP_DERIVED`` filled
    from the shipped workflow and its pack, so the user is not asked what the repo knows.
    Anything else is returned unchanged (validation then asks)."""
    if not isinstance(brief, dict) or brief.get("base") != "keep":
        return brief
    wf = repo.workflows.get(str(brief.get("wf_id")))
    if wf is None:
        return brief
    pack = repo.packs[repo.wf_pack[wf["id"]]]
    deployment = pack.get("deployment") or {}
    scope = (deployment.get("workflow_tenants") or {}).get(wf["id"])
    shipped = {
        "name": wf.get("name"),
        "domain": wf.get("domain") or (wf.get("definition") or {}).get("domain"),
        "tenants": scope or deployment.get("tenants"),
        "pack_id": pack["pack_id"],
        "description": wf.get("description"),
        "data_purpose": wf.get("data_purpose"),
        "data_classes": wf.get("data_classes"),
        "trigger": {"kind": (wf.get("triggers") or [{"kind": "chat"}])[0]["kind"]},
        "inputs": [],
    }
    out = dict(brief)
    for key in KEEP_DERIVED:
        if key not in out and shipped.get(key) is not None:
            out[key] = shipped[key]
    return out


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _type_ok(value: object, spec: dict) -> bool:
    kind = spec.get("type")
    checks = {
        "string": lambda v: isinstance(v, str),
        "array": lambda v: isinstance(v, list),
        "object": lambda v: isinstance(v, dict),
        "boolean": lambda v: isinstance(v, bool),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    }
    return kind is None or checks[kind](value)


def _check(value: object, spec: dict, where: str, problems: list[str]) -> None:
    """The subset of JSON Schema the brief schema uses (type, enum, pattern, minLength,
    minItems, required, additionalProperties false, items, properties)."""
    if not _type_ok(value, spec):
        problems.append(f"{where}: expected {spec['type']}")
        return
    if "enum" in spec and value not in spec["enum"]:
        problems.append(f"{where}: {value!r} not in {spec['enum']}")
    if isinstance(value, str):
        if len(value) < spec.get("minLength", 0):
            problems.append(f"{where}: empty")
        if "pattern" in spec and not re.search(spec["pattern"], value):
            problems.append(f"{where}: {value!r} does not match {spec['pattern']}")
    if isinstance(value, list):
        if len(value) < spec.get("minItems", 0):
            problems.append(f"{where}: needs at least {spec['minItems']} item(s)")
        for i, item in enumerate(value):
            _check(item, spec.get("items") or {}, f"{where}[{i}]", problems)
    if isinstance(value, dict):
        props = spec.get("properties") or {}
        for key in spec.get("required") or []:
            if key not in value:
                problems.append(f"{where}.{key}: missing")
        if spec.get("additionalProperties") is False:
            problems += [f"{where}.{k}: unknown field" for k in value if k not in props]
        for key, item in value.items():
            if key in props:
                _check(item, props[key], f"{where}.{key}", problems)


def validate_brief(brief: object, *, partial: bool = False) -> dict:
    """The brief, or ``BriefError`` with every problem and the questions for missing fields.

    ``partial``: a brief still being written (similar.py may rank models from it): fields
    that are present are checked, absent required fields are not a problem."""
    schema, problems = load_schema(), []
    if not isinstance(brief, dict):
        raise BriefError(["brief: expected a JSON object"], [])
    _check(brief, schema, "$", problems)
    missing = [k for k in schema["required"] if k not in brief]
    questions = [schema["properties"][k]["x-question"] for k in missing]
    if partial:
        problems = [p for p in problems if not any(p == f"$.{k}: missing" for k in missing)]
    keep = brief.get("base") == "keep"
    if not keep and "steps" in brief and not brief.get("steps"):
        problems.append("$.steps: needs at least 1 item (or base=keep to edit a shipped workflow)")
    if not keep:
        problems += [f"$.{k}: only with base=keep" for k in ("remove",) if k in brief]
    for i, item in enumerate(brief.get("inputs") or []):
        if isinstance(item, dict) and not item.get("copy_from") and not keep:
            problems += [
                f"$.inputs[{i}].{k}: missing (or give copy_from)"
                for k in ("label", "type", "required")
                if k not in item
            ]
    ids = [s.get("id") for s in brief.get("steps") or [] if isinstance(s, dict)]
    if len(ids) != len(set(ids)):
        problems.append("$.steps: duplicate step id")
    for i, step in enumerate(brief.get("steps") or []):
        if not isinstance(step, dict):
            continue
        kind, where = step.get("kind"), f"$.steps[{i}]"
        if kind == "skill" and not (step.get("skill_id") or step.get("copy_from")):
            problems.append(f"{where}: kind=skill needs skill_id or copy_from")
        if step.get("skill_id") and step.get("copy_from"):
            problems.append(f"{where}: give skill_id or copy_from, not both")
        if kind == "need" and "need" not in step:
            problems.append(f"{where}: kind=need needs need{{kind, owner, text}}")
        if kind != "skill" and (step.get("copy_from") or step.get("skill_id")):
            problems.append(f"{where}: kind={kind} takes no skill_id or copy_from")
        if kind == "approval" and not step.get("approver_role"):
            problems.append(f"{where}: kind=approval needs approver_role")
        if "after" in step and not keep:
            problems.append(f"{where}.after: only with base=keep")
        if not keep:  # with base=keep a step may also wait on a kept step: draft_pack checks
            problems += [
                f"{where}.depends_on: unknown step {d!r}"
                for d in step.get("depends_on") or []
                if d not in ids
            ]
    cases = [c for c in brief.get("rule_cases") or [] if isinstance(c, dict)]
    if len({c.get("id") for c in cases}) != len(cases):
        problems.append("$.rule_cases: duplicate id")
    problems += [  # an empty side checks nothing, so it would always pass
        f"$.rule_cases[{i}].{k}: empty"
        for i, c in enumerate(cases)
        for k in ("when", "then")
        if c.get(k) == {}
    ]
    if problems or (missing and not partial):
        raise BriefError(problems or [f"$.{k}: missing" for k in missing], questions)
    return brief


def load_view(repo_root: Path | None, api_work: Path | None) -> Repo:
    """The one place a script picks its data: the work folder ``collect.py`` filled from the
    API (``--api``; works from any folder), else an AgentOS repo checkout (``--repo``)."""
    if api_work is not None:
        from _api_repo import load

        return load(api_work)
    return Repo.load((repo_root or Path(".")).resolve())
