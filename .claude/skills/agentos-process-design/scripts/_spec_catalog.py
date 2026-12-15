"""Live CI facts for a design: the answer of ``GET /skill-catalog`` (spec skill-catalog-api)
applied to the gaps ``wf_readiness`` found offline (spec agentos-process-design-skill R-7,
R-12).

``wf_readiness`` runs on the repo alone: whether a system is connected, reachable or
credentialed on CI is ``unknown`` to it. The catalog knows, for the tenant of the account
that read it. A gap is RESOLVED only on certain evidence (ROOT: a gate acts only when
certain; the rest stays visible):

* ``<server>.<tool> verified_against`` (the mock fixture was never compared with the real
  system) and ``mcp_endpoints[<server>,<env>]`` — resolved when the catalog of the same
  environment shows the system connected and reachable: skills call it for real there;
* ``mcp_servers[<tenant>,<server>]`` — the same, and only when the catalog is of that tenant;
* ``mcp_credentials[<tenant>,<server>]`` — only when the catalog's caller has the PAT
  (``your_credential == "ok"``) in that tenant;
* anything else (tables, files, env settings, tests …) is never touched.

The skills the design uses that the catalog says are NOT usable become gaps of their own,
one per blocker, owned by who resolves it. Pure: data in, data out.
"""

from __future__ import annotations

import re

_TOOL = re.compile(r"^([A-Za-z0-9_-]+)\.[A-Za-z0-9_]+ verified_against$")
_ENDPOINT = re.compile(r"^mcp_endpoints\[([^,\]]+),([^\]]+)\]$")
_SERVER = re.compile(r"^mcp_servers\[([^,\]]+),([^\]]+)\]$")
_CREDENTIAL = re.compile(r"^mcp_credentials\[([^,\]]+),([^\]]+)\]$")
#: catalog blocker owner → spec owner (``_spec_common.OWNERS`` keys)
OWNER_OF_BLOCKER = {"admin": "admin", "mcp_team": "mcp_team", "user": "user", "agentos": "agentos"}


def _system(catalog: dict, key: str) -> dict | None:
    return next((s for s in catalog.get("systems") or [] if s.get("server_key") == key), None)


def _live(system: dict | None) -> bool:
    return bool(system and system.get("tenant_status") == "connected" and system.get("reachable"))


def resolves(gap: dict, catalog: dict, environment: str | None) -> str | None:
    """Why the catalog closes ``gap`` (one sentence), or ``None`` (module doc)."""
    if gap.get("status") == "ok" or gap.get("layer") not in ("tool", "env"):
        return None
    tenant, subject = catalog.get("tenant_id"), str(gap.get("subject") or "")
    same_env = environment is None or catalog.get("environment") == environment
    if (m := _TOOL.match(subject)) and same_env and _live(_system(catalog, m.group(1))):
        return f"{m.group(1)} đã nối và gọi được trên {catalog.get('environment')}"
    if (
        (m := _ENDPOINT.match(subject))
        and m.group(2) == catalog.get("environment")
        and _live(_system(catalog, m.group(1)))
    ):
        return f"{m.group(1)} gọi được trên {m.group(2)}"
    if (
        (m := _SERVER.match(subject))
        and m.group(1) == tenant
        and _live(_system(catalog, m.group(2)))
    ):
        return f"tenant {tenant} đã nối {m.group(2)}"
    if (m := _CREDENTIAL.match(subject)) and m.group(1) == tenant:
        system = _system(catalog, m.group(2))
        if _live(system) and system.get("your_credential") == "ok":
            return f"tài khoản đọc catalog đã có PAT cho {m.group(2)}"
    return None


def apply(
    rep: dict, catalog: dict | None, *, tenants: list[str], environment: str | None = "ci"
) -> tuple[dict, list[dict], str | None]:
    """``(readiness with resolved gaps marked ok, resolved [{subject, why}], note)``.
    ``note`` says when the catalog's tenant is not one the design runs for: tenant-scoped
    facts are then not applied (system-level ones still are)."""
    if not catalog:
        return rep, [], None
    note = None
    if catalog.get("tenant_id") not in tenants:
        note = (
            f"Catalog đọc bằng tài khoản tenant {catalog.get('tenant_id')}, quy trình chạy "
            f"cho {', '.join(tenants)}: chỉ áp sự thật cấp hệ thống (đã nối, gọi được), "
            "không áp sự thật của tenant."
        )
    resolved, gaps = [], []
    for g in rep.get("gaps") or []:
        why = resolves(g, catalog, environment)
        if why:
            resolved.append({"layer": g["layer"], "subject": g["subject"], "why": why})
            gaps.append({**g, "status": "ok", "evidence": f"catalog CI: {why}"})
        else:
            gaps.append(g)
    return {**rep, "gaps": gaps}, resolved, note


def blocker_gaps(library_ids: list[str], catalog: dict | None, tenants: list[str]) -> list[dict]:
    """A gap per blocker of each skill the design uses that the catalog says is not usable
    (catalog of a tenant the design runs for only — blockers are per tenant and person)."""
    if not catalog or catalog.get("tenant_id") not in tenants:
        return []
    items = {
        s.get("library_id"): s
        for c in catalog.get("categories") or []
        for s in c.get("skills") or []
    }
    out = []
    for lib in dict.fromkeys(library_ids):
        item = items.get(lib)
        for b in (item or {}).get("blockers") or []:
            out.append(
                {
                    "layer": "tool",
                    "status": "missing",
                    "owner": OWNER_OF_BLOCKER.get(b.get("owner"), "agentos"),
                    "step": None,
                    "subject": f"{lib}: {b.get('code')}",
                    "evidence": f"catalog CI: {b.get('message')}",
                    "fix_hint": b.get("message") or "",
                }
            )
    return out


__all__ = ["OWNER_OF_BLOCKER", "apply", "blocker_gaps", "resolves"]
