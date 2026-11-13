"""Which v2 workflows (and what hangs off them) cross to v3 — decided ONCE (TD-1206).

B 2026-10-22: a v2 workflow crosses only if it converts cleanly through the SAME
converter as ``scripts/v2_import.py`` (``workforce_seed.v2_import.classify_workflows``:
skip rules, duplicate names, worker routing, v3 activities, the v3 skill-spec
validator). It lands as a published v3 ``skill_spec`` workflow WITH its versions; a
workflow that does not convert is DROPPED — never a placeholder row — and listed with
its reason in the report. Taught recordings and the 90-day shifts follow only the
workflows that made it.

How the plan uses this module (data, not code paths):

* ``where`` clauses read the parameters :func:`params` returns (``%(kept_workflows)s``,
  ``%(kept_versions)s``) — so the writer, the reconciliation and the verifier select
  the same population;
* ``EntitySpec.transforms`` names a function of :data:`TRANSFORMS`, applied by
  ``translate.translate_row`` (the one place every consumer translates through):
  the converted definition replaces the raw v2 one, and a version whose label v3
  already uses for ANOTHER definition is appended after v3's versions
  (``v2_import.next_patch``), never written over — runs carrying that label follow.

The scope is computed by :func:`bound` for one pass (job / verify) and read through a
context variable; reading it unbound fails loud.
"""
from __future__ import annotations

import contextlib
import contextvars
from dataclasses import dataclass, field

_CURRENT: contextvars.ContextVar["Scope | None"] = contextvars.ContextVar(
    "etl_workflow_scope", default=None)


#: A v2 agent id (``{col}``) used by a workflow that crosses — recordings and the skills
#: they hang off follow only those (TD-1206). ONE rendering for every plan entry.
USED_BY_KEPT_WORKFLOW = (
    "{col} IN (SELECT a.agent_id FROM agents a WHERE EXISTS (SELECT 1 FROM workflows w "
    "WHERE w.id = ANY(%(kept_workflows)s) AND jsonb_path_exists(w.definition_json::jsonb, "
    "'$.** ? (@ == $a)', jsonb_build_object('a', a.agent_id))))"
)


class ScopeUnboundError(RuntimeError):
    """A plan entry needs the workflow scope but the pass did not compute it."""


@dataclass
class Scope:
    kept_workflows: list[str] = field(default_factory=list)
    kept_versions: list[str] = field(default_factory=list)
    definitions: dict[tuple[str, str], dict] = field(default_factory=dict)
    version_labels: dict[str, str] = field(default_factory=dict)      # v2 version id → label
    run_labels: dict[tuple[str, str], str] = field(default_factory=dict)  # (wf, old) → new
    dropped: dict[str, dict[str, str]] = field(default_factory=dict)    # wf id → status/reason
    dropped_versions: dict[str, str] = field(default_factory=dict)      # version id → reason
    already_in_v3: list[str] = field(default_factory=list)              # kept ids v3 holds

    def params(self) -> dict[str, list[str]]:
        return {"kept_workflows": self.kept_workflows, "kept_versions": self.kept_versions}

    def as_dict(self) -> dict[str, object]:
        return {
            "kept_workflows": sorted(self.kept_workflows),
            "kept_versions": len(self.kept_versions),
            "renumbered_versions": dict(sorted(self.version_labels.items())),
            "dropped": dict(sorted(self.dropped.items())),
            "dropped_versions": dict(sorted(self.dropped_versions.items())),
            "kept_ids_already_in_v3": sorted(self.already_in_v3),
        }


def compute(src_conn, dst_conn) -> Scope:
    """Read-only on both sides: classify every v2 workflow and its versions."""
    from services.runtime.workforce_seed import v2_import as v2

    mapping, activities = v2.load_mapping(), v2.known_activities()
    cols = ("id", "name", "description", "domain", "status", "tenant_id", "updated_at",
            "definition_json")
    rows = [dict(zip(cols, r)) for r in src_conn.execute(
        f"SELECT {', '.join(cols)} FROM workflows ORDER BY tenant_id, name").fetchall()]
    scope = Scope()
    for outcome in v2.classify_workflows(rows, mapping=mapping, activities=activities):
        if outcome.status == "pack":
            scope.kept_workflows.append(outcome.workflow_id)
            scope.definitions[("workflows", outcome.workflow_id)] = \
                outcome.pack["workflow"]["definition"]
        else:
            scope.dropped[outcome.workflow_id] = {
                "status": outcome.status, "reason": outcome.reason or "",
                "problems": "; ".join(outcome.problems[:3])}
    kept = set(scope.kept_workflows)
    v3_labels: dict[str, list[tuple[str, str]]] = {}
    for vid, wf, label in dst_conn.execute(
            "SELECT id, workflow_id, version FROM workflow_versions "
            "WHERE workflow_id = ANY(%s)", (sorted(kept),)).fetchall():
        v3_labels.setdefault(wf, []).append((str(vid), str(label)))
    scope.already_in_v3 = [r[0] for r in dst_conn.execute(
        "SELECT id FROM workflows WHERE id = ANY(%s)", (sorted(kept),)).fetchall()]
    dst_conn.rollback()
    versions = src_conn.execute(
        "SELECT id, workflow_id, version, definition_json FROM workflow_versions "
        "WHERE workflow_id = ANY(%s) ORDER BY workflow_id, published_at NULLS FIRST, id",
        (sorted(kept),)).fetchall()
    src_conn.rollback()
    for vid, wf, label, definition in versions:
        vid, wf, label = str(vid), str(wf), str(label)
        converted, problems = v2.convert_version(definition, workflow_id=wf,
                                                 mapping=mapping, activities=activities)
        if problems:
            scope.dropped_versions[vid] = "; ".join(problems[:3])
            continue
        scope.kept_versions.append(vid)
        scope.definitions[("workflow_versions", vid)] = converted
        held = dict(v3_labels.get(wf, []))          # v3 version id → label
        if vid in held:                             # migrated by an earlier pass
            new = held[vid]
        elif label in held.values():                # label taken by ANOTHER v3 version
            new = v2.next_patch([*held.values()])
        else:
            new = label
        if new != label:
            scope.version_labels[vid] = new
            scope.run_labels[(wf, label)] = new
        v3_labels.setdefault(wf, []).append((vid, new))
    return scope


@contextlib.contextmanager
def bound(src_conn, dst_conn):
    """Compute the scope for one pass and make it current for its duration."""
    token = _CURRENT.set(compute(src_conn, dst_conn))
    try:
        yield _CURRENT.get()
    finally:
        _CURRENT.reset(token)


def needed(specs) -> bool:
    """Does any selected plan entry read the scope (parameters or transforms)?"""
    return any(s.transforms or "%(kept_" in (s.where or "") for s in specs)


def activate(src_conn, dst_conn, specs) -> None:
    """Compute and bind the scope for the running pass, on ITS connections — only when a
    selected entity needs it. Call inside :func:`isolated` (``job.run`` does)."""
    if needed(specs):
        _CURRENT.set(compute(src_conn, dst_conn))


@contextlib.contextmanager
def isolated():
    """A pass-local binding: whatever :func:`activate` sets is dropped on exit."""
    token = _CURRENT.set(None)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def current() -> Scope:
    scope = _CURRENT.get()
    if scope is None:
        raise ScopeUnboundError(
            "the v2 workflow scope (TD-1206) was not computed for this pass — run through "
            "etl_v2.job.run / verify.run, which bind it")
    return scope


def params_for(spec) -> dict[str, list[str]]:
    """Where-clause parameters for ``spec``: none when it does not read the scope; the
    bound scope's when it does — and a LOUD failure when that scope is unbound (an empty
    list would silently select nothing and reconcile "clean")."""
    if not needed([spec]):
        return {}
    return current().params()


def _definition(table: str):
    def transform(value, row):
        key = (table, str(row.get("id")))
        found = current().definitions.get(key)
        if found is None:
            raise ScopeUnboundError(f"{table} {key[1]} is outside the converted scope")
        return found
    return transform


def _version_label(value, row):
    return current().version_labels.get(str(row.get("id")), value)


def _run_version_label(value, row):
    return current().run_labels.get((str(row.get("workflow_id")), str(value)), value)


#: Named transforms ``EntitySpec.transforms`` may reference (dst column → name).
TRANSFORMS = {
    "converted_workflow_definition": _definition("workflows"),
    "converted_version_definition": _definition("workflow_versions"),
    "appended_version_label": _version_label,
    "appended_run_version_label": _run_version_label,
}

__all__ = ["USED_BY_KEPT_WORKFLOW", "Scope", "ScopeUnboundError", "TRANSFORMS", "bound",
           "activate", "compute", "current", "isolated", "needed", "params_for"]
