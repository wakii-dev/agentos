#!/usr/bin/env python3
"""Mirror the CI application database into the dev EKS database (spec dev-env-eks R-10).

B decision 2026-10-30 ("option 2"): a FULL clone — every application table of every
non-system schema, including the vault-encrypted credential rows (the CI vault key is
moved into the EKS bootstrap Secret separately, by the orchestrator; this tool never
touches a key). Temporal's databases are separate databases and are NOT copied.

Runs on the developer Mac — the only machine that reaches BOTH sides (VPN → CI PG;
``kubectl port-forward`` → EKS PG). EKS pods cannot reach CI PG.

    --plan    rows + sizes per table on both sides, column differences; no writes
    --apply   per table: clear target, binary COPY source → target (column
              intersection), then every sequence ≥ max(id) and ANALYZE
    --verify  row counts equal per table + sequences ≥ max(id); exit 1 on mismatch

Connection strings come from environment variables NAMED on the command line
(``--source-dsn-env``, ``--target-dsn-env``) — never argv, never printed. The target
role must be a superuser (``session_replication_role``). Resumable: ``--skip-done``
skips tables a previous ``--apply`` finished (progress file under ``--state-dir``,
default ``tmp/dev-eks/mirror/``); ``--only a.b,c.d`` limits the run to those tables.

Target other than dev EKS (prod-readiness R-9): ``--target-context`` / ``--kubeconfig``
name it; the DSN still has to be the local port-forward. Before ``--apply`` writes, the
cluster guard resolves that context and asks for its name (``--confirm-target`` when
non-interactive), and a target already holding user data is refused unless
``--allow-nonempty-target`` — see ``_mirror_guard``. ``--plan`` prints both results.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import psycopg  # noqa: E402

import _mirror_catalog as cat  # noqa: E402
import _mirror_copy as cp  # noqa: E402
import _mirror_guard as guard  # noqa: E402
from mirror_config import STATE_DIR, ConfigError, dsn_from_env  # noqa: E402

MB = 1024 * 1024

FOLLOW_UP = """
Next steps (orchestrator; export KUBECONFIG={kubeconfig}):
  1. Migrate TWICE (idempotent; the 2nd pass lands tenant augmentation) — the branch
     schema may be ahead of CI's rows:
       kubectl --context {context} -n agentos exec deploy/agentos-api -- \\
         python -m services.runtime.migrate        # run this line twice
  2. Restart api + worker so caches and pools see the new data:
       kubectl --context {context} -n agentos rollout restart \\
         deployment/agentos-api deployment/agentos-worker deployment/agentos-worker-browser
  3. Copy the objects the rows reference: scripts/data/ci_to_eks_objects.py --apply
  4. Verify: this script --verify, then the quick E2E lanes with --target eks.
"""


def _parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    ap.add_argument("--source-dsn-env", required=True, metavar="NAME",
                    help="env var holding the SOURCE (CI) connection string")
    ap.add_argument("--target-dsn-env", required=True, metavar="NAME",
                    help="env var holding the TARGET (EKS, superuser) connection string")
    ap.add_argument("--only", default="", help="comma-separated schema.table list")
    ap.add_argument("--skip-done", action="store_true",
                    help="--apply: skip tables the progress file marks done")
    ap.add_argument("--state-dir", type=Path, default=STATE_DIR,
                    help="local progress/report dir (default tmp/dev-eks/mirror)")
    ap.add_argument("--progress-file", type=Path, default=None,
                    help="default: <state-dir>/progress.json")
    ap.add_argument("--target-context", default=None,
                    help="kube context of the TARGET cluster (default eks-agentos-dev)")
    ap.add_argument("--kubeconfig", default=None,
                    help="kubeconfig holding --target-context (default: the dev EKS one)")
    ap.add_argument("--confirm-target", default=None, metavar="CONTEXT",
                    help="non-interactive confirmation: must equal --target-context")
    ap.add_argument("--allow-nonempty-target", action="store_true",
                    help="write even though the target DB already holds user data")
    args = ap.parse_args(argv)
    args.progress_file = args.progress_file or args.state_dir / "progress.json"
    return args


def guard_db(target: guard.Target, links: cp.Links, allow_nonempty: bool) -> None:
    """Overwrite guard on the opened target (raises :class:`guard.GuardError`)."""
    busy = guard.check_db_target(target, links.dst, allow_nonempty)
    if busy:
        print(f"WARN: target DB already holds user data ({', '.join(busy)}) — "
              + ("dev default" if target.is_dev else "--allow-nonempty-target given")
              + "; it is overwritten")


def plan_guards(target: guard.Target, links: cp.Links) -> None:
    print(guard.describe(target))
    busy = [t for t, has in guard.db_user_data(links.dst).items() if has]
    verdict = ("would REFUSE without --allow-nonempty-target"
               if busy and not target.is_dev else "ok")
    print(f"target user data: {', '.join(busy) or 'none'} — overwrite guard {verdict}")


def _only(raw: str) -> set[str] | None:
    names = {n.strip() for n in raw.split(",") if n.strip()}
    for name in names:
        if "." not in name:
            raise ConfigError(f"--only expects schema.table, got {name!r}")
    return names or None


def _load_progress(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"tables": {}}


def _save_progress(path: Path, progress: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(progress, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def _catalogs(links: cp.Links, only):
    src_tables = cat.load_tables(links.src)
    dst_tables = cat.load_tables(links.dst)
    return cat.build_plan(src_tables, dst_tables, only)


def _print_differences(plan: cat.MirrorPlan) -> int:
    """Print excluded/one-sided tables + per-table notes; returns #tables that fail."""
    for key, reason in sorted(plan.excluded.items()):
        print(f"  EXCLUDED  {cat.label(key)} — {reason}")
    for key in plan.source_only:
        print(f"  WARN      {cat.label(key)} exists on the SOURCE only — not copied "
              "(the branch schema has no such table)")
    for key in plan.target_only:
        print(f"  WARN      {cat.label(key)} exists on the TARGET only — left untouched")
    failing = 0
    for tp in plan.tables:
        for warning in tp.warnings:
            print(f"  WARN      {cat.label(tp.key)}: {warning}")
        if tp.error:
            failing += 1
            print(f"  FAIL      {cat.label(tp.key)}: {tp.error}")
    return failing


def run_plan(links: cp.Links, only) -> int:
    plan = _catalogs(links, only)
    print(f"source PG {cat.server_major(links.src)} · target PG "
          f"{cat.server_major(links.dst)} · {len(plan.tables)} tables to copy")
    total_rows = total_bytes = 0
    print(f"  {'table':48} {'src rows':>10} {'src MB':>8} {'dst rows':>10} {'dst MB':>8}")
    for tp in plan.tables:
        s_rows, s_bytes = cat.table_stats(links.src, tp.key)
        d_rows, d_bytes = cat.table_stats(links.dst, tp.key)
        total_rows, total_bytes = total_rows + s_rows, total_bytes + s_bytes
        fmt = "" if tp.binary else "  [text]"
        print(f"  {cat.label(tp.key):48} {s_rows:>10} {s_bytes / MB:>8.1f} "
              f"{d_rows:>10} {d_bytes / MB:>8.1f}{fmt}")
    failing = _print_differences(plan)
    print(f"total source: {total_rows} rows, {total_bytes / MB:.0f} MB on disk "
          f"(COPY moves less: no indexes); {failing} table(s) would FAIL")
    return 1 if failing else 0


def run_apply(links: cp.Links, only, skip_done: bool, progress_path: Path,
              target: guard.Target | None = None) -> int:
    target = target or guard.target_from_args(None, None)
    plan = _catalogs(links, only)
    src_major, dst_major = cat.server_major(links.src), cat.server_major(links.dst)
    if src_major != dst_major:
        print(f"WARN: source PG {src_major} ≠ target PG {dst_major} (spec: EKS runs CI's "
              "major); binary COPY is portable for these types but parity is not")
    failing = _print_differences(plan)
    progress = _load_progress(progress_path) if skip_done else {"tables": {}}
    progress["started_at"] = progress.get("started_at") or time.strftime("%FT%T%z")
    referenced = cat.inbound_fk_tables(links.dst)
    todo = [tp for tp in plan.tables if not tp.error]
    failed: list[str] = []
    for i, tp in enumerate(todo, 1):
        name = cat.label(tp.key)
        if skip_done and progress["tables"].get(name, {}).get("done"):
            print(f"[{i}/{len(todo)}] {name} — done earlier, skipped")
            continue
        try:
            res = cp.with_retry(links, name, lambda tp=tp: cp.copy_table(
                links, tp, tp.key in referenced))
        except psycopg.Error as exc:
            failed.append(name)
            print(f"[{i}/{len(todo)}] {name} FAILED — {cp.safe_err(exc, links.secrets)}",
                  flush=True)
            progress["tables"][name] = {"done": False}
            _save_progress(progress_path, progress)
            continue
        progress["tables"][name] = {"done": True, "rows": res.rows, "bytes": res.bytes,
                                    "seconds": round(res.seconds, 2)}
        _save_progress(progress_path, progress)
        print(f"[{i}/{len(todo)}] {name}: {res.rows} rows, {res.bytes / MB:.1f} MB, "
              f"{res.seconds:.1f}s", flush=True)
    print("sequences:")
    for line in cp.with_retry(links, "sequences", lambda: cp.reset_sequences(
            links, cat.load_sequences(links.src), cat.load_sequences(links.dst))):
        print(f"  {line}")
    cp.with_retry(links, "analyze", lambda: cp.analyze(links.dst, [t.key for t in todo]))
    print(f"ANALYZE done · copied {len(todo) - len(failed)}/{len(todo)} · "
          f"failed {len(failed) + failing}")
    print(FOLLOW_UP.format(context=target.context, kubeconfig=target.kubeconfig))
    return 1 if failed or failing else 0


def run_verify(links: cp.Links, only) -> int:
    plan = _catalogs(links, only)
    bad = []
    for tp in plan.tables:
        if tp.error:
            bad.append(f"{cat.label(tp.key)}: {tp.error}")
            continue
        s_rows, _ = cat.table_stats(links.src, tp.key)
        d_rows, _ = cat.table_stats(links.dst, tp.key)
        if s_rows != d_rows:
            bad.append(f"{cat.label(tp.key)}: source {s_rows} rows, target {d_rows}")
    bad += cp.check_sequences(links.dst, cat.load_sequences(links.dst))
    for line in bad:
        print(f"  MISMATCH  {line}")
    print(f"verify: {len(plan.tables)} tables, {len(bad)} mismatch(es)"
          + (" — the source is live; re-run --apply --only <table> for drifted tables"
             if bad else ""))
    return 1 if bad else 0


def main(argv=None) -> int:
    args = _parse(argv)
    try:
        only = _only(args.only)
        src = dsn_from_env(args.source_dsn_env, what="--source-dsn-env")
        dst = dsn_from_env(args.target_dsn_env, what="--target-dsn-env")
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    target = guard.target_from_args(args.target_context, args.kubeconfig)
    if args.apply:
        try:  # cluster guard BEFORE connecting: nothing is opened for a refused target
            guard.cluster_guard(target, args.confirm_target)
        except guard.GuardError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    secrets = cp.Secrets(src, dst)
    try:
        links = cp.Links(src, dst)
    except (psycopg.Error, cp.MirrorError) as exc:
        print(f"error: cannot open the connections — {cp.safe_err(exc, secrets)}",
              file=sys.stderr)
        return 2
    try:
        if args.plan:
            plan_guards(target, links)
            return run_plan(links, only)
        if args.apply:
            guard_db(target, links, args.allow_nonempty_target)
            return run_apply(links, only, args.skip_done, args.progress_file, target)
        return run_verify(links, only)
    except guard.GuardError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (psycopg.Error, cp.MirrorError) as exc:
        print(f"error: {cp.safe_err(exc, secrets)}", file=sys.stderr)
        return 1
    finally:
        links.close()


if __name__ == "__main__":
    raise SystemExit(main())
