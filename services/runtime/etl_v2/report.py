"""The reconciliation report — a cutover's durable evidence (ADR-0069 §5.4).

Every pass writes one JSON file (machine-checkable, diffable between waves) and one
Markdown file (what the approver signs). The report is written **even when the pass
fails** — a failed cutover attempt is exactly the thing you want a record of.
"""
from __future__ import annotations

import datetime as _dt
import json
import pathlib


def _slug(moment: _dt.datetime) -> str:
    """Filename stamp with microseconds.

    Second precision was not enough: two passes started within the same second (a
    re-run that writes nothing is fast) and the second report silently overwrote the
    first. Cutover evidence that can erase the previous attempt is not evidence.
    """
    return moment.strftime("%Y%m%dT%H%M%S_%fZ")


def build(
    *,
    started_at: _dt.datetime,
    finished_at: _dt.datetime,
    groups: tuple[str, ...],
    window_days: int,
    cutoff: _dt.datetime,
    dry_run: bool,
    incremental: bool,
    role: dict[str, object],
    results,
    reconciliations,
    objects,
    coverage=None,
    tenant_gate=None,
    tenant_homes=None,
    workflow_scope=None,
    retire_missing: bool = False,
    aborted: dict | None = None,
    collisions=(),
) -> dict[str, object]:
    """Assemble the report body. Pure — no I/O, so it is trivially assertable.

    ``collisions``: the natural-key collisions a dry run collected. They fail the
    verdict here too, so the written report can never say PASS for a pass the job
    then refuses (T-22 pass 3).
    """
    recon = [r.as_dict() for r in reconciliations]
    failed = [r for r in recon if not r["ok"]]
    failed_entities = [r["entity"] for r in failed] + ([aborted["entity"]] if aborted else [])
    collisions = list(collisions)
    if collisions:
        failed_entities.append("natural-key collisions")
    return {
        "report": "etl-v2-to-v3",
        "adr": "ADR-0069 §4.2",
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "seconds": round((finished_at - started_at).total_seconds(), 3),
        "mode": {
            "dry_run": dry_run,
            "incremental": incremental,
            "groups": list(groups),
            "run_window_days": window_days,
            "shift_cutoff": cutoff.isoformat(),
            "retire_missing": retire_missing,
        },
        # R-25: what the plan deliberately does NOT move, for the approver to sign.
        "coverage": coverage.as_dict() if coverage else None,
        "tenant_gate": tenant_gate.as_dict() if tenant_gate else None,
        # TD-1202: home tenant of tenant-less v2 rows; several tenants ⇒ head office, named.
        "tenant_homes": tenant_homes.as_dict() if tenant_homes else None,
        # TD-1206: which v2 workflows crossed (one converter) and which were dropped, why.
        "workflow_scope": workflow_scope,
        "destination_connection": role,
        "entities": [
            {
                "entity": r.entity,
                "group": r.group,
                "source_table": r.src_table,
                "destination_table": r.dst_table,
                "read": r.read,
                "folded_onto_existing_key": r.folded,
                "inserted": r.inserted,
                "updated": r.updated,
                "unchanged": r.unchanged,
                "adopted_v3_rows": r.adopted,
                "succeeded_vanished_v2_ids": r.succeeded,
                "rekeyed_by_natural_key": r.rekeyed,
                "dangling_in_source_skipped": r.dangling_in_source,
                # WARNING, not a failure: v3 requires a value v2 lacks (``required``).
                "skipped_v3_requirement": r.excluded_by_requirement,
                "retired": r.retired,
                "source_columns_absent": list(r.skipped_columns),
                "status_distribution": r.status_audit,
                "new_ids": r.new_ids,
                "unresolved_refs_set_null": r.unresolved_refs,
                "seconds": round(r.seconds, 3),
            }
            for r in results
        ],
        "reconciliation": recon,
        "objects": objects.as_dict() if objects else None,
        # The pass stopped mid-way: which entity, which error (ids/counts only).
        "aborted": aborted,
        "natural_key_collisions": collisions,
        "verdict": {
            "ok": not failed_entities,
            "failed_entities": failed_entities,
            # Named so the runbook and the CLI agree on one phrase.
            "certifiable": (not failed_entities) and not dry_run,
        },
    }


def render_markdown(body: dict[str, object]) -> str:
    """Human-signable summary. Mirrors the JSON; never adds a claim the JSON lacks."""
    mode = body["mode"]
    verdict = body["verdict"]
    lines = [
        "# ETL v2 → v3 — reconciliation report",
        "",
        f"- Started: `{body['started_at']}` · finished: `{body['finished_at']}` "
        f"({body['seconds']}s)",
        f"- Mode: {'DRY RUN (nothing written)' if mode['dry_run'] else 'WRITE'}"
        f"{' · incremental (watermark)' if mode['incremental'] else ' · full pass'}",
        f"- Groups: `{', '.join(mode['groups'])}` · shift window: "
        f"{mode['run_window_days']} days (cutoff `{mode['shift_cutoff']}`)",
        f"- Destination role: `{body['destination_connection'].get('role')}` "
        f"(bypasses RLS: {body['destination_connection'].get('bypasses_rls')})",
        f"- **Verdict: {'PASS' if verdict['ok'] else 'FAIL'}**"
        + ("" if verdict["ok"] else f" — failed: {', '.join(verdict['failed_entities'])}"),
        *([f"- **ABORTED at `{body['aborted']['entity']}`**: "
           f"{body['aborted']['error']} {body['aborted']['detail']}".rstrip()]
          if body.get("aborted") else []),
        "",
        "## Rows moved",
        "",
        "| entity | group | read | inserted | updated | unchanged | "
        "skipped: parent gone from v2 | s |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for e in body["entities"]:
        dangling = e.get("dangling_in_source_skipped") or {}
        lines.append(
            f"| {e['entity']} | {e['group']} | {e['read']} | {e['inserted']} | "
            f"{e['updated']} | {e['unchanged']} | "
            f"{sum(dangling.values())}{f' {dangling}' if dangling else ''} | "
            f"{e['seconds']} |"
        )
    skipped = [(e["entity"], e.get("skipped_v3_requirement") or {}) for e in body["entities"]]
    skipped = [(entity, counts) for entity, counts in skipped if counts]
    if skipped:
        lines += ["", "## Warnings — rows skipped: v3 requires a value v2 does not hold", "",
                  "Not migrated, never invented; re-create them in v3 (e.g. a category "
                  "with its owning department).", ""]
        lines += [f"- **{entity}**: {sum(c.values())} {c}" for entity, c in skipped]
    lines += [
        "",
        "## Reconciliation (row count + checksum)",
        "",
        "| entity | source rows | expected keys | destination rows | checksum | "
        "left window | retired | missing in v2 | parent gone from v2 | ok |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|---|",
    ]
    for r in body["reconciliation"]:
        if not r["compared"]:
            checksum = "not compared (dry run)"
        elif r["expected_checksum"] == r["actual_checksum"]:
            checksum = f"`{r['expected_checksum'][:16]}…` match"
        else:
            checksum = (
                f"expected `{r['expected_checksum'][:16]}…` ≠ "
                f"actual `{r['actual_checksum'][:16]}…`"
            )
        lines.append(
            f"| {r['entity']} | {r['source_rows']} | {r['expected_keys']} | "
            f"{r['destination_rows']} | {checksum} | {r['out_of_window']} | "
            f"{r['retired']} | {r['missing_at_source']} | {r.get('dangling_in_source', 0)} | "
            f"{'✅' if r['ok'] else '❌'} |"
        )
    if body.get("natural_key_collisions"):
        lines += ["", "## Natural-key collisions (dry run — the write pass would stop)", ""]
        lines += [f"- {c}" for c in body["natural_key_collisions"]]
    problems = [(r["entity"], p) for r in body["reconciliation"] for p in r["problems"]]
    if problems:
        lines += ["", "## Mismatches (cutover blockers)", ""]
        lines += [f"- **{entity}**: {problem}" for entity, problem in problems]
    lines += _coverage_lines(body)
    artifacts = body.get("objects")
    if artifacts:
        lines += [
            "",
            "## Object-store copies (recordings, KB files)",
            "",
            f"- status: **{artifacts['status']}** · keys: {artifacts['keys']} · "
            f"copied: {artifacts['copied']} · already present: "
            f"{artifacts['already_present']} · missing at source: "
            f"{artifacts['missing_at_source']}",
        ]
        if artifacts["reason"]:
            lines.append(f"- note: {artifacts['reason']}")
    return "\n".join(lines) + "\n"


def _coverage_lines(body: dict[str, object]) -> list[str]:
    cov = body.get("coverage") or {}
    gate = body.get("tenant_gate") or {}
    lines: list[str] = []
    if gate.get("checked"):
        lines += ["", f"- Tenant gate (R-29): passed for `{', '.join(gate['tenants'])}`"]
    lines += _tenant_home_lines(body.get("tenant_homes") or {})
    lines += _workflow_scope_lines(body.get("workflow_scope") or {})
    dropped = cov.get("dropped_columns") or {}
    skipped = cov.get("not_migrated") or {}
    if dropped or skipped:
        lines += ["", "## Not moved, by decision (R-25)", ""]
        lines += [f"- column `{c}` — {why}" for c, why in dropped.items()]
        lines += [
            f"- table `{t}` ({v['source_rows']} source rows) — {v['reason']}"
            for t, v in skipped.items()
        ]
    return lines


def _workflow_scope_lines(scope: dict[str, object]) -> list[str]:
    if not scope:
        return []
    dropped = scope.get("dropped") or {}
    lines = ["", "## v2 workflows through the v2_import converter (TD-1206)", "",
             f"- crossed: **{len(scope['kept_workflows'])}** "
             f"({', '.join(f'`{w}`' for w in scope['kept_workflows'])}) · versions: "
             f"{scope['kept_versions']} · dropped workflows: **{len(dropped)}** · dropped "
             f"versions: {len(scope.get('dropped_versions') or {})}"]
    for vid, label in (scope.get("renumbered_versions") or {}).items():
        lines.append(f"- version `{vid}` appended as `{label}` (its v2 label is taken in v3)")
    if scope.get("kept_ids_already_in_v3"):
        lines.append("- crossed ids already present in v3 (updated in place): "
                     + ", ".join(f"`{w}`" for w in scope["kept_ids_already_in_v3"]))
    lines += [f"- dropped `{wid}` — {d['status']}: {d['reason']}"
              + (f" ({d['problems']})" if d.get("problems") else "")
              for wid, d in dropped.items()]
    lines += [f"- dropped version `{vid}` — {why}"
              for vid, why in (scope.get("dropped_versions") or {}).items()]
    return lines


def _tenant_home_lines(homes: dict[str, object]) -> list[str]:
    entities = homes.get("entities") or {}
    if not entities:
        return []
    office = homes["head_office"]
    lines = ["", "## Home tenant of tenant-less v2 rows (TD-1202)", "",
             f"| entity | from the using workflows | unused → `{office}` | several tenants → `{office}` |",
             "|---|---:|---:|---:|"]
    for entity, e in entities.items():
        lines.append(f"| {entity} | {e['from_usage']} | {e['head_office_unused']} | "
                     f"{len(e['ambiguous'])} |")
    for entity, e in entities.items():
        lines += [f"- {entity} `{rid}` is used by `{', '.join(ts)}` → `{office}`"
                  for rid, ts in e["ambiguous"].items()]
    return lines


def write(body: dict[str, object], directory: str) -> tuple[str, str]:
    """Persist the report pair. Returns ``(json path, markdown path)``."""
    target = pathlib.Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    stamp = _slug(_dt.datetime.fromisoformat(str(body["started_at"])))
    suffix = "dry-run" if body["mode"]["dry_run"] else "write"
    json_path = target / f"etl-{stamp}-{suffix}.json"
    md_path = target / f"etl-{stamp}-{suffix}.md"
    json_path.write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown(body), encoding="utf-8")
    return str(json_path), str(md_path)


__all__ = ["build", "render_markdown", "write"]
