#!/usr/bin/env python3
"""Copy the S3 objects the mirrored rows reference: CI object store → dev EKS MinIO.

Companion of ``ci_to_eks_mirror.py`` (spec dev-env-eks R-10). The object set is read
from a database (``--keys-dsn-env``; normally the EKS DB right after the row mirror, so
CI is only touched for the bytes) — see ``_objects_keys`` for the discovery rules.

    --plan    discovered keys per column, present / to copy / missing at source
    --apply   copy what is missing or different (size + source ETag), streamed through a
              temp file (multipart upload, never a whole object in memory), verify each
              upload's SHA-256 by streaming it back. Resumable: a re-run skips objects
              already copied (same size + remembered source ETag)
    --verify  every discovered key present at the destination with the same size;
              exit 1 otherwise

Source = bucket/keys from env vars NAMED on the command line, endpoint from
``--source-endpoint-env`` or — when omitted — the dev EKS MinIO through a port-forward
(dev → prod copies). Destination = ``--target-endpoint-env`` or the MinIO of
``--target-context`` (default eks-agentos-dev) through a ``kubectl port-forward`` this
script starts on 127.0.0.1 and stops on exit. ``--source-region`` / ``--target-region``
feed ``get_s3_client_for``. A missing target bucket fails loud unless ``--create-bucket``.
A non-dev target is gated by the cluster + overwrite guards of ``_mirror_guard``.
Nothing secret is printed; keys are counted, not listed.
"""
from __future__ import annotations

import argparse
import hashlib
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[1]))

import _mirror_guard as guard  # noqa: E402
import _objects_keys as ok  # noqa: E402
from mirror_config import (  # noqa: E402
    EKS_CONTEXT,
    ConfigError,
    dsn_from_env,
    env_value,
    kubectl_env,
)

MB = 1024 * 1024
META_SHA256 = guard.META_SHA256
#: Upload/download through boto3's managed transfer: multipart above 8 MiB, bounded RAM.
CHUNK = 8 * MB


def _parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    ap.add_argument("--keys-dsn-env", required=True, metavar="NAME",
                    help="env var: DB whose rows name the objects (EKS after the mirror)")
    ap.add_argument("--source-endpoint-env", default="", metavar="NAME",
                    help="source endpoint (default: port-forward the dev EKS MinIO)")
    ap.add_argument("--source-region", default=None)
    ap.add_argument("--source-local-port", type=int, default=19001)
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
    ap.add_argument("--target-region", default=None)
    ap.add_argument("--target-prefix", default="",
                    help="bucket prefix the overwrite guard inspects (default: whole bucket)")
    ap.add_argument("--target-context", default=None,
                    help="kube context of the TARGET (default eks-agentos-dev)")
    ap.add_argument("--kubeconfig", default=None,
                    help="kubeconfig holding --target-context (default: the dev EKS one)")
    ap.add_argument("--confirm-target", default=None, metavar="CONTEXT",
                    help="non-interactive confirmation: must equal --target-context")
    ap.add_argument("--allow-nonempty-target", action="store_true",
                    help="write although the bucket holds objects this mirror did not write")
    ap.add_argument("--create-bucket", action="store_true",
                    help="create the target bucket when it does not exist (else fail loud)")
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
def minio_forward(port: int, context: str = EKS_CONTEXT, kubeconfig: str | None = None):
    """``kubectl port-forward svc/minio`` on the NAMED context (default: dev EKS)."""
    if port in (80, 443, 8080, 8443, 9000):
        raise ConfigError(f"--local-port {port} is reserved (kind / v2 / local MinIO)")
    env = kubectl_env(kubeconfig)
    proc = subprocess.Popen(
        ["kubectl", "--context", context, "-n", "agentos-infra", "port-forward",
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


def _client(endpoint: str, access: str, secret: str, region: str | None = None):
    from services.infra.s3_client import get_s3_client_for

    return get_s3_client_for(endpoint, access, secret, region=region)


_ABSENT = ("404", "NoSuchBucket", "NotFound")


def _error_code(exc: BaseException) -> str:
    return str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))


def bucket_exists(client, bucket: str) -> bool:
    """``True``/``False`` for present/absent; any other error (auth, network) raises."""
    try:
        client.head_bucket(Bucket=bucket)
        return True
    except Exception as exc:  # noqa: BLE001 — classified: only "absent" is an answer
        if _error_code(exc) in _ABSENT:
            return False
        raise


def ensure_bucket(client, bucket: str, create: bool) -> None:
    """Create the target bucket ONLY when asked (``--create-bucket``); else fail loud."""
    if bucket_exists(client, bucket):
        return
    if not create:
        raise guard.GuardError(f"target bucket {bucket!r} does not exist — create it with "
                               "the platform's IaC or pass --create-bucket")
    client.create_bucket(Bucket=bucket)
    print(f"created bucket {bucket}")


class _HashingSink:
    """Write-only file object: SHA-256 + byte count of what boto3 streams into it."""

    def __init__(self, inner=None) -> None:
        self.sha, self.size, self._inner = hashlib.sha256(), 0, inner

    def write(self, data: bytes) -> int:
        self.sha.update(data)
        self.size += len(data)
        return self._inner.write(data) if self._inner is not None else len(data)


def copy_one(src, src_bucket: str, dst, dst_bucket: str, key: str) -> int:
    """Stream one object source → temp file → destination; SHA-256 checked on read-back."""
    head = src.head_object(Bucket=src_bucket, Key=key)
    with tempfile.TemporaryFile() as spool:
        sink = _HashingSink(spool)
        src.download_fileobj(src_bucket, key, sink)
        expected = head.get("ContentLength")
        if expected is not None and int(expected) != sink.size:
            raise RuntimeError("source size changed during the copy")
        digest = sink.sha.hexdigest()
        extra = {"Metadata": {META_SHA256: digest, ok.META_SOURCE_ETAG: head.get("ETag") or ""}}
        if head.get("ContentType"):
            extra["ContentType"] = head["ContentType"]
        spool.seek(0)
        dst.upload_fileobj(spool, dst_bucket, key, ExtraArgs=extra)
    back = _HashingSink()
    dst.download_fileobj(dst_bucket, key, back)
    if back.sha.hexdigest() != digest:
        raise RuntimeError("checksum mismatch after upload")
    return sink.size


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


class _AbsentBucket:
    """``--plan`` against a bucket that does not exist yet: every head is a 404."""

    def head_object(self, Bucket, Key):  # noqa: N803 — boto3 signature
        raise _Missing()


class _Missing(Exception):
    response = {"Error": {"Code": "404"}}


def run(args, src, src_bucket: str, dst, dst_bucket: str, found: ok.Discovery,
        target: guard.Target | None = None) -> int:
    target = target or guard.target_from_args(None, None)
    keys = {k for _, k in found.objects}
    create = getattr(args, "create_bucket", False)
    allow = getattr(args, "allow_nonempty_target", False)
    prefix = getattr(args, "target_prefix", "")
    exists = bucket_exists(dst, dst_bucket)
    if args.plan:
        print(guard.describe(target))
        print(f"target bucket {dst_bucket}: " + ("exists" if exists else
              "MISSING — --apply " + ("creates it" if create else "refuses without "
                                      "--create-bucket")))
        if exists and not target.is_dev:
            n = len(guard.foreign_objects(dst, dst_bucket, prefix, keys))
            print("overwrite guard: " + ("ok" if not n else
                  "WOULD REFUSE without --allow-nonempty-target (foreign objects present)"))
    elif args.apply:
        ensure_bucket(dst, dst_bucket, create)
        exists = True
        if guard.check_bucket_target(target, dst, dst_bucket, prefix, keys, allow):
            print("WARN: target bucket holds foreign objects — --allow-nonempty-target given")
    plan = ok.plan_objects(keys, src, src_bucket, dst if exists else _AbsentBucket(),
                           dst_bucket)
    print(f"present {plan.present} · to copy {len(plan.copy)} "
          f"({plan.bytes_to_copy / MB:.1f} MB) · missing at source {plan.missing_at_source}")
    if args.plan:
        return 0
    if args.verify:
        ok_ = not plan.copy
        print("verify: " + ("all referenced objects present" if ok_ else
                            f"{len(plan.copy)} object(s) missing or different"))
        return 0 if ok_ else 1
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


def _endpoint(stack: ExitStack, env_name: str, what: str, port: int, context: str,
              kubeconfig: str | None) -> str:
    """The named endpoint env var, or a port-forward to that context's MinIO."""
    if env_name:
        return env_value(env_name, what=what)
    return stack.enter_context(minio_forward(port, context, kubeconfig))


def main(argv=None) -> int:
    args = _parse(argv)
    target = guard.target_from_args(args.target_context, args.kubeconfig)
    try:
        keys_dsn = dsn_from_env(args.keys_dsn_env, what="--keys-dsn-env")
        s_bucket = env_value(args.source_bucket_env, what="--source-bucket-env")
        s_acc = env_value(args.source_access_key_env, what="--source-access-key-env")
        s_sec = env_value(args.source_secret_key_env, what="--source-secret-key-env")
        t_acc = env_value(args.target_access_key_env, what="--target-access-key-env")
        t_sec = env_value(args.target_secret_key_env, what="--target-secret-key-env")
        if not args.source_endpoint_env and not args.target_endpoint_env and target.is_dev:
            raise ConfigError("source and target would both be the dev EKS MinIO — name "
                              "--source-endpoint-env or --target-endpoint-env")
        if args.apply:  # cluster guard BEFORE anything connects or forwards
            guard.cluster_guard(target, args.confirm_target)
    except (ConfigError, guard.GuardError) as exc:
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
    try:
        with ExitStack() as stack:
            s_end = _endpoint(stack, args.source_endpoint_env, "--source-endpoint-env",
                              args.source_local_port, EKS_CONTEXT, None)
            t_end = _endpoint(stack, args.target_endpoint_env, "--target-endpoint-env",
                              args.local_port, target.context, target.kubeconfig)
            return run(args, _client(s_end, s_acc, s_sec, args.source_region), s_bucket,
                       _client(t_end, t_acc, t_sec, args.target_region), dst_bucket,
                       found, target)
    except (ConfigError, guard.GuardError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
