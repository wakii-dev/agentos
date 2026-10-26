# digital-worker-factory — E2E-4 (kind, real ingress, whole factory branch) — 2026-10-25

Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `0c44d778` + the uncommitted fixes below · cluster `kind-agentos` (kind lock held for the whole slice; released at the end). **Nothing committed.** Driver scripts are local (`tmp/e2e4/*.py|sh`, gitignored); raw logs are under `tmp/e2e4/` and `tmp/e2e-local/<ts>/`.

> The `docs/project/tracker.{md,html}` diff in this worktree (row 0c "Cổng gửi use case") is **not mine**. I did not touch the tracker or the spec status.

## Step 1 — deploy + top-down health
| Check | Expected | Actual | Evidence |
|---|---|---|---|
| api/worker `--helm` (new `AGENTOS_PLATFORM_ENVIRONMENT`), ui-v2/bff | rolled out | ✅ | `deploy-fast … ✓ all done in 159s`, `ui-v2 ✓ / bff ✓`. `secret.yaml` copied with `cp` only |
| mcp-mock image rebuilt + kind-loaded, `mcp-mocks.yaml` applied, 3 mock Deployments restarted | 3 × 1/1 | ✅ | `mcp-mock`, `mcp-mock-inside`, `mcp-mock-ssc` Running |
| internal mcp-gateway `helm upgrade` with branch `values-local.yaml` | 36 targets | ✅ | rev 9, configmap `host: http` ×36, pod restarted. `agentos-external` untouched |
| pods Ready, no restarts | all 1/1 | ✅ at start | `kubectl get pods`. Later the worker was **OOMKilled once** after ~2.5 h / ~400 runs (exit 137) — debt D-6 |
| ingress | 200 / 401 | ✅ | `/api/healthz 200`, `/` 200; `mcp/credentials`, `admin/mcp/endpoints`, `admin/intent-settings`, `capabilities/cards`, `workflows` → 401; pod `AGENTOS_PLATFORM_ENVIRONMENT=ci` in api + worker |
| clean logs | no Traceback | ❌→✅ | worker: `CredentialExpiryWorkflow … TypeError: tzinfo argument must be None or of a tzinfo subclass, not type '_RestrictedProxy'` → **F1**; api boot killed by liveness in a loop → **F3** |

## Step 2 — seed
| Check | Expected | Actual | Evidence |
|---|---|---|---|
| 39 library packs: install → maintainer trial → publish, both tenants (CI runbook order S-1a) | rc 0 ×117 | ✅ | `39 rc_install=0 · 39 rc_trial=0 · 39 rc_publish=0`; DB: 109 definitions, `skill_versions` published fptshop 127, long_chau 127 |
| 16 worker packs | rc 0 | ❌→✅ | first pass: H6 `REFUSED … 'company_code' không phải tham số` (stale kind catalog → catalog refresh, D-1); W2 + W4 `REFUSED … table ams_conclusions: already installed … by pack 'ams-w3-…'` → **F2**. After F2: all 16 installed |
| endpoints: `scripts/import_mcp_endpoints.py`, env `ci` → mocks | 36 create, unresolved [] | ✅ | workbook built from the kind gateway targets, run in the api pod (sheet module copied to `/tmp`); dry-run `36 rows checked` → `--apply --actor admin.platform` `applied: 36 rows written` → `--render-gateway ci`: `ci 36 unresolved []`; DB `ci|ready|36` |

## Step 3 — owner credentials + publish
| Check | Expected | Actual | Evidence |
|---|---|---|---|
| headers on every owner-secret server (admin PATCH) | set | ✅ | 35 PATCHes (`X-<Server>-Token`). Before F5, each PATCH took **130–220 s**; after F5 it took 0.1–0.2 s |
| register + bind through the API, cross-tenant via X1 (`?tenant=`) | bound | ✅ | 27 instances, e.g. `long_chau wk_ams_w4.long_chau rsa-by-project owner=finance.lead door=X1 bound=2`, `fptshop wk_ams_w6.fptshop outside owner=lc.operator door=X1 bound=1`. No runtime-writer bypass this time (OQ-E3-1 closed in practice) |
| publish | declared counts | ✅ | `POST /workflows/{id}/publish` as admin published the long_chau instances. For fptshop instances: admin (home long_chau) got 404 and the owners got 403 (`workflow.publish_wide`), see OQ-E4-3. The pack re-install published them through the credential gate |
| ready counts (unique workflows published) | W1 4, W2 13, W3 7, W4 2, W5 11, W6 7, W7 3, H4 1, H5 1, H6 2, H7 1, H8 2 | ✅ **all 12 match** | SQL `count(distinct …) status='published'`: W1 4 · W2 13 · W3 7 · W4 2 · W5 11 · W6 7 · W7 3 · H4 1 · H5 1 · H6 2 · H7 1 · H8 2 (H1/H2 0, as declared) |
| per-tenant published instances | — | fptshop **22**, long_chau **49** | SQL |

Kind-only workarounds (not in the repo): the packs say owner `khoipd`, who has no kind account. 16 instances (+ their workflows) were re-assigned by SQL (= Portal re-assign): W2/W4 → finance.lead, W5/W6.fptshop → lc.operator, H2/H5–H8 → hr.lead. Runbook A-1 was applied through `PUT /admin/rbac-permissions`: `runs.trigger` += hr.operator, hr.lead; `approvals.decide` and `inbox.read` += hr.approver, hr.lead.

## Step 4 — `make e2e-local-quick` + factory lane
| Lane | Expected | Final run (final images) | Evidence |
|---|---|---|---|
| golden2 · teach_byot · device1 · device2 · device_recon · parity · sso · mcp_admin · mcp_onboarding · factory · mcp_credentials · capability_review · intent_settings | all PASS | see **FINAL LANES** below | first run: 5 red → device2 (no `esbuild` in worktree: symlinked the main checkout's `node_modules`), mcp_admin / mcp_credentials (my branch added a 2nd "Chuỗi (tenant)" field and an X1 checkbox → **F10** locators), mcp_onboarding (api starved by the 2-min PATCHes → **F5**), factory (lane golden `pack_id` of an unshipped pack → **F10**; plus `search=4` because the publish/boot re-armed the W1 polls, D-3). Rerun: device2 60/60, mcp_admin 6/6, mcp_onboarding 50/50, factory **14/14**, mcp_credentials 6/6 |

FINAL LANES (`make e2e-local-quick`, final images, `tmp/e2e-local/20261025-195027-16289`): golden2 **49/49** · teach_byot **25/25** · device1 **48/48** · device2 **60/60** · device_recon **26/26** · parity **20/20** · sso **18/18** · mcp_admin **6/6** · factory **14/14** · mcp_credentials **6/6** · capability_review **6/6** · intent_settings **4/4** · mcp_onboarding 14/16. The onboarding failure was activation `chưa có kết nối Inside (HR)` inside the ~6-minute **background boot seed window**: device1 restarts the api, and the boot seed flips fptshop `inside` to `skill_owner_secret` (HR packs) and then back to `user`. This is OQ-E4-1, made visible by F3. Rerun after the seed finished (`demo pack seeding done` 19:57:33): **mcp_onboarding 50/50** (`tmp/e2e-local/20261025-195926-19769`). Plus reference_tables 4/4 and factory_admin 7/7 (full-run-only lanes).

## Step 5 — workflow golden through the ingress (every published workflow, `--container worker`)
| Worker | Pass | Broken exits ≠0 | Remaining reds (cause) |
|---|---|---|---|
| W1 | **4/4** | 4/4 | — |
| W2 | **12/13** | 13/13 | INC-14.1 `ams_rejects_no_check` expects `run.status=failed` after a rejection; the durable engine ends `succeeded` (OQ-G3, B) |
| W3 | **7/7** | 7/7 | — |
| W4 | **2/2** | 2/2 | — |
| W5 | **11/11** | 11/11 | — |
| W6 | **5/7** | 7/7 | SR-05.1, SR-10.1 `calls.jira_get_issue 1 vs 2`: the detached W1-04 hand-back child's call lands in the same mock counter (harness attribution, D-4) |
| W7 | **3/3** | 3/3 | — |
| H4 | 0/1 | 1/1 | WF-HR-02: the runner sends a file input as inline rows (`upload input 'file': no readable file`); the Portal upload works (D-5) |
| H5 | **1/1** | 1/1 | — (after F7: hr.lead decides the QHLĐ step) |
| H6 | 1/2 → **WF-HR-12 0** · WF-HR-08 0 | 2/2 | HR-08: `RefError … kho đối tượng ngoài nền tảng` (mock `dataset_ref`/attachment refs `minio://mock/…`, OQ-E4-2). HR-12: rejected-run row (OQ-G3) |
| H7 | 0/1 | 1/1 | WF-HR-10 RefError (OQ-E4-2) |
| H8 | **1/2** | 2/2 | WF-HR-13 RefError (OQ-E4-2) |
| **Total** | **46/54** | **54/54 exit 1** | first full run: 15/54 — 31 fixed by F4, F6, F8, F9 and the A-1/tenant/driver corrections |

## Step 6 — real chains
| Check | Expected | Actual | Evidence (`tmp/e2e4/chain4*.log`) |
|---|---|---|---|
| W1 ticket polls → W2/W5/W6 targets (5 mock tickets, 2 polls × 2 tenants) | 1 run/ticket, right targets | ✅ 4/5 dispatched; 1 fail-loud | `T-1 đúng một run W1-01 cho mỗi ticket` · `T-3 run_spawns fptshop=2 long_chau=3`. FADS→`wf_ams_inc_08_1.fptshop` (degraded: AMS gives PL, by design) · TADS→`wf_ams_inc_07_1.long_chau` succeeded → W1-02 degraded (no transition name, by design) · TADS→`wf_ams_sr_09_1.long_chau` succeeded → W1-04 succeeded · VADS→`wf_ams_sr_01_1` (W5) succeeded → W1-04 succeeded · FADS-…5 W1-01 **failed** `extract_fields: Kết quả extraction thiếu hoặc thừa trường` (LLM field set, fails loud; D-7) |
| cross-tenant | 0 | ✅ 0 | `T-2 wrong=[]`, `X-1 cross=[]` |
| L3 writes before approval | 0 | ✅ 0 | `G-1 early_l3_writes=0` (catalog level ≥ L3 joined to tool_invocations) |
| owner identity / PAT | acting_as = owner | ✅ | `O-1 n=36 acting_as=['finance.lead','lc.operator']`, `O-2 … mọi lời gọi có credential của chủ n=36`, `J-1` comments on TADS/VADS keys (mock refuses without `X-Jira-Token`) |
| H6 SSC trigger per tenant | tenant-scoped | ✅ dispatch / ❌ run | cursor `fptshop … company_code=FPTSHOP`, `long_chau … company_code=LONGCHAU`; `run_spawns fptshop 1 (SSC-MOCK-0101), long_chau 2 (0104, 0106)`; all 3 runs then fail on RefError (OQ-E4-2) |
| one HR approval flow | approve → done | ✅ | H5 WF-HR-07 golden 6/6 incl. the `hr.lead` QHLĐ approval (after F7); H8 WF-HR-14 golden PASS (hr.approver); also through the Portal (step 9) |

## Step 7 — intent (real H100; tier OFF: `intent.decision_enabled` default false; scratch DB `agentos_intent_eval4`, migrated ×2, dropped)
| Set | strict | wrong_route (effectful) | kb_misroute | clarify_precision | family | ECE | verdict |
|---|---|---|---|---|---|---|---|
| golden 330 | 0.9091 | 0.0152 (**0.0000**) | 0.0000 | 0.7200 | 0.9879 | n/a (0 T1 turns) | FAIL (strict, clarify_precision) |
| heldout 135 | 0.7852 | 0.0222 (**0.0000**) | 0.0000 | 0.5652 | 0.9778 | n/a | FAIL |
| factory 192 | 0.5573 | 0.0677 (**0.0000**) | 0.0000 | 0.9167 | 0.9010 | n/a | FAIL |
Lenient: the intent scorer reports no lenient metric. The closest is the clarify-with-the-right-label share, e.g. golden `of which elicited 0.1030`.

**Bake-off** (`intent_bakeoff run --sets golden,heldout,factory --modes vi,en,bilingual --tiers decision,guard`, rc 3 = no candidate passed): `selected: none (decision stays OFF; T-20b)`.
- golden strict: retrieval_only 0.8485 · decision@decision 0.8333 (ECE 0.62) · decision@guard 0.8182 (ECE 0.71).
- Every candidate fails the gate (strict < 0.95, ECE > 0.05, kb_misroute > 0.03 for guard).
- Effectful wrong routes are 0 for every candidate.
- `decision@jev_class` was skipped (no endpoint, spec OQ-7).
- **The tier was not enabled.** Report: `tmp/e2e4/intent/bakeoff/bakeoff.{json,md}`.

## Step 8 — Playwright admin screens (through the UI)
| Screen | Result | Evidence |
|---|---|---|
| Bảng tra cứu (`reference_tables`) | ✅ 4/4 | lane `reference_tables` (newly wired in `e2e-local.sh`; the spec existed, the lane did not) |
| Định tuyến ý định (`intent_settings`) | ✅ 4/4 | lane |
| Địa chỉ hệ thống theo môi trường (MCP endpoints) | ✅ | NEW `e2e/factory-admin.spec.ts`: page says CI; the "Đang gọi" cell shows the mock URL; edit the CI note through the form → "Đã lưu địa chỉ…" → API shows it → restored |
| Kết nối theo đơn vị (X1) | ✅ | same spec: finance.lead "Đơn vị" picker → `GET /mcp/credentials?tenant=long_chau` 200 with items; `/workforce/wk_ams_w2.fptshop` shows regions "Đơn vị fptshop" + "Đơn vị long_chau" · lane `factory_admin` **7/7** |

## Step 9 — team-guide sample through the Portal chat (`e2e/team-guide-sample.spec.ts`)
| Flow (guide row, "Đúng" case) | Result | What differed from the guide |
|---|---|---|
| AMS W2 `wf_ams_inc_08_1` (finance.lead) | ✅ succeeded | The chat shows **no form and no "Đồng ý"**: Tím says "em cần thêm: issue_key, project_key…" and gives the link **Mở «…» để nhập thông tin**, which opens the run form. Before **F11** that link was missing for every HO-shared workflow (instance id contains `.`) |
| AMS W3 `wf_ams_inc_12_1` | ✅ succeeded via **Cách 2** | The guide's sentence "giao dịch thu hộ đã có tiền nhưng chưa cập nhật trạng thái cuối" routes to the **run-status** answer ("3 lượt chạy gần nhất…"), not to the workflow: an intent misroute (OQ-E3-3 family) |
| AMS W6 `wf_ams_sr_12_1` + finance.approver | ✅ succeeded | Before **F12** the run failed `'SKU-MOCK-1001' is not of type 'array'` (the form sent text). Approval = "Duyệt trước khi gửi" notice ✓ |
| HR H8 `wf_hr_14` + hr.approver | ✅ succeeded | link → form ✓, `s03_approval` by hr.approver ✓ |
| HR H6 `wf_hr_12` + hr.approver | ✅ succeeded | The chat parks a **confirm card at once**: no form, and the guide's "Kỳ 2026-09" is never asked |

Approvals UI vs guide:
- Tab: the UI says **"Chờ duyệt"**; the guide says "Chờ tôi duyệt".
- Fields: the UI says **"Nhóm lý do"** + **"Ghi chú lý do"**; the guide says "Lý do / Ghi chú".
- Button: the UI says **"Đồng ý duyệt"**; the guide says "Phê duyệt".

The guide's §3 "Cách 1" (form inside the chat) describes the Cowork door, not the Portal. I have not edited the guide.

## Fixes (§13.3: reproduced on kind → root by layer → one generic fix → red-on-revert)
| # | Failure on kind | Root (layer) | Fix | Red-on-revert |
|---|---|---|---|---|
| F1 | every daily-job tick failed: `CredentialExpiryWorkflow` / `WorkflowOcrExpiryWorkflow` TypeError `_RestrictedProxy` | Orchestration: `ZoneInfo` imported inside the sandboxed `run` (passing it through was not enough) | `triggers/workflows.job_day()` = `workflow.now()+JOB_UTC_OFFSET` (fixed UTC+7, pinned against tzdata) for both workflows | NEW `test_dwf_daily_job_sandbox.py` (executes both in a time-skipping server): revert → 2 failed (timeout) |
| F2 | W2/W4 refused behind W3's `ams_conclusions` | Generator: one team table split across N packs, but the loader gives a name to one pack per tenant | `<team>_<worker>_conclusions` (`_pack_from_template_{flow,parts,build}`); W3 overlay refs + 5 W3 workflows **1.1.0→1.2.0**; packs regenerated. NEW lint check: table name shipped by another pack into a shared tenant | `test_s1e_conclusions` (+2) / `test_s3_w2_pack` (+1 PG side-by-side install): reverted packs → 7 failed |
| F3 | api pod killed by liveness in a loop (boot seed of 55 packs > 75 s); one bad demo pack aborted the rest | Orchestration: synchronous boot seeding | `_app_bootstrap.start_demo_pack_seed` (daemon thread), per-pack try, library packs skipped | NEW `test_demo_pack_boot_seed.py`: revert → 2 failed |
| F4 | 19 hand-off cases `steps.<id>_handoff.status = <missing>` | Eval harness view (handoff = no activity, no step row) | `build_view`: `{"handoff": true, run_id}` ⇒ succeeded | `test_workflow_golden_score` +1: revert → 1 failed |
| F5 | admin catalog write (header PATCH, allow-list, "Làm mới danh mục") **130–220 s**, which broke the mcp_admin/onboarding lanes and starved the api | Context: `refresh_tool_examples` deleted + re-embedded every tool of the tenant on each write | write only the **difference** (unchanged (tool, label, text) keeps its row) | NEW `test_mcp_admin_tool_examples::…only_the_examples_that_changed`: revert → 1 failed; `test_mcp_chat_tool` updated to the new contract. PATCH now **0.1–0.2 s** |
| F6 | W5 goldens: `POST /workflow/__reset` 404 (all 22 files); HR goldens controlled the shared `mcp-mock/inside` while the gateway calls `mcp-mock-inside` (all `calls.*` read 0) | golden data | 22 W5 goldens drop `workflow`; 14 HR goldens point inside/ssc at the gateway's targets. NEW tests: every key is a fixture server (offline doubles only for unpublished), every base == the gateway target | revert → 22 failed / 14 failed |
| F7 | `hr.lead` (QHLĐ approver of WF-HR-07) decide → 403 "run belongs to another user" | Governance/API: run access knew only `*.approver`/`*.auditor` roles | `routes_runs_views._holds_an_approval_role_of` (approver_role of an approval of THIS run, same tenant; decide still asserts the assignment) | `test_run_user_isolation` +1 (PG): revert → 1 failed |
| F8 | W5 (per-tenant pack) hand-off to `wf_ams_w1_04.long_chau` scored as wrong target | harness: tenant only from the run id suffix | runner records `tenant`; score uses it | +1 test: revert → 1 failed |
| F9 | failed runs lost their outputs (evidence) · guard-false approvals auto-approved by `system` read as present · skip markers read as `$present` | harness view parity with the offline engine | `build_view` merges step-row outputs, ignores `decided_by=system`, `_skip_marker` ≠ present | +3 tests: revert → 4 failed |
| F10 | lane/spec drift caused by the branch | e2e | factory lane golden: no `pack_id` (unshipped pack); `mcp-admin.spec` `exact: true`; `mcp-credentials.spec` `#cred-consent`; lanes `reference_tables`, `factory_admin` wired in `e2e-local.sh` + Playwright projects | lanes red → green |
| F11 | Portal chat "Mở «…» để nhập thông tin" link silently dropped for every HO-shared workflow | FE validation (`isPortalPath` refused `.`) | segments may carry inner dots; `..`/edge dots still refused (Portal) | `IntentCards.test` +1: revert → 1 failed |
| F12 | run form sent `array`/`object` inputs as text (SR-12.1 `sku`, W1-02 `labels`, W1-01/HR-08 `ticket`, 40 × `shop_info`) | FE ↔ workflow input contract | `runFormModel.structuredValue`: comma list / JSON object, inline error, hint | `WorkflowRun.typed.test` +1: revert → 1 failed |
| F13 | new workflows of a re-assigned worker went to the pack owner | Loader | `_seed_workflow` owner = worker ROW owner, else the pack's | `test_dwf_wire_owner` +1: revert → 1 failed |
User guides (VN + EN) updated for F11/F12.

## Gates after fixes
- Factory suites + every touched suite on PG :5434, `-n 0`:
  - first run: **`1 failed, 3063 passed, 9 skipped in 500.38s`**. The failure was `test_mcp_chat_tool` pinning the old delete-all contract; it was updated to the F5 contract → `16 passed`.
  - earlier run of the brief's factory set: `1940 passed, 1 skipped`.
- `pack_from_template.py --check` rc 0 · `pack_lint packs/*.json` 55/55 OK rc 0.
- ui-v2: `npm run check:fe` rc 0; `npm run test` **164 files / 1431 tests passed**.
- ruff clean on every changed `.py`.
- `secret-scan.sh` over changed + new files: `BLOCK=0 WARN=0 INFO=3 CLEAN`.

## Files changed (uncommitted)
- **Code:**
  - `services/runtime/triggers/workflows.py`
  - `services/api/_app_bootstrap.py`
  - `services/api/routes_runs_views.py`
  - `services/runtime/ai/mcp_tool_examples.py`
  - `services/runtime/workforce_seed/loader.py`
  - `services/runtime/ai/eval/workflow_golden_{data,run,score}.py`
  - `scripts/_pack_from_template_{build,flow,parts,conclusions}.py`
  - `scripts/_pack_lint_{context,workflow}.py`
  - `scripts/e2e-local.sh`
  - ui-v2 `src/components/kb/IntentCards.tsx`, `src/components/runs/runFormModel.ts`, `playwright.config.ts`
- **Data:**
  - packs + drafts + overlays W2/W3/W4
  - 36 goldens
  - `scripts/e2e/fixtures/factory/golden.jsonl`
- **Tests:**
  - new: `test_dwf_daily_job_sandbox.py`, `test_demo_pack_boot_seed.py`, `e2e/factory-admin.spec.ts`, `e2e/team-guide-sample.spec.ts`
  - edited: `test_s1e_conclusions`, `test_s3_w2_pack`, `test_dwf_wire_owner`, `test_run_user_isolation`, `test_workflow_golden_{run,score}`, `test_mcp_admin_tool_examples`, `test_mcp_chat_tool`, `IntentCards.test`, `WorkflowRun.typed.test`, `e2e/{mcp-admin,mcp-credentials,reference-tables}.spec.ts`
- **Docs:** `docs/guide/{user-guide,agentops-user-guide}.html`, this handoff.

## Cluster state left behind
- Catalog: refreshed for both tenants. **The refresh disabled 22 `agentos-external` tool rows** (meta/tiktok/zalo/acme, `source=gateway`); they come back when that branch refreshes.
- Library: 109 definitions published. Packs: 16 installed; 71 instances published.
- Credentials: fake PATs, label `e2e4-mock`, bound.
- Registry: `mcp_endpoints` holds 36 `ci` rows pointing at the mocks.
- RBAC: A-1 applied.
- Polls paused: W1 + H6 ticket polls, all 4 schedules.
- Strategy state: fptshop `inside`/`ssc` = `user`, which is the state after any api boot.
- Worktree: `secret.yaml` copied into api/worker (gitignored); `apps/cowork-extension/node_modules` symlinked to the main checkout.
- Scratch intent DB dropped.

## Open questions / new debt (orchestrator to ledger)
- **OQ-E4-1 (B, P1): `token_strategy` is one value per (tenant, server).** It conflicts as follows:
  - The HR packs declare `inside`/`ssc` = `skill_owner_secret`; `hr-leave-request` (golden2) declares `user`. The last install wins.
  - Every kind api boot flips fptshop back to `user`. Then the HR fptshop workflows publish without inside/ssc credentials and fail at run time.
  - With the HR state set, golden2 fails **30/49** (evidence `tmp/e2e-local/20261025-184352-91860`). CI does not seed hr-leave-request, so CI is consistent.
  - The fix is a design decision: either a per-usage strategy, or the loader refuses a conflicting declaration.
- **OQ-E4-2 (B, P1): MCP-returned file refs.** The mock answers `minio://mock/…`, and `object_refs` refuses any bucket that is not the platform's. As a result **WF-HR-08, HR-10 and HR-13 cannot complete on kind or CI with mocks**, and the H6 SSC polls spawn runs that fail. Decide who brings a system's file into the platform store (gateway download? mock seeding into MinIO?).
- **OQ-E4-3 (B, P1, CI runbook S-2.3): publishing fptshop instances.** On kind, nobody in fptshop holds `workflow.publish_wide`, and admin.platform (long_chau) cannot see fptshop workflows (404). Only a pack re-install published them. Name the CI publisher, or document "re-install after binding".
- **OQ-G3 (B): terminal status of a rejected run.** INC-14.1 and HR-12 goldens assert behaviour the engine does not have.
- **D-1 P2:** pack seed validates trigger queries against a stale DB catalog. Refresh the catalog before seeding after a mock change (add this to the runbook).
- **D-2 P2:** the Cowork `cards.ts::isPortalPath` and Rust `ipc_links.rs::portal_url` still refuse `.`. Cowork links to HO-shared workflows are dropped there as well (F11 fixed the Portal only).
- **D-3 P2:** publish and boot re-arm paused ticket polls. Reproduced again here: they polluted the factory lane's `search` count.
- **D-4 P2:** the golden harness cannot attribute mock calls of detached hand-off children (SR-05.1/SR-10.1). A child can also leak calls into the next case after `__reset`.
- **D-5 P2:** the golden runner does not upload file inputs (WF-HR-02).
- **D-6 P1:** the worker was OOMKilled after ~2.5 h / ~400 runs on kind. Memory growth is unexplained.
- **D-7 P2:** `extraction_contract` fails the whole W1-01 run when the model omits or adds one field (1/5 on the chain). It could degrade per field instead.
- **D-8 P3:** the Portal chat never renders a `form` card; it uses the workflow-page link, as designed. The team guide §3 describes the Cowork flow; it needs a Portal variant and the approval-dialog labels.
- **D-9 P2:** the intent misroute "giao dịch thu hộ đã có tiền…" → status (guide sentence for INC-12.1).
