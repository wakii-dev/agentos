# UC10-Succeed — Stage 2 (R2) DONE

> Branch `harden/uc10-succeed` (Stage 1 R1 at `73eccb0`). NOT committed/pushed (orchestrator does, after the Stage-4 security scan).
> SDD: `docs/design/uc10-succeed-hardening.html` — Stage 2 / R2 section appended (Stage 1 untouched; Stage 3/4 placeholders preserved).

## Root cause (live-verified, not re-derived)
HPA forces ≥2 worker replicas. `POST /uploads` writes the file to the **API pod's LOCAL** `UPLOAD_DIR/...` and returns
that local `path`; the UI passes it as `inputs.cqt_files`/`inputs.bi_file`; `resolve_tax_inputs` returns it unchanged for
the uploaded case; `transform_cqt`/`transform_bi` read it with pandas **on a WORKER pod** (a different host, 1 of ≥2
replicas) → file-not-found → run dies in transform. The live-FETCH path already uploaded to `runs/{run_id}/sources/{name}`;
only the UPLOADED-file case was unmaterialized.

## The materialization seam (function names + key convention)
All in `services/runtime/activities/_s3.py` (reuses the existing lazy-boto3 `_client()` → `get_s3_client()` seam):

| Function | Contract |
|----------|----------|
| `upload_to_s3(key, data)` | **unchanged** — best-effort WRITE (logs+swallows). `data` may be bytes or a str local path. |
| `download_from_s3(key, dest_path) -> str` | **D1, NEW.** Mirror of upload via `download_file(Bucket,Key,Filename)`; `mkdir(parents=True)` first. READ path = **RAISES** on any S3 error (no swallow). No extra metric (the metered client already meters `download_file`). |
| `materialize_run_source(run_id, workspace, path) -> str` | **D2, NEW.** FAST PATH: local non-empty → return unchanged. Else download `runs/{run_id}/sources/{basename}` → `{workspace}/sources/{basename}`. Neither local nor in S3 (or empty after download) → **`FileNotFoundError`** (fail loud). |
| `persist_uploaded_sources(run_id, inputs)` + `SourcePersistError` | **D3, NEW (API-side, framework-agnostic).** Upload each provided local source to `runs/{run_id}/sources/{basename}`, **verify it landed via `head_object`**. Tolerates `files_cqt`/`file_bi` aliases. No-op when S3 unset. A source neither local nor already in S3 → raise `SourcePersistError`. |

**Key convention (single source of truth): `runs/{run_id}/sources/{basename}`** — identical to what live_fetch writes and
`routes_runs_views:/runs/{id}/source-files` reads. Producer (persist, API) and consumer (materialize, worker) both derive
`basename = Path(path).name` and use `get_s3_bucket()` → byte-identical key on both sides (boundary traced E2E by the test).

## Persist-on-start point in start_run
`services/api/routes_runs.py` → `start_run`, **TEMPORAL branch**, AFTER `run_id = store.create_run(...)` and BEFORE
`client.start_workflow(...)`:
```python
from ..runtime.activities._s3 import SourcePersistError, persist_uploaded_sources
try:
    await asyncio.to_thread(persist_uploaded_sources, run_id, run_inputs)
except SourcePersistError as exc:
    store.set_run_status(run_id, "failed", error=str(exc))     # fail loud, mirror start_workflow except-block
    raise HTTPException(500, f"failed to persist uploaded source: {exc}")
```
Offloaded via `asyncio.to_thread` (blocking S3 I/O off the event loop). Tenant-safe (run's own `runs/{run_id}/` prefix).
The in-process dev-fallback branch is **untouched** — it runs in the API process where the local path exists (same host),
so it needs no S3 (noted in SDD).

## Consumer wiring
`services/runtime/activities/tax.py`:
- `transform_cqt`: `local_files = await _to_thread(lambda: [materialize_run_source(ctx['run_id'], ctx['workspace'], p) for p in files])`, then `_to_thread(transform_cqt_files, local_files, column_map)`.
- `transform_bi`: `local_file = await _to_thread(materialize_run_source, ctx['run_id'], ctx['workspace'], file)`, then `_to_thread(transform_bi_file, local_file, column_map)`.
- `_to_thread` offload kept. **reconcile/report/detect/resubmit/cancel untouched.**
- Materialize lives HERE (the activity that READS), not in `resolve_tax_inputs`, because resolve may run on a different
  replica than transform — materializing in resolve would re-introduce the same cross-host gap.
- `ctx["run_id"]` + `ctx["workspace"]` confirmed present on all three dispatch paths: worker `FunctionAdapter`
  (`runtime_adapters.py:37`), worker legacy fallback (`worker.py:330`), in-process executor (`executor.py:141`).

## Tests + pass evidence
`services/tests/test_uc10_s3_materialization.py` (NEW, hermetic, in-memory fake S3 — **no `moto`**, not a dep; verified by grep):
```
11 passed in 6.32s
  test_materialize_fast_path_returns_local_unchanged        (no S3 round-trip)
  test_materialize_cross_replica_download                   (fresh ws, no local copy → byte-identical)
  test_materialize_fail_loud_when_absent                    (not local, not S3 → FileNotFoundError)
  test_materialize_reuses_already_materialized
  test_download_from_s3_raises_on_missing_key               (read-path fail-loud primitive)
  test_transform_cqt_materializes_then_reads                (real pandas read of materialized xlsx)
  test_transform_bi_materializes_then_reads                 (real pandas read of materialized csv)
  test_persist_uploads_local_sources_and_verifies
  test_persist_tolerates_aliases                            (files_cqt / file_bi)
  test_persist_fail_loud_when_source_unavailable            (SourcePersistError)
  test_persist_noop_when_s3_unconfigured
```
Regression (resolve/fetch path untouched):
```
test_live_fetch.py + test_live_e2e.py     → 22 passed, 1 skipped (network CQT-upload test, off-cluster)
test_temporal_fail_loud + test_start_run_session_required + uat/test_scenario_1_manual_upload + test_run_start_not_runnable
                                          → 21 passed, 4 skipped
test_ma3b_dag + test_ma2_contributions    → 21 passed, 1 skipped  (executor/transform-dispatch — they mock activities, real bodies not run)
```
Run harness: `AGENTOPS_TEST_PG_URL="$(cat tmp/.test_pg_url)" .venv/bin/python -m pytest <file> -p no:cacheprovider -o addopts='' --timeout=180 -v`

## Context7 (W1) — boto3 S3
Library `/boto/boto3`, requirements pin `boto3>=1.35`. Verified CURRENT, non-deprecated API:
`download_file(Bucket, Key, Filename)` (raises botocore `ClientError` 404 on missing key),
`upload_file(Filename, Bucket, Key)`, `put_object(Bucket=,Key=,Body=)`, `get_object(Bucket=,Key=)` → `resp['Body'].read()`,
`head_object(Bucket=,Key=)`. No deprecated patterns used.

## Autonomous decisions
- **Persist helper home** = `_s3.py` (framework-agnostic, raises `SourcePersistError`), NOT inline in `routes_runs.py` — keeps the route file at 494 LOC (<500; it was already >400 pre-existing, same accepted condition as Stage 1's workflow.py) and the S3 logic co-located with the other S3 helpers.
- **`download_file`** over `get_object`+manual-write — mirrors `upload_file`, reuses the transfer manager; both metered.
- **Persist gated on S3 config** (`get_s3_endpoint() and get_s3_bucket_if_set()`) — no-op when S3 unset, so the existing route suite (no S3 env) is unaffected. In prod the Temporal branch always has S3.
- **In-memory fake S3** for tests (no new dep).

## File sizes (guardrail <500 LOC each)
`_s3.py` 217 · `tax.py` 405 · `routes_runs.py` 494 · `test_uc10_s3_materialization.py` 297.

## For Stage 3 / Stage 4
- **Stage 3 (helm)**: worker resources + liveness. The S3 env the worker needs is already present
  (`AGENTOPS_S3_ENDPOINT=http://minio.ho-agentops-infra.svc.cluster.local:9000`, `AGENTOPS_S3_BUCKET=agentops-artifacts`,
  access/secret via `agentops-worker-secret`). **Verify the API pod has the SAME S3 env** (persist-on-start runs on the API
  pod) — if the API lacks S3 config, persist is a silent no-op and the multi-replica bug returns. Check:
  `kubectl exec deploy/agentops-api -- printenv | grep AGENTOPS_S3`.
- **Stage 4 — verify cross-replica materialization on the REAL cluster** (the live proof this stage was no-silent-green):
  1. Deploy (`./scripts/deploy-fast.sh api worker`) so both the persist (API) and materialize (worker) code ship.
  2. Upload the real UC10 CQT + BI files via the UI / `POST /uploads`, start a file-mode (non-live) run.
  3. Confirm the sources persisted: `mc ls`/S3 `head` on `runs/{run_id}/sources/` (or check via `/runs/{id}/source-files`).
  4. Confirm BOTH worker replicas can serve it: the transform may be scheduled on EITHER replica. To force the cross-host
     proof, scale/observe: `kubectl get pods -n ho-agentops -l app=agentops-worker` (≥2), then check the transform
     activity logs on whichever replica ran — look for `Downloaded s3://.../runs/{run_id}/sources/<name>` (materialize hit)
     OR a fast-path (file already local). Either way the run must reach `succeeded`/`blocked@approval`, NOT die
     file-not-found in `transform_cqt`/`transform_bi`.
  5. Negative/fail-loud proof: a run whose uploaded source is missing must 500 at submit (`failed to persist uploaded
     source: ...`) and NOT dispatch — confirm no orphan Running workflow is created.
