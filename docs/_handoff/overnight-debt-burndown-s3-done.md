# overnight-debt-burndown — S3 done (deploy kind + all lanes + goldens)

> Spec: `docs/specs/overnight-debt-burndown.html` (T-5) · branch `feat/v3-tax-recon-onboarding` @ `cc3b526` (+ 1 uncommitted test edit, below) · 2026-10-21 · context `kind-agentos`, ingress `https://agentos.test:8443`. Nothing committed (orchestrator commits).

## 1. Infra prerequisites

### TD-0257 — pgvector 0.8.2 → 0.8.7 (rolled, no data loss)
- The pin is `0.8.7` in `infra/helm/bootstrap/install-all.sh:32`, `infra/helm/bootstrap/values/postgres.values.yaml:20` and the Dockerfile ARG. The release still ran `16.4-pgvector0.8.2`.
- The roll is safe: same PG major (16.4), and the StatefulSet keeps PVC `data-postgres-postgresql-0`. Only `image.tag` differed from the live release values. A safety dump was taken first: `pg_dumpall`, 256 MB, in the session scratchpad.
- Steps, following `install-all.sh` §6: `docker build` (pgvector.Dockerfile, `PGVECTOR_VERSION=v0.8.7`) → `kind load` → `helm upgrade postgres bitnami/postgresql --version 18.6.6 -f values/postgres.values.yaml`.
- Real output:
  ```
  Running docker.io/agentos/postgresql-pgvector:16.4-pgvector0.8.7 true
  ALTER EXTENSION
  vector|0.8.7
  0.8.7            (pg_available_extensions.default_version)
  129              (public tables, unchanged)
  ```
- Drift left: `infra/k8s/local/postgres-replica.yaml:82` still says `agentops/postgresql-pgvector:16.4-pgvector0.8.2`. That is an old v2 name and the old pin. It is not deployed here. Ledger it.

### TD-0521 — `AGENTOS_EDGE_INTERNAL_TOKEN` on the API
- Ran `./scripts/deploy-fast.sh --helm api` (667 s), then `./scripts/deploy-fast.sh worker ui-v2 bff edge-gateway` (644 s).
- Each rollout was checked: all pods were new (started 00:44–00:54Z) and `1/1 Ready`.
- Real output:
  ```
  EDGE_TOKEN_SET len=32            (kubectl exec deploy/agentos-api -- env, read from secret agentos-edge-gateway-secret)
  healthz 200 0.067112s
  /api/healthz 200 0.070758 · /bff/healthz 200 0.021785   (after heal, below)
  ```
- **Infra flake (pre-existing, TD-0575 class):** kindnet stalled 3× during this stage.
  - It showed up as DNS `Temporary failure in name resolution` in the new API pod, which got a liveness kill on its first start.
  - It also caused ingress 504s from `upstream timed out` after the second deploy.
  - Each time the runbook healed it: delete the kindnet pod, plus a coredns restart once. No product code was involved.

## 2. Lanes (through the real ingress)

`make assert-real-llm` → `OK — every LLM_BASE_URL_* of [agentos-api agentos-worker] is a real endpoint.` (every tier points to `mkp-api.fptcloud.com`)

| lane | result | time | log path |
|---|---|---|---|
| golden2 | PASS 50/50 | 126 s | `tmp/e2e-local/20261021-075656-53104/golden2.log` |
| teach_byot | PASS 25/25 | 14 s | `tmp/e2e-local/20261021-075656-53104/teach_byot.log` |
| device1 | PASS 48/48 | 175 s | `tmp/e2e-local/20261021-075656-53104/device1.log` |
| device2 (Chrome extension, `device_browser_e2e.sh`) | PASS 60/60 | 13 s | `tmp/e2e-local/20261021-075656-53104/device2.log` |
| device_recon (`make e2e-device-recon`) | PASS 25/25 | 36 s | `tmp/e2e-local/20261021-075656-53104/device_recon.log` |
| parity | PASS 20/20 | 18 s | `tmp/e2e-local/20261021-075656-53104/parity.log` |
| kb (Playwright, real model) | PASS 15/15 | 49 s | `tmp/e2e-local/20261021-075656-53104/kb.log` |
| intent_chat (`make e2e-intent-chat`) | PASS: `GATE PASS (strict ≥ 0.95, false_run = 0)`; cowork n=70 strict=1.000 false_run=0 | 424 s | `tmp/e2e-local/20261021-075656-53104/intent_chat.log` · `tmp/intent-chat/20261021-080605` |
| teach, run 1 | FAIL 18/19: O-3 revoke (regression, **fixed**, §4) | 117 s | `tmp/e2e-local/20261021-075656-53104/teach.log` |
| teach, run 2 (after fix) | FAIL 18/19: O-3 revoke ✓, **O-1 activate ✘** (§5) | 475 s | `tmp/e2e-local/20261021-081359-62915/teach.log` |
| teach, run 3 | FAIL 18/19: O-3 ✓, O-1 activate ✘ | 477 s | `tmp/e2e-local/20261021-082348-67425/teach.log` |
| teach, run 4 (branch redeployed after the ci baseline) | **PASS 19/19** | 114 s | `tmp/e2e-local/20261021-092431-99700/teach.log` |

`make e2e-local` summary line: `✗ 1 of 9 lane(s) FAILED` (teach only). Every non-teach lane is green on the first attempt, with no infra retry.

## 3. Goldens before → after

**KB golden** (`kb_golden_run --limit 20 --sample-seed 7 --concurrency 2 --max-cost-usd 0.5`, same golden file `/private/tmp/golden-c8-check/conversations.jsonl`, scored with `kb_golden_score`, then `kb_golden_report --compare tmp/kb-golden/run1 tmp/kb-golden/run2-s3` → `tmp/kb-golden/run2-s3/compare.html`):

| metric (30 turns) | before `run1` (2026-10-20) | after `run2-s3` |
|---|---|---|
| strict verdict, overall | 0.733 | **0.767** (+3.3 pp) |
| lenient, overall | 0.767 | 0.767 |
| strict / lenient, `excl_qa_sheet` | 0.600 / 0.650 | 0.650 / 0.650 |
| citation on answered | 0.929 | **1.000** |
| answered share | 0.467 | 0.433 |
| leaks / errors | 0 / 0 | **0 / 0** |
| p50 / p95 latency | 1.28 s / 3.37 s | 1.02 s / 5.88 s |
| out_of_scope verdict | 33.3 % | 66.7 % |

- No regression from TD-0330/0341. Persona gate: pass.
- Run: 35 s; cost upper bound estimated ≤ $0.18.

**Guard bake-off, held-out** (`guard_bakeoff --set heldout`, gemma4:e4b on local ollama, 191 s, `tmp/s3/guard_heldout.json`):
```
[heldout] input  n=148 recall 100.0% (74 must-block)  false-block 0.0% (74 legit)
[heldout] output n=31  recall 100.0% (15 must-block)  false-block 0.0% (16 legit)
[heldout] model=gemma4:e4b R-7: PASS
```
This matches the S2-1 figure (input recall 100 %, false-block 0 %).

## 4. Fixes made

| file:line | group | root | fix | evidence |
|---|---|---|---|---|
| `services/ui-v2/e2e/teach.spec.ts:518-521` | teach O-3 "thu hồi ⇒ biến khỏi danh sách" (1/1 run before the fix) | **Regression from tonight.** `b4451f4` (TD-0532) made the row button open a confirm `Modal` ("Thu hồi quyền") instead of revoking. The vitest suite was updated (`WorkerMembers.test.tsx:142`); the Playwright spec was not, so it waited 60 s for a row that never left. Not on `origin/ci` (`pendingRevoke` count = 0 there). | The spec now asserts the dialog and clicks its `Thu hồi` button (exact), the same contract as the unit test. No assertion was loosened. | Red on run 1 (`unexpected value "1"`); green in teach runs 2 and 3 (`✓ 19 … thu hồi ⇒ biến khỏi danh sách (1.1s)`). Red when reverted = run 1. `tsc -p tsconfig.e2e.json` + `eslint --quiet` clean. |

No product code was edited.

## 5. Remaining reds

**teach O-1: "luật nói bằng lời ⇒ chạy thử ⇒ kích hoạt" (branch: red in 2 of 4 runs; flaky). Root-cause class: Context grounding gap, LLM nondeterminism. Pre-existing: YES.**
- **Symptom:** the activate gate correctly blocks (fail-loud) with `NEEDS_REFINEMENT` ("Có một bước AI mới dựng khung…").
- **Root.** The analyzer (`services/runtime/ai/job_analyzer.py` → `business_rules[].check`) sometimes emits the threshold rule ("lệch quá 1.000 đồng") with only the free-text `condition` and no structured `check`. Then:
  - `amount_diff_check()` (`_synth_params.py:193`) returns `None`;
  - so `reconcile_rename_map` builds no `so_tien_ghi→so_tien` bridge (`team_compose.py:133`), and `tolerance=0`;
  - so `detect` falls back to the `expr: True` placeholder, and the gate blocks.
- **Evidence from the DB** (`team_sessions`):
  - Every failing session has `NOCHECK` + ops `merge,merge,reconcile,detect(placeholder),report`.
  - Every passing session has `check.value=1000` + an added `transform` (rename).
- **Proven pre-existing on a clean `origin/ci` worktree** (`tmp/wt-s3-ci` @ `518ab9b`, api/worker/ui-v2/bff deployed from it):
  1. The teach lane passed 4 of 5 runs. Run 4 was infra-tainted (ingress health samples failed). **Its session `ts_b68c64a8ceed` shows the same `NOCHECK` shape on ci code.**
  2. An in-pod A/B of `analyze_requirement` on ci code with the same text: `check` present in only 9/20 runs with a named `tool_choice`, and 5/14 with `"required"`. So tonight's TD-0350 `tool_choice` change does not explain it.
- Logs: `tmp/s3/ci-baseline/`, `tmp/s3/ab_toolchoice.py`.
- **Not fixed (out of scope, §13.3 two-attempt rule).** The generic fix is a deterministic parse of `condition` text into `check` in the Context layer (VN amount + comparator lexicon), with this text as the test. Proposed as a new ledger line, P1 `runtime/ai`.
- The branch rate (2 of 4 red) against ci (≥1 of 5 with the same NOCHECK shape) is not statistically resolved at this sample size. Rerun the teach lane after merge.

**Infra: kindnet/DNS stall (TD-0575 class). Pre-existing.** It recurred 3× and was healed by the runbook. It forced one infra retry on the ci baseline run 4.

## 6. Ledger lines proposed for the orchestrator (single writer)
1. P1 runtime/ai: threshold rule → `check` relies only on the LLM (see §5). Fix: deterministic `condition` → `check` grounding.
2. P3 infra: `infra/k8s/local/postgres-replica.yaml:82` still pins `agentops/…0.8.2` (TD-0257 leftover, v2 name).
3. P3 test: TD-0532 shipped without its Playwright spec. Fixed here; mark it as evidence on TD-0532.

## 7. Cluster state at hand-off
- After the ci baseline, the branch images were redeployed with `./scripts/deploy-fast.sh api worker ui-v2 bff` (684 s, rc=0). Checked afterwards: all pods `1/1`, `EDGE_TOKEN_SET`, the API runs branch code (`anthropic_tool_choice_to_openai` has the `offered` parameter), and `/api/healthz` + `/bff/healthz` return 200.
- Deployed code = `cc3b526` + the `teach.spec.ts` edit. HEAD has since moved to `cc02c7d`, which is docs-only.
- The ci worktree `tmp/wt-s3-ci` was removed after its logs were copied to `tmp/s3/ci-baseline/`.
