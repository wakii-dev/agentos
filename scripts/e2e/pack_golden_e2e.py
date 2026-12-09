#!/usr/bin/env python3
"""pack_golden_e2e.py — the `pack_goldens` lane of scripts/e2e-local.sh.

Runs the golden of each SHIPPED pack workflow listed in ``fixtures/pack_goldens.json`` through
the env's real ingress, Temporal and the MCP mocks the golden names (rules P3.4, G7). Data-
driven: the next workflow is one row in that file, not a new lane. Per row:

| P | preconditions — a missing one SKIPS the row with the reason, never a silent pass:
|   | every mock server of the golden answers ``/__stats`` from the worker pod; and when a
|   | server the workflow calls forwards the requester's OWN token to a company system
|   | (``mcp_requester_identity.requires_company_identity``: aegis + ``user``), every
|   | requester login carries a company-SSO identity (the hub refuses it otherwise, #1596) |
| S | the workflow's tenant instance — and every hand-off target it names — is published at
|   | the pack's version; if not, the pack is installed through the ONE installer
|   | (``scripts/seed_worker_pack.py`` in the api pod, idempotent, as boot does) and checked
|   | again; still not ⇒ FAIL with the installer's words |
| G | ``workflow_golden_run`` → ``workflow_golden_score`` (``workflow_golden_lane``) ⇒ exit 0 |

The packs belong to their pack owners (the boot / pack-sync install): nothing is retired after.
Exit 0 = every check that ran passed; a skipped row is printed as ``(K skipped: …)``.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(1, str(ROOT))
import device_e2e_lib as L  # noqa: E402
import e2e_target as T  # noqa: E402
import workflow_golden_lane as G  # noqa: E402

ROWS = Path(__file__).resolve().parent / "fixtures" / "pack_goldens.json"
KCTX = ["kubectl", "--context", T.KCTX]
#: Workflow ids are interpolated into read-only SQL: repo data, but checked anyway.
_SAFE_ID = re.compile(r"^[a-z0-9_.-]+$")


class RowError(ValueError):
    """A row (or the pack / golden it names) that cannot be planned — fails loud."""


@dataclass
class Plan:
    workflow_id: str
    golden: Path
    tenant: str
    instance: str
    roles: dict[str, str]               # golden role → demo persona
    requester_roles: list[str]          # roles a case runs as
    mock_servers: dict[str, str]        # server key → mock base url
    company_sso_servers: list[str]      # servers that forward the requester's own token
    needed: dict[str, tuple[str, str]] = field(default_factory=dict)  # instance → (pack, ver)


def load_rows(path: Path = ROWS) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("goldens") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise RowError(f"{path.name}: 'goldens' must be a non-empty list")
    for i, row in enumerate(rows):
        if not (isinstance(row, dict) and isinstance(row.get("golden"), str)
                and isinstance(row.get("workflow_id"), str)):
            raise RowError(f"{path.name} goldens[{i}] needs 'workflow_id' and 'golden'")
    return rows


def _pack_index() -> dict[str, str]:
    """canonical workflow id → shipped pack id (the packs under workforce_seed/packs)."""
    from services.runtime.workforce_seed import available_packs, load_pack, pack_v2

    out: dict[str, str] = {}
    for pack_id in available_packs():
        pack = load_pack(pack_id)
        if pack_v2.pack_kind(pack) == pack_v2.KIND_LIBRARY:
            continue
        for wf in pack_v2.pack_workflows(pack):
            out.setdefault(str(wf["id"]), pack_id)
    return out


def _handoff_targets(definition: dict) -> list[str]:
    targets: list[str] = []
    for step in definition.get("steps") or []:
        params = step.get("params") or {}
        for name in [params.get("target_workflow"), *(params.get("allowed_targets") or [])]:
            if isinstance(name, str) and name and name not in targets:
                targets.append(name)
    return targets


def _workflow(pack: dict, workflow_id: str) -> dict:
    from services.runtime.workforce_seed import pack_v2

    for wf in pack_v2.pack_workflows(pack):
        if wf["id"] == workflow_id:
            return wf
    raise RowError(f"{workflow_id!r} is no workflow of pack {pack.get('pack_id')!r}")


def plan_row(row: dict, *, root: Path = ROOT) -> Plan:
    """Everything the row needs, derived from the golden + its pack — no cluster call."""
    from services.runtime.ai.eval.workflow_golden_data import load_golden, target_workflow_id
    from services.runtime.tools.mcp_requester_identity import requires_company_identity
    from services.runtime.workforce_seed import load_pack, pack_v2

    golden = load_golden(root / row["golden"])
    config = golden.config
    if config.get("workflow_id") != row["workflow_id"]:
        raise RowError(f"{row['golden']} is the golden of {config.get('workflow_id')!r}, "
                       f"the row says {row['workflow_id']!r}")
    pack_id = config.get("pack_id")
    if not pack_id:
        raise RowError(f"{row['golden']}: golden_config.pack_id is required (a shipped pack)")
    pack = load_pack(str(pack_id))
    wf = _workflow(pack, row["workflow_id"])
    tenant = row.get("tenant")
    if not tenant:
        tenants = (pack.get("deployment") or {}).get("workflow_tenants", {}).get(wf["id"]) \
            or pack_v2.deployment_tenants(pack, None)
        if len(tenants) != 1:
            raise RowError(f"{row['workflow_id']}: deployed to {tenants} — the row must name "
                           "'tenant'")
        tenant = tenants[0]
    instance = target_workflow_id(config, tenant)  # fails loud on a tenant outside it
    needed = {instance: (str(pack_id), str(wf.get("version") or ""))}
    index = None
    for target in _handoff_targets(wf.get("definition") or {}):
        index = index if index is not None else _pack_index()
        if target not in index:
            raise RowError(f"{row['workflow_id']}: hand-off target {target!r} is no workflow "
                           "of a shipped pack")
        other = load_pack(index[target])
        other_wf = _workflow(other, target)
        needed[pack_v2.instance_id(target, tenant, pack_v2.is_shared(other))] = (
            index[target], str(other_wf.get("version") or ""))
    servers = {s["server_key"]: s for s in pack.get("mcp_servers") or []}
    mocks = dict(config.get("mock_servers") or {})
    unknown = sorted(set(mocks) - set(servers))
    if unknown:
        raise RowError(f"{row['golden']}: mock_servers {unknown} are not servers of {pack_id}")
    sso = [key for key in sorted(mocks)
           if requires_company_identity(token_strategy=servers[key].get("token_strategy"),
                                        transport=servers[key].get("transport"),
                                        zone=servers[key].get("zone"))]
    requesters = sorted({str(c.get("as_user")) for c in golden.cases if c.get("as_user")})
    bad = [i for i in needed if not _SAFE_ID.match(i)]
    if bad:
        raise RowError(f"unexpected workflow id shape {bad}")
    return Plan(workflow_id=row["workflow_id"], golden=root / row["golden"], tenant=tenant,
                instance=instance, roles=dict(config["users"]), requester_roles=requesters,
                mock_servers=mocks, company_sso_servers=sso, needed=needed)


# ── cluster side ──────────────────────────────────────────────────────────────


def _mock_missing(plan: Plan) -> list[str]:
    from services.runtime.ai.eval.workflow_golden_run import KubectlExecMockControl

    control = KubectlExecMockControl(context=T.KCTX, namespace="agentos")
    missing = []
    for key, base in sorted(plan.mock_servers.items()):
        try:
            control.call("GET", f"{str(base).rstrip('/')}/__stats")
        except Exception as exc:  # noqa: BLE001 — any failure = the mock is not there
            missing.append(f"{key} ({type(exc).__name__}: {str(exc)[-120:]})")
    return missing


def _requesters_without_sso(plan: Plan) -> list[str]:
    from services.runtime.tools.mcp_requester_identity import token_signed_in_via_sso

    without_sso = []
    for role in plan.requester_roles:
        persona = plan.roles[role]
        try:
            token = T.mint_token(persona)
        except SystemExit as exc:
            # The shared CLI helper exits on login errors. Here only this row failed.
            raise RuntimeError(f"SSO check for {role}: {exc}") from exc
        if not token_signed_in_via_sso(token):
            without_sso.append(f"{role}={L.user(persona)}")
    return without_sso


def skip_reason(plan: Plan) -> str:
    missing = _mock_missing(plan)
    if missing:
        return (f"mock chưa có trên env: {'; '.join(missing)} — áp infra/eks/mcp-mocks.yaml "
                "(infra/helm/bootstrap/install-all.sh)")
    if plan.company_sso_servers:
        no_sso = _requesters_without_sso(plan)
        if no_sso:
            return (f"{', '.join(plan.company_sso_servers)} chuyển token của chính người chạy "
                    f"(aegis + user) nhưng {', '.join(no_sso)} không đăng nhập qua SSO công ty "
                    "— hub sẽ từ chối (sso_required); chờ persona SSO trên realm CI (#1596)")
    return ""


def _published(instance: str) -> str:
    """``"<status>|<version>"`` of the instance's current version, ``""`` when absent."""
    return L.sql("SELECT w.status || '|' || COALESCE(wv.version, '') FROM workflows w "
                 "LEFT JOIN workflow_versions wv ON wv.id = w.current_version_id "
                 f"WHERE w.id = '{instance}'")


def _install(pack_id: str) -> str:
    out = subprocess.run([*KCTX, "exec", "-n", "agentos", "deploy/agentos-api", "-c", "api",
                          "--", "python", "scripts/seed_worker_pack.py", "--pack", pack_id],
                         capture_output=True, text=True, timeout=600)
    tail = (out.stdout.strip().splitlines() or [""])[-1][:300]
    return tail if out.returncode == 0 else f"exit {out.returncode}: {out.stderr.strip()[-300:]}"


def ensure_published(plan: Plan, report: L.Report) -> bool:
    ok = True
    for instance, (pack_id, version) in plan.needed.items():
        want = f"published|{version}"
        state, note = _published(instance), "đã có"
        if state != want:
            note = f"trước: {state or 'chưa có'}; cài {pack_id}: {_install(pack_id)}"
            state = _published(instance)
        ok = report.record(f"S {instance} published @ {version}", state == want,
                           f"{state or 'chưa có'} ({note})") and ok
    return ok


def run_row(plan: Plan, report: L.Report) -> None:
    out = ROOT / "tmp" / "workflow-golden" / f"pack-{plan.workflow_id}-{int(time.time())}"
    out.mkdir(parents=True, exist_ok=True)
    users = {role: L.user(persona) for role, persona in plan.roles.items()}
    passed, detail = G.run_and_score(plan.golden, out, users=users, tenant=plan.tenant)
    report.record(f"G {plan.instance} golden ({plan.golden.name}) ⇒ score exit 0",
                  passed, detail)


def main() -> int:
    L._assert_sandbox()
    report, skipped = L.Report(), []
    for row in load_rows():
        L.step(f"{row['workflow_id']} — {row.get('ref', row['golden'])}")
        try:
            plan = plan_row(row)
            reason = skip_reason(plan)
            if reason:
                skipped.append(f"{row['workflow_id']}: {reason}")
                print(f"  {L.YELLOW}[SKIP] {row['workflow_id']} — {reason}{L.RESET}")
                continue
            if ensure_published(plan, report):
                run_row(plan, report)
        except Exception as exc:  # noqa: BLE001 — one row failing must not hide the others
            report.record(f"{row['workflow_id']} chạy tới cuối", False,
                          f"{type(exc).__name__}: {exc}")
    failed = report.failed
    tail = f" ({len(skipped)} skipped: {' | '.join(skipped)})" if skipped else ""
    print(f"\n{len(report.rows) - len(failed)}/{len(report.rows)} checks passed{tail}")
    for row in failed:
        print(f"  FAIL {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
