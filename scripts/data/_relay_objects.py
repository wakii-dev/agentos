"""Object part of the relay import: upload to the prod bucket, read back, verify.

boto3 directly (the bundle has no ``services.infra.s3_client``); same portable checksum
settings as that gateway. Split out of ``relay_import`` (file budget); runs inside the
extracted bundle.
"""
from __future__ import annotations

from pathlib import Path

import _mirror_guard as guard
import _relay_bundle as rb
from mirror_config import env_value

META_SHA256 = guard.META_SHA256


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
