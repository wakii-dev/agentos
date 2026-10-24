"""Stage S1c-route — shared PG helpers (no tests here).

The pilot packs are installed the canonical way (library packs: seed as owner → maintainer
CLI trial → seed as maintainer; worker packs: ``seed_worker_pack``), then a workflow is
made runnable the way an owner does it: the admin door names the credential header, the
owner registers one credential per server and binds it to every usage (steps + the ticket
trigger's own usage), then publishes through ``set_published``. Synthetic values only.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.workforce_seed import seed_worker_pack

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
MAINTAINER = "maint.sub-s1c-route"
#: Synthetic, test-only token value (not a secret).
PAT = "pat-s1c-route-test-0000"
HEADERS = {"X-Upstream-Token": "secret"}


def pack(pack_id: str) -> dict:
    return json.loads((PACKS / f"{pack_id}.json").read_text(encoding="utf-8"))


def libraries_of(pack_ids: tuple[str, ...]) -> list[str]:
    """Library packs defining a skill any of ``pack_ids`` references (sorted)."""
    refs = {(s["skill_ref"]["skill_id"], s["skill_ref"]["version"])
            for pid in pack_ids for wf in pack(pid)["workflows"]
            for s in wf["definition"]["steps"] if "skill_ref" in s}
    out = []
    for path in sorted(PACKS.glob("library-*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if {(e["skill_id"], e["version"]) for e in doc.get("skills") or []} & refs:
            out.append(path.stem)
    return out


def install_libraries(store, pack_ids: tuple[str, ...]) -> None:
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for lib in libraries_of(pack_ids):
        seed_worker_pack(store, lib, owner_sub=MAINTAINER)
        assert maintainer_cli(["trial", "--pack", lib, "--maintainer-sub", MAINTAINER]) == 0
        seed_worker_pack(store, lib, maintainer_sub=MAINTAINER)


def install(store, pack_ids: tuple[str, ...]) -> None:
    install_libraries(store, pack_ids)
    for pid in pack_ids:
        seed_worker_pack(store, pid)


def definition(store, workflow_id: str) -> dict:
    with store._conn() as conn:
        row = store._fetchone(conn, "SELECT definition_json FROM workflows WHERE id = %s",
                              (workflow_id,))
    return row["definition_json"]


def make_runnable(store, vault, *, workflow_id: str, tenant: str, owner: str) -> None:
    """Header names (admin door) → owner credential per server bound to every usage →
    ``set_published`` → post-commit hooks (``refresh_published_examples``: corpus + trigger
    arming), as every publish door does. Raises if the publish gate still refuses."""
    from datetime import datetime, timedelta, timezone

    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.tools.mcp_credentials_resolve import definition_usages
    from services.runtime.workflow_versions import (
        Published, refresh_published_examples, set_published,
    )

    usages = definition_usages(definition(store, workflow_id))
    servers = sorted({u["server_key"] for u in usages})
    with store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET credential_headers = %s::jsonb "
                        "WHERE tenant_id = %s AND server_key = ANY(%s)",
                        (json.dumps(HEADERS), tenant, servers))
        conn.commit()
        creds: dict[str, str] = {}
        for usage in usages:
            server = usage["server_key"]
            if server not in creds:
                creds[server] = mc.register_credential(
                    conn, vault, tenant_id=tenant, owner_sub=owner, server_key=server,
                    secret=PAT, expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                    consent_text_version="consent-v1", actor=owner)["id"]
            mc.bind_credential(conn, vault, tenant_id=tenant, workflow_id=workflow_id,
                               usage_id=usage["usage_id"], server_key=server,
                               credential_id=creds[server], actor=owner)
        with conn.cursor() as cur:
            set_published(cur, workflow_id, tenant_id=tenant, actor=owner, source="test")
        conn.commit()
    refresh_published_examples(
        [Published(workflow_id=workflow_id, tenant_id=tenant, version_id=None)], store._conn)


def runs(store, workflow_id: str) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT run_id, tenant_id, inputs_json, parent_run_id, workflow_id "
                  "FROM runs WHERE workflow_id = %s ORDER BY started_at", (workflow_id,))]
