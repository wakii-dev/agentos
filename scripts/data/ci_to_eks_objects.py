#!/usr/bin/env python3
"""Copy the S3 objects the mirrored rows reference: CI object store → dev EKS MinIO.

Companion of ``ci_to_eks_mirror.py`` (spec dev-env-eks R-10). The object set is read
from a database (``--keys-dsn-env``; normally the EKS DB right after the row mirror, so
CI is only touched for the bytes) — see ``_objects_keys`` for the discovery rules.

    --plan    discovered keys per column, present / to copy / missing at source
    --apply   copy what is missing or different (size + source ETag), verify each
              upload's SHA-256 by reading it back
    --verify  every discovered key present at the destination with the same size;
              exit 1 otherwise

Source = endpoint/bucket/keys from env vars NAMED on the command line. Destination =
the EKS MinIO through a ``kubectl --context eks-agentos-dev port-forward`` this script
starts on 127.0.0.1 and stops on exit (or ``--target-endpoint-env`` for an endpoint you
forwarded yourself). Nothing secret is printed; keys are counted, not listed.
"""
from __future__ import annotations

import argparse
import hashlib
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[1]))

import _objects_keys as ok  # noqa: E402
from mirror_config import (  # noqa: E402
    EKS_CONTEXT,
    ConfigError,
    dsn_from_env,
    env_value,
    kubectl_env,
)

MB = 1024 * 1024
META_SHA256 = "mirror-sha256"


def _parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    ap.add_argument("--keys-dsn-env", required=True, metavar="NAME",
                    help="env var: DB whose rows name the objects (EKS after the mirror)")
    ap.add_argument("--source-endpoint-env", required=True, metavar="NAME")
    ap.add_argument("--source-bucket-env", required=True, metavar="NAME")
    ap.add_argument("--source-access-key-env", required=True, metavar="NAME")
    ap.add_argument("--source-secret-key-env", required=True, metavar="NAME")
    ap.add_argument("--target-access-key-env", required=True, metavar="NAME")
    ap.add_argument("--target-secret-key-env", required=True, metavar="NAME")
    ap.add_argument("--target-bucket", default="",
                    help="EKS bucket (default: the SOURCE bucket name — refs stored in the "
                         "rows name it, so EKS must serve the same bucket)")
    ap.add_argument("--target-endpoint-env", default="", metavar="NAME",
                    help="use this endpoint instead of starting a port-forward")
    ap.add_argument("--local-port", type=int, default=19000)
    ap.add_argument("--no-scan-refs", action="store_true",
                    help="only key columns, skip the embedded-ref scan")
    return ap.parse_args(argv)


def _wait_port(port: int, proc, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("kubectl port-forward exited (context / svc/minio?)")
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.5)
    raise RuntimeError(f"port-forward to MinIO not ready on 127.0.0.1:{port}")


@contextmanager
def minio_forward(port: int):
    """``kubectl port-forward svc/minio`` on the dev EKS cluster ONLY (named context)."""
    if port in (80, 443, 8080, 8443, 9000):
        raise ConfigError(f"--local-port {port} is reserved (kind / v2 / local MinIO)")
    env = kubectl_env()
    proc = subprocess.Popen(
        ["kubectl", "--context", EKS_CONTEXT, "-n", "agentos-infra", "port-forward",
         "--address", "127.0.0.1", "svc/minio", f"{port}:9000"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_port(port, proc)
        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _client(endpoint: str, access: str, secret: str):
    from services.infra.s3_client import get_s3_client_for

    return get_s3_client_for(endpoint, access, secret)


def _ensure_bucket(client, bucket: str) -> None:
    try:
        client.head_bucket(Bucket=bucket)
    except Exception:  # noqa: BLE001 — absent ⇒ create; a real error resurfaces below
        client.create_bucket(Bucket=bucket)


def copy_one(src, src_bucket: str, dst, dst_bucket: str, key: str) -> int:
    head = src.head_object(Bucket=src_bucket, Key=key)
    body = src.get_object(Bucket=src_bucket, Key=key)["Body"].read()
    digest = hashlib.sha256(body).hexdigest()
    extra = {"ContentType": head["ContentType"]} if head.get("ContentType") else {}
    dst.put_object(Bucket=dst_bucket, Key=key, Body=body, **extra,
                   Metadata={META_SHA256: digest,
                             ok.META_SOURCE_ETAG: head.get("ETag") or ""})
    back = dst.get_object(Bucket=dst_bucket, Key=key)["Body"].read()
    if hashlib.sha256(back).hexdigest() != digest:
        raise RuntimeError("checksum mismatch after upload")
    return len(body)


def with_retry(fn, *, attempts: int = 5, sleep=time.sleep):
    import random

    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception:  # noqa: BLE001 — network/S3 errors are retried, then re-raised
            if attempt == attempts:
                raise
            sleep(random.uniform(0, min(60.0, 2.0 * 2 ** attempt)))
    raise AssertionError("unreachable")


def report_discovery(found: ok.Discovery) -> None:
    print(f"key columns: {', '.join(found.key_columns) or '(none)'}")
    for source, n in sorted(found.per_source.items()):
        print(f"  {source}: {n} key(s)")
    for source, n in sorted(found.rejected.items()):
        print(f"  WARN {source}: {n} value(s) are not valid object keys — skipped")
    for source, n in sorted(found.foreign_bucket.items()):
        print(f"  WARN {source}: {n} ref(s) to another bucket — skipped")
    print(f"unique objects referenced: {len(found.objects)}")


def run(args, src, src_bucket: str, dst, dst_bucket: str, found: ok.Discovery) -> int:
    keys = {k for _, k in found.objects}
    plan = ok.plan_objects(keys, src, src_bucket, dst, dst_bucket)
    print(f"present {plan.present} · to copy {len(plan.copy)} "
          f"({plan.bytes_to_copy / MB:.1f} MB) · missing at source {plan.missing_at_source}")
    if args.plan:
        return 0
    if args.verify:
        ok_ = not plan.copy
        print("verify: " + ("all referenced objects present" if ok_ else
                            f"{len(plan.copy)} object(s) missing or different"))
        return 0 if ok_ else 1
    _ensure_bucket(dst, dst_bucket)
    failed = done = moved = 0
    for i, (key, _size) in enumerate(plan.copy, 1):
        try:
            moved += with_retry(lambda key=key: copy_one(src, src_bucket, dst, dst_bucket, key))
            done += 1
        except Exception as exc:  # noqa: BLE001 — counted + reported, run continues
            failed += 1
            print(f"  [{i}/{len(plan.copy)}] FAILED ({type(exc).__name__})", flush=True)
        if i % 50 == 0:
            print(f"  [{i}/{len(plan.copy)}] {moved / MB:.1f} MB", flush=True)
    print(f"copied {done} ({moved / MB:.1f} MB) · failed {failed}")
    return 1 if failed else 0


def main(argv=None) -> int:
    args = _parse(argv)
    try:
        keys_dsn = dsn_from_env(args.keys_dsn_env, what="--keys-dsn-env")
        s_end = env_value(args.source_endpoint_env, what="--source-endpoint-env")
        s_bucket = env_value(args.source_bucket_env, what="--source-bucket-env")
        s_acc = env_value(args.source_access_key_env, what="--source-access-key-env")
        s_sec = env_value(args.source_secret_key_env, what="--source-secret-key-env")
        t_acc = env_value(args.target_access_key_env, what="--target-access-key-env")
        t_sec = env_value(args.target_secret_key_env, what="--target-secret-key-env")
        t_end = (env_value(args.target_endpoint_env, what="--target-endpoint-env")
                 if args.target_endpoint_env else "")
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    import psycopg

    dst_bucket = args.target_bucket or s_bucket
    try:
        with psycopg.connect(keys_dsn, autocommit=True, connect_timeout=20,
                             options="-c default_transaction_read_only=on") as conn:
            found = ok.discover(conn, s_bucket, scan_refs=not args.no_scan_refs)
    except psycopg.Error as exc:
        print(f"error: key discovery failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    report_discovery(found)
    src = _client(s_end, s_acc, s_sec)
    if t_end:
        return run(args, src, s_bucket, _client(t_end, t_acc, t_sec), dst_bucket, found)
    with minio_forward(args.local_port) as endpoint:
        return run(args, src, s_bucket, _client(endpoint, t_acc, t_sec), dst_bucket, found)


if __name__ == "__main__":
    raise SystemExit(main())
