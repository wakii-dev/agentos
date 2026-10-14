# Runbook — Temporal Payload-Size Safe Transport (offload codec + retention)

> Ops companion to `docs/specs/temporal-payload-size-safe-transport.html`.
> Covers the **Tier-2 offload codec** operability: object retention alignment,
> optional Codec Server deploy for the Temporal Web UI, and env knobs.

## What ships in the app (code, this MR)

- **Tier 1** — `perf/table_transport.py` spills large DataFrames to Parquet
  `TableRef` deciding on the **serialized** size (`_estimated_serialized_bytes`),
  threshold `AGENTOPS_TABLE_SPILL_THRESHOLD_BYTES` (default 1 MB).
- **Tier 2** — `perf/payload_codec.py::SafeSizePayloadCodec` on every Temporal
  `Client.connect` data_converter: any payload ≥ `AGENTOPS_TEMPORAL_PAYLOAD_OFFLOAD_BYTES`
  (default **1.75 MiB**) is gzipped + PUT to object storage under a
  content-addressed key `temporal-payloads/<sha256>.pb.gz` and replaced by a
  claim-ref. Fail-loud if object storage is unavailable.

## Env knobs (Settings → env.ci / helm values)

| Env var | Default | Meaning |
|---|---|---|
| `AGENTOPS_TABLE_SPILL_THRESHOLD_BYTES` | `1000000` | Tier-1 spill threshold (serialized bytes) |
| `AGENTOPS_TEMPORAL_PAYLOAD_OFFLOAD_BYTES` | `1835008` | Tier-2 codec offload threshold (< 2 MiB) |
| `AGENTOPS_CODEC_SERVER_ORIGINS` | `""` | Codec Server CORS allowlist (Temporal UI origin; never `*`) |

## ⚠️ Retention alignment (OQ-1 — MUST configure per cluster)

Offloaded objects live under `temporal-payloads/` in the agentops bucket. They are
referenced by **Temporal workflow history**, so an object MUST outlive the history
that references it — else replay/query/UI-decode of an old run fails.

- **Rule:** object lifecycle for `temporal-payloads/` ≥ **Temporal namespace history
  retention + margin**.
- Find the namespace retention: `temporal namespace describe --namespace <ns>`
  (field `RetentionDays`). CI/prod today: confirm the value before setting.
- Set the bucket lifecycle (MinIO/S3) so `temporal-payloads/` expiry ≥ that +
  a safety margin (e.g. retention + 7d). Do NOT expire sooner.
- Content-addressed keys make objects immutable + de-duplicated; expiry is the only
  lifecycle concern.

## Codec Server (OQ-2 — optional, for Web UI/CLI decode)

Without it, the Temporal Web UI shows offloaded payloads as an opaque claim-ref
(runs still work — this is display-only).

- App: `services/runtime/perf/codec_server.py` → `uvicorn services.runtime.perf.codec_server:app`.
- Deploy where it can reach object storage (same S3 creds as the worker).
- Set `AGENTOPS_CODEC_SERVER_ORIGINS` to the Temporal Web UI origin(s).
- Point the Temporal Web UI at it (per-namespace `codec.endpoint`, see Temporal
  `web-ui-configuration`); enable `passAccessToken` if the UI is authenticated.

### DevOps steps (env.ci — NOT activated by this MR)

Per `.kiro/steering/deploy.md §12`, cluster config lives in the DevOps `env.ci`
GitOps repos. To activate on CI/prod, mirror there:
1. Add the three env vars above to the worker + api `env.ci` (offload threshold,
   spill threshold, codec origins).
2. Set the bucket lifecycle for `temporal-payloads/` per the retention rule.
3. (Optional) Deploy the Codec Server + set the Temporal Web UI `codec.endpoint`.

## Verify

- Unit: `pytest services/tests/test_payload_codec.py services/tests/test_perf_table_transport.py`.
- E2E (kind): run a workflow whose step output serializes > 2 MiB → run succeeds
  (no `[TMPRL1103]`); worker log shows `Offloaded N-byte Temporal payload`.
- Rollback: revert the MR; in-flight runs with offloaded history payloads require
  the objects to still exist (don't purge `temporal-payloads/` on rollback).
