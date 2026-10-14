"""Tier-2 boundary net — ``SafeSizePayloadCodec`` + ``build_data_converter``.

Generic guarantee that NO Temporal payload silently exceeds the 2 MiB gRPC limit
([TMPRL1103] PayloadSizeError) regardless of value type or code path. Complements
the Tier-1 ``perf.table_transport`` spill (which keeps large DataFrames as
streamable columnar Parquet ``TableRef``s): this codec is the universal,
**byte-transparent** net for everything else — non-DataFrame outputs, the generic
capability-activity path, workflow inputs/results, and any future path.

How it works (mirrors Temporal's documented External-Storage codec pattern):
  * ``encode`` — for each outgoing payload, if its serialized proto size >= the
    offload threshold, gzip it, PUT it to object storage under a CONTENT-ADDRESSED
    key (``sha256`` of the bytes), and replace it with a compact claim-ref payload
    (``encoding=binary/agentops-remote-ref-gzip``, ``data=<key>``). Small payloads
    pass through untouched (no S3 round-trip).
  * ``decode`` — a claim-ref payload is fetched back, gunzipped and parsed to the
    original payload; everything else passes through.

Determinism / correctness:
  * Content-addressed key => an at-least-once retry re-uploads the SAME bytes to the
    SAME key (idempotent) => replay-safe.
  * The codec runs at the data-converter boundary (worker + client threads), NEVER
    inside the workflow sandbox, so the lazy boto3/gzip imports are safe (same
    reason ``activities/_s3.py`` imports boto3 lazily).
  * FAIL-LOUD: if a payload needs offloading but object storage is not configured,
    ``encode`` RAISES — it never silently ships a >limit payload (opaque
    [TMPRL1103]) nor silently drops data.

S3 I/O reuses the single gateway (``activities/_s3`` + ``infra.s3_client``) — no new
client instantiation (DRY).
"""
from __future__ import annotations

import gzip
import hashlib
import logging

from temporalio.api.common.v1 import Payload
from temporalio.converter import PayloadCodec

logger = logging.getLogger("agentops.runtime.payload_codec")

# Distinct encoding marker so decode only touches payloads THIS codec offloaded.
_REMOTE_ENCODING = b"binary/agentops-remote-ref-gzip"
_KEY_PREFIX = "temporal-payloads"


def _offload_threshold() -> int:
    """Serialized-bytes threshold at/above which a payload is offloaded. Margin under
    Temporal's 2,097,152 B hard limit (default 1.75 MiB); per-env via Settings."""
    try:
        from services.api.config import settings
        return int(getattr(settings, "temporal_payload_offload_bytes", 1_835_008))
    except Exception:  # noqa: BLE001 - config optional in pure-unit contexts
        return 1_835_008


def _s3_ready() -> bool:
    try:
        from services.api.config_infra import get_s3_bucket_if_set, get_s3_endpoint
        return bool(get_s3_endpoint() and get_s3_bucket_if_set())
    except Exception:  # noqa: BLE001
        return False


def _put_bytes(key: str, blob: bytes) -> None:
    """Persist ``blob`` and VERIFY it landed (write path is fail-loud here — a
    successful encode must never hand Temporal a claim-ref whose object is absent)."""
    from services.runtime.activities._s3 import _s3_object_exists, upload_to_s3
    upload_to_s3(key, blob)
    if not _s3_object_exists(key):
        raise RuntimeError(
            f"payload offload did not persist to object key {key!r} (storage unreachable?)")


def _get_bytes(key: str) -> bytes:
    """Fetch offloaded bytes (read path = fail-loud; a missing object must surface)."""
    from services.api.config import get_s3_bucket
    from services.infra.s3_client import get_s3_client
    obj = get_s3_client().get_object(Bucket=get_s3_bucket(), Key=key)
    return obj["Body"].read()


class SafeSizePayloadCodec(PayloadCodec):
    """Offload oversized payloads to object storage; pass small ones through."""

    async def encode(self, payloads):  # type: ignore[override]
        return [self._encode_one(p) for p in payloads]

    async def decode(self, payloads):  # type: ignore[override]
        return [self._decode_one(p) for p in payloads]

    def _encode_one(self, p: Payload) -> Payload:
        # Idempotent: never double-offload an already-offloaded payload.
        if p.metadata.get("encoding") == _REMOTE_ENCODING:
            return p
        raw = p.SerializeToString()
        limit = _offload_threshold()
        if len(raw) < limit:
            return p
        if not _s3_ready():
            raise RuntimeError(
                f"Temporal payload is {len(raw)} bytes (>= offload limit {limit}) but "
                f"object storage is not configured — refusing to exceed the Temporal "
                f"payload limit silently. Configure S3/MinIO or reduce the payload.")
        blob = gzip.compress(raw)
        key = f"{_KEY_PREFIX}/{hashlib.sha256(raw).hexdigest()}.pb.gz"
        _put_bytes(key, blob)  # content-addressed => idempotent on retry (replay-safe)
        try:
            from services.runtime.perf import metrics as _metrics
            _metrics.record_payload_offload(len(raw))  # count only a SUCCEEDED offload
        except Exception:  # noqa: BLE001 - metrics are best-effort, never block transport
            pass
        logger.info("Offloaded %d-byte Temporal payload -> %s (%d B gzip)",
                    len(raw), key, len(blob))
        return Payload(
            metadata={"encoding": _REMOTE_ENCODING, "orig-size": str(len(raw)).encode()},
            data=key.encode("utf-8"),
        )

    def _decode_one(self, p: Payload) -> Payload:
        if p.metadata.get("encoding") != _REMOTE_ENCODING:
            return p
        key = p.data.decode("utf-8")
        raw = gzip.decompress(_get_bytes(key))  # fail-loud on miss
        restored = Payload()
        restored.ParseFromString(raw)
        return restored


def build_data_converter():
    """Shared ``DataConverter`` carrying the Tier-2 offload codec.

    Wire into EVERY ``Client.connect(..., data_converter=build_data_converter())`` —
    worker and all clients — so payloads encode/decode consistently. A client that
    lacked the codec could not DECODE an offloaded result.

    Uses the Temporal-documented pattern:
    ``dataclasses.replace(temporalio.converter.default(), payload_codec=...)``
    (verified via Context7, temporalio 1.30)."""
    import dataclasses

    import temporalio.converter
    return dataclasses.replace(
        temporalio.converter.default(), payload_codec=SafeSizePayloadCodec())
