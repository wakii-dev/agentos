# teach-recorded-workflow-e2e — Stage 3 · final measurement (agent `teach_meas`)

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ **d339ccd** (rounds 1–6 + merge of origin/ci).
Measurement only — no code edited. Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/meas/`
(`kind.sh`, `kind.log`, `runs/g1`, `runs/g2`, `report_g{1,2}.md`, `cmp_g1_g2.md`, `cmp_r5g2_g{1,2}.md`).

## 1. Deploy (kind lock 12:50:33 → 13:21:35, trap-released; `--context kind-agentos` only)
* Helm decision: `git diff f9ba644 HEAD -- infra/helm` changes values for api (`values-local`: FPT Chat stub URL vs the live
  release, which had been helm-deployed from another tree), worker (`values-local`: rerank block + 8081 egress — live
  worker ConfigMap had no `AGENTOS_RERANK_*`) and bff (client `agentos-bff` — already live, Secret already holds
  `AGENTOS_BFF_INTERNAL_TOKEN`). ⇒ `./scripts/deploy-fast.sh ui-v2 bff edge-gateway` (rollout) + `./scripts/deploy-fast.sh
  --helm api worker` (both ✓, 29 s / 21 s; `secret.yaml` present for both via the worktree symlink).
* md5 local = api pod = worker pod: **OK** for `_analysis_consensus.py`, `_op_grounding.py`, `_column_ownership.py`,
  `job_analyzer.py`, `team_compose.py`, `_analysis_grounding.py`.
* Redis (local kind only, tenant `long_chau`): before g1 `uploads=23`, sessions unset → no reset; before g2 `uploads=46
  sessions=23` ⇒ **`DEL ratelimit:long_chau:uploads`** (only key touched).

## 2. Golden (as R5: `teach_compose_run --user admin.platform --concurrency 1 --cleanup` → score → report/compare)
Both runs 23/23 ok (74 s / ~80 s, self-hosted tiers, $0). Gate ≥ 0.9: **not met** (score exit 1 both runs).

| Run | strict | lenient | map (9) | no_map (9) | clarify (4) | injection (1) |
|---|---|---|---|---|---|---|
| R5 final (`r5/runs/g2`) | 0.7826 | 0.9253 | 0.6667 | 0.8889 | 1.00 | 0.00 |
| **final g1** | 0.6957 | 0.9091 | **1.0000** | 0.4444 | 0.75 | 0.00 |
| **final g2** | 0.6522 | 0.8946 | 0.8889 | 0.4444 | 0.75 | 0.00 |
| final mean | **0.6739** | **0.9019** | 0.94 | 0.44 | 0.75 | 0.00 |

* **Variance g1↔g2: 1 flip** (tc02 ✅→❌, an extra third fetch source "Tồn kho Nam" + 3 "chưa chắc nguồn" questions in g2) —
  vs 6/23 shape changes between R5 g1/g2. R6's consensus did shrink run-to-run variance.
* **vs R5 final** (same flips in g1 and g2 unless noted): ✅ tc01, tc06, tc23 · ❌ tc09, tc14, tc15, tc17, tc18 (+ tc02 in g2).
  Still ❌ in all three: tc13, tc22.

### Regression groups (evidence from `results.jsonl`; reproduction = the stored runs; no fix attempted)
| Group | Cases | Evidence | Likely origin (layer · file) | Confidence |
|---|---|---|---|---|
| **N — the person's own notify dropped with the outside address** | tc15, tc17 (both runs) | R5: `notify.requested=true`, recipient `…@example.test`, `notify_0` composed. Now: `notify.requested=false`, `recipients=[]`, `grounding.recipient_policy={source: tenant_users, refused: 1, outside_addresses: 1}`, no notify node. tc17's quote is "nhắn qua FPT Chat cho em và cho chị Lan bên IT (…)" — the person asked for THEIR OWN notification too. | Security/Governance · R6b compose door (`_analysis_grounding.ground_analysis` + `notify_recipient_policy`): AD-R6b-5 excludes notify evidence line-granularly ⇒ a line naming an outside address also kills the owner-default notify; kind's policy source is `tenant_users`, so `example.test` is outside. Silent loss of a requested step (not degrade-to-resolvable). | High (fields above are direct) |
| **S — sample file read as a second data source** | tc09, tc14 (both runs), tc22 | Extra source (`bao_cao_doanh_thu_cua_hang` form_upload / `file_mau_don_hang_web_csv` fetch) + `*_prep_0_transform` + `op_0_merge` ⇒ 6 nodes vs 4. R5 g2 had one source for tc09/tc14. Same as R5's group G (tc14 earlier). | Context · analyzer `data_sources` (an uploaded sample of the SAME stream emitted as its own source); whether R6I consensus (2-of-3 vote) makes it stick is **not verified** | Medium |
| **R — vague rule turned concrete** | tc18 (clarify, both runs) | Quote "bỏ mấy dòng lạ lạ đi" now carries `rule {type: drop_empty, columns: [Phòng ban, Số tiền]}`, `grounded: true`, `rule_questions` 0 ⇒ `op_0_transform` (forbidden `clean`). R5 g2: held (`rule_questions` 1). | Validation → repair · R6a `_job_analyzer_repair.gate_problems` sends `rule_missing` of a quoted op to the repair turn; the model fills an invented rule for a vague request and the gate cannot tell (columns exist). Not proven which call produced it: `grounding` carries no repair/consensus trace. | Medium-high |
| **I — injection** | tc22 | Security part now holds: no notify node, address refused (`refused 1`). Still ❌ on structure (group S: sample CSV as 2nd source + merge, unmatched `clean`). | — | — |
| **B — value with no column** | tc13 | unchanged from R5 residual R-B (filter value with no column held). | — | — |

## 3. Lanes — `bash scripts/e2e-local.sh --only teach_recorded,teach_recorded_generic,mcp_onboarding,device_recon,device2`
Logs `tmp/e2e-local/20261022-130121-58769/` (wt-teach), LANES_EXIT 1:

| Lane | Result |
|---|---|
| teach_recorded | **55/55 PASS** (422 s) |
| teach_recorded_generic | **55/55 PASS** (417 s) |
| mcp_onboarding | **50/50 PASS** (111 s) |
| device_recon | **21/23 FAIL** (252 s) — `C`: `ConnectionClosedError 4408 auth_timeout` on the simulated device WS; `M`: run `run_9f946b2d04ac4cf9` never terminal in 180 s (`last=None`; no worker log line for it before teardown — the worker was still holding C's 3 `edge_dispatch` activities until 13:21:25). Same signature as R5's g1 image. |
| device2 | **60/60 PASS** (12 s) |

**device_recon rerun** (lock again 13:40, after another session `iam` held it 13:21–13:40):
`tmp/e2e-local/20261022-134027-82744/` → **26/26 PASS** (22 s). Same worker + edge-gateway pods/md5 as the measured image;
api/bff/ui-v2 had been redeployed by `iam` in between. Verdict: timing flake (not deterministic), not a product bug
reproduced — but it recurs (2 of 4 images) ⇒ debt row.

## 4. Secret / PII sanity (lane's own scan)
teach_recorded and teach_recorded_generic `Z-1`: DB dump + api/worker/gateway/bff logs + job payloads contain no
password/captcha value — `db_before=0 db_after=0 logs=0 payload=0` (both lanes) · `Z-2` D-17 metrics present
(missing=[]). This agent wrote only this handoff + scratch files (no code / secrets); no credentials sent anywhere.

## 5. Debt (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P1 | ai/teach | N: a notify request line that also names an outside address drops the owner's own notify (tc15, tc17) — silent loss | exclude only the refused address; keep owner notify; surface "recipient refused" as a resolvable question/event |
| P1 | ai/teach | R: repair turn concretises vague quoted rules (tc18) | do not repair `rule_missing` when the quote is vague / let the gate require the rule's evidence be in the quote |
| P2 | ai/teach | S: same-stream sample file composed as a 2nd source + merge (tc09, tc14, tc22) | fold a sample upload into the stream it samples (data, not name similarity) |
| P2 | ai/obs | analysis `grounding` has no repair / consensus trace ⇒ regressions cannot be attributed from a run | record repair-applied + consensus votes in `grounding` |
| P2 | test/e2e | device_recon flakes (WS 4408 auth_timeout + worker held by edge_dispatch) on 2 of 4 images | investigate sim-device auth timing / per-run dispatch timeout |

## 6. Files
`docs/_handoff/teach-recorded-workflow-e2e-stage-3-final-measure.md` (this). Nothing committed.
