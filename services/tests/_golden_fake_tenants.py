"""The tenant each golden case runs in (#2559) — ONE field, read in one place.

The runtime decides a run's tenant from the run (``runs.tenant_id``); the golden engine takes it
from the case (``case["tenant"]``), never derives it. ``run_golden`` takes ONE tenant per file, so
a golden whose cases run in different tenants is replayed once per tenant (``run_golden_by_tenant``),
each on that tenant's own compiled instances. Re-exported by ``_golden_fake_engine``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def golden_case_tenant(case: dict, config: dict, default: str | None = None) -> str | None:
    """The tenant ONE golden case runs in — the engine's run tenant and nothing else (#2559).

    An explicit ``case["tenant"]`` wins; else the tenant instance named by
    ``golden_config.workflow_id`` (``<id>.<tenant>``); else ``default`` (the caller's run
    tenant). One source for the field: every replay reads it here."""
    if case.get("tenant"):
        return str(case["tenant"])
    wf_id = str(config.get("workflow_id") or "")
    return wf_id.rsplit(".", 1)[1] if "." in wf_id else default


def golden_tenant_groups(lines: list[str]) -> dict[str, list[str]]:
    """``{tenant: [header, *case lines]}`` — a golden whose cases run in different tenants is
    replayed once per tenant (``run_golden`` takes ONE tenant per file). The header names the
    canonical workflow so the runner picks that tenant's instance."""
    lines = [ln for ln in lines if ln.strip()]
    config = json.loads(lines[0])["golden_config"]
    groups: dict[str, list[str]] = {}
    for line in lines[1:]:
        tenant = golden_case_tenant(json.loads(line), config)
        if not tenant:
            raise ValueError(f"case {json.loads(line)['id']!r} has no tenant")
        groups.setdefault(tenant, []).append(line)
    wf_id = str(config["workflow_id"])
    bare = wf_id.rsplit(".", 1)[0] if "." in wf_id else wf_id  # the runner adds the tenant
    out = {}
    for tenant, group in groups.items():
        header = json.dumps({"golden_config": {**config, "workflow_id": bare}}, ensure_ascii=False)
        out[tenant] = [header, *group]
    return out


def run_golden_by_tenant(lines: list[str], workdir: Path, pack: dict, **engine_kw: Any
                         ) -> dict[str, tuple[int, dict, Any]]:
    """``{tenant: run_golden(...)}`` of ``lines`` (header + cases), each tenant's cases on that
    tenant's own compiled instances."""
    from services.tests import _golden_fake_engine as engine  # re-exports this module

    results = {}
    for tenant, group in golden_tenant_groups(lines).items():
        path = Path(workdir) / f"golden_{tenant}" / "golden.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(group) + "\n", encoding="utf-8")
        results[tenant] = engine.run_golden(
            path, path.parent / "out", engine.compile_workflows(pack, tenant), tenant=tenant,
            **engine_kw)
    return results


def assert_cases_run_in(cases: list[dict], tenant: str | None) -> None:
    """A case that names its own ``tenant`` must run in it: a replay whose tenant differs fails."""
    for case in cases:
        if tenant and case.get("tenant") and case["tenant"] != tenant:
            raise AssertionError(f"case {case['id']!r} runs in tenant {case['tenant']!r}, "
                                 f"not {tenant!r} — replay it with run_golden_by_tenant")


def assert_all_strict(results: dict[str, tuple[int, dict, Any]]) -> None:
    """Every tenant group scored strict 1.0 with no unapproved write."""
    for tenant, (rc, scores, _) in results.items():
        assert rc == 0, (tenant, [c for c in scores["cases"] if not c["strict"]])
        assert scores["metrics"]["decision_strict"] == 1.0
        assert scores["metrics"]["unapproved_writes"] == 0


