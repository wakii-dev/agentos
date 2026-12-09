"""Document-level checks of ``scripts/pack_lint.py`` (factory T-3, spec Design §Bộ công cụ).

Every check is a pure function ``(pack, ctx) -> list[Finding]``; none touches a DB.
Structural rules are the LOADER's (``workforce_seed.loader`` / ``pack_v2`` /
``skill_library``), called, never restated — lint adds only what the loader cannot
know offline (catalog, fixtures, library on disk, thresholds the spec gives lint).
"""
from __future__ import annotations

import copy
import re
from dataclasses import asdict, dataclass
from typing import Any, Iterator

from _pack_lint_duplicates import matches_filled_chain
from services.runtime.operations._conditions import condition_problem, match_problem
from services.runtime.skills.versioning import gate_signature
from services.runtime.tools.mcp_gate import MCP_ACTIVITY
from services.runtime.workforce_seed import loader, pack_v2
from services.runtime.workforce_seed.skill_library import LibraryError, apply_params

#: Markers the pack generator leaves for the author (spec check 8).
TODO_MARKERS = ("TODO_AUTHOR", "TODO_NEW_SKILL")

#: Keys that could only exist to carry a credential. A pack declares ``server_key`` +
#: ``credential: "required"``; the owner binds the secret after seed (R-13).
SECRET_KEYS = frozenset({
    "token", "access_token", "refresh_token", "api_key", "apikey", "secret",
    "client_secret", "password", "passwd", "pat", "private_key", "authorization",
    "credentials", "bearer",
})

#: Credential-shaped VALUES (subset of the commit scanner's strong patterns,
#: ``scripts/secret-scan.sh`` stays the commit gate).
SECRET_VALUE_RES = (
    re.compile(r"-----BEGIN ([A-Z ]*)PRIVATE KEY-----"),
    re.compile(r"(postgres(ql)?|mysql|mongodb(\+srv)?|redis)://[^:@/\s]+:[^@/\s]+@"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"\b(sk-ant-|sk-proj-|ghp_|glpat-|xox[baprs]-|AKIA)[A-Za-z0-9_-]{8,}"),
)


#: ``Finding.severity``: ``"block"`` fails the lint; ``"warning"`` is printed and does not
#: (ROOT: block only when certain, otherwise a visible note).
BLOCK, WARNING = "block", "warning"


@dataclass(frozen=True)
class Finding:
    check: str
    where: str
    message: str
    severity: str = BLOCK

    @property
    def blocks(self) -> bool:
        return self.severity != WARNING

    def as_dict(self) -> dict[str, str]:
        found = asdict(self)
        if self.blocks:  # the JSON of a blocking finding is unchanged
            del found["severity"]
        return found


def is_v2(pack: dict) -> bool:
    return pack.get("schema") == pack_v2.SCHEMA_V2


def walk(value: Any, path: str = "$") -> Iterator[tuple[str, Any, Any]]:
    """``(json path, key, value)`` for every node (key is ``None`` for list items)."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield f"{path}.{k}", k, v
            yield from walk(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield f"{path}[{i}]", None, v
            yield from walk(v, f"{path}[{i}]")


# ── document level ───────────────────────────────────────────────────────────


def check_schema(pack: dict, ctx) -> list[Finding]:
    """(1) JSON Schema ``worker-pack.schema.json``."""
    out = []
    for err in sorted(ctx.validator.iter_errors(pack), key=lambda e: list(e.absolute_path)):
        for leaf in _leaf_errors(err):
            where = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}"
                                  for p in leaf.absolute_path)
            out.append(Finding("schema", where, leaf.message[:300]))
    return out


def _leaf_errors(err) -> list:
    """A ``oneOf`` miss lists every branch's errors; report only the branch that came
    closest (fewest errors) — the shape the author meant — recursively."""
    if err.validator not in ("oneOf", "anyOf") or not err.context:
        return [err]
    branches: dict[int, list] = {}
    for sub in err.context:
        branches.setdefault(sub.relative_schema_path[0], []).append(sub)
    best = min(branches.values(), key=len)
    return [leaf for sub in best for leaf in _leaf_errors(sub)]


def check_loader(pack: dict, ctx) -> list[Finding]:
    """(2) the loader's own offline validation (``loader._validate_document``)."""
    try:
        loader._validate_document(copy.deepcopy(pack), "<lint>")
    except loader.PackValidationError as exc:
        return [Finding("loader", "$", str(exc))]
    return []


def check_tenants(pack: dict, ctx) -> list[Finding]:
    """Every tenant the pack installs into is a tenant of the registry."""
    try:
        tenants = pack_v2.deployment_tenants(pack, None)
    except pack_v2.PackShapeError as exc:
        return [Finding("tenants", "$.deployment", str(exc))]
    out = [Finding("tenants", "$.tenant_id/deployment", f"unknown tenant {t!r} (known: "
                   f"{sorted(ctx.tenants)})") for t in tenants if t not in ctx.tenants]
    tenant = pack.get("tenant_id")
    if tenant and pack_v2.is_shared(pack) and tenant not in tenants:
        out.append(Finding("tenants", "$.tenant_id",
                           f"tenant_id {tenant!r} is not one of deployment.tenants"))
    return out


def check_secrets(pack: dict, ctx) -> list[Finding]:
    """(7b) no secret in a pack; v2 declares ``server_key`` only (no ``base_url``) — except
    a ``transport: aegis`` server, dialled at its own URL (the deployment's aegis base
    overrides the pack's kind mock; schema ``dependentRequired``, spec
    mcp-aegis-jira-confluence R-1)."""
    out = []
    for path, key, value in walk(pack):
        if isinstance(key, str) and key.lower() in SECRET_KEYS and value not in (None, ""):
            out.append(Finding("secrets", path, f"key {key!r} can only hold a credential — "
                               "the owner binds it after seed (credential: \"required\")"))
        if isinstance(value, str) and any(r.search(value) for r in SECRET_VALUE_RES):
            out.append(Finding("secrets", path, "value looks like a credential"))
    if is_v2(pack):
        for i, server in enumerate(pack.get("mcp_servers") or []):
            if (isinstance(server, dict) and "base_url" in server
                    and server.get("transport") != "aegis"):
                out.append(Finding("secrets", f"$.mcp_servers[{i}].base_url",
                                   "a v2 pack names the server by server_key only; the "
                                   "endpoint is tenant config (mock → real swap)"))
    return out


def check_todo(pack: dict, ctx) -> list[Finding]:
    """(8) no generator marker left for the author."""
    return [Finding("todo", path, f"{marker} still present")
            for path, _key, value in walk(pack) if isinstance(value, str)
            for marker in TODO_MARKERS if marker in value]


def check_library_ids(pack: dict, ctx) -> list[Finding]:
    """A SHARED definition (library pack) never names a use case in its id (rules §3.2):
    it is reused by every workflow; use-case ids belong to worker packs (data)."""
    if pack_v2.pack_kind(pack) != pack_v2.KIND_LIBRARY:
        return []
    out = []
    for i, entry in enumerate(pack.get("skills") or []):
        skill_id = str((entry or {}).get("skill_id") or "")
        hits = sorted(u for u in ctx.use_cases if u and f"_{u}_" in f"_{skill_id}_")
        if hits:
            out.append(Finding("library_ids", f"$.skills[{i}].skill_id",
                               f"{skill_id!r} names template use case(s) {hits} — a shared "
                               "definition id says what it does, not who uses it"))
    return out


def check_human_only(pack: dict, ctx) -> list[Finding]:
    """(4, R-11) a pack never installs a person-only server/tool."""
    out = []
    for i, server in enumerate(pack.get("mcp_servers") or []):
        key = str((server or {}).get("server_key") or "")
        if key in ctx.human_only_servers:
            out.append(Finding("human_only", f"$.mcp_servers[{i}]",
                               f"server {key!r} is done by a person (catalog) — the agent "
                               "prepares data; the step is an approval + degrade_when_skipped"))
    return out


def check_conditions(pack: dict, ctx) -> list[Finding]:
    """Every structured filter condition (``conditions[]`` of a ``keep_rows``/``drop_rows``
    rule or a ``detect`` check — the only meaning of the key in the op vocabulary) is a
    shape both engines evaluate: the rule is the executor's own
    (``operations/_conditions.condition_problem`` / ``match_problem``), never restated. A
    ``${param}`` placeholder (library spec) is checked where the usage fills it."""
    out = []
    for path, _key, node in walk(pack):
        if not isinstance(node, dict) or "conditions" not in node:
            continue
        conditions = node["conditions"]
        if isinstance(conditions, str):
            continue
        if not isinstance(conditions, list) or not conditions:
            out.append(Finding("conditions", f"{path}.conditions",
                               "conditions is a non-empty list of {column, op, value}"))
            continue
        for i, cond in enumerate(conditions):
            problem = condition_problem(cond)
            if problem:
                out.append(Finding("conditions", f"{path}.conditions[{i}]", problem))
        problem = match_problem(node.get("match"))
        if problem:
            out.append(Finding("conditions", f"{path}.match", problem))
    return out


# ── skill_ref usages (factory R-19/R-21) ─────────────────────────────────────


def workflow_steps(workflow: dict) -> list:
    steps = (workflow.get("definition") or {}).get("steps")
    return steps if isinstance(steps, list) else []


def resolve_usages(workflow: dict, ctx, where: str) -> tuple[list, list[Finding]]:
    """Offline twin of ``loader._resolve_steps``: each ``skill_ref`` is resolved against
    the library ON DISK (published entry at that exact version) and filled through the
    library's own ``apply_params``. Returns ``(steps, findings)``; an unresolvable step
    is kept raw so the remaining checks still run."""
    steps, out = [], []
    for i, step in enumerate(workflow_steps(workflow)):
        if not (isinstance(step, dict) and "skill_ref" in step):
            steps.append(step)
            continue
        at = f"{where}.steps[{i}]"
        ref = step.get("skill_ref") or {}
        key = (str(ref.get("skill_id")), str(ref.get("version")))
        entry = ctx.library.get(key)
        if entry is None:
            out.append(Finding("skill_ref", at, f"{key[0]}@{key[1]} is not a definition of "
                               "any library pack (install or add --library)"))
            steps.append(step)
            continue
        status = entry.get("status", "published")
        if status != "published":
            out.append(Finding("skill_ref", at, f"{key[0]}@{key[1]} is {status!r} — a new "
                               "usage binds only a published definition"))
        try:
            spec = apply_params(entry.get("spec") or {}, step.get("params"), f"step {step.get('id')!r}")
        except LibraryError as exc:
            out.append(Finding("skill_ref", at, str(exc)))
            steps.append(step)
            continue
        embedded = {k: v for k, v in step.items() if k not in ("skill_ref", "params")}
        embedded["type"] = "ai_generated"
        embedded["config"] = {**(step.get("config") or {}), "skill_spec": spec}
        steps.append(embedded)
    return steps, out


def check_step_shapes(pack: dict, workflow: dict, ctx, where: str) -> list[Finding]:
    """v2 (R-19): every skill step is a ``skill_ref`` usage — no raw ``mcp_call`` activity,
    no embedded ``skill_spec``. All versions (R-21): no embedded spec whose op-chain
    (``gate_signature``) equals a PUBLISHED library definition — use ``skill_ref``."""
    published = {}
    templates = []
    for (skill_id, version), entry in ctx.library.items():
        sig = gate_signature(entry.get("spec"))
        if sig and entry.get("status", "published") == "published":
            label = f"{skill_id}@{version}"
            published.setdefault(sig, label)
            templates.append((label, entry["spec"]))
    out = []
    for i, step in enumerate(workflow_steps(workflow)):
        if not isinstance(step, dict):
            continue
        at = f"{where}.steps[{i}]"
        spec = (step.get("config") or {}).get("skill_spec")
        if is_v2(pack) and step.get("activity") == MCP_ACTIVITY:
            out.append(Finding("raw_mcp_call", at, f"step {step.get('id')!r} is a raw "
                               f"'{MCP_ACTIVITY}' activity — a v2 step references a library "
                               "definition (skill_ref + params)"))
        if is_v2(pack) and isinstance(spec, dict):
            out.append(Finding("embedded_skill", at, f"step {step.get('id')!r} embeds "
                               "skill_spec — v2 steps are skill_ref usages (R-19)"))
        sig = gate_signature(spec) if isinstance(spec, dict) else None
        duplicate = published.get(sig)
        if sig and not duplicate:
            duplicate = next((label for label, template in templates
                              if matches_filled_chain(template, spec)), None)
        if duplicate:
            out.append(Finding("duplicate_definition", at, f"step {step.get('id')!r} embeds "
                               f"the op-chain of published {duplicate} — reference it "
                               "with skill_ref instead of copying it"))
    return out


__all__ = [
    "Finding", "check_conditions", "check_human_only", "check_library_ids", "check_loader",
    "check_schema", "check_secrets", "check_step_shapes", "check_tenants", "check_todo", "is_v2",
    "resolve_usages", "walk", "workflow_steps",
]
