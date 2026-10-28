# kb-doc-faq-lifecycle — Stage S5 (T-10) done: real E2E on kind + KB golden

> Spec `docs/specs/kb-doc-faq-lifecycle.html` T-10 · R-3, R-4, R-5, R-6, R-10b, R-11, R-14,
> R-15, R-16, R-17, R-19, R-20 · 2026-10-27 · no commit, spec not edited, `docs/guide/*`
> untouched. Reads: orchestrator handoff + all stage handoffs (T12, 4c-FE/BE).

## 1. Deploy + identity (kind `kind-agentos`, ingress `https://agentos.test:8443`)
- `./scripts/deploy-fast.sh api worker ui-v2 bff` (no chart change at that point ⇒ no `--helm`),
  later `./scripts/deploy-fast.sh --helm worker` for fix F-2. All under the kind lock.
- Top-down: pods Running · `/api/healthz` 200 · `kb_document.{lifecycle_status, serving,
  serving_since, row_version, display_code, uploader_levels}` + tables `kb_cancel_reason,
  kb_quality_threshold, kb_lifecycle_setting, kb_job_run, kb_display_seq` present · worker
  log `kb lifecycle schedule armed: kb-lifecycle-daily (5 0 * * * Asia/Ho_Chi_Minh)` ·
  `temporal schedule describe kb-lifecycle-daily` = cron 00:05, TZ Asia/Ho_Chi_Minh.
- `infra/keycloak/provision-kb-groups.py` plan → `--apply` on realm `agentos`: 9 create, verify
  OK (11 = ok). Password-grant on `agentos-web`, claims decoded (token never printed):
  hr.lead `/kb/hr/lead` · hr.operator `/kb/hr/author` · finance.lead
  `/kb/finance-accounting/lead`. `/kb/me/permissions` through the BFF shows the same (lane test 1).

## 2. Playwright lane `kb-lifecycle` (NEW)
Files: `services/ui-v2/e2e/kb-lifecycle.spec.ts` (491 LOC), `e2e/helpers/kbLifecycle.ts` (213),
project `kb-lifecycle` in `playwright.config.ts` (deps `kb-auth` + `kb-uat-auth`), lane
`kb_lifecycle` in `scripts/e2e-local.sh` (re-applies the kind group preset, OCR probe, then
the project; full run only) + Makefile comment. Synthetic documents only (`KBLC…` marker);
`afterAll` removes the lane's open documents through the product's Gỡ path.

`bash scripts/e2e-local.sh --only kb_lifecycle` — **PASS 20/20 twice in a row** (63 s, 62 s;
logs `tmp/e2e-local/20261027-172603-80534/`, `…-172706-81196/`):

| # | Test | Covers |
|---|---|---|
| 1 | Quyền của tôi | ADR-0097 card per role (hr author, hr lead, finance lead) |
| 2 | UC1 | text upload (Hiệu lực) → AI FAQ **Mở** → Cấp 1 Duyệt → Chờ duyệt → Cấp 2 Duyệt → Đã duyệt → "● Đang tra cứu · 1 FAQ phục vụ" → chatbot answers 77 000 with citation; **R-17**: Cấp 2's stale screen → 409 "Đã được hr.operator xử lý lúc …", state unchanged |
| 3 | UC2 | effective_from +5d ⇒ Chờ hiệu lực; Cấp 2 "Duyệt thẳng" ⇒ Đã duyệt, still not serving |
| 4 | UC13 + R-7 + R-22 | add FAQ by Cấp 1 ⇒ Chờ duyệt (MANUAL_AUTHOR), by Cấp 2 ⇒ Đã duyệt (MANUAL_LEAD); "Nghi trùng" warns, never blocks; Cấp 2 cancels with KHAC (button disabled until code + note) |
| 5 | UC6 | Cấp 1 has no "Tải lại tệp"; Cấp 2 preview "Sẽ gỡ N FAQ, trong đó M FAQ thêm thủ công" → confirm new file → old FAQ `CLEAR_TAI_LAI_FILE`, new FAQ generated |
| 6 | UC11 | dates → today ⇒ Hiệu lực, approve ⇒ serving; effective_from → future ⇒ warning "sẽ rời tra cứu" ⇒ Chờ hiệu lực, not serving |
| 7 | UC5 | Gỡ văn bản (reason required) ⇒ Đã gỡ, FAQ `CASCADE_VB_GO` |
| 8 | UC9 + R-10b | Cấp 2 edit Đã duyệt applies at once (revision+1); number mismatch ⇒ gate panel blocks, old answer still served; override with reason ⇒ saved, `gate_override` carries the reason |
| 9 | UC10 + R-15 | Gỡ FAQ ⇒ `HR_GO_LE`; doc stays serving (§3.2); Cảnh báo "Đang tra cứu nhưng 0 FAQ" count ≥ 1 (API + chip), "Mở văn bản" ⇒ `?tab=documents&doc=<id>` |
| 10 | UC7 + UC8 + R-14 | C expires tomorrow; D serving; E replaces D (picker), effective tomorrow; Cấp 2 confirms ⇒ "Cutover đang hoãn", D still serving; `KbLifecycleDailyWorkflow` run by hand through Temporal (`temporal workflow execute`, payload `{"day": tomorrow}`) ⇒ C Hết hiệu lực (`CASCADE_HET_HL`), D Bị thay thế (`CASCADE_THAY_THE`), E Hiệu lực + serving; **2nd run same day changes nothing**; tree shows the terminal badges |
| 11 | UC3/UC4/UC12 | see §4 |
| 12 | R-4 cross-department | finance.lead uploads a finance doc; hr.lead: no buttons / `allowed_actions=[]`, API approve ⇒ **403 FORBIDDEN_DEPARTMENT**; finance.lead approves ⇒ serving |
| 13 | R-4 / D-15 admin | admin.platform: card "Quản trị: chỉ xem + cấu hình"; its doc's FAQ have no action buttons, API approve ⇒ **403 ADMIN_READ_ONLY**; "Cấu hình vòng đời" opens |
| 14 | R-19 | Chỉ số AI: "FAQ đã có quyết định" ≥ 1, tile M1 rendered |

Pod logs during the lane (last 4 min): api 0 tracebacks/errors, bff 0, worker 12 tracebacks —
**all** the deliberate scanned uploads (`OcrUnavailable` → `SourceParseError`), nothing else.

## 3. Fixes (rules §13.3)
| # | Failure | Root (layer) | Fix | Regression test (red when reverted) |
|---|---|---|---|---|
| F-1 | KB golden: every login `ConnectError: nodename nor servname` | Validation/eval tooling: `kb_golden_run.execute` built its httpx client WITHOUT the shared loopback transport (`kb_eval_auth.local_ingress_transport`, already used by `workflow_golden_run`); `agentos.test` has no hosts entry by design | `services/runtime/ai/eval/kb_golden_run.py:63,350-352` — same transport when `is_local_dev_host` (file kept at 500 LOC) | `services/tests/test_kb_eval_local_dial.py::test_kb_golden_run_dials_the_local_ingress_on_loopback` (+ remote-host test). Verified RED on the HEAD file, green with the fix; 78 passed with `test_kb_golden_run_password.py`, `test_kb_golden.py` |
| F-2 | Every lead notification `FAILED … directory_unavailable: AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET is not set` (worker) | Infra/boundary from T-12: `kb_directory` (Keycloak admin client) is called in the WORKER (event delivery + daily job) but only the api chart carried the secret; unit tests used a fake directory | `infra/helm/agentos-worker/values.yaml:159` placeholder + comment, `secret.yaml.example:44`, `templates/externalsecret.yaml:48` (maps the same `kv/agentos/keycloak client_secret` the api uses) | `services/tests/test_kb_directory_chart_wiring.py` (4). E2E: after `--helm worker`, `level_holders` → hr lead=`hr.lead`, author=`hr.operator`, finance lead=`finance.lead`; `kb_job_run` kb_notify.* = 17 ok, 0 failed |

Kind state for F-2: worktree `infra/helm/agentos-worker/secret.yaml` (gitignored) = main
checkout copy + `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` read from the live `agentos-api-secret`
(never printed). **The main checkout's `infra/helm/agentos-worker/secret.yaml` does not have the
key** — add it before the next `--helm worker` from there (else notifications fail loud again).
**CI**: the worker's `env.ci` / Vault mapping needs the same key (runbook item for T-11).

Test-side fixes (not product): FAQ `review_state` read from the list (contract puts it on
`KbFaqListItem`, not detail); exact dialog names; debounced search awaited before acting
(otherwise the tree re-mounts and the 409 alert vanishes — observed once, root-caused from the
trace: BFF returned 409 `STALE_VERSION` correctly).

## 4. Not covered / environment limits
- **UC3 / UC4 (OCR approve / reject): "Không kiểm được" on this cluster.** Probe
  (`can_deliver_image`) = `no`: the worker cannot hand page images to the model (http URL /
  host allowlist). Ingest of a scanned PDF fails (`ingest_interrupted`) and no document is
  created, so there is no "Chờ duyệt OCR" row to approve/reject. The lane asserts the UC12
  path instead: "Xử lý thất bại" on the upload form, no document, nothing served; the
  ocr_review branch of the test runs automatically on a cluster where the probe says `ok`.
- **UC12** therefore = processing error at parse time (no row). A `status='failed'` document
  row (uploader may remove it, `rule_remove`) was not reproducible on kind.
- R-16 delivery channel content (FPT Chat stub / email) not asserted — only kb_job_run outcomes.
- Lane leftovers: one `KBLC…-G` doc per run in tenant **long_chau** (admin's read-only test;
  nobody in long_chau holds a level, so nothing can remove it — not serving, harmless; wiped by
  `scripts/kb_reset.py`). Earlier failed iterations' fptshop docs were removed via the Gỡ API.
- `AGENTOS_DEV_AUTH` = `0` on the api ConfigMap (checked, untouched).

## 5. KB golden (R-6)
Same parameters as the most recent previous run on this machine
(`tmp/kb-faq-golden-runs/chat-golden-baseline_v1-s23-80684388/golden-single_turn`, 2026-10-23):
`--golden …/kb-golden-sanitised/baseline_v1/conversations.jsonl --limit 200 --sample-seed 23
--concurrency 3 --user-for fptshop=finance.approver`. New run:
`tmp/wt-kb-lifecycle/tmp/kb-golden-runs/s5-lifecycle-20261027-1654/` (+ `compare-vs-baseline_v1-s23.html`, `report.html`).

| metric | baseline 10-23 | S5 | Δ |
|---|---|---|---|
| strict verdict accuracy (overall, 266 turns) | 0.9511 | **0.8797** | **−7.1 pt ❌** |
| lenient | 0.9511 | 0.8835 | −6.8 |
| strict excl_qa_sheet | 0.977 | 0.7126 | −26.4 |
| **strict, KB tiers only** (215 turns where neither run went to `intent`) | 0.9721 | **0.9721** | **0** |
| key-fact recall, KB tiers only | 0.9362 | 0.9362 | 0 |
| turns answered by tier `intent` | 2 | 51 | +49 |
| citation missing on answer | 2 (intent) | 51 (all intent) | |
| leaks | 0 | 0 | 0 |
| answers citing a non-serving document | — | **0** (167 citations → 4 docs, all legacy `status=ready`; 69 FAQ, all `published`) | ✅ |

Regression groups (24 regressed, 6 improved): 23 = expected abstain, now tier `intent` replying
"Anh chị muốn làm việc nào ạ?" (13 ex-T0_out_of_scope, 9 ex-T2 incl. prompt-injection probes, 1
smalltalk); 1 = T2 multi-turn follow-up answered → abstained (LLM variance). **Root: the intent
gateway (`services/runtime/intent/gateway.py`, `api/_intent_chat.py`, `_chat_dispatch.py`,
`routes_chat_gateway.py`) — none touched by this branch (`git diff HEAD --stat` on them: empty;
branch base = ci HEAD c8b66475), many intent/factory commits landed on ci since 10-23.** So
R-6 strict fails on the headline but the KB answer path of this branch is identical (0.9721 =
0.9721). Proof is by code diff, NOT by a runtime run of clean ci (would need redeploying ci over
the branch) — orchestrator decides whether that is enough or whether to rerun on ci.
- `eval-faq-golden` (long_chau, cat 17): 207 docs, all legacy `status=archived` since the
  FAQ-generation golden runs of 10-22/23 (that runner archives its corpus); 0 published FAQ —
  not served before nor after this branch. The chat golden above uses fptshop's served corpus.

## 6. TECHDEBT proposals (not written — orchestrator)
1. **P1** intent tier captures out-of-scope / injection turns with "Anh chị muốn làm việc nào ạ?"
   (KB chat golden −7.1 pt strict vs 10-23); red on ci, not this branch.
2. P2 scanned-PDF parse failure is reported as `ingest_interrupted` (deterministic error, not an
   interruption) and creates no document row ⇒ UC12 has no row to act on; consider a `failed` row.
3. P2 `kb_golden_run` loopback fix proves `kb_release_check` / `kb_load_test` should be checked for
   the same missing transport.
4. P3 an action error shown inside a tree FAQ row is lost when the tree re-mounts (debounced search
   reload); keep row errors outside the remounting subtree or in a toast.
5. P3 lane leaves one long_chau `KBLC…-G` doc per run (admin read-only test).
