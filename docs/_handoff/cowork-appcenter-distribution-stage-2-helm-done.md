# cowork-appcenter-distribution — Stage 2 (helm, T-5) done

> Spec `docs/specs/cowork-appcenter-distribution.html` §Design 4 · Issue #2747 · not committed.
> Reads: `cowork-appcenter-distribution-stage-1-api-done.md` (env names, `services/api/cowork_appcenter_config.py`).

## Files changed

| File | Change |
|---|---|
| `infra/helm/agentos-api/values.yaml` (+13) | 4 keys declared `""` (= feature off, routes 503), doc block; no default (same pattern as `AGENTOS_EMBED_SSO_*`) |
| `infra/helm/agentos-api/values-dev-eks.yaml` (+17) | ci AppId, OsIds, download hosts; egress TODO(OQ-1) |
| `infra/helm/agentos-api/values-prod-eks.yaml` (+10) | prod AppId, OsIds, download hosts; egress TODO(OQ-1) |
| `docs/specs/cowork-appcenter-distribution.html` | §Tasks T-5 status cell only |

`values-local.yaml` is not changed: since kind is gone it is only layered under `values-dev-eks.yaml`
(and `values-perf.yaml`), so the dev-eks overlay is the one place for ci values.

## Values per environment

| Env | dev EKS (ci) | prod |
|---|---|---|
| `AGENTOS_COWORK_APPCENTER_URL` | `""` committed; real value out of repo | `""` committed; real value out of repo |
| `AGENTOS_COWORK_APPCENTER_APP_ID` | `3a2519c9-0ff2-5a27-3e5d-5dcce22dd304` | `3a2519c8-1eee-63f2-8889-cfd0dbfcae89` |
| `AGENTOS_COWORK_APPCENTER_OS_IDS` | `{"macos":"3a2519ba-72a9-fc3e-a3b9-4afb5b4dc62f","windows":"3a0c6032-11d0-91ac-5649-a15ea6c61b05","ios":"3a0c36d0-c221-de12-22eb-f72fd2a35742","android":"3a0c36d0-9413-c9a4-1937-7d3ae77cf7c6"}` | same |
| `AGENTOS_COWORK_DOWNLOAD_HOSTS` | `download.frt.vn` | `download.frt.vn` |

OS_IDS keys match what `get_cowork_appcenter_os_ids()` reads (lower-cased platform names); the
rendered value was parsed with the real accessor (4 entries) and `get_cowork_download_hosts()`
(`{'download.frt.vn'}`).

## Out of repo (OQ-1 — network to App Center comes later, B 2026-12-07)

- **dev EKS URL:** add to the gitignored `tmp/dev-eks/secrets/agentos-api.secret.yaml`
  (loaded last by `deploy-fast.sh --helm`):
  `env: {AGENTOS_COWORK_APPCENTER_URL: "http://<app-center-host>"}` — checked: an `env:` map in a
  later `-f` overrides the `""` (render shows the value). Note: `install-all.sh` regenerates that
  file, so the key must be re-added after an `install-all` until a script owns it.
- **dev EKS egress:** the existing `0.0.0.0/0 except private` rule (TCP 443) does not cover an
  internal http host. When DevOps opens DNS + route, add `networkPolicy.egressCidrs:
  [{cidr: <range>, port: 80}]` in the same secret values file (template renders it, refuses `/0`).
  Not in `extraEgress`: helm replaces lists and the CIDR is internal (P7). Policies are not enforced
  on dev EKS today (`aws-node --enable-network-policy=false`), so DNS/route is the real blocker.
- **prod URL + egress:** environment data via `scripts/deploy/lib/helm-args.sh` (new
  `PROD_*` env for the URL; App Center range into `PROD_EGRESS_*` → `networkPolicy.egressCidrs`).
  Not done here (scripts/ out of this stage's file list) — follow-up when the prod route exists.
- **Download hosts need no egress:** the api only validates the link host, never fetches it.
- **OQ-6 still open:** spec §Context says links are on `download.frt.vn`; `uat-download.frt.vn` not
  added (no evidence App Center ci returns it). If the ci App Center returns it, add it to the
  dev-eks list (comma list, code accepts any).

## Verification

| Check | Result |
|---|---|
| `helm template` api: values-local + values-dev-eks (+ dummy `secrets.AGENTOS_DB_URL`) | rc 0; ConfigMap has the 4 keys with ci values |
| `helm template` api: values-prod-eks (+ dummy `externalSecrets.db.*`, sample `egressCidrs`) | rc 0; 4 keys with prod values; egressCidrs rule rendered |
| `pytest scripts/ci/tests/test_helm_no_env_endpoints.py test_helm_api_mcp_gateway_egress.py test_deploy_fast_helm_rolls.py` | 29 passed |
| `pytest --noconftest` 7 helm render files in `services/tests/` | 142 passed, 8 failed, 1 error. Baseline (clean HEAD worktree): 4 failed + 1 error, same names (`test_prod_overlay_reads_one_bundle_per_release[api,worker]`, `test_prod_runs_only_the_faq_tier_on_anthropic`, `test_the_kind_api_may_dial_every_aegis_server_a_pack_seeds`, ERROR `test_render_adds_the_hidden_oauth_target`) — pre-existing. The 4 new reds are `test_*_unchanged_from_head[agentos-api…]`, which diff the working-tree render against `git archive HEAD`: the only differing lines are the 4 new keys + `checksum/config` (checked by diffing the renders); they go green when the change is committed. |
| `bash scripts/secret-scan.sh` on the 3 values files | CLEAN (1 pre-existing INFO) |
| `git diff` added lines `grep -nE 'lc\.frt\.local\|10\.[0-9]+\.'` | empty |
