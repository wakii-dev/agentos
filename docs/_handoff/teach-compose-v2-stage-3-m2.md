# teach-compose-v2 — Stage 3 re-measure m2 (HEAD 03184f94: per-tier json_schema structured output)

> 2026-10-23 · agent m2 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`, clean at 03184f94) · measurement only,
> no product code changed, nothing committed. Kind lock held 06:04:06–06:09:51 (attempt 1), 06:10:51–07:14:57 (run),
> plus two short read-only diagnostic holds (~07:15, ~07:20). Script + raw outputs:
> `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/tcv2m2/`
> (`kind.sh`, `kind.log`, `kind-attempt1.log`, `runs/`, `diag*.py|out`, `causes.py`).

## 1. Deploy evidence

| Step | Result |
|---|---|
| Attempt 1 `deploy-fast.sh --helm api worker` | **FAILED** — worker new ReplicaSet CrashLoop `ValueError: Fernet key must be 32 url-safe base64-encoded bytes` (`session_vault.py:153`). Root: the worktree has **no gitignored `infra/helm/agentos-{api,worker}/secret.yaml`** ⇒ `deploy-fast.sh:217-229` only carries `AGENTOS_DB_URL` forward and helm rendered the `values.yaml` placeholders (`AGENTOPS_VAULT_KEY: "REPLACE-ME-FERNET-KEY"`, worker `values.yaml:144`) into the live Secrets (api upgraded too). Old worker pod kept serving. |
| Fix (harness, no repo file edited) | `kind.sh` symlinks the main checkout's `infra/helm/agentos-{api,worker}/secret.yaml` into the worktree chart dirs for the helm step only (paths gitignored, `.gitignore:60`), removed right after (and in the EXIT trap). Redeploy `--helm api worker` ✓, then `ui-v2 bff` ✓. |
| Secret restored (fingerprint of the rendered Secret keys, no values printed) | worker r22 `3928364f32a9` → r23 (placeholders) `4b0a7480311d` → now `3928364f32a9` ✓; api r38 `9ce851e0ef98` → r39 `3f2aba449157` → now `9ce851e0ef98` ✓ |
| MD5 local = api = worker (12 files) | **OK**: `llm_openai_compat.py` 4c8d08c7…, `process_ir/extract.py` 559e5b6d…, `llm_service.py`, `llm_structured_fallback.py`, `config_llm.py`, `process_ir/{compose,prompts,enums,compile_dag,compile_rules}.py`, `operation_kinds.schema.json`, `eval/teach_compose_outcome.py` |
| Pod env | api AND worker: `LLM_STRUCTURED_OUTPUT_{HEAVY,LIGHT,STANDARD,VISION}=json_schema` (guard/decision unset, as designed) |
| Pods after | api, worker, worker-browser, bff, ui-v2 Running, 0 restarts |

## 2. Lanes (`scripts/e2e-local.sh --only …`)

| Flag `teach.compose_v2` (tenant fptshop) | Lane | Result |
|---|---|---|
| ON (v2) — `tmp/e2e-local/20261023-061259-79144` | teach_recorded | FAIL 9/13 (rc1: 9/11) — v2 session stamped + uploads 2xx ✓; ✗ unmatched questions, ✗ 4 pending, ✗ shape: top 7 incl. `src_hoa_don` pending, `maps={}` |
| | teach_recorded_generic | FAIL 9/13 — ✗ unmatched, ✗ pending `src_ton_kho_file`,`stp_reconcile_stock`, ✗ shape `maps={}` |
| | mcp_onboarding | FAIL 5/7 (unchanged) — T-2 proposal lacks the mcp read step (`gate_0_approval` only) |
| | device_recon | FAIL 2/4 (unchanged) — propose without 4 device cards ⇒ lane `next()` StopIteration (lane not protocol-aware, rc1 R4 only covered teach_recorded) |
| OFF (v1) | teach_recorded / teach_recorded_generic | **PASS 55/55 / 55/55** |

V2 ON: **0/4**; V1 OFF: **2/2**. Drafts are no longer empty (rc1 had `top=[]`); they now fail on map extraction and pending sources (groups F2/F3 below).

## 3. Rule IR validity (json_schema mode)

api `/metrics` cumulative since the 06:12 pod start (lanes + golden + held-out; saved `runs/api-metrics-final.txt`; the per-set scrape in `kind.sh` printed nothing — harness filter bug, so only the cumulative is available):

| element | `teach_ir_extract_total` | `llm_structured_output_total{mode=json_schema}` |
|---|---|---|
| param/source/approval/notification | valid 462 each (100 %) | ok 462 each |
| step/output | valid 154 each (100 %) | ok 154 each |
| **rule** | valid 144 · repaired 13 · question 15 ⇒ **valid-or-repaired 157/172 = 91.3 %** | ok 191 · **truncated 9** (4.5 %) |

Phrasings run (worker pod, in-process counters): every element 100 % valid; rule valid 126 · repaired 9 · question 9 (135/144 = 93.8 %); json_schema ok 162, 0 failures. Residual schema misses: `derive/expr/if/arg: 'col' required`, `run_date: True expected`, `else/if: 'cmp' required`, `keep_rows/not: 'cmp' required` (nested-expression AST) + 9 truncations.
vs rc1: whole element kinds were `schema_invalid` (~100 %) ⇒ **R1 (malformed IR) is solved by ADR-0092**; rule compile coverage 0.037 → 0.65 / 0.74.

## 4. Rule phrasings (47 × 3, real gateway/model, `teach_compose_outcome phrasings`)

**rate 0.0 / 0.0 / 0.0 — mean 0.0, gate FAIL** (`runs/phrasings.json`). 45/47 rows: `pending [stp_…]`; rp16/rp26: `no step frame` (nothing extracted). Diagnostic (`runs/diag.out`, same code path in the worker pod): rp01 ⇒ `SOURCES []`, step `inputs: ["stp_rp01"]` ⇒ `dangling_reference` ⇒ pending. See F1.

## 5. Golden v2 / held-out v2 (protocol v2, composer v2, concurrency 1, run date pinned to fixture `_meta.date`)

`python -m services.runtime.ai.eval.teach_compose_report --golden <set> --mean <runs> --gate-composer v2 --invocations runs/inv.csv` (`runs/report-{golden,heldout}.{txt,md}`):

| set | runs | draft-strict mean / min / max / stdev | executable-strict mean / min / max / stdev | lenient mean | rule coverage | gate |
|---|---|---|---|---|---|---|
| cases_v2 (23) | 3 | 0.2754 / 0.2609 / 0.3043 / 0.0251 | **0.0000 / 0 / 0 / 0** | 0.7512 | 62/96 = 0.646 | **FAIL** |
| heldout_v2 (24) | 3 | 0.2917 / 0.2917 / 0.2917 / 0 | **0.0000 / 0 / 0 / 0** | 0.8132 | 73/98 = 0.745 | **FAIL** |
| rc1 (before ADR-0092) cases / held-out | 3 | 0.1884 / 0.1944 | 0.0000 / 0.0000 | 0.6881 / 0.7699 | 0.037 / 0.0125 | FAIL |

**Matrix (cases_v2, protocol v2):** composer v1 (flag OFF, 1 run) draft 0.6957 · exec 0.0000 · lenient 0.9100 — composer v2 (3 runs) draft 0.2754 · exec 0.0000 · lenient 0.7512.
R-16: propose p50 1.65 s / p95 8.02 s (held-out 1.47 / 2.25); tokens/session mean 116.6 k (held-out 125.2 k, 70/72 attributed); latency ratio v2/v1 printed 82.5 — **not meaningful**: v1 `propose_call_s` is 0.02 s because v1 work happens in `from-requirement` (analysis), not in propose (report metric, see debt).
Non-product errors: hv19 runs 2–3 `from-requirement 503 DEPENDENCY_UNAVAILABLE` (v1 analyzer, also in rc1 — pre-existing). No 401/429 this time.

## 6. Failure groups (executable-strict; case-runs over 3 runs: golden 69, held-out 72)

Golden: dry_run 60 · questions_answered 56 · edges 47 · roles 40 · pending_after_answers 40 · node_count 36 · device_map 27 · map_items_not_observable 27 · typed_params 15 · device_single 6. Held-out: dry_run 53 · questions_answered 43 · edges 39 · node_count 37 · roles 33 · pending 24 · typed_params 16 · device_single 11 · device_map 10.

| # | Group (checks it drives) | Evidence | Layer · file:line | Why |
|---|---|---|---|---|
| **F1** | **Dry run has no rows** — `dry_run` 60/69 + 53/72; api `teach_ir_dryrun_total{no_rows}=102, {pass}=6` | diag tc09/tc13: every source `sample_file: null`, dryrun `inputs without rows: ['…_data']` although samples `bi_doanh_thu_cua_hang.csv`, `so_cai_doanh_thu.xlsx` were given | Context · `process_ir/compose.py:151-165` binds a sample to a source ONLY via the model-filled optional `sample_file` (`prompts.py:153-158` offers it as an optional enum); the model (json_schema, optional field) leaves it empty | The sample→source link is a fact the harness owns (uploaded file inventory), but it is delegated to an optional model field; nothing fails loud when no source is bound (degrades to `no_rows`, then "rule needs values" questions). Also blocks all 47 phrasings together with F2 (no source at all) |
| **F2** | **Steps reference a non-existent input / no source** — phrasings 45/47 pending, 2/47 empty | rp01/rp20: `SOURCES []`, step `inputs:["stp_rp01"]` ⇒ `dangling_reference` (`validate.py:261-264`) ⇒ pending | Context · rc1 R2 still open: R-13 forbids grounding a source in a file name, phrasings never say where data comes from ⇒ no source; the model then invents an input id | Spec decision pending (B, R-13 amendment); runner-only alternative: phrase the source in `render_description` |
| **F3** | **Map source never compiles** — device_map 27, map_items_not_observable 27, `merge_concat cần 2 nguồn vào, nhận 1` 32 (golden) / 13 (held-out), pending_after_answers | diag tc02: source `map_over:{over_param:"kho", values:[Bắc,Trung,Nam]}` but `PARAMS []` ⇒ `map_param_missing` (`validate.py:250-254`) ⇒ source pending ⇒ merge sees 1 input (`compile_dag.py:56`) | Validation/Context · the source extraction states the iteration values, the param extraction does not produce the matching `mode: iterate` param; validation only asks | A cross-element invariant (map ⇒ iterate param) is left to two independent model calls; the harness could derive the param from `map_over.values` (they are evidence-grounded) instead of asking |
| **F4** | **Generic, unanswerable question copy** — 42 (golden) / 17 (held-out) unmatched "Bước này cần anh/chị xác nhận thêm trước khi chạy." | codes `map_param_missing`, `spec_missing`, `dangling_reference`, `forward_reference` have no `_QUESTION_TEXT` template ⇒ `_REASON_TEXT` | Governance/UX · `assemble.py:54-70, 203-206` | The person cannot act on it, the scripted answers cannot match it; downstream of F2/F3 mostly |
| **F5** | **Questions not from v2** — 151/231 (golden) and 99/129 (held-out) unmatched have `reason=null` (e.g. "cung cấp thông tin đăng nhập (username/password)…", "định dạng Excel hay CSV") | runner collects CLARIFY_KEYS from `session.analysis` | eval harness · `eval/teach_compose_run_v2.py:83` scans the **v1 analyzer** output (`from-requirement` still runs `analyze_requirement`, 893 calls) | Either the runner over-collects (v2 never blocks on them) or the Portal shows v1 analysis questions in a v2 session — needs owner call. 23 of them ask for credentials (v1 analyzer prompt) |
| **F6** | Rule IR residuals — 9 truncated + 15 rule `question` | §3 | Tool · nested expression AST (`if/else/not/cmp`) under json_schema; truncation at max tokens | rc1 R1 P3 (shallower Rule IR) |
| **F7** | Structure — typed_params 15/16 (relative date params missing in tc03/04/05/07/23), device_single 6/11, edges/roles/node_count (largely downstream of F1–F3) | causes.py output | Context (param extraction recall) | re-measure after F1–F3 |
| H | Lanes mcp_onboarding / device_recon not protocol-aware | §2 | lane scripts (rc1 R4 covered only teach_recorded*) | T-12 owner |

Draft-strict v2 < v1 (0.28 vs 0.70) is driven by F3 (map) + F7, not by schema validity.

## 7. Redis rate-limit keys reset (local kind Redis only, tenant `long_chau`, user `admin.platform`)

Before each run, reset only when `value > limit − need`: `ratelimit:long_chau:uploads` (limit 50/day; each run uploads 34/32 files) reset 7× (06:30:21, 06:35:41, 06:41:33, 06:47:45, 06:53:30, 06:59:34, 07:05:54; values 23–29); `ratelimit:long_chau:sessions` (100/h) reset 2× (06:47:45 was 71, 06:59:34 was 55); `ratelimit:long_chau:chat_user:admin.platform` (120/h) reset 5× (06:41:33 was 44, 06:47:45 26, 06:53:31 31, 06:59:34 32, 07:05:55 29). No other keys touched.

Flags after: `teach.compose_v2` = false for fptshop and long_chau (as before). Tenant config: `example.test` notify domain already allowed.

## 8. Harness fixes made (scratchpad only, no repo file)

1. `kind.sh` secret.yaml symlink for the `--helm` step (§1). 2. Uploads reset margin = uploads per set + 4 (rc1 R6). 3. Phrasings counters dumped in-process (`phr_wrap.py` via `python -c`).

## 9. Debt / requests (orchestrator → ledger)

- **P1 infra**: `deploy-fast.sh --helm` from a worktree (no `secret.yaml`) overwrites every live Secret key except `AGENTOS_DB_URL` with `values.yaml` placeholders ⇒ worker CrashLoop. Fix: carry forward the whole live Secret (all keys), or refuse `--helm` without secret.yaml.
- **P2 eval**: `teach_compose_report` v2/v1 latency ratio compares v2 propose with v1 propose (0.02 s) — v1 cost lives in `from-requirement`; compare end-to-end turn-1 time.
- **P3 eval**: `kind.sh` per-set api metrics scrape produced no lines (cumulative captured instead).
- REQUESTS (product, B decisions): F1 harness-owned sample→source binding; F2 R-13 amendment (rc1 R2); F3 derive iterate param from map_over; F4 templates for `map_param_missing/spec_missing/dangling_reference/forward_reference`; F5 decide whether v1 analysis questions belong to a v2 session (and the credential-asking copy).
