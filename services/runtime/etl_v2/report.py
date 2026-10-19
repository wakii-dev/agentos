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
) -> dict[str, object]:
    """Assemble the report body. Pure — no I/O, so it is trivially assertable."""
    recon = [r.as_dict() for r in reconciliations]
    failed = [r for r in recon if not r["ok"]]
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
        },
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
                "source_columns_absent": list(r.skipped_columns),
                "status_distribution": r.status_audit,
                "sequence_set_to": r.sequence_set_to,
                "seconds": round(r.seconds, 3),
            }
            for r in results
        ],
        "reconciliation": recon,
        "recording_artifacts": objects.as_dict() if objects else None,
        "verdict": {
            "ok": not failed,
            "failed_entities": [r["entity"] for r in failed],
            # Named so the runbook and the CLI agree on one phrase.
            "certifiable": (not failed) and not dry_run,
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
        "",
        "## Rows moved",
        "",
        "| entity | group | read | inserted | updated | unchanged | s |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for e in body["entities"]:
        lines.append(
            f"| {e['entity']} | {e['group']} | {e['read']} | {e['inserted']} | "
            f"{e['updated']} | {e['unchanged']} | {e['seconds']} |"
        )
    lines += [
        "",
        "## Reconciliation (row count + checksum)",
        "",
        "| entity | source rows | expected keys | destination rows | checksum | ok |",
        "|---|---:|---:|---:|---|---|",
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
            f"{r['destination_rows']} | {checksum} | {'✅' if r['ok'] else '❌'} |"
        )
    problems = [(r["entity"], p) for r in body["reconciliation"] for p in r["problems"]]
    if problems:
        lines += ["", "## Mismatches (cutover blockers)", ""]
        lines += [f"- **{entity}**: {problem}" for entity, problem in problems]
    artifacts = body.get("recording_artifacts")
    if artifacts:
        lines += [
            "",
            "## Recording artifacts",
            "",
            f"- status: **{artifacts['status']}** · keys: {artifacts['keys']} · "
            f"copied: {artifacts['copied']} · already present: "
            f"{artifacts['already_present']} · missing at source: "
            f"{artifacts['missing_at_source']}",
        ]
        if artifacts["reason"]:
            lines.append(f"- note: {artifacts['reason']}")
    return "\n".join(lines) + "\n"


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
