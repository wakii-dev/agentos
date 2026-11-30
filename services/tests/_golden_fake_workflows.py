"""Golden double of the ``workflows`` table, as ``triggers.targets`` reads it (#2559).

``target_readiness`` (and the hand-off gate) read a target through ``find_target`` and
``tenant_instance``. This answers exactly those two SQL shapes from ONE table built from the packs
on disk — each pack workflow is the row ``pack_v2.instance_id(id, tenant, shared)`` in every
tenant it deploys to (``workflow_scope`` for an ho_shared pack; a tenant-kind pack keeps its bare
id and its own tenant), ``published`` — plus the case's own overrides (the case field ``workflows``: ``[{"id": <row id>, "status":
<status>|null}]``; ``null`` = no such row; the engine seeds them per run from the ticket key, so a
key with overrides is unique in its golden). No mock server and no fake HTTP: the dependency is
declared on the case itself. The readiness tenant is the engine's run tenant and nothing else. Any other SQL fails loud.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

WORKFLOWS_STORE = "agentos-workflows"
PACKS = Path(__file__).resolve().parents[2] / "services" / "runtime" / "workforce_seed" / "packs"
_FIND = "FROM workflows w LEFT JOIN workers k ON k.worker_id = w.worker_id WHERE w.id = %s"
_CANONICAL = "definition_json -> '_pack_ref' ->> 'workflow_id' AS canonical"
_BASE: dict[str, dict] | None = None


def pack_rows() -> dict[str, dict]:
    """``{row id: {tenant_id, status, canonical}}`` of every worker pack on disk (cached)."""
    global _BASE
    if _BASE is None:
        from services.runtime.workforce_seed import pack_v2

        rows: dict[str, dict] = {}
        for path in sorted(PACKS.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not doc.get("workflows"):
                continue
            shared = pack_v2.is_shared(doc)
            for wf in pack_v2.pack_workflows(doc):
                wf_id = str(wf["id"])
                tenants = pack_v2.workflow_scope(doc, wf_id) if shared \
                    else pack_v2.deployment_tenants(doc, None)
                for tenant in tenants:
                    rows[pack_v2.instance_id(wf_id, tenant, shared)] = {
                        "tenant_id": tenant, "status": "published", "canonical": wf_id}
        _BASE = rows
    return _BASE


class WorkflowStore:
    def __init__(self, server: str = WORKFLOWS_STORE) -> None:
        self.server, self.overrides = server, []
        self.reads: list[str] = []

    @contextmanager
    def _conn(self):
        yield None

    def table(self) -> dict[str, dict]:
        rows = {k: dict(v) for k, v in pack_rows().items()}
        for item in self.overrides:
            if item["status"] is None:
                rows.pop(item["id"], None)
            elif item["id"] in rows:
                rows[item["id"]]["status"] = item["status"]
            else:
                tenant = item["id"].rsplit(".", 1)[-1]
                rows[item["id"]] = {"tenant_id": tenant, "status": item["status"],
                                    "canonical": item["id"].rsplit(".", 1)[0]}
        return rows

    def _fetchone(self, conn, sql, params):
        rows = self.table()
        if _FIND in sql:
            row = rows.get(str(params[0]))
            self.reads.append(str(params[0]))
            return None if row is None else {
                "id": str(params[0]), "tenant_id": row["tenant_id"], "status": row["status"],
                "worker_id": "", "definition_json": {"_pack_ref": {"workflow_id": row["canonical"]}},
                "created_by": "", "owner_sub": ""}
        if _CANONICAL in sql:
            row = rows.get(str(params[0]))
            return {"canonical": row["canonical"]} if row and row["tenant_id"] == params[1] else None
        raise AssertionError(f"workflows double: unexpected SQL {sql!r}")

    def reset(self) -> None:
        self.overrides, self.reads = [], []

    def seed_records(self, records) -> int:
        for r in records or []:
            if not isinstance(r, dict) or not isinstance(r.get("id"), str) or "." not in r["id"] \
                    or not (r.get("status") is None or isinstance(r["status"], str)):
                raise ValueError("workflow override: {id: '<workflow>.<tenant>', status: str|null}")
            self.overrides.append({"id": r["id"], "status": r.get("status")})
        return len(self.overrides)

    def stats(self) -> dict:
        return {"calls": {}, "writes": [], "records": len(self.overrides)}
