# prod-devops-alignment — senior review, pass 1 (2026-11-18)

Spec `docs/specs/prod-devops-alignment.html` (approved 2026-11-18) · issue #2261 · branch
`feat/2261-prod-devops-alignment` (uncommitted vs HEAD, base `origin/ci`). No git writes made.
Read: the spec, the handoffs t1/t2/t3/t3b/t4/t6, every modified file (`git diff`) and every
untracked file in full (5 `_helpers.tpl`, `scripts/data/_relay_refs.py`, the handoffs).

## Verdict

0 open P0, 0 open P1, 1 open P2 (merge prerequisite, not code), 1 open P3 (accepted,
documented). One P3 found and patched in this pass. Code side is ready for commit; R-7 is
blocked on DevOps and R-8 still needs `prod-status.md`.

Explicit answers:
- **Symptom patch?** No. Secret layout changed once, in one helper per chart (Helm cannot
  share a named template across independent charts; identical bodies pinned by
  `test_remote_ref_builder_is_the_same_in_every_chart`). The relay rewrite is generic
  (catalog-driven text-like columns), not per table.
- **Drift beyond spec?** No. Every changed file traces to R-1..R-8 / T-1..T-6. The flake fix in
  `test_deploy_prod_plan.py` (one-append stub log) and the `"Agentos"` → `"Prod-b"` test value
  are test-hygiene inside lane files, recorded in the handoffs.
- **Unconfirmed symbol?** No. Checked: `_ha_ns`/`prod_release_namespace`, `prod_eso_charts`,
  `eks_build_push(df, ctx, ref, log)`, `cp.load_table`/`with_retry` (retries only
  `OperationalError`/`InterfaceError`, so a count mismatch `MirrorError` is never retried),
  `guard.check_bucket_target`, `--source-bucket-env` (existed on `origin/ci`),
  `mirror_config.DEFAULT_IMAGES` has `agentos-mcp-vendor-rest`, release name = chart name
  (`HELM_ARGS_CHARTS`, `helm upgrade --install "$chart"`). ESO gjson nested property and
  leading-`/` key: verified / unverified-until-first-sync as recorded in t1.
- **Off-template / second path?** No. Build goes through the one `build_push_eks` →
  `eks_build_push`; relay rewrite rides the existing `load_table` transaction; secret table is
  derived from the render, not hand-written.

## Findings

| Sev | file:line | Issue | Fix | Test |
|---|---|---|---|---|
| P3 (fixed) | `scripts/deploy/render-helm.sh:98` | `secret_table` parses only `spec.data[].remoteRef`; an ExternalSecret using `spec.dataFrom` (extract/find) would be silently missing from the table people load SM from. No chart uses it today. | awk fails (exit 1, names the ExternalSecret) on `spec.dataFrom` in an ExternalSecret doc; header comment updated | `services/tests/test_deploy_prod_plan.py::test_secret_table_fails_loud_on_data_from` — red with the guard removed (1 failed / 4 passed on `-k secret_table`), green restored (5 passed) |
| P2 (open, merge prerequisite) | `scripts/deploy-fast.sh` (`ALL_TARGETS` + `BUILD_ONLY_TARGETS`) | `deploy-eks` now pushes `frt/agentos/agentos-mcp-vendor-rest`; if the dev ECR repo does not exist the job goes red after the 5 rollouts (t4 OPEN-1). Not verified (no cluster/AWS access in review). | DevOps creates the repo + push permission **before merge** (same settings as `agentos-api`) | — (infra) |
| P3 (open, accepted) | `scripts/data/relay_import.py:243` (`verify_db`) | The "0 refs left to the source bucket" check runs only when `--verify` is given `--target-bucket`; without it the check is skipped (a same-bucket import is legitimate, so it cannot be inferred). Runbook §12 `$I` always passes `--target-bucket agentos-prod`, and an `--objects` verify without it fails loud on the missing CI bucket. | none (documented) | — |
| P3 (note) | `docs/devops-deployment/prod-cutover-runbook.html` §5 | The pasted table's mcp-external servers (`tiktok-shop`, `zalo-oa`) come from the test fixture render; the runbook already says the script output wins and server list depends on `PROD_MCP_EXTERNAL_GATEWAY_VALUES`. | none | — |

Checked and not a finding: `rewrite_refs` single-pass `replace` (target containing the source
name cannot re-match; near-miss `agentos-ci-old` is untouched — PG test); `bpchar`/`varchar(n)[]`
casts; `SET LOCAL session_replication_role` carried to the outer transaction (trigger test);
export counts and COPY share one REPEATABLE READ snapshot, so counts equal the rows rewritten;
preflight Istio host rule (`./host` and other namespaces correctly refused; `set -f` around
`*` hosts); preflight `report` exits on the api FAIL so later steps never time out; dev/local
layout pinned explicitly (`kv/agentos/<path>` asserts at test lines ~162/231), so the
"unchanged from HEAD" tests losing meaning after commit is not a regression risk.

## Scope (R-1..R-8)

| R | Status | Evidence |
|---|---|---|
| R-1 bundle + pathOverrides, 5 charts | ✅ | `_helpers.tpl` ×5, overlays, `test_externalsecrets_render.py` 48 passed |
| R-2 secret table from the chart | ✅ | `render-helm.sh` `secret_table` (+ dataFrom guard this pass); runbook §5 rewritten |
| R-3 route on DevOps Gateway | ✅ | overlay `create: false`; `PUBLIC_ROUTE_GATEWAY_REF` required + validated; preflight `gateway` |
| R-4 relay rewrite refs | ✅ | `_relay_refs.py`, export/import/verify; real PG 104 passed (t3/t3b runs) |
| R-5 deploy on jump | ✅ | preflight `api` (10 s, names prod-jump); runbook §1/§8/§9 |
| R-6 vendor-rest build | ✅ code / ⏳ infra | `deploy-fast.sh` build-only target, Dockerfile `BASE_REGISTRY`; first real build = post-merge `deploy-eks`, needs the ECR repo (P2 above) |
| R-7 scan findings | ❌ blocked | T-5 waits for `ecr:DescribeImageScanFindings`; TD-2350 |
| R-8 docs | 🟡 | runbook, relay spec Changelog, env doc, README, TECHDEBT TD-2344..2350, tracker done; `tmp/prod-agentos/prod-status.md` (main checkout, outside worktree) not updated |

## Boundary table

| Contract | Producer | Consumer | Shape check | Trace |
|---|---|---|---|---|
| ENV row → remoteRef | template row `(AGENTOS_S3_ACCESS_KEY, s3, access_key)` | `agentos.esRemoteRef` | `pathOverrides.s3 = s3/agentos-prod` wins over bundle | worker render: `key: /agentos/prod/s3/agentos-prod`, `property: access_key` |
| ExternalSecret → SM table | rendered `spec.data[].remoteRef.{key,property}` | `render-helm.sh` table | names only, sorted, `(whole value)` when no property | row `/agentos/prod/s3/agentos-prod  access_key, secret_key` (fake prod env render, exit 0) |
| SM table → runbook | `render-helm.sh` output | runbook §5 table | 6 secrets, same property lists | identical to the 2026-11-18 render |
| SM name → IAM | overlay `keyPrefix` + `bundle` (= release = chart) | DevOps IAM per namespace | `/agentos/prod/agentos-{api,worker,bff,edge-gateway}` + `/s3/agentos-prod` (ns agentos); `/agentos-mcp-external-gateway` (ns agentos-external) | matches spec Context row 1 |
| env → public route | `PUBLIC_ROUTE_GATEWAY_REF` (`ns/name` regex) | helm-args `--set-string gateway.ref`; preflight `kubectl get gateway.networking.istio.io` | required, same value both sides | `test_prod_public_route_binds_to_the_devops_gateway` |
| manifest `db.refs` | export `{bucket, columns[{table,column,type,rows}], notes[{table,column,rows}]}` | `rewrite_columns` → `Rewrite.columns[table]` → `_load_one` / `verify_db` | table label = `cat.label(key)` on both sides; type must equal the bundled column type and be text-like; rows positive int | real-PG `test_import_into_another_bucket_rewrites_every_counted_ref` (text, jsonb, text[], varchar(64), json) |
| progress file | `{"done", "rows", "bucket"?}` | `check_progress_bucket` | missing key = bundle bucket | `test_resume_refuses_tables_done_with_refs_to_another_bucket` |
| vendor-rest image | `deploy-fast.sh all` → `<reg>/frt/agentos/agentos-mcp-vendor-rest:dev-<sha12>` | prod `helm-args.sh adapter.image.repository=$PROD_ECR_PREFIX/agentos-mcp-vendor-rest`, `relay --images` DEFAULT_IMAGES | same repo name + tag | `test_all_builds_vendor_rest_with_the_apps_tag_and_never_rolls_it` |

## Tests (this pass, real counts)

- Pure, 8 files (`test_externalsecrets_render.py test_deploy_render_helm.py
  test_deploy_prod_plan.py test_public_route_render.py test_relay_export.py
  test_relay_import.py test_relay_bundle.py scripts/ci/tests/test_deploy_fast_helm_rolls.py`),
  `--noconftest -o addopts='' -n 4`: before the patch **282 passed**, after **283 passed**.
- Red-when-reverted for the new test: guard line removed ⇒ `test_secret_table_fails_loud_on_data_from`
  failed (1 failed, 4 passed on `-k secret_table`); file restored (diff empty) ⇒ 5 passed.
- Real PG: not rerun — no relay DB code touched in this pass (t3/t3b: 104 passed on EKS).
- `ruff check` on changed .py: clean. `shellcheck -x` on changed .sh: only pre-existing info
  (SC2013 preflight images loop, SC1091 sourced libs). Sizes within budget (relay_import 484,
  _relay_bundle 491, render-helm 118, test_deploy_prod_plan 623).
- `scripts/secret-scan.sh` on the two files patched here: CLEAN.

## Files changed in this pass

- `scripts/deploy/render-helm.sh` — dataFrom guard (1 awk rule + comment).
- `services/tests/test_deploy_prod_plan.py` — `test_secret_table_fails_loud_on_data_from`.
- `docs/specs/prod-devops-alignment.html` — Reviewer Log "Pass 1 — 2026-11-18".
- `docs/_handoff/prod-devops-alignment-review-1-done.md` — this file.

## Remaining before MR

1. DevOps: dev ECR repo `frt/agentos/agentos-mcp-vendor-rest` (P2, before merge).
2. R-8: status line in `tmp/prod-agentos/prod-status.md` (main checkout).
3. Full-diff secret scan + `tracker.html` regen check at commit time (pre-commit step H).
4. T-5 / R-7 after DevOps grants scan read; T-7 on the jump.
