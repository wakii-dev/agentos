#!/usr/bin/env python3
"""Lint worker / library packs before they reach a DB (factory T-3, spec Design §Bộ công cụ).

Offline and deterministic: no DB, no network, no LLM. A pack is judged against the
repo's own sources of truth — the pack contract, the loader, the MCP catalog
(``docs/specs/_tools/dwf_catalog.py``), the MCP tool contracts (through the loader's ``pack_tools``), the
skill library packs on disk, the tenant registry seed. Knows no use case (R-3).

Checks (code → spec Design item):
  schema (1) · loader (2) · approval (3) · mcp_tools / human_only (4, R-11) · guard (5) ·
  intent (6, v2) · golden (7, v2) · secrets (7b) · todo (8) · skill_ref / embedded_skill /
  raw_mcp_call / duplicate_definition (8b, R-19/R-21) · rai (9, v2) · tenants (R-14) ·
  library_ids (§3.2: no use-case id in a shared definition) · conditions (a filter
  condition shape the executor cannot evaluate) · tables / data_flow (S1c: pack tables,
  step inputs + for_each against the definitions) · rule_table (S2c: a pack table read as
  a rule catalogue folds into checks) · tenants also covers a shared tool's tenant-scope
  input (S2c, ``x-agentos-tenant-scope``) · sensitive_attribute (Wave L: a scoring usage
  names no sensitive attribute — data in ``_pack_lint_sensitive.json``) · follow_up
  (Stage 3: a usage of a definition declaring ``spec.provenance.follow_up`` is followed by
  the declared, wired, unguarded steps — ``_pack_lint_follow_up``) · planned_tool / recording
  (S3i-gen: a ``published`` workflow may not call a catalog-PLANNED server nor run a replay
  machine step with no recording — ``_pack_lint_readiness``) · zone (mcp-external-gateway
  T-9: a workflow calling an external-zone tool declares data_purpose + data_classes; the
  internal gateway values (``--gateway-values``) register no external-zone server —
  ``_pack_lint_zone``) · display_label (an MCP server's display_name is a short end-user
  label with no catalog note — ``_pack_lint_labels``, #1661) · ticket_note (a use case's
  ``ticket_note`` hand-off writes no routing / support-team instruction / image value / system name;
  ratchet ``scripts/.ticket-note-baseline.tsv`` — ``_pack_lint_ticket_note``, #2335) · user_text (an
  approval card's title / summary and an evidence image's title / footer / columns show no run id,
  system / field / tool name or zone name; ratchet ``scripts/.user-text-baseline.tsv`` —
  ``_pack_lint_user_text``, #2361) · card_order (an approval field whose choices read another
  card field is listed AFTER it - ``_pack_lint_card_order``, #3104)

Usage:
    python scripts/pack_lint.py services/runtime/workforce_seed/packs/hr-leave-request.json
    python scripts/pack_lint.py <pack>... --library <library-pack.json> --json
    python scripts/pack_lint.py <pack> --rai-checklist <checklist.json>   # override
    python scripts/pack_lint.py <pack> --gateway-values infra/helm/agentos-mcp-gateway/values-local.yaml

RAI (9): an effective L3+ worker passes with its signed record
``docs/governance/rai/<pack_id>.json`` for THIS pack_version (``_pack_lint_rai``).

Exit codes: 0 every pack clean · 1 at least one finding · 2 bad invocation / unreadable file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
for _p in (str(ROOT), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _pack_lint_card_order import check_card_order  # noqa: E402
from _pack_lint_checks import (  # noqa: E402
    Finding, check_conditions, check_human_only, check_library_ids, check_loader, check_schema,
    check_secrets, check_step_shapes, check_tenants, check_todo, resolve_usages, workflow_steps,
)
from _pack_lint_context import LintContext, build_context, load_json  # noqa: E402
from _pack_lint_follow_up import check_follow_ups  # noqa: E402
from _pack_lint_labels import check_display_labels  # noqa: E402
from _pack_lint_readiness import check_readiness  # noqa: E402
from _pack_lint_sensitive import check_sensitive_attributes  # noqa: E402
from _pack_lint_ticket_note import check_ticket_notes  # noqa: E402
from _pack_lint_user_text import check_user_text  # noqa: E402
from _pack_lint_validation import (  # noqa: E402
    check_first_result_width, check_regex, check_table_install_order,
)
from _pack_lint_workflow import (  # noqa: E402
    check_approvals, check_data_flow, check_golden, check_guards, check_handoffs,
    check_intent, check_rai, check_rule_tables, check_tables, check_tool_levels, check_tools,
    pack_tool_index, tenant_scope_findings,
)
from _pack_lint_zone import check_internal_gateway, check_zone  # noqa: E402

from services.runtime.workforce_seed import loader, pack_v2  # noqa: E402

_DOCUMENT_CHECKS = (check_schema, check_loader, check_tenants, check_secrets, check_todo,
                    check_library_ids, check_human_only, check_conditions,
                    check_display_labels, check_ticket_notes, check_user_text)


def lint_pack(pack: dict, ctx: LintContext) -> list[Finding]:
    """Every finding for one pack document (empty list = clean)."""
    if not isinstance(pack, dict):
        return [Finding("schema", "$", "a pack must be a JSON object")]
    findings = check_regex(pack, "$")
    for check in _DOCUMENT_CHECKS:
        findings += check(pack, ctx)
    if pack_v2.pack_kind(pack) == pack_v2.KIND_LIBRARY:
        return _dedupe(findings)
    try:
        workflows = pack_v2.pack_workflows(pack)
    except pack_v2.PackShapeError as exc:
        return _dedupe(findings + [Finding("loader", "$.workflows", str(exc))])
    tools, found = pack_tool_index(pack)
    findings += found + check_tool_levels(tools, ctx) + check_tables(pack, ctx)
    definitions = []
    try:  # hr-12-fptshop-tenant R-2: lint what each tenant instance publishes; the
        # findings keep the canonical path, so a tenant-free finding dedupes to one
        bound = [(i, tenant, wf) for i, canonical in enumerate(workflows)
                 for tenant, wf in pack_v2.tenant_bound_workflows(pack, [canonical])]
        params = pack_v2.tenant_params(pack)
    except pack_v2.PackShapeError as exc:
        return _dedupe(findings + [Finding("loader", "$.deployment", str(exc))])
    scope_values: dict = {}  # tenant → tenant-scope inputs of its bound definitions
    for i, tenant, workflow in bound:
        where = f"$.workflows[{i}]" if "workflows" in pack else "$.workflow"
        findings += check_step_shapes(pack, workflow, ctx, where)
        findings += check_sensitive_attributes(workflow, where)
        findings += check_follow_ups(workflow, ctx, where)
        steps, found = resolve_usages(workflow, ctx, where)
        findings += found + check_handoffs(pack, steps, where, ctx)
        for i_step, (authored, resolved) in enumerate(zip(workflow_steps(workflow), steps)):
            if authored is not resolved:
                findings += check_regex(resolved, f"{where}.resolved_steps[{i_step}]")
        findings += check_data_flow(pack, workflow, steps, where, ctx)
        findings += check_table_install_order(pack, steps, ctx, where)
        findings += check_rule_tables(pack, steps, where)
        try:  # the seed's own validation, on the usages as the seed will resolve them
            loader._validate_workflow(pack, workflow, steps)
            definition = loader.published_definition(pack, workflow, steps)
        except loader.PackValidationError as exc:
            findings.append(Finding("loader", where, str(exc)))
            try:
                definition = loader.published_definition(pack, workflow, steps)
            except loader.PackValidationError:
                continue  # nothing compiles; the loader finding says why
        definitions.append(definition)
        findings += check_first_result_width(definition, where)
        findings += check_readiness(workflow, definition, ctx, where)
        findings += check_tools(pack, workflow, definition, tools, ctx, where,
                                None if tenant is None else scope_values.setdefault(tenant, {}))
        findings += check_approvals(definition, ctx, where,
                                    workflow.get("data_classes"))
        findings += check_card_order(definition, where)
        findings += check_zone(workflow, definition, ctx, where)
        findings += check_guards(definition, ctx, where)
        findings += check_intent(pack, workflow, ctx, where)
        findings += check_golden(pack, workflow, ctx, where)
    findings += tenant_scope_findings(scope_values, params)
    findings += check_rai(pack, definitions, ctx)
    return _dedupe(findings)


def _dedupe(findings: list[Finding]) -> list[Finding]:
    return list(dict.fromkeys(findings))


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("packs", nargs="+", type=Path, help="pack JSON file(s)")
    parser.add_argument("--library", action="append", type=Path, default=[],
                        help="extra library pack(s) skill_ref may resolve against "
                             "(every library pack in workforce_seed/packs is always read)")
    parser.add_argument("--rai-checklist", type=Path,
                        help="override: Responsible AI checklist JSON (10 items) or "
                             "{\"waiver_adr\": \"docs/adr/<file>\"} for an effective L3+ "
                             "worker; default = the signed record "
                             "docs/governance/rai/<pack_id>.json")
    parser.add_argument("--gateway-values", action="append", type=Path, default=[],
                        help="INTERNAL MCP gateway values file(s): refuse any external-zone "
                             "server registered on it (zone check)")
    parser.add_argument("--json", action="store_true", help="machine-readable output (CI)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    try:
        rai = load_json(args.rai_checklist) if args.rai_checklist else None
        docs = [(p, load_json(p)) for p in args.packs]
        gateways = [(p, yaml.safe_load(p.read_text(encoding="utf-8")))
                    for p in args.gateway_values]
    except (OSError, json.JSONDecodeError, yaml.YAMLError) as exc:
        print(f"pack_lint: cannot read input: {exc}", file=sys.stderr)
        return 2
    ctx = build_context(library_paths=list(args.library) + list(args.packs),
                        rai_checklist=rai)
    report = []
    for path, doc in docs:
        found = lint_pack(doc, ctx)
        report.append({"pack": str(path),
                       "pack_id": doc.get("pack_id") if isinstance(doc, dict) else None,
                       "ok": not any(f.blocks for f in found),
                       "findings": [f.as_dict() for f in found]})
    for path, values in gateways:
        found = check_internal_gateway(values, ctx.catalog)
        report.append({"pack": str(path), "pack_id": None, "ok": not found,
                       "findings": [f.as_dict() for f in found]})
    ok = all(r["ok"] for r in report)
    if args.json:
        print(json.dumps({"ok": ok, "packs": report}, ensure_ascii=False, indent=2))
    else:
        for r in report:
            print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['pack']} ({len(r['findings'])} finding(s))")
            for f in r["findings"]:
                flag = "WARNING " if f.get("severity") == "warning" else ""
                print(f"  {flag}[{f['check']}] {f['where']}: {f['message']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
