"""Re-publish a workflow with the NEWEST pack-table versions (factory S1e TD-1976 close-out).

A Portal edit of a pack table (``pack_tables_admin.save_version``) creates a new table
version and flags every workflow whose current definition is bound to an older one. This
module performs the flagged move: it rebinds the live definition to the newest version of
each table it uses and publishes it as a NEW workflow version through the ONE door
(``workflow_versions.publish_version`` + ``set_published`` — every pre-publish gate runs;
a refusal, e.g. a missing owner credential, rolls the whole move back so the workflow
stays where it was and the reason is surfaced).

Rebinding is exact: install bound ``${table.<name>}`` to the rows of the version recorded
in ``config.tables`` (``skill_library._bind_step_tables``); here every input value equal to
those rows is replaced by the newest rows and the provenance entry moves forward. A bound
version that is no longer readable fails loud — never a partial rebind.

Idempotent: the workflow row is locked (``FOR UPDATE``) and a definition already bound to
every newest version is a no-op (``changed: []``, no version) — a double click publishes once.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from .pack_tables import PackTableError, read_table

DEP_KIND = "pack_table"


class RepublishNotFound(LookupError):
    """No such workflow in the tenant."""


def _swap(value: Any, old: list, new: list) -> Any:
    if isinstance(value, list) and value == old:
        return copy.deepcopy(new)
    if isinstance(value, dict):
        return {k: _swap(v, old, new) for k, v in value.items()}
    if isinstance(value, list):
        return [_swap(v, old, new) for v in value]
    return value


def rebind_latest(store, conn, tenant_id: str, definition: dict) -> tuple[dict, list[dict]]:
    """``(definition bound to the newest tables, [{name, from_version, to_version}])``."""
    out = copy.deepcopy(definition)
    changed: dict[str, dict] = {}
    for step in out.get("steps") or []:
        config = (step or {}).get("config") or {}
        for entry in config.get("tables") or []:
            name, bound = str(entry.get("name") or ""), str(entry.get("version") or "")
            newest = read_table(store, conn, tenant_id, name)
            if newest["version"] == bound:
                continue
            try:
                old = read_table(store, conn, tenant_id, name, bound)
            except PackTableError as exc:
                raise PackTableError(f"step {step.get('id')!r}: cannot rebind {name}@{bound} "
                                     f"— {exc}") from exc
            step["inputs"] = _swap(step.get("inputs"), old["rows"], newest["rows"])
            entry.update(version=newest["version"], content_hash=newest["content_hash"])
            changed[name] = {"name": name, "from_version": bound,
                             "to_version": newest["version"]}
    return out, sorted(changed.values(), key=lambda c: c["name"])


def republish(store, tenant_id: str, workflow_id: str, *, actor_sub: str,
              published_at: Any = None) -> dict:
    """Rebind + publish one workflow (``tenant_id`` already authorised by the caller).

    Returns ``{workflow_id, status, changed, version?, version_id?}``; ``status`` is
    ``unchanged`` (nothing to move) or ``published``. Raises ``PublishRefused`` (rolled
    back, audited as ``pack_table.republish_refused``) or :class:`RepublishNotFound`.
    """
    from ..workflow_versions import (
        PublishRefused, publish_version, refresh_published_examples, set_published)

    try:
        with store._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT w.definition_json, wv.skill_refs FROM workflows w LEFT JOIN "
                            "workflow_versions wv ON wv.id = w.current_version_id "
                            "WHERE w.id = %s AND w.tenant_id = %s FOR UPDATE OF w",
                            (workflow_id, tenant_id))
                row = cur.fetchone()
                if row is None:
                    raise RepublishNotFound(f"workflow {workflow_id!r} not in {tenant_id}")
                row = dict(row)
                definition = row["definition_json"]
                definition = json.loads(definition) if isinstance(definition, str) else definition
                rebound, changed = rebind_latest(store, conn, tenant_id, definition or {})
                if not changed:
                    return {"workflow_id": workflow_id, "status": "unchanged", "changed": []}
                note = "; ".join(f"{c['name']} {c['from_version']}→{c['to_version']}"
                                 for c in changed)
                out = publish_version(cur, workflow_id, rebound, published_by=actor_sub,
                                      changelog=f"bảng tra cứu mới nhất: {note}",
                                      tenant_id=tenant_id, skill_refs=row.get("skill_refs"))
                published = set_published(
                    cur, workflow_id, tenant_id=tenant_id, version_id=out["version_id"],
                    version=out["version"], definition=rebound, actor=actor_sub,
                    source="pack_table_republish", published_at=published_at)
                cur.execute("UPDATE upgrade_proposals SET status='accepted' WHERE "
                            "tenant_id=%s AND target_kind='workflow' AND target_id=%s "
                            "AND dep_kind=%s AND status='open'",
                            (tenant_id, workflow_id, DEP_KIND))
    except PublishRefused as exc:
        store.audit(event_type="pack_table.republish_refused", actor=actor_sub,
                    tenant_id=tenant_id, payload={"workflow_id": workflow_id,
                                                  "reason": exc.reason, "detail": str(exc)})
        raise
    refresh_published_examples(published, store._conn)
    store.audit(event_type="workflow.republished_latest_tables", actor=actor_sub,
                tenant_id=tenant_id,
                payload={"workflow_id": workflow_id, "version": out["version"],
                         "version_id": out["version_id"], "tables": changed})
    return {"workflow_id": workflow_id, "status": "published", "changed": changed,
            "version": out["version"], "version_id": out["version_id"]}


__all__ = ["DEP_KIND", "RepublishNotFound", "rebind_latest", "republish"]
