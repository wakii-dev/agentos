#!/usr/bin/env python3
"""Import a relay bundle into PROD — runs on the prod jump (spec prod-data-relay R-6..R-9).

Runs from the extracted bundle alone (``<bundle>/importer/relay_import.py``) with the
stdlib and the bundled wheels (psycopg, boto3): no ``services.*`` import, no network but
the prod endpoints. Every endpoint must classify as ``prod`` (``_mirror_guard`` zones);
any non-prod or unknown marker is refused. Before the first write: every checksum of
``SHA256SUMS``, then the target catalog (columns + types per table) and migration ledger
must EQUAL the manifest — a difference names the table/column and stops.

    --plan    checks only (checksums, zones, cluster, catalog, ledger, overwrite guard,
              objects/images present); writes nothing
    --apply   per table one transaction: session_replication_role=replica, clear
              (TRUNCATE ONLY / DELETE FROM ONLY when referenced), COPY FROM the file, row
              count = manifest or roll back; with ``--target-bucket`` other than the
              bundle's, in the same transaction the refs on the columns the manifest
              lists are rewritten to it (rows changed = manifest count or roll back);
              sequences = max(manifest position, max+1);
              ANALYZE. Objects uploaded (to ``--target-bucket``, keys unchanged) + read
              back (sha256); images crane push + digest
              read back. Resumable: --skip-done skips tables a previous --apply finished
    --verify  rows per table + sequences + ledger (+ 0 refs left to the bundle's bucket
              on the rewritten columns), every object's sha256, every image
              digest; exit 1 on any difference
    --purge   delete the extracted bundle (+ its .tar.gpg and progress file beside it)

Parts: ``--db`` ``--objects`` ``--images`` (default: the parts the bundle carries; a part
named that the bundle does not carry ⇒ exit 2). The DB is reached through a
``kubectl port-forward`` the operator opens on ``--target-context`` (the DSN must be
loopback); the cluster guard resolves that context and asks for its name (or
``--confirm-target``); a DB/bucket already holding user data is refused unless
``--allow-nonempty-target``. Connection strings and keys come from env vars NAMED here.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import psycopg  # noqa: E402

import _mirror_catalog as cat  # noqa: E402
import _mirror_copy as cp  # noqa: E402
import _mirror_guard as guard  # noqa: E402
import _relay_bundle as rb  # noqa: E402
import _relay_refs as rr  # noqa: E402
from mirror_config import PROD, ConfigError, dsn_from_env, env_value  # noqa: E402

MB = 1024 * 1024
META_SHA256 = guard.META_SHA256


def _parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    for m in ("plan", "apply", "verify", "purge"):
        mode.add_argument(f"--{m}", action="store_true")
    for part in ("db", "objects", "images"):
        ap.add_argument(f"--{part}", action="store_true", help=f"only the {part} part")
    ap.add_argument("--bundle", type=Path, default=_HERE.parent,
                    help="extracted bundle dir (default: the one this script is in)")
    ap.add_argument("--target-context", default=None, help="kube context of the PROD cluster")
    ap.add_argument("--kubeconfig", default=None, help="kubeconfig holding --target-context")
    ap.add_argument("--confirm-target", default=None, metavar="CONTEXT",
                    help="non-interactive confirmation: must equal --target-context")
    ap.add_argument("--allow-nonempty-target", action="store_true",
                    help="write although the target already holds user data (resume)")
    ap.add_argument("--target-dsn-env", metavar="NAME",
                    help="env var: prod PG superuser DSN on the loopback port-forward")
    ap.add_argument("--skip-done", action="store_true", help="--apply: resume")
    ap.add_argument("--progress-file", type=Path, default=None,
                    help="default: <bundle>.progress.json beside the bundle")
    ap.add_argument("--target-endpoint-env", metavar="NAME", help="env var: prod S3 endpoint")
    ap.add_argument("--target-bucket", default="",
                    help="the prod bucket (AGENTOS_S3_BUCKET); objects land there and, when "
                         "it differs from the bundle's bucket, the counted refs are rewritten")
    ap.add_argument("--target-prefix", default="", help="overwrite guard scope in the bucket")
    ap.add_argument("--target-region", default=None)
    ap.add_argument("--target-addressing-style", choices=("auto", "virtual", "path"))
    ap.add_argument("--target-access-key-env", metavar="NAME")
    ap.add_argument("--target-secret-key-env", metavar="NAME")
    ap.add_argument("--target-ecr-prefix", default="", help="PROD_ECR_PREFIX: <host>/<path>")
    ap.add_argument("--target-profile", default="agentos-prod", help="AWS profile, prod ECR")
    args = ap.parse_args(argv)
    args.bundle = args.bundle.resolve()
    args.progress_file = args.progress_file or args.bundle.with_name(
        args.bundle.name + ".progress.json")
    return args


def _need(args, *names: str) -> None:
    missing = [n for n in names if not getattr(args, n.replace("-", "_"))]
    if missing:
        raise ConfigError("missing " + ", ".join(f"--{n}" for n in missing))


PARTS = ("db", "objects", "images")


def resolve_parts(args, manifest: dict) -> None:
    """No part flag ⇒ the manifest's parts. A part named explicitly that the bundle does
    not carry ⇒ :class:`ConfigError` (exit 2), never a silent no-op."""
    carried = set(manifest.get("parts") or [])
    named = [p for p in PARTS if getattr(args, p)]
    missing = [p for p in named if p not in carried]
    if missing:
        raise ConfigError(f"--{', --'.join(missing)} named but the bundle carries only "
                          f"{', '.join(sorted(carried)) or 'nothing'}")
    if not named:
        for part in PARTS:
            setattr(args, part, part in carried)


def check_zones(args, manifest: dict, *, run=None, table=None) -> dict:
    """Every endpoint must be PROD — raise before anything connects or writes."""
    resolve_parts(args, manifest)
    _need(args, "target-context", "kubeconfig")
    target = guard.Target(args.target_context, args.kubeconfig)
    via, cluster = guard.context_zone(target, run=run, table=table)
    guard.require_zone(f"context {target.context} (cluster {cluster.cluster})", via, (PROD,))
    out = {"target": target, "cluster": cluster}
    parts = set(manifest.get("parts") or [])
    if args.db and "db" in parts:
        _need(args, "target-dsn-env")
        dsn = dsn_from_env(args.target_dsn_env, what="--target-dsn-env")
        cp.assert_local_target(dsn)
        guard.require_zone("the target DB", guard.dsn_zone(dsn, via, table), (PROD,))
        out["dsn"] = dsn
    if args.objects and "objects" in parts:
        _need(args, "target-endpoint-env", "target-access-key-env", "target-secret-key-env")
        endpoint = env_value(args.target_endpoint_env, what="--target-endpoint-env")
        guard.require_zone("the target object store",
                           guard.endpoint_zone(endpoint, via, table), (PROD,))
        out["endpoint"] = endpoint
    if args.images and "images" in parts:
        _need(args, "target-ecr-prefix")
        guard.require_zone(f"registry of {args.target_ecr_prefix}",
                           guard.registry_zone(args.target_ecr_prefix, table), (PROD,))
    return out


# ── database ─────────────────────────────────────────────────────────────────

def _key(name: str) -> tuple[str, str]:
    schema, _, table = name.partition(".")
    return (schema, table)


def check_db(conn, db: dict) -> list[str]:
    """Strict catalog + ledger equality; the problems (empty = ok). Read-only."""
    bundle = {t["table"]: t["columns"] for t in db["tables"]}
    problems = cat.schema_mismatches(bundle, cat.load_tables(conn), full=db.get("only") is None)
    have = cat.ledger_version(conn)
    print(f"ledger (latest schema_migrations.version): bundle "
          f"{db.get('ledger_version') or 'NONE'}, target {have or 'NONE'}")
    if have != db.get("ledger_version"):
        problems.append(f"migration ledger: target {have or 'NONE'}, bundle "
                        f"{db.get('ledger_version') or 'NONE'} — deploy the same IMAGE_TAG "
                        "as the source and migrate before importing")
    major = cat.server_major(conn)
    if major != db.get("pg_major"):
        print(f"WARN: bundle PG {db.get('pg_major')} ≠ target PG {major}")
    return problems


def _load_progress(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"tables": {}}


def _save_progress(path: Path, progress: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with rb.open_private(tmp) as fh:
        fh.write(json.dumps(progress, indent=1, sort_keys=True).encode("utf-8"))
    tmp.replace(path)


def _load_one(conn, root: Path, t: dict, key, cols, binary: bool, referenced: bool,
              rewrite: rr.Rewrite | None, refs: list[dict]) -> int:
    """One table. With refs to rewrite, COPY and the UPDATEs share ONE transaction
    (``load_table``'s becomes a savepoint; its ``SET LOCAL session_replication_role``
    holds to the end, so the UPDATE fires no trigger); a count other than the manifest's
    rolls the whole table back."""
    chunks = rb.read_chunks(rb.bundle_path(root, t["file"]))
    if not refs:
        return cp.load_table(conn, key, cols, binary, referenced, chunks, t["rows"])
    with conn.transaction():
        rows = cp.load_table(conn, key, cols, binary, referenced, chunks, t["rows"])
        for ref in refs:
            changed = rr.rewrite_refs(conn, key, ref["column"], ref["type"],
                                      rewrite.source, rewrite.target)
            if changed != ref["rows"]:
                raise cp.MirrorError(f"{t['table']}.{ref['column']}: {changed} ref row(s) "
                                     f"rewritten, bundle counted {ref['rows']} — table "
                                     "rolled back")
    return rows


def import_db(link, root: Path, db: dict, *, skip_done: bool, progress_path: Path,
              rewrite: rr.Rewrite | None = None) -> int:
    referenced = cat.inbound_fk_tables(link.conn)
    progress = _load_progress(progress_path) if skip_done else {"tables": {}}
    todo, done = db["tables"], 0
    bucket = rewrite.target if rewrite else None
    if skip_done:
        rr.check_progress_bucket(progress, todo, bucket)
    for i, t in enumerate(todo, 1):
        name, key = t["table"], _key(t["table"])
        if skip_done and progress["tables"].get(name, {}).get("done"):
            print(f"[{i}/{len(todo)}] {name} — done earlier, skipped")
            continue
        cols, binary = [c for c, _ in t["columns"]], t["format"] == "binary"
        refs = rewrite.columns.get(name, []) if rewrite else []
        started = time.monotonic()
        rows = cp.with_retry(link, name, lambda t=t, key=key, cols=cols, binary=binary,
                             refs=refs: _load_one(link.conn, root, t, key, cols, binary,
                                                  key in referenced, rewrite, refs))
        progress["tables"][name] = {"done": True, "rows": rows,
                                    **({"bucket": bucket} if bucket else {})}
        _save_progress(progress_path, progress)
        done += 1
        print(f"[{i}/{len(todo)}] {name}: {rows} rows, {t['bytes'] / MB:.1f} MB, "
              f"{time.monotonic() - started:.1f}s"
              + (f", refs → {bucket} in {len(refs)} column(s)" if refs else ""), flush=True)
    positions = {_key(s["sequence"]): int(s["next"]) for s in db["sequences"]}
    for line in cp.with_retry(link, "sequences", lambda: cp.apply_sequences(
            link.conn, positions, cat.load_sequences(link.conn))):
        print(f"  {line}")
    cp.with_retry(link, "analyze", lambda: cp.analyze(link.conn, [_key(t["table"])
                                                                 for t in todo]))
    print(f"db: {done} table(s) loaded, {len(todo) - done} skipped, ANALYZE done")
    return 0


def verify_db(conn, db: dict, rewrite: rr.Rewrite | None = None) -> list[str]:
    bad = check_db(conn, db)
    for t in db["tables"]:
        rows, _ = cat.table_stats(conn, _key(t["table"]))
        if rows != t["rows"]:
            bad.append(f"{t['table']}: bundle {t['rows']} rows, target {rows}")
    for name, refs in (rewrite.columns.items() if rewrite else ()):
        for ref in refs:
            left = rr.remaining_refs(conn, _key(name), ref["column"], rewrite.source)
            if left:
                bad.append(f"{name}.{ref['column']}: {left} row(s) still reference "
                           f"bucket {rewrite.source}")
    seqs = cat.load_sequences(conn)
    have = {cat.label(k): v for k, v in cp.sequence_positions(conn, seqs).items()}
    for s in db["sequences"]:
        name, want = s["sequence"], int(s["next"])
        if name not in have:
            bad.append(f"{name}: sequence missing on the target")
        elif have[name] < want:
            bad.append(f"{name}: next value {have[name]} < bundle {want}")
    return bad + cp.check_sequences(conn, seqs)


# ── objects ──────────────────────────────────────────────────────────────────

def s3_client(args, endpoint: str):
    """boto3 directly (the bundle has no ``services.infra.s3_client``); same portable
    checksum settings as that gateway."""
    import boto3
    from botocore.config import Config

    extra = {"s3": {"addressing_style": args.target_addressing_style}} \
        if args.target_addressing_style else {}
    return boto3.client(
        "s3", endpoint_url=endpoint, region_name=args.target_region,
        aws_access_key_id=env_value(args.target_access_key_env, what="--target-access-key-env"),
        aws_secret_access_key=env_value(args.target_secret_key_env,
                                        what="--target-secret-key-env"),
        config=Config(request_checksum_calculation="when_required",
                      response_checksum_validation="when_required",
                      retries={"max_attempts": 5, "mode": "standard"}, **extra))


def _code(exc: BaseException) -> str:
    return str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))


def _head(client, bucket: str, key: str):
    try:
        return client.head_object(Bucket=bucket, Key=key)
    except Exception as exc:  # noqa: BLE001 — only "absent" is an answer, else re-raised
        if _code(exc) in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def read_back(client, bucket: str, key: str) -> str:
    sink = rb.HashingWriter()
    client.download_fileobj(bucket, key, sink)
    return sink.hexdigest


def bucket_exists(client, bucket: str) -> bool:
    try:
        client.head_bucket(Bucket=bucket)
        return True
    except Exception as exc:  # noqa: BLE001 — only "absent" is an answer, else re-raised
        if _code(exc) in ("404", "NoSuchBucket", "NotFound"):
            return False
        raise


def import_objects(client, bucket: str, root: Path, objects: dict, *, apply: bool) -> int:
    """Upload what is missing/different; read back sha256. Returns #objects pending."""
    pending = 0
    for i, it in enumerate(objects["items"], 1):
        head = _head(client, bucket, it["key"])
        meta = (head or {}).get("Metadata") or {}
        if head and head.get("ContentLength") == it["size"] and \
                meta.get(META_SHA256) == it["sha256"]:
            continue
        pending += 1
        if not apply:
            continue
        with rb.bundle_path(root, it["file"]).open("rb") as fh:
            client.upload_fileobj(fh, bucket, it["key"],
                                  ExtraArgs={"Metadata": {META_SHA256: it["sha256"]}})
        if read_back(client, bucket, it["key"]) != it["sha256"]:
            raise rb.BundleError(f"object {i}/{len(objects['items'])}: checksum mismatch "
                                 "after upload")
    return pending


def verify_objects(client, bucket: str, objects: dict) -> int:
    bad = 0
    for it in objects["items"]:
        if _head(client, bucket, it["key"]) is None or \
                read_back(client, bucket, it["key"]) != it["sha256"]:
            bad += 1
    return bad


# ── images ───────────────────────────────────────────────────────────────────

def import_images(args, root: Path, images: list[dict], *, apply: bool, verify: bool = False,
                  crane=None, login=None) -> int:
    """One status line per image. --plan/--apply: raises :class:`rb.ImageError` on the
    first FAIL. --verify: returns the number of images NOT at the manifest digest."""
    bad = 0
    with rb.auth_dir() as cfg:
        (login or rb.ecr_login)(args.target_ecr_prefix.split("/", 1)[0],
                                args.target_profile, cfg)
        crane = crane or rb.Crane(cfg)
        for im in images:
            ref = f"{args.target_ecr_prefix}/{im['name']}:{im['tag']}"
            if verify:
                status = rb.verify_image(ref, im["digest"], crane)
                bad += status != "OK"
            else:
                status = rb.push_verified(str(rb.bundle_path(root, im["layout"])), ref,
                                          im["digest"], crane, apply=apply)
            print(f"  image {im['name']}:{im['tag']} {im['digest']} {status}", flush=True)
    if verify:
        print(f"verify images: {len(images)} checked, {bad} absent/different")
    return bad


# ── modes ────────────────────────────────────────────────────────────────────

def purge(args) -> int:
    root = args.bundle
    if not root.name.startswith("agentos-relay-") or not rb.is_bundle_dir(root):
        raise ConfigError(f"{root} is not an extracted relay bundle — nothing deleted")
    removed = [root]
    shutil.rmtree(root)
    for extra in (root.with_name(root.name + ".tar.gpg"), args.progress_file):
        if extra.exists():
            extra.unlink()
            removed.append(extra)
    print(f"purged {', '.join(str(p) for p in removed)} at {time.strftime('%FT%T%z')}")
    return 0


def _overwrite_guard(args, check) -> int:
    """--apply: a refusal raises (before any write). --plan: reported, exit 1."""
    if args.apply:
        check()
        return 0
    try:
        check()
    except guard.GuardError as exc:
        print(f"  overwrite guard WOULD REFUSE --apply: {exc}")
        return 1
    return 0


def run(args, manifest: dict, zones: dict, *, ask=input, interactive=None) -> int:
    root, writes = args.bundle, args.apply
    resolve_parts(args, manifest)
    rb.check_manifest_paths(root, manifest)
    parts = set(manifest.get("parts") or [])
    rewrite = rr.check_target_bucket(args, manifest)
    target, cluster = zones["target"], zones["cluster"]
    print(f"target context {target.context} → cluster {cluster.cluster} ({cluster.server}): "
          "prod" + ("; --apply asks to type the context name" if writes else ""))
    if writes:
        guard.confirm_target(target, cluster, args.confirm_target, ask=ask,
                             interactive=interactive)
    rc = 0
    if args.db and "db" in parts:
        link = cp.Link(zones["dsn"], target=True)
        try:
            problems = check_db(link.conn, manifest["db"])
            if problems:
                for p in problems:
                    print(f"  MISMATCH  {p}")
                raise cp.MirrorError(f"target schema differs from the bundle "
                                     f"({len(problems)} difference(s)) — nothing written")
            if args.verify:
                bad = verify_db(link.conn, manifest["db"], rewrite)
                for line in bad:
                    print(f"  MISMATCH  {line}")
                print(f"verify db: {len(bad)} mismatch(es)")
                rc |= bool(bad)
            else:
                rc |= _overwrite_guard(args, lambda: guard.check_db_target(
                    target, link.conn, args.allow_nonempty_target))
                print(f"db: catalog + ledger = bundle; {len(manifest['db']['tables'])} tables")
                rr.print_refs(manifest["db"], rewrite)
                if writes:
                    import_db(link, root, manifest["db"], skip_done=args.skip_done,
                              progress_path=args.progress_file, rewrite=rewrite)
        finally:
            link.close()
    if args.objects and "objects" in parts:
        objects = manifest["objects"]
        bucket = args.target_bucket or objects["bucket"]  # keys unchanged (R-4)
        client = s3_client(args, zones["endpoint"])
        if not bucket_exists(client, bucket):
            raise guard.GuardError(f"target bucket {bucket!r} does not exist — DevOps "
                                   "creates it (IaC); the relay never creates buckets")
        if args.verify:
            bad = verify_objects(client, bucket, objects)
            print(f"verify objects: {len(objects['items'])} checked, {bad} missing/different")
            rc |= bool(bad)
        else:
            keys = {it["key"] for it in objects["items"]}
            rc |= _overwrite_guard(args, lambda: guard.check_bucket_target(
                target, client, bucket, args.target_prefix, keys, args.allow_nonempty_target))
            pending = import_objects(client, bucket, root, objects, apply=writes)
            print(f"objects: {len(objects['items'])} in bundle, {pending} "
                  f"{'uploaded + verified' if writes else 'to upload'}")
    if args.images and "images" in parts:
        rc |= bool(import_images(args, root, manifest["images"], apply=writes,
                                 verify=args.verify))
    return rc


def main(argv=None, *, ask=input, interactive=None) -> int:
    args = _parse(argv)
    secrets = cp.Secrets()
    try:
        if args.purge:
            return purge(args)
        manifest = rb.verify(args.bundle)  # every checksum BEFORE anything connects
        print(f"bundle {args.bundle.name}: checksums ok · parts "
              f"{', '.join(manifest.get('parts') or [])} · source "
              f"{manifest['source']['cluster']} @ {manifest['source']['git_sha'][:12]}")
        zones = check_zones(args, manifest)
        secrets = cp.Secrets(zones.get("dsn", ""))
        return run(args, manifest, zones, ask=ask, interactive=interactive)
    except (ConfigError, guard.GuardError, rb.BundleError, rb.ImageError,
            cp.MirrorError) as exc:
        print(f"error: {cp.safe_err(exc, secrets)}", file=sys.stderr)
        return 2
    except psycopg.Error as exc:
        print(f"error: {cp.safe_err(exc, secrets)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
