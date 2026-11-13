"""Shared skill library: install definitions, and resolve a step's ``skill_ref``.

Factory spec R-19/R-20 (Design §Thư viện skill). Harness components: **Tool** (the
library is the registry of reusable capabilities) and **Validation** (a usage can
only bind to a reviewed, published, non-deprecated definition; parameters can only
fill declared inputs — never change the op-chain).

Two layers
==========
* **definition** — one ``skills`` row + immutable ``skill_versions`` rows, installed
  from a LIBRARY pack (``skills[]``), owned by the library team, ``visibility='ho'``;
* **usage** — a workflow step ``{"skill_ref": {"skill_id", "version"}, "params"}``.
  The loader resolves it to the definition's ``spec_json`` with ``params`` applied,
  compiles it like an embedded skill step, and records it in
  ``workflow_versions.skill_refs`` so ``skills/dependents.py`` sees every usage.

Row identity per tenant (Autonomous Decision, see handoff)
==========================================================
``skills.id`` is a GLOBAL primary key while every skill row is tenant-scoped
(``visibility_scope`` is tenant-hard). "One definition, loaded into every tenant
that uses it, same id@version + hash" therefore needs one ROW per tenant with a
deterministic id: :func:`library_row_id` = ``<skill_id>.<tenant>``. The logical id
the pack author writes (``sk_jira_get_issue``) stays the identity in packs, in
``skill_versions.spec_json.skill_id`` (so ``definition_hash`` is equal across
tenants) and in the ``ref`` field of every ``skill_refs`` entry.
"""
from __future__ import annotations

import copy
import re
from typing import Any
from uuid import uuid4

from ..skills.versioning import (
    definition_hash, infer_bump, is_semver, latest_semver, parse_semver,
)

#: Logical definition id — ``WorkerPackId`` of ``contracts/schemas/worker-pack.schema.json``
#: (no '.', which separates the tenant in the row id).
SKILL_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,80}$")

#: Visibility of a library definition (value already in the ``skills`` CHECK set).
LIBRARY_VISIBILITY = "ho"

_TOKEN_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class LibraryError(ValueError):
    """A library entry or a ``skill_ref`` that must not be installed / bound."""


def library_row_id(skill_id: str, tenant_id: str) -> str:
    """Deterministic per-tenant ``skills.id`` of a library definition."""
    return f"{skill_id}.{tenant_id}"


def validate_library_entries(pack: dict) -> list[dict]:
    """Offline checks of ``skills[]`` (schema via the ONE skill-spec validator)."""
    from ..specs.validator import validate_skill_spec

    entries = pack.get("skills")
    if not isinstance(entries, list) or not entries:
        raise LibraryError("a library pack needs a non-empty 'skills' array")
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise LibraryError("every library entry must be an object")
        skill_id, version = str(entry.get("skill_id") or ""), str(entry.get("version") or "")
        where = f"library entry {skill_id or '?'}@{version or '?'}"
        if not SKILL_ID_RE.match(skill_id):
            raise LibraryError(f"{where}: skill_id must match {SKILL_ID_RE.pattern}")
        if not is_semver(version):
            raise LibraryError(f"{where}: version must be major.minor.patch")
        if (skill_id, version) in seen:
            raise LibraryError(f"{where}: listed twice")
        seen.add((skill_id, version))
        spec = entry.get("spec")
        if not isinstance(spec, dict):
            raise LibraryError(f"{where}: spec must be an object")
        if spec.get("skill_id") != skill_id:
            raise LibraryError(f"{where}: spec.skill_id must equal skill_id (the hash of a "
                               "definition is the same in every tenant only if it does)")
        result = validate_skill_spec(spec)
        bound_later = _parameter_slots(entry, spec)
        errors = [e for e in result.errors if e.path not in bound_later]
        if errors:
            raise LibraryError(f"{where}: spec invalid: " + "; ".join(
                f"{e.path}: {e.message}" for e in errors))
        _check_declarations(entry, spec, where)
    return entries


def _parameter_slots(entry: dict, spec: dict) -> set[str]:
    """Validator paths whose WHOLE value is a declared parameter (``"${rules}"``).

    Such a slot holds a usage value of any type (a rule table, a list of fields), so the
    definition cannot be schema-checked there; it is checked when a usage binds it —
    ``resolve_step`` validates the filled spec with the same validator and refuses a
    malformed value. Every other path is validated here, as before.
    """
    declared = {str(p.get("name")) for p in entry.get("parameters") or []
                if isinstance(p, dict)}
    slots: set[str] = set()

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, f"{path}/{key}")
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, f"{path}/{i}")
        elif isinstance(value, str):
            whole = _TOKEN_RE.fullmatch(value)
            if whole and whole.group(1) in declared:
                slots.add(path)

    for i, op in enumerate(spec.get("operations") or []):
        if isinstance(op, dict):
            walk(op.get("params"), f"operations/{i}/params")
    return slots


def spec_targets(spec: Any) -> list[tuple[str, str]]:
    """Every ``(server, tool)`` the MCP ops of a definition's spec may call: a literal
    op's pair, a bound op's ``allowed_targets`` (``tools.mcp_targets.call_targets``)."""
    from ..ai.mcp_step import is_mcp_op
    from ..tools.mcp_targets import call_targets

    out: list[tuple[str, str]] = []
    ops = spec.get("operations") if isinstance(spec, dict) else None
    for op in ops or []:
        if is_mcp_op(op):
            out += [p for p in call_targets(op.get("params") or {}) if p not in out]
    return out


def _check_declarations(entry: dict, spec: dict, where: str) -> None:
    """The entry's declarations must agree with the spec they describe (one truth). A
    bound op (``${…}`` server/tool) counts every pair of its ``allowed_targets``, so a
    definition reaching several servers leaves ``mcp_server`` out (or names the one)."""
    from ..ai.mcp_step import is_mcp_op

    mcp_ops = [op for op in spec.get("operations") or []
               if isinstance(op, dict) and is_mcp_op(op)]
    if bool(mcp_ops) != (entry.get("credential") == "required"):
        raise LibraryError(
            f"{where}: a definition that calls MCP declares credential: \"required\" "
            "(and only such a definition does) — the pack never carries the secret")
    targets = spec_targets(spec)
    servers, tools = {s for s, _ in targets}, {t for _, t in targets}
    if entry.get("mcp_server") is not None and servers != {entry["mcp_server"]}:
        raise LibraryError(f"{where}: mcp_server {entry['mcp_server']!r} is not the "
                           f"server its operation calls {sorted(servers)}")
    if entry.get("tools") is not None and set(entry["tools"]) != tools:
        raise LibraryError(f"{where}: tools {entry['tools']} are not the tools its "
                           f"operation calls {sorted(tools)}")
    declared = {str(i.get("name")) for i in spec.get("inputs") or [] if isinstance(i, dict)}
    params = {str(p.get("name")) for p in entry.get("parameters") or [] if isinstance(p, dict)}
    if params - declared:
        raise LibraryError(f"{where}: parameters {sorted(params - declared)} are not "
                           "inputs of the spec (spec.inputs is what a usage may fill)")
    if entry.get("status", "published") not in ("draft", "published"):
        raise LibraryError(f"{where}: status {entry.get('status')!r} — a definition is "
                           "deprecated through skills.lifecycle.deprecate_skill, not a pack")


def seed_library_entries(store, conn, pack: dict, tenant_id: str,
                         owner_sub: str) -> list[dict]:
    """Write every definition of a library pack into ``tenant_id`` (no commit).

    ``owner_sub`` — the library maintainer who installs the pack — owns every row; it
    comes from the install call, never from pack data (a pack-declared ``owner`` must
    equal it, else the install is refused).

    Idempotent by (row id, version, hash). Same version + different hash ⇒ error
    (versions are immutable); a new version whose ``infer_bump`` is MAJOR ⇒ error
    (R-20: a breaking change is a NEW skill_id, old pins keep the old one).
    Rows start ``draft``: the tested gate is opened by the contract test run
    (``skills.store.mark_tested``, factory T-0c), never by pack data.
    Returns ``[{row_id, version, wanted, created}]`` for the publish phase.
    """
    owner = str(owner_sub or "").strip()
    if not owner:
        raise LibraryError("a library pack is installed by a maintainer: pass owner_sub / "
                           "maintainer_sub to the install call (packs carry no owner)")
    out: list[dict] = []
    for entry in pack["skills"]:
        skill_id, version, spec = entry["skill_id"], entry["version"], entry["spec"]
        row_id = library_row_id(skill_id, tenant_id)
        where = f"library {skill_id}@{version} (tenant {tenant_id})"
        if entry.get("owner") not in (None, owner):
            raise LibraryError(f"{where}: pack owner {entry['owner']!r} is not the "
                               f"installing maintainer {owner!r}")
        skill = store._fetchone(conn, "SELECT id, tenant_id, status FROM skills WHERE id=%s",
                                (row_id,))
        if skill is not None and skill["tenant_id"] != tenant_id:
            raise LibraryError(f"{where}: row {row_id} belongs to another tenant")
        if skill is None:
            store._exec(
                conn,
                "INSERT INTO skills (id, tenant_id, skill_type, name, description, "
                "owner_sub, visibility, status) VALUES (%s,%s,%s,%s,%s,%s,%s,'draft')",
                (row_id, tenant_id, spec["skill_type"], spec.get("name") or skill_id,
                 spec.get("mission") or "", owner, LIBRARY_VISIBILITY))
        versions = store._fetchall(
            conn, "SELECT version, definition_hash, spec_json FROM skill_versions "
                  "WHERE skill_id=%s", (row_id,))
        by_version = {r["version"]: r for r in versions}
        new_hash = definition_hash(spec)
        if version in by_version:
            if by_version[version]["definition_hash"] != new_hash:
                raise LibraryError(f"{where}: already installed with a DIFFERENT definition "
                                   "— bump the version instead of editing a published one")
            out.append({"row_id": row_id, "version": version, "created": False,
                        "wanted": entry.get("status", "published") == "published"})
            continue
        newest = latest_semver(list(by_version))
        if newest is not None:
            if parse_semver(version) <= parse_semver(newest):
                raise LibraryError(f"{where}: must be newer than installed {newest}")
            if infer_bump(by_version[newest]["spec_json"] or {}, spec) == "major":
                raise LibraryError(f"{where}: changes the input/output contract of {newest} "
                                   "— a breaking change is a NEW skill_id (R-20)")
        store._exec(
            conn,
            "INSERT INTO skill_versions (id, skill_id, tenant_id, version, spec_json, "
            "definition_hash, changelog, published_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (f"skv_{uuid4().hex[:12]}", row_id, tenant_id, version, store._json(spec),
             new_hash, f"library pack {pack['pack_id']} {pack['pack_version']}", "seed"))
        out.append({"row_id": row_id, "version": version, "created": True,
                    "wanted": entry.get("status", "published") == "published"})
    return out


def publish_library_entries(store, tenant_id: str, installed: list[dict],
                            maintainer_sub: str | None) -> list[str]:
    """Publish TESTED definitions through ``skills.lifecycle.publish_skill`` — the ONE
    skill publish path, with the library-maintainer review (R-20). Without a
    ``maintainer_sub`` nothing is published; an untested version (no recorded gate
    signature) is skipped and stays where it is."""
    if not maintainer_sub:
        return []
    from ..skills.lifecycle import publish_skill

    done: list[str] = []
    for item in installed:
        if not item.get("wanted") or not _has_signature(store, item):
            continue
        current = store_current_version(store, item["row_id"])
        if current and parse_semver(current) >= parse_semver(item["version"]):
            continue
        publish_skill(store, tenant_id, item["row_id"], version=item["version"],
                      actor_sub=maintainer_sub, visibility=LIBRARY_VISIBILITY,
                      is_admin=True, is_approver=True, is_library_maintainer=True)
        done.append(f"{item['row_id']}@{item['version']}")
    return done


def _has_signature(store, item: dict) -> bool:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT gate_signature FROM skill_versions "
                                 "WHERE skill_id=%s AND version=%s",
                              (item["row_id"], item["version"]))
    return bool(row and row["gate_signature"])


def store_current_version(store, row_id: str) -> str | None:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT v.version FROM skills s JOIN skill_versions v "
               "ON v.id = s.current_version_id WHERE s.id=%s", (row_id,))
    return row["version"] if row else None


# ── usage: resolve a step's skill_ref ────────────────────────────────────────


def _substitute(value: Any, params: dict) -> Any:
    if isinstance(value, dict):
        return {k: _substitute(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [_substitute(v, params) for v in value]
    if not isinstance(value, str):
        return value
    whole = _TOKEN_RE.fullmatch(value)
    if whole and whole.group(1) in params:
        return params[whole.group(1)]  # keeps the type of a literal parameter
    return _TOKEN_RE.sub(lambda m: str(params[m.group(1)]) if m.group(1) in params
                         else m.group(0), value)


def apply_params(spec: dict, params: Any, where: str) -> dict:
    """Fill the definition's DECLARED inputs with the usage's values.

    Only a name in ``spec.inputs`` may be given (anything else would be a way to edit
    the op-chain from a workflow). Values replace ``${<name>}`` inside operation
    ``params`` only; op ids, kinds and order never change.
    """
    if params is not None and not isinstance(params, dict):
        raise LibraryError(f"{where}: params must be an object")
    params = dict(params or {})
    decls = {str(i.get("name")): i for i in spec.get("inputs") or [] if isinstance(i, dict)}
    unknown = sorted(set(params) - set(decls))
    if unknown:
        raise LibraryError(f"{where}: params {unknown} are not inputs declared by the "
                           "definition — a usage may fill parameters, never change the "
                           "op-chain")
    _check_param_types(params, decls, where)
    # OPTIONAL parameters (S1c I-1): an absent one takes its declared default, else it
    # is LEFT OUT of the call (never sent as "" nor as an unresolved ``${name}``).
    absent = set()
    for name, decl in decls.items():
        if name in params or decl.get("required", True) is not False \
                or decl.get("source") not in (None, "const"):
            continue
        if "default" in decl:
            params[name] = copy.deepcopy(decl["default"])
        else:
            absent.add(name)
    out = copy.deepcopy(spec)
    for op in out.get("operations") or []:
        if isinstance(op, dict) and isinstance(op.get("params"), dict):
            op["params"] = _substitute(_omit(op["params"], absent, where), params)
    return out


def _omit(value: Any, absent: set[str], where: str) -> Any:
    """Drop every slot whose WHOLE value is an absent optional ``${name}``; a token of
    one embedded in a larger string cannot be dropped and is refused (fail loud)."""
    if not absent:
        return value
    if isinstance(value, dict):
        return {k: _omit(v, absent, where) for k, v in value.items()
                if not (isinstance(v, str) and _whole(v) in absent)}
    if isinstance(value, list):
        return [_omit(v, absent, where) for v in value
                if not (isinstance(v, str) and _whole(v) in absent)]
    if isinstance(value, str):
        inner = {m.group(1) for m in _TOKEN_RE.finditer(value)} & absent
        if inner:
            raise LibraryError(f"{where}: optional parameter(s) {sorted(inner)} are used "
                               "inside text — give them a default in the definition")
    return value


def _whole(value: str) -> str | None:
    match = _TOKEN_RE.fullmatch(value)
    return match.group(1) if match else None


def _check_param_types(params: dict, decls: dict, where: str) -> None:
    """A literal value of an OPTIONAL parameter must fit its declared type (a ``${…}``
    binding is resolved at run time). A required parameter keeps being judged by the
    skill-spec validator at the op path it fills (``resolve_step``)."""
    from .data_flow import family

    kinds = {"array": list, "object": dict, "string": str, "number": (int, float),
             "boolean": bool}
    for name, value in params.items():
        if (decls.get(name) or {}).get("required", True) is not False:
            continue
        want = kinds.get(family((decls.get(name) or {}).get("type")))
        if want is None or (isinstance(value, str) and "${" in value):
            continue
        bad = not isinstance(value, want) or (want is not bool and isinstance(value, bool))
        if bad:
            raise LibraryError(f"{where}: param {name!r} must be a "
                               f"{decls[name].get('type')}, got {type(value).__name__}")


def resolve_step(store, conn, step: dict, tenant_id: str,
                 table_versions: dict | None = None) -> tuple[dict, dict, str]:
    """``(embedded step, skill_refs entry, definition status)`` for one ``skill_ref`` step.

    The definition must be PUBLISHED at or above that version (a version the library
    published — has a gate signature and is not newer than ``current``). The entry
    returns the definition ``status`` so the caller can refuse a deprecated definition for a NEW use
    while an already-installed identical version stays valid (R-20).
    """
    from ..specs.validator import validate_skill_spec

    ref = step.get("skill_ref")
    where = f"step {step.get('id')!r}"
    if not isinstance(ref, dict) or not SKILL_ID_RE.match(str(ref.get("skill_id") or "")) \
            or not is_semver(str(ref.get("version") or "")):
        raise LibraryError(f"{where}: skill_ref needs {{skill_id, version: x.y.z}}")
    if (step.get("config") or {}).get("skill_spec") is not None:
        raise LibraryError(f"{where}: a step either references (skill_ref) or embeds "
                           "(config.skill_spec) a skill, not both")
    skill_id, version = str(ref["skill_id"]), str(ref["version"])
    row_id = library_row_id(skill_id, tenant_id)
    row = store._fetchone(
        conn,
        "SELECT s.status, cv.version AS current_version, v.spec_json, v.gate_signature "
        "FROM skills s JOIN skill_versions v ON v.skill_id = s.id AND v.version = %s "
        "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
        "WHERE s.id = %s AND s.tenant_id = %s", (version, row_id, tenant_id))
    if row is None:
        raise LibraryError(f"{where}: {skill_id}@{version} is not in the library of "
                           f"tenant {tenant_id} — install its library pack first")
    published = (row["status"] in ("published", "deprecated") and row["gate_signature"]
                 and row["current_version"]
                 and parse_semver(version) <= parse_semver(row["current_version"]))
    if not published:
        raise LibraryError(f"{where}: {skill_id}@{version} is not a published definition "
                           "(it needs a library-maintainer review)")
    spec = apply_params(row["spec_json"] or {}, step.get("params"), where)
    result = validate_skill_spec(spec)
    if not result.ok:
        raise LibraryError(f"{where}: params make {skill_id}@{version} invalid: " + "; ".join(
            f"{e.path}: {e.message}" for e in result.errors))
    from .data_flow import usage_problems

    problems = usage_problems(spec, step)
    if problems:
        raise LibraryError("; ".join(problems))
    embedded = {k: v for k, v in step.items() if k not in ("skill_ref", "params")}
    embedded["type"] = "ai_generated"
    embedded["config"] = {**(step.get("config") or {}), "skill_spec": spec,
                          "skill_ref": {"skill_id": skill_id, "version": version,
                                        "row_id": row_id}}
    tables = _bind_step_tables(store, conn, embedded, tenant_id, where, table_versions)
    if tables:
        embedded["config"]["tables"] = tables
    entry = {"skill_id": row_id, "version": version, "ref": f"{skill_id}@{version}"}
    from ..skills.lifecycle import deprecated_versions

    status = str(row["status"])
    if status == "published" and version in deprecated_versions(store, conn, tenant_id,
                                                                row_id):
        status = "deprecated"  # TD-1975: a deprecated VERSION blocks new use like a skill
    return embedded, entry, status


def _bind_step_tables(store, conn, embedded: dict, tenant_id: str, where: str,
                      table_versions: dict | None = None) -> list[dict]:
    """Bind every ``${table.<name>}`` of the step's ``inputs`` to the tenant's installed
    rows (``pack_tables``, read BY NAME) — the definition then carries the data it ran
    on, and ``config.tables`` records ``{name, version, content_hash}`` (provenance).
    ``table_versions`` (S1e TD-1976): the versions an ALREADY-published workflow version
    was bound to — a re-install keeps them (immutable), a new version binds the newest
    (e.g. a Portal edit)."""
    from .data_flow import bind_tables, table_refs
    from .pack_tables import PackTableError, read_table

    names = table_refs(embedded.get("inputs"))
    if not names:
        return []
    try:
        read = {name: read_table(store, conn, tenant_id, name,
                                 (table_versions or {}).get(name)) for name in names}
    except PackTableError as exc:
        raise LibraryError(f"{where}: {exc}") from exc
    embedded["inputs"] = bind_tables(embedded["inputs"],
                                     {n: t["rows"] for n, t in read.items()})
    return [{k: t[k] for k in ("name", "version", "content_hash")} for t in read.values()]


__all__ = [
    "LIBRARY_VISIBILITY", "LibraryError", "SKILL_ID_RE", "apply_params", "library_row_id",
    "publish_library_entries", "resolve_step", "seed_library_entries", "spec_targets",
    "validate_library_entries",
]
