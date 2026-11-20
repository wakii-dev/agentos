#!/usr/bin/env python3
"""Export CI data, objects and images into ONE encrypted relay bundle (spec prod-data-relay).

Runs on the operator Mac, which reaches only NON-PROD: the CI database (read-only), the
CI object store and the dev ECR. Nothing here connects to prod; every endpoint is
classified by ``_mirror_guard`` and anything not ``nonprod`` (upstream public registries
may be read) is refused before the first connection.

    --plan    zone verdicts, per-table rows/size, object count, image list; writes nothing
    --apply   per table ``COPY … TO STDOUT`` into ``db/NNNN.copy`` (binary unless an
              OID-bound type), sequences, ledger, PG major; with ``--source-bucket-env``
              the rows per text-like column holding a ``minio://``/``s3://`` ref to that
              bucket (``db.refs``, same snapshot — the import into another bucket rewrites
              them); every referenced object; every
              image as an OCI layout; the importer + its wheels; manifest + SHA256SUMS;
              then tar | gpg (AES256, passphrase typed, fed through a pipe) into
              ``<out-dir>/agentos-relay-<ts>.tar.gpg`` (0600). The plaintext work dir is
              deleted once the encrypted file exists.

Not exported (``_mirror_catalog.RELAY_EXCLUDED``, listed by ``--plan`` as EXCLUDED): the
tables bound to the source environment's devices — the devices are paired again on prod.

Parts: ``--db`` ``--objects`` ``--images`` (default: all three). Connection strings and
keys come from environment variables NAMED on the command line, never argv. The DB and
object store are reached as today (VPN host or a ``kubectl port-forward`` the operator
opens on ``--source-context``, default the dev EKS context): a loopback endpoint takes the
zone of that context's cluster.

Next: ``scp`` the file to the prod jump, then ``relay_import.py`` from the extracted
bundle (runbook prod-cutover §7 + §12). Delete the file on this Mac after the import.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[1]))

import psycopg  # noqa: E402

import _mirror_catalog as cat  # noqa: E402
import _mirror_copy as cp  # noqa: E402
import _mirror_guard as guard  # noqa: E402
import _relay_bundle as rb  # noqa: E402
import _relay_refs as rr  # noqa: E402
import mirror_config as mcfg  # noqa: E402
from mirror_config import NONPROD, PUBLIC, ConfigError, dsn_from_env, env_value  # noqa: E402

MB = 1024 * 1024
OUT_DIR = mcfg.REPO / "tmp" / "relay"


def _parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--db", action="store_true", help="export the database")
    ap.add_argument("--objects", action="store_true", help="export referenced objects")
    ap.add_argument("--images", action="store_true", help="export images")
    ap.add_argument("--source-context", default=mcfg.EKS_CONTEXT,
                    help="kube context a loopback endpoint forwards to (default dev EKS)")
    ap.add_argument("--kubeconfig", default=None, help="default: the dev EKS kubeconfig")
    ap.add_argument("--source-dsn-env", metavar="NAME", help="env var: CI DB connection string")
    ap.add_argument("--only", default="", help="--db: comma-separated schema.table list")
    ap.add_argument("--source-endpoint-env", metavar="NAME", help="env var: CI S3 endpoint")
    ap.add_argument("--source-region", default=None)
    ap.add_argument("--source-bucket-env", metavar="NAME")
    ap.add_argument("--source-access-key-env", metavar="NAME")
    ap.add_argument("--source-secret-key-env", metavar="NAME")
    ap.add_argument("--no-scan-refs", action="store_true",
                    help="--objects: only key columns, skip the embedded-ref scan")
    ap.add_argument("--image-tag", default="", help="--images: app tag, e.g. dev-<sha12>")
    ap.add_argument("--source-ecr-prefix", default="",
                    help="--images: <dev ECR host>/<path>, e.g. <host>/frt/agentos")
    ap.add_argument("--source-profile", default="agentos-dev", help="AWS profile, dev ECR")
    ap.add_argument("--image-list", default="",
                    help="space/comma separated override of the default image list")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR,
                    help="where the .tar.gpg is written (default tmp/relay)")
    args = ap.parse_args(argv)
    if not (args.db or args.objects or args.images):
        args.db = args.objects = args.images = True
    return args


def _need(args, *names: str) -> None:
    missing = [n for n in names if not getattr(args, n.replace("-", "_"))]
    if missing:
        raise ConfigError("missing " + ", ".join(f"--{n}" for n in missing))


def check_zones(args, *, run=None, table=None) -> dict:
    """Every endpoint of this run must be non-prod — raise before anything connects."""
    target = guard.target_from_args(args.source_context, args.kubeconfig)
    via, cluster = guard.context_zone(target, run=run, table=table)
    guard.require_zone(f"context {target.context} (cluster {cluster.cluster})", via,
                       (NONPROD,))
    out = {"context": target.context, "cluster": cluster.cluster}
    if args.db or args.objects:  # --objects discovers its keys on the same CI DB
        _need(args, "source-dsn-env")
        dsn = dsn_from_env(args.source_dsn_env, what="--source-dsn-env")
        guard.require_zone("the source DB", guard.dsn_zone(dsn, via, table), (NONPROD,))
        out["dsn"] = dsn
    if args.objects:
        _need(args, "source-endpoint-env", "source-bucket-env",
              "source-access-key-env", "source-secret-key-env")
        endpoint = env_value(args.source_endpoint_env, what="--source-endpoint-env")
        guard.require_zone("the source object store", guard.endpoint_zone(
            endpoint, via, table), (NONPROD,))
        out["endpoint"] = endpoint
    if args.images:
        _need(args, "image-tag", "source-ecr-prefix")
        guard.require_zone(f"registry of {args.source_ecr_prefix}",
                           guard.registry_zone(args.source_ecr_prefix, table), (NONPROD,))
        out["images"] = image_list(args)
        for image in out["images"]:
            guard.require_zone(f"image {image.source_ref}",
                               guard.registry_zone(image.source, table), (NONPROD, PUBLIC))
    return out


def image_list(args) -> list[rb.Image]:
    raw = args.image_list.replace(",", " ").split() or list(mcfg.DEFAULT_IMAGES)
    images = [rb.parse_entry(e, args.image_tag, args.source_ecr_prefix) for e in raw]
    names = [i.name for i in images]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise rb.ImageError(f"two images map to the same name: {', '.join(dup)}")
    return images


def _only(raw: str) -> set[str] | None:
    names = {n.strip() for n in raw.split(",") if n.strip()}
    for name in names:
        if "." not in name:
            raise ConfigError(f"--only expects schema.table, got {name!r}")
    return names or None


# ── database ─────────────────────────────────────────────────────────────────

def _dump_one(link: cp.Link, root: Path, rel: str, tp: cat.TablePlan):
    """One attempt: a fresh file each time (a retry never appends to a partial one)."""
    with rb.open_private(root / rel) as fh:
        sink = rb.HashingWriter(fh)
        rows, size = cp.dump_table(link.conn, tp.key, tp.columns, tp.binary, sink)
    return rows, size, sink.hexdigest


def export_db(link: cp.Link, root: Path, only, bucket: str | None = None) -> dict:
    """Every table, sequence and the ledger from ONE snapshot (REPEATABLE READ READ ONLY):
    the bundle is consistent across tables even if a write slips past the CI freeze. A
    dropped connection loses the snapshot, so there is no per-table retry — the export
    fails loud and is re-run whole (about five minutes). ``bucket`` (the source bucket):
    the object-store refs to it are counted in the same snapshot (``refs``)."""
    with link.conn.transaction():
        link.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return _export_db_snapshot(link, root, only, bucket)


def _export_db_snapshot(link: cp.Link, root: Path, only, bucket: str | None) -> dict:
    tables = cat.load_tables(link.conn)
    plan = cat.export_plan(tables, only)
    failing = [f"{cat.label(t.key)}: {t.error}" for t in plan.tables if t.error]
    if failing:
        raise cp.MirrorError("cannot export: " + "; ".join(failing))
    entries, refs, notes = [], [], []
    for i, tp in enumerate(plan.tables, 1):
        name, rel = cat.label(tp.key), f"{rb.DB_DIR}/{i:04d}.copy"
        columns = cat.table_columns(tables[tp.key])
        if [c for c, _ in columns] != tp.columns:
            raise cp.MirrorError(f"{name}: column order of the plan and the catalog differ")
        started = time.monotonic()
        rows, size, digest = _dump_one(link, root, rel, tp)
        entries.append({"table": name, "file": rel, "columns": columns, "rows": rows,
                        "bytes": size, "sha256": digest,
                        "format": "binary" if tp.binary else "text"})
        text_cols = cat.text_like_columns(columns)
        if bucket and text_cols:
            types = dict(text_cols)
            for column, (n_refs, n_notes) in rr.count_refs(link.conn, tp.key, text_cols,
                                                           bucket).items():
                if n_refs:
                    refs.append({"table": name, "column": column, "type": types[column],
                                 "rows": n_refs})
                if n_notes:
                    notes.append({"table": name, "column": column, "rows": n_notes})
        print(f"[{i}/{len(plan.tables)}] {name}: {rows} rows, {size / MB:.1f} MB, "
              f"{time.monotonic() - started:.1f}s", flush=True)
    seqs = cp.sequence_positions(link.conn, cat.load_sequences(link.conn))
    out = {"tables": entries, "only": sorted(only) if only else None,
           "excluded": {cat.label(k): r for k, r in sorted(plan.excluded.items())},
           "sequences": [{"sequence": cat.label(k), "next": v} for k, v in seqs.items()],
           "pg_major": cat.server_major(link.conn),
           "ledger_version": cat.ledger_version(link.conn)}
    if bucket:
        out["refs"] = {"bucket": bucket, "columns": refs, "notes": notes}
        print(f"refs to {bucket}: {sum(r['rows'] for r in refs)} row(s) in {len(refs)} "
              f"column(s)")
        for n in notes:
            print(f"  NOTE {n['table']}.{n['column']}: {n['rows']} row(s) name {bucket!r} "
                  "outside a minio:// / s3:// ref — an import elsewhere does not rewrite them")
    else:
        print("refs: not counted (no --source-bucket-env) — this bundle can be imported "
              "into the bucket of the same name only")
    return out


def plan_db(link: cp.Link, only) -> int:
    plan = cat.export_plan(cat.load_tables(link.conn), only)
    total_rows = total_bytes = failing = 0
    for tp in plan.tables:
        rows, size = cat.table_stats(link.conn, tp.key)
        total_rows, total_bytes = total_rows + rows, total_bytes + size
        note = f"  FAIL {tp.error}" if tp.error else ("" if tp.binary else "  [text]")
        failing += bool(tp.error)
        print(f"  {cat.label(tp.key):48} {rows:>10} {size / MB:>8.1f} MB{note}")
    for key, reason in sorted(plan.excluded.items()):
        print(f"  EXCLUDED  {cat.label(key)} — {reason}")
    print(f"db: {len(plan.tables)} tables, {total_rows} rows, {total_bytes / MB:.0f} MB on "
          f"disk · PG {cat.server_major(link.conn)} · source ledger (latest "
          f"schema_migrations.version) "
          f"{cat.ledger_version(link.conn) or 'NONE'} · {failing} table(s) would FAIL")
    return 1 if failing else 0


# ── objects ──────────────────────────────────────────────────────────────────

def _s3(args, endpoint: str):
    from services.infra.s3_client import get_s3_client_for

    return get_s3_client_for(
        endpoint, env_value(args.source_access_key_env, what="--source-access-key-env"),
        env_value(args.source_secret_key_env, what="--source-secret-key-env"),
        region=args.source_region)


def discover_keys(dsn: str, bucket: str, scan_refs: bool) -> list[str]:
    import _objects_keys as ok

    with psycopg.connect(dsn, autocommit=True, connect_timeout=20,
                         options="-c default_transaction_read_only=on") as conn:
        found = ok.discover(conn, bucket, scan_refs=scan_refs)
    for source, n in sorted(found.rejected.items()):
        print(f"  WARN {source}: {n} value(s) are not valid object keys — skipped")
    for source, n in sorted(found.foreign_bucket.items()):
        print(f"  WARN {source}: {n} ref(s) to another bucket — skipped")
    return sorted(k for _, k in found.objects)


def _fetch_one(client, bucket: str, key: str, root: Path) -> dict:
    tmp = root / rb.OBJECTS_DIR / ".partial"
    with rb.open_private(tmp) as fh:
        sink = rb.HashingWriter(fh)
        client.download_fileobj(bucket, key, sink)
    rel = f"{rb.OBJECTS_DIR}/{sink.hexdigest}"
    tmp.replace(root / rel)
    return {"key": key, "size": sink.size, "sha256": sink.hexdigest, "file": rel}


def export_objects(client, bucket: str, keys, root: Path) -> dict:
    from _objects_keys import _head
    from ci_to_eks_objects import with_retry

    items, missing = [], 0
    for i, key in enumerate(keys, 1):
        if with_retry(lambda key=key: _head(client, bucket, key)) is None:
            missing += 1
            continue
        items.append(with_retry(lambda key=key: _fetch_one(client, bucket, key, root)))
        if i % 50 == 0:
            print(f"  [{i}/{len(keys)}] objects", flush=True)
    total = sum(it["size"] for it in items)
    print(f"objects: {len(items)} exported ({total / MB:.1f} MB) · missing at source "
          f"{missing}" + (" — rows name objects the source no longer has" if missing else ""))
    return {"bucket": bucket, "items": items, "missing_at_source": missing}


# ── images ───────────────────────────────────────────────────────────────────

def export_images(images, root: Path, args, *, crane=None, login=rb.ecr_login) -> list[dict]:
    with rb.auth_dir() as cfg:
        if any(i.kind == "dev" for i in images):
            login(args.source_ecr_prefix.split("/", 1)[0], args.source_profile, cfg)
        crane = crane or rb.Crane(cfg)
        print(f"crane {crane.version()}")
        out = []
        for image in images:
            digest = rb.resolve(image, crane)
            rel = f"{rb.IMAGES_DIR}/{image.name}"
            rb.private_dir(root / rel)
            crane.pull(f"{image.source}@{digest}", str(root / rel))
            out.append({"name": image.name, "tag": image.tag, "digest": digest,
                        "source": image.source_ref, "layout": rel})
            print(f"  image {image.name}:{image.tag} {digest}", flush=True)
    return out


# ── main ─────────────────────────────────────────────────────────────────────

def git_sha(*, run=subprocess.run) -> str:
    proc = run(["git", "-C", str(mcfg.REPO), "rev-parse", "HEAD"], capture_output=True,
               text=True, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else "unknown"


def build(args, zones: dict, root: Path) -> dict:
    manifest = {"format": rb.FORMAT, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "source": {"context": zones["context"], "cluster": zones["cluster"],
                           "git_sha": git_sha()},
                "parts": [p for p in ("db", "objects", "images") if getattr(args, p)]}
    if args.db:
        bucket = rr.check_bucket(env_value(args.source_bucket_env, what="--source-bucket-env"),
                                 "--source-bucket-env") if args.source_bucket_env else None
        link = cp.Link(zones["dsn"], target=False)
        try:
            manifest["db"] = export_db(link, root, _only(args.only), bucket)
        finally:
            link.close()
    if args.objects:
        bucket = env_value(args.source_bucket_env, what="--source-bucket-env")
        keys = discover_keys(zones["dsn"], bucket, not args.no_scan_refs)
        manifest["objects"] = export_objects(_s3(args, zones["endpoint"]), bucket, keys, root)
    if args.images:
        manifest["images"] = export_images(zones["images"], root, args)
    print(f"wheels: {rb.download_wheels(root)} file(s)")
    rb.copy_importer(root, _HERE)
    rb.write_manifest(root, manifest)
    print(f"SHA256SUMS: {rb.write_sums(root)} file(s)")
    return manifest


def run_plan(args, zones: dict) -> int:
    print(f"source context {zones['context']} → cluster {zones['cluster']} (nonprod) ok")
    rc = 0
    if args.db:
        link = cp.Link(zones["dsn"], target=False)
        try:
            rc = plan_db(link, _only(args.only))
        finally:
            link.close()
    if args.objects:
        bucket = env_value(args.source_bucket_env, what="--source-bucket-env")
        print(f"objects: {len(discover_keys(zones['dsn'], bucket, not args.no_scan_refs))} "
              "referenced (sizes read at --apply)")
    for image in zones.get("images", []):
        print(f"  image {image.kind:8} {image.source_ref}{'  pin ' + image.pin if image.pin else ''}")
    return rc


def main(argv=None, *, ask=None) -> int:
    args = _parse(argv)
    secrets = cp.Secrets()
    try:
        zones = check_zones(args)
        secrets = cp.Secrets(zones.get("dsn", ""))
        if args.plan:
            return run_plan(args, zones)
        passphrase = rb.read_passphrase(confirm=True, **({"ask": ask} if ask else {}))
        stamp = time.strftime("%Y%m%dT%H%M%S")
        rb.private_dir(args.out_dir)
        with tempfile.TemporaryDirectory(dir=args.out_dir) as work:
            root = rb.private_dir(Path(work) / f"agentos-relay-{stamp}")
            build(args, zones, root)
            out = args.out_dir / f"agentos-relay-{stamp}.tar.gpg"
            digest = rb.encrypt(root, out, passphrase)
        print(f"bundle {out} ({out.stat().st_size / MB:.1f} MB) sha256 {digest}\n"
              "plaintext work dir removed. Next: scp it to the prod jump, then "
              "relay_import.py --plan (runbook §12); delete it here after the import.")
        return 0
    except (ConfigError, guard.GuardError, rb.BundleError, rb.ImageError,
            cp.MirrorError) as exc:
        print(f"error: {cp.safe_err(exc, secrets)}", file=sys.stderr)
        return 2
    except psycopg.Error as exc:
        print(f"error: {cp.safe_err(exc, secrets)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
