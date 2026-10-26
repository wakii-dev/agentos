# digital-worker-factory — merge `origin/ci` into the factory branch — 2026-10-26

Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `201c17f1` + `git merge origin/ci` (`c1a402b9`, 24 commits: Cowork chat/sheet-row-enrich/teach-record + `feat/v3-mcp-aegis-inside`). Merge-base `07ebf21e`. Not pushed.

## Per-file resolutions (21 conflicted files — both sides' semantics kept)

| File | Ours (factory) | Theirs (ci) | Resolution |
|---|---|---|---|
| `services/runtime/tools/mcp_client_hub.py` | `extra_headers` (owner-credential headers, tenant/run header) on every dial | `transport='aegis'` branch in `_dial` (own `base_url`, unprefixed name), `_dial_legacy` split | theirs' structure; `extra_headers` threaded through the aegis/gateway call AND `_dial_legacy`. Legacy transport moved to NEW `mcp_hub_legacy.py` (size budget), `tool_url` re-exported |
| `services/runtime/tools/mcp_catalog_sync.py` (6 hunks) | levels via `mcp_catalog_levels.derived_level(declared, destructive)`; `credential_headers` in `list_servers` | "seeded" rule: an upstream that says nothing (no annotation, aegis) never overrides a seed pack's label/level/idempotency; `transport` in `list_servers`; `parse_aegis_tool` | `_upsert_tool` keeps ours' Python level derivation AND theirs' seeded rule (`keep_seed` ⇒ old effects + old level; SQL `{seeded}` for effects/idempotency/label_source). `list_servers` returns both `credential_headers` and `transport`. Duplicate `label_from_annotations`/`derived_level` (theirs) dropped — ours' shared module already has the same rule. `tool_view`/`list_servers` moved to NEW `mcp_catalog_views.py` (size), re-exported |
| `services/runtime/tools/mcp_schema_ddl.py` | `credential_headers` column + token_strategy CHECK widen | `transport` column | both statements, in order (idempotent) |
| `services/runtime/workforce_seed/loader.py` | server/tool seeding moved to `writers.py` | `_server_base_url` + `transport` in the (old) `_seed_servers` | ours kept; theirs ported into `writers.py`: `_aegis_base_url` (`<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<key>` for a v1 aegis server, still through `assert_safe_mcp_base_url`), `transport` column written (v1 pack: always the pack's value; v2 pack: only when declared, else the operator's row is kept) |
| `services/runtime/workers/roster_store.py` | dup-name check per tenant (OQ-1b) | `create_worker(conn=…)` + `_insert_worker` + `ensure_personal_worker` | theirs' split, ours' per-tenant duplicate check inside `_insert_worker` |
| `services/runtime/intent/gateway.py` | Stage A resolution (`stage_a_decide`) | `TurnContext` / `ContextCandidate` S2 offer (attachment), `context_empty` clarify | context offer first, then pinned label, else Stage A (`resolution` initialised for Stage B). Context types moved to NEW `intent/turn_context.py` (size), re-exported |
| `services/runtime/ai/chat_cards.py` | "(em hiểu từ câu chat …)" suffix on auto-filled confirm rows | `rows=` override (sheet plan) + Cowork cards | `rows` given ⇒ theirs; else plan params with ours' suffix. Imports union |
| `services/runtime/ai/chat_card_schema.py` | `CLARIFY_REASON_OF`, `card_clarify_reason` | Cowork card kinds | `__all__` union. **+`context_empty → missing_params`** (theirs' new router reason; ours' guard test requires every router reason to render) |
| `services/api/_chat_dispatch.py` | `CredentialNotReady` → 409 | sheet plan start path | both imports |
| `services/api/config_tunables.py` | artifact retention seeds | map row ceiling + breaker | both, moved to NEW `config_run_limits.py` (size), re-exported; registered as config home in `lint-guardrails.sh::is_config_file`, `test_sot_guard.py`, `test_config_sot_p5_clean.py` |
| `tools/mcp_mock/__init__.py` | records answers, write ledger, `wire_tools` via `contract.wire_tool` | `wire_config` (aegis fixture: no annotations / no outputSchema / no structuredContent, `/mcp/<key>` path), list fixtures | signature `records=` + list return; mode → records → overrides → default; deep copies (a list answer was turned into garbage by `dict(list)` in the idempotency map). `wire_of` lives in `contract.py`; `wire_tool(tool, wire)` drops what the wire does not publish; NEW `contract_server_keys()`. Tenant/file helpers moved to NEW `file_refs.py` (size) |
| `tools/mcp_mock/contract.py` (auto) | strict agentos-mcps fixture contract | — | wire-aware: annotation / output-schema checks and the snake_case name rule apply only to a server whose wire publishes annotations; an aegis-shaped upstream keeps its names (`getLeaveTypes`) under the platform catalog alphabet |
| `tools/mcp_mock/server.py` (5) | `run_call`, `_meta` level, credential refusal, `--server all` | `wire_config` gating, selftest moved to `selftest.py` | ours' call path + theirs' wire gating (`structuredContent`, `_meta`, annotations, mcp path). Selftest = theirs' `selftest.py` + ours' `validate_server` + `build_all_app`; calls send the declared credential header, skip file tools and inputs the schema refuses |
| `tools/mcp_mock/fixtures/lc-inside-service.json` (auto) | — | aegis mock | + `output_schema` per tool = the platform contract (same as `hr-leave-request`); the wire still publishes none |
| `infra/kind/mcp-mocks.yaml` (4) | one `mcp-mock` pod `--server all` | `mcp-mock-lc-inside-service` pod | both Deployments + Services (the pack's aegis base_url targets the dedicated Service) |
| `scripts/e2e-local.sh` (2) | factory lanes | `sheet_row_enrich` lane | union of lane docs + `LANES_ALL` |
| `services/tests/test_chat_cards_schema.py` | router-reason tests | Cowork card tests | both |
| `services/tests/test_mcp_conformance_checker.py` | `mcp_mock.wire_tools`, strict test | `_contract_keys()` | ours' wire projection (now wire-aware), strict test over `_contract_keys()` |
| `docs/guide/user-guide.html`, `agentops-user-guide.html` | "Kết nối của tôi" | Cowork sections | both sections kept |
| `docs/techdebt/TECHDEBT.md` | TD-1950…TD-2058 | TD-1907…TD-1943 | union by id, sorted; **no id collision** → no renumbering |
| `docs/project/tracker.md` / `.html` | factory log rows | Cowork log rows | union, newest first; "Cập nhật lần cuối" 2026-10-26; + one row for this merge; html regenerated |

Other non-conflict edits needed by the merge: `contracts/schemas/worker-pack.schema.json` (+`transport` enum `aegis` on the v1 server; regenerated clients), `docs/integrations/_tools/build_mcp_requirements.py` (a `transport` server is not a gateway ask), `services/tests/_dwf_lib_support.py` (v2 reshape drops the aegis server: operator config, no v2 shape), `services/tests/test_mcp_mock_catalog.py` (catalog/gateway/template checks over `contract_server_keys()`, + guard test), `services/tests/test_mcp_mock_contract.py` (call-path output read like the hub: bare array ⇒ `{"items": …}`).

## Gates
- `make contracts-gen` + `make contracts-check` → `OK — contracts and generated clients are in sync`.
- `pack_from_template.py --check` (AMS + HR templates) **rc 0** · `pack_lint packs/*.json` **rc 0** (first run: 1 finding, `hr-leave-request` `transport` not in schema → fixed in the schema) · `legacy_name_gate` rc 0 · ruff clean on every added/changed `.py` · `lint-guardrails --staged` PASSED (13 legacy warnings) · `secret-scan --staged` BLOCK=0 WARN=0 INFO=2 CLEAN.
- Backend, PG :5434, `-n 0`, mutex — factory suites (`test_wl_* test_dwf_* test_s1* test_s2* test_s3* test_mcp_* test_x1_* test_chat_card* test_intent*`) + every test ci added/changed (37) + the SoT guards / map / roster / seed / cowork-surface suites (201 files):
  - first run: `73 failed, 3608 passed, 5 errors` — 60 × `lc-inside-service.getLeaveTypes has no output_schema` (aegis fixture had no contract schema), catalog/gateway/template tests assuming every mock is a type-2 server, `context_empty` without a card reason, the requirements builder, the v2 reshape helper;
  - final: **`2 failed, 3785 passed, 11 skipped`** — the 2 are `test_sot_guard` / `test_config_sot_p5_clean::test_no_raw_os_environ_outside_config_home` (`kb_faq_golden_run/build.py`), **red on a clean `origin/ci` worktree too** (removed after), already ledgered as TD-1857.
- `services/ui-v2`: `npm run check:fe` rc 0 · vitest **165 files, 1440 passed**.
- `apps/cowork` (tree identical to `origin/ci`): `npm run typecheck` rc 0 · vitest **40 files, 371 passed**.
- Rust: the pre-commit hook's `clippy -D warnings` on `apps/cowork/src-tauri` (triggered by ci's staged cowork `.rs`) failed on the generated `contracts/generated/rust/schemas.rs` (`derivable_impls`, `large_enum_variant` on the factory's worker-pack types — a latent clash: our branch never ran cowork clippy). Fixed at the generator (`scripts/contracts/gen.sh` adds the two allows next to typify's), regenerated. `cargo fmt --check` + `clippy --all-targets -D warnings` clean on edge-gateway and cowork; `cargo test` edge-gateway 56 passed, cowork 509 + smaller suites passed.
- mcp-mock image `docker build` (runs `--selftest`): **39 × selftest OK** (38 servers + `all`).

## Kind (cluster `kind-agentos`) — BLOCKED, not run

- Merge commit `cdec22bd` (parents `201c17f1`, `c1a402b9`); pre-commit hook passed (A secret scan … H status board), no `--no-verify`.
- Kind lock taken; `deploy-fast.sh api worker ui-v2 bff` started 07:15 (+07). During the four image builds the Docker Desktop engine went down: from 00:29:54Z (07:29 +07) the backend log only has `returning engine error`, and `docker version` answers `Error response from daemon: Docker Desktop is unable to start` (4 probes over ~2 min). The kind cluster (and the v2 `ho-agentops` cluster, which runs in the same Docker) is therefore unreachable (`kubectl --context kind-agentos` → TLS handshake timeout).
- Not restarted from here: restarting Docker Desktop also takes down/up the live v2 cluster — B's call. The stuck deploy and its `docker build` clients were stopped, the kind lock released. Nothing was applied to the cluster (the `mcp-mocks.yaml` apply failed on the same timeout).
- **Not yet proven on kind:** `make e2e-local-quick`, the factory lane, the 10-workflow golden sample through the ingress (one per worker). To resume once Docker is up: `./scripts/deploy-fast.sh api worker ui-v2 bff`; `docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev . && kind load docker-image mcp-mock:dev --name agentos`; `kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml` (adds `mcp-mock-lc-inside-service`) + restart the 3 existing mocks; re-seed `hr-leave-request` (new `lc-inside-service` server, `transport='aegis'`); then the lanes and `tmp/e2e4/golden_all.py <out> <10 workflow ids>` as in `digital-worker-factory-e2e-4b.md`.

## Open questions / debt
- OQ-merge-1 (B): restart Docker Desktop so the kind proof can run (affects the live v2 cluster too).
- No new TD row: the 2 red SoT guards are TD-1857 (pre-existing on `origin/ci`).

## E2E-4c (post-merge) — kind `kind-agentos`, 2026-10-26

Branch `feat/digital-worker-factory-lib` @ `8b2c3435` (merge `cdec22bd`) + fix commit `0319905e`. Docker Desktop restarted by B before this slice; the kind lock was held for the whole run and released at the end. `agentos-external` and every `*agentops*` target untouched. Driver scripts: `tmp/e2e4/*`, `tmp/e2e4b/*` (gitignored), plus `tmp/e2e4c/golden_all.py` (= `tmp/e2e4/golden_all.py` with `wf_leave_%` added so ci's `hr-leave-request` workflow is scored too). Raw logs: `tmp/e2e4c/`, `tmp/e2e-local/<ts>/`.

### Steps
| Step | Result | Evidence |
|---|---|---|
| pods healthy after the Docker restart | all Ready, `/api/healthz` 200 | `kubectl get pods -n agentos` |
| `deploy-fast api worker ui-v2 bff` | rc 0 | `tmp/e2e4c/deploy.log` |
| mcp-mock image (selftest) + kind load + `mcp-mocks.yaml` + 4 mock restarts | **39 × selftest OK**, `MOCK EXIT 0`; NEW pod `mcp-mock-lc-inside-service` 1/1 | `tmp/e2e4c/mock.log` |
| internal mcp-gateway `helm upgrade` (branch values) | rev **11** deployed + restart (values unchanged since rev 10) | `tmp/e2e4c/gw-helm.log` |
| catalog refresh | fptshop **123** (118 gateway + 5 aegis `lc-inside-service`), long_chau 118, disabled [] | after F18 |
| 39 library packs install → trial → publish | **39/39/39 rc 0** (first pass: trial **0/39** → F19) | `tmp/e2e4c/seed_library2.log` |
| 16 worker packs | 0 REFUSED; published per worker W1 4 · W2 13 · W3 7 · W4 2 · W5 11 · W6 7 · W7 3 · H4 1 · H5 1 · H6 2 · H7 1 · H8 2 (= E2E-4b) + `wk_hr_leave_v1` 1 (`lc-inside-service` `transport=aegis`, base_url = the kind mock) | SQL |
| credentials | instances 27 · pairs 50 · 81 bindings `worker_ready=True` (fake PATs, none printed); RBAC A-1 already present | `tmp/e2e4c/creds.log` |

### Lanes
| Run | Result | Evidence |
|---|---|---|
| `make e2e-local-quick` #1 (before F18) | 11/13: **mcp_admin 5/6** (`Cổng trả N công cụ` not visible), **mcp_onboarding 1/2** (`/admin/mcp/refresh` ReadTimeout, BFF `502 core_unavailable`) | `tmp/e2e-local/20261026-080640-20767` |
| `make e2e-local-quick` #2 (after F18) | **ALL 13 PASS**: golden2 49/49 · teach_byot 25/25 · device1 48/48 · device2 84/84 · device_recon 26/26 · parity 20/20 · sso 18/18 · mcp_admin 6/6 · mcp_onboarding 50/50 · factory 14/14 · mcp_credentials 6/6 · capability_review 6/6 · intent_settings 4/4 | `tmp/e2e-local/20261026-083610-31445` |
| mcp_onboarding after the boot seed (`demo pack seeding done (0 failed)` 08:42:47) | **50/50** | `tmp/e2e-local/20261026-084507-35671` |
| device1/device2/device_recon on the rebuilt edge-gateway | 48/48 · 84/84 · 26/26 | `tmp/e2e-local/20261026-093817-53910` |

### Workflow golden through the ingress (every published workflow, ticket polls paused)
| | Pass | Broken exit 1 |
|---|---|---|
| factory workflows (E2E-4b set) | **53/54** — only `wf_hr_08` 0.875 (case `h08_maternity_scan_ocr_match`, `OCR không chạy được (image_undelivered)`, kind-bound, OQ-E4b-1) | **54/54** |
| + ci's `wf_leave_request` (aegis Inside) | 1/1 | 1/1 |
| **Total** | **54/55** | **55/55** |
Same as E2E-4b: no regression. Evidence `tmp/e2e4c/golden_{ams,hr}.log`, per-workflow `*.score.log`.

### Cowork path (ci's merged lane `sheet_row_enrich`, synthetic parts only — SR-1/SR-5 open real public pages)
- First run SR-2/SR-3: 15/19 — `SR-2.2/SR-3.3` the re-signed pack never reached the machine; edge-gateway log `core API call device returned a body this build cannot parse: unknown field read_origins`. Root: **stale kind image** — `agentos-edge-gateway:dev` was built 2026-10-22, `policy-pack.schema.json` gained `allowlist.read_origins` on 2026-10-25 (ci, `5d0c73ef`); the code in the tree already parses it. Environment, not code: `deploy-fast edge-gateway` (rc 0).
- Rerun SR-2 + SR-3 + SR-4: **37/37** (SR-2 200 rows `partially_failed` {ok 197, partial 1, failed 2}; SR-3 grant/revoke ⇒ `allowlist_miss` ×3; SR-4 breaker + retry chip ⇒ one run, `succeeded`). `tmp/e2e4c/cowork_sr2.log`.

### Fixes (commit `0319905e`; §13.3)
| # | Failure on kind (count) | Root (layer, file) | Why not caught before | Fix | Red-on-revert |
|---|---|---|---|---|---|
| F19 | `maintainer_cli trial` **39/39** library packs: `ModuleNotFoundError: tools.mcp_mock.file_refs` in the api pod | Tool/image: the merge split `file_refs.py` out of `tools/mcp_mock/__init__.py` (size budget) but `infra/docker/api.Dockerfile` copies an explicit file list | the existing guard `test_image_ships_tool_contracts` WAS red after the merge, but it was not in the merge gate set | `file_refs.py` added to the COPY; the guard now walks the package's relative imports **transitively** and joins `\`-continued COPY lines | HEAD Dockerfile → **1 failed**; fixed → 3 passed. Trial 0/39 → 39/39 |
| F18 | refresh of a tenant with an aegis server ≈ **90 s** (`mcp aegis refresh failed server=lc-inside-service reason=timeout`) ⇒ BFF 502 ⇒ `mcp_admin` + `mcp_onboarding` red; api → mock dial times out | Security/network: `refresh_catalog` lists an aegis server's tools DIRECTLY from the api pod; the api NetworkPolicy allows only the gateway (the worker policy allows the whole namespace, so runs were fine) | ci's aegis slice had no kind check of the api egress; nothing tested pack ↔ mock ↔ policy | kind overlay `agentos-api/values-local.yaml` egress to pods labelled `mcp-transport: aegis` port 8000; the label on the `mcp-mock-lc-inside-service` pod template. NEW `test_kind_aegis_egress.py`: every pack server with `transport=aegis` → its kind mock Service → pod labels/port → a rule of the rendered api NetworkPolicy | revert values → **1 failed**; revert label → **1 failed**; fixed → 1 passed. Refresh 90 s → **0.3 s**; lanes 11/13 → 13/13 |
Gates: `test_image_ships_tool_contracts.py` + `test_kind_aegis_egress.py` + every suite naming `Dockerfile`/`mcp_mock` (39 files) on :5434 `-n 0`: **1232 passed** (before F18's test was added) and 3 + 1 passed after; ruff clean; pre-commit hook passed (A secret scan CLEAN … H status board).

Kind-only actions: api `deploy-fast --helm api` (picks up F18), `mcp-mocks.yaml` re-applied, edge-gateway rebuilt, 4 ticket polls **paused** (left paused, as after E2E-4b).

### Open questions / new debt (orchestrator to ledger)
- **OQ-E4c-1 (B/DevOps, P1):** on CI the api must reach the aegis host (`AGENTOS_MCP_AEGIS_BASE_URL`) — add it to the api egress (`networkPolicy.extraEgress`) in the CI overlay; not in `docs/devops-deployment/ci-factory-config-diffs/` yet (`unverified` whether ci's own config already has it).
- **D-E4c-1 P2:** an unreachable aegis server stalls `POST /admin/mcp/refresh` for ~90 s (dial timeout, apparently twice) and the BFF answers 502 — bound the aegis listing (short connect timeout, report it in `skipped`) so one dead upstream does not fail the whole refresh.
- **D-E4c-2 P3:** `deploy-fast` default targets omit `edge-gateway`; a contract change (`read_origins`) left the kind gateway stale for 4 days — e2e preflight could compare the image's build time with the newest `contracts/schemas` change.
- **D-E4c-3 P3:** the merge gate set missed an image test; add `test_image_*` / `test_kind_*` to the factory gate list.
