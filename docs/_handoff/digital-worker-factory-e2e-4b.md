# digital-worker-factory — E2E-4b (kind, correctness + memory + capacity) — 2026-10-25/26

Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `f1507907` + the uncommitted fixes below · cluster `kind-agentos` (kind lock held for the whole slice, released at the end). **Nothing committed. Tracker/spec status untouched.** Driver scripts are local and gitignored (`tmp/e2e4b/*.py|sh`, reusing `tmp/e2e4/*`); raw logs and per-step reports are under `tmp/e2e4b/`.

## Part A — correctness

### A1. Deploy + seed
| Check | Expected | Actual | Evidence |
|---|---|---|---|
| api/worker/ui-v2/bff deployed | rolled out | ✅ | `deploy-fast … DEPLOY EXIT 0`; worker `import services.runtime` → `psycopg loaded: False` (AD-S5-5 live) |
| mcp-mock image rebuilt + kind-loaded + 3 mock Deployments restarted | 3 × 1/1 | ✅ | `MOCK EXIT 0`; all 3 mocks list `download_file` in `tools/list` |
| mcp-gateway helm-upgrade if values changed | — | values unchanged since E2E-4 → not needed at first; **changed by F14** → `helm upgrade` rev 10 + restart | configmap carries `download_file` ×2 |
| catalog refresh | both tenants | ✅ | `fptshop seen 118 upserted 118 disabled []`, same for long_chau |
| 39 library packs: install → trial → publish | rc 0 ×117 | ✅ | `39 rc_install=0 · 39 rc_trial=0 · 39 rc_publish=0` |
| 16 worker packs | rc 0 | ✅ | 0 REFUSED; owners kept from E2E-4 re-assign (F13): hr.lead 20, finance.lead 35, lc.operator 30 workflows |
| published per worker | W1 4 · W2 13 · W3 7 · W4 2 · W5 11 · W6 7 · W7 3 · H4 1 · H5 1 · H6 2 · H7 1 · H8 2 | ✅ all 12 match | SQL `count(distinct …) status='published'`; `mcp_usage_strategies` 168 rows; `download_file` tool rows 10 per tenant |
| credentials bound | every owner-secret usage | ✅ | `instances 27 · pairs 50 · to patch 0 · 81 bindings, worker_ready=True` (no PAT printed) |
| RBAC A-1 | present | ✅ | already applied (before = after) |

### A2. Gateway forwards `X-AgentOS-Run` (D-4)
✅ **Verified.** One W3 case through the ingress: mock `/__stats` `calls_by_run = {"run_8471b1f545ce47a0": {"rsa-ecom.list_bill_payments": 1}}` (and the same run for `pim`, `jira-confluence`) — the gateway forwards the header to the target.

### A3. Workflow golden through the ingress (every published workflow, final images)
| Worker | Pass | Broken exits ≠ 0 | E2E-4 → now |
|---|---|---|---|
| W1 | 4/4 | 4/4 | = |
| W2 | 13/13 | 13/13 | 12 → 13 (INC-14.1, AD-S5-4) |
| W3 | 7/7 | 7/7 | = |
| W4 | 2/2 | 2/2 | = |
| W5 | 11/11 | 11/11 | = |
| W6 | 7/7 | 7/7 | 5 → 7 (SR-05.1/SR-10.1, D-4) |
| W7 | 3/3 | 3/3 | = |
| H4 | 1/1 | 1/1 | 0 → 1 (WF-HR-02, D-5) |
| H5 | 1/1 | 1/1 | = |
| H6 | **1/2** | 2/2 | WF-HR-12 0 → 1; WF-HR-08 0 → 7/8 cases (strict 0.875 < 0.9) |
| H7 | 1/1 | 1/1 | 0 → 1 (WF-HR-10, after F14 + F15 + F17) |
| H8 | 2/2 | 2/2 | 1 → 2 (WF-HR-13, after F14) |
| **Total** | **53/54** | **54/54 exit 1** | 46 → 53 |

Evidence: `tmp/e2e4b/final2_ams.log`, `tmp/e2e4b/final2_hr.log` (full rerun after the last fix), per-workflow `*.score.log`.

**Remaining red: WF-HR-08 case `h08_maternity_scan_ocr_match`** — `read_ref: OCR không chạy được (image_undelivered)`. The page image of a SCANNED file is refused by the image SSRF guard (`ai/image_fetch._host_allowed`: https + `AGENTOS_IMAGE_HOST_ALLOWLIST`, default `.fptcloud.com`). On kind the object store is `http://minio…`, so no scanned page can ever reach the vision tier; this fails loud by design (TD-0451). **Kind-environment bound, not a code defect; needs a CI check** (CI object store = fptcloud S3 over https — `unverified` here). The other 7 HR-08 cases (text-layer PDFs) pass.

### A4. Lanes
| Lane set | Result | Evidence |
|---|---|---|
| `make e2e-local-quick` (13 lanes incl. factory) | **ALL 13 PASS**: golden2 49/49 · teach_byot 25/25 · device1 48/48 · device2 60/60 · device_recon 26/26 · parity 20/20 · sso 18/18 · mcp_admin 6/6 · mcp_onboarding 50/50 · factory 14/14 · mcp_credentials 6/6 · capability_review 6/6 · intent_settings 4/4 | `tmp/e2e-local/20261025-232933-14190` |
| mcp_onboarding after the boot seed finished (`demo pack seeding done (0 failed)` 23:36:04) | **50/50** | `tmp/e2e-local/20261025-233948-18673` |

### A5. Fixes (§13.3: reproduced on kind → root by layer → one generic fix → red-on-revert)
| # | Failure on kind (count) | Root (layer, file) | Why not caught before | Fix | Red-on-revert |
|---|---|---|---|---|---|
| F14 | HR-08 (8/8 cases), HR-13 (2/2), HR-14 (1/1) fail: `McpCallActivityError 400`; gateway log `Unknown tool: ssc_download_file` / `inside_download_file` (42 refusals) | Security/gateway policy: the per-tool allow-lists on the user-token targets `inside`/`ssc` (`values-local.yaml`, CI values) listed the pack's declared `allow_tools`; AD-S5-2 makes the hub also call the declared download tool with the same identity, and the gateway hides an un-allowed tool | `test_dwf_gate_identity` pinned the rule against the DECLARED tools, not the effective set the seed allows | Test reads the canonical effective set `pack_tools.tool_index` (allow_tools + their download tools); `download_file` added to both rules in `infra/helm/agentos-mcp-gateway/values-local.yaml` **and** `docs/devops-deployment/ci-factory-config-diffs/mcp-gateway.values-ci.{yaml,diff}` | new test vs old values → **1 failed**; with values → 7 passed. HR-13 0 → 2/2, HR-14 0 → 1/1 on kind |
| F15 | HR-08 6/8 cases: `[read_fields:extract] Giá trị trường 'tu_ngay' sai kiểu date` | Validation: `extraction_contract.validate_raw_result` demanded ISO; the self-hosted tier does not enforce `format: date` and copies the document's `05/10/2026` | offline goldens use a fake model that answers ISO | a `date` value is normalised through the ONE document-date reader the grounding already uses (`grounding.document_date` = `_date_from_quote`: ISO, `dd/mm/yyyy`, `dd-mm-yyyy`, `ngày d tháng m năm y`); two dates / prose / impossible day still fail loud; Phase C still grounds it | `test_structured_field_extraction` +2 (7 params): revert → **3 failed**. HR-08 1/8 → 5/8 on kind |
| F16 | HR-08 2/8 cases: `[fill_template:report] object key 'uploads/mau-nop-che-do-bhxh.xlsx' is outside the caller's tenant scope` | Eval harness: the golden named a key no tenant owns; the runner (D-5) uploaded only table-valued file inputs | the fake engine reads any literal key | golden file input `{"fixture_file": "<name>"}` → bytes from `<golden dir>/files/`, uploaded through `/v2/setup/uploads` like the Portal (name sanitised: no path part, no `..`, no dot-prefix; missing → loud). New tracked synthetic template `fixtures/workflow_golden/files/mau-nop-che-do-bhxh.xlsx` (sheet `Danh sach`, header only). Fake engine keeps the upload's extension and reads only CSV uploads as rows. Goldens `wf_hr_08{,_broken}.jsonl` updated | `test_workflow_golden_attribution` +1: revert → **1 failed**. HR-08 5/8 → 7/8 |
| F17 | HR-10 3/4 cases: extracted `full_name = "Con Mẫu Một\n\nNgày"` | Security/redactor: `_RE_VN_NAME` uses `\s+` between words, so a name crossed the paragraph break and swallowed the next line's label (`«NAME_1» sinh`); the value restored from the token carried it | redactor tests had no multi-line form | the name pattern applies **per line**: a line part is a name only if it matches the same pattern (≥ 2 capitalised words). First attempt (every line part = its own token) broke W1-01 (`strict redaction left identity: 'Bravo'`, 2/5 cases) — second attempt is the final rule (2-attempt rule respected) | `test_redactor` +2: HEAD redactor → **2 failed**; first attempt → **2 failed**. HR-10 1/4 → 4/4, W1-01 back to 5/5 |

Kind-only actions (not in the repo): internal gateway `helm upgrade` rev 10 + 2 restarts; api `AGENTOS_DB_POOL_MAX_SIZE=30` for one measurement, then `kubectl rollout undo` (verified `pool=10` after).

### A6. Gates after the fixes
- Factory gate set (190 files: the S5-fix list + every suite touched here), PG :5434, `-n 0`, mutex: **`3170 passed, 9 skipped, 4 warnings in 515.55s`**.
- An accidental whole-repo run (`services/`, 50 min): `33 failed, 22787 passed`. Proved on a clean detached worktree at `f1507907` (removed afterwards): **the same 28 fail on HEAD** (pre-existing: `test_skill_types_registry` ×3, `test_sot_guard`, `test_config_sot_p5_clean`, `test_jwks_cache` ×2, `test_diagnosis_goals_api` ×3, `test_workflow_update_owner_gate` ×2, …; list in `tmp/e2e4b/gates_failed.txt`); the other 5 (`test_process_ir_clarify` ×3, `test_llm_concurrency`, `test_kb_settings_admin`) are order-dependent — green in isolation on both trees. **No net-new failure.**
- `pack_from_template.py --check` **rc 0** · `pack_lint packs/*.json` **rc 0, 0 findings** · `legacy_name_gate` rc 0 · ruff clean on every changed `.py`.
- `secret-scan.sh` over every changed + new file: see the last line of this handoff.

## Part B — memory + capacity (patched images)

Method, scripts and the full numbers are in `docs/devops-deployment/capacity-and-sizing.md` §12 (Vietnamese). Summary:

### B1. Soak (worker memory)
| Expected | Actual | Evidence |
|---|---|---|
| ≥ 400 mixed runs (reads, approved writes, OCR, LLM, HR file ingest, ticket-poll ON) | 440 runs in 10 min (c=4; 206 succeeded · 196 degraded · 38 failed — the failures are fail-loud: W1-01 on the mock's default ticket 23, HR-08 scan OCR 15) + 1 550 more in the load steps ⇒ 2 443 runs in the DB | `tmp/e2e4b/soak/runs.jsonl`, `samples.jsonl` |
| RSS flat: slope < 0.5 MB/run after warm-up | **0.166 MB/run** (soak, after 100 runs) · **0.129 MB/run** (whole session, after 150) — PASS. 959 → 1 078 → 1 316 MB; flat while idle | `tmp/e2e4b/soak_curve.py` output below |

RSS curve (soak; t = s since start, runs = driver runs done):
`t -22: 0 → 959 MB · 98: 67 → 1007 · 218: 153 → 1029 · 338: 239 → 1044 · 458: 324 → 1058 · 579: 408 → 1072 · 639: 440 → 1074`; then load steps `1 236 MB @ 1 781 DB runs` → `1 316 MB @ 2 443`. Residual growth is linear and slow (≈ 4–5 k runs per pod before a 2 GiB limit; ≈ 10 k at 3 GiB); it is not yet attributed to runs vs poll starts (D-E4b-3).

### B2. Load steps (4 min each, chat = C/2 threads, via ingress → BFF → api)
| Step | runs/min | worker cores avg/peak | api cores | activity schedule-to-start p95 | `POST /runs` p95 | chat ttff p50/p95 | PG conn peak |
|---|---|---|---|---|---|---|---|
| C=1 | 10.7 | 0.08/0.10 | 0.10 | 0.003 s | 0.063 s | 0.30/0.42 s | 37 |
| C=5 | 52.8 | 0.29/0.38 | 0.19 | 0.027 s | 0.115 s | 0.27/0.48 s | 41 |
| C=10 | 102.4 | 0.58/0.73 | 0.39 | 0.069 s | 0.149 s | 0.32/0.68 s | 43 |
| C=20, pool 10 | 77.8 | 0.54/0.97 | **pod killed** | — | 10.5 s | all 10 turns 502 | 43 |
| chat only C=10, pool 10 | — | — | **pod killed** | — | — | 13/25 turns 502 | 45 |
| chat only C=10, pool 30 | — | — | 0.53 | — | — | 1.05/2.35 s | 60 |
| C=20, pool 30 | 131.5 | 0.78/**0.97** | 0.45 | **0.92 s** (max 2.4) | 0.553 s | 0.43/1.59 s | 61 |

Per-run cost: worker 0.41–0.48 cpu-s, peak RSS 1.3 GB · api 0.25 cpu-s/run, ~0.3 cpu-s/chat turn, 1.0–1.7 GB · BFF 0.03 cpu-s, p50 0.02 / p95 0.35–0.49 s (≈ core p95 0.28–0.43 s) · gateway ≈ 0.002 cpu-s, p50 0.003 / p95 0.007–0.013 s, 28 MB · PG 0.14–0.18 cpu-s, **53 KB/run**, rows/run runs 1.2 · run_steps 8–11 · audit_events 28 · run_stream_events 24 · tool_invocations 2.8 · approvals 1.2 · ai_invocations 0.4–1.1 · Temporal workflow-task schedule-to-start p95 ≤ 0.044 s · LLM `extract_fields` 1 820 in / 370 out, p50 0.46 s / p95 1.5 s; `guard.input` 809/10, p50 0.12 s; `kb_answer` 2 650–3 100 / 150–220, p50 0.33–0.56 s · H100 at C=20: 2 × 26B engines ≈ 2 830 prompt + 356 gen tok/s, ≈ 35 % busy; capacity ≈ 29 M tok/h for the 26B pair (**unverified**, not pushed to saturation; vLLM `/metrics` read unauthenticated).

**First saturating component: the api DB pool** (per process, 10 on kind): 10 concurrent chat turns on one pod ⇒ 95 × `pool acquire failed … after 10.00 sec` ⇒ `/health` > 5 s ⇒ liveness kill (exit 137) ⇒ BFF `502 core_unavailable` for everything. Reproduced twice (C=20 step, chat-only step). Pool 30: 0 failures, no restart. **Second: worker CPU** (1 core, 4 slots) at ~130 light runs/min/pod.

### B3. Sizing (assumptions editable; details + formulas in capacity §12.5)
| | ci (30 testers) | uat | prod (25 000, 10 % DAU) |
|---|---|---|---|
| worker | 3 × 250m–2 core, 1–3 GiB | 2 × same | 10 × 500m–2, 1–3 GiB, HPA 10–14 |
| api | 2 × 500m–2 core, 1–3 GiB, pool 30 | 2 × same | 5 × same, HPA 5–8 |
| BFF / gateway | 2 / 2 | 2 / 2 | 2–4 / 2 |
| PG | 1 primary, ~5 GB | +1 replica, ~10 GB | HA + 2 replicas, ~100 GB / 90 days, monthly partitions for audit/stream, **pgbouncer** (pool ceiling ~330) |
| GPU tokens/h at peak | 0.8 M (~3 %) | 0.9 M (~3 %) | 9.6 M (~33 % of the estimate, unverified) |

Architecture-change points (thresholds in capacity §12.6): chat must not hold a pool connection (10 turns/pod at pool 10); pgbouncer above ~3 api pods × pool 30; an event bus instead of ticket-polls above ~50 polls/tenant (200 polls ⇒ 12 000 workflow starts/h, 6× the real runs); a separate LLM/OCR task queue when activity schedule-to-start p95 > 1 s (measured at ~130 runs/min/pod); monthly partitioning once audit/stream pass ~50 M rows (~55 days at prod); SSE/cache for `GET /runs/{id}` (60 % of api calls).

### B4. CI resources diff for tomorrow
- NEW `docs/devops-deployment/ci-factory-config-diffs/agentos-api.resources-ci.yaml` (2 replicas, 500m/1Gi → 2 core/3Gi, granian 1).
- NEW `docs/devops-deployment/ci-factory-config-diffs/agentos-worker.resources-ci.yaml` (3 replicas, 250m/1Gi → 2 core/3Gi; slots stay 4).
- `agentos-api.env.ci.add.yaml` += `AGENTOS_DB_POOL_MAX_SIZE: '30'` (check CI `max_connections` first).
- `mcp-gateway.values-ci.{yaml,diff}`: `download_file` on the `inside`/`ssc` service-identity rules (F14) — **required for HR-08/13/14 on CI**.

## Files changed (uncommitted)
- Code: `services/runtime/ai/redactor.py` (F17), `services/runtime/ai/extraction_contract.py` (F15), `services/runtime/ai/eval/grounding.py` (`document_date`), `services/runtime/ai/eval/workflow_golden_files.py` + `workflow_golden_run.py` (F16).
- Config: `infra/helm/agentos-mcp-gateway/values-local.yaml` (F14).
- Tests: `test_dwf_gate_identity.py`, `test_structured_field_extraction.py`, `test_workflow_golden_attribution.py`, `test_redactor.py`, `_golden_fake_engine.py`.
- Data: `fixtures/workflow_golden/wf_hr_08{,_broken}.jsonl`, NEW `fixtures/workflow_golden/files/mau-nop-che-do-bhxh.xlsx` (synthetic header-only template).
- Docs: `docs/devops-deployment/capacity-and-sizing.md` §12, `docs/devops-deployment/ci-factory-config-diffs/*` (4 edited/new), this handoff.

## Cluster state left behind
Packs re-seeded, 71 instances published, credentials bound (fake PATs), RBAC A-1, gateway rev 10 (with `download_file`), api pool back to 10, all 4 ticket polls **paused**, ~2 400 load/soak runs in the kind DB (synthetic), `agentos-external` untouched.

## Open questions / new debt (orchestrator to ledger)
- **OQ-E4b-1 (B, P1):** HR-08 scanned-page OCR on CI — confirm the object store URL handed to the vision tier is https under `AGENTOS_IMAGE_HOST_ALLOWLIST`; kind cannot run it.
- **D-E4b-1 P1:** a KB/intent chat turn still holds ≥ 1 pooled connection while it runs; 10 concurrent turns per pod at pool 10 kill the api (liveness). Fix at the api tier (`_kb_turn_conn` / intent gateway) + a load test; until then pool 30 and ≤ 8 turns/pod.
- **D-E4b-2 P2:** `ai_invocations.model_tier` records `auto` for `extract_fields`/`kb_answer` instead of the resolved tier.
- **D-E4b-3 P2:** worker RSS still grows ~0.13–0.17 MB per run/start; A/B polls vs runs, and make `max_cached_workflows` a setting (admin UI per the config rule).
- **D-E4b-4 P2:** `wf_hr_11` goldens (tested, not published) still name `minio://mock/…` keys — convert to `fixture_file` before publishing it.
- **D-E4b-5 P3:** the login door rate-limits (429) a client that logs in per case; harmless for the Portal, noted for load tools.
- **D-E4b-6 P3:** re-measure after the CI changes: worker 2 core + 6–8 slots; chart default pool 20 at 10–20 turns; H100 to saturation.
- `secret-scan.sh` over every changed + new file: **BLOCK=0 WARN=0 INFO=7, CLEAN**.
