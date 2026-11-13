# overnight-debt-burndown — S1-f (P1: TD-0142 · TD-0425 · TD-0169) — done

> Plan: `docs/specs/overnight-debt-burndown.html` · Reads: `overnight-debt-burndown-s0-1.md`, `-s0-4.md`
> Not committed. Ledger and tracker NOT edited (orchestrator is the single writer).

## Verdicts for the ledger (orchestrator)

| ID | Verdict | Evidence |
|---|---|---|
| TD-0142 | **Done (code + test)** | `render-helm.sh` renders the real v3 set (api, worker, ui-v2, bff, edge-gateway). The unsafe-default scan is now generic: any `*.test`, `*.localhost`, `localhost`, `127.0.0.1`, `[::1]` or `host.docker.internal` host fails it, as does `pullPolicy: Never`, `:dev`, `:latest`, `agentos:agentos` or `minioadmin`. YAML comment lines are ignored. A prod-shaped run (dummy env) exits 0. `test_deploy_render_helm.py` has 10 tests; against the HEAD script 10/10 fail. |
| TD-0425 | **Done (code + offline test; no live run)** | `provision-keycloak.sh` step 5d `ensure_user_profile_policy` runs GET → PUT → re-GET on `/users/profile` and fails closed if the PUT does not stick. `verify()` now calls `verify_user_profile_policy`, which checks the effective policy. `test_provision_keycloak_user_profile.py` has 7 tests; against HEAD 7/7 fail. |
| TD-0169 | **Done (code + test)** | The undo snapshot now holds the pre-turn value of every content field in the turn's `receipt.changed_fields`. Undo restores them through `mutate_draft`, which gives the row lock, a version bump, a trial reset and a canonical `changed_fields` on `draft_updated`. `test_chat_undo_full_snapshot.py` has 7 tests; with the writer and route reverted, the 2 behaviour tests fail. |

## Files changed

- `scripts/deploy/render-helm.sh`: v3 chart set and the generic `scan_unsafe_defaults`. New required env: `BFF_IMAGE`, `EDGE_GATEWAY_IMAGE`, `AGENTOS_S3_EXTERNAL_URL`. The S3 ingress host is derived from that URL. The portal origin for MinIO CORS is `https://$PROD_HOST`. `AGENTOS_EDGE_GATEWAY_URL` is `wss://$PROD_HOST/edge/connect`. In-cluster core-API URLs (worker, bff, edge, ui-v2 upstream) use `$APP_NAMESPACE`. Edge secrets use the `__SET_BY_SECRET_MANAGER__` sentinel.
- `scripts/deploy/preflight.sh`: G1 requires the same three new env vars.
- `infra/helm/agentos-api/templates/minio-ingress.yaml` + `values.yaml`: `cors-allow-origin` was hard-coded to `agentos.test`. It is now `minio.ingress.corsAllowOrigin`, and the default is unchanged, so kind behaves the same.
- `infra/keycloak/provision-keycloak.sh`: step 5d and the `verify()` assertion. `main` runs only when the script is executed (the test sources it). Policy = `ENABLED`, the same as `seed-local-users.py`.
- `infra/keycloak/README.md`: the gotcha note now describes the fix.
- `services/runtime/ai/chat_worker_undo.py` (new): `undo_snapshot`, `undo_patch` and `restore_undo_snapshot`.
  - Envelope: `{"__undo__": "draft_fields_v1", "fields": {...}}`. Legacy rows that hold a bare analysis dict still restore as `{analysis}`.
  - Unknown versions, empty envelopes or non-content fields raise `ValueError`, which the route returns as 409.
- `services/runtime/ai/chat_worker_tools.py`: both executors (`submit_refined_analysis`, `apply_requirement_change`) record `undo_snapshot(sess, receipt.changed_fields)`. The file is 496 LOC (≤500).
- `services/api/routes_teams_chat.py`:
  - `chat_undo` goes through `restore_undo_snapshot`.
  - Response is `{ok, analysis, changed_fields, version}`.
  - A repeated undo (`DraftNoChangeError`) returns 200 with `changed_fields: []` and writes nothing.
  - The file is 400 LOC (= route budget).
- Tests: new `test_deploy_render_helm.py`, `test_provision_keycloak_user_profile.py`, `test_chat_undo_full_snapshot.py`. In `test_chat_worker.py`, one assertion was updated to the new snapshot envelope (same LOC).

## Boundary contracts

- **undo route ↔ FE:** `teachApi.undoTurn` reads `{ok, analysis}`, which is unchanged; the extra keys are additive. After undo, `useTeachSession.undoLastTurn` invalidates the whole draft query, so intake/skill panels refetch. `teachReducer` (`UNDONE` → `trialStale`) was already correct, so there is **no FE change**.
- **`draft_updated` frame:** `fields` is now the receipt's canonical list, e.g. `analysis, intake_spec, skill_specs, team_proposal, trial_status`, instead of `["analysis"]`.
- **404 body:** still `{"error":"SNAPSHOT_NOT_FOUND"}`; `detail` is now shorter.

## Tests run (PG 5434, `-n 0`)

- `test_chat_undo_full_snapshot` + `test_routes_teams_chat` + `test_chat_worker`: **51 passed**.
- `test_teams_chat_store`, `test_de_s3_external_url`, `test_deploy_render_helm`, `test_helm_secret_placeholder_guard`, `test_provision_keycloak_user_profile`, `test_reground_ops`: all green.
- `test_provision_ain_realm.py`: **2 red, pre-existing.** Neither that test nor `provision_ain_realm.py` is modified in the working tree (`git status` clean for both). The red is an `ADMIN_REALM_MGMT_ROLES` contract mismatch. It needs a ledger line.
- Also: `ruff` is clean, `secret-scan.sh` on the touched files reports BLOCK=0, and `bash -n` passes.

## Not done / new findings (for ledger)

1. **[P1] `deploy-prod.sh` G5 still deploys the deleted `infra/helm/agentos-ui` chart.** It also never deploys bff or edge-gateway, and its `helm upgrade` flags duplicate the render overrides (none of the new ones). With G4 now passing, the prod deploy fails at G5 instead. Rollout order and chart set are an operational decision, so this was left untouched. Fix: have `deploy-prod.sh` take its per-chart override args from one shared place that `render-helm.sh` also uses.
2. **[P2] Prod infra addresses stay kind-shaped in the chart defaults.** Examples: `redis.agentos-infra…`, `keycloak.agentos-infra…` (`AGENTOS_KEYCLOAK_INTERNAL_URL`), the `minio-external` ExternalName, and NetworkPolicy namespace `agentos-infra`. They are not `.test`/localhost, so G4 does not catch them. They need explicit prod overrides or required env.
3. **[P3] TD-0425 has no live run.** `provision-keycloak.sh` also resets the runtime client secrets, so running it against kind would rotate the secrets the local worker uses; it was not run. `ENABLED` was kept rather than `ADMIN_EDIT`, which the ledger suggested considering, because that would first need proof that the protocol mappers still read attributes under `ADMIN_EDIT`.
4. **[P3] Undo within a single turn.**
   - A turn that runs two snapshotting tools keeps the *last* tool's snapshot. Undo then returns to the mid-turn state, not the pre-turn state.
   - Other mutating tools (`apply_draft_operations`, `edit_skill_operations`) take no snapshot.
   - Both behaviours predate this fix.
5. **[P3]** `test_provision_ain_realm.py` has 2 pre-existing reds (see above).
